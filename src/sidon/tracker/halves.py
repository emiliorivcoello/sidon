# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The other half of a move, for an account that shows only its value.

The user types the value of a fund, or its statement prints no lines. The bank shows that 500 left, but the fund shows
only that it is worth 550 more. When the user says where the 500 went, the fund gets a line for it, and 50 is growth."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from ..home import MARKET_KINDS, is_liability
from .loans import BORROWED, in_text

#: The end of the id of a line that no statement shows.
HALF = "+half"


def add_halves(lines: list[dict[str, Any]], accounts: dict[str, Any], partner: dict[str, str], statements: list[dict[str, Any]], says_transfer: Any) -> None:
    """Give each move that has 1 side its other side, if an account without lines is there.

    The rule of the user names that account, or the text of the move has the name of 1 account with typed values."""
    sheets = defaultdict(list)
    for s in statements:
        sheets[s["account"]].append(s)
    shows_moves = {x["account"] for x in lines if x["category"] == "Transfer"}
    typed = {i: a for i, a in accounts.items() if a["source"] == "manual" and a["kind"] not in BORROWED}

    def can_have(i: str, day: str) -> bool:
        if day <= accounts[i]["opening"]["date"]:
            return False  # The first value of the account holds this money already.
        if i in typed and not sheets[i]:
            return True
        # A statement of an investment without 1 single move prints only the value.
        mine = sheets[i]
        return (accounts[i]["kind"] in MARKET_KINDS and i not in shows_moves and bool(mine)
                and min(s["start"] for s in mine) <= day <= max(s["end"] for s in mine))  # fmt: skip

    for x in list(lines):
        if x["id"] in partner or not x["flow"] or x["category"] not in (None, "Transfer"):
            continue
        there = x["with"]
        if not there and (x["category"] == "Transfer" or says_transfer(x)):
            found = [i for i, a in typed.items() if i != x["account"] and a["kind"] != "property" and in_text(x["text"], a["name"])]
            there = found[0] if len(found) == 1 else None
        if not there or accounts[there]["kind"] in BORROWED or not can_have(there, x["counts_from"]):
            continue
        new = {**x, "id": x["id"] + HALF, "account": there, "flow": -x["flow"], "category": "Transfer", "flags": [], "with": x["account"]}
        new["change"] = -new["flow"] if is_liability(accounts[there]) else new["flow"]
        x["category"] = "Transfer"
        partner |= {x["id"]: new["id"], new["id"]: x["id"]}
        lines.append(new)
