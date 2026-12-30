# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Money that goes to an account that shows only its value. Every name and number is invented."""

from __future__ import annotations

import random

import pytest
from conftest import approve, keep, systems

from sidon import cli, guess, setup_flow
from sidon.dashboard import Page
from sidon.home import read_json


@pytest.fixture
def user(two):
    setup_flow.add_accounts(two, "investment", [{"name": "Demo Fund"}])
    return two


def bank(home, *lines, account="everyday", opening=900_000):
    keep(home, account, "2031-06-01", "2031-06-30", opening, list(lines))


def typed(home, account, *balances):
    """The first balance is the start. The user types the others later."""
    (day, amount), *more = balances
    home.update_account(account, opening={"date": day, "amount": amount}, source="manual")
    home.save("balances", sorted([*home.load("balances"), *({"account": account, "date": d, "amount": a} for d, a in more)], key=lambda b: b["date"]))


def rule(home, text, account):
    rules = home.load("rules")
    home.save("rules", rules | {"text": [*rules["text"], {"match": text, "category": "Transfer", "account": account}]})


def run(home):
    """Both systems, which must agree on each line and on why the net worth changed."""
    approve(home)
    guess.fill(home)
    out = systems(home)
    ours, theirs = ({i: {k: x[k] for k in ("account", "text", "flow", "category", "flags", "alone")} for i, x in s["lines"].items()} for s in (out.tracker, out.books))
    assert ours == theirs and out.compared["open"] == [] and out.books["trial_balance"] == 0
    return out


def test_the_user_says_where_the_money_went(user):
    """500 goes to a fund. The user types 10,000 before and 10,550 after. So 50 is growth, and not 550."""
    bank(user, ("2031-06-10", "ACH 7788 Sample Brokers", -50_000))
    typed(user, "demo-fund", ("2031-05-31", 1_000_000), ("2031-06-30", 1_055_000))
    before = run(user)
    assert before.tracker["portfolio"]["2031-06"]["demo-fund"]["growth"] is None and before.tracker["changes"]["2031-06"]["value"] == 55_000
    rule(user, "Sample Brokers", "demo-fund")
    result = run(user)
    assert result.tracker["portfolio"]["2031-06"]["demo-fund"] == {"value": 1_055_000, "put_in": 1_050_000, "growth": 5_000}
    assert result.books["growth"]["demo-fund"]["2031-06"] == 5_000 and result.tracker["months"] == {}
    why = result.tracker["changes"]["2031-06"]
    assert (why["change"], why["value"], why["one_side"], why["no_reason"]) == (5_000, 5_000, 0, 0)
    assert "growth" in Page(user).portfolio("2031-06")


@pytest.mark.parametrize("text, there", [
    ("Transfer to Demo Fund", True), ("DEMO-FUND TRANSFER 0099", True),
    ("Demo Fund", False),  # the name alone does not say that it is a transfer
    ("Transfer 0099", False),
])  # fmt: skip
def test_a_transfer_that_names_the_fund(user, text, there):
    bank(user, ("2031-06-10", text, -50_000))
    typed(user, "demo-fund", ("2031-05-31", 1_000_000), ("2031-06-30", 1_055_000))
    assert (len(run(user).tracker["lines"]) == 2) == there


def test_money_that_comes_back_from_the_fund(user):
    bank(user, ("2031-06-10", "Sample Brokers", 50_000))
    typed(user, "demo-fund", ("2031-05-31", 1_000_000), ("2031-06-30", 960_000))
    rule(user, "Sample Brokers", "demo-fund")
    result = run(user)
    assert result.tracker["portfolio"]["2031-06"]["demo-fund"]["growth"] == 10_000 and result.tracker["months"] == {}


def test_a_statement_that_prints_only_the_value(user):
    bank(user, ("2031-06-10", "Sample Brokers", -50_000))
    keep(user, "demo-fund", "2031-06-01", "2031-06-30", 1_000_000, [], closing=1_055_000)
    rule(user, "Sample Brokers", "demo-fund")
    assert run(user).tracker["portfolio"]["2031-06"]["demo-fund"]["growth"] == 5_000


def test_a_statement_that_shows_its_moves_needs_no_help(user):
    """The fund got 495. Sidon does not know why, so it does not add 500 to it too."""
    bank(user, ("2031-06-10", "Sample Brokers", -50_000))
    keep(user, "demo-fund", "2031-06-01", "2031-06-30", 1_000_000, [("2031-06-11", "Received", 49_500, "", "transfer")], closing=1_055_000)
    rule(user, "Sample Brokers", "demo-fund")
    result = run(user)
    assert len(result.tracker["lines"]) == 2 and all(x["alone"] for x in result.tracker["lines"].values())


def test_a_transfer_after_the_last_value(user):
    bank(user, ("2031-06-20", "Transfer to Demo Fund", -50_000))
    typed(user, "demo-fund", ("2031-05-31", 1_000_000), ("2031-06-15", 1_004_000))
    result = run(user)
    # The value of 15 June does not have the 500 yet. The ledger adds it, and the tracker waits for the next value.
    assert result.tracker["balances"]["2031-06"]["demo-fund"]["amount"] == 1_004_000 and result.books["balances"]["2031-06"]["demo-fund"] == 1_054_000
    assert [i["why"] for i in result.compared["items"]] == ["timing"]
    assert result.tracker["portfolio"]["2031-06"]["demo-fund"]["growth"] == result.books["growth"]["demo-fund"]["2031-06"] == 4_000


