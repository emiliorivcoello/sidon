# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The tracker method: which line counts, in which month, and as what."""

from __future__ import annotations

import pytest
from conftest import approve, keep, systems

from sidon import guess, setup_flow
from sidon.tracker import engine


def add(home, kind, name, **more):
    return setup_flow.add_accounts(home, kind, [{"name": name, "source": "statements", **more}])[0]


def rules(home, **text):
    home.save("rules", {"text": [{"match": k.replace("_", " "), "category": v} for k, v in text.items()], "lines": {}})


def run(home):
    approve(home)
    return engine.run(home)


def category(result, text):
    return next(x["category"] for x in result["lines"].values() if x["text"] == text)


def test_a_purchase_counts_in_the_month_of_the_purchase(two):
    # A card that closes on the 17th. The shop charged the card on 31 May, the bank wrote it down on 2 June.
    rules(two, Demo_Foods="Groceries")
    keep(two, "card", "2031-05-18", "2031-06-17", 10_000, [("2031-05-31", "Demo Foods", 4_000, "2031-06-02"), ("2031-06-05", "Demo Foods", 1_500)])
    result = run(two)
    assert result["months"] == {"2031-05": {"income": 0, "spending": {"Groceries": 4_000}}, "2031-06": {"income": 0, "spending": {"Groceries": 1_500}}}
    assert result["balances"]["2031-06"]["card"] == {"amount": 15_500, "date": "2031-06-17"}


def test_a_refund_lowers_spending(two):
    rules(two, Demo_Foods="Groceries")
    keep(two, "card", "2031-06-01", "2031-06-30", 0, [("2031-06-03", "Demo Foods", 5_000), ("2031-06-09", "Demo Foods refund", -2_000)])
    keep(two, "everyday", "2031-06-01", "2031-06-30", 0, [("2031-06-20", "Demo Foods", 500)])
    assert run(two)["months"]["2031-06"] == {"income": 0, "spending": {"Groceries": 2_500}}


def test_interest_and_fees(two):
    loan = add(two, "loan", "Car loan")
    keep(two, "everyday", "2031-06-01", "2031-06-30", 0, [
        ("2031-06-02", "Earned", 70, "", "interest"), ("2031-06-03", "Paper", -300, "", "fee"), ("2031-06-09", "Paper back", 300, "", "fee")])  # fmt: skip
    keep(two, "card", "2031-06-01", "2031-06-30", 0, [("2031-06-04", "Charge", 900, "", "interest"), ("2031-06-08", "Charge back", -400, "", "interest")])
    keep(two, loan, "2031-06-01", "2031-06-30", 80_000, [("2031-06-04", "Charge", 1_000, "", "interest")])
    # Money back for a fee or for interest on a debt lowers the cost. It is not income.
    assert run(two)["months"]["2031-06"] == {"income": 70, "spending": {"Fees and interest": 1_500}}


@pytest.mark.parametrize("kind, there, here", [
    ("card", "Sample Juniper Card payment", "Payment received"),
    ("loan", "Demo Fable Home Loans", "Received"),
    ("mortgage", "Demo Fable Home Loans", "Received"),
    ("other-debt", "Friend", "Back"),
    ("bank", "Transfer to savings", "From everyday"),
    ("bank", "To savings", "Transfer from everyday"),
])  # fmt: skip
@pytest.mark.parametrize("late", [0, 3, 5])
def test_a_move_between_own_accounts_is_not_spending(two, kind, there, here, late):
    other = add(two, kind, "Other")
    keep(two, "everyday", "2031-06-01", "2031-06-30", 90_000, [("2031-06-10", there, -7_000)])
    keep(two, other, "2031-06-01", "2031-06-30", 50_000, [(f"2031-06-{10 + late}", here, 7_000 if kind == "bank" else -7_000)])
    result = run(two)
    assert {x["category"] for x in result["lines"].values()} == {"Transfer"}
    assert not any(x["flags"] for x in result["lines"].values()) and result["months"] == {}


def test_a_new_loan_is_not_income(two):
    loan = add(two, "loan", "Car loan")
    keep(two, "everyday", "2031-06-01", "2031-06-30", 0, [("2031-06-10", "Sample Lender", 500_000)])
    keep(two, loan, "2031-06-01", "2031-06-30", 0, [("2031-06-09", "Paid out", 500_000)])
    assert run(two)["months"] == {}


