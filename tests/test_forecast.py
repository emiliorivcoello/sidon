# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The forecast of the next month. Every name and number is invented."""

from __future__ import annotations

import pytest
from conftest import approve, keep, systems

from sidon import analysis, dashboard, forecast, runs, setup_flow
from sidon.home import read_json, write_json
from sidon.months import between, last_day, shift

FOOD = [40_000, 44_000, 38_000, 42_000, 46_000, 41_000]


@pytest.fixture
def look(two, monkeypatch):
    """The page of a user with a salary, food and other lines (month, day, text, amount). `food` has 1 amount for each month from January 2031."""

    def go(food=FOOD, more=(), bills=(), today="2031-07-05", first="2031-01"):
        monkeypatch.setenv("SIDON_TODAY", today)
        (two.data / "statements.json").unlink(missing_ok=True)
        balance = 1_000_000
        for n, m in enumerate(between(first, shift(first, len(food) - 1))):
            lines = sorted([(f"{m}-01", "Demo Salary", 300_000), (f"{m}-{(9, 18, 5, 24, 12, 27)[n % 6]:02d}", "Example Foods", -food[n]), *[(d, t, -v) for d, t, v in more if d[:7] == m]])
            keep(two, "everyday", f"{m}-01", last_day(m), balance, lines)
            balance += sum(x[2] for x in lines)
        two.save("money", {"income": [], "bills": [dict(b) for b in bills]})
        two.save("rules", {"text": [{"match": "Demo Salary", "category": "Income"}, {"match": "Example Foods", "category": "Groceries"}, {"match": "Insurance", "category": "Insurance"},
                                    {"match": "Rail", "category": "Travel"}, {"match": "Electric", "category": "Utilities"}, {"match": "Club", "category": "Leisure"}], "lines": {}})  # fmt: skip
        approve(two)
        two.save("accounts", [a for a in two.load("accounts") if a["id"] == "everyday"])
        systems(two)
        return dashboard.Page(two)

    return go


def test_the_average_and_the_range_from_the_misses(look):
    page = look()
    # The average of April, May and June is 430.00. Each month before was wrong by 40.00, -40.00, 13.33, 46.67 and -10.00.
    assert forecast.expect(page, "2031-07")["amount"] == 43_000
    assert forecast.misses(page, "2031-07") == [4_000, -4_000, 1_333, 4_667, -1_000]
    said = forecast.make(page, "2031-07")
    assert (said["amount"], said["low"], said["high"], said["tested"]) == (43_000, 38_300, 47_700, 5)
    assert (said["bills"], said["rest"], said["income"]) == (0, 43_000, 300_000)


def test_nothing_in_the_month_itself_counts(look):
    whole, part = look(), None
    before = forecast.expect(whole, "2031-06")
    part = look([*FOOD[:5], 990_000])
    assert forecast.expect(part, "2031-06") == before and forecast.misses(part, "2031-06") == forecast.misses(whole, "2031-06")


@pytest.mark.parametrize(("food", "rough"), [(FOOD, False), ([40_000, 160_000, 20_000, 90_000, 30_000, 45_000], True)])
def test_a_wide_range_says_that_it_is_a_rough_guess(look, food, rough):
    page = look(food)
    assert ("only a rough guess" in dashboard._forecast(page, "2031-06")) is rough


@pytest.mark.parametrize(("count", "good"), [(3, False), (4, True)])
def test_a_new_user_waits_for_4_months(look, count, good):
    page = look(FOOD[:count], today=f"2031-{count + 1:02d}-05")
    assert bool(forecast.make(page, f"2031-{count + 1:02d}")) is good
    assert ("Forecast of your spending" in dashboard._overview(page, f"2031-{count:02d}")) is good


@pytest.mark.parametrize(("wrong", "size"), [([5, -9, 3], 9), ([1, 2, 3, -4], 4), ([1, 2, 3, 4, 5, 6, 7, 8, -99], 8), (list(range(1, 13)), 11)])
def test_the_range_leaves_out_1_strange_month_of_many(wrong, size):
    assert forecast.spread(wrong) == size


def test_a_bill_of_a_year_is_in_its_month_and_not_in_the_average(look):
    months, bill = between("2030-04", "2031-06"), {"name": "Car insurance", "amount": 60_000, "every": "year", "day": 14, "match": "Demo Insurance"}
    page = look([40_000] * len(months), first=months[0], more=[("2030-07-14", "Demo Insurance Car", 60_000)], bills=[bill])
    said = forecast.expect(page, "2031-07")
    assert said["amount"] == 100_000 and [(b["name"], b["amount"]) for b in said["bills"]] == [("Car insurance", 60_000)]
    assert forecast.expect(page, "2030-08")["amount"] == 40_000 and forecast.expect(page, "2031-06")["amount"] == 40_000
    fact = next(f for f in analysis.facts(page, "2031-06") if f["title"] == "Car insurance comes in July 2031")
    assert fact["text"] == "The last payment was $600.00 on 14 Jul 2030. It comes each year."
    assert not [f for f in analysis.facts(page, "2031-05") if "comes in" in f["title"]]


def test_the_regular_bills_come_with_their_new_price(look):
    more = [(f"2031-{m:02d}-12", "Demo Club", 2_000 if m < 6 else 2_500) for m in range(1, 7)] + [(f"2031-{m:02d}-20", "Demo Electric Company", 7_000 + 500 * m) for m in range(1, 7)]
    said = forecast.expect(look(more=more), "2031-07")
    assert {b["name"]: b["amount"] for b in said["bills"]} == {"Demo Club": 2_500, "Demo Electric Company": 9_500} and said["rest"] == 43_000
    named = look(more=more, bills=[{"name": "Club", "amount": 2_000, "every": "month", "day": 12, "match": "Demo Club"}])
    assert {b["name"]: b["amount"] for b in forecast.expect(named, "2031-07")["bills"]} == {"Club": 2_167, "Demo Electric Company": 9_500}


