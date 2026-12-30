# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The whole year. Every name and number is invented."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections import defaultdict

import pytest
from conftest import approve, keep, systems
from openpyxl import load_workbook

from sidon import dashboard, workbook, year
from sidon.cli import main
from sidon.months import between, last_day


@pytest.fixture
def look(two):
    """The page of a user with a salary, food and a trip, from this month to that one."""

    def go(first, last, today, monkeypatch, salary=300_000, food=40_000, trips=()):
        monkeypatch.setenv("SIDON_TODAY", today)
        balance = 1_000_000
        for n, m in enumerate(between(first, last)):
            lines = [(f"{m}-01", "Demo Salary", salary + (50_000 if m[:4] > first[:4] else 0)), (f"{m}-09", "Example Foods", -(food + 100 * n))]
            lines += [(f"{m}-20", "Specimen Rail Travel", -v) for t, v in trips if t == m]
            keep(two, "everyday", f"{m}-01", last_day(m), balance, lines)
            balance += sum(x[2] for x in lines)
        two.save("money", {"income": [], "bills": []})
        two.save("rules", {"text": [{"match": "Demo Salary", "category": "Income"}, {"match": "Example Foods", "category": "Groceries"}, {"match": "Specimen Rail", "category": "Travel"}], "lines": {}})
        approve(two)
        two.save("accounts", [a for a in two.load("accounts") if a["id"] == "everyday"])
        systems(two)
        return dashboard.Page(two)

    return go


def test_the_year_has_only_months_that_are_over(look, monkeypatch):
    page = look("2030-07", "2031-06", "2031-06-20", monkeypatch)
    assert year.years(page) == ["2030", "2031"]
    assert year.months(page, "2031") == between("2031-01", "2031-05") and year.months(page, "2030") == between("2030-07", "2030-12")
    assert year.when(page, "2031") == "January to May, 5 months" and year.when(page, "2030") == "July to December, 6 months"


def test_a_year_with_1_month_that_is_over_has_no_page(look, monkeypatch):
    page = look("2031-01", "2031-02", "2031-02-20", monkeypatch)
    assert year.years(page) == [] and 'data-pick-year="' not in dashboard.render(page.home) and 'class="mode"' not in dashboard.render(page.home)


def test_the_same_months_of_the_year_before(look, monkeypatch):
    page = look("2030-01", "2031-06", "2031-06-20", monkeypatch, trips=[("2031-03", 90_000), ("2030-11", 70_000)])
    # The trip of November 2030 is not in the 5 months that both years have.
    n = year.readable(page, "2031")
    assert n["same_months_a_year_before"] == {"income": "$15,000.00", "spending": "$2,010.00", "categories": {"Groceries": "$2,010.00"}}
    assert (n["income"], n["spending"], n["kept"]) == ("$17,500.00", "$2,970.00", "$14,530.00")
    seen = year._overview(page, "2031")
    assert "Compared with January to May 2030" in seen and "+$2,500.00" in seen and "+$960.00" in seen and "+$900.00" in seen
    assert "same_months_a_year_before" not in year.readable(page, "2030") and "Compared with" not in year._overview(page, "2030")
    assert {f["title"] for f in n["facts"]} >= {"You kept 83% of your income", "Travel grew most: $900.00 more", "March 2031 was the month with the most spending"}


def test_the_year_is_the_sum_of_the_months_in_both_systems(look, monkeypatch):
    page = look("2030-04", "2031-06", "2031-07-05", monkeypatch, trips=[("2031-02", 12_345), ("2030-12", 1)])
    for y in ("2030", "2031"):
        shown = year.months(page, y)
        income, spending = year.add_up(page, shown)
        ledger = defaultdict(int)
        for m in shown:
            row = page.ledger["months"][m]
            ledger["income"] += row["income"]
            for c, v in row["spending"].items():
                ledger[c] += v
        assert ledger == {"income": income, **spending}
        assert page.worth(shown[-1]) - (page.worth(year.start(page, shown)) or 0) == sum(
            page.flow(m)[0] - sum(page.flow(m)[1].values()) for m in shown if m > year.start(page, shown))  # fmt: skip


def test_the_reasons_of_the_year_add_up(look, monkeypatch):
    page = look("2030-10", "2031-06", "2031-07-05", monkeypatch)
    shown = year.months(page, "2031")
    assert year.start(page, shown) == "2030-12" and year.start(page, year.months(page, "2030")) == "2030-10"
    seen = year._worth(page, "2031")
    change = page.worth("2031-06") - page.worth("2030-12")
    assert "Why your net worth changed in 2031" in seen and f"From {page.m(page.worth('2030-12'))} to {page.m(page.worth('2031-06'))}" in seen and page.m(change, True) in seen
    page.tracker["changes"].pop("2031-03")  # 1 month without an answer: no sum, because it would be false.
    assert "Why your net worth changed" not in year._worth(page, "2031")


def test_the_largest_purchases_and_the_shops(look, monkeypatch):
    page = look("2031-01", "2031-06", "2031-07-05", monkeypatch, trips=[("2031-04", 99_000)])
    bought = year.purchases(page, year.months(page, "2031"))
    assert (page.shop(bought[0]), bought[0]["flow"], bought[0]["date"]) == ("Specimen Rail Travel", -99_000, "2031-04-20")
    seen = year._spending(page, "2031")
    assert "Travel, 20 Apr 2031" in seen and "6 times" in seen and f"{page.m(40_250)} each month" in seen and f"The highest month: April 2031</span>{page.m(99_000)}" in seen


