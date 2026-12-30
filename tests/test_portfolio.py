# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Investments: new money is not growth, and both systems must find the same growth."""

from __future__ import annotations

import pytest
from conftest import TODAY, add_reader, approve, keep, systems

from sidon import dashboard, demo, intake, setup_flow
from sidon.home import read_json, write_json
from sidon.readers import auto
from sidon.readers.base import ReadError


@pytest.fixture
def fund(two):
    setup_flow.add_accounts(two, "investment", [{"name": "Fund"}])
    return two


def may_and_june(home, moves=((), ()), ends=(1_100, 1_300)):
    keep(home, "fund", "2031-05-01", "2031-05-31", 1_000, list(moves[0]), closing=ends[0])
    keep(home, "fund", "2031-06-01", "2031-06-30", ends[0], list(moves[1]), closing=ends[1])
    approve(home)
    return systems(home)


def test_new_money_is_not_growth(fund):
    """The value goes from 1,000 to 1,300. 150 of it is new money, so only 150 is growth."""
    got = may_and_june(fund, ((), [("2031-06-10", "Contribution", 200, "", "transfer"), ("2031-06-20", "Withdrawal", -50, "", "transfer")]))
    assert got.tracker["portfolio"]["2031-05"]["fund"] == {"value": 1_100, "put_in": 1_000, "growth": 100}
    assert got.tracker["portfolio"]["2031-06"]["fund"] == {"value": 1_300, "put_in": 1_150, "growth": 150}
    assert got.books["growth"]["fund"] == {"2031-04": 0, "2031-05": 100, "2031-06": 150}
    assert got.compared["items"] == []


def test_a_dividend_that_stays_in_the_account_counts_1_time(fund):
    got = may_and_june(fund, ((), [("2031-06-10", "Dividend", 40), ("2031-06-11", "Purchase of shares", -40)]))
    assert got.tracker["portfolio"]["2031-06"]["fund"]["growth"] == got.books["growth"]["fund"]["2031-06"] == 300
    assert got.tracker["months"] == {} and got.compared["items"] == []


def test_money_from_the_own_bank_account(fund):
    keep(fund, "everyday", "2031-06-01", "2031-06-30", 5_000, [("2031-06-09", "Transfer to Fund", -200)])
    got = may_and_june(fund, ((), [("2031-06-10", "Contribution", 200, "", "transfer")]))
    assert got.tracker["portfolio"]["2031-06"]["fund"]["put_in"] == 1_200 and got.tracker["months"] == {}
    assert not [x for x in got.tracker["lines"].values() if x["flags"]]


def test_the_first_month_has_its_growth(fund):
    """The value on the last day of the month before is on the first statement, so nothing is missing."""
    may_and_june(fund, ([("2031-05-10", "Contribution", 60, "", "transfer")], ()))
    page = dashboard.Page(fund)
    first, second = page.portfolio("2031-05"), page.portfolio("2031-06")
    assert (first["growth_this_month"], first["put_in_this_month"]) == (40, 60)
    assert (second["growth_this_month"], second["put_in_this_month"]) == (200, 0)


def test_a_typed_value_says_nothing_about_growth(home):
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "crypto", [{"name": "Coins", "source": "manual"}])
    setup_flow.type_balance(home, "coins", "10", "2031-05-31")
    setup_flow.type_balance(home, "coins", "14", "2031-06-30")
    approve(home)
    got = systems(home)
    assert got.tracker["portfolio"]["2031-06"]["coins"] == {"value": 1_400, "put_in": None, "growth": None}
    page = dashboard.render(home)
    assert "You type this value, so Sidon does not know how much of it is growth. Tell your assistant which transfers go there." in page and "Money put in" not in page


def test_a_house_is_not_a_portfolio(two):
    setup_flow.add_accounts(two, "property", [{"name": "Home"}])
    setup_flow.type_balance(two, "home", "265000", "2031-06-30")
    approve(two)
    assert systems(two).tracker["portfolio"] == {}
    assert 'data-pick-tab="portfolio"' not in dashboard.render(two)


def test_the_comparison_finds_a_wrong_growth(fund, monkeypatch):
    """If 1 system reads a contribution as growth, this must be an open difference, 1 time and not in each month."""
    keep(fund, "fund", "2031-04-01", "2031-04-30", 900, [("2031-04-10", "Contribution", 100, "", "transfer")], closing=1_000)
    got = may_and_june(fund)
    write_json(fund.data / "books.json", got.books | {"growth": {"fund": {m: v + 100 for m, v in got.books["growth"]["fund"].items()}}})
    from sidon import compare

    result = compare.run(fund)
    assert result["open"] == ["growth-fund-2031-03"]
    assert [i.get("cause") for i in result["items"]] == [None, *["growth-fund-2031-03"] * 3]
    assert "different growth" in result["items"][0]["text"]


