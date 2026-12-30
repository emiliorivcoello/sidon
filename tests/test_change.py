# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Why the net worth changed: each cent has 1 reason, and both systems must find the same reasons."""

from __future__ import annotations

import pytest
from conftest import approve, keep, systems
from openpyxl import load_workbook

from sidon import analysis, compare, dashboard, runs, setup_flow, workbook
from sidon.home import Home, write_json
from sidon.months import shift

PARTS = ("kept", "value", "one_side", "dates", "no_reason")


@pytest.fixture
def fund(two):
    setup_flow.add_accounts(two, "investment", [{"name": "Fund"}])
    two.save("rules", {"text": [{"match": "Salary", "category": "Income"}, {"match": "Shop", "category": "Groceries"}], "lines": {}})
    return two


def parts(result, month="2031-06"):
    """The parts that are not zero. They must add up to the change of the balances."""
    row, balances = result.tracker["changes"][month], result.tracker["balances"]
    worth = [sum(-v["amount"] if i == "card" else v["amount"] for i, v in balances[m].items()) for m in (shift(month, -1), month)]
    assert sum(row[k] for k in PARTS) == row["change"] == worth[1] - worth[0]
    return {k: row[k] for k in PARTS if row[k]}


def ledger(result, month="2031-06"):
    return {k: v for k, v in result.books["changes"][month].items() if v}


def test_each_cent_has_a_reason(fund):
    keep(fund, "everyday", "2031-05-01", "2031-05-31", 100_000, [])
    keep(fund, "everyday", "2031-06-01", "2031-06-30", 100_000, [
        ("2031-06-01", "Salary", 300_000), ("2031-06-03", "Shop", -20_000), ("2031-06-10", "Transfer to Fund", -50_000), ("2031-06-12", "Transfer to a friend", -7_000)])  # fmt: skip
    # The card prints its balance on 17 June. The shop on 20 June is spending of June, but the balance of June does not hold it.
    keep(fund, "card", "2031-05-18", "2031-06-17", 0, [("2031-06-02", "Shop", 1_000)])
    keep(fund, "card", "2031-06-18", "2031-07-17", 1_000, [("2031-06-20", "Shop", 4_000)])
    keep(fund, "fund", "2031-05-01", "2031-05-31", 900_000, [], closing=900_000)
    keep(fund, "fund", "2031-06-01", "2031-06-30", 900_000, [("2031-06-11", "Contribution", 50_000, "", "transfer"), ("2031-06-15", "Employer contribution", 12_500, "", "transfer")], closing=970_000)
    approve(fund)
    result = systems(fund)
    assert parts(result) == {"kept": 275_000, "value": 7_500, "one_side": 5_500, "dates": 4_000}
    assert ledger(result) == {"value": 7_500, "one_side": 5_500}
    texts = {result.tracker["lines"][i]["text"] for i in result.tracker["changes"]["2031-06"]["moves"]}
    assert texts == {"Transfer to a friend", "Employer contribution"}
    assert result.compared["open"] == []


def test_a_transfer_over_the_end_of_a_month_is_only_a_date(fund):
    """The money leaves on 30 May and arrives on 2 June. It is not gone, and it is not new money."""
    keep(fund, "everyday", "2031-04-01", "2031-05-31", 100_000, [("2031-05-30", "Transfer to Fund", -50_000)])
    keep(fund, "everyday", "2031-06-01", "2031-06-30", 50_000, [])
    keep(fund, "fund", "2031-04-01", "2031-05-31", 900_000, [], closing=900_000)
    keep(fund, "fund", "2031-06-01", "2031-06-30", 900_000, [("2031-06-02", "Contribution", 50_000, "", "transfer")], closing=950_000)
    fund.update_account("card", closed=True)
    approve(fund)
    result = systems(fund)
    assert parts(result, "2031-05") == {"dates": -50_000} and parts(result) == {"dates": 50_000}
    assert ledger(result, "2031-05") == ledger(result) == {}
    assert result.books["in_transit"]["2031-05"] == 50_000 and result.compared["open"] == []


