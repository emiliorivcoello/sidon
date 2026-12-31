# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The questions about each account: where it is, how much it holds, and the rules of each debt.

The answers fill the spreadsheet, the account list of both systems and the dashboard. The user can
skip each question. Sidon keeps a list of what is not known, so the user can add it later."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from . import money, rates
from .home import LIABILITY_KINDS, MARKET_KINDS, Home, SidonError, is_liability, read_json
from .months import check as month_check
from .months import name as month_name

#: What Sidon asks about each kind of account, in this order.
ASKS = {
    "bank": ("type", "institution", "balance", "rate"), "investment": ("institution", "balance"),
    "retirement": ("institution", "balance"), "property": ("type", "balance"), "crypto": ("institution", "balance"),
    "other-asset": ("balance",), "card": ("institution", "balance", "limit", "rate", "payment", "due_day"),
    "loan": ("type", "institution", "balance", "rate", "payment", "due_day", "ends"),
    "mortgage": ("institution", "balance", "rate", "payment", "due_day", "ends"),
    "other-debt": ("balance", "rate", "payment", "due_day", "ends"),
}  # fmt: skip
FORMS = {
    "type": "Text", "institution": "Text", "balance": '{"amount": "1000.00", "date": "YYYY-MM-DD"}. An amount alone means today',
    "limit": 'An amount, such as "2000.00"', "rate": 'A number in percent, such as "19.9"', "payment": 'An amount, such as "35.00"',
    "due_day": "A number from 1 to 31", "ends": "A month, such as 2039-06", "number": "The last 3 or 4 digits, never more",
}  # fmt: skip
WORDS = {
    "type": "type", "institution": "bank or company", "balance": "balance", "limit": "credit limit", "rate": "interest rate",
    "payment": "monthly payment", "due_day": "payment day", "ends": "end date", "number": "last digits of the number",
}  # fmt: skip
#: The types that Sidon shows, and other words that mean one of them.
TYPES = {
    "bank": (("checking", "savings", "cash"), "current|saving|money market|deposit|certificate"),
    "property": (("home", "land", "car", "other"), "house|apartment|flat|condo|vehicle|van|truck|boat|motorcycle|jewelry|art"),
    "loan": (("car", "studies", "personal", "other"), "auto|vehicle|student|study|education|school|home|family|consolidation|medical|business|boat|debt"),
}  # fmt: skip
#: Sidon needs these before the first statement, to know which file belongs to which account. A statement often prints the rest.
FIRST = ("type", "institution")
FROM_FILE = {"statement", "the statement", "from the statement"}
SKIP = {"skip", "unknown", "i don't know", "i don\u2019t know", "i do not know", "don't know", "not sure"}
ALL = {"skip all", "skip the rest"}


def text_for(account: dict[str, Any], field: str) -> str:
    """The question, in plain words."""
    name, kind = account["name"], account["kind"]
    if field == "type":
        return {"bank": f"What is {name}: a checking account, a savings account or cash?",
                "property": f"What is {name}: a home, land, a car or something else?"}.get(  # fmt: skip
                    kind, f"What is {name} for: a car, studies, a personal loan or something else?")
    if field == "institution":
        return f"Where do you keep {name}?" if kind == "crypto" else f"At which bank or company is {name}?"
    if field == "balance":
        what = "do you owe on" if kind in LIABILITY_KINDS else "is the value of" if kind in MARKET_KINDS else "is in"
        return f"How much {what} {name} now? If the number is from another day, tell me the date."
    if field == "payment":
        what = "is the minimum payment of" if kind == "card" else "do you pay each month for"
        return f"How much {what} {name}?"
    return {
        "limit": f"What is the credit limit of {name}?", "rate": f"What is the yearly interest rate of {name}, in percent?",
        "due_day": f"On which day of the month is the payment for {name} due?", "ends": f"In which month do you finish paying {name}?",
    }[field]  # fmt: skip