def test_the_first_value_holds_the_money_of_the_days_before(user):
    bank(user, ("2031-06-10", "Transfer to Demo Fund", -50_000))
    typed(user, "demo-fund", ("2031-06-15", 1_000_000), ("2031-06-30", 1_002_000))
    [line] = run(user).tracker["lines"].values()
    assert line["alone"]


def test_the_rule_chooses_between_2_accounts(two):
    """2 accounts get the same amount in the same week. Without the rule, the nearest day wins."""
    for name in ("Blue savings", "Green savings"):
        setup_flow.add_accounts(two, "bank", [{"name": name}])
    bank(two, ("2031-06-10", "Transfer 0099", -7_000))
    bank(two, ("2031-06-10", "Incoming transfer", 7_000), account="blue-savings")
    bank(two, ("2031-06-12", "Incoming transfer", 7_000), account="green-savings")
    rule(two, "0099", "green-savings")
    assert {x["account"]: x["alone"] for x in run(two).tracker["lines"].values()} == {"everyday": False, "blue-savings": True, "green-savings": False}


def test_the_rule_names_the_loan(two):
    setup_flow.add_accounts(two, "loan", [{"name": "Car loan"}, {"name": "Study loan"}])
    bank(two, ("2031-06-03", "ACH 5566", -30_000))
    typed(two, "car-loan", ("2031-05-31", 900_000), ("2031-06-30", 875_000))
    typed(two, "study-loan", ("2031-05-31", 900_000), ("2031-06-30", 880_000))
    rule(two, "ACH 5566", "car-loan")
    assert sorted(x["flow"] for x in run(two).tracker["lines"].values()) == [-25_000, -5_000]


def test_an_account_that_is_gone(user):
    bank(user, ("2031-06-10", "Sample Brokers", -50_000))
    typed(user, "demo-fund", ("2031-05-31", 1_000_000), ("2031-06-30", 1_055_000))
    rule(user, "Sample Brokers", "old-fund")
    [line] = run(user).tracker["lines"].values()
    assert line["category"] == "Transfer" and line["alone"]


def test_the_command(user, capsys):
    bank(user, ("2031-06-10", "Sample Brokers", -50_000), ("2031-06-11", "ACH 1", -20_000))
    typed(user, "demo-fund", ("2031-05-31", 1_000_000), ("2031-06-30", 1_075_000))
    run(user)
    assert cli.main(["rule", "Sample Brokers", "--account", "demo-fund"]) == 0
    assert "a line with 'Sample Brokers' is Transfer to or from Demo Fund" in capsys.readouterr().out
    line = next(i for i, x in run(user).tracker["lines"].items() if x["text"] == "ACH 1")
    assert cli.main(["rule", line, "--line", "--account", "demo-fund"]) == 0
    assert run(user).tracker["portfolio"]["2031-06"]["demo-fund"]["growth"] == 5_000
    # Another choice for the same line takes the account away.
    assert cli.main(["rule", line, "Shopping", "--line"]) == 0
    rules = read_json(user.path / "rules.json")
    assert rules["between"] == {} and run(user).tracker["months"]["2031-06"]["spending"] == {"Shopping": 20_000}
    assert cli.main(["rule", "Sample Brokers", "Transfer", "--account", "demo-fund"]) != 0
    assert cli.main(["rule", "Sample Brokers", "--account", "nobody"]) != 0


@pytest.mark.parametrize("seed", range(30))
def test_random_funds(home, seed):
    """The test knows the growth of each fund, so it also finds a mistake that both systems make."""
    dice = random.Random(seed)
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "bank", [{"name": "Everyday"}])
    rows = {m: [] for m in ("04", "05", "06")}
    end = {"04": "2031-04-30", "05": "2031-05-31", "06": "2031-06-30"}
    growth, put_in = {}, {}
    for n in range(dice.randint(1, 3)):
        [fund] = setup_flow.add_accounts(home, dice.choice(["investment", "retirement", "crypto"]), [{"name": f"Fund {'ABC'[n]}"}])
        value = dice.randrange(100_000, 900_000)
        values, grown = [("2031-03-31", value)], 0
        by_name = dice.random() < 0.5
        for month in rows:
            for _ in range(dice.randint(1, 3)):
                move = dice.choice([1, 1, 1, -1]) * dice.randrange(100, 9_000)
                rows[month].append((f"2031-{month}-{dice.randint(1, 30):02d}", f"Transfer Fund {'ABC'[n]}" if by_name else f"ACH 77{n}", -move))
                value += move
            step = dice.randrange(-5_000, 9_000)
            value, grown = value + step, grown + step
            values.append((end[month], value))
            growth[fund, month], put_in[fund, month] = grown, value - grown
        typed(home, fund, *values)
        if not by_name:
            rule(home, f"ACH 77{n}", fund)
    have = 9_000_000
    for month, lines in rows.items():
        keep(home, "everyday", f"2031-{month}-01", end[month], have, sorted(lines))
        have += sum(x[2] for x in lines)
    result = run(home)
    for (fund, month), grown in growth.items():
        seen = result.tracker["portfolio"][f"2031-{month}"][fund]
        assert (seen["growth"], seen["put_in"]) == (grown, put_in[fund, month])
    for why in result.tracker["changes"].values():
        assert why["change"] == why["value"] and why["one_side"] == why["no_reason"] == why["kept"] == 0