def test_a_missing_statement_has_no_reason(two):
    keep(two, "everyday", "2031-04-01", "2031-04-30", 10_000, [("2031-04-02", "Shop", -100)])
    keep(two, "everyday", "2031-06-01", "2031-06-30", 7_000, [("2031-06-02", "Shop", -300)])
    approve(two)
    result = systems(two)
    assert parts(result, "2031-05") == {} and parts(result) == {"kept": -300, "no_reason": -2_900}
    assert [i["why"] for i in result.compared["items"] if "cause" not in i] == ["missing data"]


def test_a_typed_balance(two):
    """Nobody knows why a typed bank balance moved. The typed value of a home is a change in value."""
    two.update_account("everyday", source="manual")
    setup_flow.add_accounts(two, "property", [{"name": "Home"}])
    for account, first, second in (("everyday", "100", "130"), ("home", "265000", "266000")):
        setup_flow.type_balance(two, account, first, "2031-05-31")
        setup_flow.type_balance(two, account, second, "2031-06-30")
    approve(two)
    result = systems(two)
    assert parts(result) == ledger(result) == {"value": 100_000, "no_reason": 3_000}
    assert result.compared["items"] == []


def test_a_file_that_ends_at_noon(two):
    """2 files share 30 June. The first one ends before the last purchase of that day, and this is not a missing reason."""
    keep(two, "everyday", "2031-05-01", "2031-06-30", 10_000, [("2031-06-30", "Morning shop", -100)])
    keep(two, "everyday", "2031-06-30", "2031-07-19", 10_000, [("2031-06-30", "Morning shop", -100), ("2031-06-30", "Evening shop", -40), ("2031-07-02", "Shop", -5)])
    approve(two)
    result = systems(two)
    assert parts(result) == {"kept": -140, "dates": 40} and parts(result, "2031-07") == {"kept": -5, "dates": -40}


def test_a_month_without_every_balance_has_no_reasons(two):
    keep(two, "everyday", "2031-04-01", "2031-06-30", 10_000, [])
    keep(two, "card", "2031-06-01", "2031-06-30", 0, [("2031-06-02", "Shop", 100)])
    approve(two)
    changes = systems(two).tracker["changes"]
    assert "2031-05" not in changes and changes["2031-06"]["kept"] == -100


def test_a_start_on_a_day_with_a_printed_balance(two):
    """The balance of May is the starting balance itself, in the middle of a statement."""
    keep(two, "everyday", "2031-05-01", "2031-06-30", 1_000, [("2031-05-31", "Shop", -20), ("2031-06-02", "Shop", -40)], running=True)
    two.update_account("everyday", opening={"date": "2031-05-31", "amount": 980})
    result = systems(two)
    assert parts(result) == {"kept": -40} and result.compared["open"] == []


def test_the_comparison_checks_the_reasons(fund):
    test_each_cent_has_a_reason(fund)
    good = systems(fund)
    for part, amount in (("value", 100), ("one_side", -5)):
        result = systems(fund)
        result.books["changes"]["2031-06"][part] += amount
        write_json(fund.data / "books.json", result.books)
        items = [i for i in compare.run(fund)["items"] if i["why"] == "error"]
        assert [(i["id"], i["amount"]) for i in items] == [(f"change-2031-06-{part}", amount)]
    line = next(i for i, x in good.tracker["lines"].items() if x["text"] == "Transfer to Fund")
    result = systems(fund)
    result.books["lines"][line]["alone"] = True
    write_json(fund.data / "books.json", result.books)
    assert f"half-{line}" in compare.run(fund)["open"]


