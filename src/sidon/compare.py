# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Compare the 2 systems by calendar month. This is the only place that reads both results.

Each difference gets one of three explanations, and each explanation must be proven from the
statements: `timing`, `missing data` or `error`. What is not proven is an error. Nothing here
changes a number."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from . import money
from .home import MARKET_KINDS, Home, SidonError, is_liability, read_json, write_json
from .months import between, day_name, day_shift, days_apart, last_day, name, of, shift

SAME, TIMING, MISSING, ERROR = "same", "timing", "missing data", "error"
#: 2 files can show the same line with different dates: the purchase and the posting.
TWIN_DAYS = 5
#: How 2 files can show the same line, the best match first.
SAME_LINE = (("text", "date", "booked"), ("date", "booked"), ("text", "date"), ("date",), ("booked",))


def run(home: Home) -> dict[str, Any]:
    tracker = read_json(home.data / "tracker.json")
    books = read_json(home.data / "books.json")
    if tracker is None or books is None:
        raise SidonError("A system has no result, so there is nothing to compare.")
    accounts = {a["id"]: a for a in home.load("accounts") if a.get("opening")}
    duplicates = {i for i, c in home.load("rules")["lines"].items() if c == "Duplicate"}
    statements = [s | {"lines": [x for x in s["lines"] if x["id"] not in duplicates]}
                  for s in read_json(home.data / "statements.json", {}).values() if s["account"] in accounts]  # fmt: skip
    items = [*breaks(home, accounts, statements), *balance_items(home, accounts, statements, tracker, books),
             *line_items(home, tracker, books), *total_items(home, tracker, books),
             *growth_items(home, accounts, tracker, books), *change_items(home, accounts, tracker, books)]  # fmt: skip
    if books["trial_balance"]:
        items.append(_item("ledger", "", ERROR, books["trial_balance"], "The postings of the ledger do not add up to zero."))
    items.sort(key=lambda i: (i["month"], i["id"]))
    months = sorted(set(tracker["balances"]) | set(tracker["months"]) | set(books["balances"]) | set(books["months"]))
    result = {
        "items": items,
        "months": {m: _status(in_month(items, m)) for m in months},
        # An item with a cause has the same origin as another item, so it does not count twice.
        "open": [i["id"] for i in items if i["why"] == ERROR and "cause" not in i],
        "status": _status(items),
    }  # fmt: skip
    write_json(home.data / "comparison.json", result)
    return result


def in_month(items: list[dict[str, Any]], month: str) -> list[dict[str, Any]]:
    """The items of a month. A missing statement belongs to each month that it leaves open."""
    return [i for i in items if month == i["month"] or month in i.get("months", ())]


def _status(items: list[dict[str, Any]]) -> str:
    kinds = {i["why"] for i in items}
    return next((k for k in (ERROR, MISSING, TIMING) if k in kinds), SAME)


def _item(key: str, month: str, why: str, amount: int, text: str, **more: Any) -> dict[str, Any]:
    return {"id": key, "month": month, "why": why, "amount": amount, "text": text, **more}


def chain(statements: list[dict[str, Any]], account: str) -> list[dict[str, Any]]:
    """The statements with printed balances of one account, in order, without overlaps."""
    out: list[dict[str, Any]] = []
    mine = [s for s in statements if s["account"] == account and s["opening"] is not None and s["closing"] is not None]
    for s in sorted(mine, key=lambda s: (s["end"], s["start"]), reverse=True):
        if not out or s["end"] < out[-1]["start"]:
            out.append(s)
    return out[::-1]


