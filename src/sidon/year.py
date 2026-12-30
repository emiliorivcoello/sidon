# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The dashboard for a whole year. It adds up the months that are over, and compares them with the same months a year before."""

from __future__ import annotations

from collections import defaultdict
from html import escape
from itertools import accumulate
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


def when(page: Page, year: str) -> str:
    """The line under the title: which months this year counts."""
    shown = months(page, year)
    return f"{name(shown[0]).split()[0]} to {name(shown[-1]).split()[0]}, {len(shown)} months"


def so_far(page: Page, year: str) -> str:
    """The words after a sum of a year that is not over."""
    return " so far" if page.now[:4] == year else ""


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


def bills(page: Page, shown: list[str]) -> list[tuple[str, str, int, int]]:
    """Each regular bill: its name, how often it comes, what it costs in 12 months, and what the user paid in these months."""
    out = []
    for b in page.bills:
        times = [v for m, (_, v) in regular.paid(page, b).items() if m in shown]
        usual = analysis.average(times[-3:]) if times and b["every"] == "month" else b["amount"]
        out.append((b["name"], b["every"], usual * EVERY[b["every"]], sum(times)))
    found = regular.find(page, shown[-1])
    for b in found:
        which = f", around day {int(b.last[8:])}" if sum(o.name == b.name for o in found) > 1 else ""
        out.append((b.name + which, b.every, b.usual * EVERY[b.every], -sum(x["flow"] for i in b.ever if (x := page.tracker["lines"][i])["month"] in shown)))
    return sorted(out, key=lambda b: (-b[2], b[0]))


def debts(page: Page, shown: list[str]) -> list[dict[str, Any]]:
    """For each debt, the sums of these months: what the user paid, how much of it was interest, escrow and fees, and what the debt lost.

    `fell` compares 2 balances, so it does not use the payments. It is None if 1 of the balances is not there."""
    out = []
    lines = [x for m in shown for x in page.lines[m]]
    for i, a in page.accounts.items():
        if not is_liability(a) or not a.get("opening"):
            continue
        # A payment has 2 sides if Sidon knows both accounts. Then the side of the account that paid counts.
        paid = -sum(x["flow"] for x in lines if x.get("other") == i and x["flow"] < 0 and not is_liability(page.accounts[x["account"]]))
        paid += sum(x["flow"] for x in lines if x["account"] == i and x["flow"] > 0 and x["category"] == "Transfer" and not x.get("other"))
        cost = -sum(x["flow"] for x in lines if x.get("loan") == i or (x["account"] == i and (x["category"] == "Fees and interest" or (a["kind"] != "card" and x["category"] not in analysis.NOT_SPENT))))
        now = page.tracker["balances"].get(shown[-1], {}).get(i)
        old = page.tracker["balances"].get(shift(shown[0], -1), {}).get(i) or a["opening"]
        if paid or cost or (now and now["amount"]):
            out.append({"name": a["name"], "loan": a["kind"] != "card", "paid": paid, "cost": cost, "fell": old["amount"] - now["amount"] if now else None})
    return sorted(out, key=lambda d: (-d["paid"], d["name"]))


def purchases(page: Page, shown: list[str]) -> list[dict[str, Any]]:
    """What the user bought, the largest first, without the regular bills."""
    known = {i for b in regular.find(page, shown[-1]) for i in b.lines}
    found = [x for m in shown for x in analysis._spent(page, m) if x["id"] not in known and not analysis._bill(page, x)]
    return sorted(found, key=lambda x: (x["flow"], x["date"]))


def _row(label: str, small: str, value: str) -> str:
    return f'<div class="row"><span>{escape(label)}{f"<small>{small}</small>" if small else ""}</span><span>{value}</span></div>'


def _state(page: Page, shown: list[str]) -> str:
    """The months that can still change. What the year counts stands under its title."""
    found = [f"{name(m)} is not complete yet." for m in shown if page.not_complete(m)]
    if len(found) > 3:
        found = [f"{len(found)} months are not complete yet, from {name(next(m for m in shown if page.not_complete(m)))}."]
    return dashboard._note("wait", f"The year {shown[0][:4]} can still change", found) if found else ""