def test_the_page_the_analysis_and_the_workbook(fund):
    test_each_cent_has_a_reason(fund)
    runs.run_both(fund, "refresh")
    page, html = dashboard.Page(fund), dashboard.render(fund)
    card = html.split("Why your net worth changed in June 2031")[1].split("What you own")[0]
    for text in ("$2,750.00", "$75.00", "$55.00", "$40.00", "$2,920.00", "Transfer to a friend", "Employer contribution"):
        assert text in card, text
    assert "No line explains it" not in card  # A part of zero does not show.
    assert html.count('data-go="why"') == html.count(' wide why"') > 0
    assert "Why your net worth changed in May 2031" not in html  # The first month has no month before it.
    known = analysis.numbers(page, "2031-06")["why_net_worth_changed"]
    assert known == {"kept": 275_000, "change_in_value": 7_500, "transfers_with_1_side": 5_500, "different_dates": 4_000, "no_line_explains_it": 0}
    assert analysis.unknown(page, "2031-06", "Your investments gained $75.00.") == []
    rows = list(load_workbook(workbook.write(fund))["Net Worth Changes"].iter_rows(values_only=True))
    june = next(r for r in rows if r[0] == "June 2031")
    assert june == ("June 2031", 10_000, 2_750, 75, 55, 40, 0, 2_920, 12_920)


def test_money_that_no_account_received(fund):
    test_each_cent_has_a_reason(fund)
    runs.run_both(fund, "refresh")
    found = {f["title"]: f for f in analysis.facts(dashboard.Page(fund), "2031-06")}
    fact = found["$70.00 left, and no other account shows it"]
    assert fact["kind"] == "watch" and fact["text"].startswith("Transfer to a friend. If it paid for something")
    setup_flow.add_accounts(fund, "crypto", [{"name": "Coins", "source": "manual"}])
    found = {f["title"]: f for f in analysis.facts(dashboard.Page(fund), "2031-06")}
    assert found[fact["title"]]["kind"] == "info" and "If it went to Coins, all is fine" in found[fact["title"]]["text"]
    fund.save("rules", {"text": [{"match": "Salary", "category": "Income"}, {"match": "Shop", "category": "Groceries"}, {"match": "friend", "category": "Other"}], "lines": {}})
    runs.run_both(fund, "refresh")
    assert not [f for f in analysis.facts(dashboard.Page(fund), "2031-06") if "no other account" in f["title"]]


def test_a_transfer_on_the_last_day_can_still_arrive(two):
    """The card receives the payment on 2 July, and its statement is not here yet. So nothing is gone."""
    keep(two, "everyday", "2031-06-01", "2031-06-30", 10_000, [("2031-06-29", "Card payment", -500)])
    keep(two, "card", "2031-06-01", "2031-06-30", 500, [])
    approve(two)
    runs.run_both(two, "refresh")
    assert not [f for f in analysis.facts(dashboard.Page(two), "2031-06") if "no other account" in f["title"]]


def test_a_start_in_the_middle_of_a_statement(two):
    """The user starts on 10 May. The lines of that day are in the starting balance already."""
    lines = [("2031-05-05", "Shop", -10), ("2031-05-10", "Shop", -20), ("2031-05-20", "Shop", -30)]
    keep(two, "everyday", "2031-04-01", "2031-06-30", 1_000, [*lines, ("2031-06-02", "Shop", -40)], running=True)
    two.update_account("everyday", opening={"date": "2031-05-10", "amount": 970})
    two.update_account("card", closed=True)
    result = systems(two)
    assert parts(result) == {"kept": -40} and result.compared["open"] == []


def test_a_page_with_the_results_of_an_older_version(two):
    """After an update, the saved results have no reasons yet. The page still works."""
    keep(two, "everyday", "2031-05-01", "2031-06-30", 1_000, [("2031-06-02", "Transfer", -10)])
    approve(two)
    result = systems(two)
    del result.tracker["changes"]
    for x in result.tracker["lines"].values():
        del x["alone"]
    write_json(two.data / "tracker.json", result.tracker)
    assert "Why your net worth changed" not in dashboard.render(two) and workbook.write(two)


def test_the_demo_adds_up(demo_once):
    page = dashboard.Page(Home(demo_once))
    shown = [m for m in page.months if page.why(m)]
    assert shown == page.months[1:]
    for before, month in zip(page.months, shown, strict=False):
        assert page.worth(month) - page.worth(before) == page.why(month)["change"] == sum(page.why(month)[k] for k in PARTS)
        assert page.why(month)["no_reason"] == 0