@pytest.mark.parametrize(("last", "every", "month", "count"), [
    ("2031-06-27", "week", "2031-07", 4), ("2031-06-24", "week", "2031-07", 5), ("2031-06-20", "two weeks", "2031-07", 2), ("2031-05-31", "month", "2031-06", 1),
    ("2031-04-10", "quarter", "2031-07", 1), ("2031-05-10", "quarter", "2031-07", 0), ("2030-07-01", "year", "2031-07", 1), ("2031-03-10", "month", "2031-07", 0), ("2031-05-20", "week", "2031-07", 0),
])  # fmt: skip
def test_how_often_a_bill_comes(last, every, month, count):
    assert forecast._times(last, every, month) == count


def test_the_first_forecast_stays_and_gets_a_grade(look, two):
    look()
    forecast.remember(two, "2031-06")
    first = forecast.read(two)
    assert list(first) == ["2031-07"] and (first["2031-07"]["on"], first["2031-07"]["amount"]) == ("2031-07-05", 43_000)
    page = look([*FOOD[:5], 80_000, 90_000], today="2031-07-20")  # June changed, and July is on its way.
    forecast.remember(two, "2031-06")
    assert forecast.read(two) == first and forecast.grade(page, "2031-07") is None
    seen = dashboard._overview(page, "2031-07")
    assert "Forecast of your spending in July 2031" in seen and "Spending so far" in seen and "Until 9 Jul 2031" in seen

    page = look([*FOOD, 90_000], today="2031-08-05")
    assert forecast.grade(page, "2031-07")["outside"] == 90_000 - 47_700 and forecast.record(page, "2031-07") == (0, 1)
    seen = dashboard._overview(page, "2031-07")
    assert "Was the forecast for July 2031 right?" in seen and "above</span>" not in seen and "above the range" in seen
    fact = next(f for f in analysis.facts(page, "2031-07") if "forecast" in f["title"])
    assert fact["title"] == "July 2031 cost $423.00 more than the forecast allows" and fact["text"] == "The forecast was $383 to $477. Groceries went up most: $470.00."
    assert forecast.record(look([*FOOD, 44_000], today="2031-08-05"), "2031-07") == (1, 1)


def test_no_forecast_for_a_month_that_is_over(look, two):
    look(today="2031-09-02")
    forecast.remember(two, "2031-06")
    assert forecast.read(two) == {}


def test_a_month_that_is_not_complete_gives_no_forecast(look, two):
    look()
    records = {k: r for k, r in read_json(two.data / "statements.json").items() if r["start"][:7] != "2031-05"}
    write_json(two.data / "statements.json", records)
    page = dashboard.Page(two)
    assert page.not_complete("2031-05") and forecast.expect(page, "2031-06") is None
    assert forecast.make(page, "2031-07") is None or len(forecast.expect(page, "2031-07")["past"]) == 1


def test_a_close_saves_the_forecast(look, two):
    look()
    runs.run_both(two, "refresh")
    assert forecast.read(two) == {}
    runs.run_both(two, "close", "2031-06")
    assert list(forecast.read(two)) == ["2031-07"]
    n = analysis.readable(dashboard.Page(two), "2031-06")["forecast_for_next_month"]
    assert (n["month"], n["spending"], n["from"], n["to"], n["kept"]) == ("2031-07", "$430.00", "$383.00", "$477.00", "$2,570.00")


@pytest.mark.parametrize(("units", "currency", "text"), [(148_000, "USD", "$1,480"), (148_050, "USD", "$1,480.50"), (14_800, "JPY", "\u00a514,800")])
def test_a_forecast_shows_no_cents(units, currency, text):
    assert forecast.about(units, currency) == text


@pytest.mark.parametrize(("units", "currency", "size"), [(145_123, "USD", 1_000), (43_000, "USD", 100), (9_000, "USD", 100), (1_451_200, "USD", 10_000), (145_123, "JPY", 1_000)])
def test_a_forecast_is_round(units, currency, size):
    assert forecast.step(units, currency) == size


def test_an_old_card_and_a_quarterly_fund_do_not_stop_the_forecast(look):
    """The card has no new statement since January 2031, and the fund prints 1 statement each quarter. All spending is there."""
    page = look()
    home = page.home
    setup_flow.add_accounts(home, "card", [{"name": "Old card"}])
    [fund] = setup_flow.add_accounts(home, "retirement", [{"name": "Example Retirement"}])
    keep(home, "old-card", "2030-12-06", "2031-01-05", 0, [])
    keep(home, fund, "2031-01-01", "2031-03-31", 500_000, [], closing=510_000)
    approve(home)
    systems(home)
    page = dashboard.Page(home)
    assert forecast.make(page, "2031-07")["amount"] == 43_000
    # The value of the fund can still change in May. The card is only in the list of missing data, with a question.
    assert page.not_complete("2031-05") == ["Example Retirement: the statements reach 31 Mar 2031."] and page.not_complete("2031-05", spending=True) == []
    assert [g["text"] for g in page.missing if g["name"] == "Old card"] == ["Old card: 5 statements are not there, from 6 Jan 2031 to about 5 Jun 2031. Did you forget them, do they come later, or is the account closed?"]
    # A card that is only a few weeks late keeps its month open.
    assert page.not_complete("2031-02", spending=True) == ["Old card: the statements reach 5 Jan 2031."]