def _overview(page: Page, year: str) -> str:
    """The same short cards as in a month."""
    shown = months(page, year)
    income, spending = add_up(page, shown)
    first, change = start(page, shown), ""
    if old := before(page, shown):
        was = add_up(page, old)[1]
        if steps := [(abs(v), c, v) for c in {*spending, *was} if c != "Uncategorized" and (v := spending.get(c, 0) - was.get(c, 0))]:
            _, category, step = max(steps)
            change = f"<b>{escape(category)}</b>, {page.r(abs(step))} {'more' if step > 0 else 'less'} than in {old[0][:4]}"
    points = [first, *shown] if first and first < shown[0] else shown
    out = dashboard._worth_short(page, shown[-1], first if first != shown[-1] else None, points, year)
    out += dashboard._result(page, "This year" if page.now[:4] == year else f"The year {year}", f"{len(shown)} months", income, sum(spending.values()), change)
    wants = [("watch", f["icon"], f["title"], f["text"], "") for f in facts(page, year) if f["kind"] == "watch" or f["icon"] == "\U0001f501"]
    out += dashboard._attention(page, wants, f"Nothing needs you in {year}.")
    each = {m: page.flow(m)[0] - sum(page.flow(m)[1].values()) for m in shown}
    best, worst = max(shown, key=lambda m: each[m]), min(shown, key=lambda m: each[m])
    value = lambda v: f'<span class="{dashboard._tone(v)}">{page.r(v, True)}</span>'  # noqa: E731
    rows = [_row("You kept", "On average", value(round(sum(each.values()) / len(shown)))), _row("Best month", name(best), value(each[best])), _row("Hardest month", name(worst), value(each[worst]))]
    out += f'<div class="card">{dashboard._cover("cash", "Open Cash flow")}<h3>Month by month</h3>{dashboard._rows(rows)}</div>'
    return f'{_state(page, shown)}<div class="grid">{out}</div>'


def _cash(page: Page, year: str) -> str:
    shown = months(page, year)
    income, spending = add_up(page, shown)
    spent = sum(spending.values())
    kept, count, m, tile = income - spent, len(shown), page.r, dashboard._tile
    out = dashboard._kept(page, f"Kept in {year}{so_far(page, year)}", f"Income minus spending, {span(shown)}", income, spent, sum(map(page.gifts, shown)))
    out += dashboard._card("Income and spending, added up", _both(page, shown))
    each = {x: page.flow(x)[0] - sum(page.flow(x)[1].values()) for x in shown}
    best, worst = max(shown, key=lambda x: each[x]), min(shown, key=lambda x: each[x])
    out += dashboard._card("Month by month", f'<p class="muted kept">An average month</p><div class="tiles">{tile("Income", m(round(income / count)))}{tile("Spending", m(round(spent / count)))}{tile("Kept", m(round(kept / count), True))}</div>'
                           + _kept(page, each) + dashboard._rows([_row("Best month", name(best), m(each[best], True)), _row("Hardest month", name(worst), m(each[worst], True))]))  # fmt: skip
    if old := before(page, shown):
        was_in, was_out = add_up(page, old)
        tone = dashboard._tone
        rows = [f'<div class="row"><span>{label}<small>{m(was)} in {old[0][:4]}</small></span><span class="{tone(now - was, good)}">{m(now - was, True)}</span></div>'
                for label, now, was, good in (("Income", income, was_in, True), ("Spending", spent, sum(was_out.values()), False))]  # fmt: skip
        moves = sorted(((spending.get(c, 0) - was_out.get(c, 0), c) for c in {*spending, *was_out}), key=lambda x: (-abs(x[0]), x[1]))[:4]
        rows += [f'<div class="row"><span>{escape(c)}<small>{m(was_out.get(c, 0))} in {old[0][:4]}</small></span><span class="{tone(v, False)}">{m(v, True)}</span></div>' for v, c in moves if v]
        out += dashboard._card(f"Compared with {span(old)}", dashboard._rows(rows))
    return f'{_state(page, shown)}<div class="grid">{out}</div>'


