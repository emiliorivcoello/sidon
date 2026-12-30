# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The last digits of the account number that a statement prints. Sidon keeps only the last 4. It keeps more of them only for
2 accounts of the user whose last 4 digits are the same, and then only as many as it takes to tell them apart."""

from __future__ import annotations

import re
from collections import Counter

from . import auto

ENDS = re.compile(r"(?:ending(?: in| with)?|x{2,}|\*{2,}|\u2022{2,}|\u00b7{2,}|\.{3,}|#)[\s-]*(\d{3,4})(?!\d)", re.I)
LABEL = r"\b(?:account|acct|card|loan|mortgage)\s+(?:number|no\.?|ending(?: in| with)?)"
#: A full number: 5 or more digits, also with zeros or letters in front (EX-1234), 1-23456, or groups of 4 digits.
DIGITS = r"(?:[a-z]{1,4}-?)?((?:\d{4} ){2,4}\d{3,4}|\d+(?:-\d+)+|\d{5,20})(?![\w/]|[.,-]\d)"
WHOLE = re.compile(rf"{LABEL}[\s:.#]*{DIGITS}", re.I)
#: The label can stand alone in its row, or as the name of the first column. Then the number starts the next row.
ABOVE, BELOW = re.compile(rf"{LABEL}[\s:.#]*$|^(?:your )?{LABEL}[\s:.#]+(?=[^\W\d_])[^\d]*$", re.I), re.compile(rf"[\s:.#]*{DIGITS}", re.I)
#: A "#" or "..." can also stand in an address or before a page. So a word such as "card" must be right in front of it.
CLEAR = re.compile(r"\b(?:account|acct|card|loan|mortgage|number|no|ending(?: in| with)?)[\W_]*$", re.I)
STARTS = re.compile(rf"(?:{'|'.join(form for form, _ in (*auto.FULL, *auto.SHORT))})\s")
MONEY = re.compile(r"\d[.,]\d{2}(?!\d)")


def numbers(rows: list[str], keep: int = 4) -> list[str]:
    """The last digits of each account number above the first transaction, the most frequent one first. `keep`: how many digits."""
    found: Counter[str] = Counter()
    for n, row in enumerate(rows):
        if STARTS.match(row) and MONEY.search(row):
            break
        if re.search(r"(?i)\b(?:to|from|transfers?|payments?|sent)\b", row):
            continue  # Such a row names the other account of a move.
        here = {m[1][-4:] for m in ENDS.finditer(row) if m[0][0] not in "#." or CLEAR.search(row[: m.start()])}
        whole = [m[1] for m in WHOLE.finditer(row)]
        if not here and not whole and n + 1 < len(rows) and ABOVE.search(row) and (m := BELOW.match(rows[n + 1])):
            whole = [m[1]]
        here |= {digits[-keep:] for w in whole if len(digits := re.sub(r"\D", "", w)) >= 5}
        found.update(here)
    if not found:  # The first page can print only the label. On the next pages, the number stands below it, and nothing else is in the 2 rows.
        found.update(digits[-keep:] for a, b in zip(rows, rows[1:], strict=False) if re.fullmatch(rf"{LABEL}[\s:.#]*", a, re.I) and re.fullmatch(DIGITS, b, re.I) and len(digits := re.sub(r"\D", "", b)) >= 8)
    # 1 row can print the whole number, and another row only its end.
    return [n for n, _ in found.most_common() if not any(other != n and other.endswith(n) for other in found)]


def whole(rows: list[str]) -> str:
    """All digits that the statement prints of its number, to compare 2 files. Sidon does not save them."""
    found = numbers(rows, 99)
    return found[0] if found else ""


def differ(a: str, b: str) -> bool:
    """Are these 2 different accounts? One of them can be only the end of the other one."""
    return bool(a and b) and not a.endswith(b) and not b.endswith(a)


def apart(mine: str, others: list[str]) -> str:
    """The last 4 digits, or as many as it takes to tell this number from the others."""
    return next((mine[-n:] for n in range(4, len(mine) + 1) if not any(differ(mine, o) and o.endswith(mine[-n:]) for o in others)), mine)


def number(rows: list[str]) -> str:
    """The last digits, if the rows above the first transaction print only 1 account number."""
    found = numbers(rows)
    return found[0] if len(found) == 1 else ""