def test_claude_can_read_a_year(look, monkeypatch, capsys):
    page = look("2031-01", "2031-06", "2031-07-05", monkeypatch)
    monkeypatch.setattr("sidon.cli.Home", lambda *a, **k: page.home)
    capsys.readouterr()
    assert main(["analysis", "2031"]) == 0
    n = json.loads(capsys.readouterr().out)
    assert n["year"] == "2031" and n["months"] == "2031-01 to 2031-06" and n["income"] == "$18,000.00"
    assert main(["analysis", "2029"]) != 0 and main(["analysis", "2031", "--notes", "[]"]) != 0


def test_the_years_in_the_workbook(look, monkeypatch):
    page = look("2030-01", "2031-06", "2031-06-20", monkeypatch)
    rows = [r for r in load_workbook(workbook.write(page.home))["Years"].iter_rows(values_only=True)]
    assert rows[0] == ("Year", "Months", "What", "Amount", "Average month", "Same months a year before")
    mine = {r[2]: r[3:] for r in rows if r[0] == "2031"}
    assert mine["Income"] == (17_500, 3_500, 15_000) and mine["Kept"][0] == mine["Income"][0] - mine["Spending"][0]
    assert mine["Net worth in May 2031"][0] - mine["Net worth in December 2030"][0] == pytest.approx(mine["Kept"][0])


def test_the_page_has_a_button_for_the_year(look, monkeypatch):
    page = look("2030-07", "2031-06", "2031-07-05", monkeypatch)
    seen = dashboard.render(page.home)
    assert seen.count('data-month="2031"') == seen.count('data-pick-tab="') == 4 and 'data-pick-year="2031" data-name="2031" data-when="January to June, 6 months"' in seen
    # The first button of each year says the year, and the sidebar has a heading for it.
    assert "Jul <span class=\"yr\">\u201930</span>" in seen and "Jan <span class=\"yr\">\u201931</span>" in seen and seen.count('class="yr"') == 2
    assert seen.index('data-pick-month="2030-12"') < seen.index('<span class="head" aria-hidden="true">2030</span>') < seen.index('data-pick-month="2031-01"')


USE = """
const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch(), out = {}, p = await browser.newPage({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  await p.goto('file://' + process.argv[1]);
  await p.waitForSelector('.opening', { state: 'detached' });
  const now = async () => [await p.textContent('#title'), await p.textContent('#when'), await p.$$eval('[data-tab]:not([hidden]) > [data-month]:not([hidden])', x => x.map(e => e.dataset.month).join())];
  const swipe = (x, y, by, at = 'main') => p.evaluate(([x, y, by, at]) => {
    const target = document.querySelector(at), touch = d => [new Touch({ identifier: 1, target, clientX: x + d, clientY: y })];
    target.dispatchEvent(new TouchEvent('touchstart', { bubbles: true, touches: touch(0) }));
    target.dispatchEvent(new TouchEvent('touchmove', { bubbles: true, touches: touch(by) })); target.dispatchEvent(new TouchEvent('touchend', { bubbles: true, touches: [] }));
  }, [x, y, by, at]);
  out.start = await now();
  await p.tap('[data-pick-mode=year]'); out.year = await now(); out.hidden = await p.locator('[data-pick-month="2031-06"]').isVisible();
  out.label = await p.getAttribute('[data-step="-1"]', 'aria-label');
  await p.tap('[data-step="-1"]'); out.before = await now(); out.off = await p.isDisabled('[data-step="-1"]');
  await p.tap('[data-pick-mode=month]'); out.back = await now();
  await p.keyboard.press('ArrowRight'); out.key = await now();
  await swipe(300, 500, -120); out.swipe = await now();
  await swipe(300, 500, -120, '.period'); await swipe(300, 500, 120, '[data-month]:not([hidden]) .chart'); await swipe(5, 500, 120); await swipe(300, 500, -30); out.same = await now();
  await swipe(100, 500, 120); out.right = await now();
  await browser.close();
  console.log(JSON.stringify(out));
})();
"""


def test_the_switch_between_months_and_years(look, monkeypatch, tmp_path):
    if not shutil.which("node") or subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode:
        pytest.skip("this computer has no browser for tests")
    page = look("2030-07", "2031-06", "2031-07-05", monkeypatch)
    done = subprocess.run(["node", "-e", USE, str(dashboard.write(page.home))], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["start"] == ["June 2031", "Updated 5 Jul 2031", "2031-06"]
    assert out["year"] == ["2031", "January to June, 6 months", "2031"] and out["hidden"] is False and out["label"] == "The year before"
    assert out["before"] == ["2030", "July to December, 6 months", "2030"] and out["off"] is True
    assert out["back"] == ["December 2030", "Updated 5 Jul 2031", "2030-12"]  # The last month of the year that was open.
    assert out["key"][0] == "January 2031" and out["swipe"][0] == out["same"][0] == "February 2031" and out["right"][0] == "January 2031"
