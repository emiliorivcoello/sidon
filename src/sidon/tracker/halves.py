# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The other half of a move, for an account that shows only its value.

The user types the value of a fund, or its statement prints no lines. The bank shows that 500 left, but the fund shows
only that it is worth 550 more. When the user says where the 500 went, the fund gets a line for it, and 50 is growth.

A closed card is the same: its last payment comes after its last statement, so no statement shows it."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from ..home import MARKET_KINDS, is_liability
from ..months import day_shift
from .loans import BORROWED, in_text
from .own import pays, points_to, shown_number

#: The end of the id of a line that no statement shows.
HALF = "+half"
#: The end of the id and the text of the line for a closed account that the user puts at 0.
ZERO, ZERO_TEXT = "+closed", "Closed with a balance of 0"
#: So many days after the last statement of a closed account, its last payment can come.
FINAL = 45


def add_halves(lines: list[dict[str, Any]], accounts: dict[str, Any], partner: dict[str, str], statements: list[dict[str, Any]], says_transfer: Any) -> None:
    """Give each move that has 1 side its other side, if an account without lines is there.

    The rule of the user names that account, or the text of the move has the name of 1 account with typed values."""
    sheets = defaultdict(list)
    for s in statements:
        sheets[s["account"]].append(s)
    shows_moves = {x["account"] for x in lines if x["category"] == "Transfer"}
    typed = {i: a for i, a in accounts.items() if a["source"] == "manual" and a["kind"] not in BORROWED}
    last = {i: max(sheets[i], key=lambda s: (s["end"], s["start"])) for i, a in accounts.items() if a.get("closed") and sheets[i] and a["kind"] not in BORROWED}

    def can_have(i: str, day: str) -> bool:
        if day <= accounts[i]["opening"]["date"]:
            return False  # The first value of the account holds this money already.
        if i in typed and not sheets[i]:
            return True
        if i in last and last[i]["end"] < day <= day_shift(last[i]["end"], FINAL):
            return True
        # A statement of an investment without 1 single move prints only the value.
        mine = sheets[i]
        return (accounts[i]["kind"] in MARKET_KINDS and i not in shows_moves and bool(mine)
                and min(s["start"] for s in mine) <= day <= max(s["end"] for s in mine))  # fmt: skip

    def final(x: dict[str, Any]) -> set[str]:
        """The closed accounts whose last money this can be: the text names the account, or it is the whole rest."""
        near = {i for i in last if i != x["account"] and can_have(i, x["counts_from"])}
        whole = {i for i in near if last[i]["closing"] and x["flow"] == (-1 if is_liability(accounts[i]) else 1) * last[i]["closing"]}
        number = shown_number(x, accounts)
        return near & ({number} if number else points_to(x["text"], x["account"], accounts)) or whole

    for x in list(lines):
        if x["id"] in partner or not x["flow"] or x["category"] not in (None, "Transfer"):
            continue
        there = x["with"]
        if not there and (x["category"] == "Transfer" or says_transfer(x)):
            found = [i for i, a in typed.items() if i != x["account"] and a["kind"] != "property" and in_text(x["text"], a["name"])]
            there = found[0] if len(found) == 1 else None
        if not there and (x["category"] == "Transfer" or says_transfer(x) or pays(x["text"])) and len(found := sorted(final(x))) == 1:
            there = found[0]
        if not there or accounts[there]["kind"] in BORROWED or not can_have(there, x["counts_from"]):
            continue
        new = {**x, "id": x["id"] + HALF, "account": there, "flow": -x["flow"], "category": "Transfer", "flags": [], "with": x["account"]}
        new["change"] = -new["flow"] if is_liability(accounts[there]) else new["flow"]
        x["category"] = "Transfer"
        partner |= {x["id"]: new["id"], new["id"]: x["id"]}
        lines.append(new)


def close_at_zero(lines: list[dict[str, Any]], accounts: dict[str, Any], statements: list[dict[str, Any]], typed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The user says that a closed account has nothing left, and no account of the user shows why. Then 1 line takes the rest."""
    out = []
    for i, a in accounts.items():
        sheets = [s for s in statements if s["account"] == i and s["closing"] is not None]
        if not a.get("closed") or not sheets or a["kind"] in MARKET_KINDS:
            continue
        last = max(sheets, key=lambda s: (s["end"], s["start"]))
        for day in sorted(b["date"] for b in typed if b["account"] == i and not b["amount"] and b["date"] > last["end"])[:1]:
            rest = last["closing"] + sum(x["change"] for x in lines if x["account"] == i and last["end"] < x["counts_from"] <= day and x["category"] != "Duplicate")
            if rest:
                out.append({"id": i + ZERO, "account": i, "date": day, "posted": day, "counts_from": day, "sheet": (day, day), "text": ZERO_TEXT, "hint": "", "change": -rest,
                            "flow": rest if is_liability(a) else -rest, "buys": False, "category": "Transfer", "flags": [], "with": None})  # fmt: skip
    return out
