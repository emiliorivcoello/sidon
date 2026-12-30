# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Why the net worth changed since the month before.

The balances say how much it changed. The lines say why. Both rarely agree by themselves: an
investment moves without a line, and a purchase can reach the balance in the next month. Here each
cent of the change gets 1 of 5 reasons, so the reasons always add up to the change."""

from __future__ import annotations

from collections import defaultdict
from itertools import pairwise
from typing import Any

from ..home import MARKET_KINDS, is_liability
from ..months import of


def changes(accounts: dict[str, Any], lines: list[dict[str, Any]], balances: dict[str, Any], months: dict[str, Any],
            falls: dict[str, list[tuple[str, int]]], new: dict[str, int]) -> dict[str, Any]:  # fmt: skip
    """For each month in which it and the month before have a balance for every account:

    - `kept`: income minus spending, as the month shows it.
    - `value`: what an investment or a property gained or lost by itself.
    - `one_side`: transfers whose other half no account shows. `moves` has their ids.
    - `dates`: lines that count in one month and are in the balance of another one.
    - `no_reason`: a balance that moved, and no line says why. A typed balance or a missing statement does this.

    `falls` has the typed balances of loans that a payment explains. `new` has the accounts that did not exist before their first
    balance, with the money that a loan paid out on that day.
    """
    mine = defaultdict(list)
    for x in lines:
        if x["category"] != "Duplicate":
            mine[x["account"]].append(x)
    out: dict[str, Any] = {}
    for last, month in pairwise(sorted(balances)):
        before, now = balances[last], balances[month]
        if any(i not in new for i in accounts if i not in before or i not in now):
            continue
        change = value = one_side = no_reason = 0
        moves: list[str] = []
        for i, account in accounts.items():
            if i not in now:
                continue
            side = -1 if is_liability(account) else 1
            step = side * (now[i]["amount"] - (before[i]["amount"] if i in before else 0))
            held = [x for x in mine[i] if of(x["counts_from"]) == month]
            rest = step - sum(x["flow"] for x in held)
            change += step
            value += sum(x["flow"] for x in held if x["category"] == "Value change")
            one_side += sum(x["flow"] for x in held if x["alone"])
            moves += [x["id"] for x in held if x["alone"]]
            if account["kind"] in MARKET_KINDS:
                value += rest
            else:
                no_reason += rest - sum(fall for day, fall in falls.get(i, []) if of(day) == month) + (0 if i in before else new[i])
        seen = months.get(month, {"income": 0, "spending": {}})
        kept = seen["income"] - sum(seen["spending"].values())
        out[month] = {"change": change, "kept": kept, "value": value, "one_side": one_side,
                      "dates": change - kept - value - one_side - no_reason, "no_reason": no_reason, "moves": moves}  # fmt: skip
    return out
