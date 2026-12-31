# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Make the dashboard: one HTML file with everything inside. It asks no other site for anything."""

from __future__ import annotations

import base64
import re
from collections import defaultdict
from html import escape
from pathlib import Path
from typing import Any

from . import (
    NOTICE,
    SOURCE,
    __version__,
    analysis,
    app,
    bills,
    closed,
    compare,
    design,
    forecast,
    intake,
    interview,
    labels,
    money,
    monthly,
    rates,
    regular,
    runs,
)
from .home import (
    ASSET_KINDS,
    GIFT,
    LIABILITY_KINDS,
    MARKET_KINDS,
    PORTFOLIO_KINDS,
    Home,
    is_liability,
    read_json,
    write_text,
)
from .months import day_name, day_shift, days_apart, last_day, name, of, shift
from .setup_flow import EVERY

ASSETS = Path(__file__).parent / "assets"
#: Text in every readable dashboard. The guard uses it to stop a readable page from going public.
PLAIN_MARK = "sidon-plain-dashboard"
WORDS = {compare.SAME: "The systems agree", compare.TIMING: "Timing only", compare.MISSING: "A statement is missing",
         compare.ERROR: "Open difference"}  # fmt: skip
#: After so many days without a statement, an account is probably not in use.
ASLEEP = 75
CHIP = {compare.SAME: "same", compare.TIMING: "timing", compare.MISSING: "missing", compare.ERROR: "error"}


class Page:
    def __init__(self, home: Home) -> None:
        self.home = home
        self.currency = home.currency
        self.accounts = {a["id"]: a for a in home.load("accounts")}
        empty: dict[str, Any] = {"balances": {}, "months": {}, "lines": {}, "portfolio": {}, "growth": {}, "entries": [], "accounts": {}}
        self.tracker = read_json(home.data / "tracker.json", empty)
        self.ledger = read_json(home.data / "books.json", empty)
        self.compared = read_json(home.data / "comparison.json")
        self.bills = home.load("money")["bills"]
        self.runs = [r for r in runs.log(home) if r["state"] == "finished"]
        self.missing = intake.coverage(home)
        self.lines: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for i, x in self.tracker["lines"].items():
            self.lines[x["month"]].append(x | {"id": i})
        self.shops = labels.names({labels.base(x) for x in self.tracker["lines"].values()}, home.load("rules").get("names"))
        self.by_shop: dict[str, list[dict[str, Any]]] | None = None
        self.found: dict[str, list[regular.Bill]] = {}
        self.notes = home.load("analysis")
        self.changed = closed.changes(home)
        #: What Sidon said about a month before it was over, and what it calculates for each month.
        self.forecasts = read_json(home.data / forecast.FILE, {})
        self.expected: dict[tuple[str, bool], dict[str, Any] | None] = {}
        #: The last day that the statements of each account cover, and what each investment held on the last day of a statement.
        self.reach: dict[str, str] = {}
        self.held: dict[str, dict[str, list[tuple[str, int]]]] = defaultdict(dict)
        self.statements = list(intake.store(home).values())
        for s in self.statements:
            self.reach[s["account"]] = max(s["end"], self.reach.get(s["account"], ""))
            if s.get("holdings"):
                self.held[s["account"]][s["end"]] = s["holdings"]
        #: The investments with a statement that shows new money, and no line for it.
        self.unread = {s["account"] for s in self.statements if s.get("moves")}
        #: The last day for which the user said that the bank sends no statement.
        self.quiet = {i: monthly.silent(home, i) for i in self.accounts}
        self.starts = {i: _first_full_month(a) for i, a in self.accounts.items() if a.get("opening")}
        # A typed value can be years old. It adds no empty months in front of the first statement.
        base = [i for i in self.starts if i in self.reach] or list(self.starts)
        self.now = now = of(home.today())
        first = min((self.starts[i] for i in base), default="9999-12")
        part = min((of(self.accounts[i]["opening"]["date"]) for i in base), default="9999-12")
        found = sorted(m for m in set(self.tracker["balances"]) | set(self.tracker["months"]) if part <= m <= now)
        #: The current month shows once it has a line. A new user has no full month yet, and sees the part that is there.
        self.months = [m for m in found if m >= first and (m in self.tracker["months"] or m < now)] or found

    def shop(self, line: dict[str, Any]) -> str:
        """The name to show for a line. The text of the bank stays in the lists."""
        name = self.shops.get(labels.base(line), line["text"])
        return f"{name}: {line['part']}" if line.get("part") else name

    def m(self, units: int, sign: bool = False) -> str:
        return f'<span class="num">{money.show(units, self.currency, sign)}</span>'

    def r(self, units: int, sign: bool = False) -> str:
        """A large amount, without cents."""
        return f'<span class="num">{money.whole(units, self.currency, sign)}</span>'

    def step(self, units: int) -> str:
        """A change, with an arrow. A change of less than half a dollar has none."""
        text = money.whole(abs(units), self.currency)
        arrow = "" if not re.search(r"[1-9]", text) else "\u2191 " if units > 0 else "\u2193 "
        return f'<span class="num">{arrow}{text}</span>'

    def flow(self, month: str) -> tuple[int, dict[str, int]]:
        row = self.tracker["months"].get(month, {"income": 0, "spending": {}})
        return row["income"], row["spending"]

    def gifts(self, month: str) -> int:
        """The part of the income that people gave and that does not come again."""
        return sum(x["flow"] for x in self.lines.get(month, ()) if x["category"] == GIFT)

    def no_balance(self, month: str) -> list[str]:
        """The accounts that belong in the net worth of this month and have no balance yet. An account that did not exist yet has 0."""
        row = self.tracker["balances"].get(month, {})
        return [i for i, a in self.accounts.items() if a.get("opening") and i not in row and i not in self.tracker.get("new", ())]

    def worth(self, month: str) -> int | None:
        """Net worth, or None when an account that belongs in it has no balance yet."""
        row = self.tracker["balances"].get(month, {})
        if not row or self.no_balance(month):
            return None
        return sum(-v["amount"] if is_liability(self.accounts[i]) else v["amount"] for i, v in row.items())

    def why(self, month: str) -> dict[str, Any] | None:
        """Why the net worth changed since the month before, or None when nothing changed or one of the 2 months has no net worth."""
        found = self.tracker.get("changes", {}).get(month) if shift(month, -1) in self.months else None
        return found if found and any(found.values()) else None

    def portfolio(self, month: str) -> dict[str, Any] | None:
        """The investments together. Growth counts only the accounts whose statements show the money that went in."""
        row = self.tracker["portfolio"].get(month)
        if not row:
            return None
        last = dict(self.tracker["portfolio"].get(shift(month, -1), {})) if shift(month, -1) in self.months else {}
        for i in row:  # An account that starts on the last day of a month has its full growth in the next one.
            if (a := self.accounts[i]).get("opening") and a["opening"]["date"] == last_day(shift(month, -1)):
                last.setdefault(i, {"put_in": a["opening"]["amount"], "growth": 0})
        known = {i: v for i, v in row.items() if v["growth"] is not None}
        both = [i for i in known if i in last]
        out: dict[str, Any] = {"value": sum(v["value"] for v in row.values()), "put_in": None, "growth": None, "growth_this_month": None, "put_in_this_month": None}
        if known:
            out |= {"put_in": sum(v["put_in"] for v in known.values()), "growth": sum(v["growth"] for v in known.values())}
            out["growth_percent"] = analysis.percent(out["growth"], out["put_in"])
        if both:
            out |= {"growth_this_month": sum(known[i]["growth"] - last[i]["growth"] for i in both), "put_in_this_month": sum(known[i]["put_in"] - last[i]["put_in"] for i in both)}
        return out

    def no_growth(self, account: str) -> str:
        """Why nobody knows how much of the value of this investment is growth."""
        if account in self.unread:
            return "A statement shows money that went in or out, and Sidon does not count it yet. So the growth is not known. Ask your assistant to correct the reader."
        return "You type this value, so Sidon does not know how much of it is growth. Tell your assistant which transfers go there."

    def no_value(self, month: str) -> list[str]:
        """The investments whose statement covers more months and prints no value for the end of this one."""
        out, day = [], last_day(month)
        for i, a in self.accounts.items():
            over = [s for s in self.statements if s["account"] == i and s["start"] <= day < s["end"] and days_apart(s["start"], s["end"]) > 45]
            seen = self.tracker["balances"].get(month, {}).get(i)
            if a["kind"] in MARKET_KINDS and over and seen and seen["date"] < f"{month}-01":
                out.append(f"{a['name']}: its statement goes from {day_name(over[0]['start'])} to {day_name(over[0]['end'])} and prints no value for {day_name(day)}. The net worth uses the last value before it"
                           f"{', and the money that went in or out since then' if seen.get('later') else ''}: {money.show(seen['amount'], self.currency)}.")  # fmt: skip
        return out

    def holdings(self, month: str) -> dict[str, int]:
        """What the investments hold, from the last statement of each account that ends in this month or before it."""
        out: dict[str, int] = defaultdict(int)
        for i, days in self.held.items():
            seen = [d for d in days if d <= last_day(month)]
            if seen and i in self.tracker["portfolio"].get(month, {}):
                for what, value in days[max(seen)]:
                    out[what] += value
        return dict(sorted(out.items(), key=lambda x: (-x[1], x[0])))

    def latest(self) -> str:
        """The dashboard opens on this month: the last one that is over and that most statements reach."""
        over = [m for m in self.months if m < self.now]
        days = [day for i, day in self.reach.items() if not self.accounts[i].get("closed")]
        most = [m for m in over if sum(day < last_day(m) for day in days) * 2 <= len(days)]
        return (most or over or self.months or [""])[-1]

    def not_complete(self, month: str, spending: bool = False) -> list[str]:
        """Why this month can still change, for each account. `spending`: only the accounts that the user pays with, so not an
        investment and not a loan. The payment of a loan is a line of the bank account.

        An account whose statements stopped long before is probably not in use, so it does not keep the month open. The list of
        missing data asks if it is closed."""
        mine = {i: a for i, a in self.accounts.items() if not (spending and a["kind"] in (*MARKET_KINDS, *LIABILITY_KINDS) and a["kind"] != "card")}
        out = [f"{a['name']}: the statements reach {day_name(self.reach[i])}." for i, a in mine.items()
               if i in self.reach and max(self.reach[i], self.quiet[i]) < last_day(month) and days_apart(self.reach[i], last_day(month)) <= ASLEEP and not a.get("closed")]  # fmt: skip
        return out + [g["text"] for g in self.missing if g["type"] == "gap" and g["account"] in mine and of(g["from"]) <= month <= of(g["to"])]


