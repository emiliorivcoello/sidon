# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""What every reader gives back, and the check that every statement must pass."""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any


class ReadError(Exception):
    """The file cannot be read with this reader. The text says why."""


@dataclass
class Line:
    """One line of a statement.

    `change` is the change of the balance that the statement prints. On a bank account, money
    in is positive. On a card or a loan, a purchase is positive because the debt goes up.
    `hint` is "", "transfer", "payment", "interest" or "fee", when the statement says it.
    `balance` is the balance that the statement prints on this line, if it prints one.
    """

    date: str
    text: str
    change: int
    posted: str = ""
    hint: str = ""
    balance: int | None = None
    #: The category that the bank prints, such as "Travel-Lodging". It is a proposal, and a rule of the user wins.
    kind: str = ""


def hint_of(text: str, spec: dict[str, Any], hint: str = "") -> str:
    """The hint that "hints" in the reader gives to a line with this text."""
    for pattern, name in (spec.get("hints") or {}).items():
        if re.search(pattern, text, re.I):
            hint = name
    return hint


def first_break(lines: list[Line], opening: int | None = None) -> str:
    """The first day on which a printed balance does not follow from the lines, or ""."""
    last = opening
    for line in lines:
        last = None if last is None else last + line.change
        if line.balance is not None:
            if last is not None and last != line.balance:
                return line.date
            last = line.balance
    return ""


def in_order(lines: list[Line], opening: int | None = None) -> list[Line]:
    """The lines with the oldest first, in the order that the printed balances prove.

    Banks print the newest day first or last, and the lines of one day can run the other way."""

    def day(line: Line) -> str:
        return line.posted or line.date

    back = lines[::-1]
    ways = [lines, back, sorted(lines, key=day), sorted(back, key=day)]
    proven = [w for w in ways if not first_break(w, opening)]
    rising = [w for w in proven or ways if all(day(a) <= day(b) for a, b in pairwise(w))]
    return (rising or proven)[0]


def printed_ends(lines: list[Line]) -> tuple[int | None, int | None]:
    """The opening and closing balance from a balance column. Only a balance on the last line is a closing one."""
    first = next((n for n, x in enumerate(lines) if x.balance is not None), None)
    if first is None:
        return None, None
    return (lines[first].balance or 0) - sum(x.change for x in lines[: first + 1]), lines[-1].balance


@dataclass
class Statement:
    start: str
    end: str
    lines: list[Line]
    opening: int | None = None
    closing: int | None = None
    notes: list[str] = field(default_factory=list)
    #: For an investment: the name and the value of each thing in the account on the last day.
    holdings: list[tuple[str, int]] = field(default_factory=list)
    #: The file prints only its last day, so the first day is a guess: 1 month before. The end of the statement before it is better.
    guess: bool = False

    def gap(self) -> int | None:
        """Printed closing balance minus (printed opening balance + all lines)."""
        if self.opening is None or self.closing is None:
            return None
        return self.closing - self.opening - sum(line.change for line in self.lines)

    def printed(self) -> dict[str, int]:
        """The last balance that the statement prints for each day."""
        out = {x.posted or x.date: x.balance for x in self.lines if x.balance is not None}
        if self.closing is not None:
            out[self.end] = self.closing
        return out


def normal(text: str) -> str:
    """The form of a line text that is the same in every copy of the statement."""
    return re.sub(r"\s+", " ", text).strip().upper()


def line_ids(account: str, lines: list[Line]) -> list[str]:
    """A fixed id for each line. Two equal lines on one statement get different ids."""
    seen: Counter[str] = Counter()
    out = []
    for line in lines:
        raw = f"{account}|{line.date}|{line.change}|{normal(line.text)}"
        seen[raw] += 1
        out.append(hashlib.sha256(f"{raw}|{seen[raw]}".encode()).hexdigest()[:16])
    return out


def to_json(account: str, statement: Statement) -> dict[str, Any]:
    ids = line_ids(account, statement.lines)
    return {
        "account": account, "start": statement.start, "end": statement.end,
        "opening": statement.opening, "closing": statement.closing, "notes": statement.notes,
        "printed": statement.printed(), "holdings": [list(h) for h in statement.holdings],
        "lines": [
            {"id": i, "date": x.date, "posted": x.posted or x.date, "text": x.text,
             "change": x.change, "hint": x.hint} | ({"kind": x.kind} if x.kind else {})
            for i, x in zip(ids, statement.lines, strict=True)
        ],
    } | ({"guess": statement.start} if statement.guess else {})  # fmt: skip
