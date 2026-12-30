# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Calendar months are "YYYY-MM" and days are "YYYY-MM-DD", so they sort as text."""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from .home import SidonError


class NotAMonth(SidonError, ValueError):
    """The text is not a month."""


def check(month: str) -> str:
    if not re.fullmatch(r"[1-9][0-9]{3}-(0[1-9]|1[0-2])", month):
        raise NotAMonth(f"{month!r} is not a month. Write it as YYYY-MM, such as 2031-04.")
    return month


def of(day: str) -> str:
    return day[:7]


def last_day(month: str) -> str:
    year, number = int(month[:4]), int(month[5:])
    return f"{month}-{calendar.monthrange(year, number)[1]:02d}"


def shift(month: str, steps: int) -> str:
    total = int(month[:4]) * 12 + int(month[5:]) - 1 + steps
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def between(first: str, last: str) -> list[str]:
    out = []
    while first <= last:
        out.append(first)
        first = shift(first, 1)
    return out


def day_shift(day: str, steps: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=steps)).isoformat()


def month_before(day: str) -> str:
    """The same day 1 month earlier. The last day of a month gives the last day of the month before it."""
    last = last_day(shift(of(day), -1))
    return last if day == last_day(of(day)) else min(last, f"{last[:8]}{day[8:]}")


def days_apart(a: str, b: str) -> int:
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def name(month: str, short: bool = False) -> str:
    names = calendar.month_abbr if short else calendar.month_name
    return f"{names[int(month[5:])]} {month[:4]}"


def day_name(day: str) -> str:
    return f"{int(day[8:])} {calendar.month_abbr[int(day[5:7])]} {day[:4]}"
