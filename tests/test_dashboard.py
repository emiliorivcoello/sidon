# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The dashboard: safe text, honest months, and a page that fits on each screen."""

from __future__ import annotations

import json
import random
import re
import shutil
import subprocess
from html.parser import HTMLParser

import pytest
from conftest import approve, keep

from sidon import SOURCE, dashboard, runs, setup_flow
from sidon.home import Home
from sidon.months import between, last_day

BAD = '<script>alert(1)</script> "quoted" & <img src=x onerror=alert(2)>'


class Page(HTMLParser):
    """The text that a person sees, for each tab and month, and every tag with its attributes."""

    def __init__(self, html):
        super().__init__()
        self.html, self.tags, self.text, self.place, self.depth = html, [], {}, [], 0
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        if tag in ("div", "section", "header", "style", "script"):
            self.place.append((tag, attrs.get("data-tab") or attrs.get("data-month") or (tag if tag in ("style", "script") else "")))

    def handle_endtag(self, tag):
        if tag in ("div", "section", "header", "style", "script"):
            assert self.place.pop()[0] == tag, "a tag is not closed"

    def handle_data(self, data):
        key = " ".join(name for _, name in self.place if name)
        self.text[key] = self.text.get(key, "") + data + "|"


def show(home):
    approve(home)
    row = runs.run_both(home, "refresh")
    assert set(row["systems"].values()) == {"done"}, row["errors"]
    dashboard.write(home)
    return Page(home.dashboard.read_text(encoding="utf-8"))


def opens_on(page):
    return [a["data-pick-month"] for t, a in page.tags if a.get("aria-pressed") == "true" and "data-pick-month" in a]


def months(page):
    """The buttons of the months. A year has a button too, and test_year.py looks at it."""
    return [a["data-pick-month"] for t, a in page.tags if len(a.get("data-pick-month", "")) == 7]


def test_text_from_statements_is_only_text(home):
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC", "categories": ["Other", f"Kind {BAD}"]})
    account = setup_flow.add_accounts(home, "bank", [{"name": f"Bank {BAD}"}])[0]
    setup_flow.add_accounts(home, "card", [{"name": f"Card {BAD}"}])  # It has no statement, so its name is in a warning.
    home.save("money", {"income": [], "bills": [{"name": f"Bill {BAD}", "amount": 1, "every": "month", "day": 1, "match": "Shop"}]})
    home.save("rules", {"text": [{"match": "Ruled", "category": f"Kind {BAD}"}], "lines": {}})
    keep(home, account, "2031-05-01", "2031-05-31", 1_000, [("2031-05-02", f"Ruled {BAD}", -10), ("2031-05-03", f"Shop {BAD}", -10)])
    keep(home, account, "2031-06-01", "2031-06-30", 5, [])  # An open difference, with the name of the account.
    page = show(home)
    assert [t for t, _ in page.tags].count("script") == 3 and "img" not in [t for t, _ in page.tags]
    assert not any(name.startswith("on") for _, attrs in page.tags for name in attrs)
    seen = "".join(page.text.values())
    for start in ("Bank", "Card", "Bill", "Ruled", "Shop", "Kind"):
        assert f"{start} {BAD}" in seen
    assert "alert(1)" not in page.text["script"]


def test_the_page_asks_no_other_site(demo_once):
    page = Page(Home(demo_once).dashboard.read_text(encoding="utf-8"))
    for tag, attrs in page.tags:
        assert tag not in ("iframe", "object", "embed", "base", "form", "audio", "video")
        if tag == "a" and attrs.get("href") == SOURCE:  # The link to the code loads nothing before a person presses it.
            continue
        for name in ("src", "href", "action", "srcset", "poster", "data"):
            assert (attrs.get(name) or "data:").startswith("data:"), (tag, attrs)
    assert not re.search(r"@import|url\(|fetch\(|XMLHttpRequest|sendBeacon|WebSocket|importScripts|new Image", page.text["style"] + page.text["script"])
    assert set(re.findall(r"https?://[^\s\"'<)]+", page.html)) <= {"http://www.w3.org/2000/svg", SOURCE, SOURCE + "."}


