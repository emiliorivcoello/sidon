# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The spending of the next month: 1 number, a range, and later a grade.

The number is the regular bills that must come, each with its usual amount, and the average of everything else in the last 3 months.
The range says how wrong this can be. Sidon does the same calculation for each month that is over, only with what it knew before
that month, and looks at the misses. When the user closes a month, Sidon saves the forecast for the next one. The first forecast
stays, so nobody can make it better later. When that month is complete, the dashboard says if the spending was inside the range.

1 flight in May says nothing about July. So when the user says which large costs come, or that none come, the average leaves out the
large purchases of the past, and the costs that the user named come on top."""

from __future__ import annotations

import math
from statistics import median
from typing import TYPE_CHECKING, Any

from . import analysis, money, plans, regular
from .home import Home, read_json, write_json
from .months import between, day_shift, days_apart, last_day, of, shift

if TYPE_CHECKING:
    from .dashboard import Page

FILE = "forecasts.json"
#: The average takes so many months.
MONTHS = 3
#: Fewer misses than this say nothing about the next one. Older ones than these say little about the user of today.
LEAST, MOST = 3, 12
#: The range must hold so many of 10 months.
AIM = 8
#: A purchase of more than 1 part of 10 of the usual spending of a month is large.
LARGE = 10
#: A bill that did not come for so many days after its time has stopped.
LATE = {"week": 21, "two weeks": 35, "month": 62}


def read(home: Home) -> dict[str, dict[str, Any]]:
    return read_json(home.data / FILE, {})


def expect(page: Page, month: str, everyday: bool = False) -> dict[str, Any] | None:
    """What this month costs, from the complete months just before it. Nothing in the month itself counts.
    `everyday`: without the large purchases of the past."""
    if (month, everyday) in page.expected:
        return page.expected[month, everyday]
    past = analysis.before(page, month, MONTHS)
    page.expected[month, everyday] = out = _expect(page, month, past, everyday) if past else None
    return out


def _expect(page: Page, month: str, past: list[str], everyday: bool) -> dict[str, Any]:
    bills, used = [], set()
    for b in page.bills:
        rows = [x for x in _named(page, b) if x["month"] < month]
        used |= {x["id"] for x in rows}
        if rows and (due := _due(b["every"], rows, month)):
            bills.append(due | {"name": b["name"], "every": b["every"]})
    for b in regular.find(page, past[-1]):
        used |= set(b.lines)
        count = _times(b.last, b.every, month)
        if count:
            bills.append({"name": b.name, "every": b.every, "amount": b.usual * count, "last": b.last})
    if everyday:
        used |= {i for m in past for i in large(page, m, [p for p in past if p != m])}
    rest = analysis.average([sum(page.flow(m)[1].values()) + sum(x["flow"] for x in page.lines[m] if x["id"] in used) for m in past])
    # A gift does not come again, so nobody can expect it.
    income = analysis.average([page.flow(m)[0] - page.gifts(m) for m in past])
    due = sum(b["amount"] for b in bills)
    return {"amount": max(0, due + rest), "bills": sorted(bills, key=lambda b: (-b["amount"], b["name"])), "rest": rest, "income": income, "gifts": any(page.gifts(m) for m in past), "past": past}


def large(page: Page, month: str, others: list[str]) -> set[str]:
    """The large purchases of a month, and the large refunds. A shop where the user spends about the same in each of the other
    months is no surprise, so its lines are not large. A regular bill is not large either: the forecast has it already."""
    if not others:
        return set()
    spent = {m: [x for x in page.lines[m] if x["category"] not in analysis.NOT_SPENT] for m in (*others, month)}
    usual = median(sum(page.flow(m)[1].values()) for m in others)
    most = [dict[str, int]() for _ in others]
    for shops, m in zip(most, others, strict=True):
        for x in spent[m]:
            shops[page.shop(x)] = max(shops.get(page.shop(x), 0), abs(x["flow"]))
    known = {i for b in page.bills for x in _named(page, b) for i in [x["id"]]} | {i for b in regular.find(page, month) for i in b.lines}
    return {x["id"] for x in spent[month] if abs(x["flow"]) * LARGE > usual and x["id"] not in known
            and not all(abs(x["flow"]) <= 2 * shops.get(page.shop(x), 0) for shops in most)}  # fmt: skip


def _named(page: Page, bill: dict[str, Any]) -> list[dict[str, Any]]:
    """The spending of a bill that the user named. The part of a loan payment that lowers the debt is not spending."""
    return [x for m in page.months for x in page.lines[m]
            if x["flow"] < 0 and x["category"] not in analysis.NOT_SPENT and bill["match"].upper() in x["text"].upper()]  # fmt: skip


def _due(every: str, rows: list[dict[str, Any]], month: str) -> dict[str, Any] | None:
    # The parts of 1 payment have almost the same day.
    times: list[tuple[str, int]] = []
    for x in sorted(rows, key=lambda x: x["date"]):
        if times and days_apart(times[-1][0], x["date"]) <= 3:
            times[-1] = (times[-1][0], times[-1][1] - x["flow"])
        else:
            times.append((x["date"], -x["flow"]))
    amounts, last = [v for _, v in times[-3:]], times[-1][0]
    count = _times(last, every, month)
    steady = len(amounts) < 2 or abs(amounts[-1] - amounts[-2]) * 20 <= amounts[-2]
    usual = amounts[-1] if steady or every in ("quarter", "year") else analysis.average(amounts)
    return {"amount": usual * count, "last": last} if count else None


def _times(last: str, every: str, month: str) -> int:
    """How often a bill comes in this month, after its last payment."""
    first, end = f"{month}-01", last_day(month)
    if every in LATE and day_shift(last, LATE[every]) < first:
        return 0
    if every == "month":
        return 1
    if every in ("quarter", "year"):
        return int(shift(of(last), 3 if every == "quarter" else 12) == month)
    step, day, count = 7 if every == "week" else 14, last, 0
    while (day := day_shift(day, step)) <= end:
        count += day >= first
    return count


def misses(page: Page, month: str, everyday: bool = False) -> list[int]:
    """For each complete month before this one: the real spending, less what Sidon expects for it. `everyday`: both without the
    large purchases, because the user names these."""
    out = []
    for m in between(shift(month, -MOST), shift(month, -1)):
        if m in page.months and not page.not_complete(m, spending=True) and (said := expect(page, m, everyday)):
            named = sum(x["flow"] for x in page.lines[m] if x["id"] in large(page, m, said["past"])) if everyday else 0
            out.append(sum(page.flow(m)[1].values()) + named - said["amount"])
    return out


def spread(wrong: list[int]) -> int:
    """The miss that 8 of 10 months do not pass. With few months, it is the largest one."""
    ordered = sorted(abs(v) for v in wrong)
    return ordered[min(len(ordered), math.ceil((len(ordered) + 1) * AIM / 10)) - 1]


def step(units: int, currency: str) -> int:
    """A forecast is not exact, so it shows no cents: 1,451.23 becomes 1,450."""
    one = 10 ** money.decimals(currency)
    return max(one, 10 ** max(0, len(str(max(units, 1))) - 3))


def make(page: Page, month: str, planned: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """The forecast for a month, or None when Sidon has not enough complete months to know how wrong it can be.
    `planned`: the large costs that the user expects. Without an answer it is None."""
    everyday = planned is not None
    said, wrong = expect(page, month, everyday), misses(page, month, everyday)
    if not said or len(wrong) < LEAST:
        return None
    named = sum(c["amount"] for c in planned or ())
    if (whole := said["amount"] + named) <= 0:
        return None
    size, wide = step(whole, page.currency), spread(wrong)
    near = lambda v: (v + size // 2) // size * size  # noqa: E731
    amount = near(whole)
    due = min(amount, near(sum(b["amount"] for b in said["bills"])))
    extra = {"planned": planned, "named": (named := min(amount - due, near(named)))} if everyday else {}
    return extra | {
        "on": page.home.today(), "amount": amount, "low": max(0, whole - wide) // size * size, "high": -(-(whole + wide) // size) * size,
        "bills": due, "names": [b["name"] for b in said["bills"]], "rest": amount - due - named, "income": near(said["income"]), "gifts": said["gifts"], "average": len(said["past"]), "tested": len(wrong),
    }  # fmt: skip


def look(page: Page, month: str) -> dict[str, Any] | None:
    """The saved forecast for a month. For the month after the last one that is over, also a forecast that is not saved yet."""
    return page.forecasts.get(month) or (_with_plan(page, month) if month >= page.now else None)


def _with_plan(page: Page, month: str) -> dict[str, Any] | None:
    """The forecast with the answer of the user, and the first one without it. Nobody can hide the first one."""
    planned = plans.costs(page.home, month)
    if planned is None or not (new := make(page, month, planned)):
        return make(page, month)
    old = page.forecasts.get(month) or make(page, month) or {}
    first = old.get("first") or {k: old[k] for k in ("on", "amount", "low", "high") if k in old}
    return new | ({"first": first} if first else {})


def plan(home: Home, month: str) -> None:
    """The user named the large costs of a month that has a forecast already."""
    from .dashboard import Page

    known = read(home)
    if month in known and (said := _with_plan(Page(home), month)):
        write_json(home.data / FILE, known | {month: said})


def remember(home: Home, closed: str) -> None:
    """At a close: save the forecast for the next month, if that month is not over and has none yet."""
    from .dashboard import Page

    month, known = shift(closed, 1), read(home)
    if month in known or month < of(home.today()):
        return
    if said := _with_plan(Page(home), month):
        write_json(home.data / FILE, dict(sorted((known | {month: said}).items())))


def grade(page: Page, month: str) -> dict[str, Any] | None:
    """What became of the forecast for a month that is over and complete."""
    said = page.forecasts.get(month)
    if not said or month >= page.now or month not in page.months or page.not_complete(month, spending=True):
        return None
    real = sum(page.flow(month)[1].values())
    return said | {"real": real, "outside": real - said["high"] if real > said["high"] else min(0, real - said["low"])}


def record(page: Page, month: str) -> tuple[int, int]:
    """Up to this month: how many forecasts were right, of how many."""
    done = [g for m in page.forecasts if m <= month and (g := grade(page, m))]
    return sum(not g["outside"] for g in done), len(done)


def seldom(page: Page, month: str) -> list[dict[str, Any]]:
    """The bills of a quarter or a year that must come in this month. The user can forget them."""
    said = expect(page, month)
    return [b for b in said["bills"] if b["every"] in ("quarter", "year")] if said else []


def about(units: int, currency: str) -> str:
    """An amount without cents."""
    one = 10 ** money.decimals(currency)
    text = money.show(units, currency)
    return text[: -money.decimals(currency) - 1] if one > 1 and units % one == 0 else text
