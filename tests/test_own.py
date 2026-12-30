# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Money that goes to a card or a fund of the user, and the last payment of a closed card. Every name and number is invented."""

from __future__ import annotations

import random

import pytest
from conftest import approve, keep, systems

from sidon import cli, guess, intake, monthly, runs, setup_flow
from sidon.books import own as books_own
from sidon.home import SidonError
from sidon.tracker import own as tracker_own


@pytest.fixture
def user(two):
    """A bank account, a card, a card of another bank, and 2 funds."""
    setup_flow.add_accounts(two, "card", [{"name": "Harbor Visa", "institution": "Example Harbor"}])
    setup_flow.add_accounts(two, "investment", [{"name": "Example Invest"}, {"name": "Coins", "institution": "Harbor Coins"}])
    return two


def bank(home, *lines, start="2031-06-01", end="2031-06-30", opening=900_000):
    keep(home, "everyday", start, end, opening, list(lines))


def run(home):
    """Both systems, which must agree on each line, each balance and on why the net worth changed."""
    approve(home)
    guess.fill(home)
    out = systems(home)
    ours, theirs = ({i: {k: x[k] for k in ("account", "text", "flow", "category", "flags", "alone")} for i, x in s["lines"].items()} for s in (out.tracker, out.books))
    assert ours == theirs and out.compared["open"] == [] and out.books["trial_balance"] == 0
    for month, row in out.tracker["balances"].items():
        assert {i: b["amount"] for i, b in row.items()} == out.books["balances"][month]
    assert all(why["no_reason"] == 0 for why in out.tracker["changes"].values())
    return out


NOT_SEEN, NO_RULE = ["other side not seen"], ["no rule"]


@pytest.mark.parametrize("text, change, category, flags", [
    ("Examplecard Bank Payment 570000", -5_000, "Transfer", NOT_SEEN),
    ("EXAMPLECARD EPAY", -5_000, "Transfer", NOT_SEEN),
    ("Examplecard Annual Offer", -5_000, "Uncategorized", NO_RULE),
    ("Giftcard payment", -5_000, "Uncategorized", NO_RULE),
    ("Harbor Visa Auto-Pay", -5_000, "Transfer", NOT_SEEN),
    ("Example Harbor Bill Pay", -5_000, "Transfer", NOT_SEEN),
    ("Example Harbor Beach Chairs", -5_000, "Uncategorized", NO_RULE),
    ("Example Invest", -5_000, "Transfer", NOT_SEEN),
    ("Example Invest", 5_000, "Transfer", NOT_SEEN),
    ("Example Invest dividend", 5_000, "Income", []),
    ("Harbor Coins 7788", -5_000, "Transfer", NOT_SEEN),
    ("Harbor Coins subscription", -5_000, "Uncategorized", NO_RULE),
    ("Card payment to Example Foods", -5_000, "Groceries", []),
    ("Card payment at Demo Fable", -5_000, "Uncategorized", NO_RULE),
    ("Credit card payment to Demo Fable", -5_000, "Transfer", NOT_SEEN),
    ("Card payment 0042", -5_000, "Transfer", NOT_SEEN),
])  # fmt: skip
def test_money_that_stays_with_the_user(user, text, change, category, flags):
    bank(user, ("2031-06-10", text, change))
    [line] = run(user).tracker["lines"].values()
    assert (line["category"], line["flags"]) == (category, flags)


@pytest.mark.parametrize("days", [("10", "10", "10"), ("10", "11", "11"), ("11", "10", "10"), ("08", "10", "10")])
def test_2_equal_amounts_on_1_day(user, days):
    """10.00 goes to each of 2 funds, and 1 statement shows a deposit. The name decides, and not the number of the line."""
    invest, coins, there = days
    bank(user, (f"2031-06-{invest}", "Example Invest", -1_000), (f"2031-06-{coins}", "Harbor Coins", -1_000), (f"2031-06-{coins}", "Sample Kiosk", -1_000))
    keep(user, "example-invest", "2031-06-01", "2031-06-30", 50_000, [(f"2031-06-{there}", "Deposit", 1_000, None, "transfer")])
    lines = {x["text"]: x for x in run(user).tracker["lines"].values()}
    assert not lines["Example Invest"]["alone"] and lines["Harbor Coins"]["alone"] and lines["Sample Kiosk"]["category"] == "Uncategorized"