def test_it_opens_on_the_last_month_that_is_over(demo_once):
    page = Page(Home(demo_once).dashboard.read_text(encoding="utf-8"))
    assert months(page) == between("2031-01", "2031-07") and opens_on(page) == ["2031-06"]
    assert [a for t, a in page.tags if a.get("data-month") == "2031-06" and "hidden" in a] == []
    assert "July 2031 is not over yet" in page.text["overview 2031-07"]
    assert "not complete" not in page.text["overview 2031-06"]  # The card statement to 17 July holds the end of June.
    assert "Demo, fake data" in page.text[""]


def test_the_first_month_has_nothing_to_compare_with(demo_once):
    page = Page(Home(demo_once).dashboard.read_text(encoding="utf-8"))
    first, second = page.text["overview 2031-01"] + page.text["cash 2031-01"], page.text["overview 2031-02"]
    assert "since" not in first and "What changed most" not in first and "Biggest change" not in first and "not complete" not in first
    assert "since January 2031" in second and "What changed most" in page.text["cash 2031-02"]
    assert "The line appears after 2 months" in page.text["worth 2031-01"]
    assert "Open difference" not in page.text["analysis 2031-01"]


def test_a_card_that_stops_before_the_month_ends(two):
    keep(two, "everyday", "2031-05-01", "2031-06-30", 1_000, [("2031-06-02", "Shop", -10)])
    keep(two, "card", "2031-05-18", "2031-06-17", 0, [("2031-06-02", "Shop", 10)])
    page = show(two)
    assert "May 2031 is not complete yet|Card: the first full month comes later." in page.text["overview 2031-05"]
    assert "June 2031 is not complete yet|Card: the statements reach 17 Jun 2031." in page.text["overview 2031-06"]


def test_only_1_month(two):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 1_000, [("2031-06-02", "Shop", -10)])
    page = show(two)
    assert months(page) == opens_on(page) == ["2031-06"] and "The systems agree" in page.text["analysis 2031-06"]
    assert "NaN" not in page.html and "None" not in "".join(page.text.values())


def test_a_start_in_the_middle_of_this_month(two):
    """The setup is done on 20 July with a file from 5 July. The user sees July, not "finish the setup"."""
    keep(two, "everyday", "2031-07-05", "2031-07-18", 1_000, [("2031-07-06", "Shop", -10)])
    page = show(two)
    assert months(page) == ["2031-07"] and "No data yet" not in page.html
    assert "July 2031 is not over yet" in page.text["overview 2031-07"] and "Everyday: the first full month comes later." in page.text["overview 2031-07"]


def test_a_start_in_the_middle_of_an_old_month(two):
    keep(two, "everyday", "2031-05-10", "2031-06-30", 1_000, [("2031-05-12", "Shop", -10), ("2031-06-12", "Shop", -10)])
    assert months(show(two)) == ["2031-06"]


@pytest.mark.parametrize("day, expected", [("2031-07-20", ["2031-07"]), ("2031-04-10", ["2031-04", "2031-05", "2031-06"])])
def test_only_typed_values(home, day, expected):
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "property", [{"name": "Home"}])
    setup_flow.type_balance(home, "home", "265000", day)
    page = show(home)
    assert months(page) == expected and "$265,000|" in page.text[f"overview {expected[-1]}"]
    assert "full month comes later" not in page.html
    # The value did not change for 3 months. A chart of a flat line is not an error.
    assert ("<polyline" in page.html) == (len(expected) > 1)


def test_an_old_typed_value_adds_no_empty_months(two):
    setup_flow.add_accounts(two, "property", [{"name": "Home"}])
    setup_flow.type_balance(two, "home", "265000", "2019-04-10")
    keep(two, "everyday", "2031-06-01", "2031-06-30", 1_000, [("2031-06-02", "Shop", -10)])
    assert months(show(two)) == ["2031-06"]


def test_only_debts(home):
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    card, loan = setup_flow.add_accounts(home, "card", [{"name": "Card"}]) + setup_flow.add_accounts(home, "loan", [{"name": "Loan"}])
    for month in ("05", "06"):
        keep(home, card, f"2031-{month}-01", last_day(f"2031-{month}"), 10_000, [(f"2031-{month}-03", "Shop", 2_000), (f"2031-{month}-09", "Payment received", -2_000)])
    keep(home, loan, "2031-05-01", "2031-06-30", 900_000, [("2031-06-05", "Received", -20_000)])
    page = show(home)
    assert "\u2212$8,900|" in page.text["overview 2031-06"] and "What you own" not in page.text["worth 2031-06"]
    assert "Income|$0|" in page.text["cash 2031-06"] and "No income yet" in page.text["overview 2031-06"]


