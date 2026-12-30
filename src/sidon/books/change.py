# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""What changed the net worth and is not income or spending, read from the postings.

Each entry that touches an account of the user says on its other side where the money came from."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from ..months import of
from . import chart

if TYPE_CHECKING:
    from .entry import Entry


def changes(entries: list[Entry], accounts: dict[str, chart.Real], months: list[str]) -> dict[str, dict[str, int]]:
    """For each month: the change in value, the moves with only 1 half, and what no line explains.

    A move with both halves goes through the clearing account 2 times, so it changes nothing."""
    market = {r.ledger for r in accounts.values() if r.market}
    out = {m: {"value": 0, "one_side": 0, "no_reason": 0} for m in months}
    # A new debt can start with the whole amount. What nobody got of it, the lender kept, and no line shows that.
    got = defaultdict(int, {r.ledger: 0 for r in accounts.values() if r.new})
    for e in entries:
        if e.postings[1].account == chart.LENT:
            got[accounts[e.toward].ledger] += e.postings[0].units
    for e in entries:
        real, other = e.postings[:2]
        if other.account == chart.OPENING and real.account in got:
            out[of(e.booked)]["no_reason"] += real.units + got[real.account]
        if other.account == chart.VALUE:
            # A balance that the user types can also move a bank account. That is not a change in value.
            part = "value" if e.line or real.account in market else "no_reason"
        elif e.alone:
            part = "one_side"
        else:
            continue
        out[of(e.booked)][part] += real.units
    return out
