# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""A loan payment has 2 parts. One part lowers the debt, so the user still owns that money. The rest
is interest, escrow and fees, and that part is spending.

The bank shows only the whole payment. What the debt lost comes from the statement of the loan, or
from 2 balances that the user typed. The difference is the cost."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from ..home import MARKET_KINDS, is_liability
from ..months import days_apart

#: Money only moves in and out of these when the user borrows or pays back.
BORROWED = ("loan", "mortgage", "other-debt")
PAYS = re.compile(r"\b(payments?|pmt|pymt|autopay|auto pay|instal?lments?|loans?|mortgage|mtg)\b", re.I)
OWED, CARD = re.compile(r"\b(loans?|mortgage|mtg)\b", re.I), re.compile(r"\bcard\b", re.I)
#: The end of the id and of the text for the part of a payment that is spending.
COST, COST_TEXT = "+cost", ": interest, escrow and fees"
NO_COST = ("Income", "Transfer", "Value change", "Duplicate")


def in_text(text: str, name: str) -> bool:
    """Are all the words of this name in the text, side by side?"""
    words, part = (re.findall(r"[^\W_]+", t.casefold()) for t in (text, name))
    return bool(part) and any(words[n : n + len(part)] == part for n in range(len(words)))


def split_payments(lines: list[dict[str, Any]], accounts: dict[str, Any], partner: dict[str, str], printed: set[str],
                   typed: list[dict[str, Any]], choices: Any) -> dict[str, list[tuple[str, int]]]:  # fmt: skip
    """Split each payment whose loan shows how much the debt went down. The cost becomes a line of its own.

    `printed` has the accounts with a statement. `choices` gives the category that the user chose for a cost, or None.
    The answer has the falls of the typed balances that a payment explains."""
    loans = {i: a for i, a in accounts.items() if a["kind"] in BORROWED}
    paid, back = defaultdict(list), defaultdict(list)
    for x in sorted(lines, key=lambda x: (x["date"], x["id"])):
        if x["id"] in partner or x["category"] not in (None, "Transfer"):
            continue
        if x["flow"] > 0 and x["account"] in loans:
            back[x["account"]].append(x)
        elif x["flow"] < 0 and accounts[x["account"]]["kind"] not in (*BORROWED, *MARKET_KINDS) and (loan := which_loan(x, accounts, loans)):
            paid[loan].append(x)
    falls: dict[str, list[tuple[str, int]]] = {}
    for loan, payments in paid.items():
        if loan in printed:
            for a, b in _on_the_statement(payments, back[loan]):
                partner[b["id"]], b["category"] = a["id"], "Transfer"
                _split(lines, accounts, partner, a, b["flow"], loan, choices)
        else:
            falls[loan] = []
            for day, fall, shares in _typed_falls(accounts[loan]["opening"], [b for b in typed if b["account"] == loan], payments):
                falls[loan].append((day, fall))
                for a, part in shares:
                    _split(lines, accounts, partner, a, part, loan, choices)
    return falls


def which_loan(x: dict[str, Any], accounts: dict[str, Any], loans: dict[str, Any]) -> str | None:
    """The loan that this payment is for, or None when the text and the amount do not show 1 loan only."""
    if x["with"]:
        return x["with"] if x["with"] in loans else None
    text = re.sub(r"[\W_]+", " ", x["text"])
    pays = x["category"] == "Transfer" or bool(PAYS.search(text))
    exact = {i for i, a in loans.items() if pays and a.get("details", {}).get("payment") == -x["flow"]}
    found = {i for i, a in loans.items() if in_text(text, a["name"])}
    others = [a for i, a in accounts.items() if i not in loans and i != x["account"] and a["kind"] != "property"]
    if not found and (CARD.search(text) or any(in_text(text, a["name"]) for a in others)):
        return None  # It names another account of the user.
    if not found:
        banks = [(a.get("details", {}).get("institution") or "").casefold() for i, a in accounts.items() if i not in loans]
        lender = {i: a.get("details", {}).get("institution") or "" for i, a in loans.items()}
        # A bank that also has another account of the user says too little, so then the text must speak of a loan.
        found = {i for i, name in lender.items() if pays and in_text(text, name) and (OWED.search(text) or name.casefold() not in banks)} or exact
    if len(found) > 1:
        found &= exact
    return found.pop() if len(found) == 1 else None


def _on_the_statement(payments: list[dict[str, Any]], back: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Each payment with the line of the loan that shows it, the nearest day first.

    A line on the last day of a statement can be a line without a day. So it takes a payment from the time of its statement
    that no other line has, before it takes one from the days after it."""
    options = []
    for b in back:
        first, last = b["sheet"]
        for a in payments:
            days = days_apart(a["date"], b["date"])
            step = 0 if b["date"] != last else 1 if first <= a["date"] <= last else 2
            if b["flow"] <= -a["flow"] and (days <= 5 or step == 1):
                options.append((step, days, a["date"], a["id"], b["id"], a, b))
    out, used = [], set()
    for *_, a, b in sorted(options, key=lambda o: o[:5]):
        if not used & {a["id"], b["id"]}:
            used |= {a["id"], b["id"]}
            out.append((a, b))
    return out


def _typed_falls(opening: dict[str, Any], typed: list[dict[str, Any]], payments: list[dict[str, Any]]) -> list[tuple[str, int, list[tuple[dict[str, Any], int]]]]:
    """For each typed balance that is lower than the one before it: the fall, and the part of it for each payment between them.

    A balance that did not move yet does not show the payment, so that payment waits for the next one. If the debt fell more
    than the payments, somebody paid from another place, and nothing is known."""
    out = []
    since, owed = opening["date"], opening["amount"]
    for b in sorted(typed, key=lambda b: b["date"]):
        fall = owed - b["amount"]
        if b["date"] <= opening["date"] or not fall:
            continue
        mine = [x for x in payments if since < x["date"] <= b["date"]]
        whole = -sum(x["flow"] for x in mine)
        if 0 < fall <= whole:
            parts = [fall * -x["flow"] // whole for x in mine]
            parts[-1] += fall - sum(parts)
            out.append((b["date"], fall, list(zip(mine, parts, strict=True))))
        since, owed = b["date"], b["amount"]
    return out


def _split(lines: list[dict[str, Any]], accounts: dict[str, Any], partner: dict[str, str], x: dict[str, Any], part: int, loan: str, choices: Any) -> None:
    """Leave the part that lowers the debt in the line of the payment, and put the rest in a new line."""
    partner.setdefault(x["id"], loan)
    x["category"] = "Transfer"
    charge(lines, accounts, partner, x, part, loan, choices)


def charge(lines: list[dict[str, Any]], accounts: dict[str, Any], partner: dict[str, str], x: dict[str, Any], part: int, loan: str, choices: Any) -> None:
    """Keep `part` in this line. The rest of its money is a cost, in a line of its own."""
    cost, side = x["flow"] + part, -1 if is_liability(accounts[x["account"]]) else 1
    if cost:
        more = {**x, "id": x["id"] + COST, "text": x["text"] + COST_TEXT, "flow": cost, "change": side * cost, "flags": [], "loan": loan}
        chosen = choices(more)
        more["category"] = chosen if chosen and chosen not in NO_COST else "Fees and interest"
        partner[more["id"]] = loan
        lines.append(more)
        x |= {"flow": -part, "change": -side * part}