def test_a_closed_account(two):
    keep(two, "everyday", "2031-04-01", "2031-06-30", 1_000, [("2031-06-02", "Shop", -10)])
    keep(two, "card", "2031-04-01", "2031-04-30", 500, [("2031-04-02", "Payment received", -500)])
    two.update_account("card", closed=True)
    page = show(two)
    assert "Card" not in page.text["overview 2031-06"] and "Missing data" not in page.html
    assert "Tracker |$9.90" in page.text["analysis 2031-06"] and "$10|" in page.text["overview 2031-06"] and "The systems agree" in page.text["analysis 2031-06"]


def test_a_month_without_a_statement_is_not_complete(two):
    keep(two, "everyday", "2031-04-01", "2031-04-30", 1_000, [("2031-04-02", "Shop", -10)])
    keep(two, "everyday", "2031-06-01", "2031-06-30", 900, [("2031-06-02", "Shop", -10)])
    page = show(two)
    assert "May 2031 is not complete yet|Everyday: no statement covers" in page.text["overview 2031-05"]
    assert "not complete" not in page.text["overview 2031-06"] + page.text["overview 2031-04"]
    assert "A statement is missing" in page.text["analysis 2031-05"]


def test_an_account_that_waits_for_the_user(two):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 1_000, [("2031-06-02", "Shop", -10)])
    approve(two)
    keep(two, "card", "2031-06-01", "2031-06-30", 700, [])
    runs.run_both(two, "refresh")
    assert "Card: approve the starting balance. Until then, the net worth does not count this account." in dashboard.render(two)
    assert "approve the starting balance" not in show(two).html


def test_more_open_differences_than_the_warning_shows(two):
    for n, month in enumerate(between("2030-11", "2031-06")):
        keep(two, "everyday", f"{month}-01", last_day(month), n * n * 1_000, [])
    page = show(two)
    assert "7 open differences between the systems" in page.html and "The tab Analysis shows 2 more, in their months." in page.html


def test_a_page_from_the_demo_folder_always_says_demo(demo_once, tmp_path):
    copy = tmp_path / "copy"
    shutil.copytree(demo_once, copy)
    assert "Demo, fake data" in dashboard.render(Home(copy))  # `sidon refresh` in the demo folder.


def test_before_the_setup(home):
    page = Page(dashboard.render(home))
    assert "Finish the setup" in page.html and months(page) == []


def test_the_axis_of_a_chart():
    for low, high in ((0, 0), (26_500_000, 26_500_000), (-5, 3), (-87_367_726_00, -87_000_000_00), (0, 9_999_999_999), (120_000_000, 120_000_100)):
        ticks = dashboard._ticks(low, high, "USD")
        assert 2 <= len(ticks) <= 7 and ticks[0] <= low and ticks[-1] >= high
        assert all(len(dashboard._short(t, "USD")) <= 6 for t in ticks)


def test_the_axis_leaves_no_large_empty_part():
    """With steps of 5,000, the bars of 5,200 used only half of the chart."""
    for low, high in ((0, 520_000), (-150_000, 430_000), (0, 1_010_000), (0, 2_100_000), (-90_000, 2_600_000)):
        ticks = dashboard._ticks(low, high, "USD")
        assert (high - low) / (ticks[-1] - ticks[0]) > 0.6, (low, high, ticks)


def test_a_long_message_opens_and_a_short_one_stands_there():
    short = dashboard._note("warn", "Missing data", ["Card: the statements reach 17 Jun 2031."])
    assert short.startswith("<div") and "points" not in short
    for items in (["One.", "Two.", "Three."], ["A long sentence. " * 12]):
        note = Page(dashboard._note("warn", "Missing data", items, "<p>The end.</p>"))
        assert note.html.startswith("<details") and all(i in note.html for i in items) and ('3<span class="lbl"> points' in note.html) == (len(items) == 3)
    assert "points" not in dashboard._note("warn", "2 closed months changed", ["One.", "Two."])  # The title has the number.


def test_a_sign_stays_beside_its_amount():
    for text in ("\u2212$20.00", "+$1,204.50", "\u2212MXN 500", "+\u20ac7"):
        assert f'less, <span class="num">{text}</span>.' in dashboard._words(f"It is less, {text}.")
    for text in ("Shop A+ 24", "A < B & C", "10 + 2"):
        assert "num" not in dashboard._words(text)
    assert dashboard._words("<b>") == "&lt;b&gt;"