def test_a_move_with_1_statement_only(two):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 90_000, [("2031-06-10", "CARD-PAYMENT 123", -7_000)])
    line = next(iter(run(two)["lines"].values()))
    assert (line["category"], line["flags"]) == ("Transfer", ["other side not seen"])


def test_two_equal_moves_on_one_day(two):
    add(two, "bank", "Savings")
    keep(two, "everyday", "2031-06-01", "2031-06-30", 90_000, [("2031-06-10", "Transfer to savings", -7_000)] * 2)
    keep(two, "savings", "2031-06-01", "2031-06-30", 0, [("2031-06-10", "From everyday", 7_000), ("2031-06-12", "From everyday", 7_000)])
    result = run(two)
    assert len(result["lines"]) == 4 and result["months"] == {}


def test_two_equal_moves_that_cross(two):
    # The nearest pair is the second move out and the first move in. The other 2 halves are 6 days apart.
    add(two, "bank", "Savings")
    keep(two, "everyday", "2031-06-01", "2031-06-30", 90_000, [("2031-06-10", "Transfer to savings", -7_000), ("2031-06-13", "Transfer to savings", -7_000)])
    keep(two, "savings", "2031-06-01", "2031-06-30", 0, [("2031-06-13", "From everyday", 7_000), ("2031-06-16", "From everyday", 7_000)])
    assert run(two)["months"] == {}


def test_a_purchase_does_not_hide_behind_a_card_payment(two):
    # The purchase has the same amount, and it is on the same day as the payment on the card.
    keep(two, "everyday", "2031-06-01", "2031-06-30", 90_000, [("2031-06-10", "Card payment", -7_000), ("2031-06-11", "Demo Noodle Bar", -7_000)])
    keep(two, "card", "2031-06-01", "2031-06-30", 7_000, [("2031-06-11", "Payment received", -7_000)])
    result = run(two)
    assert category(result, "Demo Noodle Bar") == "Uncategorized" and category(result, "Card payment") == "Transfer"


@pytest.fixture
def pair(two):
    """What both systems say about 2 lines with the same amount, on 2 accounts of the user."""

    def check(out, came, late=2, kind="bank", name="Rainy day"):
        other = add(two, kind, name)
        keep(two, "everyday", "2031-06-01", "2031-06-30", 90_000, [("2031-06-10", out, -7_000)])
        keep(two, other, "2031-06-01", "2031-06-30", 50_000, [(f"2031-06-{10 + late}", came, 7_000 if kind == "bank" else -7_000)])
        approve(two)
        guess.fill(two)
        found = systems(two)
        assert found.compared["open"] == []
        ours, theirs = ({x["text"]: (x["category"], x["flags"], x["alone"]) for x in r["lines"].values()} for r in (found.tracker, found.books))
        assert ours == theirs
        return ours[out], ours[came], found.tracker["months"].get("2031-06", {"income": 0, "spending": {}})

    return check


MOVE = ("Transfer", [], False)


@pytest.mark.parametrize("out, came, kind", [
    ("Example Foods", "Transfer from a friend", "bank"),
    ("Demo Noodle Bar", "Payment received", "card"),  # Somebody else paid the card, or an account that is not in Sidon.
])  # fmt: skip
def test_a_purchase_is_not_half_of_a_move(pair, out, came, kind):
    first, second, month = pair(out, came, kind=kind)
    assert sum(month["spending"].values()) == 7_000 and second == ("Transfer", ["other side not seen"], True)
    assert first[1:] == ([], False)


def test_a_salary_is_not_half_of_a_move(pair):
    first, second, month = pair("Transfer to a friend", "Sample Payroll")
    assert first == ("Transfer", ["other side not seen"], True) and second == ("Income", [], False) and month["income"] == 7_000


def test_a_move_that_only_1_side_shows_is_a_question(pair):
    first, second, _ = pair("Unknown Place", "Transfer from a friend")
    assert first == ("Transfer", ["only the other side looks like a transfer"], False) and second == MOVE


@pytest.mark.parametrize("out, came, name", [
    ("Transfer to rainy-day", "Incoming funds", "Rainy day"),  # The text names the other account.
    ("Transfer 11", "Transfer 12", "Rainy day"),
])  # fmt: skip
@pytest.mark.parametrize("late", [6, 10])
def test_a_slow_move(pair, out, came, name, late):
    assert pair(out, came, late=late, name=name)[:2] == (MOVE, MOVE)


