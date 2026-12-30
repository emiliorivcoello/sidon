# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The last digits of the account number that a statement prints. Sidon never keeps more digits than these 4."""

from __future__ import annotations

import re
from collections import Counter

from . import auto

ENDS = re.compile(r"(?:ending(?: in| with)?|x{2,}|\*{2,}|\u2022{2,}|\u00b7{2,}|\.{3,}|#)[\s-]*(\d{3,4})(?!\d)", re.I)
#: The full number after its label: 9 or more digits, also with zeros in front, 1-23456, or groups of 4 digits.
WHOLE = re.compile(r"\b(?:account|acct|card|loan|mortgage)\s+(?:number|no\.?|ending(?: in| with)?)[\s:.#]*((?:\d{4} ){2,4}\d{3,4}|\d+(?:-\d+)+|\d{5,20})(?![\w/]|[.,-]\d)", re.I)
STARTS = re.compile(rf"(?:{'|'.join(form for form, _ in (*auto.FULL, *auto.SHORT))})\s")
MONEY = re.compile(r"\d[.,]\d{2}(?!\d)")


def numbers(rows: list[str]) -> list[str]:
    """The last digits of each account number above the first transaction, the most frequent one first."""
    found: Counter[str] = Counter()
    for row in rows:
        if STARTS.match(row) and MONEY.search(row):
            break
        if re.search(r"(?i)\b(?:to|from|transfers?|payments?|sent)\b", row):
            continue  # Such a row names the other account of a move.
        # A "#" or "..." can also stand in an address or before a page.
        clear = re.search(r"(?i)\b(?:account|acct|card|loan|mortgage|number|ending)\b", row)
        here = {m[1][-4:] for m in ENDS.finditer(row) if clear or m[0][0] not in "#."}
        here |= {digits[-4:] for m in WHOLE.finditer(row) if len(digits := re.sub(r"\D", "", m[1])) >= 5}
        found.update(here)
    return [n for n, _ in found.most_common()]


def number(rows: list[str]) -> str:
    """The last digits, if the rows above the first transaction print only 1 account number."""
    found = numbers(rows)
    return found[0] if len(found) == 1 else ""