def test_a_long_list_of_unclear_lines_shows_5(two):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 900_000, [(f"2031-06-{n:02d}", f"Demo Thing {'ABCDEFGHIJKL'[n]}", -100 * n) for n in range(1, 10)])
    text = show(two).html.split("Sidon is not sure about these")[1].split("Tell your assistant what they are")[0]
    first, rest = text.split('<details class="rest">')
    assert first.count('class="row"') == 5 and rest.count('class="row"') == 4 and "4 more" in rest
    assert "Demo Thing J" in first and "9 Jun 2031" in first  # The largest amount stands first.


def test_2_bills_with_the_same_name_show_their_day(two):
    lines = [(f"{month}-{day}", "Example Mobile", -amount) for month in between("2031-01", "2031-06") for day, amount in (("04", 3_000), ("19", 5_500))]
    keep(two, "everyday", "2031-01-01", "2031-06-30", 900_000, lines)
    text = show(two).text["spending 2031-06"]
    assert "Example Mobile |around day 4|" in text and "Example Mobile |around day 19|" in text


# A real browser. It measures each element, in 3 sizes and 2 color modes.

LOOK = """
const { chromium } = require('playwright');
(async () => {
  const out = [], browser = await chromium.launch();
  await Promise.all(process.argv.slice(1).map(async page => { for (const [size, width, height] of [['phone', 320, 568], ['tablet', 800, 1100], ['desktop', 1280, 900]]) for (const mode of ['light', 'dark']) {
    const p = await browser.newPage({ viewport: { width, height }, colorScheme: mode });
    const say = x => out.push([page.split('/').at(-2), size, mode, x].join(' '));
    p.on('console', m => say('console ' + m.text())); p.on('pageerror', e => say('error ' + e)); p.on('dialog', d => { say('dialog'); d.dismiss(); });
    p.on('request', r => { if (!/^(file|data):/.test(r.url())) say('request ' + r.url()); });
    await p.goto('file://' + page);
    // The year has the same tabs. It does not need another look in the other colors.
    for (const period of mode === 'dark' && await p.$('[data-pick-mode=year]') ? ['year', 'month'] : ['month']) {
    if (await p.$('[data-pick-mode]')) await p.click(`[data-pick-mode=${period}]`);
    for (const tab of await p.$$eval('[data-pick-tab]', x => x.map(b => b.dataset.pickTab))) {
      // The bar of a phone has no Analysis. The Overview opens it.
      if (await p.isVisible(`[data-pick-tab=${tab}]`)) await p.click(`[data-pick-tab=${tab}]`); else { await p.click('[data-pick-tab=overview]'); await p.click('[data-tab=overview] [data-month]:not([hidden]) .all'); }
      for (const lens of [null, ...await p.$$eval('[data-month]:not([hidden]) [data-pick-lens]', x => x.filter(b => b.getClientRects().length).map(b => b.dataset.pickLens).reverse())]) {
      if (lens) await p.locator(`[data-pick-lens=${lens}]:visible`).click();
      (await p.evaluate(() => {
        const bad = [], wide = document.documentElement.clientWidth;
        if (document.documentElement.scrollWidth > wide) bad.push('the page scrolls sideways');
        document.querySelectorAll('[data-month]:not([hidden]) details, details.note').forEach(d => { d.open = true; });
        document.querySelectorAll('main *').forEach(e => {
          if (e.closest('.months') || !e.getClientRects().length) return;
          const r = e.getBoundingClientRect(), box = e.closest('.tile') || e.closest('.card, .note'), b = box ? box.getBoundingClientRect() : { left: 0, right: wide };
          if (r.width && (r.left < b.left - 1 || r.right > b.right + 1)) bad.push('out of its box: ' + e.tagName + ' ' + e.textContent.slice(0, 30));
          if (e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX !== 'visible') bad.push('cut off: ' + e.textContent.slice(0, 30));
        });
        document.querySelectorAll('[data-month]:not([hidden]) .row, [data-month]:not([hidden]) .cat, [data-month]:not([hidden]) .bd, [data-month]:not([hidden]) .items li:not(:has(> .shop)), [data-month]:not([hidden]) .shop summary, [data-month]:not([hidden]) .move:not(.names, .long), [data-month]:not([hidden]) .ask').forEach(e => {
          if (!e.getClientRects().length) return;
          const parts = [...e.children].filter(c => !c.matches('.cover')).map(c => c.getBoundingClientRect());
          if (parts.length < 2 || parts.some((a, i) => i && parts[i - 1].right > a.left + 1)) bad.push('2 texts overlap: ' + e.textContent.slice(0, 30));
        });
        return bad;
      })).slice(0, 5).forEach(x => say(period + ' ' + tab + ' ' + x));
      }
    }
    }
    const picks = await p.$$('[data-pick-month]');
    await picks[0].click();
    if (await p.$$eval('[data-tab]:not([hidden]) > [data-month]:not([hidden])', x => x.length) !== 1) say('a click on a month shows more than 1 month');
    await p.click('[data-pick-tab=cash]');
    await p.hover('[data-tab=cash] [data-month]:not([hidden]) .hit');
    if (!(await p.textContent('#tip')).includes('Income')) say('no tip');
    await p.close();
  } }));
  await browser.close();
  console.log(JSON.stringify(out));
})();
"""