def breaks(home: Home, accounts: dict[str, Any], statements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Does each statement start with the balance that the lines before it lead to?"""
    out = []
    for account_id, account in accounts.items():
        for step in _steps(account, statements, _lines(statements, account_id)):
            key = f"break-{account_id}-{step['start']}"
            if step["missing"]:
                first, last = map(day_name, step["missing"])
                text = (f"{account['name']}: no statement covers {first} to {last}. The balance moved by "
                        f"{money.show(step['amount'], home.currency, True)} in that time.")  # fmt: skip
                out.append(_item(key, of(step["start"]), MISSING, step["amount"], text, account=account_id,
                                 months=between(*map(of, step["missing"])),
                                 fix="Add the statement for these dates."))  # fmt: skip
            else:
                printed, other = (money.show(v, home.currency) for v in (step["printed"], step["printed"] - step["amount"]))
                text = f"{account['name']}: the statement " + (
                    f"to {day_name(step['day'])} closes with {printed}, but the starting balance leads to {other}." if step["closes"] else
                    f"from {day_name(step['day'])} opens with {printed}, but the balance before it was {other}.")  # fmt: skip
                fix = "Check the reader and the starting balance of this account against the statement."
                if step["typed"]:
                    text += " This file prints no balance, so the number comes from a balance that you typed."
                    fix = ("Compare the typed balance with the bank's site. To correct it, run `sidon statements --take-back ID`, "
                           "and then `sidon read FILE --balance AMOUNT DATE` again.")  # fmt: skip
                out.append(_item(key, of(step["start"]), ERROR, step["amount"], text, account=account_id, fix=fix))
    return out


def _steps(account: dict[str, Any], statements: list[dict[str, Any]], lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each place where a printed balance is not the balance before it plus the lines."""
    if account["kind"] in MARKET_KINDS:
        return []  # The value of an investment also moves between 2 statements.
    first, have = account["opening"]["date"], account["opening"]["amount"]
    reach, out = first, []
    for s in sorted((s for s in statements if s["account"] == account["id"]), key=lambda s: (s["start"], s["end"])):
        if s["start"] <= first < s["end"] and s["closing"] is not None:
            # The user chose a starting balance from the middle of this statement.
            after = sum(x["change"] for x in lines if first < x["booked"] <= s["end"])
            amount = s["closing"] - have - after
            if amount and amount != -_rest_of_day(lines, s, s["end"]):
                out.append({"start": day_shift(first, 1), "closes": True, "day": s["end"], "printed": s["closing"], "amount": amount, "missing": None, "typed": bool(s.get("typed_balance"))})
                have += amount
        elif s["start"] > first and s["opening"] is not None:
            before = sum(x["change"] for x in lines if first < x["booked"] < s["start"])
            amount = s["opening"] - have - before - _rest_of_day(lines, s, s["start"])
            if amount:
                hole = (day_shift(reach, 1), day_shift(s["start"], -1))
                out.append({"start": s["start"], "closes": False, "day": s["start"], "printed": s["opening"], "amount": amount,
                            "missing": hole if hole[0] <= hole[1] else None, "typed": bool(s.get("typed_balance"))})  # fmt: skip
                have += amount
        reach = max(reach, s["end"])
    return out


def _rest_of_day(lines: list[dict[str, Any]], s: dict[str, Any], day: str) -> int:
    """What other files add on the first or the last day of a file. A file can start or end in the middle of a day."""
    return sum(x["change"] for x in lines if x["booked"] == day) - sum(x["change"] for x in s["lines"] if _booked(x, s) == day)


def balance_items(home: Home, accounts: dict[str, Any], statements: list[dict[str, Any]],
                  tracker: dict[str, Any], books: dict[str, Any]) -> list[dict[str, Any]]:  # fmt: skip
    out = []
    show = lambda v: money.show(v, home.currency, True)  # noqa: E731
    for account_id, account in accounts.items():
        lines = _lines(statements, account_id)
        steps = _steps(account, statements, lines)
        # The halves of moves that no statement of this account shows. `line_items` checks that both systems have them.
        lines += [{"booked": x["booked"], "change": -x["flow"] if is_liability(account) else x["flow"]}
                  for i, x in tracker["lines"].items() if i.endswith("+half") and x["account"] == account_id and i in books["lines"]]  # fmt: skip
        open_since: tuple[int, str] | None = None
        for month in sorted(tracker["balances"]):
            seen = tracker["balances"][month].get(account_id)
            if seen is None:
                continue
            key = f"balance-{account_id}-{month}"
            have = _ledger(books, month).get(account_id)
            if have is None:
                out.append(_item(key, month, ERROR, seen["amount"], f"{account['name']}: the ledger has no balance for {name(month)}.", account=account_id))
                continue
            diff = have - seen["amount"]
            if not diff:
                continue
            later = sum(x["change"] for x in lines if seen["date"] < x["booked"] <= last_day(month))
            # The last balance of a file can be from the middle of its last day. The next file has the rest of that day.
            evening = {_rest_of_day(lines, s, s["end"]) for s in statements if s["account"] == account_id and s["end"] == seen["date"]}
            past = [k for k in steps if k["start"] <= seen["date"]]
            lost = -sum(k["amount"] for k in past)
            when = f"at the end of {name(month)}"
            if diff - later - lost not in {0, *evening}:
                rest = diff - later - lost
                # The same amount one month later is the same problem, not a new one.
                more = {"cause": open_since[1]} if open_since and open_since[0] == rest else {}
                out.append(_item(key, month, ERROR, diff, f"{account['name']}: the systems differ by {show(diff)} {when}. {show(rest)} of it has no explanation.",
                                 account=account_id, fix="Check the statements of this month against the reader.", **more))  # fmt: skip
                open_since = (rest, more.get("cause", key))
            elif lost:
                bad = [k for k in past if not k["missing"]]
                cause = f"break-{account_id}-{(bad or past)[0]['start']}"
                why = "2 statements do not join" if bad else "a statement is missing"
                rest = f" The other {show(diff - lost)} is timing: these lines came after the last printed balance, from {day_name(seen['date'])}." if diff != lost else ""
                part = f"{show(lost)} of it is there because {why}.{rest}" if rest else f"The reason: {why}."
                out.append(_item(key, month, ERROR if bad else MISSING, diff, f"{account['name']}: the ledger differs by {show(diff)} {when}. {part}",
                                 account=account_id, cause=cause))  # fmt: skip
            else:
                out.append(_item(key, month, TIMING, diff, f"{account['name']}: the last printed balance is from {day_name(seen['date'])}. "
                                 f"Lines after it add {show(diff)} by the end of {name(month)}.", account=account_id))  # fmt: skip
    return out


def _ledger(books: dict[str, Any], month: str) -> dict[str, int]:
    """The ledger keeps its last balance when a month has no entries."""
    last = max(books["balances"], default="")
    return books["balances"].get(month) or (books["balances"].get(last, {}) if month > last else {})


def _booked(x: dict[str, Any], s: dict[str, Any]) -> str:
    return min(max(x["posted"], s["start"]), s["end"])


def _lines(statements: list[dict[str, Any]], account: str) -> list[dict[str, Any]]:
    """The day and the change of each line, counted from the statements and not from a system."""
    used = chain(statements, account)
    out = [{"booked": _booked(x, s), **x} for s in used for x in s["lines"]]
    for s in sorted((s for s in statements if s["account"] == account and s not in used), key=lambda s: (s["end"], s["start"]), reverse=True):
        new = sorted(({"booked": _booked(x, s), **x} for x in s["lines"]), key=lambda x: not _covered(x["booked"], s, used))
        near = [x for x in out if s["start"] <= x["booked"] <= s["end"] or s["start"] <= x["date"] <= s["end"]]
        inside = [x for x in near if s["start"] < min(x["booked"], x["date"]) and max(x["booked"], x["date"]) < s["end"]]
        edge = [x for x in near if x not in inside]
        # Take away the lines that are already there. A file is complete between its first and its last
        # day, so for these lines the amount is enough. At the edges, a date must be the same too.
        for old, ways in ((inside, (*SAME_LINE, ())), (edge, SAME_LINE)):
            for same in ways:
                left = Counter((x["change"], *(x[k] for k in same)) for x in old)
                here = Counter((x["change"], *(x[k] for k in same)) for x in new)
                old, new = _without(old, here, same), _without(new, left, same)
        out += [x for x in new if not _covered(x["booked"], s, used)]
        used = [*used, s]
    return out


def _without(rows: list[dict[str, Any]], gone: Counter[tuple[Any, ...]], same: tuple[str, ...]) -> list[dict[str, Any]]:
    gone, out = gone.copy(), []
    for x in rows:
        key = (x["change"], *(x[k] for k in same))
        if gone[key] > 0:
            gone[key] -= 1
        else:
            out.append(x)
    return out


def _covered(day: str, s: dict[str, Any], used: list[dict[str, Any]]) -> bool:
    """A longer file can still add to the first and the last day of another file: that day can be half full."""
    return any(t["start"] <= day <= t["end"] and not (day == t["start"] > s["start"]) and not (day == t["end"] < s["end"]) for t in used)


def line_items(home: Home, tracker: dict[str, Any], books: dict[str, Any]) -> list[dict[str, Any]]:
    """Did both systems use each line, and use it in the same way?"""
    out = []
    twins = _twins(tracker, books)
    for line_id in sorted(set(tracker["lines"]) | set(books["lines"]) - set(twins.values())):
        twin = twins.get(line_id)
        a, b = tracker["lines"].get(line_id), books["lines"].get(twin or line_id)
        line = a or b
        if a and b and a["category"] == b["category"] and a["month"] == b["month"] and a["flow"] == b["flow"]:
            continue
        if a and not b and a["category"] == "Duplicate":
            continue
        same = {"line": line_id} | ({"twin": twin} if twin else {})
        what = f"{day_name(line['date'])}, {line['text']}, {money.show(line['flow'], home.currency)}"
        if a and b and a["month"] != b["month"] and a["category"] == b["category"]:
            out.append(_item(f"line-{line_id}", a["month"], TIMING, line["flow"], f"{what}: counted in {name(a['month'])} by one system and in {name(b['month'])} by the other.", **same))
            continue
        if a and b:
            text = f"{what}: the tracker says {a['category']}, the ledger says {b['category']}."
            choices = sorted({a["category"], b["category"]})
        else:
            text = f"{what}: only the {'tracker' if a else 'ledger'} counts this line."
            choices = [line["category"], "Duplicate"]
        out.append(_item(f"line-{line_id}", line["month"], ERROR, line["flow"], text, **same, choices=choices,
                         fix="Choose the correct category. Sidon saves the choice as a rule for this line and as a test."))  # fmt: skip
    return out


def _twins(tracker: dict[str, Any], books: dict[str, Any]) -> dict[str, str]:
    """The same line from 2 files. A PDF and a CSV can give it another text and another date, and
    each system can choose another file. Each line is the twin of 1 other line at most."""
    alone: dict[tuple[str, int], list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    for j, y in books["lines"].items():
        if j not in tracker["lines"]:
            alone[y["account"], y["flow"]].append((j, y))
    pairs = []
    for i, x in tracker["lines"].items():
        if i in books["lines"] or x["category"] == "Duplicate":
            continue
        for j, y in alone[x["account"], x["flow"]]:
            apart = days_apart(x["date"], y["date"])
            if apart <= TWIN_DAYS:
                pairs.append((x["booked"] != y["booked"], x["category"] != y["category"], apart, i, j))
    out: dict[str, str] = {}
    used: set[str] = set()
    for *_, i, j in sorted(pairs):
        if i not in out and j not in used:
            out[i] = j
            used.add(j)
    return out


def total_items(home: Home, tracker: dict[str, Any], books: dict[str, Any]) -> list[dict[str, Any]]:
    """The totals themselves, so that a wrong sum cannot hide behind lines that agree."""
    out = []
    explained: Counter[tuple[str, str]] = Counter()
    for side, system in ((1, books), (-1, tracker)):
        for line in system["lines"].values():
            if line["category"] == "Income":
                explained[(line["month"], "Income")] += side * line["flow"]
            elif line["category"] not in ("Transfer", "Value change", "Duplicate"):
                explained[(line["month"], line["category"])] -= side * line["flow"]
    for month in sorted(set(tracker["months"]) | set(books["months"])):
        t = tracker["months"].get(month, {"income": 0, "spending": {}})
        b = books["months"].get(month, {"income": 0, "spending": {}})
        pairs = {"Income": (t["income"], b["income"])}
        for category in set(t["spending"]) | set(b["spending"]):
            pairs[category] = (t["spending"].get(category, 0), b["spending"].get(category, 0))
        for category, (x, y) in sorted(pairs.items()):
            if y - x != explained[(month, category)]:
                out.append(_item(f"total-{month}-{category}", month, ERROR, y - x, f"{category} in {name(month)}: the totals differ by {money.show(y - x, home.currency, True)}, but the lines do not show why.",
                                 fix="Report this as a problem in Sidon. Describe it without real data."))  # fmt: skip
    return out


def growth_items(home: Home, accounts: dict[str, Any], tracker: dict[str, Any], books: dict[str, Any]) -> list[dict[str, Any]]:
    """The growth of each investment. The tracker takes the value less the money that went in. The ledger adds up each change in value."""
    out = []
    for i, account in accounts.items():
        have = books["growth"].get(i, {})
        last, since = 0, ""
        for month, row in sorted(tracker["portfolio"].items()):
            seen = row.get(i)
            if not seen or seen["growth"] is None or month not in have or books["balances"][month].get(i) != seen["value"]:
                continue  # A balance that is not the same has its own item.
            diff = have[month] - seen["growth"]
            if diff:
                key = f"growth-{i}-{month}"
                more = {"cause": since} if diff == last else {}
                out.append(_item(key, month, ERROR, diff, f"{account['name']}: the systems see a different growth in {name(month)}. The difference is {money.show(diff, home.currency, True)}.",
                                 account=i, fix="Look at the lines of this account that move money in or out.", **more))  # fmt: skip
                since = since if more else key
            last = diff
    return out


def change_items(home: Home, accounts: dict[str, Any], tracker: dict[str, Any], books: dict[str, Any]) -> list[dict[str, Any]]:
    """Why the net worth changed. The tracker stops at the last printed balance and the ledger at the end of
    the month. So the lines between these 2 days, and nothing else, can make a difference."""
    out = []
    for i, x in sorted(tracker["lines"].items()):
        y = books["lines"].get(i)
        if y and x["category"] == y["category"] and x["alone"] != y["alone"]:
            out.append(_item(f"half-{i}", x["month"], ERROR, x["flow"], f"{day_name(x['date'])}, {x['text']}, {money.show(x['flow'], home.currency)}: only the {'ledger' if x['alone'] else 'tracker'} finds the other half of this transfer.",
                             fix="Look first at the other differences with this amount. If there is none, report this as a problem in Sidon, without real data."))  # fmt: skip
    market = {i: -1 if is_liability(a) else 1 for i, a in accounts.items() if a["kind"] in MARKET_KINDS}
    for month, seen in sorted(tracker["changes"].items()):
        first, last = tracker["balances"][shift(month, -1)], tracker["balances"][month]
        ours = [x for x in tracker["lines"].values() if x["category"] != "Duplicate" and first[x["account"]]["date"] < x["booked"] <= last[x["account"]]["date"]]
        theirs = [x for x in books["lines"].values() if of(x["booked"]) == month]
        start, end = _ledger(books, shift(month, -1)), _ledger(books, month)
        told = Counter(one_side=0, value=sum(side * (end[i] - start[i] - last[i]["amount"] + first[i]["amount"]) for i, side in market.items()))
        for way, lines in ((1, theirs), (-1, ours)):
            told["one_side"] += way * sum(x["flow"] for x in lines if x["alone"])
            told["value"] -= way * sum(x["flow"] for x in lines if x["account"] in market and x["category"] != "Value change")
            told["value"] += way * sum(x["flow"] for x in lines if x["account"] not in market and x["category"] == "Value change")
        for part, what in (("one_side", "The transfers with only 1 side"), ("value", "The change in value")):
            diff = books["changes"].get(month, {}).get(part, 0) - seen[part]
            if diff != told[part]:
                out.append(_item(f"change-{month}-{part}", month, ERROR, diff - told[part], f"{what} in {name(month)}: the systems differ by {money.show(diff - told[part], home.currency, True)}, and no line and no balance shows why.",
                                 fix="Report this as a problem in Sidon. Describe it without real data."))  # fmt: skip
    return out


def approve(home: Home, item_id: str, category: str) -> dict[str, Any]:
    """Save the user's choice for one line: a rule, and a test that keeps it true."""
    result = read_json(home.data / "comparison.json", {"items": []})
    item = next((i for i in result["items"] if i["id"] == item_id), None)
    if item is None:
        raise SidonError(f"There is no open difference {item_id!r}.")
    if "line" not in item:
        raise SidonError("This difference has no automatic fix. " + item.get("fix", ""))
    known = {*home.settings["categories"], "Income", "Transfer", "Value change", "Duplicate"}
    if category not in known:
        raise SidonError(f"{category!r} is not a category. Categories: {', '.join(sorted(known))}.")
    rules = home.load("rules")
    test = {"line": item["line"], "category": category, "why": item["text"]}
    if "twin" in item:
        test["twin"] = item["twin"]
    rules["lines"] |= {test[k]: category for k in ("line", "twin") if k in test}
    home.save("rules", rules)
    write_json(home.tests / f"{item['line']}.json", test)
    return test


def run_tests(home: Home) -> list[str]:
    """Check every saved choice against both results."""
    out = []
    results = {n: read_json(home.data / f"{f}.json") for n, f in (("tracker", "tracker"), ("ledger", "books"))}
    for path in sorted(home.tests.glob("*.json")):
        test = read_json(path)
        for system, result in results.items():
            lines = (result or {"lines": {}})["lines"]
            line = lines.get(test["line"]) or lines.get(test.get("twin", ""))
            category = line["category"] if line else "Duplicate"
            if category != test["category"]:
                got = "does not count" if category == "Duplicate" else f"says {category} for"
                out.append(f"The {system} {got} a line that must be {test['category']}. You chose this: {test['why']}")
    return out
