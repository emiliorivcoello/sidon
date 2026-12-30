# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The money of a new loan is not income, and what it pays back is not spending. Every name and number is invented."""

from __future__ import annotations

import re

import pytest
from conftest import keep
from test_loans import FEES, bank, flows, run

from sidon import dashboard, setup_flow
from sidon.home import SidonError


@pytest.fixture
def user(two):
    """A user who already has an old loan, and takes a new one on 10 June."""
    setup_flow.add_accounts(two, "loan", [{"name": "Old loan"}, {"name": "New loan", "institution": "Example Harbor"}])
    keep(two, "everyday", "2031-05-01", "2031-05-31", 900_000, [("2031-05-08", "Example Foods", -1_000)])
    keep(two, "old-loan", "2031-05-01", "2031-05-31", 1_500_000, [])
    return two


def june(result):
    return result.tracker["months"].get("2031-06", {"income": 0, "spending": {}})


def test_the_first_statement_of_the_loan_opens_with_the_whole_debt(user):
    bank(user, ("2031-06-11", "Example Harbor loan proceeds", 2_000_000), opening=899_000)
    keep(user, "new-loan", "2031-06-10", "2031-06-30", 2_000_000, [])
    result = run(user)
    assert june(result) == {"income": 0, "spending": {}}
    [line] = [x for x in result.tracker["lines"].values() if x["text"].startswith("Example Harbor")]
    assert line["category"] == "Transfer" and not line["alone"]
    [entry] = [e for e in result.books["entries"] if e["text"].startswith("Example Harbor")]
    assert entry["postings"] == [["Assets:everyday", 2_000_000], ["Equity:Money of new loans", -2_000_000]]
    page = " ".join(re.sub(r"<[^>]+>", " ", dashboard._ledger(dashboard.Page(user), "2031-06")).split())
    assert "Money of new loans You got it, and the starting balance of the loan has the debt +$20,000.00" in page


@pytest.mark.parametrize(("text", "amount", "category"), [
    ("Deposit 4471", 2_000_000, "Transfer"),  # No clear word, but the amount fits to the last cent.
    ("Deposit 4471", 1_990_000, "Income"),
    ("Example Harbor loan proceeds", 1_960_000, "Transfer"),  # The lender kept a fee.
    ("Example Harbor interest", 1_500, "Income"),  # The name of the lender alone says nothing: it can be a bank too.
])  # fmt: skip
def test_which_deposit_is_the_money_of_the_loan(user, text, amount, category):
    bank(user, ("2031-06-11", text, amount), opening=899_000)
    keep(user, "new-loan", "2031-06-10", "2031-06-30", 2_000_000, [])
    assert (text, amount, category) in flows(run(user))


def test_a_loan_as_old_as_the_other_accounts_is_not_new(user):
    # The user starts with Sidon on 1 May and owes this money already. A deposit of the same amount is chance.
    keep(user, "new-loan", "2031-05-01", "2031-05-31", 300_000, [])
    keep(user, "card", "2031-05-01", "2031-05-31", 0, [])
    bank(user, ("2031-06-02", "Deposit 4471", 300_000), opening=899_000)
    assert june(run(user))["income"] == 300_000


def test_the_new_lender_pays_the_old_one(user):
    bank(user, ("2031-06-08", "Example Foods", -1_000), opening=899_000)
    keep(user, "old-loan", "2031-06-01", "2031-06-30", 1_500_000, [("2031-06-12", "Payoff received", -1_500_000)])
    keep(user, "new-loan", "2031-06-10", "2031-06-30", 0, [("2031-06-10", "Loan amount", 1_550_000)])
    result = run(user)
    spending = june(result)["spending"]
    assert spending.pop(FEES) == 50_000 and sum(spending.values()) == 1_000 and june(result)["income"] == 0
    assert not any(x["alone"] for x in result.tracker["lines"].values())


def test_one_loan_pays_2_accounts_and_the_user(user):
    keep(user, "card", "2031-05-01", "2031-05-31", 400_000, [])
    keep(user, "card", "2031-06-01", "2031-06-30", 400_000, [("2031-06-13", "Payment received from Example Harbor", -400_000)])
    keep(user, "old-loan", "2031-06-01", "2031-06-30", 1_500_000, [("2031-06-12", "Payoff received", -1_500_000)])
    bank(user, ("2031-06-14", "Deposit 4471", 100_000), opening=899_000)
    keep(user, "new-loan", "2031-06-10", "2031-06-30", 0, [("2031-06-10", "New loan", 2_000_000)])
    result = run(user)
    assert june(result) == {"income": 0, "spending": {}} and not any(x["alone"] for x in result.tracker["lines"].values())