def test_a_pair_with_a_name_stays(user):
    """2 deposits of 10.00, but only 1 line names the fund. The line without a name takes the other deposit or none."""
    bank(user, ("2031-06-10", "Example Invest", -1_000), ("2031-06-10", "Sample Kiosk", -1_000))
    keep(user, "example-invest", "2031-06-01", "2031-06-30", 50_000, [("2031-06-10", "Deposit", 1_000, None, "transfer")])
    keep(user, "card", "2031-06-01", "2031-06-30", 50_000, [("2031-06-12", "Payment received", -1_000, None, "payment")])
    lines = {(x["account"], x["text"]): x for x in run(user).tracker["lines"].values()}
    assert lines["everyday", "Example Invest"]["other"] == "example-invest" and lines["everyday", "Sample Kiosk"]["other"] == "card"


@pytest.mark.parametrize("text, change, pair", [("Correction", 1, False), ("Correction", 100, True), ("Harbor Visa test", 1, True), ("Transfer", 1, True)])
def test_1_cent_is_no_proof(user, text, change, pair):
    """A correction of 0.01 on a card and 0.01 from another place are equal by chance."""
    bank(user, ("2031-06-10", text, -change))
    keep(user, "harbor-visa", "2031-06-01", "2031-06-30", 50_000, [("2031-06-11", "Small credit", -change, None, "payment")])
    first = next(x for x in run(user).tracker["lines"].values() if x["account"] == "everyday")
    assert (first["category"] == "Transfer" and not first["alone"]) == pair


def test_a_text_that_names_another_account_is_no_pair(user):
    bank(user, ("2031-06-10", "Harbor Coins", -4_000))
    keep(user, "card", "2031-06-01", "2031-06-30", 50_000, [("2031-06-11", "Payment received", -4_000, None, "payment")])
    assert all(x["alone"] for x in run(user).tracker["lines"].values())


@pytest.fixture
def twin(user):
    """2 accounts at 1 bank, so the name of the bank says nothing. The savings account ends in 4321, and the card in 8765."""
    setup_flow.add_accounts(user, "bank", [{"name": "Rainy Days", "institution": "Example Harbor"}])
    user.update_account("rainy-days", details=user.account("rainy-days")["details"] | {"number": "4321"})
    user.update_account("harbor-visa", details=user.account("harbor-visa")["details"] | {"number": "8765"})
    return user


@pytest.mark.parametrize("text", ["Online Transfer To Sav ...4321", "Transfer to xxxx4321", "Online Transfer To Savings", "Transfer to my SAV", "Transfer ending in 4321", "Transfer to Example Harbor Sav \u20264321"])
@pytest.mark.parametrize("payment", ["Example Harbor Retry Pymt A8765", "A payment without a word 77"])
def test_a_text_with_the_last_digits_names_the_account(twin, text, payment):
    """On 1 day, 400.00 goes to savings and 400.00 pays the card. The first text looks more like a transfer than the second one."""
    bank(twin, ("2031-06-10", text, -40_000), ("2031-06-10", payment, -40_000))
    keep(twin, "harbor-visa", "2031-06-01", "2031-06-30", 50_000, [("2031-06-10", "Payment Thank You", -40_000, None, "payment")])
    keep(twin, "rainy-days", "2031-06-01", "2031-06-30", 50_000, [("2031-06-10", "Online Transfer From Chk ...1111", 40_000)])
    result = run(twin)
    lines = {x["text"]: x for x in result.tracker["lines"].values()}
    assert (lines[text]["other"], lines[payment]["other"]) == ("rainy-days", "harbor-visa") and result.tracker["months"] == {}


def test_the_last_digits_are_enough_for_the_last_payment_of_a_card(twin):
    """The bank has 3 accounts of the user, so its name says nothing. The last statement of the card ends before the payment."""
    bank(twin, ("2031-06-30", "Payment To Example Harbor Card Ending IN 8765", -5_000))
    keep(twin, "harbor-visa", "2031-05-29", "2031-06-28", 0, [("2031-06-05", "Example Foods", 5_000)])
    result = run(twin)
    assert result.tracker["months"]["2031-06"] == {"income": 0, "spending": {"Groceries": 5_000}}
    twin.update_account("harbor-visa", closed="2031-06-30")
    result = run(twin)
    assert result.tracker["balances"]["2031-06"]["harbor-visa"]["amount"] == 0 and result.tracker["months"]["2031-06"]["spending"] == {"Groceries": 5_000}


def test_money_for_savings_never_pays_a_card(twin):
    """The statement of the savings account is not there. So the transfer waits for it, and the payment gets the card."""
    bank(twin, ("2031-06-10", "Online Transfer To Sav ...4321", -40_000), ("2031-06-11", "Example Harbor Retry Pymt A8765", -40_000))
    keep(twin, "harbor-visa", "2031-06-01", "2031-06-30", 50_000, [("2031-06-10", "Payment Thank You", -40_000, None, "payment")])
    lines = {x["text"]: x for x in run(twin).tracker["lines"].values()}
    assert lines["Online Transfer To Sav ...4321"]["alone"] and not lines["Example Harbor Retry Pymt A8765"]["alone"]


