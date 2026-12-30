# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The dashboard for a whole year. It adds up the months that are over, and compares them with the same months a year before."""

from __future__ import annotations

from collections import defaultdict
from html import escape
from typing import Any

from . import analysis, compare, dashboard, labels, money, regular
from .dashboard import Page
from .home import is_liability
from .months import day_name, name, shift
from .setup_flow import EVERY

#: A year with 1 month says no more than the month.
LEAST = 2


def months(page: Page, year: str) -> list[str]:
    """The months of this year that are over."""
    return [m for m in page.months if m[:4] == year and m < page.now]


def years(page: Page) -> list[str]:
    return [y for y in sorted({m[:4] for m in page.months}) if len(months(page, y)) >= LEAST]


def before(page: Page, shown: list[str]) -> list[str]:
    """The same months a year before, if Sidon has all of them."""
    old = [shift(m, -12) for m in shown]
    return old if all(m in page.months for m in old) else []


def span(shown: list[str]) -> str:
    return f"{name(shown[0]).split()[0]} to {name(shown[-1])}"


def add_up(page: Page, shown: list[str]) -> tuple[int, dict[str, int]]:
    income, spending = 0, defaultdict(int)
    for m in shown:
        got, spent = page.flow(m)
        income += got
        for c, v in spent.items():
            spending[c] += v
    return income, {c: v for c, v in spending.items() if v}


def start(page: Page, shown: list[str]) -> str | None:
    """The month whose net worth is the start of the year: the last month before it, or the first one that Sidon knows."""
    return next((m for m in (shift(shown[0], -1), *shown[:-1]) if m in page.months and page.worth(m) is not None), None)


def bills(page: Page, shown: list[str]) -> list[tuple[str, str, int]]:
    """Each regular bill: its name, how often it comes, and what it costs in a year."""
    out = []
    for b in page.bills:
        times = [v for m, (_, v) in regular.paid(page, b).items() if m in shown]
        usual = analysis.average(times[-3:]) if times and b["every"] == "month" else b["amount"]
        out.append((b["name"], b["every"], usual * EVERY[b["every"]]))
    out += [(b.name, b.every, b.usual * EVERY[b.every]) for b in regular.find(page, shown[-1])]
    return sorted(out, key=lambda b: (-b[2], b[0]))


def purchases(page: Page, shown: list[str]) -> list[dict[str, Any]]:
    """What the user bought, the largest first, without the regular bills."""
    known = {i for b in regular.find(page, shown[-1]) for i in b.lines}
    found = [x for m in shown for x in analysis._spent(page, m) if x["id"] not in known and not analysis._bill(page, x)]
    return sorted(found, key=lambda x: (x["flow"], x["date"]))


def _row(label: str, small: str, value: str) -> str:
    return f'<div class="row"><span>{escape(label)}{f"<small>{small}</small>" if small else ""}</span><span>{value}</span></div>'


def _state(page: Page, shown: list[str]) -> str:
    """What is not in this year yet."""
    found = [f"{name(m)} is not complete yet." for m in shown if page.not_complete(m)]
    if len(found) > 3:
        found = [f"{len(found)} months are not complete yet, from {name(next(m for m in shown if page.not_complete(m)))}."]
    if page.now[:4] == shown[0][:4]:
        found.append(f"This year is not over. Sidon counts {span(shown)}.")
    elif len(shown) < 12:
        found.append(f"Sidon has {len(shown)} months of this year: {span(shown)}.")
    return f'<div class="note wait"><b>The year {shown[0][:4]}</b>{dashboard._list(found)}</div>' if found else ""


