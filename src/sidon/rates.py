# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The interest rate of a loan, from the interest and the balance on its statements. It proves the rate that the user typed.

A month has 28 to 31 days, and a payment can come some days late. So the calculated rate is not exact, and a small difference is no question."""

from __future__ import annotations

import re
from datetime import date
from statistics import median
from typing import Any

from .home import is_liability

#: The newest statements that count, and the fewest that prove something.
MOST, LEAST = 6, 2
WORD = re.compile(r"\binterest\b", re.I)
#: A typed rate can be so far from the calculated one: in points, or as a part of it.
POINTS, PART = 0.5, 0.06
PRINTED, TYPED, CALCULATED = "printed", "typed", "calculated"


def calculated(account: dict[str, Any], records: list[dict[str, Any]]) -> str:
    """The yearly rate in percent, such as "12", or an empty text. `records`: statements, also of other accounts."""
    if not is_liability(account) or account["kind"] == "card":
        return ""  # A card has more than 1 rate, and no interest when the user pays all of it.
    found = []
    for s in sorted((s for s in records if s["account"] == account["id"]), key=lambda s: s["end"]):
        interest = sum(x["change"] for x in s["lines"] if x["change"] > 0 and (x["hint"] == "interest" or (not x["hint"] and WORD.search(x["text"]))))
        days = (date.fromisoformat(s["end"]) - date.fromisoformat(s["start"])).days + 1
        if interest and (s["opening"] or 0) > 0 and days >= 26:
            found.append(1200 * interest / s["opening"] / max(1, round(days / 30.4)))
    found = found[-MOST:]
    if len(found) < LEAST:
        return ""
    rate = median(found)
    # When the months say different things, they prove nothing.
    return f"{rate:.1f}".removesuffix(".0") if all(abs(v - rate) <= max(1, rate * 0.15) for v in found) and rate < 100 else ""


def known(account: dict[str, Any], records: list[dict[str, Any]]) -> tuple[str, str]:
    """The rate to use, and where it comes from. Both are empty when nobody knows it."""
    if rate := account.get("details", {}).get("rate"):
        return str(rate), PRINTED if "rate" in account.get("from_statements", []) else TYPED
    found = calculated(account, records)
    return found, CALCULATED if found else ""


def other(account: dict[str, Any], records: list[dict[str, Any]]) -> str:
    """The calculated rate, if the typed one does not fit it. When the user said that the typed one is right, there is no question."""
    rate, source = known(account, records)
    if source != TYPED or account.get("rate_is_right") == rate or not (found := calculated(account, records)):
        return ""
    return found if abs(float(rate) - float(found)) > max(POINTS, PART * float(found)) else ""