@pytest.mark.parametrize("came, late", [("Transfer 12", 11), ("Incoming funds", 6)])
def test_too_late_or_not_clear(pair, came, late):
    assert pair("Transfer 11", came, late=late)[0] == ("Transfer", ["other side not seen"], True)


def test_the_near_move_comes_before_the_slow_one(two):
    add(two, "bank", "Savings")
    keep(two, "everyday", "2031-06-01", "2031-06-30", 90_000, [("2031-06-03", "Transfer to savings", -7_000), ("2031-06-10", "Transfer to savings", -7_000)])
    keep(two, "savings", "2031-06-01", "2031-06-30", 0, [("2031-06-11", "From everyday", 7_000)])
    approve(two)
    for result in systems(two).tracker, systems(two).books:
        assert [x["date"] for x in result["lines"].values() if x["alone"]] == ["2031-06-03"]


@pytest.mark.parametrize("text, category, flags", [
    ("Example Foods refund", "Groceries", []), ("Unknown Place REFUND", "Uncategorized", ["no rule"]),
    ("Tax refund", "Income", []), ("Example Foods", "Income", ["no rule"]),
])  # fmt: skip
def test_a_shop_sends_money_back(two, text, category, flags):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 90_000, [("2031-06-10", text, 500)])
    approve(two)
    guess.fill(two)
    found = systems(two)
    for result in found.tracker, found.books:
        assert [(x["category"], x["flags"]) for x in result["lines"].values()] == [(category, flags)]
    assert found.compared["open"] == [] and found.tracker["months"]["2031-06"]["income"] == (500 if category == "Income" else 0)


def test_the_longest_rule_wins_and_a_line_rule_beats_it(two):
    keep(two, "card", "2031-06-01", "2031-06-30", 0, [("2031-06-03", "Demo Foods Cafe", 100), ("2031-06-04", "Demo Foods Cafe 2", 100)])
    line = next(i for i, x in run(two)["lines"].items() if x["text"].endswith("2"))
    two.save("rules", {"text": [{"match": "demo foods", "category": "Groceries"}, {"match": "FOODS CAFE", "category": "Other"},
                                {"match": "Demo Foods Cafe", "category": "Eating out"}], "lines": {line: "Travel"}})  # fmt: skip
    assert engine.run(two)["months"]["2031-06"]["spending"] == {"Eating out": 100, "Travel": 100}


def test_the_value_of_an_investment_is_not_income(two):
    fund = add(two, "investment", "Fund")
    keep(two, fund, "2031-06-01", "2031-06-30", 100_000, [("2031-06-05", "Dividend", 900)], closing=112_000)
    result = run(two)
    assert result["months"] == {} and result["balances"]["2031-06"][fund]["amount"] == 112_000


# Overlapping statements. Each line counts once, and no line gets lost.

DAYS = [(f"2031-06-{d:02d}", f"Shop {d}", 100 + d) for d in range(1, 31)]


def cut(first, last):
    return [x for x in DAYS if first <= int(x[0][8:]) <= last]


@pytest.mark.parametrize("files", [
    [(1, 20), (15, 25), (22, 30)],  # B joins A and C.
    [(1, 30), (5, 10), (8, 20)],  # A holds B and C.
    [(1, 12), (10, 22), (20, 30)],  # A chain.
    [(1, 10), (1, 20), (1, 30)],  # Each file starts on the same day.
    [(1, 15), (15, 30)],  # 1 day in common.
    [(1, 14), (10, 18), (12, 30)],  # B and C cover the same end of A.
])  # fmt: skip
@pytest.mark.parametrize("running", [False, True])
def test_overlapping_statements_count_each_line_once(two, files, running):
    for first, last in files:
        opening = sum(x[2] for x in cut(1, first - 1))
        keep(two, "card", f"2031-06-{first:02d}", f"2031-06-{last:02d}", opening, cut(first, last), running=running)
    result = run(two)
    assert sorted(x["text"] for x in result["lines"].values()) == sorted(x[1] for x in DAYS)
    assert result["months"]["2031-06"]["spending"] == {"Uncategorized": sum(x[2] for x in DAYS)}