def _bills(page: Page, year: str, shown: list[str]) -> str:
    if not (found := bills(page, shown)):
        return ""
    m, often = page.r, lambda e: "About" if e == "month" else "Every 2 weeks, about" if e == "two weeks" else f"Each {e}, about"
    rows = [_row(n, f"{often(e)} {m(v)} in 12 months", m(paid)) for n, e, v, paid in found[:8]]
    rows += [_row(f"{len(found) - 8} more", f"About {m(sum(b[2] for b in found[8:]))} in 12 months", m(sum(b[3] for b in found[8:])))] if len(found) > 8 else []
    rows.append(f'<div class="row sum"><span>Paid in {year}{so_far(page, year)}</span><span>{m(sum(b[3] for b in found))}</span></div>')
    rows.append(f'<div class="row"><span>In 12 months, about</span><span>{m(sum(b[2] for b in found))}</span></div>')
    return dashboard._card(f"Your regular bills in {year}", dashboard._rows(rows))


def _both(page: Page, shown: list[str]) -> str:
    """The income and the spending since the first month of the year. The space between the 2 lines is what the user kept."""
    show = lambda v, sign=False: money.show(v, page.currency, sign)  # noqa: E731
    got, spent = (list(accumulate(f(page.flow(m)) for m in shown)) for f in (lambda x: x[0], lambda x: sum(x[1].values())))
    tips = [f"Income so far {show(a)}\nSpending so far {show(b)}\nKept so far {show(a - b, True)}" for a, b in zip(got, spent, strict=True)]
    return (_legend(("Income", "--up"), ("Spending", "--down")) + dashboard._curve(page, f"sum-{shown[-1]}", list(zip(shown, got, strict=True)), "Income and spending, added up from month to month", spent, tips, ("--up", "--down"))
            + '<p class="muted">Each month adds to the months before it. The space between the lines is what you kept.</p>')  # fmt: skip


def _spent(page: Page, shown: list[str], old: list[str]) -> str:
    """The spending since the first month of the year, next to the same months of the year before."""
    show = lambda v, sign=False: money.show(v, page.currency, sign)  # noqa: E731
    now, was = (list(accumulate(sum(page.flow(m)[1].values()) for m in months)) for months in (shown, old))
    years = shown[0][:4], old[0][:4]
    tips = [f"Spending so far {show(a)}\nIn {years[1]} {show(b)}\nDifference {show(a - b, True)}" for a, b in zip(now, was, strict=True)]
    return _legend((years[0], "--down"), (years[1], "--put")) + dashboard._curve(page, f"spent-{shown[-1]}", list(zip(shown, now, strict=True)), "Spending, added up from month to month", was, tips, ("--down", "--put"))


def _legend(*items: tuple[str, str]) -> str:
    return '<div class="legend">' + "".join(f'<span><i style="background:var({color})"></i>{word}</span>' for word, color in items) + "</div>"


def _debts(page: Page, shown: list[str]) -> str:
    """What the user paid for each debt in this year, and where the money went."""
    found, m, rows, year = debts(page, shown), page.r, [], shown[0][:4]
    if not found:
        return ""
    for d in found:
        cost = f"{'Interest, escrow and fees' if d['loan'] else 'Interest and fees'} {m(d['cost'])}" if d["cost"] else "No interest or fees" if not d["loan"] or d["paid"] == d["fell"] else "No interest known yet" if d["paid"] else ""
        parts = [cost, f"the debt went {'down' if d['fell'] > 0 else 'up'} {m(abs(d['fell']))}" if d["fell"] else ""]
        rows.append(_row(d["name"], ", ".join(p for p in parts if p).replace("the debt", "The debt" if not cost else "the debt"), m(d["paid"])))
    rows.append(f'<div class="row sum"><span>Paid in {year}{so_far(page, year)}</span><span>{m(sum(d["paid"] for d in found))}</span></div>')
    rows.append(f'<div class="row"><span>Interest, escrow and fees{so_far(page, year)}</span><span>{m(sum(d["cost"] for d in found))}</span></div>')
    return dashboard._card(f"What you paid for your debts in {year}", dashboard._rows(rows), "wide")