def _overview(page: Page, year: str) -> str:
    shown = months(page, year)
    income, spending = add_up(page, shown)
    spent = sum(spending.values())
    kept, count, m = income - spent, len(shown), page.m
    share = f"{analysis.percent(kept, income)}%".replace("-", "\u2212") if income > 0 else "-"
    tile = dashboard._tile
    out = dashboard._card(f"Kept in {year}", dashboard._big(m(kept, True), f'<div class="muted">Income minus spending, {span(shown)}</div>', "good" if kept >= 0 else "bad")
                          + f'<div class="tiles">{tile("Income", m(income), "--up")}{tile("Spending", m(spent), "--down")}{tile("Share kept", share)}</div>', "lead")  # fmt: skip
    out += _net(page, shown, True) + dashboard._card("Income and spending by month", dashboard._bars(page, shown[-1], shown))
    average = [_row(label, "", m(round(v / count), label == "Kept")) for label, v in (("Income", income), ("Spending", spent), ("Kept", kept))]
    by_month = sorted(shown, key=lambda x: (page.flow(x)[0] - sum(page.flow(x)[1].values()), x))
    for label, x in (("The month that kept most", by_month[-1]), ("The month that kept least", by_month[0])):
        got, went = page.flow(x)
        average.append(_row(label, name(x), m(got - sum(went.values()), True)))
    out += dashboard._card("An average month", dashboard._rows(average))
    if old := before(page, shown):
        was_in, was_out = add_up(page, old)
        tone = dashboard._tone
        rows = [f'<div class="row"><span>{label}<small>{m(was)} in {old[0][:4]}</small></span><span class="{tone(now - was, good)}">{m(now - was, True)}</span></div>'
                for label, now, was, good in (("Income", income, was_in, True), ("Spending", spent, sum(was_out.values()), False))]  # fmt: skip
        moves = sorted(((spending.get(c, 0) - was_out.get(c, 0), c) for c in {*spending, *was_out}), key=lambda x: (-abs(x[0]), x[1]))[:4]
        rows += [f'<div class="row"><span>{escape(c)}<small>{m(was_out.get(c, 0))} in {old[0][:4]}</small></span><span class="{tone(v, False)}">{m(v, True)}</span></div>' for v, c in moves if v]
        out += dashboard._card(f"Compared with {span(old)}", dashboard._rows(rows))
    if found := bills(page, shown):
        rows = [_row(n, "Every 2 weeks" if e == "two weeks" else f"Each {e}", m(v)) for n, e, v in found[:8]]
        rest = sum(v for *_, v in found[8:])
        rows += [_row(f"{len(found) - 8} more", "", m(rest))] if rest else []
        rows.append(f'<div class="row sum"><span>In 12 months</span><span>{m(sum(v for *_, v in found))}</span></div>')
        out += dashboard._card("What your regular bills cost in a year", dashboard._rows(rows))
    return f'{_state(page, shown)}<div class="grid">{out}</div>'


def _net(page: Page, shown: list[str], more: bool = False) -> str:
    worth, first = page.worth(shown[-1]), start(page, shown)
    if worth is None:
        return dashboard._card("Net worth", f"<p>Not every account has a balance for {name(shown[-1])}, so there is no total.</p>")
    old = page.worth(first) if first else None
    chip = "" if old is None else f'<span class="chip {dashboard._tone(worth - old)}">{page.m(worth - old, True)} <span class="lbl">since {name(first or "")}</span></span>'
    if more and _why(page, shown):
        chip += dashboard.TO_WHY
    return dashboard._card(f"Net worth in {name(shown[-1])}", dashboard._big(page.m(worth), chip), "lead")


def _spending(page: Page, year: str) -> str:
    shown = months(page, year)
    spending = sorted(add_up(page, shown)[1].items(), key=lambda i: (-i[1], i[0]))
    lines: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in shown:
        for x in page.lines[m]:
            lines[x["category"]].append(x)
    whole, rows = sum(v for _, v in spending if v > 0), ""
    for n, (category, value) in enumerate(spending):
        shops = sorted(((-sum(x["flow"] for x in own), shop, len(own)) for shop, own in labels.groups([(page.shop(x), x) for x in lines[category]])), key=lambda s: (-s[0], s[1]))
        items = "".join(f'<li><span>{escape(shop)} <span class="muted">{f"{count} times" if count > 1 else "1 time"}</span></span>{page.m(v)}</li>' for v, shop, count in shops[:10])
        if len(shops) > 10:
            items += f'<li><span>{len(shops) - 10} more</span>{page.m(sum(v for v, *_ in shops[10:]))}</li>'
        part = f' <span class="muted">{round(100 * value / whole)}%</span>' if value > 0 else ""
        rows += (f'<details><summary class="cat"><i style="--c:var(--c{n + 1 if n < 9 else 0})"></i><span>{escape(category)}<small>{page.m(round(value / len(shown)))} each month</small></span>'
                 f'<span><b>{page.m(value)}</b>{part}</span><span aria-hidden="true">&#8250;</span></summary><ul class="items">{items}</ul></details>')  # fmt: skip
    total = sum(v for _, v in spending)
    table = f'<div class="rows">{rows or "<p>No spending in this year.</p>"}<div class="row sum"><span>Total</span><span>{page.m(total)}</span></div></div>'
    donut = dashboard._donut([v for _, v in spending if v > 0], money.show(total, page.currency), "The parts of the spending of the year")
    out = dashboard._card(f"By category, {span(shown)}", f'<div class="split pie">{donut}{table}</div>' if donut else table, "wide")
    if large := purchases(page, shown)[:8]:
        out += dashboard._card("The largest purchases", dashboard._rows([_row(page.shop(x), f"{escape(x['category'])}, {day_name(x['date'])}", page.m(-x["flow"])) for x in large]), "wide")
    return f'<div class="grid">{out}</div>'


def _why(page: Page, shown: list[str]) -> str:
    """The reasons of all months together. If 1 month has no answer, the sum would be false, so there is none."""
    first = start(page, shown)
    after = [m for m in shown if first and m > first]
    parts = [page.tracker.get("changes", {}).get(m) for m in after]
    if not first or not after or not all(parts):
        return ""
    why: dict[str, Any] = {k: sum(p[k] for p in parts if p) for k in ("change", "kept", "value", "one_side", "dates", "no_reason")}
    moves = [i for p in parts if p for i in p["moves"]]
    title = shown[0][:4] if first < shown[0] else f"{shown[0][:4]}, since {name(first)}"
    return dashboard._way(page, shown[-1], why | {"moves": moves}, page.worth(first) or 0, title) if any(why.values()) else ""


def _worth(page: Page, year: str) -> str:
    shown = months(page, year)
    first = start(page, shown)
    line = [m for m in (first, *shown) if m] if first and first < shown[0] else shown
    out = _net(page, shown) + dashboard._card("Net worth by month", dashboard._line(page, shown[-1], line)) + _why(page, shown)
    return f'<div class="grid">{out}{dashboard._sheet(page, shown[-1], first or "")}{dashboard._debts(page, shown[-1])}</div>'


def grown(page: Page, shown: list[str]) -> dict[str, dict[str, int]]:
    """For each investment whose statements show the money that went in: the new money and the growth of this year."""
    now, old = (page.tracker["portfolio"].get(m, {}) for m in (shown[-1], shift(shown[0], -1)))
    out = {}
    for i, v in now.items():
        if v["growth"] is not None:
            base = old.get(i) or {"put_in": page.accounts[i]["opening"]["amount"], "growth": 0}
            if base["growth"] is not None:
                out[i] = {"put_in": v["put_in"] - base["put_in"], "growth": v["growth"] - base["growth"]}
    return out


def _portfolio(page: Page, year: str) -> str:
    shown = months(page, year)
    row, rows = page.tracker["portfolio"].get(shown[-1], {}), grown(page, shown)
    if not row:
        return f'<div class="grid">{dashboard._card("Your investments", "<p>No investment has a value for this year yet.</p>", "wide")}</div>'
    total = {k: sum(v[k] for v in rows.values()) for k in ("put_in", "growth")}
    chip = f'<span class="chip {dashboard._tone(total["growth"])}">{page.m(total["growth"], True)} <span class="lbl">growth in {year}</span></span>' if rows else ""
    inside = dashboard._big(page.m(sum(v["value"] for v in row.values())), chip)
    if rows:
        inside += f'<div class="tiles">{dashboard._tile(f"Put in, {year}", page.m(total["put_in"], True), "--put")}{dashboard._tile(f"Growth, {year}", page.m(total["growth"], True), "--mint")}</div>'
    out = dashboard._card(f"Your investments in {name(shown[-1])}", inside, "lead") + dashboard._card("Value and money put in", dashboard._two_lines(page, shown[-1], shown))
    text = lambda i: f"New money {page.m(rows[i]['put_in'], True)}, growth {page.m(rows[i]['growth'], True)}" if i in rows else "You type this value, so Sidon does not know its growth"  # noqa: E731
    out += dashboard._card(f"By account in {year}", dashboard._rows([_row(page.accounts[i]["name"], text(i), page.m(v["value"])) for i, v in sorted(row.items(), key=lambda x: -x[1]["value"])]), "wide")
    return f'<div class="grid">{out}</div>'


def facts(page: Page, year: str) -> list[dict[str, str]]:
    """What stands out in the year."""
    shown = months(page, year)
    income, spending = add_up(page, shown)
    spent, old, show = sum(spending.values()), before(page, shown), lambda v: money.show(abs(v), page.currency)
    out = []

    def add(kind: str, icon: str, title: str, text: str) -> None:
        out.append({"kind": kind, "icon": icon, "title": title, "text": text})

    was_in, was_out = add_up(page, old) if old else (0, {})
    if income > 0:
        share = analysis.percent(income - spent, income)
        last = f" In {span(old)}, it was {analysis.percent(was_in - sum(was_out.values()), was_in)}%." if old and was_in > 0 else ""
        if share >= 0:
            add("good" if share >= 10 else "info", "\U0001f4b0", f"You kept {share}% of your income", f"That is {show(income - spent)} of {show(income)}.{last}")
        else:
            add("watch", "\U0001f4b0", "You spent more than your income", f"The difference is {show(income - spent)}.{last}")
    if old and (steps := sorted(((v - was_out.get(c, 0), c) for c, v in spending.items() if c != "Uncategorized"), reverse=True)) and steps[0][0] > 0:
        step, c = steps[0]
        add("watch", "\U0001f4c8", f"{c} grew most: {show(step)} more", f"{show(spending[c])} in {span(shown)}, and {show(was_out.get(c, 0))} in {span(old)}.")
    top = max(shown, key=lambda m: sum(page.flow(m)[1].values()))
    if len(shown) > 2 and (most := sum(page.flow(top)[1].values())) > 0:
        large = max(page.flow(top)[1].items(), key=lambda i: i[1] - spending.get(i[0], 0) / len(shown))
        add("info", "\U0001f4c5", f"{name(top)} was the month with the most spending", f"{show(most)}. The average is {show(round(spent / len(shown)))}. {large[0]} was {show(large[1])} in that month.")
    if (cost := spending.get("Fees and interest", 0)) > 0:
        add("watch" if spent and cost * 20 > spent else "info", "\U0001f3e6", f"Fees and interest cost {show(cost)}", f"That is {analysis.percent(cost, spent)}% of your spending." if spent > 0 else "")
    if found := bills(page, shown):
        add("info", "\U0001f501", f"Your regular bills cost about {show(sum(v for *_, v in found))} in 12 months", f"The largest is {found[0][0]}, {show(found[0][2])}.")
    if (moved := grown(page, shown)) and (growth := sum(v["growth"] for v in moved.values())):
        add("good" if growth > 0 else "info", "\U0001f331", f"Your investments {'grew' if growth > 0 else 'lost'} {show(growth)}", f"New money that you put in: {money.show(sum(v['put_in'] for v in moved.values()), page.currency)}.")
    order = {"watch": 0, "good": 1, "info": 2}
    return sorted(out, key=lambda f: order[f["kind"]])


def _analysis(page: Page, year: str) -> str:
    shown = months(page, year)
    found = "".join(dashboard._insight(f["kind"], f["icon"], f["title"], f["text"]) for f in facts(page, year)) or "<p>Nothing stands out in this year.</p>"
    out = dashboard._card(f"What Sidon sees in {year}", found, "wide tips")
    if page.compared:
        rows = [f'<div class="row"><span>{name(m)}</span><span class="chip {dashboard.CHIP[s]}">{dashboard.WORDS[s]}</span></div>' for m in reversed(shown) if (s := page.compared["months"].get(m, compare.SAME))]
        out += dashboard._card("The 2 systems", dashboard._rows(rows), "wide")
    return f'<div class="grid">{out}</div>'


#: The year in each tab of the dashboard.
PARTS = {"overview": _overview, "spending": _spending, "worth": _worth, "portfolio": _portfolio, "analysis": _analysis}


def readable(page: Page, year: str) -> dict[str, Any]:
    """The numbers of the year as text, for Claude."""
    shown = months(page, year)
    income, spending = add_up(page, shown)
    spent, old, show = sum(spending.values()), before(page, shown), lambda v: None if v is None else money.show(v, page.currency)
    first = start(page, shown)
    out: dict[str, Any] = {
        "year": year, "months": f"{shown[0]} to {shown[-1]}", "not_complete": [m for m in shown if page.not_complete(m)],
        "income": show(income), "spending": show(spent), "kept": show(income - spent), "average_month": {"income": show(round(income / len(shown))), "spending": show(round(spent / len(shown)))},
        "categories": {c: show(v) for c, v in sorted(spending.items(), key=lambda i: -i[1])}, "net_worth": show(page.worth(shown[-1])),
        "net_worth_at_the_start": {name(first): show(page.worth(first))} if first else None,
        "debts": {page.accounts[i]["name"]: show(v["amount"]) for i, v in page.tracker["balances"].get(shown[-1], {}).items() if is_liability(page.accounts[i])},
        "regular_bills_in_12_months": {n: show(v) for n, _, v in bills(page, shown)}, "largest_purchases": [f"{page.shop(x)}, {day_name(x['date'])}, {show(-x['flow'])}" for x in purchases(page, shown)[:8]],
    }  # fmt: skip
    if old:
        was_in, was_out = add_up(page, old)
        out["same_months_a_year_before"] = {"income": show(was_in), "spending": show(sum(was_out.values())), "categories": {c: show(v) for c, v in sorted(was_out.items(), key=lambda i: -i[1])}}
    return out | {"facts": facts(page, year)}
