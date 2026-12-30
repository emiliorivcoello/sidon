# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The Overview: 4 short answers, the way from each card to its tab, and nothing empty for a user who has less."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest
from conftest import approve, keep, systems

from sidon import analysis, compare, dashboard, money, setup_flow, year
from sidon.home import Home, read_json, write_json
from sidon.months import between, last_day


def words(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def cards(html: str) -> list[str]:
    return re.findall(r"<h3>([^<]*)</h3>", html)


def page_of(home: Home) -> dashboard.Page:
    approve(home)
    systems(home)
    return dashboard.Page(home)


def months_of(home: Home, count: int = 6, food: int = 40_000) -> None:
    """1 purchase each month, on a day that changes. So it does not look like a bill."""
    have = 1_000_000
    for n, m in enumerate(between("2031-01", f"2031-{count:02d}")):
        keep(home, "everyday", f"{m}-01", last_day(m), have, [(f"{m}-01", "Salary", 300_000), (f"{m}-{(8, 21, 3, 27, 5, 16)[n]:02d}", "Example Foods", -food)])
        have += 300_000 - food
    home.save("rules", {"text": [{"match": "Salary", "category": "Income"}, {"match": "Example Foods", "category": "Groceries"}], "lines": {}})
    home.update_account("card", closed=True)


@pytest.mark.parametrize(("units", "currency", "sign", "text"), [
    (18_503_852, "USD", False, "$185,039"), (-3_396, "USD", True, "\u2212$34"), (3_350, "USD", True, "+$34"), (49, "USD", True, "$0"), (-49, "USD", True, "$0"),
    (14_800, "JPY", True, "+\u00a514,800"), (1_234_567, "KWD", False, "KWD 1,235"), (99_950, "USD", False, "$1,000"),
])  # fmt: skip
def test_a_whole_amount(units, currency, sign, text):
    assert money.whole(units, currency, sign) == text


def test_the_demo_has_4_cards_and_each_other_card_has_a_place(demo_once):
    page = dashboard.Page(Home(demo_once))
    assert cards(dashboard._overview(page, "2031-06")) == ["Net worth", "This month", "Needs attention", "What is ahead"]
    assert cards(year._overview(page, "2031")) == ["Net worth", "This year", "Needs attention", "Month by month"]
    assert cards(dashboard._cash(page, "2031-06")) == ["Kept in June 2031", "Income and spending by month", "Forecast of your spending in July 2031",
                                                       "Was the forecast for June 2031 right?", "What changed most in spending"]  # fmt: skip
    assert "Regular bills" in cards(dashboard._spending(page, "2031-06")) and "Your way to zero" in cards(dashboard._worth(page, "2031-06"))
    assert "Last run" in cards(dashboard._analysis(page, "2031-06"))
    # The future of an older month is over.
    assert cards(dashboard._overview(page, "2031-03")) == ["Net worth", "This month", "Needs attention"]


def test_the_parts_are_the_net_worth(demo_once):
    page = dashboard.Page(Home(demo_once))
    row, total = page.tracker["balances"]["2031-06"], 0
    seen = words(dashboard._worth_short(page, "2031-06", "2031-05", page.months))
    for label, kinds in dashboard.SIDES:
        part = sum(v["amount"] for i, v in row.items() if page.accounts[i]["kind"] in kinds) * (-1 if label == "Debt" else 1)
        total += part
        assert f"{label} {money.whole(part, 'USD')}" in seen
    assert total == page.worth("2031-06")


def test_money_from_a_closed_account_is_no_change(two):
    [old] = setup_flow.add_accounts(two, "bank", [{"name": "Old Demo Bank"}])
    keep(two, old, "2031-05-01", "2031-05-31", 40_000, [("2031-05-20", "Transfer", -40_000)])
    keep(two, "everyday", "2031-05-01", "2031-05-31", 100_000, [("2031-05-20", "Transfer", 40_000)])
    keep(two, "everyday", "2031-06-01", "2031-06-30", 140_000, [])
    two.update_account(old, closed="2031-05-20")
    page = page_of(two)
    for month, since in (("2031-05", "2031-04"), ("2031-06", "2031-05")):
        assert "Cash $1,400 $0" in words(dashboard._worth_short(page, month, since, page.months))


def test_a_user_with_1_bank_account_sees_no_empty_card(two):
    months_of(two)
    page = page_of(two)
    seen = dashboard._overview(page, "2031-06")
    assert not [t for t in ("Investments", "Property", "Debt", "reaches zero", "loan payments") if t in words(seen)]
    assert dashboard._zero(page, "2031-06") == "" and "data-pick-lens" not in dashboard._spending(page, "2031-06")
    assert "Cash on hand covers" in seen and "Nothing needs you in June 2031." in seen


def test_the_first_month(two):
    months_of(two, 1)
    page = page_of(two)
    seen = words(dashboard._overview(page, "2031-01"))
    assert "Biggest change" not in seen and "since" not in seen and "Cash $12,600" in seen and "Cash on hand covers" in seen
    assert "What changed most" not in dashboard._cash(page, "2031-01")


def test_the_month_that_is_not_over_says_so(two):
    months_of(two)
    keep(two, "everyday", "2031-07-01", "2031-07-10", 2_560_000, [("2031-07-08", "Example Foods", -5_000)])
    seen = words(dashboard._overview(page_of(two), "2031-07"))
    assert "The advice comes when the month is over." in seen and "No income yet" in seen and "Biggest change" not in seen


def test_more_spending_than_income(two):
    months_of(two, food=350_000)
    seen = words(dashboard._overview(page_of(two), "2031-06"))
    assert "\u2212$500 You spent more than your income" in seen and "of your income This" not in seen and "You kept" not in seen


def test_the_change_against_the_month_before_and_the_usual_month(two):
    have = 1_000_000
    for m, food in zip(between("2031-03", "2031-06"), (10_000, 20_000, 60_000, 50_000), strict=True):
        keep(two, "everyday", f"{m}-01", last_day(m), have, [(f"{m}-08", "Example Foods", -food)])
        have -= food
    two.save("rules", {"text": [{"match": "Example Foods", "category": "Groceries"}], "lines": {}})
    two.update_account("card", closed=True)
    page = page_of(two)
    assert "than May than usual Groceries \u2212$100 +$200" in words(dashboard._moves(page, "2031-06"))
    assert "Biggest change: Groceries , $200 above its 3-month average" in words(dashboard._overview(page, "2031-06"))
    assert "than usual" not in dashboard._moves(page, "2031-04")  # 1 month before it is not an average.


def test_an_open_error_and_missing_data_come_first(tmp_path, demo_once):
    shutil.copytree(demo_once, tmp_path / "copy")
    home = Home(tmp_path / "copy")
    assert "between the systems" not in dashboard._overview(dashboard.Page(home), "2031-06")
    records = read_json(home.data / "statements.json")
    cards_of = sorted((k for k, r in records.items() if r["account"] == "juniper-card"), key=lambda k: records[k]["end"])
    write_json(home.data / "statements.json", {k: r for k, r in records.items() if k != cards_of[-3]})
    systems(home)
    page = dashboard.Page(home)
    points = dashboard._points(page, "2031-06")
    assert points[0][2].startswith("Data is missing") and points[0][4] == "accounts" and "Juniper card" in points[0][3]
    book = read_json(home.data / "books.json")
    book["months"]["2031-06"]["income"] += 5_000
    write_json(home.data / "books.json", book)
    compare.run(home)
    points = dashboard._points(dashboard.Page(home), "2031-06")
    assert [p[0] for p in points[:2]] == ["error", "watch"] and points[0][4] == "systems" and points[1][2].startswith("Data is missing")
    assert dashboard._overview(dashboard.Page(home), "2031-06").count('class="ask ') == dashboard.POINTS


def loan(home: Home, name: str, owed: int, **details: object) -> None:
    [i] = setup_flow.add_accounts(home, "loan", [{"name": name}])
    keep(home, i, "2031-06-01", "2031-06-30", owed, [])
    home.update_account(i, details=details)


def test_the_way_to_zero(two):
    months_of(two)
    loan(two, "Demo Loan", 120_000, rate="12", payment=61_000)
    page = page_of(two)
    # June 1,200.00 and 1%: 12.00 of interest, then 602.00 and 6.02 of it. 608.02 is less than the payment.
    [found] = analysis.loans(page, "2031-06")
    assert (found["ends"], found["interest_left"]) == ("2031-08", 1_200 + 602)
    seen = words(dashboard._zero(page, "2031-06"))
    assert "Aug 2031 Demo Loan reaches zero" in seen and "Still owed $1,200 Interest $18 Together $1,218" in seen
    assert "Of the next $610 , about $598 lowers the debt and $12 is interest" in seen and "12% interest, as you typed it" in seen
    assert "Demo Loan reaches zero At today\u2019s payments Aug 2031" in words(dashboard._overview(page, "2031-06"))


def test_loans_without_an_end(two):
    months_of(two)
    loan(two, "Demo Loan", 120_000, rate="12", payment=61_000)
    loan(two, "Stuck Loan", 120_000, rate="12", payment=1_000)
    loan(two, "New Loan", 50_000)
    page = page_of(two)
    seen = words(dashboard._zero(page, "2031-06"))
    assert "Aug 2031 Demo Loan reaches zero" in seen
    assert "Still owed $1,200" in seen and "count only the loans with an end" in seen
    assert "Never" in seen and "Tell your assistant the interest rate and the payment" in seen
    assert "Stuck Loan does not go down" in words(dashboard._overview(page, "2031-06"))


@pytest.mark.parametrize(("text", "currency", "short"), [
    ("It takes about $45.50 each month at 4.25%.", "USD", "It takes about $46 each month at 4.25%."), ("$1,999.99 on 3.10.2031", "USD", "$2,000 on 3.10.2031"), ("\u00a514,800 now", "JPY", "\u00a514,800 now"),
    ("$0.40 more for Demo 10.50, \u2212$2.50", "USD", "$0.40 more for Demo 10.50, \u2212$3"), ("KWD 1,234.567 and 6.125%", "KWD", "KWD 1,235 and 6.125%"),
])  # fmt: skip
def test_a_point_has_no_cents(text, currency, short):
    assert dashboard._no_cents(text, currency) == short


USE = """
const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch(), out = {}, open = async p => { await p.goto('file://' + process.argv[1]); };
  const now = p => p.evaluate(() => [document.querySelector('[data-tab]:not([hidden])').dataset.tab, document.querySelector('nav [aria-pressed=true]').dataset.pickTab]);
  let p = await browser.newPage({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' });
  await open(p);
  out.long = await p.evaluate(() => document.documentElement.scrollHeight);
  out.bar = await p.$$eval('[data-pick-tab]', x => x.filter(b => b.getClientRects().length).map(b => b.dataset.pickTab));
  const card = async n => { await p.click('[data-pick-tab=overview]'); await p.locator('[data-tab=overview] .cover:visible').nth(n).click(); return now(p); };
  out.cards = [await card(0), await card(1), await card(2), await card(3)];
  await p.click('[data-pick-tab=overview]'); await p.locator('[data-tab=overview] .all:visible').click(); out.advice = await now(p);
  await p.click('.back'); out.back = await now(p);
  await p.locator('.cover:visible').first().focus(); await p.keyboard.press('Enter'); out.key = await now(p);
  // The switch stays when the month changes.
  await p.click('[data-pick-tab=spending]'); await p.locator('[data-pick-lens=bills]:visible').click(); await p.click('[data-step="-1"]');
  out.lens = await p.$$eval('[data-lens]', x => x.filter(e => e.getClientRects().length).map(e => e.dataset.lens));
  // Hidden amounts keep no color that says if the money grew.
  const colors = () => p.evaluate(() => { const c = ['--good', '--bad'].map(v => { const i = document.createElement('i'); i.style.color = `var(${v})`; document.body.append(i); const s = getComputedStyle(i).color; i.remove(); return s; });
    return [...document.querySelectorAll('main .good, main .bad')].filter(e => c.includes(getComputedStyle(e).color)).length; });
  out.colors = [await colors()]; await p.click('#eye'); out.colors.push(await colors()); await p.click('#eye');
  // The menu of a computer has the Analysis. If the window gets small, the Overview is marked.
  await p.setViewportSize({ width: 1280, height: 900 }); await p.click('[data-pick-tab=analysis]'); out.wide = await now(p); out.no_back = await p.isVisible('.back');
  await p.setViewportSize({ width: 390, height: 844 }); await p.waitForTimeout(100); out.small = await now(p);
  p = await (await browser.newContext({ javaScriptEnabled: false, viewport: { width: 390, height: 844 } })).newPage(); await open(p);
  out.plain = [await p.locator('[data-lens]:visible').count(), await p.locator('.cover:visible, .all:visible, .lens:visible').count(), await p.locator('section:visible').count()];
  await browser.close(); console.log(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""


def test_each_card_opens_its_tab(demo_once):
    if not shutil.which("node") or subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode:
        pytest.skip("this computer has no browser for tests")
    done = subprocess.run(["node", "-e", USE, str(Home(demo_once).dashboard)], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["long"] <= 1_900 and out["bar"] == ["overview", "cash", "spending", "worth", "portfolio"]
    assert out["cards"] == [["worth", "worth"], ["cash", "cash"], ["cash", "cash"], ["worth", "worth"]]  # The last one is the row of the loans.
    assert out["advice"] == ["analysis", "overview"] and out["back"] == ["overview", "overview"] and out["key"] == ["worth", "worth"]
    assert out["lens"] == ["bills"] and out["wide"] == ["analysis", "analysis"] and out["no_back"] is False and out["small"] == ["analysis", "overview"]
    assert out["colors"][0] > 20 and out["colors"][1] == 0
    assert out["plain"] == [2, 0, 6]
