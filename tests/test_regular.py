# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The bills that come again. Every name and number is invented."""

from __future__ import annotations

import pytest
from conftest import approve, keep, systems

from sidon import analysis, dashboard, guess, regular, year
from sidon.months import between, last_day

MONTHS = between("2031-01", "2031-06")


@pytest.fixture
def look(two):
    """The page of a user with these lines: a text, and a day with an amount for each payment."""

    def go(shops, bills=(), months=MONTHS, rules=None):
        lines = [(day, text, -amount) for text, times in shops.items() for day, amount in times]
        balance = 9_000_000
        for m in months:
            mine = sorted(x for x in lines if x[0][:7] == m)
            keep(two, "everyday", f"{m}-01", last_day(m), balance, mine)
            balance += sum(x[2] for x in mine)
        two.save("money", {"income": [], "bills": [dict(b) for b in bills]})
        two.save("rules", {"text": [{"match": k, "category": v} for k, v in (rules or {}).items()], "lines": {}})
        approve(two)
        two.save("accounts", [a for a in two.load("accounts") if a["id"] == "everyday"])
        guess.fill(two)
        systems(two)
        return dashboard.Page(two)

    return go


def each(day, *amounts, first="2031-01"):
    """1 payment each month on this day."""
    return [(f"{m}-{day:02d}", a) for m, a in zip(between(first, "2031-12"), amounts, strict=False)]


def seen(page, month="2031-06"):
    return {b.name: (b.every, b.usual, b.steady) for b in regular.find(page, month)}


def titles(page, month="2031-06"):
    return {f["title"]: f["text"] for f in analysis.facts(page, month)}


POWER = each(12, 9_710, 8_840, 7_020, 6_210, 7_480, 11_930)


def test_a_bill_with_another_amount_each_month(look):
    page = look({"Demo Electric Company": POWER, "Demo Cloud Storage 5512": each(5, 299, 299, 299, 299, 299, 299)})
    assert seen(page) == {"Demo Electric Company": ("month", 8_540, False), "Demo Cloud Storage": ("month", 299, True)}
    assert titles(page)["Demo Electric Company looks like a regular bill"] == (
        "It comes each month, and the amount changes: from $62.10 to $119.30 in the last 6 payments. It is not in your list of bills. Tell your assistant to add it.")  # fmt: skip
    card = dashboard._bills(page, "2031-06")
    assert "Regular bills" in card and "Each month, from " in card and "Paid 12 Jun 2031" in card


def test_a_visit_is_not_a_bill(look):
    page = look({
        "Sample Bakery": [("2031-04-11", 4_200), ("2031-05-20", 3_900), ("2031-06-28", 3_200)],
        "Demo Noodle Bar": [(f"{m}-{d:02d}", 1_800 + 37 * d + 211 * n) for n, m in enumerate(MONTHS) for d in (3, 11, 24)],
        "Example Foods": [("2031-04-02", 5_000), ("2031-05-14", 5_010), ("2031-06-09", 5_020)],
    })  # fmt: skip
    assert seen(page) == {}


def test_a_bill_on_1_may_and_31_may(look):
    page = look({"Demo Gym": [("2031-03-02", 4_500), ("2031-04-01", 4_500), ("2031-05-01", 4_500), ("2031-05-31", 4_500)]})
    assert seen(page) == {"Demo Gym": ("month", 4_500, True)} and not [t for t in titles(page) if t.startswith("No payment")]
    named = look({"Demo Gym": [("2031-03-02", 4_500), ("2031-04-01", 4_500), ("2031-05-01", 4_500), ("2031-05-31", 4_500)]},
                 [{"name": "Gym", "amount": 4_500, "every": "month", "day": 1, "match": "Demo Gym"}])  # fmt: skip
    assert {m: v[0] for m, v in regular.paid(named, named.bills[0]).items()} == {"2031-03": "2031-03-02", "2031-04": "2031-04-01", "2031-05": "2031-05-01", "2031-06": "2031-05-31"}
    assert "No payment for Gym" not in titles(named) and "Paid 31 May 2031" in dashboard._bills(named, "2031-06") and seen(named) == {}


@pytest.mark.parametrize(("days", "months"), [
    (["2031-01-31", "2031-02-28", "2031-03-31", "2031-04-30"], ["2031-01", "2031-02", "2031-03", "2031-04"]),
    (["2031-01-30", "2031-03-02", "2031-03-30", "2031-04-30"], ["2031-01", "2031-02", "2031-03", "2031-04"]),
    (["2031-01-01", "2031-01-31", "2031-03-01", "2031-03-31"], ["2031-01", "2031-02", "2031-03", "2031-04"]),
    (["2031-01-10", "2031-01-12", "2031-03-10"], ["2031-01", "2031-03"]),
    (["2031-01-30", "2031-03-01", "2031-04-01", "2031-05-01"], ["2031-02", "2031-03", "2031-04", "2031-05"]),
    (["2031-01-01", "2031-01-31", "2031-02-28", "2031-04-01"], ["2031-01", "2031-02", "2031-03", "2031-04"]),
    (["2031-01-28", "2031-02-28", "2031-03-31", "2031-05-02", "2031-05-28"], ["2031-01", "2031-02", "2031-03", "2031-04", "2031-05"]),
    (["2031-01-01", "2031-02-01", "2031-03-01", "2031-03-31", "2031-04-30", "2031-05-31", "2031-06-30"], ["2031-01", "2031-02", "2031-03", "2031-04", "2031-05", "2031-06", "2031-07"]),
    (["2031-01-05", "2031-02-05", "2031-03-05", "2031-04-20", "2031-05-20", "2031-06-20"], ["2031-01", "2031-02", "2031-03", "2031-04", "2031-05", "2031-06"]),
    (["2031-01-03", "2031-01-28", "2031-02-03", "2031-02-28", "2031-03-03", "2031-03-28"], None),
])  # fmt: skip
def test_which_month_a_payment_is_for(look, days, months):
    page = look({"Rent": [(d, 1_000) for d in days]}, [{"name": "Rent", "amount": 1_000, "every": "month", "day": 1, "match": "Rent"}])
    found = regular.paid(page, page.bills[0])
    assert list(found) == months if months else sum(v for _, v in found.values()) == 1_000 * len(days)