def fields(account: dict[str, Any]) -> list[str]:
    """What Sidon wants to know about this account. Cash has no bank, and only savings have a rate."""
    kind_of = str(account.get("details", {}).get("type", "")).casefold()
    out = list(ASKS[account["kind"]])
    if account["kind"] == "bank":
        if "cash" in kind_of:
            out.remove("institution")
        if "saving" not in kind_of:
            out.remove("rate")
    return out


def now(home: Home, account: dict[str, Any], first: bool) -> list[str]:
    """The questions that belong to this part of the setup. `first` is the part before the statements.

    A statement prints the balance, and often the limit, the rate and the payment. So these questions wait for it."""
    if account["source"] == "manual":
        return fields(account) if first else []
    if first:
        return [f for f in fields(account) if f in FIRST]
    return [f for f in fields(account) if f not in FIRST and not (f == "balance" and _records(home, account["id"]))]


def left(home: Home, account: dict[str, Any], first: bool | None = None) -> list[str]:
    """The questions that the user did not answer and did not skip, and that no statement answers. Without `first`, all of them."""
    done = {*account.get("details", {}), *account.get("unknown", [])}
    if account["source"] == "manual" and any(b["account"] == account["id"] for b in home.load("balances")):
        done.add("balance")
    if first is not True and "rate" not in done and rates.calculated(account, _records(home, account["id"])):
        done.add("rate")
    return [f for f in (fields(account) if first is None else now(home, account, first)) if f not in done]


def _records(home: Home, account_id: str) -> list[dict[str, Any]]:
    """The statements of an account, the oldest first."""
    rows = [r for r in read_json(home.data / "statements.json", {}).values() if r["account"] == account_id]
    return sorted(rows, key=lambda r: (r["end"], r["start"]))


def refill(home: Home, account_id: str) -> None:
    """Take the details that the statements of this account print. The newest one counts. What the user typed stays."""
    account = home.account(account_id)
    before = account.get("from_statements", [])
    details = {f: v for f, v in account.get("details", {}).items() if f not in before}
    found: dict[str, Any] = {}
    for record in _records(home, account_id):
        found |= {f: v for f, v in record.get("details", {}).items() if f not in details}
    if found or before:
        unknown = [f for f in account.get("unknown", []) if f not in found]
        home.update_account(account_id, details=details | found, unknown=unknown, from_statements=sorted(found))


def shown(home: Home, field: str, value: Any) -> str:
    """A detail in words, such as "credit limit $3,000.00"."""
    text = money.show(value, home.currency) if field in ("limit", "payment") else f"{value}%" if field == "rate" else month_name(value) if field == "ends" else str(value)
    return f"{WORDS[field]} {text}"


def from_statements(home: Home) -> list[str]:
    """What Sidon took from the statements, 1 text for each account, so that the user can check it."""
    out = []
    for a in home.load("accounts"):
        found = [shown(home, f, a["details"][f]) for f in WORDS if f in a.get("from_statements", [])]
        if found and not a.get("closed"):
            out.append(f"{a['name']}: {', '.join(found)}.")
    return out


def differs(home: Home) -> list[str]:
    """Where the newest statement prints another value than the user typed. A card can ask for another minimum payment each month."""
    out = []
    for a in home.load("accounts"):
        found: dict[str, Any] = {}
        for record in _records(home, a["id"]) if not a.get("closed") else ():
            found |= record.get("details", {})
        typed = {f: v for f, v in a.get("details", {}).items() if f not in a.get("from_statements", []) and (a["kind"], f) != ("card", "payment")}
        for f in (f for f in WORDS if f in found and typed.get(f, found[f]) != found[f]):
            if f == "rate" and Decimal(typed[f]) == Decimal(found[f]):
                continue
            out.append(f"{a['name']}: the statement prints the {shown(home, f, found[f])}. You typed {shown(home, f, typed[f]).removeprefix(WORDS[f] + ' ')}. "
                       f"To use the statement: `sidon account {a['id']} {f} statement`.")  # fmt: skip
        if "rate" not in found and not a.get("closed") and (other := rates.other(a, _records(home, a["id"]))):
            out.append(f"{a['name']}: you typed an interest rate of {typed['rate']}%. The interest on its statements shows about {other}%. Which one is right? "
                       f"For the statements: `sidon account {a['id']} rate calculated`. For the typed one: `sidon account {a['id']} rate keep`.")  # fmt: skip
    return out


