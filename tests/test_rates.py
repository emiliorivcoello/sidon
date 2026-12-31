# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The interest rate of a loan, from its statements. Every name and number is invented."""

from __future__ import annotations

import pytest
from conftest import approve, keep, systems

from sidon import analysis, dashboard, interview, rates, regular, setup_flow
from sidon.home import SidonError
from sidon.months import between, last_day


@pytest.fixture
def user(two, monkeypatch):
    """Demo Loan: 10,000.00, about 100.00 of interest and a payment of 300.00 each month. That is 12% a year."""
    monkeypatch.setenv("SIDON_TODAY", "2031-07-05")

    def go(interest=lambda owed, n: owed // 100, hint="interest", **details):
        setup_flow.add_accounts(two, "loan", [{"name": "Demo Loan", "institution": "Demo Lender", "payment": "300", **details}])
        owed = 1_000_000
        for n, m in enumerate(between("2031-01", "2031-06")):
            cost = interest(owed, n)
            keep(two, "demo-loan", f"{m}-01", last_day(m), owed, [(f"{m}-03", "Payment received", -30_000, None, "payment"), (f"{m}-28", "Interest", cost, None, hint)])
            owed += cost - 30_000
        approve(two)
        two.save("accounts", [a for a in two.load("accounts") if a["id"] == "demo-loan"])
        systems(two)
        return two

    return go


def loan(home):
    return analysis.loans(dashboard.Page(home), "2031-06")[0]


def test_a_loan_without_a_rate_shows_the_calculated_one(user):
    home = user(rate="skip")
    row = loan(home)
    assert (row["rate"], row["rate_from"]) == ("12", "calculated") and row["ends"] > "2033"
    assert "12% interest, calculated from the interest on the statements" in dashboard._zero(dashboard.Page(home), "2031-06")
    assert not interview.differs(home) and not [g for g in interview.gaps(home) if "rate" in g]
    assert "rate" not in interview.left(home, home.account("demo-loan"))


def test_a_wrong_rate_gives_a_question(user):
    home = user(rate="21")
    [ask] = interview.differs(home)
    assert "you typed an interest rate of 21%" in ask and "about 12%" in ask and "Which one is right?" in ask
    assert loan(home)["rate_from"] == "typed" and "shows about 12%" in dashboard._zero(dashboard.Page(home), "2031-06")
    setup_flow.change_account(home, "demo-loan", "rate", ["keep"])
    assert not interview.differs(home) and loan(home)["rate"] == "21"
    setup_flow.change_account(home, "demo-loan", "rate", ["20"])
    assert interview.differs(home)
    assert "about 12%" in setup_flow.change_account(home, "demo-loan", "rate", ["calculated"])
    assert not interview.differs(home) and loan(home)["rate"] == "12"


def test_a_rate_that_fits_gives_no_question(user):
    home = user(rate="12.3")
    assert not interview.differs(home) and loan(home)["rate"] == "12.3"


def test_months_that_say_different_things_prove_nothing(user):
    home = user(interest=lambda owed, n: owed // (100 if n % 2 else 40), rate="21")
    assert not interview.differs(home)
    with pytest.raises(SidonError, match="do not show enough"):
        setup_flow.change_account(home, "demo-loan", "rate", ["calculated"])


def test_a_larger_payment(user):
    row = loan(user(rate="12"))
    more = row["pay_more"]
    assert more["each_month"] == 3_000 and more["ends"] < row["ends"] and 0 < more["less_interest"] < row["interest_left"]
    # The same calculation with exact steps of 1 month.
    left, paid = row["owed"], 0
    while left > 0:
        paid += left / 100
        left = left * 1.01 - 33_000
    assert abs(row["interest_left"] - paid - more["less_interest"]) <= 1


def test_the_interest_of_a_loan_is_no_regular_bill(user):
    home = user(hint="")
    home.save("rules", {"text": [{"match": "Interest", "category": "Other"}], "lines": {}})
    systems(home)
    page = dashboard.Page(home)
    assert regular.find(page, "2031-06") == []
    assert rates.calculated(home.account("demo-loan"), page.statements) == "12"
