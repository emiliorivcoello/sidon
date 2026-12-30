# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""What a month looked like when the user closed it, and what changed after that.

A late statement, a new rule or a corrected balance can change a month that the user already looked at. Sidon does not stop
such a change, because it can be right. But it says so, until the user closes the month again."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from . import __version__, money
from .home import Home, is_liability, read_json, write_json
from .months import day_name, last_day, name

FILE = "closed.json"
NOT_MONEY = ("Transfer", "Value change", "Duplicate")
#: The end of the id of a line that both systems add, because no statement shows it.
NO_STATEMENT = "+half"


def read(home: Home) -> dict[str, Any]:
    return read_json(home.data / FILE, {})


def picture(tracker: dict[str, Any], month: str) -> dict[str, Any]:
    """The lines and the balances of a month. A duplicate is not a line of the month."""
    lines = {i: [x["account"], x["date"], x["text"], x["flow"], x["category"]] for i, x in tracker["lines"].items() if x["month"] == month and x["category"] != "Duplicate"}
    return {"lines": lines, "balances": {i: b["amount"] for i, b in tracker["balances"].get(month, {}).items()}}


def remember(home: Home, months: list[str]) -> None:
    """Keep the picture of each month, and the accounts whose statements stop before the month ends."""
    tracker = read_json(home.data / "tracker.json")
    if not tracker or not months:
        return
    known, today = read(home), home.today()
    for month in months:
        known[month] = {"on": today, "version": __version__, "waiting": waiting(home, month)} | picture(tracker, month)
    write_json(home.data / FILE, dict(sorted(known.items())))


def waiting(home: Home, month: str) -> list[str]:
    """The accounts with statements that do not reach the end of the month yet."""
    reach: dict[str, str] = {}
    for r in read_json(home.data / "statements.json", {}).values():
        reach[r["account"]] = max(reach.get(r["account"], ""), r["end"])
    return sorted(i for i, day in reach.items() if day < last_day(month))


def changes(home: Home) -> list[dict[str, Any]]:
    """Each closed month that is not the same now. `late`: only the lines that the close was waiting for arrived."""
    known, tracker = read(home), read_json(home.data / "tracker.json")
    if not known or not tracker:
        return []
    out = []
    for month, old in known.items():
        now = picture(tracker, month)
        if old["lines"] == now["lines"] and old["balances"] == now["balances"]:
            continue
        gone, new, moved = _compare(old["lines"], now["lines"])
        accounts = {a["id"]: a for a in home.load("accounts")}
        values = {i: (old["balances"].get(i), v) for i, v in now["balances"].items() if old["balances"].get(i) != v}
        values |= {i: (v, None) for i, v in old["balances"].items() if i not in now["balances"]}
        if not (gone or new or moved or values):
            continue
        late = not gone and not moved and {x[0] for x in new} | set(values) <= set(old["waiting"])
        row = {"month": month, "late": late, "text": _text(home, month, old, accounts, gone, new, moved, values, late)}
        # Only the categories are not the same, and Sidon is not the same.
        out.append(row | ({"sorted": len(moved)} if old["version"] != __version__ and not (gone or new or values) else {}))
    return out


def texts(rows: list[dict[str, Any]]) -> list[str]:
    """1 sentence for each month. A new version of Sidon can sort the lines of all months in a better way, and that is 1 message."""
    same = [r for r in rows if r.get("sorted")]
    if len(same) < 2:
        return [r["text"] for r in rows]
    names = [name(r["month"]) for r in same]
    where = f"{', '.join(names[:-1])} and {names[-1]}" if len(names) < 5 else f"the months from {names[0]} to {names[-1]}"
    return [f"Sidon has a new version since you closed {where}. So {sum(r['sorted'] for r in same)} lines of these months have another category now. No line and no balance changed.",
            *(r["text"] for r in rows if not r.get("sorted"))]  # fmt: skip


def _compare(old: dict[str, list[Any]], now: dict[str, list[Any]]) -> tuple[list[Any], list[Any], list[Any]]:
    """The lines that went away, the new ones, and the ones with another category. A line can come back from another
    file with another text. So a line with the same account, amount and category is the same line."""
    moved = [(old[i], now[i]) for i in old if i in now and old[i][3] == now[i][3] and old[i][4] != now[i][4]]
    gone = [x + [i] for i, x in old.items() if i not in now or now[i][3] != x[3]]
    new = [x + [i] for i, x in now.items() if i not in old or old[i][3] != x[3]]
    key = lambda x: (x[0], x[3], x[4])  # noqa: E731
    both = Counter(map(key, gone)) & Counter(map(key, new))
    return _less(gone, both.copy(), key), _less(new, both.copy(), key), moved


def _less(rows: list[Any], away: Counter[Any], key: Any) -> list[Any]:
    out = []
    for x in rows:
        if away[key(x)] > 0:
            away[key(x)] -= 1
        else:
            out.append(x)
    return out


def _text(home: Home, month: str, old: dict[str, Any], accounts: dict[str, Any], gone: list[Any], new: list[Any], moved: list[Any], values: dict[str, Any], late: bool) -> str:
    show = lambda v, sign=True: money.show(v, home.currency, sign)  # noqa: E731
    sums: dict[str, int] = defaultdict(int)
    for side, rows in ((-1, gone), (1, new), (-1, [a for a, _ in moved]), (1, [b for _, b in moved])):
        for _, _, _, flow, category, *_ in rows:
            if category not in NOT_MONEY:
                sums["Income" if category == "Income" else category] += side * (flow if category == "Income" else -flow)
    parts = [f"{c} {show(v)}" for c, v in sorted(sums.items(), key=lambda kv: -abs(kv[1])) if v]
    said = [", ".join(parts[:4]) + (f" and {len(parts) - 4} more categories" if len(parts) > 4 else "")] if parts else []
    # The other side of a move that no statement shows is not a new line for the user. The line with the new category says it.
    seen = [[x for x in rows if not (moved and str(x[5]).endswith(NO_STATEMENT))] for rows in (new, gone)]
    for rows, one, many in ((seen[0], "1 new line", "new lines"), (seen[1], "1 line went away", "lines went away"), (moved, "1 line has another category", "lines have another category")):
        if rows:
            x = rows[0][-1] if isinstance(rows[0], tuple) else rows[0]
            said.append(f"{one}: {x[2]}, {show(x[3], False)} on {day_name(x[1])}" if len(rows) == 1 else f"{len(rows)} {many}")
    # The lines explain a balance that moved by the same amount.
    flows: dict[str, int] = defaultdict(int)
    for side, rows in ((-1, gone), (1, new)):
        for x in rows:
            flows[x[0]] += side * x[3]
    for i, (before, after) in values.items():
        label = accounts.get(i, {"name": i})["name"]
        if before is None or after is None:
            said.append(f"{label} {'has a balance now' if before is None else 'has no balance any more'}")
        elif (after - before) * (-1 if i in accounts and is_liability(accounts[i]) else 1) != flows[i]:
            said.append(f"the balance of {label} is {show(after, False)}, and it was {show(before, False)}")
    newer = " Sidon has a new version since then." if old["version"] != __version__ else ""
    if late:
        return f"{name(month)}: the lines that were missing at the close are here now. {'. '.join(s[0].upper() + s[1:] for s in said)}."
    return f"{name(month)} changed after you closed it on {day_name(old['on'])}. {'. '.join(s[0].upper() + s[1:] for s in said)}.{newer}"
