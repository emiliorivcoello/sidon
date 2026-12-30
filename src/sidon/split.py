# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The parts of 1 line, as the user says them: 60.00 is food, and the rest is a gift.

Sidon keeps them in the rules. Both systems divide the line by themselves."""

from __future__ import annotations

from typing import Any

from . import money, setup_flow
from .home import GIFT, Home, SidonError, read_json
from .months import day_name

REST = "rest"
FORM = """Give the parts like this: '{"Groceries": "60.00", "Family": "rest"}'. For a note or an account, use a list: \
'[{"category": "Groceries", "amount": "60.00"}, {"category": "Family", "amount": "rest", "note": "Gift"}]'."""


def _lines(home: Home) -> dict[str, dict[str, Any]]:
    return read_json(home.data / "tracker.json", {"lines": {}})["lines"]


def find(home: Home, text: str) -> list[str]:
    """The lines with this text, the newest first, so that the assistant can see their ids."""
    fits = sorted(((x["date"], i, x) for i, x in _lines(home).items() if text.casefold() in x["text"].casefold()), reverse=True)
    return [f"{i} {day} {money.show(x['flow'], home.currency)} {x['text']} ({x['category']})" for day, i, x in fits]


def save(home: Home, line_id: str, wanted: Any) -> str:
    """Keep the parts of a line. They must add up to the line, to the last cent."""
    rules, lines = home.load("rules"), _lines(home)
    line = lines.get(line_id)
    if line is None or "+" in line_id:
        raise SidonError(f"There is no line {line_id!r}. Run `sidon split TEXT` with a part of its text to see the ids.")
    old = rules.get("splits", {}).get(line_id)
    whole = sum(p["amount"] for p in old["parts"]) if old else abs(line["flow"])
    rows = [{"category": c, "amount": a} for c, a in wanted.items()] if isinstance(wanted, dict) else wanted
    if not isinstance(rows, list) or len(rows) < 2 or not all(isinstance(r, dict) and {"category", "amount"} <= set(r) <= {"category", "amount", "note", "account"} for r in rows):
        raise SidonError(f"A split needs 2 parts or more. {FORM}")
    known = [*home.settings["categories"], "Income", GIFT, "Transfer"]
    parts: list[dict[str, Any]] = []
    for r in rows:
        category = "Transfer" if r.get("account") else str(r["category"])
        if category not in known:
            raise SidonError(f"{category!r} is not a category. Categories: {', '.join(known)}. To add one, run `sidon category add NAME`.")
        size = None if str(r["amount"]).strip().casefold() == REST else setup_flow.amount(home, r["amount"])
        if size is not None and size <= 0:
            raise SidonError("Each part needs an amount above 0, without a sign.")
        part = {"category": category, "amount": size}
        if note := " ".join(str(r.get("note") or "").split()):
            part["note"] = note
        if r.get("account"):
            part["account"] = home.account(str(r["account"]))["id"]
        parts.append(part)
    left = whole - sum(p["amount"] or 0 for p in parts)
    open_parts = [p for p in parts if p["amount"] is None]
    show = lambda v: money.show(v, home.currency)  # noqa: E731
    if len(open_parts) > 1:
        raise SidonError(f'Only 1 part can be "{REST}".')
    if left < 0 or (open_parts and not left) or (not open_parts and left):
        raise SidonError(f"The parts add up to {show(whole - left)}, and the line is {show(whole)}." + ("" if open_parts or left < 0 else f' Use "{REST}" for the last part.'))
    for p in open_parts:
        p["amount"] = left
    text = old["text"] if old else line["text"]
    rules["splits"] = rules.get("splits", {}) | {line_id: {"parts": parts, "text": text, "date": line["date"]}}
    _forget(rules, line_id)
    home.save("rules", rules)
    for test in home.tests.glob(f"{line_id}*.json"):  # The test of an older choice for the whole line.
        test.unlink()
    return f"{text}, {show(whole)} on {day_name(line['date'])}: " + ", ".join(f"{show(p['amount'])} {p.get('note') or p['category']}" for p in parts)


def _forget(rules: dict[str, Any], line_id: str) -> None:
    """An older choice for this line, or for 1 of its parts, does not fit the new parts."""
    for part in ("lines", "between"):
        if part in rules:
            rules[part] = {i: v for i, v in rules[part].items() if i.partition("+part")[0] != line_id}


def undo(home: Home, line_id: str) -> str:
    rules = home.load("rules")
    if line_id not in rules.get("splits", {}):
        raise SidonError(f"The line {line_id!r} has no parts.")
    gone = rules["splits"].pop(line_id)
    _forget(rules, line_id)
    home.save("rules", rules)
    return gone["text"]


def lost(home: Home) -> list[str]:
    """The splits that fit no line any more, for example because another file replaced the statement."""
    splits, lines = home.load("rules").get("splits", {}), _lines(home)
    out = []
    for i, s in splits.items():
        if lines and (i not in lines or f"{i}+part2" not in lines):
            out.append(f"You divided {s['text']} of {day_name(s['date'])} into parts. That line is not the same any more, so the parts do not count. Divide it again.")
    return out