def _first_full_month(account: dict[str, Any]) -> str:
    """A card that starts on the 18th is complete a month later. A typed balance is complete at once."""
    day = account["opening"]["date"]
    return of(day) if account.get("source") == "manual" else of(day_shift(day, 1)) if day == last_day(of(day)) else shift(of(day), 1)


#: The mark of Sidon: the letter Aleph. It is the icon of the first tab.
MARK = "".join(re.findall(r"<(?:polygon|rect).*?/>", (ASSETS / "mark.svg").read_text(encoding="utf-8")))
#: The tabs, each with its icon: lines in a box of 24. Without an investment, there is no Portfolio tab. The bar of a phone has room
#: for 5, so there the Analysis opens from the Overview, with "All advice". It must be the last one.
TABS = (
    ("overview", "Overview", f'<g class="aleph" transform="translate(0 .6) scale(.19)">{MARK}</g>'),
    ("cash", "Cash flow", '<path d="M7.5 19.5V5M4 8.5L7.5 5 11 8.5M16.5 4.5V19M13 15.5l3.5 3.5 3.5-3.5"/>'),
    ("spending", "Spending", '<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5V12l6 6"/>'),
    ("worth", "Net worth", '<path d="M3.5 16.5l5-6 4 3 5-7 3 3.5M3.5 20.5h17"/>'),
    ("portfolio", "Portfolio", '<path d="M4 20V11.5M9.3 20V6.5M14.7 20v-9M20 20V4"/>'),
    ("analysis", "Analysis", '<path d="M12 3.5l1.9 5.1 5.1 1.9-5.1 1.9L12 17.5l-1.9-5.1L5 10.5l5.1-1.9zM18.5 16v4.5M16.25 18.25h4.5"/>'),
)  # fmt: skip
EYE = ('<button type="button" class="step" id="eye" aria-label="Hide amounts" aria-pressed="false"><svg viewBox="0 0 24 24" aria-hidden="true">'
       '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/><path class="off" d="M4 20L20 4"/></svg></button>')  # fmt: skip
#: It runs before the first number shows. So hidden amounts never flash, and the page waits behind the opening.
#: The opening comes after each unlock. In the file on the computer, it comes 1 time in each tab of the browser.
FIRST = """(function(){var on=document.documentElement.classList,lock=window.sidonLock;
try{if(localStorage.getItem("sidon-hide"))on.add("hold")}catch(e){}
try{if(!matchMedia("(prefers-reduced-motion:reduce)").matches&&(lock||!sessionStorage.getItem("sidon-seen"))){
if(!lock)sessionStorage.setItem("sidon-seen","1");on.add("opens")}}catch(e){}})()"""


def scripts() -> tuple[str, str, str]:
    """Every script of the dashboard, in its order. The locked page runs these scripts and no other one."""
    js, touch = ((ASSETS / f).read_text(encoding="utf-8") for f in ("dashboard.js", "touch.js"))
    return FIRST, js, touch


def logo() -> str:
    """The logo in the color of the text around it."""
    return (ASSETS / "logo.svg").read_text(encoding="utf-8").replace("#5D1A8B", "currentColor").replace("<svg ", '<svg class="logo" ').strip()


def render(home: Home, demo: bool = False) -> str:
    from . import year  # It uses the parts of this module.

    page = Page(home)
    demo = demo or (home.path / "THIS-IS-A-DEMO").exists()
    latest = page.latest()
    menu = steps = ""
    parts = {"overview": _overview, "cash": _cash, "spending": _spending, "worth": _worth, "portfolio": _portfolio, "analysis": _analysis}
    shown = [t for t in TABS if t[0] != "portfolio" or any(a["kind"] in PORTFOLIO_KINDS and a.get("opening") for a in page.accounts.values())]
    if page.months:
        tabs = "".join(f'<button type="button" data-pick-tab="{k}"{" class=side" if k == "analysis" else ""} aria-pressed="{"true" if k == "overview" else "false"}"><svg viewBox="0 0 24 24" aria-hidden="true">{icon}</svg>{v}</button>' for k, v, icon in shown)
        menu = f'<nav aria-label="Sections"><div style="--tabs:{len(shown) - 1}">{tabs}</div></nav>{_period(page, year.years(page), {y: year.when(page, y) for y in year.years(page)})}'
        steps = (EYE + '<button type="button" class="step" data-step="-1" aria-label="The month before">&#8249;</button>'
                 '<button type="button" class="step" data-step="1" aria-label="The next month">&#8250;</button>')  # fmt: skip
    body = [f'<aside><div class="brand">{logo()}</div>{menu}</aside><header><div class="titles"><h1 id="title">{name(latest) if latest else "Your money"}</h1>'
            f'<div class="sub"><span id="when">Updated {day_name(home.today())}</span>{" <span class=demo>Demo, fake data</span>" if demo else ""}</div></div>{steps}</header>',
            _warnings(runs.warnings(home), page)]  # fmt: skip
    if page.months:
        for tab, title, _ in shown:
            blocks = "".join(f'<div data-month="{m}"{" class=wait" if m == page.now else ""}{"" if m == latest else " hidden"}>'
                             f'{_state(page, m) if m == page.now or tab in ("overview", "cash") else ""}{parts[tab](page, m)}</div>' for m in page.months)  # fmt: skip
            blocks += "".join(f'<div data-month="{y}" hidden>{year.PARTS[tab](page, y)}</div>' for y in year.years(page))
            back = '<button type="button" class="back" data-to="overview"><span aria-hidden="true">&#8249;</span> Overview</button>' if tab == "analysis" else ""
            body.append(f'<section data-tab="{tab}">{back}<h2>{title}</h2>{blocks}</section>')
    else:
        body.append('<div class="card"><h3>No numbers</h3><p>The last run gave no result. The warning above says why.</p></div>' if page.starts else
                    '<div class="card"><h3>No data yet</h3><p>Finish the setup to see your first month.</p></div>')  # fmt: skip
    body.append("" if demo else app.card(home))
    body.append(f"<footer>Sidon {__version__}. All numbers come from your statements and your own answers.<br>"
                f'<a href="{SOURCE}" target="_blank" rel="noopener noreferrer">Source code and license</a></footer>')
    css, (first, js, touch) = (ASSETS / "dashboard.css").read_text(encoding="utf-8"), scripts()
    return (f'<!DOCTYPE html>\n<!-- {NOTICE} -->\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="generator" content="{PLAIN_MARK}">\n'
            '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">\n'
            '<meta name="robots" content="noindex">\n<meta name="referrer" content="no-referrer">\n'
            f'{design.theme()}<link rel="icon" href="data:image/svg+xml;base64,{base64.b64encode((ASSETS / "mark.svg").read_bytes()).decode()}">\n'
            f"<title>Sidon</title>\n<style>{design.css()}\n{css}</style>\n<script>{first}</script>\n</head>\n<body>\n<main data-sign=\"{escape(money.SYMBOLS.get(page.currency) or page.currency)}\">{''.join(body)}</main>\n<script>{js}</script>\n<script>{touch}</script>\n</body>\n</html>\n")  # fmt: skip


def _period(page: Page, years: list[str], spans: dict[str, str]) -> str:
    """The switch between months and years, and the buttons of both. In the sidebar, a heading stands above the months of each year."""
    latest, pills = page.latest(), ""
    many = page.months[0][:4] != page.months[-1][:4]
    for n, m in enumerate(page.months):
        # The buttons are short. If there are 2 years, the first month of each one says which year it is.
        mark = f' <span class="yr">\u2019{m[2:4]}</span>' if many and (not n or m[5:] == "01") else ""
        pills += (f'<button type="button" data-pick-month="{m}" data-name="{name(m)}" aria-label="{name(m)}" aria-pressed="{"true" if m == latest else "false"}"{" class=part" if m == page.now else ""}>'
                  f'{name(m, True)[:3]}{mark}</button>')  # fmt: skip
        if m == page.months[-1] or m[5:] == "12":
            pills += f'<span class="head" aria-hidden="true">{m[:4]}</span>'
    rows = f'<div class="months" role="group" aria-label="Month">{pills}</div>'
    if not years:
        return f'<div class="period">{rows}</div>'
    buttons = "".join(f'<button type="button" data-pick-year="{y}" data-name="{y}" data-when="{spans[y]}" aria-pressed="false">{y}</button>' for y in years)
    switch = ('<div class="mode" role="group" aria-label="Period"><button type="button" data-pick-mode="month" aria-pressed="true">Month</button>'
              '<button type="button" data-pick-mode="year" aria-pressed="false">Year</button></div>')  # fmt: skip
    return f'<div class="period">{switch}{rows}<div class="months" role="group" aria-label="Year" hidden>{buttons}</div></div>'


def write(home: Home, demo: bool = False) -> Path:
    seen = runs.shown(home)  # Before the page, so data that changes in the middle makes the page old.
    write_text(home.dashboard, render(home, demo))
    write_text(home.data / runs.PAGE, seen + "\n")
    return home.dashboard


#: An amount with a sign, inside a sentence.
SIGNED = re.compile(r"[+\u2212](?:[^\s\d<&]{1,3} ?)?\d(?:[\d.,]*\d)?")


def _words(text: str) -> str:
    """A sentence for the page. A browser can end a line between a sign and its amount, and then \u2212$20 looks like $20."""
    return SIGNED.sub(r'<span class="num">\g<0></span>', escape(text))


