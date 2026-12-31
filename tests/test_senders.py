# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Money from a person: income, a gift, or money that the person pays back. Every name and number is invented."""

from __future__ import annotations

import pytest
from conftest import approve, keep, systems

from sidon import analysis, cli, dashboard, forecast, guess, year
from sidon.home import GIFT, read_json
from sidon.months import between, last_day

MONTHS = between("2031-01", "2031-06")


@pytest.fixture
def user(two, monkeypatch):
    """A salary of 4,000.00 each month, food for 1,000.00, and 1 payment of a person in May."""

    def go(amount=900_000, text="Kim Example", rules=(), more=()):
        monkeypatch.setenv("SIDON_TODAY", "2031-07-05")
        balance = 1_000_000
        for n, m in enumerate(MONTHS):
            lines = [(f"{m}-01", "Demo Salary", 400_000), (f"{m}-1{n}", "Example Foods", -100_000)]
            lines += [("2031-05-20", text, amount), *more] if m == "2031-05" else []
            keep(two, "everyday", f"{m}-01", last_day(m), balance, lines)
            balance += sum(x[2] for x in lines)
        two.save("rules", {"text": [{"match": "Demo Salary", "category": "Income"}, {"match": "Example Foods", "category": "Groceries"}, *({"match": a, "category": b} for a, b in rules)], "lines": {}})
        approve(two)
        two.save("accounts", [a for a in two.load("accounts") if a["id"] == "everyday"])
        return systems(two)

    return go


def both(result, month="2031-05"):
    assert result.compared["items"] == [] and result.tracker["months"] == result.books["months"]
    return result.tracker["months"][month]


def test_a_gift_is_income_in_its_month_and_not_expected_again(user, two):
    result = user(rules=[("Kim Example", GIFT)])
    assert both(result) == {"income": 1_300_000, "spending": {"Groceries": 100_000}}
    page = dashboard.Page(two)
    assert page.gifts("2031-05") == 900_000 and page.gifts("2031-06") == 0
    assert forecast.expect(page, "2031-07")["income"] == 400_000
    cash = dashboard._cash(page, "2031-05")
    assert "Gifts and support" in cash and "9,000" in cash and "Gifts and support" not in dashboard._cash(page, "2031-06")
    assert "Gifts and support" in year._cash(page, "2031")
    assert "without gifts" in dashboard._forecast(page, "2031-06")
    assert analysis.numbers(page, "2031-05")["gifts_and_support"] == 900_000
    assert result.books["accounts"]["Income:Gifts"]["2031-05"] == -900_000


def test_the_old_rule_and_no_rule_stay_as_they_were(user, two):
    for rules in ((), [("Kim Example", "Income")]):
        assert both(user(rules=rules))["income"] == 1_300_000
        page = dashboard.Page(two)
        assert forecast.expect(page, "2031-07")["income"] == 700_000 and "Gifts and support" not in dashboard._cash(page, "2031-05")


def test_money_that_a_person_pays_back_lowers_the_category(user, two):
    row = both(user(amount=3_000, rules=[("Kim Example", "Groceries")]))
    assert row == {"income": 400_000, "spending": {"Groceries": 97_000}}


def test_money_to_the_same_person_is_no_gift_to_the_user(user, two):
    result = user(rules=[("Kim Example", GIFT)], more=[("2031-05-22", "Kim Example", -5_000)])
    assert both(result) == {"income": 1_300_000, "spending": {"Groceries": 100_000, "Uncategorized": 5_000}}


def test_the_question_comes_1_time_for_each_sender(user, two):
    lines = user().tracker["lines"]
    [row] = [g for g in guess.review(two, lines)[0] if "ask" in g]
    assert row["ask"] == "Is money from Kim Example income, a gift or support, or does this sender pay you back?"
    assert cli.main(["rule", "Kim Example", GIFT]) == 0
    assert not guess.review(two, systems(two).tracker["lines"])[0]


def test_a_transfer_service_also_asks_for_an_own_account(user, two):
    [row] = [g for g in guess.review(two, user(text="Transfer from Kim Example").tracker["lines"])[0] if "ask" in g]
    assert row["now"] == "Transfer" and row["ask"].endswith("or did you move it from an account of yours?")


def test_a_shop_that_pays_back_gets_no_question(user, two):
    assert not [g for g in guess.review(two, user(text="Refund Sample Studio").tracker["lines"])[0] if "ask" in g]


def test_the_choice_for_1_line(user, two):
    lines = user().tracker["lines"]
    [key] = [i for i, x in lines.items() if x["text"] == "Kim Example"]
    assert cli.main(["rule", "--line", key, GIFT]) == 0
    assert both(systems(two))["income"] == 1_300_000 and read_json(two.data / "books.json")["lines"][key]["category"] == GIFT
