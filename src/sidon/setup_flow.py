# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The guided setup: one question at a time.

The next question always comes from what is already saved, so the user can stop at any point and
continue later, in a new chat or on another day. An account that comes later uses the same steps."""

from __future__ import annotations

import re
from typing import Any
from zoneinfo import available_timezones

from . import app, intake, interview, money, passcode, plausible, rates
from .home import (
    ASSET_KINDS,
    LIABILITY_KINDS,
    MARKET_KINDS,
    Home,
    SidonError,
    in_cloud,
    is_liability,
)
from .months import between, day_name, day_shift, of
from .months import name as month_name
from .readers import load_readers

STEPS = {
    1: "Accounts and currency", 2: "What you own", 3: "What you owe", 4: "Income, bills, time zone",
    5: "Statements", 6: "Readers", 7: "What is missing", 8: "Passcode, starting balances, dashboard",
}  # fmt: skip

KIND_QUESTIONS = {
    "bank": (2, "Which bank accounts do you have? Include checking, savings and cash. Give each one a short name."),
    "investment": (2, "Which investment accounts do you have, such as a brokerage account?"),
    "retirement": (2, "Which retirement accounts do you have?"),
    "property": (2, "Do you own property that you want to count, such as a home or a car?"),
    "crypto": (2, "Do you own crypto that you want to count?"),
    "other-asset": (2, "Do you own anything else that you want to count, such as money that a person owes you?"),
    "card": (3, "Which credit cards do you have? Give each one a short name."),
    "loan": (3, "Which loans do you have, such as a car, student or personal loan?"),
    "mortgage": (3, "Do you have a mortgage?"),
    "other-debt": (3, "Do you owe anything else that you want to count?"),
}
TYPED = "you typed it"
EVERY = {"week": 52, "two weeks": 26, "half month": 24, "month": 12, "quarter": 4, "year": 1}
ACCOUNT_FORMAT = ('A JSON list, or []. Each account: {"name": "...", "source": "statements" or "manual"}. '
                  '"manual" is for things without statements: the user types the value. Add what the user already said, such as '
                  '"type", "institution", "balance", "rate", or "number" for the last 4 digits. For an account in another currency, add "currency".')  # fmt: skip
DETAIL_FORMAT = 'Or "skip". Several answers at once: {"rate": "19.9", "due_day": 12}. To leave this account now: "skip all".'


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "account"


def question(home: Home) -> dict[str, Any]:
    """The first thing that is not done yet. `id` is "done" when nothing is left."""
    home.create()
    answers = home.load("setup")["answers"]
    settings, accounts = home.settings, home.load("accounts")

    def ask(key: str, step: int, text: str, form: str, **more: Any) -> dict[str, Any]:
        return {"id": key, "step": step, "step_name": STEPS[step], "of": len(STEPS), "ask": text, "answer_form": form, **more}

    if in_cloud() and not passcode.ready(home):
        # A cloud session takes the passcode only from its settings, and only at its start. So this comes before any data.
        return ask("passcode", 1, "First, you create a 10-digit passcode. It locks your data and your dashboard. Do not write it in this chat.",
                   "See the passcode part of the setup skill. Never ask for the passcode in the chat.", state=passcode.state(home))  # fmt: skip
    if "track" not in answers:
        return ask("track", 1, "Which accounts do you want to track? Tell me in your own words. We go through the details next.", "Text")
    if not settings.get("currency"):
        return ask("currency", 1, "In which currency do you want to see your money?", "A 3-letter code, such as USD, EUR or GBP")
    for kind, (step, text) in KIND_QUESTIONS.items():
        if kind not in answers:
            return ask(kind, step, text, ACCOUNT_FORMAT, said=answers["track"])
        for a in accounts:
            if a["kind"] == kind and (about := _about(home, a, True)):
                return ask(step=step, **about)
    if not accounts:
        return ask("bank", 2, "Sidon needs at least one account. Which account do you want to start with?",
                   ACCOUNT_FORMAT + " This saves a bank account. For another kind, run `sidon setup add KIND LIST`.")  # fmt: skip
    if not settings.get("time_zone"):
        return ask("time_zone", 4, "In which city or time zone do you live? It decides on which day a month ends.", "A name such as Europe/Oslo")
    for key, text, form in (
        ("income", "Which income do you receive regularly, how much and how often?",
         f'A JSON list, or []. Each: {{"name": "...", "amount": "1200.00", "every": one of {list(EVERY)}}}'),
        ("bills", "Which bills do you pay regularly? Give the name, the amount and the day of the month.",
         'A JSON list, or []. Each: {"name": "...", "amount": "30.00", "every": "month", "day": 5, "match": "text on the statement, if known"}'),
    ):  # fmt: skip
        if key not in answers:
            now = [f"{x['name']}: {money.show(x['amount'], home.currency)} every {x['every']}" for x in home.load("money")[key]]
            return ask(key, 4, text, form, **({"saved_before": now} if now else {}))

    records = intake.store(home).values()
    with_statement = {r["account"] for r in records}
    waiting = [a for a in accounts if a["source"] == "statements" and a["id"] not in with_statement
               and a["id"] not in answers.get("skipped", [])]  # fmt: skip
    in_inbox = [p.name for p in intake.waiting(home)]
    if waiting and not in_inbox:
        return ask("statements", 5, "Please drop all your statements in 1 place, as PDF or CSV files. The order and the file names do not matter. "
                   "I find out which account each file belongs to. I need files for: " + ", ".join(a["name"] for a in waiting) + ".",
                   f"Put the files in {home.inbox}, then run `sidon sort`. "
                   'If the user has no statement for an account now: {"skip": ["account-id"]}',
                   accounts=[a["id"] for a in waiting])  # fmt: skip
    if in_inbox:
        return ask("readers", 6, "I sort your files now. Then I build and test a reader for each new statement layout.",
                   "Nothing from the user, except a choice that `sidon sort` asks for. Run `sidon sort`, then `sidon read`. "
                   "For each problem, build or fix a reader (see the reader skill). If a reader reads other files of the same layout, and only 1 file "
                   "does not add up, that file is wrong: the user asks the bank for a new one, or leaves it out. "
                   'If the user decides to leave a file out: {"leave_out": ["file name"]}',
                   files=in_inbox, problems=intake.problems(home), readers=sorted(load_readers(home)))  # fmt: skip
    for a in accounts:
        if a["source"] == "statements" and (about := _about(home, a, False)):
            return ask(step=7, **about)
    pending = proposals(home)
    finished = answers.get("finished") and not pending
    missing = [] if finished else intake.coverage(home)
    seen = answers.get("missing_seen")
    now = [] if finished else sorted(m["text"] for m in missing) + interview.gaps(home)
    if now and seen != now:
        return ask("missing", 7, "This is what is missing. Do you want to add it now, or continue without it?",
                   '"continue". Or add files to the inbox and run `sidon sort`. A detail: `sidon account ID rate 19.9`', missing=now)  # fmt: skip
    if not passcode.ready(home):
        return ask("passcode", 8, "Now you create a 10-digit passcode for your dashboard. Do not write it in this chat.",
                   "See the passcode part of the setup skill. Never ask for the passcode in the chat.", state=passcode.state(home))  # fmt: skip
    if pending:
        read = interview.from_statements(home)
        text = "These are your starting balances, and the details that I found on your statements. Are they correct?" if read else "These are your starting balances. Are they correct?"
        return ask("opening", 8, text, '"approve", or {"account-id": {"amount": "...", "date": "YYYY-MM-DD"}} to correct one, and then "approve"'
                   + (". A detail: `sidon account ID limit 2000.00`" if read else ""),
                   balances=pending, **({"details": read} if read else {}))  # fmt: skip
    if not any(a.get("opening") for a in accounts):
        return ask("statements", 5, "Sidon needs a statement or a typed balance for at least one account.", f"Put files in {home.inbox}")
    if not home.dashboard.exists():
        return ask("dashboard", 8, "I create your first dashboard now.", "Nothing from the user. Run `sidon refresh`.")
    if not finished:
        state = home.load("setup")
        state["answers"]["finished"] = True
        home.save("setup", state)
    more = {"suggest": found} if (found := app.suggestion(home)) else {}
    return {"id": "done", "step": 8, "step_name": STEPS[8], "of": 8, "ask": "The setup is complete.", "answer_form": "", **more}


def _about(home: Home, account: dict[str, Any], first: bool) -> dict[str, Any]:
    """The next question about 1 account, before or after its statements."""
    left = [] if account.get("closed") else interview.left(home, account, first)
    if not left:
        return {}
    field, total, text = left[0], len(interview.now(home, account, first)), interview.text_for(account, left[0])
    if account.get("currency") and field == "balance":
        text += f" Give the value in {home.currency}, because Sidon adds up 1 currency."
    return {"key": f"about:{account['id']}:{field}", "text": text, "form": f"{interview.FORMS[field]}. {DETAIL_FORMAT}", "account": account["id"], "field": field,
            "number": f"{total - len(left) + 1} of {total} about {account['name']}", "next": {f: interview.WORDS[f] for f in left[1:]}}  # fmt: skip


def proposals(home: Home) -> list[dict[str, Any]]:
    """A starting balance for each account that has data but no approved start."""
    state = home.load("setup")
    changed, skipped = state.get("openings", {}), state["answers"].get("skipped", [])
    out = []
    for a in home.load("accounts"):
        if a.get("opening"):
            continue
        mine = sorted((r for r in intake.store(home).values() if r["account"] == a["id"]), key=lambda r: r["start"])
        typed = sorted((b for b in home.load("balances") if b["account"] == a["id"]), key=lambda b: b["date"])
        if a["id"] in changed:
            start = changed[a["id"]]
            why = "you corrected it"
        elif mine and mine[0]["opening"] is None:
            start = {"date": mine[0]["end"], "amount": mine[0]["closing"]}
            why = f"closing balance of the statement from {day_name(mine[0]['start'])}"
        elif mine:
            start = {"date": day_shift(mine[0]["start"], -1), "amount": mine[0]["opening"]}
            why = f"opening balance of the statement from {day_name(mine[0]['start'])}"
        elif typed:
            start = {"date": typed[0]["date"], "amount": typed[0]["amount"]}
            why = TYPED
        elif a["id"] in skipped and "balance" in a.get("details", {}):
            start = a["details"]["balance"]
            why = "you typed it, and there is no statement yet"
        else:
            continue
        out.append({"account": a["id"], "name": a["name"], "owed": is_liability(a), **start,
                    "shown": money.show(start["amount"], home.currency), "why": why, **_compared(home, a, mine)})  # fmt: skip
    # The net worth starts in the first month in which every account has a balance. 1 typed value of today can hide all earlier months.
    first = min((of(p["date"]) for p in out if p["why"] != TYPED), default="")
    for p in out:
        if p["why"] == TYPED and first and between(first, of(p["date"]))[2:]:
            p["note"] = (f"The net worth starts only in {month_name(of(p['date']))}, because this is the oldest value of {p['name']}. If the user knows an older value, "
                         f"such as from {day_name(min(q['date'] for q in out))}, save it first: `sidon balance {p['account']} AMOUNT DATE`.")  # fmt: skip
    return out


def _compared(home: Home, account: dict[str, Any], mine: list[dict[str, Any]]) -> dict[str, str]:
    """The balance that the user typed in the interview, next to the balance on the statements for the same day."""
    said = account.get("details", {}).get("balance")
    record = next((r for r in mine if said and r["opening"] is not None and r["start"] <= said["date"] <= r["end"]), None)
    if not said or not record:
        return {}
    there = record["opening"] + sum(x["change"] for x in record["lines"] if x["posted"] <= said["date"])
    if there == said["amount"]:
        return {}
    return {"note": f"For {day_name(said['date'])} you said {money.show(said['amount'], home.currency)}. The statements give "
                    f"{money.show(there, home.currency)}. A payment that was still on its way can explain this. Sidon uses the statements."}  # fmt: skip


def add_accounts(home: Home, kind: str, items: Any) -> list[str]:
    if kind not in ASSET_KINDS + LIABILITY_KINDS:
        raise SidonError(f"{kind!r} is not a kind of account. Kinds: {', '.join(ASSET_KINDS + LIABILITY_KINDS)}.")
    if not isinstance(items, list):
        raise SidonError("Give a list of accounts, or [].")
    accounts = home.load("accounts")
    taken = {a["id"] for a in accounts}
    names = {a["name"].casefold() for a in accounts}
    new, details = [], {}
    for item in items:
        name = interview.no_number(_name(item))
        item = dict(item) if isinstance(item, dict) else {}
        if "date" in item:  # The date belongs to the balance.
            old = item.get("balance")
            if old is None or (isinstance(old, dict) and old.get("date") not in (None, item["date"])):
                raise SidonError(f'The date {item["date"]!r} has no balance. Write: {{"name": "{name}", "balance": {{"amount": "100.00", "date": "YYYY-MM-DD"}}}}.')
            item["balance"] = {"amount": old.get("amount") if isinstance(old, dict) else old, "date": item.pop("date")}
        if wrong := sorted(set(item) - {"name", "source", "currency", *interview.WORDS}):
            raise SidonError(f"{wrong[0]!r} is not a detail of an account. Details: name, source, currency, {', '.join(interview.WORDS)}.")
        if name.casefold() in names:
            raise SidonError(f"There is already an account with the name {name!r}. Give this one another name.")
        source = item.get("source") or ("manual" if kind in ("property", "other-asset", "other-debt") else "statements")
        if source not in ("statements", "manual"):
            raise SidonError('"source" must be "statements" or "manual".')
        if str(item.get("currency") or home.currency).upper() != home.currency:
            source = "manual"  # Sidon adds up 1 currency. The user types the value of this account in it.
        base = key = slug(name)
        number = 2
        while key in taken:
            key, number = f"{base}-{number}", number + 1
        taken.add(key)
        names.add(name.casefold())
        new.append({"id": key, "name": name, "kind": kind, "source": source, "opening": None})
        details[key] = interview.checked(home, {f: item[f] for f in interview.WORDS if f in item})
        interview.check_type(kind, details[key].get("type"))
        if source == "manual" and item.get("currency"):
            new[-1]["currency"] = str(item["currency"]).upper()
    # Every item is right, so now it can be saved.
    home.save("accounts", accounts + new)
    for key, given in details.items():
        interview.keep(home, key, given)
    return [a["id"] for a in new]


def _name(item: Any) -> str:
    """The name of an account, an income or a bill. A text alone is a name."""
    value = item.get("name") if isinstance(item, dict) else item
    name = " ".join(str(value).split()) if isinstance(value, (str, int)) else ""
    if not name:
        raise SidonError(f'Each item needs a name, such as {{"name": "..."}}. This one has none: {item!r}.')
    return name


def amount(home: Home, value: Any) -> int:
    intake.need_currency(home)
    try:
        return money.parse(value, home.currency)
    except money.NotMoney as exc:
        raise SidonError(f"Sidon cannot read the amount. {exc}") from exc


def day(home: Home, value: Any) -> str:
    from datetime import date

    try:
        out = date.fromisoformat(str(value)).isoformat()
    except ValueError as exc:
        raise SidonError(f"{value!r} is not a date. Write it as YYYY-MM-DD.") from exc
    # Before the user gives a time zone, it can be tomorrow already where the user lives.
    if out > (home.today() if home.settings.get("time_zone") else day_shift(home.today(), 1)):
        raise SidonError(f"{out} is in the future.")
    return out


def type_balance(home: Home, account_id: str, value: Any, on: Any, sure: bool = False) -> None:
    """A balance that the user types, for an account without statements. `sure`: the user said yes to a strange one."""
    account = home.account(account_id)
    typed, date = amount(home, value), day(home, on)
    if account["source"] != "manual":
        last = max((r["end"] for r in intake.store(home).values() if r["account"] == account_id), default="9999")
        if typed or not account.get("closed") or date <= last:
            raise SidonError(f"{account['name']} uses statements, so its balance comes from them. Add a newer statement."
                             + (f" It is closed, so you can also say that nothing is left: 0, on a day after {day_name(last)}." if account.get("closed") else ""))  # fmt: skip
    if not sure and account["source"] == "manual" and (question := plausible.doubt(home, account, typed, date)):
        raise SidonError(f"Sidon saved nothing yet. Ask the user: {question} If it is right, run the same command again with `--sure`.")
    interview.save_balance(home, account_id, typed, date)


def _money_list(home: Home, items: Any, bill: bool) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        raise SidonError("Give a list, or [].")
    out = []
    for item in items:
        name = _name(item)
        if not isinstance(item, dict) or item.get("amount") is None:
            raise SidonError(f"{name} needs an amount.")
        every = item.get("every", "month")
        if every not in EVERY:
            raise SidonError(f'"every" must be one of {", ".join(EVERY)}.')
        row = {"name": name, "amount": abs(amount(home, item["amount"])), "every": every}
        if bill:
            day_number = item.get("day", 1)
            if not re.fullmatch(r"[1-9]|[12][0-9]|3[01]", str(day_number)):
                raise SidonError(f"The day of {name} must be a number from 1 to 31.")
            row |= {"day": int(day_number), "match": str(item.get("match") or name)}
        out.append(row)
    return out


def answer(home: Home, value: Any) -> dict[str, Any]:
    """Save the answer to the current question and return the next question."""
    current = question(home)
    try:
        _apply(home, current, value)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
        if isinstance(exc, SidonError):
            raise
        raise SidonError(f"The answer has the wrong form, so Sidon saved nothing. The form is: {current['answer_form']}") from exc
    return question(home)


def _names(value: Any, key: str) -> list[str]:
    """The names in an answer such as {"skip": ["savings"]}. One name alone is fine too."""
    found = value.get(key) if isinstance(value, dict) else None
    return [found] if isinstance(found, str) else list(found or [])


def _apply(home: Home, current: dict[str, Any], value: Any) -> None:
    """Check the full answer first and then save it, so a wrong answer changes nothing."""
    key = current["id"]
    state = home.load("setup")
    answers = state["answers"]
    word = value.strip().casefold() if isinstance(value, str) else ""
    if key in KIND_QUESTIONS:
        add_accounts(home, key, value)
        answers[key] = "answered"
    elif key == "track":
        if value is None or not str(value).strip():
            raise SidonError("Write which accounts you want to track.")
        answers["track"] = str(value).strip()
    elif key == "currency":
        code = str(value).strip().upper()
        if code not in money.CODES:
            raise SidonError(f"{value!r} is not a currency code. Use the 3-letter code, such as USD, EUR or JPY.")
        home.save("settings", home.settings | {"currency": code})
    elif key == "time_zone":
        if str(value) not in available_timezones():
            raise SidonError(f"{value!r} is not a time zone name. An example is Asia/Tokyo.")
        home.save("settings", home.settings | {"time_zone": str(value)})
    elif key in ("income", "bills"):
        saved = home.load("money")
        saved[key] = _money_list(home, value, key == "bills")
        home.save("money", saved)
        answers[key] = "answered"
    elif key.startswith("about:"):
        interview.answer(home, current["account"], current["field"], value)
    elif key == "statements":
        skip = _names(value, "skip")
        if not skip:
            raise SidonError('Add files to the inbox and run `sidon read`, or skip an account: {"skip": ["account-id"]}.')
        for account_id in skip:
            home.account(account_id)
        answers["skipped"] = sorted({*answers.get("skipped", []), *skip})
    elif key == "readers":
        names = _names(value, "leave_out")
        if not names:
            wrong = [f"{n}: {t}" for n, t in intake.problems(home).items() if n in current["files"] and "do not add up" in t]
            if wrong:
                raise SidonError(" ".join(wrong) + " If the reader reads other files of this layout, the numbers in this file do not agree. "
                                 'Ask the bank for a new file, or leave it out: {"leave_out": ["file name"]}.')  # fmt: skip
            raise SidonError('Build a reader and run `sidon read`, or leave a file out: {"leave_out": ["file name"]}.')
        for name in names:
            if name not in current["files"]:
                raise SidonError(f"{name!r} is not in the inbox. Files there: {', '.join(current['files'])}.")
        for name in dict.fromkeys(names):
            _leave_out(home, name)
        answers["left_out"] = sorted({*answers.get("left_out", []), *names})
        home.save("setup", state)
        intake.read_inbox(home)
    elif key == "missing":
        if word != "continue":
            raise SidonError('Say "continue", or add the files first and run `sidon read`.')
        answers["missing_seen"] = current["missing"]
    elif key == "opening":
        if word == "approve":
            for row in current["balances"]:
                home.update_account(row["account"], opening={"date": row["date"], "amount": row["amount"]})
            home.dashboard.unlink(missing_ok=True)
        elif isinstance(value, dict) and value:
            for account_id in value:
                if home.account(account_id).get("opening"):
                    raise SidonError(f"The starting balance of {account_id} is already approved.")
            changed = {i: {"amount": amount(home, row["amount"]), "date": day(home, row["date"])} for i, row in value.items()}
            state["openings"] = state.get("openings", {}) | changed
        else:
            raise SidonError(f"Say \"approve\", or give the corrected balances. The form is: {current['answer_form']}")
    elif key == "done":
        raise SidonError("The setup is complete, so there is no question to answer. To add an account, run `sidon setup add KIND LIST`.")
    else:
        raise SidonError(f"This step does not take an answer. {current['answer_form']}")
    home.save("setup", state)


def _leave_out(home: Home, name: str) -> None:
    """Move a file aside. An older file with the same name stays."""
    aside = home.path / "left-out"
    aside.mkdir(exist_ok=True)
    (home.inbox / name).replace(intake.free(aside / name))


def again(home: Home, key: str) -> dict[str, Any]:
    """Ask a question of the setup again, because the first answer was wrong or is out of date."""
    state = home.load("setup")
    if key not in state["answers"] and key not in ("currency", "time_zone"):
        raise SidonError("That question has no answer yet. Run `sidon setup`.")
    if key in ("income", "bills"):
        del state["answers"][key]
        home.save("setup", state)
    elif key == "time_zone":
        home.save("settings", home.settings | {"time_zone": None})
    elif key == "currency":
        used = any(a.get("opening") or any(isinstance(v, (int, dict)) for v in a.get("details", {}).values()) for a in home.load("accounts"))
        if used or intake.store(home) or home.load("balances") or any(home.load("money").values()):
            raise SidonError("Amounts are saved already, so the currency cannot change. Start a new copy of Sidon for another currency.")
        home.save("settings", home.settings | {"currency": None})
    else:
        raise SidonError("Only these can be asked again: income, bills, time_zone, currency. For an account, run `sidon account ID`.")
    return question(home)


def change_account(home: Home, account_id: str, field: str, given: list[str]) -> str:
    """Correct 1 thing about an account. Returns what happened, in plain words."""
    account, value = home.account(account_id), " ".join(given).strip()
    if field == "remove":
        used = [n for n, spec in load_readers(home).items() if spec["account"] == account_id]
        if used or any(r["account"] == account_id for r in intake.store(home).values()):
            raise SidonError(f"{account['name']} has statements or a reader, so it stays in the history. If it is closed, run `sidon account {account_id} closed DATE`.")
        home.save("accounts", [a for a in home.load("accounts") if a["id"] != account_id])
        home.save("balances", [b for b in home.load("balances") if b["account"] != account_id])
        return f"{account['name']} is not in Sidon any more."
    if not value:
        raise SidonError(f"Give the new value: `sidon account {account_id} {field} VALUE`.")
    if field == "name":
        name = interview.no_number(_name(value))
        if any(a["name"].casefold() == name.casefold() and a["id"] != account_id for a in home.load("accounts")):
            raise SidonError(f"There is already an account with the name {name!r}.")
        home.update_account(account_id, name=name)
    elif field == "closed":
        home.update_account(account_id, closed=None if value.casefold() == "no" else day(home, value))
    elif field == "new":
        # Before its first balance, a new account counts as 0. For an old account, nobody knows that.
        if value.casefold() not in ("yes", "no"):
            raise SidonError(f"Was {account['name']} opened when its first balance starts? Write yes or no: `sidon account {account_id} new yes`.")
        home.update_account(account_id, new=value.casefold() == "yes" or None)
    elif field == "kind":
        side = next(s for s in (ASSET_KINDS, LIABILITY_KINDS) if account["kind"] in s)
        if value not in side:
            raise SidonError(f"The kind of {account['name']} can be: {', '.join(side)}. For the other side, remove it and add it again.")
        home.update_account(account_id, kind=value)
    elif field == "source":
        if value not in ("statements", "manual"):
            raise SidonError('"source" must be "statements" or "manual".')
        home.update_account(account_id, source=value)
    elif field == "start":
        # The user approves the new starting balance in the setup, like the first one.
        state = home.load("setup")
        state.setdefault("openings", {}).pop(account_id, None)
        if value.casefold() != "again":
            if len(given) != 2:
                raise SidonError(f"Give the amount and the date: `sidon account {account_id} start 1200.00 2031-05-31`. Or `start again`.")
            state["openings"][account_id] = {"amount": amount(home, given[0]), "date": day(home, given[1])}
        home.save("setup", state)
        home.update_account(account_id, opening=None)
        return "Run `sidon setup` now. It shows the new starting balance, and the user approves it. Until then, this account does not count."
    elif field == "balance":
        if account["source"] != "manual":
            raise SidonError(f"{account['name']} uses statements, so its balance comes from them. Add a newer statement.")
        raise SidonError(f"Run `sidon balance {account_id} AMOUNT DATE`.")
    elif field == "rate" and value.casefold() == "keep":
        if not (typed := account.get("details", {}).get("rate")):
            raise SidonError(f"{account['name']} has no typed interest rate.")
        home.update_account(account_id, rate_is_right=typed)
        return f"Saved: {typed}% is right. Sidon does not ask again."
    elif field == "rate" and value.casefold() == "calculated":
        if not (found := rates.calculated(account, [r for r in intake.store(home).values() if r["account"] == account_id])):
            raise SidonError(f"The statements of {account['name']} do not show enough interest to calculate the rate. Type the value.")
        home.update_account(account_id, details={f: v for f, v in account.get("details", {}).items() if f != "rate"},
                            from_statements=[f for f in account.get("from_statements", []) if f != "rate"], rate_is_right=None)  # fmt: skip
        return f"Saved: Sidon uses about {found}%, from the interest on the statements. Run `sidon refresh` to use it."
    elif value.casefold() in interview.FROM_FILE and field in interview.WORDS:
        details = {f: v for f, v in account.get("details", {}).items() if f != field}
        home.update_account(account_id, details=details)
        interview.refill(home, account_id)
        if field not in home.account(account_id)["details"]:
            home.update_account(account_id, details=account.get("details", {}))
            raise SidonError(f"No statement of {account['name']} prints the {interview.WORDS[field]} clearly. Type the value.")
    else:
        interview.keep(home, account_id, interview.checked(home, {field: value}))
    return "Saved. Run `sidon refresh` to use it."


def add_later(home: Home, kind: str, items: Any) -> dict[str, Any]:
    """Add an account after the setup. The next question starts the same steps for it."""
    if "track" not in home.load("setup")["answers"]:
        raise SidonError("The setup has not started. Run `sidon setup`.")
    add_accounts(home, kind, items)
    return question(home)


__all__ = ["MARKET_KINDS", "add_later", "again", "answer", "change_account", "question"]
