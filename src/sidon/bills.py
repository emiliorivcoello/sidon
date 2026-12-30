# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""A bill whose tip comes later. A download from the evening shows 40.00, and the next one shows 48.00.

When the files cannot prove that 2 amounts are 1 bill, Sidon asks. The answer stays in the rules, and each system uses it by itself.
Sidon never takes a line away by a guess, because 2 real purchases can look the same."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from . import money, setup_flow
from .home import Home, SidonError, read_json
from .months import day_name, day_shift, days_apart
from .twins import start_of

#: A tip is at most half of the bill.
MOST = 0.5
#: The bank changes the amount of a bill at most so many days after the purchase.
LATE = 6
KEY = "tip-"


def _is_tip(bill: int, more: int) -> bool:
    return bill < 0 < -more <= -bill * MOST


def pairs(statements: list[dict[str, Any]], lines: dict[str, Any], rules: dict[str, Any]) -> list[tuple[str, str]]:
    """2 lines of 1 day and 1 shop, each in another file, and the newer file has the larger amount."""
    files: dict[str, list[int]] = defaultdict(list)
    for n, s in enumerate(statements):
        for x in s["lines"]:
            files[x["id"]].append(n)
    groups: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for i, x in lines.items():
        if i in files and x["flow"] < 0 and x["category"] != "Duplicate":
            groups[x["account"], x["date"], start_of(x)].append(i)
    out, used = [], set(rules.get("two_bills", []))
    for ids in groups.values():
        for a in sorted(ids, key=lambda i: -lines[i]["flow"]):
            for b in sorted(ids, key=lambda i: -lines[i]["flow"]):
                older = [statements[n] for n in files[a]]
                if (not {a, b} & used and not set(files[a]) & set(files[b]) and _is_tip(lines[a]["flow"], lines[b]["flow"] - lines[a]["flow"])
                        and all(s.get("typed_balance") for s in older) and max(s["end"] for s in older) < max(statements[n]["end"] for n in files[b])):  # fmt: skip
                    out.append((a, b))
                    used |= {a, b}
    return out


def without_a_file(statements: list[dict[str, Any]], lines: dict[str, Any], rules: dict[str, Any], account: str, first: str, more: int) -> list[str]:
    """The last bills in the download before the file that starts on `first`, if a tip of this size fits. No file shows the final amount."""
    before = [s for s in statements if s["account"] == account and s.get("typed_balance") and s["start"] < first <= day_shift(s["end"], 1)]
    ids = {x["id"] for s in before for x in s["lines"] if x["date"] < first and days_apart(x["date"], s["end"]) < LATE}
    known = {*rules.get("tips", {}), *rules.get("same_bill", {})}
    return sorted((i for i in ids - known if i in lines and lines[i]["category"] != "Duplicate" and _is_tip(lines[i]["flow"], more)), key=lambda i: (lines[i]["date"], i), reverse=True)


def question(home: Home, lines: dict[str, Any], a: str, b: str) -> str:
    small, large = (money.show(-lines[i]["flow"], home.currency) for i in (a, b))
    return f"{lines[b]['text']} shows {small} and {large} on {day_name(lines[a]['date'])}. Is this 1 bill with a tip, or 2 bills?"


def answer(home: Home, line_id: str, said: str) -> str:
    """Save what the user said: "one", "two", or the final amount of a bill."""
    line_id = line_id.removeprefix(KEY)
    rules, lines = home.load("rules"), read_json(home.data / "tracker.json", {"lines": {}})["lines"]
    if said == "forget":
        found = [k for k in ("same_bill", "tips") if rules.get(k, {}).pop(line_id, None)]
        if line_id in rules.get("two_bills", []):
            found.append("two_bills")
            rules["two_bills"].remove(line_id)
        if not found:
            raise SidonError(f"There is no answer for the bill {line_id!r}.")
        home.save("rules", rules)
        return "The answer for this bill is gone, so Sidon asks again."
    items = read_json(home.data / "comparison.json", {"items": []})["items"]
    item = next((i for i in items if i["id"] == KEY + line_id), None)
    if said in ("one", "two"):
        if item is None:
            raise SidonError(f"There is no open question about the bill {line_id!r}. Run `sidon differences` to see the list.")
        if said == "one":
            rules["same_bill"] = rules.get("same_bill", {}) | {line_id: item["final"]}
        else:
            rules["two_bills"] = [*rules.get("two_bills", []), line_id]
        home.save("rules", rules)
        return f"{lines[line_id]['text']} on {day_name(lines[line_id]['date'])}: {'1 bill, with the larger amount' if said == 'one' else '2 bills'}"
    broken = next((i for i in items if line_id in i.get("bills", {})), None)
    if broken is None:
        raise SidonError(f"Sidon does not ask for the final amount of {line_id!r}. Run `sidon differences` to see the list.")
    line, full = lines[line_id], setup_flow.amount(home, said)
    more = full + line["flow"]
    if not 0 < more <= -line["flow"] * MOST:
        raise SidonError(f"The bill shows {money.show(-line['flow'], home.currency)}. The final amount must be larger, and the tip at most half of the bill.")
    rules["tips"] = rules.get("tips", {}) | {line_id: {"amount": more if broken["debt"] else -more, "day": broken["day"]}}
    if line_id in rules["lines"]:  # The tip belongs to the category that the user chose for the bill.
        rules["lines"][f"{line_id}+tip"] = rules["lines"][line_id]
    home.save("rules", rules)
    return f"{line['text']} on {day_name(line['date'])}: {money.show(full, home.currency)}, with a tip of {money.show(more, home.currency)}"