def _kept(page: Page, each: dict[str, int]) -> str:
    """What the user kept in each month. A month that cost more than it brought goes down."""
    d = dashboard
    ticks = d._ticks(min(0, *each.values()), max(1, *each.values()), page.currency)
    low = d.BASE - 14 * (min(each.values()) < 0)  # The amount under a bar needs space above the name of the month.
    y = lambda v: low - (low - 22) * (v - ticks[0]) / (ticks[-1] - ticks[0])  # noqa: E731
    slot = d.W / len(each)
    so_far = dict(zip(each, accumulate(each.values()), strict=True))
    out = f'<line class="zero" x1="0" x2="{d.W}" y1="{y(0):.1f}" y2="{y(0):.1f}"/>'
    for n, (month, v) in enumerate(each.items()):
        middle, wide = slot * (n + 0.5), min(26, slot - 8)
        if v:
            out += d._bar(middle - wide / 2, wide, y(0), y(v), "--up" if v > 0 else "--down")
        out += f'<text x="{middle:.1f}" y="{y(v) - 6 if v >= 0 else y(v) + 13:.1f}" text-anchor="middle">{_brief(v, page.currency)}</text>'
        out += f'<text x="{middle:.1f}" y="{d.BASE + 20}" text-anchor="middle">{name(month, True)[:3]}</text>'
        out += d._hit(f"{name(month)}\nKept {money.show(v, page.currency, True)}\nKept so far {money.show(so_far[month], page.currency, True)}", middle - slot / 2, middle + slot / 2, middle)
    return f'<p class="muted kept">Kept in each month</p><div class="chart bars"><svg viewBox="0 0 {d.W} {d.H}" role="group" aria-label="Kept in each month">{out}</svg></div>'


def _brief(units: int, currency: str) -> str:
    """A short amount over a bar: 2.8K."""
    value = abs(units) / 10 ** money.decimals(currency)
    text = next((f"{value / size:.1f}{letter}" if value < size * 100 else f"{value / size:.0f}{letter}" for size, letter in ((1e6, "M"), (1e3, "K")) if value >= size), f"{value:.0f}")
    return ("\u2212" if units < 0 else "") + text


def _net(page: Page, shown: list[str]) -> str:
    worth, first = page.worth(shown[-1]), start(page, shown)
    if worth is None:
        return dashboard._card("Net worth", f"<p>{dashboard._no_total(page, shown[-1])}</p>")
    old = page.worth(first) if first else None
    chip = "" if old is None else dashboard._since(page, worth - old, first or "")
    rows = ""
    if first:
        own = [sum(v["amount"] for i, v in page.tracker["balances"][m].items() if is_liability(page.accounts[i]) == debt) for debt in (False, True) for m in (first, shown[-1])]
        way = lambda a, b: f'<span class="way">{page.r(a)} <span aria-label="to">\u2192</span> {page.r(b)}</span>'  # noqa: E731
        rows = f'<p class="muted kept">From {name(first)} to {name(shown[-1])}</p>' + dashboard._rows([_row("Net worth", "", way(old or 0, worth)), _row("What you own", "", way(*own[:2])), _row("What you owe", "", way(*own[2:]))])
    return dashboard._card(f"Net worth in {name(shown[-1])}", dashboard._big(page.r(worth), chip) + rows, "lead")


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
        each = {m: page.flow(m)[1].get(category, 0) for m in shown}
        top = max(shown, key=lambda m: each[m])
        items = f'<li><span>The highest month: {name(top)}</span>{page.r(each[top])}</li>' if each[top] > 0 else ""
        items += "".join(f'<li><span>{escape(shop)} <span class="muted">{f"{count} times" if count > 1 else "1 time"}</span></span>{page.m(v)}</li>' for v, shop, count in shops[:10])
        if len(shops) > 10:
            items += f'<li><span>{len(shops) - 10} more</span>{page.m(sum(v for v, *_ in shops[10:]))}</li>'
        part = f' <span class="muted">{round(100 * value / whole)}%</span>' if value > 0 else ""
        rows += (f'<details><summary class="cat"><i style="--c:var(--c{n + 1 if n < 9 else 0})"></i><span>{escape(category)}<small>{page.r(round(value / len(shown)))} each month</small></span>'
                 f'<span><b>{page.r(value)}</b>{part}</span><span aria-hidden="true">&#8250;</span></summary><ul class="items">{items}</ul></details>')  # fmt: skip
    total = sum(v for _, v in spending)
    table = f'<div class="rows">{rows or "<p>No spending in this year.</p>"}<div class="row sum"><span>Total</span><span>{page.r(total)}</span></div></div>'
    donut = dashboard._donut([v for _, v in spending if v > 0], money.whole(total, page.currency), "The parts of the spending of the year")
    out = dashboard._card(f"By category, {span(shown)}", f'<div class="split pie">{donut}{table}</div>' if donut else table, "wide")
    if old := before(page, shown):
        out += dashboard._card("Spending, added up", _spent(page, shown, old), "wide")
    if large := purchases(page, shown)[:8]:
        out += dashboard._card("The largest purchases", dashboard._rows([_row(page.shop(x), f"{escape(x['category'])}, {day_name(x['date'])}", page.m(-x["flow"])) for x in large]), "wide")
    return dashboard._lens(out, _bills(page, year, shown))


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
    return f'<div class="grid">{out}{dashboard._sheet(page, shown[-1], first or "", True)}{_debts(page, shown)}</div>'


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
    chip = f'<span class="chip {dashboard._tone(total["growth"])}">{page.step(total["growth"])} <span class="lbl">growth in {year}</span></span>' if rows else ""
    inside = dashboard._big(page.r(sum(v["value"] for v in row.values())), chip)
    if rows:
        inside += f'<div class="tiles">{dashboard._tile(f"Put in, {year}", page.r(total["put_in"], True), "--put")}{dashboard._tile(f"Growth, {year}", page.r(total["growth"], True), "--good" if total["growth"] >= 0 else "--bad")}</div>'
    out = dashboard._card(f"Your investments in {name(shown[-1])}", inside, "lead") + dashboard._two_lines(page, shown[-1], shown)
    text = lambda i: f"New money {page.r(rows[i]['put_in'], True)}, growth {page.r(rows[i]['growth'], True)}" if i in rows else "A statement shows new money that Sidon does not count yet" if i in page.unread else "You type this value, so Sidon does not know its growth"  # noqa: E731
    out += dashboard._card(f"By account in {year}", dashboard._rows([_row(page.accounts[i]["name"], text(i), page.r(v["value"])) for i, v in sorted(row.items(), key=lambda x: -x[1]["value"])]), "wide")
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
        add("info", "\U0001f501", f"Your regular bills cost about {show(sum(b[2] for b in found))} in 12 months", f"The largest is {found[0][0]}, {show(found[0][2])}.")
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
PARTS = {"overview": _overview, "cash": _cash, "spending": _spending, "worth": _worth, "portfolio": _portfolio, "analysis": _analysis}


