# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Moves to and from an account whose lines nobody prints, such as a fund with a value that the user types.

The entry of the bank account sends the money to the clearing account. This posts the entry that takes it out again, so
the money lands in the fund. What the fund gains after that is a real change in value. The last payment to a closed
card lands in the same way."""

from __future__ import annotations

from typing import Any

from . import chart
from .entry import Entry, Posting
from .loans import plain
from .own import ends, pays, quiet_end

HALF_LINE = "+half"


def silent(real: chart.Real, sheets: list[dict[str, Any]], entries: list[Entry]) -> tuple[str, str] | None:
    """The first and the last day on which this account keeps quiet about its moves, or None when it shows them."""
    if real.typed and not sheets:
        return "", "9999"
    if days := quiet_end(real, sheets):
        return days
    if not real.market or not sheets or any(e.kind == "move" for e in entries if e.postings[0].account == real.ledger):
        return None
    return min(s["start"] for s in sheets), max(s["end"] for s in sheets)


def land(entries: list[Entry], accounts: dict[str, chart.Real], by_account: dict[str, list[dict[str, Any]]], says_move: Any) -> list[Entry]:
    """The missing entries. The user said which account it was, or the text names 1 account with typed values."""
    owner = {r.ledger: r for r in accounts.values()}
    quiet = {r.id: days for r in accounts.values() if not r.loan and (days := silent(r, by_account.get(r.id, []), entries))}
    out = []
    for e in entries:
        units = e.postings[0].units
        if e.paired or not e.line or not units or e.kind not in ("open", "move"):
            continue
        payer, goal = owner[e.postings[0].account], e.toward
        if not goal and (e.kind == "move" or says_move(e, payer)):
            names = [i for i in quiet if accounts[i].typed and not accounts[i].home and i != payer.id and plain(accounts[i].name).strip() and plain(accounts[i].name) in plain(e.text)]
            goal = names[0] if len(names) == 1 else ""
        if not goal and (e.kind == "move" or says_move(e, payer) or pays(e.text)):
            goal = ends(e, payer, accounts, by_account)
        if goal not in quiet or e.booked <= accounts[goal].opening_day or not quiet[goal][0] <= e.booked <= quiet[goal][1]:
            continue
        e.move(e.postings[1].account, chart.CLEARING)
        e.kind, e.paired = "move", True
        out.append(Entry(e.day, e.booked, e.text, "move", (Posting(accounts[goal].ledger, -units), Posting(chart.CLEARING, units)),
                         e.line + HALF_LINE, paired=True, toward=payer.id))  # fmt: skip
    return out