@pytest.mark.parametrize("text", ["Transfer 4321", "Transfer to xxxx1111", "Transfer to loan 9999", "Payment from checking 0042"])
def test_other_digits_say_nothing(twin, text):
    """A number that is not of an account of the user can be the old number of a card, or the number of the payment."""
    bank(twin, ("2031-06-10", text, -40_000))
    keep(twin, "harbor-visa", "2031-06-01", "2031-06-30", 50_000, [("2031-06-10", "Payment Thank You", -40_000, None, "payment")])
    assert not any(x["alone"] for x in run(twin).tracker["lines"].values())


def test_a_rule_of_the_user_wins_over_the_digits(twin):
    bank(twin, ("2031-06-10", "Transfer To Sav ...4321", -40_000))
    keep(twin, "harbor-visa", "2031-06-01", "2031-06-30", 50_000, [("2031-06-10", "Payment Thank You", -40_000, None, "payment")])
    assert cli.main(["rule", "Transfer To Sav", "--account", "harbor-visa"]) == 0
    assert not any(x["alone"] for x in run(twin).tracker["lines"].values())


def test_both_systems_find_the_same_digits():
    """Each system has its own code for this. Here, 20,000 random texts go through both."""
    dice = random.Random(7)
    parts = ["Sav", "SAVINGS", "card", "...", "..", "x", "xx", "XXXX", "*", "**", "\u2022", "\u2026", "#", ":", " ", " ", " ", "4321", "987", "20310612", "12", "ending in", "ending", "to", "/", "A", "-", "acct"]
    found = 0
    for _ in range(20_000):
        text = "".join(dice.choice(parts) for _ in range(dice.randint(2, 7)))
        first = {m["digits"] for m in tracker_own.LAST_DIGITS.finditer(text)}
        assert first == books_own.digits(text), text
        found += bool(first)
    assert found > 2_000


def closed(home, account="harbor-visa", closing=5_000, day="2031-06-30"):
    """A card whose last statement ends on 28 June with 50.00. The user says that it is closed."""
    keep(home, account, "2031-05-29", "2031-06-28", 0, [("2031-06-05", "Example Foods", closing)])
    home.update_account(account, closed=day)


@pytest.mark.parametrize("text, paid", [
    ("Payment To Harbor Visa", 5_000), ("Example Harbor Autopay", 5_000), ("Bill payment 0042", 5_000), ("Credit card payment", 5_000), ("Payment To Harbor Visa", 4_000),
])  # fmt: skip
def test_the_last_payment_of_a_closed_card(user, text, paid):
    bank(user, ("2031-06-30", text, -paid))
    closed(user)
    result = run(user)
    assert result.tracker["balances"]["2031-06"]["harbor-visa"]["amount"] == 5_000 - paid
    assert result.tracker["months"]["2031-06"] == {"income": 0, "spending": {"Groceries": 5_000}}
    assert bool([m for m in intake.coverage(user) if m["type"] == "closed"]) == (paid != 5_000)


@pytest.mark.parametrize("text, day, amount", [("Payment 0042", "2031-06-30", 4_000), ("Sample Kiosk", "2031-06-30", 5_000), ("Payment To Harbor Visa", "2031-06-20", 5_000)])
def test_not_the_last_payment(user, text, day, amount):
    """Another amount without the name, a purchase, and a payment that the last statement would show."""
    bank(user, (day, text, -amount))
    closed(user)
    assert run(user).tracker["balances"]["2031-06"]["harbor-visa"]["amount"] == 5_000


def test_an_open_card_waits_for_its_statement(user):
    bank(user, ("2031-06-30", "Payment To Harbor Visa", -5_000))
    closed(user)
    user.update_account("harbor-visa", closed=None)
    assert run(user).tracker["balances"]["2031-06"]["harbor-visa"]["amount"] == 5_000


def test_the_last_money_of_a_closed_bank_account(user):
    setup_flow.add_accounts(user, "bank", [{"name": "Old Savings"}])
    bank(user, ("2031-07-02", "Transfer 0099", 70_000), start="2031-06-01", end="2031-07-15")
    keep(user, "old-savings", "2031-06-01", "2031-06-30", 70_000, [])
    user.update_account("old-savings", closed="2031-07-01")
    result = run(user)
    assert [result.tracker["balances"][m]["old-savings"]["amount"] for m in ("2031-06", "2031-07")] == [70_000, 0]
    assert result.tracker["changes"]["2031-07"]["change"] == 0