def _list(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{_words(i)}</li>" for i in items) + "</ul>"


#: A message with 1 short point stands on the page as it is. A longer one opens, so that the numbers stay near the top of a phone.
SHORT_NOTE = 140


def _note(kind: str, title: str, items: list[str], end: str = "") -> str:
    if len(items) <= 1 and sum(map(len, items)) <= SHORT_NOTE:
        return f'<div class="note {kind}"><b>{title}</b>{_list(items)}{end}</div>'
    many = f' <span class="muted">{len(items)}<span class="lbl"> points</span></span>' if len(items) > 1 and not re.search(r"\d", title.split()[0]) else ""
    return (f'<details class="note {kind}"><summary><b>{title}{many}</b><span aria-hidden="true">&#8250;</span></summary>{_list(items)}{end}</details>')


def _warnings(found: list[str], page: Page) -> str:
    out = ""
    if found:
        out += f'<div class="note err"><b>&#9888; Warning about the 2 systems</b>{_list(found)}</div>'
    found_open = page.compared or {"items": [], "open": []}
    open_items = [i["text"] for i in found_open["items"] if i["id"] in found_open["open"]]
    if open_items:
        out += f'<div class="note err"><b>&#9888; {len(open_items)} open difference{"s" * (len(open_items) > 1)} between the systems</b>{_list(open_items[:5] + [f"The tab Analysis shows {len(open_items) - 5} more, in their months."] * (len(open_items) > 5))}</div>'
    months = [c for c in page.changed if not c["late"]]
    if changed := closed.texts(months):
        rest = [f"{len(changed) - 4} more closed months changed too."] if len(changed) > 5 else []
        title = "A closed month changed" if len(months) == 1 else f"{len(months)} closed months changed"
        out += _note("warn", title, changed[:4] + rest if rest else changed, '<p>If this is right, say to your assistant: "Close it again".</p>')
    missing = [m["text"] for m in page.missing]
    # An account counts from the day on which the user approves its starting balance.
    waiting = {b["account"] for b in page.home.load("balances")} | set(page.reach)
    missing += [f"{a['name']}: approve the starting balance. Until then, the net worth does not count this account."
                for i, a in page.accounts.items() if i in waiting and not a.get("opening")]  # fmt: skip
    if missing:
        out += _note("warn", "Missing data", missing)
    return out


def _state(page: Page, month: str) -> str:
    """The banner of a month that can still change."""
    now = month == page.now
    title = f"{name(month)} is not over yet" if now else f"{name(month)} is not complete yet"
    found = ["The numbers grow with each new statement."] if now else page.not_complete(month)
    late = [page.accounts[i]["name"] for i, start in page.starts.items() if start > month]
    if late:
        found.append(f"{', '.join(late)}: the first full month comes later.")
    return _note("wait" if now else "warn", title, found) if found else ""


def _tile(label: str, value: str, color: str = "") -> str:
    dot = f'<i style="background:var({color})"></i>' if color else ""
    return f'<div class="tile"><span class="muted">{dot}{label}</span><b>{value}</b></div>'


def _big(value: str, below: str, color: str = "") -> str:
    """The main number of a card. Its size follows the number of characters, so that a phone shows all of it."""
    size = max(7, len(value) - len('<span class="num"></span>'))
    return f'<div class="big"><div class="hero {color}" style="--n:{size}">{value}</div>{below}</div>'


def _card(title: str, inside: str, kind: str = "") -> str:
    return f'<div class="card{" " + kind if kind else ""}"><h3>{title}</h3>{inside}</div>'


def _rows(rows: list[str]) -> str:
    return f'<div class="rows">{"".join(rows)}</div>'


def _tone(change: int, more_is_good: bool = True) -> str:
    return "" if not change else "good" if (change > 0) == more_is_good else "bad"


#: A growth of more than 1,000% is no growth. The first value was almost 0.
MOST_GROWTH = 1_000


def _no_total(page: Page, month: str) -> str:
    """Why a month has no net worth, and what the user can do."""
    left = [escape(page.accounts[i]["name"]) for i in page.no_balance(month)]
    if not left:
        return f"No account has a balance for {name(month)}, so there is no total."
    names = left[0] if len(left) == 1 else f"{', '.join(left[:-1])} and {left[-1]}"
    return (f"There is no total for {name(month)}, because Sidon has no balance of {names} from that time. Add an older statement. "
            f"Or, if {'this account was not open yet' if len(left) == 1 else 'an account was not open yet'}, tell your assistant.")  # fmt: skip


def _worth_card(page: Page, month: str) -> str:
    worth, last_month = page.worth(month), shift(month, -1)
    if worth is None:
        return _card("Net worth", f"<p>{_no_total(page, month)}</p>")
    # The first month has no month before it, so it shows no comparison.
    last = page.worth(last_month) if last_month in page.months else None
    chip = "" if last is None else _since(page, worth - last, last_month)
    return _card("Net worth", _big(page.r(worth), chip) + "".join(f'<p class="muted">{escape(t)}</p>' for t in page.no_value(month)), "lead")


def _since(page: Page, change: int, month: str) -> str:
    return f'<span class="chip {_tone(change)}">{page.step(change)} <span class="lbl">since {name(month)}</span></span>'


def _why(page: Page, month: str) -> str:
    """The way from the net worth of the month before to this one. Each bar starts where the bar above it ends."""
    why = page.why(month)
    return _way(page, month, why, page.worth(shift(month, -1)) or 0, name(month)) if why else ""


def _way(page: Page, month: str, why: dict[str, Any], start: int, title: str) -> str:
    typed = any(v["growth"] is None for v in page.tracker["portfolio"].get(month, {}).values())
    moves = [page.tracker["lines"][i] for i in why["moves"]]
    items = "".join(f'<li><span>{escape(x["text"])} <span class="muted">{escape(page.accounts[x["account"]]["name"])}, {day_name(x["date"])}</span></span>{page.m(x["flow"], True)}</li>'
                    for x in sorted(moves, key=lambda x: (x["flow"], x["date"])))  # fmt: skip
    parts = (
        ("Kept", why["kept"], "Income minus spending"),
        ("Change in value", why["value"], "Your investments and property" + (". If you type a value, new money is in here too" if typed else "")),
        ("Transfers with only 1 side", why["one_side"], f"No other account shows {'it' if len(moves) == 1 else 'them'}"),
        ("Different dates", why["dates"], "Lines that count in one month and reach the balance in another"),
        ("No line explains it", why["no_reason"], "You typed a balance, or a statement is missing or wrong"),
    )
    path = [0]
    for _, value, _ in parts:
        path.append(path[-1] + value)
    low, wide = min(path), (max(path) - min(path)) or 1

    def row(label: str, text: str, start: int, end: int, color: str, kind: str = "") -> str:
        """The bar of a row: `from` is its left end, `long` its length and `zero` the place of no change, in percent."""
        place = "".join(f"--{k}:{100 * v / wide:.1f}%;" for k, v in (("from", min(start, end) - low), ("long", abs(end - start)), ("zero", -low)))
        return f'class="row fall{kind}" style="{place}--hue:var({color})"><span>{label}<small>{text}</small></span><span>{page.r(end - start, True)}</span>'

    rows = ""
    for n, (label, value, text) in enumerate(parts):
        color = "--up" if value > 0 else "--down"
        if n == 2 and items:
            inside = row(label, text + ' <b aria-hidden="true">&#8250;</b>', path[n], path[n + 1], color)
            rows += f'<details><summary {inside}</summary><ul class="items">{items}</ul></details>'
        elif value:
            rows += f"<div {row(label, text, path[n], path[n + 1], color)}</div>"
    rows += f'<div {row("Net worth", f"From {page.r(start)} to {page.r(start + path[-1])}", 0, path[-1], "--put", " sum")}</div>'
    return _card(f"Why your net worth changed in {title}", f'<div class="rows">{rows}</div>', "wide why")


def _cover(tab: str, label: str) -> str:
    """A press anywhere on a card of the Overview opens the tab with the details."""
    return f'<button type="button" class="cover" data-to="{tab}" aria-label="{label}"></button>'


def _short_card(title: str, more: str, tab: str, label: str, inside: str) -> str:
    return (f'<div class="card">{_cover(tab, label)}<div class="top"><h3>{title}</h3><span class="muted">{more} <span aria-hidden="true">&#8250;</span></span></div>{inside}</div>')


#: The 4 parts of the net worth on the Overview.
SIDES = (("Cash", ("bank",)), ("Investments", PORTFOLIO_KINDS), ("Property", ("property", "other-asset")), ("Debt", LIABILITY_KINDS))


def _worth_short(page: Page, month: str, since: str | None, points: list[str], key: str = "") -> str:
    """The net worth with its line and its parts, and what changed since another month. `key` names the line, if it is not of a month."""
    worth = page.worth(month)
    if worth is None:
        return _short_card("Net worth", "Details", "worth", "Open Net worth", f"<p>{_no_total(page, month)}</p>")
    old = page.worth(since) if since else None
    data = [(m, w) for m in points if (w := page.worth(m)) is not None]
    now, was, parts = page.tracker["balances"].get(month, {}), page.tracker["balances"].get(since or "", {}), ""
    for label, kinds in SIDES:
        mine = [i for i in now if page.accounts[i]["kind"] in kinds]
        if not mine:
            continue
        value, before = (sum(row[i]["amount"] for i in mine if i in row) for row in (now, was))
        debt = label == "Debt"
        change = "" if old is None else f'<small class="{_tone(value - before, not debt)}">{page.step(value - before)}</small>'
        parts += f'<div><span class="muted">{label}</span><b>{page.r(-value if debt else value)}</b>{change}</div>'
    chip = "" if old is None else _since(page, worth - old, since or "")
    more = f"{len(data)} months" if len(data) > 1 else "Details"
    return _short_card("Net worth", more, "worth", "Open Net worth", _big(page.r(worth), chip) + _spark(f"spark-{key or month}", [w for _, w in data]) + f'<div class="parts">{parts}</div>')


def _spark(fade: str, values: list[int]) -> str:
    """A line without numbers. The tab Net worth has the chart with its scale."""
    if len(values) < 2:
        return ""
    low, high = min(values), max(values)
    # A small change of a large amount is almost a flat line, as in the chart.
    room = max(high - low, max(abs(high), abs(low)) // 20, 1)
    path = " ".join(f"{340 * n / (len(values) - 1):.1f},{52 - 46 * (v - low) / room:.1f}" for n, v in enumerate(values))
    return (f'<svg class="spark" viewBox="0 0 340 60" preserveAspectRatio="none" aria-hidden="true"><linearGradient id="{fade}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" style="stop-color:var(--good);stop-opacity:.32"/>'
            f'<stop offset="1" style="stop-color:var(--good);stop-opacity:0.05"/></linearGradient><polygon points="0,60 {path} 340,60" fill="url(#{fade})"/>'
            f'<polyline points="{path}" style="fill:none;stroke:var(--good);stroke-width:2;stroke-linejoin:round" vector-effect="non-scaling-stroke"/></svg>')  # fmt: skip


def _result(page: Page, title: str, more: str, income: int, spent: int, change: str) -> str:
    """What the user kept, with the income and the spending as 2 bars of 1 scale."""
    kept, top = income - spent, max(income, spent, 1)
    said = "No income yet" if income <= 0 else f"You kept <b>{analysis.percent(kept, income)}%</b> of your income" if kept >= 0 else "You spent more than your income"
    bars = "".join(f'<i style="width:{100 * max(v, 0) / top:.1f}%;background:var({c})"></i>' for v, c in ((income, "--up"), (spent, "--down")) if v > 0)
    return _short_card(title, more, "cash", "Open Cash flow",
                       f'<div class="result"><b class="{"good" if kept >= 0 else "bad"}">{page.r(kept, True)}</b><span>{said}</span></div><div class="duo" aria-hidden="true">{bars}</div>'
                       f'<div class="ends"><span>In <b>{page.r(income)}</b></span><span>Out <b>{page.r(spent)}</b></span></div>' + (f'<p class="hint">Biggest change: {change}</p>' if change else ""))  # fmt: skip


def _usual(page: Page, month: str) -> tuple[list[str], dict[str, int]]:
    """The complete months before this one, and what each category costs in an average one. 1 month alone is not an average."""
    past = analysis.before(page, month)
    if len(past) < 2:
        return [], {}
    flows = [page.flow(m)[1] for m in past]
    return past, {c: analysis.average([f.get(c, 0) for f in flows]) for c in {c for f in flows for c in f}}


def _overview(page: Page, month: str) -> str:
    """The answers. Each card opens the tab that explains them."""
    income, spending = page.flow(month)
    past, usual = _usual(page, month)
    steps = [(abs(v), c, v) for c in {*spending, *usual} if c != "Uncategorized" and (v := spending.get(c, 0) - usual.get(c, 0))]
    change = ""
    if past and steps and month != page.now and not page.not_complete(month, spending=True):  # While a line is missing, "below" can be wrong.
        _, category, step = max(steps)
        change = f"<b>{escape(category)}</b>, {page.r(abs(step))} {'above' if step > 0 else 'below'} its {len(past)}-month average"
    since = shift(month, -1)
    out = _worth_short(page, month, since if since in page.months else None, [m for m in page.months if m <= month][-12:])
    out += _result(page, "This month", name(month, True)[:3], income, sum(spending.values()), change)
    return f'<div class="grid">{out}{_attention(page, _points(page, month), "The advice comes when the month is over." if month == page.now else f"Nothing needs you in {name(month)}.")}{_ahead(page, month)}</div>'


#: The Overview shows so many points. The others are in the Analysis.
POINTS = 3


def _points(page: Page, month: str) -> list[tuple[str, str, str, str, str]]:
    """What the user must look at, the most important first: kind, icon, title, text, and the card of the Analysis that it opens.

    An open error and missing data always come first. Then the facts of Sidon, and then the ideas of the assistant."""
    newest, out = month >= page.latest(), []
    if page.compared:
        items = page.compared["items"] if newest else compare.in_month(page.compared["items"], month)
        if found := [i for i in items if i["id"] in page.compared["open"]]:
            asks = all(i["id"].startswith(bills.KEY) or "bills" in i for i in found)
            title = f"A question about {len(found)} bill{'s' * (len(found) > 1)}" if asks else f"{len(found)} open difference{'s' * (len(found) > 1)} between the systems"
            out.append(("error", "\u26a0\ufe0f", title, found[0]["text"], "systems"))
    lost = [] if month == page.now else page.not_complete(month)
    lost = list(dict.fromkeys(([m["text"] for m in page.missing] if newest else []) + lost))
    if lost:
        out.append(("watch", "\U0001f4c4", "Data is missing" + (f", {len(lost)} points" if len(lost) > 1 else ""), lost[0], "accounts"))
    if month == page.now:
        return out
    facts, notes = analysis.facts(page, month), analysis.notes(page, month)[0]
    row = lambda f: ("watch", f["icon"], f["title"], f["text"], "")  # noqa: E731
    out += [row(f) for f in facts if f["kind"] == "watch"]
    out += [("watch", analysis.KINDS["watch"], n["title"], n["text"], "") for n in notes if n["kind"] == "watch"]
    out += [row(f) for f in facts if f["kind"] != "watch" and f["icon"] in analysis.ASKS]
    return out + [("idea", analysis.KINDS["idea"], n["title"], n["text"], "") for n in notes if n["kind"] == "idea"]


def _no_cents(text: str, currency: str) -> str:
    """A sentence with whole amounts. The Analysis has the exact ones. An amount below 1 stays, because $0 would be wrong."""
    places, mark = money.decimals(currency), re.escape(money.SYMBOLS.get(currency) or f"{currency} ")
    found = rf"({mark})([1-9][\d,]*)\.(\d{{{places}}})(?![\d%]|\.\d)"
    near = lambda m: f"{m[1]}{int(m[2].replace(',', '')) + (int(m[3]) * 2 >= 10**places):,}"  # noqa: E731
    return re.sub(found, near, text) if places else text


def _attention(page: Page, points: list[tuple[str, str, str, str, str]], empty: str) -> str:
    """This card is always there, because on a phone it is the way to the Analysis."""
    text_of = lambda kind, text: _words(text if kind == "error" else _no_cents(text, page.currency))  # noqa: E731
    rows = "".join(f'<button type="button" class="ask {kind}" data-to="analysis"{f" data-go={go}" if go else ""}><i aria-hidden="true">{icon}</i><span><b>{text_of(kind, title)}</b><small>{text_of(kind, text)}</small></span>'
                   '<span aria-hidden="true">&#8250;</span></button>' for kind, icon, title, text, go in points[:POINTS])  # fmt: skip
    top = '<div class="top"><h3>Needs attention</h3><button type="button" class="all" data-to="analysis">All advice <span aria-hidden="true">&#8250;</span></button></div>'
    return f'<div class="card">{top}{rows or f"<p>{empty}</p>"}</div>'


def _coming(page: Page, month: str) -> tuple[str, dict[str, Any]] | None:
    """The month with a forecast, seen from this month: the month itself if it is not over, or the next one."""
    coming = month if month == page.now else shift(month, 1)
    said = forecast.look(page, coming) if coming == page.now else None
    return (coming, said) if said else None


def _ahead(page: Page, month: str) -> str:
    """What comes next. An older month has no such card, because its future is over."""
    if month < page.latest():
        return ""
    about = lambda v: f'<span class="num">{forecast.about(v, page.currency)}</span>'  # noqa: E731
    row = lambda label, small, value, cover="": f'<div class="row"><span>{label}<small>{small}</small></span>{cover}<span>{value}</span></div>'  # noqa: E731
    rows = []
    if found := _coming(page, month):
        coming, said = found
        rows.append(row(f"Spending in {name(coming).split()[0]}", f"Forecast, {about(said['low'])} to {about(said['high'])}", about(said["amount"])))
        if said["income"] > 0:
            left = said["income"] - said["amount"]
            rows.append(row("You keep about", f"With an income of {about(said['income'])}", f'<span class="{_tone(left)}">{page.r(left, True)}</span>'))
    if cash := analysis.cover(page, month, analysis.before(page, month)):
        rows.append(row("Cash on hand covers", "With your usual spending" + (" and loan payments" if cash[2] else ""), f"{cash[0] / cash[1]:.1f} months"))
    tab, loans, to_loans = "cash" if rows else "worth", analysis.loans(page, month), _cover("worth", "Open your loans in Net worth")
    stuck = [d for d in loans if d.get("ends") == "never"]
    ends = [d["ends"] for d in loans if "interest_left" in d]
    if stuck:
        rows.append(row(f"{escape(stuck[0]['name'])} does not go down", "The payment is not more than the interest", "Never zero", to_loans))
    elif ends:
        who = f"{escape(loans[0]['name'])} reaches zero" if len(loans) == 1 else "Your loans reach zero" if len(ends) == len(loans) else f"{len(ends)} of {len(loans)} loans reach zero"
        rows.append(row(who, "At today\u2019s payments", name(max(ends), True), to_loans))
    return f'<div class="card">{_cover(tab, "Open Cash flow" if tab == "cash" else "Open Net worth")}<h3>What is ahead</h3>{_rows(rows)}</div>' if rows else ""


def _kept(page: Page, title: str, below: str, income: int, spent: int, gifts: int = 0) -> str:
    """Income minus spending, with both as 1 bar and as numbers."""
    kept = income - spent
    share = f"{analysis.percent(kept, income)}%".replace("-", "\u2212") if income > 0 else "-"
    whole = max(income, 0) + max(spent, 0)
    meter = "".join(f'<i style="flex-grow:{100 * v / whole:.1f};background:var({c})"></i>' for v, c in ((income, "--up"), (spent, "--down")) if v > 0)
    return _card(title, _big(page.r(kept, True), f'<div class="muted">{below}</div>', "good" if kept >= 0 else "bad")
                 + (f'<div class="meter" aria-hidden="true">{meter}</div>' if meter else "")
                 + f'<div class="tiles">{_tile("Income", page.r(income), "--up")}{_tile("Spending", page.r(spent), "--down")}{_tile("Share kept", share)}</div>'
                 + (_rows([f'<div class="row"><span>Gifts and support<small>A part of the income. The forecast does not expect it again</small></span><span>{page.r(gifts)}</span></div>']) if gifts else ""), "lead")  # fmt: skip


def _cash(page: Page, month: str) -> str:
    """The money that came in and went out, and what the next month will probably cost."""
    income, spending = page.flow(month)
    out = _kept(page, f"Kept in {name(month)}", "Income minus spending", income, sum(spending.values()), page.gifts(month))
    return f'<div class="grid">{out}{_card("Income and spending by month", _bars(page, month))}{_forecast(page, month)}{_moves(page, month)}</div>'


#: A longer amount takes its own line below the name of the category.
LONG = 8


def _moves(page: Page, month: str) -> str:
    """The categories that changed most, against the month before and against the usual month."""
    last = shift(month, -1)
    if last not in page.months:
        return ""
    now, before = page.flow(month)[1], page.flow(last)[1]
    past, usual = _usual(page, month)
    rows = []
    for c in {*now, *before, *usual}:
        steps = [now.get(c, 0) - before.get(c, 0)] + ([now.get(c, 0) - usual.get(c, 0)] if past else [])
        if any(steps):
            rows.append((c != "Uncategorized", max(map(abs, steps)), c, steps))
    # A line without a category says nothing about spending. It comes last, and it is not good or bad.
    rows = sorted(rows, reverse=True)[:5]
    if not rows:
        return ""
    long = " long" if any(len(money.whole(v, page.currency, True)) > LONG for *_, steps in rows for v in steps) else ""
    heads = [f"than {name(last).split()[0]}"] + (["than usual"] if past else [])
    out = f'<div class="move names{long}"><span></span>{"".join(f"<span>{h}</span>" for h in heads)}</div>'
    for clear, _, c, steps in rows:
        out += f'<div class="move{long}"><span>{escape(c)}</span>' + "".join(f'<span class="{_tone(v, False) if clear else ""}">{page.r(v, True)}</span>' for v in steps) + "</div>"
    text = f'<p class="muted">Usual is the average of the {len(past)} months before.</p>' if past else ""
    return _card("What changed most in spending", f'<div class="rows{" one" if len(heads) == 1 else ""}">{out}</div>{text}')


def _forecast(page: Page, month: str) -> str:
    """The forecast for the month after the last one that is over, and what became of the forecast for this month."""
    about = lambda v: f'<span class="num">{forecast.about(v, page.currency)}</span>'  # noqa: E731
    row = lambda label, small, value: f'<div class="row"><span>{label}<small>{small}</small></span><span>{value}</span></div>'  # noqa: E731
    out = ""
    if done := forecast.grade(page, month):
        right, count = forecast.record(page, month)
        far = done["outside"]
        chip = f'<span class="chip {"bad" if far > 0 else "good"}">' + (f'{page.r(abs(far))} <span class="lbl">{"above" if far > 0 else "below"} the range</span></span>' if far else "Inside the range</span>")
        rows = [row("The forecast", f"Made on {day_name(done['on'])}", about(done["amount"])), row("The range", "8 of 10 months should be inside", f"{about(done['low'])} to {about(done['high'])}")]
        rows += [row("The first forecast", f"Made on {day_name(first['on'])}, before you named your large costs", about(first["amount"]))] if (first := done.get("first")) else []
        rows += [row("All forecasts", "Inside the range", f"{right} of {count}")] if count > 1 else []
        out += _card(f"Was the forecast for {name(month)} right?", _big(page.r(done["real"]), chip) + _reach(page, done, done["real"], "Real spending") + _rows(rows))
    if not (found := _coming(page, month)):
        return out
    coming, said = found
    so_far = sum(page.flow(coming)[1].values()) if coming in page.months else 0
    names = ", ".join(map(escape, said["names"][:4])) + (f" and {len(said['names']) - 4} more" if len(said["names"]) > 4 else "")
    rows = [row("Spending so far", f"Until {day_name(max((x['date'] for x in page.lines[coming]), default=page.home.today()))}", page.r(so_far))] if so_far else []
    rows += [row("Regular bills", names, about(said["bills"]))] if said["bills"] else []
    if (planned := said.get("planned")) is not None:
        costs = ", ".join(f"{escape(c['name'])} {about(c['amount'])}" for c in planned[:6]) + (f" and {len(planned) - 6} more" if len(planned) > 6 else "")
        rows.append(row("Large costs", costs or "You said that none come", about(said["named"])))
    rows.append(row("Everything else", f"The average of {said['average']} months{', without large purchases' if planned is not None else ''}" if said["average"] > 1 else "As in the month before", about(said["rest"])))
    if said["income"] > 0:
        rows.append(row("You keep about", f"With an income of {about(said['income'])}, " + ("without gifts" if said.get("gifts") else "as before"), about(said["income"] - said["amount"])))
    rough = "Your months are very different from each other, so this number is only a rough guess. " if said["high"] > 3 * said["low"] else ""
    named = " It holds only if you named all your large costs." if planned is not None else ""
    text = f'<p class="muted">{rough}8 of 10 months should be inside the range. Sidon did the same calculation for the last {said["tested"]} months, and the range shows how wrong it was.{named}</p>'
    return _card(f"Forecast of your spending in {name(coming)}", _big(about(said["amount"]), f'<div class="muted">Between {about(said["low"])} and {about(said["high"])}</div>')
                       + _reach(page, said, so_far, "So far") + _rows(rows) + text) + out  # fmt: skip


def _reach(page: Page, said: dict[str, Any], real: int, label: str) -> str:
    """A line from 0 with the range on it, the forecast, and the real spending."""
    top = max(said["high"], real, 1) * 1.06
    at = lambda v: f"{100 * max(v, 0) / top:.1f}%"  # noqa: E731
    dot = f'<i class="real" style="left:{at(real)}"></i>' if real else ""
    legend = '<div class="legend"><span><i style="background:var(--put)"></i>Range</span>' + (f'<span><i style="background:var(--down)"></i>{label}</span>' if real else "") + "</div>"
    words = f"The range goes from {forecast.about(said['low'], page.currency)} to {forecast.about(said['high'], page.currency)}." + (f" {label}: {money.show(real, page.currency)}." if real else "")
    return (f'<div class="reach" role="img" aria-label="{escape(words)}"><i class="span" style="left:{at(said["low"])};width:{at(said["high"] - said["low"])}"></i>'
            f'<i class="aim" style="left:{at(said["amount"])}"></i>{dot}</div>{legend}')  # fmt: skip


def _bills(page: Page, month: str) -> str:
    rows = []
    for b in sorted(page.bills, key=lambda b: b["day"]):
        day, amount = regular.paid(page, b).get(month, ("", b["amount"]))
        state = f"Paid {day_name(day)}" if day else "Not seen on a statement" if EVERY[b["every"]] >= 12 else f"Every {b['every']}"
        rows.append(f'<div class="row"><span>{escape(b["name"])}<small>{state}</small></span><span>{page.m(amount)}</span></div>')
    out = _rows(rows) if rows else ""
    rows = []
    found = regular.find(page, month)[:8]
    twice = {b.name for b in found if sum(o.name == b.name for o in found) > 1}
    for bill in found:
        each = "Every 2 weeks" if bill.every == "two weeks" else f"Each {bill.every}"
        last = [-x["flow"] for x in page.lines[month] if x["id"] in bill.lines]
        state = f"Paid {day_name(bill.last)}" if last else f"The last one was on {day_name(bill.last)}"
        change = "" if bill.steady or bill.new_price else f", from {page.m(min(bill.amounts[-6:]))} to {page.m(max(bill.amounts[-6:]))}"
        which = f" <span class=\"muted\">around day {int(bill.last[8:])}</span>" if bill.name in twice else ""
        rows.append(f'<div class="row"><span>{escape(bill.name)}{which}<small>{each}{change}. {state}</small></span><span>{page.m(sum(last) if last else bill.usual)}</span></div>')
    if rows:
        out += ('<h4 class="found">Found by Sidon</h4>' if out else "") + _rows(rows) + '<p class="muted">These payments come again and again. You did not name them as bills. Tell your assistant if you want them in your list.</p>'
    return _card("Regular bills", out, "last") if out else ""


#: So many rows of a long list show at once. The others open.
FEW = 5


def _spending(page: Page, month: str) -> str:
    spending = sorted(((c, v) for c, v in page.flow(month)[1].items() if v), key=lambda i: (-i[1], i[0]))
    lines: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for x in page.lines[month]:
        lines[x["category"]].append(x)
    whole = sum(v for _, v in spending if v > 0)
    rows = ""
    for n, (category, value) in enumerate(spending):
        items = _items(page, lines[category])
        part = f' <span class="muted">{round(100 * value / whole)}%</span>' if value > 0 else ""
        rows += (f'<details><summary class="cat"><i style="--c:var(--c{n + 1 if n < 9 else 0})"></i><span>{escape(category)}</span><span><b>{page.r(value)}</b>{part}</span>'
                 f'<span aria-hidden="true">&#8250;</span></summary><ul class="items">{items}</ul></details>')  # fmt: skip
    total = sum(v for _, v in spending)
    rows = f'<div class="rows">{rows or "<p>No spending in this month.</p>"}<div class="row sum"><span>Total</span><span>{page.r(total)}</span></div></div>'
    donut = _donut([v for _, v in spending if v > 0], money.whole(total, page.currency))
    out = _card("By category", f'<div class="split pie">{donut}{rows}</div>' if donut else rows, "wide")
    unsure = sorted((x for x in page.lines[month] if x["flags"]), key=lambda x: x["flow"])
    if unsure:
        items = [f'<div class="row"><span>{escape(page.shop(x))}<small>{day_name(x["date"])}, {escape(x["category"])}, {escape(", ".join(x["flags"]))}</small></span><span>{page.m(x["flow"], True)}</span></div>' for x in unsure]
        rows = _rows(items[:FEW])
        if len(items) > FEW:
            rows += f'<details class="rest"><summary>{len(items) - FEW} more <span aria-hidden="true">&#8250;</span></summary>{_rows(items[FEW:])}</details>'
        out += _card("Sidon is not sure about these", rows + '<p class="muted">Tell your assistant what they are. Sidon keeps the answer as a rule.</p>', "wide")
    return _lens(out, _bills(page, month))


def _lens(spending: str, bills: str) -> str:
    """All spending, or only the regular bills. Without the script, both are there, one below the other."""
    if not bills:
        return f'<div class="grid">{spending}</div>'
    return ('<div class="mode lens" role="group" aria-label="What to show"><button type="button" data-pick-lens="all" aria-pressed="true">All spending</button>'
            '<button type="button" data-pick-lens="bills" aria-pressed="false">Regular bills</button></div>'
            f'<div class="grid" data-lens="all">{spending}</div><div class="grid" data-lens="bills">{bills}</div>')  # fmt: skip


def _items(page: Page, lines: list[dict[str, Any]]) -> str:
    """The shops of a category, the largest sum first. A shop with more than 1 line opens, and shows each of them as the bank prints it."""
    out = ""
    for shop, own in sorted(labels.groups([(page.shop(x), x) for x in lines]), key=lambda g: (sum(x["flow"] for x in g[1]), g[0])):
        total = page.m(-sum(x["flow"] for x in own))
        inside = ""
        for x in sorted(own, key=lambda x: (x["date"], x["flow"])):
            printed = "" if x["text"].casefold() == shop.casefold() else f" <small>{escape(x['text'])}</small>"
            inside += f'<li><span>{day_name(x["date"])}{printed}</span>{page.m(-x["flow"])}</li>'
        if len(own) > 1:
            out += (f'<li><details class="shop"><summary><span>{escape(shop)} <span class="muted">{len(own)} times <b aria-hidden="true">&#8250;</b></span></span>{total}</summary>'
                    f"<ul>{inside}</ul></details></li>")  # fmt: skip
        else:
            text = "" if own[0]["text"].casefold() == shop.casefold() else f"<small>{escape(own[0]['text'])}</small>"
            out += f'<li><span>{escape(shop)} <span class="muted">{day_name(own[0]["date"])}</span>{text}</span>{total}</li>'
    return out


def _donut(values: list[int], total: str, label: str = "The parts of the spending") -> str:
    """The parts of a whole, the largest first. After 9 parts, the rest is 1 gray part."""
    if not values:
        return ""
    parts = [*values[:9], sum(values[9:])] if len(values) > 9 else values
    around, start, out = 546.6, 0.0, '<circle cx="100" cy="100" r="87" style="stroke:var(--wash2)"/>'
    for n, value in enumerate(parts):
        long = around * value / sum(values)
        gap = 2 if len(parts) > 1 else 0
        out += (f'<circle cx="100" cy="100" r="87" transform="rotate(-90 100 100)" style="stroke:var(--c{n + 1 if n < 9 else 0})" '
                f'stroke-dasharray="{max(long - gap, 1):.1f} {around}" stroke-dashoffset="{-start:.1f}"/>')  # fmt: skip
        start += long
    size = min(22, 205 / len(total))
    return (f'<svg class="donut" viewBox="0 0 200 200" role="img" aria-label="{label}">{out}'
            f'<text class="lbl" x="100" y="90">TOTAL</text><text x="100" y="{100 + size * .75:.1f}" style="font-size:{size:.1f}px">{total}</text></svg>')  # fmt: skip


def _worth(page: Page, month: str) -> str:
    out = _worth_card(page, month) + _card("Net worth by month", _line(page, month)) + _why(page, month)
    return f'<div class="grid">{out}{_sheet(page, month, shift(month, -1))}{_zero(page, month)}{_debts(page, month)}</div>'


def _sheet(page: Page, month: str, since: str, year: bool = False) -> str:
    """Each account with its balance in this month, and the change since another month. For a year, each account also shows where it began."""
    row, before = page.tracker["balances"].get(month, {}), page.tracker["balances"].get(since, {})
    order = {k: n for n, k in enumerate(ASSET_KINDS)}
    sheet = ""
    for title, debt in (("What you own", False), ("What you owe", True)):
        rows, total = "", 0
        for i, a in sorted(page.accounts.items(), key=lambda x: (order.get(x[1]["kind"], 0), x[1]["name"])):
            if is_liability(a) != debt or not a.get("opening"):
                continue
            seen = row.get(i)
            if not seen:
                rows += f'<div class="row"><span>{escape(a["name"])}</span><span>{"Not open yet" if i in page.tracker.get("new", ()) else "No balance yet"}</span></div>'
                continue
            total += seen["amount"]
            change = seen["amount"] - before[i]["amount"] if i in before else 0
            step = f'<small class="{_tone(change, not debt)}">{page.r(change, True)}</small>' if change else ""
            small = f"Balance of {day_name(seen['date'])}{' and the lines after it' if seen.get('later') else ''}" if not year else f"{page.r(before[i]['amount'])} in {name(since)}" if i in before else f"New since {name(since)}" if since else ""
            rows += f'<div class="row"><span>{escape(a["name"])}<small>{small}</small></span><span>{page.r(seen["amount"])}{step}</span></div>'
        if rows:
            sheet += f'<div class="{"owe" if debt else "own"}"><div class="bd"><h3>{title}</h3>{page.r(total)}</div>{rows}</div>'
    return f'<div class="card wide"><div class="split">{sheet}</div></div>'


def _zero(page: Page, month: str) -> str:
    """When the loans end, with the rate and the payment of today: what is left, the interest that is still to come, and the last month."""
    found = analysis.loans(page, month)
    ending = [d for d in found if "interest_left" in d]
    if not ending:
        return ""
    owed, interest = (sum(d[k] for d in ending) for k in ("owed", "interest_left"))
    last, one = max(d["ends"] for d in ending), len(found) == 1
    who = f"{escape(ending[0]['name'])} reaches zero" if len(ending) == 1 else "All your loans reach zero" if len(ending) == len(found) else f"{len(ending)} of your {len(found)} loans reach zero"
    out = f'<div class="big"><div class="hero" style="--n:{len(name(last, True))}">{name(last, True)}</div><div class="muted">{who}, at today\u2019s payments</div></div>'
    out += _divided(owed, interest)
    out += f'<div class="tiles">{_tile("Still owed", page.r(owed), "--put")}{_tile("Interest", page.r(interest), "--c1")}{_tile("Together", page.r(owed + interest))}</div>'
    rows = ""
    for d in found:
        where = {rates.PRINTED: "from the statement", rates.TYPED: "as you typed it", rates.CALCULATED: "calculated from the interest on the statements"}
        rate = f"{d['rate']}% interest, {where[d['rate_from']]}" if "rate" in d else ""
        if other := rates.other(page.accounts[d["id"]], page.statements):
            rate += f". The interest on the statements shows about {other}%. Tell your assistant which one is right"
        if "interest_left" in d:
            cost = d["interest_each_month"]
            parts = f"<small>Of the next {page.r(d['payment'])}, about {page.r(d['payment'] - cost)} lowers the debt and {page.r(cost)} is interest</small>"
            if more := d.get("pay_more"):
                parts += f"<small>With {page.r(more['each_month'])} more each month: {name(more['ends'], True)}, and {page.r(more['less_interest'])} less interest</small>"
            end = f'{name(d["ends"], True)}<small>{page.r(d["owed"])} left</small>'
        else:
            lost = [w for k, w in (("rate", "interest rate"), ("payment", "payment")) if k not in d]
            parts = "<small>" + ("The payment is not more than the interest, so the debt does not go down" if d.get("ends") == "never" else f"Tell your assistant the {' and the '.join(lost)}" if lost else "The payment that Sidon knows is not the whole one") + "</small>"
            end = f'{"Never" if d.get("ends") == "never" else "Not known"}<small>{page.r(d["owed"])} left</small>'
        rows += f'<div class="row"><span>{escape(d["name"])}{f"<small>{escape(rate)}</small>" if rate else ""}{parts}</span><span>{end}</span></div>'
    rest = "" if one or len(ending) == len(found) else " The large numbers count only the loans with an end."
    return _card("Your way to zero", out + f'<div class="rows">{rows}</div><p class="muted">This is an estimate. It is right if the rate and the payment stay the same. If the payment also pays escrow or fees, it takes longer.{rest}</p>', "wide")


def _divided(*values: int) -> str:
    """1 bar with 2 parts: what is left of a debt, and its interest."""
    whole = sum(values) or 1
    return '<div class="meter" aria-hidden="true">' + "".join(f'<i style="flex-grow:{100 * v / whole:.1f};background:var({c})"></i>' for v, c in zip(values, ("--put", "--c1"), strict=True) if v > 0) + "</div>"


def _debts(page: Page, month: str) -> str:
    """The rules of each debt: what the user said about the interest, the limit and the payment."""
    seen = page.tracker["balances"].get(month, {})
    rows, whole = "", 0
    debts = [a for i, a in page.accounts.items() if is_liability(a) and i in seen and not a.get("closed")]
    for a in sorted(debts, key=lambda a: (a.get("details", {}).get("due_day", 32), a["name"])):
        payment, unknown = a.get("details", {}).get("payment"), [interview.WORDS[f] for f in a.get("unknown", []) if f != "balance" and not (f == "rate" and rates.known(a, page.statements)[0])]
        text = ", ".join(interview.facts(page.home, a, seen[a["id"]]["amount"]))
        whole += payment or 0
        rows += (f'<div class="row"><span>{escape(a["name"])}<small>{escape(text or "No details yet")}</small>'
                 + (f'<small>Not known yet: {escape(", ".join(unknown))}</small>' if unknown else "")
                 + f'</span><span>{page.m(payment) if payment is not None else "-"}</span></div>')  # fmt: skip
    if not rows:
        return ""
    total = f'<div class="row sum"><span>Payments each month</span><span>{page.m(whole)}</span></div>' if whole else ""
    return _card("Your debts and their payments", f'<div class="rows">{rows}{total}</div>', "wide")


def _portfolio(page: Page, month: str) -> str:
    row, p = page.tracker["portfolio"].get(month, {}), page.portfolio(month)
    if not p:
        return f'<div class="grid">{_card("Your investments", "<p>No investment has a value for this month yet.</p>", "wide")}</div>'
    since, step = min(page.accounts[i]["opening"]["date"] for i in row), p["growth_this_month"]
    chip = "" if step is None else f'<span class="chip {_tone(step)}">{page.step(step)} <span class="lbl">growth in {name(month)}</span></span>'
    inside = _big(page.r(p["value"]), chip)
    if p["growth"] is not None:
        exact = 100 * p["growth"] / p["put_in"] if p["put_in"] else 0
        part = ("\u2212" if exact < 0 else "+" if exact else "") + (f"{abs(exact):.0f}%" if abs(exact) >= 10 or not exact else f"{abs(exact):.1f}%" if abs(exact) >= 0.1 else f"{abs(exact):.2f}%")
        # The first statement can start at almost 0. Then a part of it says nothing.
        tiles = [_tile("Put in", page.r(p["put_in"]), "--put"), _tile("Growth", page.r(p["growth"], True), "--good" if p["growth"] >= 0 else "--bad")]
        tiles += [_tile("In percent", f'<span class="num">{part}</span>')] if abs(p["growth_percent"]) <= MOST_GROWTH else []
        inside += f'<div class="tiles">{"".join(tiles)}</div>'
        inside += f'<p class="muted">Money that you put in is not growth. Sidon counts from your first value, on {day_name(since)}. That value counts as money that you put in.</p>'
    out = _card("Your investments", inside, "lead") + _two_lines(page, month)
    rows = ""
    for i, v in sorted(row.items(), key=lambda x: -x[1]["value"]):
        share = analysis.percent(v["value"], p["value"])
        text = page.no_growth(i) if v["growth"] is None else (
            f"Put in {page.r(v['put_in'])}, growth <span class=\"{_tone(v['growth'])}\">{page.r(v['growth'], True)}</span>")  # fmt: skip
        rows += (f'<div class="row bar" style="--share:{min(max(share, 0), 100)}%"><span>{escape(page.accounts[i]["name"])}<small>{text}</small></span><span>{page.r(v["value"])}<small>{share}%</small></span></div>')
    out += _card("By account", f'<div class="rows">{rows}</div>', "wide")
    held, whole = page.holdings(month), sum(page.holdings(month).values())
    if held and whole > 0:
        items = [*list(held.items())[:9], *([("Everything else", sum(list(held.values())[9:]))] if len(held) > 9 else [])]
        rows = "".join(f'<div class="row piece"><i style="--c:var(--c{n + 1 if n < 9 else 0})"></i><span>{escape(what)}</span><span>{page.r(v)}<small>{analysis.percent(v, whole)}%</small></span></div>' for n, (what, v) in enumerate(items))
        inside = f'<div class="split pie">{_donut([v for _, v in items if v > 0], money.whole(whole, page.currency), "The parts of the portfolio")}<div class="rows">{rows}</div></div>'
        out += _card("What you hold", inside + '<p class="muted">From the last statement of each account.</p>', "wide")
    else:
        out += _card("What you hold", "<p>No statement shows it yet. If your statements list your funds or stocks, ask your assistant to read them.</p>")
    return f'<div class="grid">{out}</div>'


def _insight(kind: str, icon: str, title: str, text: str, badge: str = "") -> str:
    return f'<div class="tip {kind}"><i aria-hidden="true">{icon}</i><div><h4>{badge}{_words(title)}</h4><p>{_words(text)}</p></div></div>'


def _analysis(page: Page, month: str) -> str:
    good, old = analysis.notes(page, month)
    written = "".join(_insight(n["kind"], analysis.KINDS[n["kind"]], n["title"], n["text"],
                               f'<span class="badge {n["state"]}">{analysis.STATES[n["state"]]}</span> ' if "state" in n else "") for n in good)  # fmt: skip
    if old:
        written += f'<p class="muted">{old} note{"s" if old > 1 else ""} used numbers that changed later, so Sidon does not show {"them" if old > 1 else "it"}. Ask your assistant for new notes.</p>'
    if month == page.now:
        found = "<p>The analysis comes when the month is over.</p>"
    else:
        found = "".join(_insight(f["kind"], f["icon"], f["title"], f["text"]) for f in analysis.facts(page, month)) or "<p>Nothing stands out in this month.</p>"
        late = page.not_complete(month)
        found += f'<p class="muted">{name(month)} is not complete yet, so this can change.</p>' if late else ""
    out = _card(f"Notes about {name(month)}", written, "wide tips") if written else ""
    out += _card("What Sidon sees", found, "wide tips")
    if not written and month != page.now:
        out += _card("Notes", '<p>There are no notes for this month yet. Say to your assistant: "Write the analysis of ' + name(month) + '".</p>', "wide")
    if month < page.now:
        out += _accounts(page, month)
    return f'<div class="grid">{out}</div><h2 class="systems">The 2 systems</h2>{_check(page, month)}'


def _accounts(page: Page, month: str) -> str:
    """Each account with the state of its statement, so that nobody forgets one."""
    look = {monthly.HERE: ("same", "Here"), monthly.MISSING: ("missing", "Missing"), monthly.LATER: ("missing", "Comes later"), monthly.NOT_YET: ("", "Not due yet"), monthly.NONE: ("", "No statement"), monthly.CLOSED: ("", "Closed")}
    rows = [f'<div class="row"><span>{escape(r["name"])}<small>{escape(r["note"])}</small></span><span class="chip {look[r["state"]][0]}">{look[r["state"]][1]}</span></div>'
            for r in monthly.look(page.home, month, page.statements)]  # fmt: skip
    return _card(f"Your accounts in {name(month)}", _rows(rows), "wide accounts") if rows else ""


def _check(page: Page, month: str) -> str:
    last = ""
    if page.runs:
        r = page.runs[-1]
        done = all(v == "done" for v in r["systems"].values())
        what = "Close of " + name(r["month"]) if r["kind"] == "close" else "Refresh"
        last = _card("Last run", _rows([
            f'<div class="row"><span>{what}<small>{day_name(r["time"][:10])}, run {r["run"]}</small></span><span>{"Complete" if done else "Not complete"}</span></div>',
            *(f'<div class="row"><span>{label}</span><span class="{"good" if r["systems"][k] == "done" else "bad"}">{r["systems"][k].capitalize()}</span></div>'
              for k, label in (*runs.NAMES.items(), ("comparison", "The comparison")))]), "narrow")  # fmt: skip
    if not page.compared:
        return f'<div class="grid">{_card("No comparison", "<p>The 2 systems have no complete run to compare.</p>")}{last}</div>'
    items = compare.in_month(page.compared["items"], month)
    status = page.compared["months"].get(month, compare.SAME)
    ledger = page.ledger
    income, spending = page.flow(month)
    b = ledger["months"].get(month, {"income": 0, "spending": {}})
    worth = page.worth(month)
    keys = [k for k in ledger["balances"] if k <= month]
    other = ledger["balances"][max(keys)] if keys else {}
    theirs = sum(-v if is_liability(page.accounts[i]) else v for i, v in other.items())
    table = [("Income", income, b["income"]), ("Spending", sum(spending.values()), sum(b["spending"].values()))]
    if worth is not None:
        table.append(("Net worth", worth, theirs))
    grown = [(v["growth"], ledger["growth"][i][month]) for i, v in page.tracker["portfolio"].get(month, {}).items()
             if v["growth"] is not None and month in ledger["growth"].get(i, {})]  # fmt: skip
    if grown:
        table.append(("Growth of the investments", sum(x for x, _ in grown), sum(y for _, y in grown)))
    rows = [f'<div class="row"><span>{t}<small>Tracker {page.m(x)}</small><small>Ledger {page.m(y)}</small></span>'
            f'<span>{"Same" if x == y else page.m(y - x, True) + "<small>difference</small>"}</span></div>' for t, x, y in table]  # fmt: skip
    out = (f'<div class="card"><div class="top"><h3>{name(month)}</h3><span class="chip {CHIP[status]}">{WORDS[status]}</span></div>{_rows(rows)}'
           '<p class="muted">The tracker starts at the last balance that a statement prints, and adds the lines after it. The ledger adds every line to the starting balance. Each system works alone.</p></div>')  # fmt: skip
    rows = [f'<div class="row"><span><span class="chip {CHIP[i["why"]]}">{i["why"].capitalize()}</span> {escape(i["text"]).replace(chr(0x2212), chr(0x2212) + "&NoBreak;")}'
            f'<small>{escape(i.get("fix", ""))}</small></span><span>{page.m(i["amount"], True)}</span></div>' for i in items]  # fmt: skip
    out += _ledger(page, month)
    out += _card("Every difference, explained", _rows(rows) if rows else "<p>There is no difference in this month.</p>", "wide")
    return f'<div class="grid">{out}{last}</div>'


def _ledger(page: Page, month: str) -> str:
    """The way from the starting balances to the net worth, from the entries of the ledger alone. It is the trial balance in plain words."""
    sums: dict[str, int] = defaultdict(int)
    for account, by_month in page.ledger.get("accounts", {}).items():
        group = account.partition(":")[0]
        sums["Net worth" if group in ("Assets", "Liabilities") else account if group in ("Equity", "Suspense") else group] -= by_month.get(month, 0)
    if month not in page.ledger["balances"] or not sums:
        return ""
    parts = (("Starting balances", "What you had minus what you owed on the first day of each account", "Equity:Opening balances"),
             ("Money of new loans", "You got it, and the starting balance of the loan has the debt", "Equity:Money of new loans"), ("Income", "Since the start", "Income"),
             ("Spending", "Since the start", "Expenses"), ("Change in value", "Of your investments and property", "Equity:Change in value"),
             ("Transfers with only 1 side", "No other account shows them", "Suspense:Only 1 side"),
             ("Transfers on the way", "1 account shows them in this month, and the other one in the next month", "Suspense:Transfers"))  # fmt: skip
    rows = "".join(f'<div class="row"><span>{label}<small>{text}</small></span><span>{page.m(sums[key], key != "Equity:Opening balances")}</span></div>'
                   for label, text, key in parts if sums[key])  # fmt: skip
    rows += f'<div class="row sum"><span>Net worth in the ledger</span><span>{page.m(-sums["Net worth"])}</span></div>'
    count = sum(of(e["booked"]) <= month for e in page.ledger["entries"])
    return _card("From your starting balances to your net worth", f'<div class="rows">{rows}</div><p class="muted">The ledger has {count} entries up to this month. Each one says where the money '
                 "came from and where it went. You see all of them in the tab Ledger of the workbook.</p>")  # fmt: skip


def _ticks(low: int, high: int, currency: str) -> list[int]:
    unit = 10 ** money.decimals(currency)
    # A small change of a large amount is almost a flat line, with short labels.
    span = max(high - low, max(abs(high), abs(low)) // 20, unit)
    step = unit
    # The smallest step with at most 6 parts. With larger steps, half of the chart can stay empty.
    while -(-high // step) - low // step > 6 or span / step > 6:
        step = next(s for s in (step * 2, step * 5, step * 10) if s > step and str(s // unit).rstrip("0") in ("1", "2", "5"))
    first = low // step * step
    out = [first, first + step]  # A flat line also needs 2 grid lines.
    while out[-1] < high:
        out.append(out[-1] + step)
    return out


def _short(units: int, currency: str) -> str:
    value = units / 10 ** money.decimals(currency)
    sign = "\u2212" if value < 0 else ""
    value = abs(value)
    for size, letter in ((1e6, "M"), (1e3, "K")):
        if value >= size * 10 or (value >= size and letter == "M"):
            return f"{sign}{value / size:g}{letter}"
    return f"{sign}{value:,.0f}"


W, H, BASE = 340, 196, 166


def _margin(ticks: list[int], currency: str) -> int:
    """Space for the longest label of the axis."""
    return max(42, 10 + 7 * max(len(_short(t, currency)) for t in ticks))


def _frame(ticks: list[int], y: Any, currency: str, both_ways: bool = False) -> str:
    x = _margin(ticks, currency)
    return "".join(f'<line class="{"zero" if both_ways and not t else "gridline"}" x1="{x}" x2="{W}" y1="{y(t):.1f}" y2="{y(t):.1f}"/>'
                   f'<text x="{x - 8}" y="{y(t) + 4:.1f}" text-anchor="end">{_short(abs(t) if both_ways else t, currency)}</text>' for t in ticks)  # fmt: skip


def _hit(tip: str, left: float, right: float, x: float, y: float | None = None) -> str:
    """One month of a chart. The script and a screen reader use its text and its place."""
    place = f' data-y="{y:.1f}"' if y is not None else ""
    return f'<rect class="hit" tabindex="0" data-x="{x:.1f}"{place} x="{left:.1f}" y="0" width="{right - left:.1f}" height="{BASE}"><title>{escape(tip)}</title></rect>'


def _bar(left: float, wide: float, zero: float, end: float, color: str) -> str:
    """A bar from the zero line to `end`, with round corners at the end."""
    way = 1 if end > zero else -1
    r = min(4, abs(end - zero), wide / 2)
    return (f'<path style="fill:var({color})" d="M{left:.1f} {zero:.1f}V{end - way * r:.1f}q0 {way * r:.1f} {r:.1f} {way * r:.1f}h{wide - 2 * r:.1f}'
            f'q{r:.1f} 0 {r:.1f} {-way * r:.1f}V{zero:.1f}z"/>')  # fmt: skip


def _bars(page: Page, month: str, only: list[str] | None = None) -> str:
    """Income goes up from the zero line and spending goes down, so the place shows it, and not only the color."""
    shown = only or [m for m in page.months if m <= month][-12:]
    data = [(m, page.flow(m)[0], sum(page.flow(m)[1].values())) for m in shown]
    ends = [v for _, income, spent in data for v in (income, -spent)]
    ticks = _ticks(min(0, *ends), max(1, *ends), page.currency)
    y = lambda v: BASE - (BASE - 10) * (v - ticks[0]) / (ticks[-1] - ticks[0])  # noqa: E731
    edge = _margin(ticks, page.currency)
    slot = (W - edge) / len(data)
    wide = min(22, slot - 5)
    out = _frame(ticks, y, page.currency, True)
    for n, (m, income, spent) in enumerate(data):
        middle = edge + slot * (n + 0.5)
        # A negative income or a refund goes the other way. Then the 2 bars share the space.
        half = income < 0 or spent < 0
        for place, value, color in ((0, income, "--up"), (1, -spent, "--down")):
            if value:
                size = wide / 2 - 1 if half else wide
                out += _bar(middle - wide / 2 + (wide / 2 + 1) * place * half, size, y(0), y(value), color)
        tip = f"{name(m)}\nIncome {money.show(income, page.currency)}\nSpending {money.show(spent, page.currency)}"
        out += f'<text x="{middle:.1f}" y="{BASE + 20}" text-anchor="middle">{name(m, True)[:3]}</text>' + _hit(tip, middle - slot / 2, middle + slot / 2, middle)
    legend = '<div class="legend"><span><i style="background:var(--up)"></i>Income</span><span><i style="background:var(--down)"></i>Spending</span></div>'
    return f'{legend}<div class="chart bars"><svg viewBox="0 0 {W} {H}" role="group" aria-label="Income and spending by month">{out}</svg></div>'


def _line(page: Page, month: str, only: list[str] | None = None) -> str:
    data = [(m, w) for m in only or page.months if m <= month and (w := page.worth(m)) is not None][-24:]
    if len(data) < 2:
        return '<p class="muted">The line appears after 2 months with a balance for every account.</p>'
    return _curve(page, f"fade-{month}{len(only or [])}", data, "Net worth by month")


def _two_lines(page: Page, month: str, only: list[str] | None = None) -> str:
    """The value of the investments, and the money that went in. The space between them is growth."""
    data = [(m, p["value"], p["put_in"]) for m in only or page.months if m <= month and (p := page.portfolio(m))][-24:]
    if len(data) < 2:
        return _card("Value and money put in", '<p class="muted">The lines appear after 2 months with a value.</p>')
    # A typed value has no money put in, so with such an account the 2 lines are not about the same accounts.
    whole = all(v["growth"] is not None for m, *_ in data for v in page.tracker["portfolio"][m].values())
    legend = '<div class="legend"><span><i style="background:var(--good)"></i>Value</span><span><i style="background:var(--put)"></i>Money put in</span></div>' if whole else ""
    chart = _curve(page, f"folio-{month}{len(only or [])}", [(m, v) for m, v, _ in data], "Value of the investments by month", [p for *_, p in data] if whole else None)
    return _card("Value and money put in" if whole else "Value by month", legend + chart)


def _curve(page: Page, fade: str, data: list[tuple[str, int]], label: str, under: list[int] | None = None,
           tips: list[str] | None = None, colors: tuple[str, str] = ("--good", "--put")) -> str:  # fmt: skip
    """`tips` has a text of its own for each month. A line with such a text is a sum, so its scale starts at zero."""
    values = [w for _, w in data]
    ends = values + (under or []) + ([0] if tips else [])
    ticks = _ticks(min(ends), max(ends + ([1] if tips else [])), page.currency)
    y = lambda v: BASE - (BASE - 10) * (v - ticks[0]) / (ticks[-1] - ticks[0])  # noqa: E731
    edge = _margin(ticks, page.currency)
    step = (W - edge - 26) / (len(data) - 1)
    points = [(edge + 12 + step * n, y(v)) for n, v in enumerate(values)]
    path = " ".join(f"{a:.1f},{b:.1f}" for a, b in points)
    second = " ".join(f"{a:.1f},{y(v):.1f}" for (a, _), v in zip(points, under or [], strict=False))
    out = (f'<linearGradient id="{fade}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" style="stop-color:var({colors[0]});stop-opacity:.32"/><stop offset="1" style="stop-color:var({colors[0]});stop-opacity:0"/></linearGradient>'
           + _frame(ticks, y, page.currency)
           + f'<polygon points="{points[0][0]:.1f},{BASE} {path} {points[-1][0]:.1f},{BASE}" fill="url(#{fade})"/>'
           + (f'<polyline points="{second}" style="fill:none;stroke:var({colors[1]});stroke-width:2;stroke-dasharray:5 4;stroke-linejoin:round;stroke-linecap:round"/>' if under else "")
           + f'<polyline points="{path}" style="fill:none;stroke:var({colors[0]});stroke-width:2;stroke-linejoin:round;stroke-linecap:round"/>'
           f'<circle cx="{points[-1][0]:.1f}" cy="{points[-1][1]:.1f}" r="4.5" style="fill:var({colors[0]});stroke:var(--bg);stroke-width:2"/>')  # fmt: skip
    every = max(1, -(-len(data) // 8))
    for n, ((m, v), (x, at)) in enumerate(zip(data, points, strict=True)):
        if (len(data) - 1 - n) % every == 0:
            out += f'<text x="{x:.1f}" y="{BASE + 20}" text-anchor="middle">{name(m, True)[:3]}</text>'
        change = f"\nPut in {money.show(under[n], page.currency)}\nGrowth {money.show(v - under[n], page.currency, True)}" if under else f"\n{money.show(v - values[n - 1], page.currency, True)}" if n else ""
        text = tips[n] if tips else f"{money.show(v, page.currency)}{change}"
        out += _hit(f"{name(m)}\n{text}", max(edge, x - step / 2), min(W, x + step / 2), x, at)
    return f'<div class="chart"><svg viewBox="0 0 {W} {H}" role="group" aria-label="{label}">{out}</svg></div>'