def test_a_bill_that_stopped(look):
    page = look({"Demo Stream": each(9, 1_299, 1_299, 1_299, 1_299, 1_299), "Demo Shop": [("2031-06-02", 900)]})
    assert titles(page)["No payment for Demo Stream"] == "It came regularly until 9 May 2031, about $12.99 each time. If you ended it, all is fine."
    assert "Demo Stream looks like a regular bill" not in titles(page) and "The last one was on 9 May 2031" in dashboard._bills(page, "2031-06")


def test_a_statement_that_is_not_here_yet_is_no_missing_payment(look):
    page = look({"Demo Stream": each(9, 1_299, 1_299, 1_299, 1_299, 1_299)}, months=MONTHS[:-1])
    assert not [t for t in titles(page) if t.startswith("No payment")]


def test_a_new_price(look):
    page = look({"Demo Stream": each(9, 1_299, 1_299, 1_299, 1_299, 1_299, 1_599)})
    found = titles(page)
    assert found["Demo Stream costs more now"] == "$15.99 on 9 Jun 2031. The payment before was $12.99." and seen(page)["Demo Stream"] == ("month", 1_599, False)


@pytest.mark.parametrize(("amounts", "usual"), [
    ([8_000, 8_000, 8_800, 8_000], 8_000), ([8_000, 8_000, 8_800, 8_000, 8_000], 8_000), ([8_000, 8_800, 8_000, 8_000], 8_000), ([8_800, 8_000, 8_000, 8_000], 8_000),
    ([8_000, 8_000, 8_800, 8_800], None), ([8_000, 8_000, 20_000, 8_000], None), ([8_000, 9_000, 8_800, 8_000], None), ([8_000, 8_800, 8_000], None),
])  # fmt: skip
def test_1_higher_payment_does_not_end_a_bill(look, amounts, usual):
    """A phone bill of 80 has 1 month with 88. The next one is 80 again."""
    page = look({"Sample Talk 0042": each(9, *amounts)}, months=MONTHS[: len(amounts)])
    assert seen(page, MONTHS[len(amounts) - 1]) == ({"Sample Talk": ("month", usual, True)} if usual else {})


def test_1_company_with_2_payments(look):
    page = look({"Sample Apps": sorted(each(3, 999, 999, 999, 999, 999, 999) + each(17, 299, 299, 299, 299, 299, 299))})
    assert sorted(b.usual for b in regular.find(page, "2031-06")) == [299, 999]


def test_a_bill_with_2_spellings(look):
    page = look({"EXAMPLEPLUS 800-555-0100": [("2031-01-09", 1_200), ("2031-04-09", 1_200)], "EXAMPLE PLUS SHELBY": [("2031-02-09", 1_200), ("2031-03-09", 1_200)],
                 "Pl*Sampleproperty Web Pmts 9Xr449 Web ID: 1": each(1, 90_000, 90_000), "Pl*Sampleproperty Web Pmts Qfdx99 Web ID: 1": each(1, 90_000, 90_000, first="2031-03")}, months=MONTHS[:4])  # fmt: skip
    assert sorted((b.every, b.usual, len(b.amounts)) for b in regular.find(page, "2031-04")) == [("month", 1_200, 4), ("month", 90_000, 4)]


def test_the_year_shows_each_bill_of_1_shop(look):
    page = look({"Example Store": sorted([*each(5, *[2_800] * 6), *each(12, *[1_500] * 6), *each(20, *[1_000] * 6)])})
    found = year.readable(page, "2031")["regular_bills"]
    assert [(b["each_time"], b["every"], b["in_12_months"], b["paid_in_these_months"]) for b in found] == [
        ("$28.00", "month", "$336.00", "$168.00"), ("$15.00", "month", "$180.00", "$90.00"), ("$10.00", "month", "$120.00", "$60.00")]


def test_each_quarter_each_year_and_every_2_weeks(look):
    months = between("2030-06", "2031-06")
    page = look({
        "Demo Insurance": [("2030-09-15", 30_000), ("2030-12-15", 30_000), ("2031-03-15", 31_000), ("2031-06-15", 31_000)],
        "Example Club membership": [("2030-06-20", 9_900), ("2031-06-19", 9_900)],
        "Sample Cleaning": [("2031-04-18", 8_000), ("2031-05-02", 8_000), ("2031-05-16", 8_000), ("2031-05-30", 8_000), ("2031-06-13", 8_000)],
        "Demo Outfitters": [("2030-06-10", 5_000), ("2031-06-12", 9_000)],
    }, months=months)  # fmt: skip
    assert {n: v[0] for n, v in seen(page).items()} == {"Demo Insurance": "quarter", "Example Club membership": "year", "Sample Cleaning": "two weeks"}


def test_the_user_can_name_it(look):
    page = look({"Demo Electric Company": POWER}, [{"name": "Power", "amount": 8_000, "every": "month", "day": 12, "match": "Demo Electric"}])
    assert seen(page) == {} and "Power cost more than usual" in titles(page) and "Found by Sidon" not in dashboard._bills(page, "2031-06")


def test_no_bill_and_no_card(look):
    assert dashboard._bills(look({"Demo Shop": [("2031-06-02", 900)]}), "2031-06") == ""
