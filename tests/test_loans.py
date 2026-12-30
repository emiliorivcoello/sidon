# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The 2 parts of a loan payment: what lowers the debt, and what is spending. Every name and number is invented."""

from __future__ import annotations

import random

import pytest
from conftest import approve, keep, systems

from sidon import analysis, guess, setup_flow, year
from sidon.dashboard import Page

FEES = "Fees and interest"


@pytest.fixture
def user(two):
    """A user who pays 2,000 each month for a house. 600 of it lowers the debt."""
    setup_flow.add_accounts(two, "mortgage", [{"name": "Home loan", "institution": "Demo Fable Home Loans", "payment": "2000"}])
    return two


def bank(home, *lines, start="2031-06-01", end="2031-06-30", opening=900_000):
    keep(home, "everyday", start, end, opening, list(lines))


def typed(home, account, *balances):
    """The first balance is the start. The user types the others later."""
    (day, amount), *more = balances
    home.update_account(account, opening={"date": day, "amount": amount}, source="manual")
    home.save("balances", sorted([*home.load("balances"), *({"account": account, "date": d, "amount": a} for d, a in more)], key=lambda b: b["date"]))


def run(home):
    """Both systems, which must agree on each line and on why the net worth changed."""
    approve(home)
    guess.fill(home)
    out = systems(home)
    ours, theirs = ({i: {k: x[k] for k in ("text", "flow", "category", "flags", "alone")} for i, x in s["lines"].items()} for s in (out.tracker, out.books))
    assert ours == theirs and out.compared["open"] == [] and out.books["trial_balance"] == 0
    for month, why in out.tracker["changes"].items():
        assert {k: why[k] for k in ("one_side", "no_reason")} == {k: out.books["changes"].get(month, {}).get(k, 0) for k in ("one_side", "no_reason")}
    return out


def flows(result):
    return sorted((x["text"], x["flow"], x["category"]) for x in result.tracker["lines"].values())


def test_the_statement_of_the_loan_shows_only_the_principal(user):
    # The statement prints no day for the principal, so it has the last day of the period.
    bank(user, ("2031-06-03", "Demo Fable Home Loans", -200_000))
    keep(user, "home-loan", "2031-06-01", "2031-06-30", 20_000_000, [("2031-06-30", "Principal", -60_000, "", "payment")])
    result = run(user)
    assert flows(result) == [("Demo Fable Home Loans", -60_000, "Transfer"), ("Demo Fable Home Loans: interest, escrow and fees", -140_000, FEES), ("Principal", 60_000, "Transfer")]
    assert result.tracker["months"]["2031-06"] == {"income": 0, "spending": {FEES: 140_000}} and not any(x["alone"] for x in result.tracker["lines"].values())
    [entry] = [e for e in result.books["entries"] if e["text"] == "Demo Fable Home Loans"]
    assert entry["postings"] == [["Assets:everyday", -200_000], ["Suspense:Transfers", 60_000], ["Expenses:Fees and interest", 140_000]]


def test_the_user_types_the_balance_of_the_loan(user):
    bank(user, ("2031-06-03", "Demo Fable Home Loans", -200_000))
    typed(user, "home-loan", ("2031-05-31", 20_000_000), ("2031-06-30", 19_940_000))
    result = run(user)
    assert result.tracker["months"]["2031-06"] == {"income": 0, "spending": {FEES: 140_000}}
    # Before, the net worth fell by 1,400 without a reason: 2,000 left on 1 side, and 600 came back on the other side.
    why = result.tracker["changes"]["2031-06"]
    assert (why["change"], why["kept"], why["one_side"], why["dates"], why["no_reason"]) == (-140_000, -140_000, 0, 0, 0)


def test_a_typed_balance_that_does_not_show_the_payment_yet(user):
    bank(user, ("2031-06-03", "Demo Fable Home Loans", -200_000), ("2031-06-30", "Demo Fable Home Loans", -200_000))
    bank(user, ("2031-07-05", "Example Foods", -900), start="2031-07-01", end="2031-07-15", opening=500_000)
    typed(user, "home-loan", ("2031-05-31", 20_000_000), ("2031-06-02", 20_000_000), ("2031-07-10", 19_880_000))
    result = run(user)
    # Both payments wait for the balance of July. Each one has its half of the principal.
    assert [x["flow"] for x in result.tracker["lines"].values() if x["text"].startswith("Demo Fable")] == [-60_000, -60_000, -140_000, -140_000]
    assert result.tracker["months"]["2031-06"]["spending"][FEES] == 280_000


@pytest.mark.parametrize("last", [20_000_000, 20_050_000, 19_700_000])
def test_a_balance_that_the_payment_does_not_explain(user, last):
    """The same balance, a debt that grew, and a debt that fell by more than the user paid. Nothing is split."""
    bank(user, ("2031-06-03", "Demo Fable Home Loans", -200_000))
    typed(user, "home-loan", ("2031-05-31", 20_000_000), ("2031-06-30", last))
    [line] = run(user).tracker["lines"].values()
    assert line["flow"] == -200_000


def test_two_payments_share_the_principal_to_the_cent(user):
    bank(user, ("2031-06-03", "Home loan", -100_000), ("2031-06-10", "Home loan", -100_000), ("2031-06-17", "Home loan", -100_001))
    typed(user, "home-loan", ("2031-05-31", 20_000_000), ("2031-06-30", 19_990_000))
    result = run(user)
    parts = [x["flow"] for x in result.tracker["lines"].values() if x["category"] == "Transfer"]
    assert parts == [-3_333, -3_333, -3_334] and result.tracker["months"]["2031-06"]["spending"] == {FEES: 290_001}


def test_a_debt_without_interest(two):
    [debt] = setup_flow.add_accounts(two, "other-debt", [{"name": "Family loan"}])
    bank(two, ("2031-06-03", "Family loan", -5_000))
    typed(two, debt, ("2031-05-31", 90_000), ("2031-06-30", 85_000))
    result = run(two)
    assert flows(result) == [("Family loan", -5_000, "Transfer")] and result.tracker["months"] == {}
    assert not next(iter(result.tracker["lines"].values()))["alone"]


@pytest.mark.parametrize("text, amount, split", [
    ("DEMO-FABLE HOME LOANS 0099", 210_000, True),  # the bank of the loan, also with another amount
    ("ACH mortgage pmt", 200_000, True),  # the usual amount, and the word "mortgage"
    ("ACH mortgage pmt", 190_000, False),  # it can be the mortgage of somebody else
    ("Unknown Place", 200_000, False),  # the amount alone says too little
    ("Payment to Card", 200_000, False),  # the user has an account with this name
    ("Blue card payment", 200_000, False),
])  # fmt: skip
def test_which_payment_is_for_the_loan(user, text, amount, split):
    bank(user, ("2031-06-03", text, -amount))
    typed(user, "home-loan", ("2031-05-31", 20_000_000), ("2031-06-30", 19_940_000))
    assert (len(run(user).tracker["lines"]) == 2) == split


@pytest.mark.parametrize("text, split", [("Example Harbor autopay", False), ("Example Harbor loan pmt", True)])
def test_a_bank_with_the_loan_and_another_account(home, text, split):
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    for kind, name in (("bank", "Everyday"), ("card", "Blue"), ("loan", "Car debt")):
        setup_flow.add_accounts(home, kind, [{"name": name, "institution": "Example Harbor"}])
    bank(home, ("2031-06-03", text, -30_000))
    typed(home, "car-debt", ("2031-05-31", 900_000), ("2031-06-30", 875_000))
    assert (len(run(home).tracker["lines"]) == 2) == split


def test_two_loans_at_one_bank(two):
    ids = setup_flow.add_accounts(two, "loan", [{"name": n, "institution": "Demo Fable", "payment": p} for n, p in (("Car", "300"), ("Studies", "200"))])
    bank(two, ("2031-06-03", "Demo Fable autopay", -30_000), ("2031-06-04", "Demo Fable autopay", -20_000), ("2031-06-05", "Demo Fable autopay", -10_000))
    for loan in ids:
        typed(two, loan, ("2031-05-31", 900_000), ("2031-06-30", 885_000))
    result = run(two)
    # The usual payment shows the loan. The third amount fits none of them, so it stays whole.
    assert sorted(x["flow"] for x in result.tracker["lines"].values()) == [-15_000, -15_000, -15_000, -10_000, -5_000]


def test_a_rule_gives_the_cost_another_category(user):
    bank(user, ("2031-06-03", "Demo Fable Home Loans", -200_000))
    typed(user, "home-loan", ("2031-05-31", 20_000_000), ("2031-06-30", 19_940_000))
    user.save("rules", {"text": [{"match": "Demo Fable Home Loans: interest, escrow", "category": "Transfer"}, {"match": "Demo Fable", "category": "Transfer"}, {"match": "interest, escrow and fees", "category": "Housing"}], "lines": {}})
    assert run(user).tracker["months"]["2031-06"]["spending"] == {"Housing": 140_000}
    # The whole payment as spending is a choice of the user too. Then Sidon does not split it.
    user.save("rules", {"text": [{"match": "Demo Fable", "category": "Housing"}], "lines": {}})
    assert run(user).tracker["months"]["2031-06"]["spending"] == {"Housing": 200_000}


def test_the_cost_does_not_count_2_times_in_the_months_that_the_bank_covers(user):
    bank(user, ("2031-06-03", "Demo Fable Home Loans", -200_000), ("2031-06-09", "Example Foods", -100_000))
    typed(user, "home-loan", ("2031-05-31", 20_000_000), ("2031-06-30", 19_940_000))
    run(user)
    # 6,000 in the bank. Each month needs 1,000 for food and 2,000 for the house.
    [cash] = [f for f in analysis.facts(Page(user), "2031-06") if "bank accounts cover" in f["title"]]
    assert cash["title"] == "Your bank accounts cover 2.0 months"


@pytest.mark.parametrize("seed", range(30))
def test_random_loans(home, seed):
    """The test knows the interest and the escrow of each payment, so it also finds a mistake that both systems make."""
    dice = random.Random(seed)
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "bank", [{"name": "Everyday"}])
    lines, truth, debts = {m: [] for m in ("04", "05", "06")}, dict.fromkeys(("04", "05", "06"), 0), {}
    for n in range(dice.randint(1, 3)):
        [loan] = setup_flow.add_accounts(home, dice.choice(["loan", "mortgage", "other-debt"]), [{"name": f"Debt {'ABC'[n]}"}])
        owed, own, sheets = dice.randrange(500_000, 9_000_000), dice.random() < 0.5, []
        steps = [("2031-03-31", owed)]
        for month, rows in lines.items():
            cost, principal, day = dice.randrange(0, 50_000), dice.randrange(1, 90_000), dice.randint(1, 25)
            rows.append((f"2031-{month}-{day:02d}", f"Debt {'ABC'[n]} payment", -cost - principal))
            truth[month] += cost
            old = debts.get(f"Debt {'ABC'[n]}", (0, 0, 0))
            debts[f"Debt {'ABC'[n]}"] = (old[0] + cost + principal, old[1] + cost, old[2] + principal)
            last = f"2031-{month}-{31 if month == '05' else 30}"
            sheets.append((f"2031-{month}-01", last, owed, [(last if dice.random() < 0.5 else f"2031-{month}-{day + 2:02d}", "Principal", -principal, "", "payment")]))
            owed -= principal
            steps.append((last, owed))
        if own:
            typed(home, loan, *steps)
        else:
            for sheet in sheets:
                keep(home, loan, *sheet)
    have = 5_000_000
    for month, rows in lines.items():
        keep(home, "everyday", f"2031-{month}-01", f"2031-{month}-{31 if month == '05' else 30}", have, sorted(rows))
        have += sum(x[2] for x in rows)
    result = run(home)
    for month, cost in truth.items():
        assert result.tracker["months"].get(f"2031-{month}", {"spending": {}})["spending"].get(FEES, 0) == cost
    for why in result.tracker["changes"].values():
        assert (why["change"], why["one_side"], why["no_reason"]) == (why["kept"], 0, 0)
    # The year adds up each debt: what the user paid, the part that was a cost, and what the debt lost.
    assert {d["name"]: (d["paid"], d["cost"], d["fell"]) for d in year.debts(Page(home), ["2031-04", "2031-05", "2031-06"])} == debts


@pytest.mark.parametrize("usual", [None, "500"])
def test_the_statement_shows_which_loan_of_1_lender_was_paid(two, usual):
    """The text of the bank names only the lender. The second loan starts in May, and nobody pays it before."""
    old, new = setup_flow.add_accounts(two, "loan", [{"name": "Loan 1", "institution": "Example Lender"} | ({"payment": usual} if usual else {}), {"name": "Loan 2", "institution": "Example Lender"}])
    keep(two, "everyday", "2031-03-01", "2031-06-30", 900_000, [
        ("2031-03-05", "Example Lender", -50_000), ("2031-03-20", "Example Lender", -25_000), ("2031-05-05", "Example Lender", -50_000), ("2031-06-05", "Example Lender", -50_000),
        ("2031-06-06", "Example Lender", -40_000), ("2031-06-25", "Example Lender", -9_000)])  # fmt: skip
    keep(two, old, "2031-03-01", "2031-06-30", 2_000_000, [("2031-03-06", "Payment", -30_000), ("2031-03-20", "Extra payment", -25_000), ("2031-05-06", "Payment", -31_000), ("2031-06-06", "Payment", -32_000)])
    keep(two, new, "2031-05-10", "2031-06-30", 1_000_000, [("2031-06-06", "Payment", -28_000)])
    two.update_account(old, opening={"date": "2031-02-28", "amount": 2_000_000})
    result = run(two)
    assert {m: v["spending"][FEES] for m, v in result.tracker["months"].items() if FEES in v["spending"]} == {"2031-03": 20_000, "2031-05": 19_000, "2031-06": 18_000 + 12_000}
    # In June, 2 payments and 2 lines are 1 day apart. Without the usual payment, the sum is right, but nobody knows which loan cost more.
    debts = [(d["name"], d["paid"], d["cost"], d["fell"]) for d in year.debts(Page(two), ["2031-03", "2031-04", "2031-05", "2031-06"])]
    assert usual is None or debts == [("Loan 1", 175_000, 57_000, 118_000), ("Loan 2", 40_000, 12_000, 28_000)]
    assert sum(d[2] for d in debts) == 69_000 and [d[3] for d in debts] == [118_000, 28_000]
    # No loan shows the payment of 25 June yet, so it stays whole.
    [last] = [x for x in result.tracker["lines"].values() if x["date"] == "2031-06-25"]
    assert last["flow"] == -9_000 and not last.get("other")


def test_a_payment_before_the_new_loan_is_for_the_old_one(two):
    """The user types the balance of the old loan. The new one starts at 0 in June, so the payment of May is not for it."""
    old, new = setup_flow.add_accounts(two, "loan", [{"name": n, "institution": "Example Lender"} for n in ("Loan 1", "Loan 2")])
    bank(two, ("2031-05-05", "Example Lender payment", -50_000), start="2031-05-01", end="2031-05-31")
    typed(two, old, ("2031-04-30", 2_000_000), ("2031-05-31", 1_970_000))
    keep(two, new, "2031-06-10", "2031-06-30", 0, [("2031-06-10", "Loan amount", 1_000_000)])
    assert run(two).tracker["months"]["2031-05"]["spending"] == {FEES: 20_000}
