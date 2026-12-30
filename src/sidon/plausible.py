# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Is a typed balance possible? No statement proves it, so an extra zero would go into the net worth in silence.

Sidon only asks. The user can always say that the balance is right."""

from __future__ import annotations

from typing import Any

from . import money
from .home import MARKET_KINDS, Home, is_liability
from .months import day_name

#: How many times larger or smaller a balance can become without a question.
USUAL = {"property": (1.5, 1.5), "mortgage": (1.2, 3), "loan": (1.2, 3)}
OTHERS = (4, 4)


def history(home: Home, account: dict[str, Any]) -> dict[str, int]:
    """Each balance of the account that Sidon knows, by day."""
    first = account.get("opening")
    return ({first["date"]: first["amount"]} if first else {}) | {b["date"]: b["amount"] for b in home.load("balances") if b["account"] == account["id"]}


def nearest(days: dict[str, int], on: str) -> tuple[str, int] | None:
    """The last balance before this day, or else the first one after it."""
    before = [d for d in days if d < on]
    day = max(before) if before else min((d for d in days if d > on), default="")
    return (day, days[day]) if day else None


def doubt(home: Home, account: dict[str, Any], amount: int, on: str) -> str:
    """A question for the user, or "" when the balance looks usual."""
    show = lambda v: money.show(v, home.currency)  # noqa: E731
    name, last = account["name"], nearest(history(home, account), on)
    if amount < 0 and (last is None or last[1] >= 0) and account["kind"] in ("property", "cash", *MARKET_KINDS):
        return f"{name} would be worth {show(amount)}, less than nothing. Is the minus sign right?"
    if amount < 0 and is_liability(account) and (last is None or last[1] >= 0):
        return f"{name} would be {show(amount)}, so the lender would owe the user money. A debt has no minus sign. Is it right?"
    if last is None:
        return ""
    day, old = last
    others = {a["id"]: near[1] for a in home.load("accounts") if a["id"] != account["id"] and a["source"] == "manual" and (near := nearest(history(home, a), on))}
    whole = abs(old) + sum(map(abs, others.values()))
    if abs(amount - old) * 100 < whole:
        return ""  # Too small to matter.
    was = f"it was {show(old)} on {day_name(day)}"
    up, down = USUAL.get(account["kind"], OTHERS)
    if abs(amount - old) * 5 > abs(old):
        twin = [i for i, value in others.items() if value and abs(amount - value) * 50 <= abs(value)]
        if twin:
            return f"{show(amount)} is close to the balance of {home.account(twin[0])['name']}, and for {name} {was}. Did the 2 change places?"
    if old and amount and (amount > 0) == (old > 0):
        if abs(amount) > abs(old) * up or abs(amount) * down < abs(old):
            large, small = max(abs(amount), abs(old)), min(abs(amount), abs(old))
            digit = " A digit can be missing or too much." if large >= 7 * small else ""
            return f"{name} would be {show(amount)}, and {was}.{digit} Is the new balance right?"
    elif old and not amount and not is_liability(account):
        return f"{name} would be worth nothing, and {was}. Is it closed or sold?"
    return ""
