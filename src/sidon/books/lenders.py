# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Money that a lender pays out. It goes from the new debt to the accounts that got it, so it is neither income nor spending.

When the debt has a line for it, both sides meet in the clearing account. When the debt starts with the whole amount, its
other side is in the starting balance, so the deposit gets an account of its own."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from . import chart
from .entry import Entry
from .loans import DEBT_WORDS, _has, _post, plain

PAID_OUT = {"PROCEEDS", "DISBURSAL", "FUNDED", "FUNDING", "ADVANCE", "ADVANCES", "DRAWDOWN", "FINANCED", "PRINCIPAL"}
PAID_OUT_STEMS = ("DISBURSE", "ORIGINAT", "REFINANC")
KEPT_BACK = {"FEE", "FEES", "INTEREST", "CHARGE", "CHARGES", "ESCROW", "TAX", "TAXES", "INSURANCE", "LATE", "PENALTY"}
DAYS_BEFORE, DAYS_AFTER = 5, 10


def _pays_out(text: str) -> bool:
    said = plain(text)
    return any(w in PAID_OUT or (w.startswith(PAID_OUT_STEMS) and w not in PAID_OUT_STEMS[1:]) for w in said.split()) or " LOAN AMOUNT " in said or " NEW LOAN " in said


def from_a_loan(text: str) -> bool:
    """A deposit whose text says that a lender sent it."""
    return _pays_out(text) and bool(DEBT_WORDS & set(plain(text).split()))


def opening_lines(entries: list[Entry], accounts: dict[str, chart.Real]) -> set[str]:
    """For each debt that starts at 0, the line that comes first."""
    empty = {r.ledger for r in accounts.values() if r.loan and not r.opening}
    seen: dict[str, Entry] = {}
    for e in sorted((e for e in entries if e.line and e.postings[0].account in empty), key=lambda e: (e.day, e.line)):
        seen.setdefault(e.postings[0].account, e)
    return {e.line for e in seen.values()}


def raises_debt(e: Entry, real: chart.Real, opening: set[str]) -> bool:
    """The lender paid out this money. A fee also raises the debt, but nobody gets that money."""
    return real.loan and e.postings[0].units < 0 and not KEPT_BACK & set(plain(e.text).split()) and (e.line in opening or _pays_out(e.text))


def borrow(entries: list[Entry], accounts: dict[str, chart.Real], first_ideas: dict[str, str], ruled: Any) -> None:
    owner = {r.ledger: r for r in accounts.values()}
    oldest = min((r.opening_day for r in accounts.values()), default="")
    opening = opening_lines(entries, accounts)
    for debt in sorted((r for r in accounts.values() if r.loan), key=lambda r: r.id):
        paid_out = sorted((e for e in entries if e.line and e.postings[0].account == debt.ledger and not e.paired and e.kind in ("open", "move") and raises_debt(e, debt, opening)),
                          key=lambda e: (e.day, e.line))  # fmt: skip
        for e in paid_out:
            got = _receivers(entries, owner, debt, -e.postings[0].units, e.day, True, first_ideas)
            if got:
                for x in got:
                    _settle(x, chart.CLEARING)
                _post(e, sum(x.postings[0].units for x in got), ruled)
        if not paid_out and debt.opening > 0:
            start = (date.fromisoformat(debt.opening_day) + timedelta(days=1)).isoformat()
            for x in _receivers(entries, owner, debt, debt.opening, start, debt.opening_day > oldest, first_ideas):
                _settle(x, chart.LENT)
                x.toward = debt.id


def _settle(e: Entry, other: str) -> None:
    e.move(e.postings[1].account, other)
    e.kind, e.paired = "move", True


def _receivers(entries: list[Entry], owner: dict[str, chart.Real], debt: chart.Real, amount: int, day: str, new: bool, first_ideas: dict[str, str]) -> list[Entry]:
    """Who got this money: the entries that say it, or 1 entry that makes the sum exact. The lender can keep a tenth."""
    told, silent = [], []
    for e in sorted(entries, key=lambda e: (e.day, e.line)):
        real, units = owner[e.postings[0].account], e.postings[0].units
        if not e.line or e.paired or e.kind not in ("open", "move") or units <= 0 or real is debt or real.market or e.toward not in ("", debt.id):
            continue
        gap = (date.fromisoformat(e.day) - date.fromisoformat(day)).days
        if not -DAYS_BEFORE <= gap <= DAYS_AFTER:
            continue
        speaks = bool(DEBT_WORDS & set(plain(e.text).split())) or _pays_out(e.text)
        by_name = any(_has(e.text, n) for n in debt.called) and (speaks or real.debt)
        if e.toward or from_a_loan(e.text) or by_name or (new and real.loan):
            told.append(e)
        elif new and (e.kind == "move" if real.debt else not first_ideas.get(e.text)):
            silent.append(e)
    left = amount - sum(e.postings[0].units for e in told)
    if left > 0 and (last := next((e for e in silent if e.postings[0].units == left), None)):
        return [*told, last]
    return told if told and 0 <= left * 10 <= amount else []
