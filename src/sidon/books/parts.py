# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""A line that the user divided. Each piece becomes an entry of its own, so each piece has its 2 sides."""

from __future__ import annotations

from typing import Any


def pieces(line: dict[str, Any], rulings: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """The pieces of a line, each one with the rulings that count for it. A line without pieces comes back as it is."""
    wanted = (rulings.get("splits") or {}).get(line["id"])
    if not wanted or not wanted["parts"]:
        return [(line, rulings)]
    whole, way = abs(line["change"]), 1 if line["change"] > 0 else -1
    if whole != sum(piece["amount"] for piece in wanted["parts"]):
        return [(line, rulings)]
    out = []
    count = len(wanted["parts"])
    for position, piece in enumerate(wanted["parts"]):
        name = line["id"] + (f"+part{position + 1}" if position else "")
        words = piece.get("note") or f"part {position + 1} of {count}"
        lines = {name: piece["category"], **rulings["lines"]}
        goals = ({name: piece["account"]} if piece.get("account") else {}) | rulings.get("between", {})
        out.append(({**line, "id": name, "text": line["text"] + ": " + words, "change": way * piece["amount"]}, {**rulings, "lines": lines, "between": goals}))
    return out
