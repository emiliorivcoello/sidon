# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The large costs that the user expects in a month, such as a flight or a dentist. Only the forecast uses them.

An answer counts until day 15 of its month. A later one would describe the month and not expect it."""

from __future__ import annotations

from typing import Any

from .home import Home, SidonError, read_json, write_json
from .months import check, name, of, shift

FILE = "plans.json"
#: The last day of the month on which an answer still counts.
UNTIL = 15
MOST = 20
QUESTION = "Which large costs do you expect in {month}? Leave out rent, loans and regular bills."
HOW = "Ask 1 time. The user can also say nothing. Save the answer: `sidon plan {month} none` or `sidon plan {month} '{{\"Dentist\": \"500.00\"}}'`."


def read(home: Home) -> dict[str, dict[str, Any]]:
    return read_json(home.data / FILE, {})


def costs(home: Home, month: str) -> list[dict[str, Any]] | None:
    """What the user expects. An empty list means none, and None means no answer."""
    said = read(home).get(month)
    return said["costs"] if said else None


def in_time(home: Home, month: str) -> bool:
    return home.today() <= f"{month}-{UNTIL:02d}"


def next_month(home: Home) -> str:
    """The first month that an answer can still help."""
    now = of(home.today())
    return now if in_time(home, now) else shift(now, 1)


def ask(home: Home, closed: str = "") -> dict[str, str]:
    """The question for the next month, if it has no answer yet. After the close of an old month, there is none."""
    month = next_month(home)
    if (closed and closed < shift(of(home.today()), -1)) or costs(home, month) is not None:
        return {}
    return {"month": month, "ask": QUESTION.format(month=name(month)), "how": HOW.format(month=month)}


def save(home: Home, month: str, said: Any) -> list[dict[str, Any]]:
    from . import forecast, setup_flow  # They import modules that import this one.

    check(month)
    if not in_time(home, month):
        raise SidonError(f"It is too late for {name(month)}. An answer counts until day {UNTIL} of its month. The next one is {name(next_month(home))}.")
    if month > shift(of(home.today()), 12):
        raise SidonError("Name a month of the next 12 months.")
    if isinstance(said, str) and said.strip().casefold() in ("none", "no", "nothing"):
        said = {}
    if not isinstance(said, dict) or len(said) > MOST:
        raise SidonError(f"Give the answer as `none`, or as at most {MOST} costs with an amount: " + '\'{"Dentist": "500.00"}\'.')
    rows = []
    for what, amount in said.items():
        label, size = " ".join(str(what).split()), setup_flow.amount(home, amount)
        if not label or len(label) > 60 or size <= 0:
            raise SidonError("Each cost needs a short name and an amount above 0.")
        rows.append({"name": label, "amount": size})
    write_json(home.data / FILE, dict(sorted((read(home) | {month: {"on": home.today(), "costs": rows}}).items())))
    forecast.plan(home, month)
    return rows
