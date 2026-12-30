# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Dates on statements, with or without a year."""

from __future__ import annotations

import re
from datetime import date, datetime

from .base import ReadError

ENGLISH = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def parse_date(text: str, formats: list[str], start: str = "", end: str = "",
               month_names: list[str] | None = None) -> str:  # fmt: skip
    """Read a date. A date without a year gets the year that fits the statement period.

    `month_names` are the 12 names that the statement prints, for another language than English.
    """
    text = " ".join(text.replace("\u00a0", " ").split())
    for name, english in sorted(zip(month_names or [], ENGLISH, strict=False), key=lambda n: -len(n[0])):
        text, changed = re.subn(rf"(?<![^\W\d_]){re.escape(name)}(?![^\W\d_])\.?", english, text, flags=re.I)
        if changed:
            break
    for fmt in formats:
        if "%Y" in fmt or "%y" in fmt:
            try:
                return datetime.strptime(text, fmt).date().isoformat()
            except ValueError:
                continue
        if not (start and end):
            continue
        # The year goes in before the parse, so that 29 February works.
        years = range(int(start[:4]) - 1, int(end[:4]) + 2)
        found = []
        for year in years:
            try:
                found.append(datetime.strptime(f"{text} {year}", f"{fmt} %Y").date())
            except ValueError:
                continue
        if found:
            low, high = date.fromisoformat(start), date.fromisoformat(end)

            def distance(day: date) -> int:
                if low <= day <= high:
                    return 0
                return (low - day).days if day < low else (day - high).days

            return min(found, key=distance).isoformat()
    raise ReadError(f"{text!r} does not match the date format {' or '.join(formats)}")
