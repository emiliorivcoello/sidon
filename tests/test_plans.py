# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The large costs that the user expects, and the forecast with them. Every name and number is invented."""

from __future__ import annotations

import json

import pytest
from conftest import approve, keep, systems

from sidon import analysis, cli, dashboard, forecast, plans, runs
from sidon.home import SidonError, read_json
from sidon.months import between, last_day

MONTHS = between("2031-01", "2031-06")


@pytest.fixture
def user(two, monkeypatch):
    """360.00 of food each month in 4 parts, and a flight for 1,800.00 in May."""

    def go(more=(("2031-05-14", "Demo Airlines Flight", 180_000),), today="2031-07-05", bills=()):
        monkeypatch.setenv("SIDON_TODAY", today)
        balance = 1_000_000
        for m in MONTHS:
            lines = [(f"{m}-01", "Demo Salary", 300_000), *((f"{m}-{d}", "Example Foods", -9_000) for d in ("03", "09", "20", "26"))]
            lines += [(d, t, -v) for d, t, v in more if d[:7] == m]
            keep(two, "everyday", f"{m}-01", last_day(m), balance, sorted(lines))
            balance += sum(x[2] for x in lines)
        two.save("money", {"income": [], "bills": list(bills)})
        two.save("rules", {"text": [{"match": "Demo Salary", "category": "Income"}, {"match": "Example Foods", "category": "Groceries"}, {"match": "Demo", "category": "Travel"}], "lines": {}})
        approve(two)
        two.save("accounts", [a for a in two.load("accounts") if a["id"] == "everyday"])
        systems(two)
        return two

    return go


def said(home, month="2031-07"):
    return forecast.look(dashboard.Page(home), month)


def test_the_flight_does_not_come_again(user):
    home = user()
    old = said(home)
    assert (old["amount"], old["low"], old["high"]) == (96_000, 0, 276_000) and "planned" not in old
    plans.save(home, "2031-07", "none")
    new = said(home)
    assert (new["amount"], new["low"], new["high"], new["planned"], new["named"]) == (36_000, 36_000, 36_000, [], 0)
    plans.save(home, "2031-07", {"Dentist": "500.00"})
    new = said(home)
    assert (new["amount"], new["named"], new["rest"]) == (86_000, 50_000, 36_000)
    card = dashboard._forecast(dashboard.Page(home), "2031-06")
    assert "Large costs" in card and "Dentist" in card and "without large purchases" in card
    assert analysis.numbers(dashboard.Page(home), "2031-06")["forecast_for_next_month"]["large_costs"] == [{"name": "Dentist", "amount": 50_000}]


def test_the_first_forecast_stays(user):
    home = user()
    forecast.remember(home, "2031-06")
    plans.save(home, "2031-07", "none")
    plans.save(home, "2031-07", {"Dentist": "500.00"})
    kept = forecast.read(home)["2031-07"]
    assert kept["amount"] == 86_000 and kept["first"] == {"on": "2031-07-05", "amount": 96_000, "low": 0, "high": 276_000}


def test_an_answer_before_the_close(user):
    home = user()
    plans.save(home, "2031-07", "none")
    assert "2031-07" not in forecast.read(home)
    forecast.remember(home, "2031-06")
    assert forecast.read(home)["2031-07"]["amount"] == 36_000 and forecast.read(home)["2031-07"]["first"]["amount"] == 96_000


@pytest.mark.parametrize(("day", "month"), [("2031-07-15", "2031-07"), ("2031-07-16", "2031-08"), ("2031-12-20", "2032-01")])
def test_an_answer_counts_until_day_15(two, monkeypatch, day, month):
    monkeypatch.setenv("SIDON_TODAY", day)
    assert plans.ask(two)["month"] == month
    plans.save(two, month, "none")
    assert plans.ask(two) == {}
    if day[8:] != "15":
        with pytest.raises(SidonError, match="too late"):
            plans.save(two, day[:7], "none")


@pytest.mark.parametrize("wrong", ["maybe", ["Dentist"], {"Dentist": "0"}, {" ": "5.00"}, {"Dentist": "-5.00"}])
def test_a_wrong_answer_saves_nothing(two, monkeypatch, wrong):
    monkeypatch.setenv("SIDON_TODAY", "2031-07-05")
    with pytest.raises(SidonError):
        plans.save(two, "2031-07", wrong)
    assert plans.read(two) == {}


def test_what_is_large(user):
    """Food each month is not large, also in 1 payment. A bill that the user named is not large. A much larger purchase in a known shop is."""
    rent = [(f"{m}-02", "Demo Rental", 120_000) for m in MONTHS]
    yearly = {"name": "Insurance", "amount": 70_000, "every": "year", "day": 9, "match": "Demo Insurance"}
    home = user(more=[*rent, ("2031-05-09", "Demo Insurance", 70_000), ("2031-05-12", "Example Foods", 90_000), ("2031-05-20", "Demo Cinema", 2_000)], bills=[yearly])
    page = dashboard.Page(home)
    [key] = forecast.large(page, "2031-05", ["2031-04", "2031-06"])
    assert page.tracker["lines"][key]["flow"] == -90_000
    assert forecast.large(page, "2031-05", []) == set()


def test_the_command_and_the_close(user, monkeypatch, capsys):
    home = user()
    monkeypatch.setenv("SIDON_HOME", str(home.path))
    result = lambda *a: (cli.main(list(a)), capsys.readouterr().out)  # noqa: E731
    code, text = result("close", "2031-06", "--accounts", '{"new": "no"}')
    answer = json.loads(text)
    assert code == 0 and answer["closed"] and answer["next_month"]["ask"] == "Which large costs do you expect in July 2031? Leave out rent, loans and regular bills."
    assert result("plan", "2031-07", '{"Dentist": "500.00"}')[0] == 0
    assert read_json(home.data / "forecasts.json")["2031-07"]["amount"] == 86_000
    assert json.loads(result("plan", "2031-07")[1]) == {"month": "2031-07", "large_costs": {"Dentist": "$500.00"}}
    assert runs.old_page(home)
    assert "next_month" not in json.loads(result("close", "2031-06")[1])