def hard_case(home, currency):
    """Long names, 7-digit amounts, a negative net worth, 30 months."""
    unit = 1 if currency == "JPY" else 100
    home.create()
    home.save("settings", home.settings | {"currency": currency, "time_zone": "UTC"})
    long = [{"name": "Example Harbor Bank everyday account of the household, joint and several"}, {"name": "Unbreakable" * 6}]
    ids = setup_flow.add_accounts(home, "bank", long) + setup_flow.add_accounts(home, "card", [{"name": f"Card {BAD}"}])
    ids += setup_flow.add_accounts(home, "mortgage", [{"name": "Demo Fable Home Loans"}])
    home.save("money", {"income": [], "bills": [{"name": f"Bill of the storage room {BAD}", "amount": 1_234_567 * unit, "every": "month", "day": 3, "match": "never there"}]})
    home.save("rules", {"text": [{"match": "Salary", "category": "Income"}, {"match": "number 5", "category": "Fees and interest"}], "lines": {}})
    dice, owed = random.Random(5), dict(zip(ids, (v * unit for v in (1_234_567, 7_654_321, 2_345_678, 98_765_432)), strict=True))
    for month in between("2029-01", "2031-06"):
        for i in ids:
            lines = [(f"{month}-{d:02d}", f"Demo {'Superlongname' * (d % 4)} number {d} {BAD}", dice.randrange(-900_000, 900_000) * unit) for d in range(2, 7)]
            keep(home, i, f"{month}-01", last_day(month), owed[i], [(f"{month}-01", "Salary", 1_500_000 * unit), *lines] if i == ids[0] else lines)
            owed[i] += sum(x[2] for x in lines) + (1_500_000 * unit if i == ids[0] else 0)
    fund, coins = setup_flow.add_accounts(home, "investment", [{"name": f"Fund {BAD}"}]) + setup_flow.add_accounts(home, "crypto", [{"name": "Coins " * 9, "source": "manual"}])
    worth = 8_765_432 * unit
    for month in between("2029-01", "2031-06"):
        parts = [(f"Holding {n} {'Superlongname' * (n % 4)} {BAD}", worth // 12) for n in range(12)]
        keep(home, fund, f"{month}-01", last_day(month), worth, [(f"{month}-05", "Withdrawal", -90_000 * unit, "", "transfer")], closing=worth - 50_000 * unit, holdings=parts)
        worth -= 50_000 * unit
        setup_flow.type_balance(home, coins, 1_234_567, last_day(month))
    keep(home, ids[0], "2031-07-03", "2031-07-09", 5, [(f"2031-07-0{d}", "Demo", -5) for d in range(3, 9)])  # A gap and a break.
    show(home)


def test_the_page_fits_on_each_screen(tmp_path, demo_once, two):
    ready = shutil.which("node") and subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode == 0
    if not ready:
        pytest.skip("this computer has no browser for tests")
    pages = [Home(demo_once).dashboard, two.dashboard]
    for currency in ("JPY", "CHF"):
        hard_case(home := Home(tmp_path / currency), currency)
        pages.append(home.dashboard)
    keep(two, "everyday", "2031-05-01", "2031-06-30", 1_000, [("2031-06-02", "Shop", -10)])
    show(two)
    done = subprocess.run(["node", "-e", LOOK, *map(str, pages)], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == []
