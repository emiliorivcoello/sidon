# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The same purchase in 2 files, with 1 text.

A PDF prints "EXAMPLE HOTEL SHELBY", and the CSV of the same days "EXAMPLE HOTSHELBY". Each system can take the line from
another file, and then a word such as "hotel" is only in 1 of them. So both systems get the same text: the one that has a rule
of the user, or else the one whose words say what it was, or else the longest one. The id, the amount and the dates of a line
never change here."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator
from itertools import combinations
from typing import Any

from .guess import category
from .months import days_apart

#: 2 files can show the day of the purchase and the day of the posting. Then the texts must start with the same letters.
DAYS, LETTERS = 5, 5


def start_of(line: dict[str, Any]) -> str:
    return re.sub(r"[\W_]+", "", line["text"]).casefold()[:LETTERS]


def unite(statements: list[dict[str, Any]], rules: dict[str, Any]) -> list[dict[str, Any]]:
    """The statements, in which each purchase has the same text in every file. A changed line keeps its own text in `raw`."""
    group: dict[int, list[dict[str, Any]]] = {}
    for x, y in pairs(statements):
        ours, theirs = group.get(id(x), [x]), group.get(id(y), [y])
        if ours is not theirs:
            ours += theirs
        group |= {id(z): ours for z in ours}
    needles = [r["match"].casefold() for r in rules.get("text", [])]
    new: dict[int, str] = {}
    for same in {id(g): g for g in group.values()}.values():
        texts = {x["text"] for x in same}
        if len(texts) > 1:
            best = max(texts, key=lambda t: (any(n in t.casefold() for n in needles), bool(category(t)), len(t), t))
            new |= {id(x): best for x in same if x["text"] != best}
    if not new:
        return statements
    return [s | {"lines": [x | {"text": new[id(x)], "raw": x["text"]} if id(x) in new else x for x in s["lines"]]} for s in statements]


def pairs(statements: list[dict[str, Any]]) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    """Each purchase that is in 2 files of the same account."""
    by_account: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in statements:
        by_account[s["account"]].append(s)
    for sheets in by_account.values():
        for a, b in combinations(sheets, 2):
            if a["start"] <= b["end"] and b["start"] <= a["end"]:
                yield from _pairs(a, b)


def _pairs(a: dict[str, Any], b: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """The lines that are the same in both files. In doubt, a line has no partner."""
    first, last = max(a["start"], b["start"]), min(a["end"], b["end"])
    sides: dict[int, tuple[list[dict[str, Any]], list[dict[str, Any]]]] = defaultdict(lambda: ([], []))
    for n, s in enumerate((a, b)):
        for x in s["lines"]:
            if first <= x["posted"] <= last or first <= x["date"] <= last:
                sides[x["change"]][n].append(x)
    out = []
    for ours, theirs in sides.values():
        found: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for day in sorted({x["date"] for x in ours} & {y["date"] for y in theirs}):
            mine, other = ([x for x in side if x["date"] == day] for side in (ours, theirs))
            if len(mine) != len(other):
                continue
            both = list(zip(sorted(mine, key=lambda x: x["text"]), sorted(other, key=lambda x: x["text"]), strict=True))
            if len(both) == 1 or all(start_of(x) == start_of(y) for x, y in both):
                found += both
        done = {id(z) for pair in found for z in pair}
        left, right = ([x for x in side if id(x) not in done] for side in (ours, theirs))
        if len(left) == len(right) == 1 and days_apart(left[0]["date"], right[0]["date"]) <= DAYS and start_of(left[0]) == start_of(right[0]):
            found.append((left[0], right[0]))
        out += found
    return out
