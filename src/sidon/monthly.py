# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The monthly check of the accounts: is the statement of each account there?

A person can forget a statement, open an account, or close one. No number shows that, so Sidon asks. It learns the rhythm of
each account from its statements: a card has 1 each month, and a retirement plan can have 1 each quarter. A month closes only
when each question has an answer, and "it comes later" is an answer too."""

from __future__ import annotations

from datetime import date
from statistics import median
from typing import Any

from .home import MARKET_KINDS, Home, SidonError, is_liability, read_json, write_json
from .months import day_name, day_shift, last_day, name, of, shift

FILE = "checks.json"
#: A bank needs some days after the end of a statement to send it.
WAIT = 7
#: The value of these changes slowly. A new value 1 time a year is enough.
SLOW = ("property", "other-asset")
#: The account is closed, and nobody knows since when.
UNKNOWN = "0000-00-00"
HERE, MISSING, LATER, NOT_YET, NONE, CLOSED = "here", "missing", "comes later", "not due yet", "no statement", "closed"
HOW = ('Ask the user these questions. Then add the files, or give the answers and close again: `sidon close {month} --accounts \'{{"account-id": "later", "new": "no"}}\'`. '
       'Answers for an account: "later" (the statement comes later), "none" (the bank sends no statement for this time), "closed 2031-06-17" (the last day of the account), '
       'or "same" (a value that you type did not change). For "new": "no", or add the new account first with the skill setup.')  # fmt: skip


def answers(home: Home) -> dict[str, dict[str, str]]:
    """What the user said, for each month and each account."""
    return read_json(home.data / FILE, {})


def closed_on(account: dict[str, Any]) -> str:
    """The last day of a closed account, or an empty text."""
    day = account.get("closed")
    return day if isinstance(day, str) else UNKNOWN if day else ""


def silent(home: Home, account_id: str) -> str:
    """The last day for which the user said that the bank sends no statement."""
    return max((last_day(m) for m, said in answers(home).items() if said.get(account_id) == "none"), default="")


def _chosen(record: dict[str, Any]) -> bool:
    """The user chose the dates of this file, so it has no rhythm. A PDF of the bank keeps its rhythm, also if the user typed its dates."""
    return bool(record.get("typed_balance") or not str(record.get("name", "")).lower().endswith(".pdf"))


def rhythm(records: list[dict[str, Any]]) -> int:
    """How many months 1 statement covers. The last 4 statements of the bank show it."""
    days = [(date.fromisoformat(r["end"]) - date.fromisoformat(r["start"])).days + 1 for r in records if not _chosen(r)][-4:]
    return min(max(round(median(days) / 30.4), 1), 12) if days else 1


def _next(day: str, months: int, chosen: bool) -> str:
    """The last day of the statement after the one that ends on this day. A download that the user makes goes to the end of a month."""
    if chosen:
        return last_day(of(day_shift(day, 1)))
    month = shift(of(day), months)
    return last_day(month) if day == last_day(of(day)) else min(last_day(month), f"{month}{day[7:]}")


def absent(records: list[dict[str, Any]], until: str) -> list[tuple[str, str]]:
    """The first and the last day of each statement that must be there until this day, and is not."""
    if not records:
        return []
    rows, months, out = sorted(records, key=lambda r: (r["start"], r["end"])), rhythm(records), []
    reach, before = rows[0]["end"], rows[0]
    for r in rows[1:]:
        stop = day_shift(r["start"], -1)
        # A file with chosen dates can leave out quiet days. The dates of a bank do not have a hole of most of a period.
        while not (_chosen(r) or _chosen(before)) and stop > day_shift(reach, round(18 * months)):
            end = min(_next(reach, months, False), stop)
            out.append((day_shift(reach, 1), end))
            reach = end
        if r["end"] >= reach:
            reach, before = r["end"], r
    chosen = _chosen(before) and bool(before.get("typed_period") or before.get("typed_balance"))
    while (end := _next(reach, months, chosen)) <= until:
        out.append((day_shift(reach, 1), end))
        reach = end
    return out


def text(account: dict[str, Any], lost: list[tuple[str, str]]) -> str:
    """The question about the statements that are not there."""
    if len(lost) == 1:
        what = f"the statement for {day_name(lost[0][0])} to about {day_name(lost[0][1])} is not there"
    else:
        what = f"{len(lost)} statements are not there, from {day_name(lost[0][0])} to about {day_name(lost[-1][1])}"
    return f"{account['name']}: {what}. Did you forget it, does it come later, or is the account closed?" if len(lost) == 1 else \
        f"{account['name']}: {what}. Did you forget them, do they come later, or is the account closed?"  # fmt: skip


def overdue(home: Home, account: dict[str, Any], records: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """The statements that must be there today."""
    quiet = silent(home, account["id"])
    return [x for x in absent(records, day_shift(home.today(), -WAIT)) if x[1] > quiet]


def old_value(home: Home, account: dict[str, Any], typed: list[str], until: str) -> str:
    """The question about a typed value that is too old on this day, or an empty text. `typed`: the days of its values."""
    newest = max(typed)
    if last_day(shift(of(newest), 12 if account["kind"] in SLOW else 1)) > until:
        return ""
    what = "How much do you owe on it" if is_liability(account) else "What is its value" if account["kind"] in MARKET_KINDS else "How much is in it"
    return f"{account['name']}: the newest value is from {day_name(newest)}. {what} now, or did it not change? Or is the account closed?"


def after_the_end(home: Home, account: dict[str, Any], records: list[dict[str, Any]], shown: Any) -> str:
    """What does not fit for a closed account, or an empty text. The last payment can come after the last statement, so the
    balance of the tracker counts, and not only the one that the last statement prints."""
    day = closed_on(account)
    if not day or not records:
        return ""
    newest = max(records, key=lambda r: r["end"])
    if day != UNKNOWN and newest["start"] > day:
        return f"{account['name']}: it is closed since {day_name(day)}, but a statement until {day_name(newest['end'])} is there. Is it open again?"
    known = [row[account["id"]]["amount"] for row in read_json(home.data / "tracker.json", {}).get("balances", {}).values() if account["id"] in row]
    if left := known[-1] if known else newest["closing"]:
        owes = is_liability(account)
        return (f"{account['name']}: it is closed, but {shown(left)} still {'counts as debt' if owes else 'counts as money'}. Add its last statement, or say which line {'paid it' if owes else 'got it'} "
                f"with `sidon rule TEXT --account {account['id']}`. If no account in Sidon shows it: `sidon balance {account['id']} 0 DAY`, with the day when it was closed.")  # fmt: skip
    return ""


def look(home: Home, month: str, records: list[dict[str, Any]] | None = None) -> list[dict[str, str]]:
    """Each account of this month, with its state and the question if something is missing."""
    from .intake import store  # It imports this module.

    records = list(store(home).values()) if records is None else records
    first, last, said = f"{month}-01", last_day(month), answers(home).get(month, {})
    balances, out = home.load("balances"), []
    for a in home.load("accounts"):
        mine = [r for r in records if r["account"] == a["id"]]
        typed = [b["date"] for b in balances if b["account"] == a["id"]] if a["source"] == "manual" else []
        begins = min([*typed, *(r["start"] for r in mine)], default="")
        end = closed_on(a)
        if begins > last or (end and end < first and begins):
            continue  # It was not open in this month.
        ask, reach = "", max((r["end"] for r in mine), default="")
        if end and end <= last:
            state, note = CLOSED, f"Since {day_name(end)}" if end != UNKNOWN else "The day is not known"
        elif a["source"] == "manual":
            ask = old_value(home, a, typed, last) if typed else f"{a['name']}: there is no value yet. How much is it?"
            state, note = (MISSING if ask else HERE), f"Value of {day_name(max(typed))}" if typed else "No value yet"
        elif not mine:
            ask = f"{a['name']}: there is no statement yet. Did you forget it, does it come later, or is the account closed?"
            state, note = MISSING, "No statement yet"
        else:
            quiet = silent(home, a["id"])
            lost = [x for x in absent(mine, last) if x[1] > quiet]
            ask = text(a, lost) if lost else ""
            state = MISSING if lost else NONE if reach < last <= quiet else NOT_YET if reach < first else HERE
            note = f"Statements until {day_name(reach)}" + (". The next one has the rest of the month" if state == HERE and reach < last else ". The next one has this month" if state == NOT_YET else "")
        if ask and said.get(a["id"]) == "later":
            state, ask = LATER, ""
        out.append({"account": a["id"], "name": a["name"], "state": state, "note": note} | ({"ask": ask} if ask else {}))
    return out


def questions(home: Home, month: str) -> list[str]:
    """What the user must answer before this month closes."""
    out = [row["ask"] for row in look(home, month) if "ask" in row]
    # For an older month, the list of accounts already has everything that the user opened since then.
    if month == shift(of(home.today()), -1) and answers(home).get(month, {}).get("new") != "no":
        out.append(f"Did you open a new account, a card or a loan in {name(month)}?")
    return out


def answer(home: Home, month: str, given: Any) -> None:
    """Save what the user said about the accounts of this month."""
    from . import interview, setup_flow  # They import modules that import this one.

    if not isinstance(given, dict):
        raise SidonError('Give the answers with the id of each account, such as {"juniper-card": "later", "new": "no"}.')
    accounts = {a["id"]: a for a in home.load("accounts")}
    said, todo = {}, []
    for key, value in given.items():
        word = " ".join(str(value).split()).casefold()
        if key == "new":
            if word != "no":
                raise SidonError('If there is a new account, add it first with the skill `setup`. Then answer {"new": "no"}.')
            said[key] = word
            continue
        if key not in accounts:
            raise SidonError(f"There is no account {key!r}. Accounts: {', '.join(accounts)}.")
        account = accounts[key]
        if word.startswith("closed"):
            if not (on := word.removeprefix("closed").strip(" :")):
                raise SidonError(f'When was {account["name"]} closed? Give the last day too, such as "closed 2031-06-17".')
            todo.append((setup_flow.change_account, (home, key, "closed", [setup_flow.day(home, on)])))
        elif word == "same" and account["source"] == "manual":
            rows = sorted((b for b in home.load("balances") if b["account"] == key), key=lambda b: b["date"])
            if not rows or rows[-1]["date"] > last_day(month):
                raise SidonError(f"{account['name']} has no value before {day_name(last_day(month))} that can stay the same. Type its balance.")
            todo.append((interview.save_balance, (home, key, rows[-1]["amount"], last_day(month))))
        elif word == "later" or (word == "none" and account["source"] != "manual"):
            said[key] = word
        else:
            ways = '"same", "later"' if account["source"] == "manual" else '"later", "none"'
            raise SidonError(f'{value!r} is not an answer for {account["name"]}. Answers: {ways} or "closed YYYY-MM-DD".')
    # Every answer is right, so now they can be saved.
    for do, args in todo:
        do(*args)
    if said:
        known = answers(home)
        write_json(home.data / FILE, known | {month: known.get(month, {}) | said})
