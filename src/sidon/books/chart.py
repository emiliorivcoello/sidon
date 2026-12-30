# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The chart of accounts, built from the answers of the setup. No account is written in code."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..home import LIABILITY_KINDS, MARKET_KINDS, PORTFOLIO_KINDS

OPENING = "Equity:Opening balances"
VALUE = "Equity:Change in value"
LENT = "Equity:Money of new loans"  # The debt itself is in the starting balance of the loan.
CLEARING = "Suspense:Transfers"
ONE_SIDE = "Suspense:Only 1 side"  # The part of the transfers that no other account shows. Only the report uses it.
INCOME = "Income:All"
GIFTS = "Income:Gifts"
SPENDING = "Expenses:"
UNKNOWN = "Uncategorized"


@dataclass(frozen=True)
class Real:
    """An account of the user."""

    id: str
    ledger: str
    debt: bool
    market: bool
    loan: bool  # a debt that only moves when the user borrows or pays back
    opening_day: str
    opening: int
    invested: bool = False  # part of the portfolio
    name: str = ""
    bank: str = ""
    payment: int = 0  # what the user pays each month, from the answers of the setup
    home: bool = False  # a house or another thing: no payment goes to it
    typed: bool = False  # the user types its value
    closed: bool = False  # nobody uses it any more
    new: bool = False  # the user said that it did not exist before its starting balance
    ending: str = ""  # the last digits of its number

    @property
    def called(self) -> tuple[str, ...]:
        return tuple(n for n in (self.name, self.bank) if n)

    @property
    def side(self) -> int:
        """A balance that a statement prints, times this, is the balance in the ledger."""
        return -1 if self.debt else 1


def everyone(accounts: list[dict[str, Any]]) -> dict[str, Real]:
    """Each account that the user named, also without a balance. Only its name counts: the text of a payment can have it."""
    return build([a if a.get("opening") else {**a, "opening": {"date": "", "amount": 0}} for a in accounts])


def build(accounts: list[dict[str, Any]]) -> dict[str, Real]:
    out = {}
    for a in accounts:
        if not a.get("opening"):
            continue  # The user has not approved a starting balance yet.
        debt = a["kind"] in LIABILITY_KINDS
        out[a["id"]] = Real(
            a["id"], f"{'Liabilities' if debt else 'Assets'}:{a['id']}", debt,
            a["kind"] in MARKET_KINDS, debt and a["kind"] != "card",
            a["opening"]["date"], a["opening"]["amount"], a["kind"] in PORTFOLIO_KINDS,
            a["name"], a.get("details", {}).get("institution") or "", a.get("details", {}).get("payment") or 0, a["kind"] == "property", a["source"] == "manual", bool(a.get("closed")), bool(a.get("new")), a.get("details", {}).get("number") or "",
        )  # fmt: skip
    return out