def unknown(account: dict[str, Any], balance: bool = True) -> list[str]:
    """What the user skipped. The balance is not in it if Sidon has 1 from a statement or a typed value."""
    return [f for f in fields(account) if f in account.get("unknown", []) and not (balance and f == "balance")]


def gaps(home: Home) -> list[str]:
    """What the user skipped, 1 text for each account. A missing balance is in the list of missing data."""
    out = []
    for a in home.load("accounts"):
        skipped = [WORDS[f] for f in unknown(a) if not (f == "rate" and rates.calculated(a, _records(home, a["id"])))]
        if skipped and not a.get("closed"):
            names = ", ".join(skipped[:-1]) + " and " + skipped[-1] if len(skipped) > 1 else skipped[0]
            out.append(f"{a['name']}: not known yet: {names}.")
    return out


def no_number(text: str) -> str:
    """Sidon never needs a full account number, so it never saves one."""
    if re.search(r"\d(?:[ -]?\d){7,}", text):
        raise SidonError("This looks like a full account number. Sidon does not need it and does not save it. Use a short name.")
    return text


def check_type(kind: str, given: str | None) -> None:
    """A type such as "Example/City" is a mistake, and nobody sees it later. So Sidon refuses it and shows the types."""
    if given and kind in TYPES:
        shown, more = TYPES[kind]
        if not re.search(rf"\b(?:{'|'.join(shown)}|{more})", given, re.I):
            raise SidonError(f"{given!r} is not a type of {kind if kind != 'bank' else 'bank account'}. Types: {', '.join(shown)}.")


def _rate(value: Any) -> str:
    text = str(value).replace("%", "").replace(",", ".").strip()
    try:
        rate = Decimal(text)
    except InvalidOperation as exc:
        raise SidonError(f"{value!r} is not a rate. Write a number in percent, such as 19.9.") from exc
    if not rate.is_finite() or not 0 <= rate <= 1000:
        raise SidonError(f"The rate {value} is not possible. Write a number in percent, such as 19.9.")
    return f"{rate:f}"


def clean(home: Home, field: str, value: Any) -> Any:
    """The value in the form that Sidon saves, or an error that says what is wrong."""
    from .setup_flow import amount, day  # It imports this module.

    if field in ("type", "institution"):
        text = " ".join(str(value).split()) if isinstance(value, (str, int)) else ""
        if not text:
            raise SidonError(f"Write the {WORDS[field]} as text.")
        return no_number(text)
    if field == "balance":
        value = value if isinstance(value, dict) else {"amount": value}
        return {"amount": amount(home, value.get("amount")), "date": day(home, value.get("date") or home.today())}
    if field in ("limit", "payment"):
        return abs(amount(home, value))
    if field == "rate":
        return _rate(value)
    if field == "due_day":
        found = re.fullmatch(r"0?([1-9]|[12][0-9]|3[01])(?:st|nd|rd|th)?", str(value).strip().lower())
        if not found:
            raise SidonError("The payment day must be a number from 1 to 31.")
        return int(found[1])
    if field == "ends":
        return month_check(str(value).strip()[:7])
    if field == "number":
        found = re.fullmatch(r"[\W_x]*(\d{3,4})", str(value).strip(), re.I)
        if not found:
            raise SidonError("Give only the last 3 or 4 digits of the number. Sidon does not need more and does not save more.")
        return found[1]
    raise SidonError(f"{field!r} is not a detail of an account. Details: {', '.join(WORDS)}.")