def test_the_user_puts_a_closed_card_at_0(user, capsys):
    """Nobody sees who paid it. The user can say that nothing is left, and the ledger shows it as money with 1 side."""
    bank(user)
    with pytest.raises(SidonError, match="uses statements"):
        setup_flow.type_balance(user, "harbor-visa", "0", "2031-07-01")
    closed(user)
    run(user)
    [ask] = [m["text"] for m in intake.coverage(user) if m["type"] == "closed"]
    assert "Harbor Visa" in ask and "$50.00" in ask
    for amount, day in (("5", "2031-07-01"), ("0", "2031-06-28")):
        with pytest.raises(SidonError):
            setup_flow.type_balance(user, "harbor-visa", amount, day)
    assert cli.main(["balance", "harbor-visa", "0", "2031-07-01"]) == 0
    result = run(user)
    assert [result.tracker["balances"][m]["harbor-visa"]["amount"] for m in ("2031-06", "2031-07")] == [5_000, 0]
    assert result.tracker["changes"]["2031-07"]["one_side"] == 5_000 and result.tracker["months"].keys() == {"2031-06"}
    assert not [m for m in intake.coverage(user) if m["type"] == "closed"]
    # The statement of July shows the payment. So it counts, and the typed 0 does not.
    keep(user, "harbor-visa", "2031-06-29", "2031-07-19", 5_000, [("2031-07-03", "Payment received", -5_000, None, "payment")])
    assert "+closed" not in "".join(run(user).tracker["lines"])


def test_the_last_payment_of_a_closed_loan(user):
    """The last statement says that 300.00 is left. The user pays 302.00 and the loan is gone, so 2.00 is interest."""
    setup_flow.add_accounts(user, "loan", [{"name": "Car Loan"}])
    bank(user, ("2031-07-02", "Car Loan payment", -30_200), start="2031-06-01", end="2031-07-15")
    keep(user, "car-loan", "2031-06-01", "2031-06-28", 60_000, [("2031-06-03", "Payment", -30_000, None, "payment")])
    user.update_account("car-loan", closed="2031-07-02")
    setup_flow.type_balance(user, "car-loan", "0", "2031-07-02")
    result = run(user)
    assert result.tracker["balances"]["2031-07"]["car-loan"]["amount"] == 0
    assert result.tracker["months"]["2031-07"] == {"income": 0, "spending": {"Fees and interest": 200}} and result.tracker["changes"]["2031-07"]["one_side"] == 0


def test_closed_needs_a_day(user):
    bank(user)
    closed(user)
    with pytest.raises(SidonError, match="closed 2031-06-17"):
        monthly.answer(user, "2031-06", {"harbor-visa": "closed"})


@pytest.mark.parametrize("seed", range(40))
def test_random_names(home, seed):
    """The test knows where each payment went, so it also finds a mistake that both systems make."""
    dice = random.Random(seed)
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "bank", [{"name": "Everyday"}])
    names = ["Harbor Visa", "Fable Card", "Demo Invest", "Sample Coins"]
    setup_flow.add_accounts(home, "card", [{"name": n} for n in names[:2]])
    setup_flow.add_accounts(home, "investment", [{"name": n} for n in names[2:]])
    ids = [n.lower().replace(" ", "-") for n in names]
    out, there, goal = [], {i: [] for i in ids}, {}
    for day in range(1, 26, 4):
        amount = dice.choice([500, 1_000])
        for n in dice.sample(range(4), dice.randint(1, 4)):
            shown = dice.random() < 0.7
            text = f"{names[n]} payment {day}{n}"
            out.append((f"2031-06-{day:02d}", text, -amount))
            goal[text] = (ids[n], shown)
            if shown:
                side = -1 if n < 2 else 1
                there[ids[n]].append((f"2031-06-{day + dice.randint(0, 1):02d}", "Received", side * amount, None, "payment" if n < 2 else "transfer"))
    dice.shuffle(out)
    keep(home, "everyday", "2031-06-01", "2031-06-30", 9_000_000, sorted(out, key=lambda x: x[0]))
    for i, lines in there.items():
        keep(home, i, "2031-06-01", "2031-06-30", 200_000, lines)
    result = run(home)
    lines = {x["text"]: x for x in result.tracker["lines"].values() if x["account"] == "everyday"}
    assert result.tracker["months"] == {}
    for text, (account, _) in goal.items():
        assert lines[text].get("other") in (None, account)
    seen = sum(shown for _, shown in goal.values())
    assert sum(not x["alone"] for x in lines.values()) == seen


def test_the_refresh_keeps_a_closed_card_quiet(user):
    bank(user, ("2031-06-30", "Payment To Harbor Visa", -5_000))
    closed(user)
    approve(user)
    runs.run_both(user, "refresh")
    assert not [m for m in intake.coverage(user) if m["type"] == "closed"]