def test_equal_lines_stay_apart(two):
    """2 bus rides of the same price on 1 day, and the statement ends between them."""
    ride = ("2031-06-17", "Sample Bus", 250)
    keep(two, "card", "2031-05-18", "2031-06-17", 0, [(*ride, "2031-06-17")])
    keep(two, "card", "2031-06-18", "2031-07-17", 250, [(*ride, "2031-06-18")])
    result = run(two)
    assert len(result["lines"]) == 2  # They had the same id, and the second one replaced the first one.
    assert result["months"]["2031-06"]["spending"] == {"Uncategorized": 500}


def test_a_file_from_the_middle_of_a_day(two):
    """The user downloads a file at noon. The next file starts on that day and has the evening too."""
    keep(two, "everyday", "2031-06-01", "2031-06-10", 1_000, [("2031-06-04", "Shop", -100), ("2031-06-10", "Noon", -200)])
    keep(two, "everyday", "2031-06-10", "2031-06-30", 900, [("2031-06-10", "Noon", -200), ("2031-06-10", "Evening", -300)])
    result = run(two)
    assert sorted(x["text"] for x in result["lines"].values()) == ["Evening", "Noon", "Shop"]


def test_a_pdf_and_a_csv_of_the_same_month(two):
    """The CSV has another text and only the day of the posting."""
    keep(two, "card", "2031-06-01", "2031-06-30", 0, [("2031-06-03", "Demo Foods", 500, "2031-06-05"), ("2031-06-30", "Late", 700)])
    keep(two, "card", "2031-06-03", "2031-07-09", 0, [("2031-06-05", "DEMO FOODS CITY", 500), ("2031-06-30", "LATE CITY", 700), ("2031-07-02", "NEW CITY", 900)], running=True)
    result = run(two)
    assert sum(sum(m["spending"].values()) for m in result["months"].values()) == 2_100 and len(result["lines"]) == 3


def test_lines_before_the_starting_balance_do_not_count(two):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 1_000, [("2031-06-04", "Before", -100), ("2031-06-20", "After", -200)])
    two.update_account("everyday", opening={"date": "2031-06-10", "amount": 900})
    result = engine.run(two)
    assert [x["text"] for x in result["lines"].values()] == ["After"]
    assert list(result["balances"]) == ["2031-06"] and result["balances"]["2031-06"]["everyday"]["amount"] == 700


def test_nothing_to_do(home):
    assert engine.run(home) == {"balances": {}, "months": {}, "new": [], "changes": {}, "portfolio": {}, "lines": {}}


@pytest.mark.parametrize("account, text, category, flags", [
    ("card", "EXAMPLE MOBILE*AUTO PAY SHELBY", "Uncategorized", ["no rule"]),  # A purchase on a card is spending.
    ("card", "EXAMPLE FIBER AUTOPAY", "Utilities", []),
    ("card", "Balance transfer from another card", "Transfer", ["other side not seen"]),
    ("everyday", "EXAMPLE FIBER AUTOPAY", "Utilities", []),  # The words say what the bank account paid for.
    ("everyday", "SAMPLE CARD AUTOPAY", "Transfer", ["other side not seen"]),
    ("everyday", "EXAMPLE FIBER CREDIT CARD AUTOPAY", "Transfer", ["other side not seen"]),
])  # fmt: skip
def test_auto_pay_is_not_always_a_transfer(two, account, text, category, flags):
    keep(two, account, "2031-06-01", "2031-06-30", 500_000, [("2031-06-05", text, 8_000 if account == "card" else -8_000)])
    approve(two)
    guess.fill(two)
    result = systems(two)
    for system in (result.tracker, result.books):
        [line] = system["lines"].values()
        assert (line["category"], line["flags"], line["flow"]) == (category, flags, -8_000)


def test_auto_pay_with_both_sides_is_a_transfer(two):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 500_000, [("2031-06-05", "EXAMPLE FIBER AUTOPAY", -8_000)])
    keep(two, "card", "2031-06-01", "2031-06-30", 20_000, [("2031-06-06", "AUTOPAY THANK YOU", -8_000)])
    approve(two)
    guess.fill(two)
    result = systems(two)
    assert {x["category"] for x in [*result.tracker["lines"].values(), *result.books["lines"].values()]} == {"Transfer"} and result.compared["items"] == []