def checked(home: Home, given: dict[str, Any]) -> dict[str, Any]:
    """The details in the form that Sidon saves. `None` means that the user does not know it."""
    ready = {}
    for field, value in given.items():
        if field not in WORDS:
            raise SidonError(f"{field!r} is not a detail of an account. Details: {', '.join(WORDS)}.")
        ready[field] = None if _skipped(value) else clean(home, field, value)
    return ready


def keep(home: Home, account_id: str, ready: dict[str, Any]) -> None:
    account = home.account(account_id)
    check_type(account["kind"], ready.get("type"))
    details, unknown, source = dict(account.get("details", {})), set(account.get("unknown", [])), account["source"]
    if account["kind"] == "bank" and "cash" in str(ready.get("type") or "").casefold():
        source = "manual"  # No bank sends a statement for cash.
    for field, value in ready.items():
        details.pop(field, None)
        unknown.discard(field)
        if value is None:
            unknown.add(field)
        elif field == "balance" and source == "manual":
            save_balance(home, account_id, **value)
        else:
            details[field] = value
    taken = [f for f in account.get("from_statements", []) if f not in ready]
    home.update_account(account_id, details=details, unknown=sorted(unknown), source=source, **({"from_statements": taken} if "from_statements" in account else {}))


def save_balance(home: Home, account_id: str, amount: int, date: str) -> None:
    """A balance that the user types. On the day of the starting balance, it corrects that one too."""
    rows = [b for b in home.load("balances") if (b["account"], b["date"]) != (account_id, date)]
    home.save("balances", sorted([*rows, {"account": account_id, "date": date, "amount": amount}], key=lambda b: (b["date"], b["account"])))
    if (home.account(account_id).get("opening") or {}).get("date") == date:
        home.update_account(account_id, opening={"date": date, "amount": amount})


def _skipped(value: Any, words: set[str] = SKIP) -> bool:
    return value is None or (isinstance(value, str) and value.strip().casefold().rstrip(".") in words)


def answer(home: Home, account_id: str, field: str, value: Any) -> None:
    """The answer to 1 question. The user can also answer several at once, or skip the rest."""
    if value is not None and _skipped(value, ALL):
        given = dict.fromkeys(left(home, home.account(account_id)))
    elif isinstance(value, dict) and "amount" not in value:
        given = value
    else:
        given = {field: value}
    if not given:
        raise SidonError('Give the answer, or "skip".')
    keep(home, account_id, checked(home, given))


def facts(home: Home, account: dict[str, Any], owed: int | None = None) -> list[str]:
    """Short texts for the dashboard, such as the interest rate and the part of the limit that is in use."""
    d, out = account.get("details", {}), []
    if "rate" in d:
        out.append(f"{d['rate']}% interest")
    if d.get("limit") and owed is not None:
        out.append(f"{round(100 * max(owed, 0) / d['limit'])}% of the {money.show(d['limit'], home.currency)} limit in use")
    if "due_day" in d:
        out.append(f"due on day {d['due_day']}")
    if "ends" in d:
        out.append(f"until {month_name(d['ends'])}")
    return out


def table(home: Home) -> list[dict[str, Any]]:
    """Each account with its details, for the spreadsheet and for the assistant."""
    out, read = [], {r["account"] for r in read_json(home.data / "statements.json", {}).values()}
    for a in home.load("accounts"):
        row = {"id": a["id"], "name": a["name"], "kind": a["kind"], "side": "owe" if is_liability(a) else "own", "source": a["source"]}
        if a["source"] == "manual" and (typed := [b for b in home.load("balances") if b["account"] == a["id"]]):
            row["balance"] = {k: typed[-1][k] for k in ("amount", "date")}  # The list is in the order of the dates.
        row |= a.get("details", {}) | ({"from_statements": a["from_statements"]} if a.get("from_statements") else {})
        out.append(row | {"unknown": unknown(a, "balance" in row or a["id"] in read), "closed": a.get("closed")})
    return out