@pytest.mark.parametrize("text", ["Loan amount", "Purchase of a car"])
def test_the_lender_pays_a_shop(user, text):
    # No account of the user gets the money. It is not spending yet, and the dashboard asks about it.
    keep(user, "new-loan", "2031-06-10", "2031-06-30", 0, [("2031-06-10", text, 1_550_000)])
    bank(user, opening=899_000)
    result = run(user)
    [line] = [x for x in result.tracker["lines"].values() if x["text"] == text]
    assert line["category"] == "Transfer" and line["alone"] and june(result) == {"income": 0, "spending": {}}


def test_a_fee_that_the_lender_adds_is_spending(user):
    bank(user, opening=899_000)
    keep(user, "old-loan", "2031-06-01", "2031-06-30", 1_500_000, [("2031-06-20", "Late fee", 2_500), ("2031-06-30", "Principal and interest charge", 9_000)])
    assert sum(june(run(user))["spending"].values()) == 11_500


def test_a_loan_deposit_without_an_account_for_the_loan(two):
    # The user did not add the loan to Sidon. The money is still borrowed.
    bank(two, ("2031-06-11", "Example Harbor loan proceeds", 2_000_000), ("2031-06-12", "Example advance salary", 300_000))
    keep(two, "card", "2031-06-01", "2031-06-30", 0, [])
    result = run(two)
    assert june(result)["income"] == 300_000
    assert [x["alone"] for x in result.tracker["lines"].values() if "loan" in x["text"]] == [True]


def test_the_choice_of_the_user_comes_first(user):
    user.save("rules", {"text": [{"match": "proceeds", "category": "Income"}], "lines": {}})
    bank(user, ("2031-06-11", "Example Harbor loan proceeds", 2_000_000), opening=899_000)
    keep(user, "new-loan", "2031-06-10", "2031-06-30", 2_000_000, [])
    assert june(run(user))["income"] == 2_000_000


def test_an_old_loan_that_the_new_one_pays_is_gone_at_once(user):
    """The old loan printed its last balance before the money of the new loan came. The payment after it counts too."""
    keep(user, "everyday", "2031-06-01", "2031-06-30", 899_000, [])
    keep(user, "old-loan", "2031-06-01", "2031-06-20", 1_500_000, [])
    keep(user, "old-loan", "2031-06-21", "2031-07-19", 1_500_000, [("2031-06-28", "Payoff received", -1_500_000)])
    keep(user, "new-loan", "2031-06-27", "2031-07-15", 0, [("2031-06-28", "Loan amount", 1_500_000)])
    result = run(user)
    june = result.tracker["balances"]["2031-06"]
    assert june["old-loan"] == {"amount": 0, "date": "2031-06-20", "later": -1_500_000} and june["new-loan"]["amount"] == 1_500_000
    page = dashboard.Page(user)
    assert page.worth("2031-06") == 899_000 - 1_500_000 == page.worth("2031-05")


@pytest.mark.parametrize("whole", [False, True])
def test_a_new_loan_does_not_hide_the_months_before_it(user, whole):
    """The loan did not exist in May, so it counts as 0. Its money is in the bank, so the net worth of June stays the same."""
    bank(user, ("2031-06-11", "Example Harbor loan proceeds", 2_000_000), opening=899_000)
    keep(user, "new-loan", "2031-06-10", "2031-06-30", *((2_000_000, []) if whole else (0, [("2031-06-10", "Loan amount", 2_000_000)])))
    keep(user, "old-loan", "2031-06-01", "2031-06-30", 1_500_000, [])
    result, page = run(user), dashboard.Page(user)
    assert result.tracker["new"] == ["new-loan"]
    assert page.worth("2031-05") == page.worth("2031-06") == 899_000 - 1_500_000
    assert {k: v for k, v in result.tracker["changes"]["2031-06"].items() if v} == {}
    text = " ".join(re.sub(r"<[^>]+>", " ", dashboard._sheet(page, "2031-05", "2031-04")).split())
    assert "New loan Not open yet" in text


def test_an_account_that_can_be_old_hides_the_months_before_it(user):
    """Nobody knows the balance of the card in May. The page says which account it is, and the user can say that it was new."""
    keep(user, "card", "2031-06-10", "2031-06-30", 5_000, [])
    bank(user, opening=899_000)
    run(user)
    page = dashboard.Page(user)
    assert page.worth("2031-05") is None
    assert "There is no total for May 2031, because Sidon has no balance of Card from that time." in dashboard._worth_card(page, "2031-05")
    with pytest.raises(SidonError, match="yes or no"):
        setup_flow.change_account(user, "card", "new", ["maybe"])
    setup_flow.change_account(user, "card", "new", ["yes"])
    run(user)
    assert dashboard.Page(user).worth("2031-05") == 899_000 - 1_500_000
    setup_flow.change_account(user, "card", "new", ["no"])
    run(user)
    assert dashboard.Page(user).worth("2031-05") is None
