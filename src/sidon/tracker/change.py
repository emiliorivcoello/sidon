# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Why the net worth changed since the month before.

The balances say how much it changed. The lines say why. Both rarely agree by themselves: an
investment moves without a line, and a card prints its balance in the middle of a month. Here each
cent of the change gets 1 of 5 reasons, so the reasons always add up to the change."""

from __future__ import annotations

from collections import defaultdict
from itertools import pairwise
from typing import Any

from ..home import MARKET_KINDS, is_liability


def changes(accounts: dict[str, Any], statements: list[dict[str, Any]], lines: list[dict[str, Any]],
            balances: dict[str, Any], months: dict[str, Any], duplicates: set[str],
            falls: dict[str, list[tuple[str, int]]]) -> dict[str, Any]:  # fmt: skip
    """For each month in which it and the month before have a balance for every account:

    - `kept`: income minus spending, as the month shows it.
    - `value`: what an investment or a property gained or lost by itself.
    - `one_side`: transfers whose other half no account shows. `moves` has their ids.
    - `dates`: lines that count in one month and are in the printed balance of another one.
    - `no_reason`: a balance that moved, and no line says why. A typed balance or a missing statement does this.

    `falls` has the typed balances of loans that a payment explains.
    """
    mine = defaultdict(list)
    for x in lines:
        if x["category"] != "Duplicate":
            mine[x["account"]].append(x)
    out: dict[str, Any] = {}
    for last, month in pairwise(sorted(balances)):
        before, now = balances[last], balances[month]
        if len(before) < len(accounts) or len(now) < len(accounts):
            continue
        change = value = one_side = no_reason = 0
        moves: list[str] = []
        for i, account in accounts.items():
            side = -1 if is_liability(account) else 1
            step = side * (now[i]["amount"] - before[i]["amount"])
            held = [x for x in mine[i] if before[i]["date"] < x["counts_from"] <= now[i]["date"]]
            rest = step - sum(x["flow"] for x in held)
            change += step
            value += sum(x["flow"] for x in held if x["category"] == "Value change")
            one_side += sum(x["flow"] for x in held if x["alone"])
            moves += [x["id"] for x in held if x["alone"]]
            if account["kind"] in MARKET_KINDS:
                value += rest
            else:
                own = [s for s in statements if s["account"] == i]
                late = [side * after_print(own, mine[i], day, duplicates) if day > account["opening"]["date"] else 0 for day in (before[i]["date"], now[i]["date"])]
                paid_back = sum(fall for day, fall in falls.get(i, []) if before[i]["date"] < day <= now[i]["date"])
                no_reason += rest - late[0] + late[1] - paid_back
        seen = months.get(month, {"income": 0, "spending": {}})
        kept = seen["income"] - sum(seen["spending"].values())
        out[month] = {"change": change, "kept": kept, "value": value, "one_side": one_side,
                      "dates": change - kept - value - one_side - no_reason, "no_reason": no_reason, "moves": moves}  # fmt: skip
    return out


def after_print(statements: list[dict[str, Any]], lines: list[dict[str, Any]], day: str, duplicates: set[str]) -> int:
    """What the printed balance of a day does not hold yet. A file can end at noon, and the next file has the afternoon."""
    source = [s for s in sorted(statements, key=lambda s: (s["end"], s["start"])) if day in s["printed"]]
    if not source:
        return 0
    s = source[-1]
    there = sum(x["change"] for x in s["lines"] if min(max(x["posted"], s["start"]), s["end"]) == day and x["id"] not in duplicates)
    return sum(x["change"] for x in lines if x["counts_from"] == day) - there