HELD = {"start": "^Your holdings", "stop": "^Total", "line": r"^(?P<name>.+?) (?P<value>-?[\d,]+\.\d\d)$"}


def statement(folder, holdings, close="100.00", heading="Your holdings"):
    folder.mkdir(parents=True, exist_ok=True)
    rows = [["Specimen Fund House"], ["Account summary 2031-06-01 to 2031-06-30"], ["Value at start 90.00"], [heading], *[[f"{n} {v}"] for n, v in holdings], ["Total 100.00"], [f"Value at end {close}"]]
    demo.pdf(folder / "fund.pdf", [[(50, r[0])] for r in rows])
    return folder / "fund.pdf"


def reader(**more):
    return {"account": "fund", "type": "pdf-text", "detect": ["Specimen Fund House"], "date_formats": ["%Y-%m-%d"], "decimal": ".", "period": r"summary (?P<start>\S+) to (?P<end>\S+)",
            "opening": r"start (?P<amount>\S+)", "closing": r"end (?P<amount>\S+)", "holdings": HELD} | more  # fmt: skip


def test_the_holdings_must_add_up(fund):
    add_reader(fund, "fund", **reader())
    statement(fund.inbox, [("Sample Stock Fund", "60.00"), ("Sample Bond Fund", "30.00"), ("Sample Bond Fund", "10.00")])
    assert [x["status"] for x in intake.read_inbox(fund)] == ["added"]
    [record] = intake.store(fund).values()
    assert record["holdings"] == [["Sample Stock Fund", 6_000], ["Sample Bond Fund", 4_000]]
    statement(fund.inbox, [("Sample Stock Fund", "60.00")])
    [row] = intake.read_inbox(fund)
    assert row["status"] == "problem" and "The holdings add up to $60.00, but the statement closes with $100.00" in str(row)


def test_holdings_that_are_not_there(fund):
    add_reader(fund, "fund", **reader())
    file = statement(fund.path, [], heading="Something else")
    with pytest.raises(ReadError, match="holdings are not where"):
        intake.test_reader(fund, "fund", file)


@pytest.mark.parametrize("rows, found", [
    ([("Sample Stock Fund 12.5 4.80", "60.00"), ("Cash", "40.00")], ["Sample Stock Fund", "Cash"]),
    ([("Sample Stock Fund", "60.00"), ("Cash", "39.00")], None),
])  # fmt: skip
def test_the_automatic_reader_finds_the_holdings_only_with_proof(tmp_path, rows, found):
    spec = auto.build([statement(tmp_path, rows)], "USD", TODAY, False, True)
    assert spec and (spec.get("holdings") is not None) == (found is not None)
    if found:
        from sidon.readers import pdf_reader

        assert [n for n, _ in pdf_reader.read(tmp_path / "fund.pdf", spec, "USD").holdings] == found


def test_the_page_of_the_demo(demo_once):
    page = (demo_once / "dashboard.html").read_text(encoding="utf-8")
    result = read_json(demo_once / "data" / "tracker.json")["portfolio"]["2031-06"]
    assert result["retirement-plan"]["put_in"] == 4_120_000 + 6 * 37_500 and result["investments"]["put_in"] == 2_650_000 + 6 * 20_000
    for text in ("Money that you put in is not growth.", "Placeholder 2055 Fund", "Growth of the investments"):
        assert text in page




def test_the_title_of_the_chart_says_what_it_shows(fund):
    may_and_june(fund)
    page = dashboard.Page(fund)
    assert "Value and money put in" in dashboard._portfolio(page, "2031-06")
    setup_flow.add_accounts(fund, "investment", [{"name": "Coins", "source": "manual", "balance": {"amount": "10.00", "date": "2031-05-31"}}])
    approve(fund)
    systems(fund)
    html = dashboard._portfolio(dashboard.Page(fund), "2031-06")
    assert "Value by month" in html and "money put in</h3>" not in html


@pytest.mark.parametrize(("end", "percent", "color"), [(997, "\u22120.3%", "--bad"), (1_270, "+27%", "--good"), (1_000, ">0%", "--good")])
def test_a_small_loss_is_not_0_percent(fund, end, percent, color):
    may_and_june(fund, ends=(1_000, end))
    page = dashboard.Page(fund)
    html = dashboard._portfolio(page, "2031-06")
    assert percent in html and f"var({color})" in html.split("Put in")[1].split("In percent")[0]
