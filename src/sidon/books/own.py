# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Money that stays with the user although no word says "transfer": a payment to a card, or money to and from a fund.

Also the last entries of an account that is closed. Its last payment is on no statement, because no statement follows."""

from __future__ import annotations

from datetime import date, timedelta
from itertools import groupby
from typing import Any

from . import chart
from .entry import Entry, Posting
from .loans import plain

PAYS = {"PAYMENT", "PAYMENTS", "PMT", "PYMT", "EPAY", "EPAYMENT", "AUTOPAY", "BILLPAY"}
PAYS_PAIRS = (" E PAY ", " AUTO PAY ", " BILL PAY ")
#: Words that end in "card" and are not a credit card of the user.
OTHER_CARDS = {k + "CARD" for k in ("GIFT", "DEBIT", "BANK", "TIME", "POST", "HEALTH", "SCORE", "FLASH", "PHONE", "ID")}
#: The user buys this from a company, also when the company keeps money of the user.
BOUGHT = {"FEE", "FEES", "PREMIUM", "PREMIUMS", "INSURANCE", "POLICY", "POLICIES", "BILL", "TAX", "TAXES", "MEMBERSHIP", "SUBSCRIPTION", "INTEREST", "DIVIDEND", "DIVIDENDS", "TUITION"}
#: What stands in front of the last digits of an account, and the kinds of account that are at a bank.
BEFORE_DIGITS = ("ENDING", "ENDING IN", "ENDING WITH", "ACCT", "ACCOUNT", "CARD", "LOAN", "CHK", "CHECKING", "SAV", "SAVINGS")
AT_A_BANK = {"CHK", "CHECKING", "SAV", "SAVINGS"}
LAST_DAYS = 45
ZERO_LINE, ZERO_WORDS = "+closed", "Closed with a balance of 0"


def pays(text: str) -> bool:
    said = plain(text)
    return bool(PAYS & set(said.split())) or any(p in said for p in PAYS_PAIRS)


def meant(text: str, real: chart.Real, accounts: dict[str, chart.Real]) -> set[str]:
    """The other accounts that the text means without doubt. 1 word, such as "Savings", is too short for a name, and a bank
    with 2 accounts of the user can mean each of them."""
    said, out = plain(text), set()
    for other in accounts.values():
        if other.id == real.id or other.home:
            continue
        long_name = len(other.name.split()) > 1 and plain(other.name).strip() and plain(other.name) in said
        only = plain(other.bank).strip() and sum(r.bank.casefold() == other.bank.casefold() for r in accounts.values()) == 1
        if long_name or (only and plain(other.bank) in said):
            out.add(other.id)
    return out


def digits(text: str) -> set[str]:
    """The last digits of an account that the text prints: "Sav ...4321", "xxxx4321" or "ending in 4321"."""
    out = set()
    for number, near in groupby(range(len(text)), lambda n: text[n].isdigit()):
        places = list(near)
        if not number or len(places) not in (3, 4):
            continue
        before = text[: places[0]].upper()
        left = before.rstrip(" .:#*X\u2022\u00b7\u2026-")
        marks, said = before[len(left) :], plain(left).rstrip() if left[-1:].isalnum() else ""
        if "\u2026" in marks or any(m * 2 in marks for m in ".*X\u2022\u00b7") or any(said.endswith(f" {w}") for w in BEFORE_DIGITS):
            out.add(text[places[0] : places[-1] + 1])
    return out


def ends_in(e: Entry, real: chart.Real, accounts: dict[str, chart.Real]) -> chart.Real | None:
    """The other account of the user with the last digits that the text prints."""
    seen = digits(e.text)
    fits = [other for other in accounts.values() if other.ending and other.ending in seen and other.id != real.id]
    return fits[0] if len(fits) == 1 else None


def rules_out(e: Entry, real: chart.Real, other: chart.Real, accounts: dict[str, chart.Real]) -> bool:
    """The text says that the other half is not in this account."""
    if goal := ends_in(e, real, accounts):
        return goal.id != other.id
    said = plain(e.text).replace(" MY ", " ").split()
    way = "TO" if e.postings[0].units < 0 else "FROM"
    return other.debt and any(a == way and b in AT_A_BANK and c not in ("CARD", "LOAN") for a, b, c in zip(said, said[1:], [*said[2:], ""], strict=False))


def keeps(e: Entry, real: chart.Real, accounts: dict[str, chart.Real], idea: str) -> bool:
    """The user still has this money: it went to a card or a fund, or it came from a fund."""
    units = e.postings[0].units
    if not units or (real.debt and not real.loan and units < 0):
        return False
    words = plain(e.text).split()
    one_word = any(w.endswith("CARD") and len(w) >= 7 and w.isalpha() and w not in OTHER_CARDS for w in words)
    if units < 0 and pays(e.text) and one_word and not idea:
        return True
    exact = ends_in(e, real, accounts)
    goals = [exact] if exact else [accounts[i] for i in meant(e.text, real, accounts)]
    if units < 0 and pays(e.text) and any(g.debt and not g.loan for g in goals):
        return True
    return any(g.market for g in goals) and idea != "Income" and not BOUGHT & set(words)


def last_sheet(real: chart.Real, sheets: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The last statement of a closed account."""
    return max(sheets, key=lambda s: (s["end"], s["start"])) if real.closed and sheets else None


def quiet_end(real: chart.Real, sheets: list[dict[str, Any]]) -> tuple[str, str] | None:
    """The days after the last statement of a closed account, when its last money can still move."""
    sheet = None if real.loan else last_sheet(real, sheets)
    if not sheet:
        return None
    end = date.fromisoformat(sheet["end"])
    return (end + timedelta(days=1)).isoformat(), (end + timedelta(days=LAST_DAYS)).isoformat()


def ends(e: Entry, payer: chart.Real, accounts: dict[str, chart.Real], by_account: dict[str, list[dict[str, Any]]]) -> str:
    """The closed account that this entry empties, or an empty text."""
    named, exact = set(), set()
    exactly = ends_in(e, payer, accounts)
    means = {exactly.id} if exactly else meant(e.text, payer, accounts)
    for real in accounts.values():
        days = quiet_end(real, by_account.get(real.id, []))
        if real is payer or not days or not days[0] <= e.booked <= days[1] or e.booked <= real.opening_day:
            continue
        left = last_sheet(real, by_account[real.id])["closing"]
        if real.id in means:
            named.add(real.id)
        if left and e.postings[0].units == left * real.side:
            exact.add(real.id)
    fits = named or exact
    return next(iter(fits)) if len(fits) == 1 else ""


def empty(entries: list[Entry], accounts: dict[str, chart.Real], by_account: dict[str, list[dict[str, Any]]], typed: list[dict[str, Any]]) -> list[Entry]:
    """The user says that nothing is left in a closed account. What the ledger still has there goes to the clearing account."""
    out = []
    for real in accounts.values():
        sheet = None if real.market else last_sheet(real, [s for s in by_account.get(real.id, []) if s["closing"] is not None])
        days = [b["date"] for b in typed if sheet and b["account"] == real.id and b["amount"] == 0 and b["date"] > sheet["end"]]
        if not days:
            continue
        day = min(days)
        left = sum(p.units for e in entries if e.booked <= day for p in e.postings if p.account == real.ledger)
        if left:
            out.append(Entry(day, day, ZERO_WORDS, "move", (Posting(real.ledger, -left), Posting(chart.CLEARING, left)), real.id + ZERO_LINE, f"{day}/{day}"))
    return out