def readable(page: Page, year: str) -> dict[str, Any]:
    """The numbers of the year as text, for the assistant."""
    shown = months(page, year)
    income, spending = add_up(page, shown)
    spent, old, show = sum(spending.values()), before(page, shown), lambda v: None if v is None else money.show(v, page.currency)
    first, found = start(page, shown), bills(page, shown)
    out: dict[str, Any] = {
        "year": year, "months": f"{shown[0]} to {shown[-1]}", "not_complete": [m for m in shown if page.not_complete(m)],
        "income": show(income), "spending": show(spent), "kept": show(income - spent), "average_month": {"income": show(round(income / len(shown))), "spending": show(round(spent / len(shown)))},
        "categories": {c: show(v) for c, v in sorted(spending.items(), key=lambda i: -i[1])}, "net_worth": show(page.worth(shown[-1])),
        "net_worth_at_the_start": {name(first): show(page.worth(first))} if first else None,
        "debts": {page.accounts[i]["name"]: show(v["amount"]) for i, v in page.tracker["balances"].get(shown[-1], {}).items() if is_liability(page.accounts[i])},
        "debts_in_these_months": {d["name"]: {"paid": show(d["paid"]), "interest_escrow_and_fees": show(d["cost"]), "debt_went_down": show(d["fell"])} for d in debts(page, shown)},
        # 1 shop can have 2 bills, so this is a list.
        "regular_bills": [{"name": n, "every": every, "each_time": show(v // EVERY[every]), "in_12_months": show(v), "paid_in_these_months": show(paid)} for n, every, v, paid in found],
        "largest_purchases": [f"{page.shop(x)}, {day_name(x['date'])}, {show(-x['flow'])}" for x in purchases(page, shown)[:8]],
    }  # fmt: skip
    if old:
        was_in, was_out = add_up(page, old)
        out["same_months_a_year_before"] = {"income": show(was_in), "spending": show(sum(was_out.values())), "categories": {c: show(v) for c, v in sorted(was_out.items(), key=lambda i: -i[1])}}
    return out | {"facts": facts(page, year)}
