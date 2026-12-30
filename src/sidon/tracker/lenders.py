# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The money of a new loan. It is not income: the user owes it. And what a new loan pays back is not spending.

The bank shows a deposit, or an old loan shows that it is paid. The new loan shows its amount as a line, or its first
statement opens with the whole debt. The lender can keep a part for its fee, and it can pay more than 1 account."""

from __future__ import annotations

import re
from typing import Any

from ..home import MARKET_KINDS, is_liability
from ..months import day_shift
from .loans import BORROWED, OWED, charge, in_text

LENT = re.compile(r"\b(proceeds|disburse\w*|disbursal|funded|funding|advances?|drawdown|originat\w+|refinanc\w+|financed|principal|loan amount|new loan)\b", re.I)
COSTS = re.compile(r"\b(fees?|interest|charges?|escrow|tax(es)?|insurance|late|penalty)\b", re.I)
#: The money arrives at most this many days before and after the loan starts, and the lender keeps at most 1 part of 10.
EARLY, LATE, FEE = 5, 10, 10


def words(text: str) -> str:
    return re.sub(r"[\W_]+", " ", text)


def is_lent(line: dict[str, Any], account: dict[str, Any], first: bool) -> bool:
    """Does this line raise a debt because the lender paid out money? `first`: it is the first line of a loan that starts at 0."""
    if account["kind"] not in BORROWED or line["flow"] >= 0 or COSTS.search(words(line["text"])):
        return False
    return first or bool(LENT.search(words(line["text"])))


def loan_money(text: str) -> bool:
    """Does the text of a deposit say that it is the money of a loan?"""
    return bool(LENT.search(words(text)) and OWED.search(words(text)))


def firsts(lines: list[dict[str, Any]], accounts: dict[str, Any]) -> set[str]:
    """The first line of each loan that starts with no debt."""
    out: dict[str, dict[str, Any]] = {}
    for x in lines:
        if accounts[x["account"]]["kind"] in BORROWED and not accounts[x["account"]]["opening"]["amount"]:
            old = out.get(x["account"], x)
            out[x["account"]] = min(old, x, key=lambda x: (x["date"], x["id"]))
    return {x["id"] for x in out.values()}


def take_loans(lines: list[dict[str, Any]], accounts: dict[str, Any], partner: dict[str, str], guesses: dict[str, str], choices: Any) -> dict[str, int]:
    """Join the money of each new loan with the accounts that it went to. What the lender kept becomes a cost.

    The answer has the money of each loan that starts with the whole debt, so no line of that loan shows it."""
    out: dict[str, int] = {}
    begin = min((a["opening"]["date"] for a in accounts.values()), default="")
    starts = firsts(lines, accounts)
    for loan, account in sorted(accounts.items()):
        if account["kind"] not in BORROWED:
            continue
        paid_out = [x for x in lines if x["account"] == loan and x["id"] not in partner and x["category"] in (None, "Transfer") and is_lent(x, account, x["id"] in starts)]
        for x in sorted(paid_out, key=lambda x: (x["date"], x["id"])):
            if found := _went_to(lines, accounts, partner, guesses, loan, -x["flow"], x["date"], True):
                x["category"], partner[x["id"]] = "Transfer", found[0]["id"]
                charge(lines, accounts, partner, x, sum(f["flow"] for f in found), loan, choices)
        # The first statement can open with the whole debt. A loan that is as old as all other accounts is not new.
        own = account["opening"]
        if not paid_out and own["amount"] > 0:
            if found := _went_to(lines, accounts, partner, guesses, loan, own["amount"], day_shift(own["date"], 1), own["date"] > begin):
                out[loan] = sum(x["flow"] for x in found)
    return out


def _went_to(lines: list[dict[str, Any]], accounts: dict[str, Any], partner: dict[str, str], guesses: dict[str, str],
             loan: str, amount: int, day: str, new: bool) -> list[dict[str, Any]]:  # fmt: skip
    """The lines that got the money of this loan. They are transfers after this."""
    low, high = day_shift(day, -EARLY), day_shift(day, LATE)
    clear, possible = [], []
    for x in lines:
        a = accounts[x["account"]]
        if not (x["flow"] > 0 and x["id"] not in partner and x["account"] != loan and low <= x["date"] <= high) or x["category"] not in (None, "Transfer"):
            continue
        if a["kind"] in MARKET_KINDS or x["with"] not in (None, loan):
            continue
        names = in_text(x["text"], accounts[loan]["name"]) or in_text(x["text"], accounts[loan].get("details", {}).get("institution") or "")
        if x["with"] or loan_money(x["text"]) or (names and (OWED.search(words(x["text"])) or LENT.search(words(x["text"])) or is_liability(a))) or (new and a["kind"] in BORROWED):
            clear.append(x)
        elif new and (x["category"] == "Transfer" if is_liability(a) else not guesses.get(x["text"])):
            possible.append(x)
    clear.sort(key=lambda x: (x["date"], x["id"]))
    total = sum(x["flow"] for x in clear)
    # Without clear words, only an amount that fits to the last cent counts.
    exact = [x for x in sorted(possible, key=lambda x: (x["date"], x["id"])) if x["flow"] == amount - total]
    if exact and total < amount:
        found = [*clear, exact[0]]
    elif clear and total <= amount and (amount - total) * FEE <= amount:
        found = clear
    else:
        return []
    for x in found:
        x["category"], partner[x["id"]] = "Transfer", loan
    return found
