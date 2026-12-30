# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""One line of a statement can be 2 things: food and a gift. The user says the parts, and each part counts by itself."""

from __future__ import annotations

from typing import Any

#: The first part keeps the id of the line. The others get this end: +part2, +part3.
PART = "+part"


def divide(lines: list[dict[str, Any]], rules: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The lines with their parts, and the rules with the category of each part. Parts that do not add up do not count."""
    splits = rules.get("splits", {})
    if not splits:
        return lines, rules
    out, chosen, between = [], {}, {}
    for x in lines:
        parts = splits.get(x["id"], {}).get("parts", [])
        if not parts or sum(p["amount"] for p in parts) != abs(x["flow"]):
            out.append(x)
            continue
        for n, p in enumerate(parts, 1):
            key = x["id"] if n == 1 else f"{x['id']}{PART}{n}"
            size = p["amount"]
            part = p.get("note") or f"part {n} of {len(parts)}"
            out.append({**x, "id": key, "text": f"{x['text']}: {part}", "part": part, "flags": [],
                        "flow": size if x["flow"] > 0 else -size, "change": size if x["change"] > 0 else -size})  # fmt: skip
            chosen[key] = p["category"]
            if p.get("account"):
                between[key] = p["account"]
    # A choice for 1 part, from the list of differences, comes after the split. So it counts.
    return out, {**rules, "lines": chosen | rules["lines"], "between": between | rules.get("between", {})}
