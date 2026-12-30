# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""A strange typed balance gets a question. Every name and number is invented."""

from __future__ import annotations

import pytest

from sidon import setup_flow
from sidon.home import SidonError


@pytest.fixture
def user(two):
    for kind, name, value in (("property", "Home", "265000.00"), ("investment", "Demo Fund", "12000.00"), ("mortgage", "Home loan", "184000.00"), ("other-debt", "Family", "900.00")):
        [i] = setup_flow.add_accounts(two, kind, [{"name": name}])
        two.update_account(i, source="manual")
        setup_flow.type_balance(two, i, value, "2031-05-31")
    return two


def ask(home, account, value, on="2031-06-30"):
    """The question, or "" when Sidon saved the balance."""
    try:
        setup_flow.type_balance(home, account, value, on)
    except SidonError as exc:
        assert not any(b["date"] == on for b in home.load("balances"))
        return str(exc)
    return ""


@pytest.mark.parametrize(("account", "value"), [
    ("home", "271000.00"), ("home", "250000.00"), ("demo-fund", "15500.00"), ("demo-fund", "7000.00"), ("home-loan", "183400.00"), ("home-loan", "150000.00"),
    ("home-loan", "0"), ("family", "0"), ("family", "3500.00"), ("family", "50.00"),
])  # fmt: skip
def test_a_usual_balance(user, account, value):
    assert ask(user, account, value) == ""


@pytest.mark.parametrize(("account", "value", "text"), [
    ("home", "26500.00", "Home would be $26,500.00, and it was $265,000.00 on 31 May 2031. A digit can be missing or too much. Is the new balance right?"),
    ("home", "2650000.00", "A digit can be missing or too much."),
    ("home", "420000.00", "it was $265,000.00 on 31 May 2031. Is the new balance right?"),
    ("home", "-265000.00", "less than nothing. Is the minus sign right?"),
    ("home", "0", "Is it closed or sold?"),
    ("demo-fund", "120000.00", "A digit can be missing or too much."),
    ("demo-fund", "-12000.00", "Is the minus sign right?"),
    ("home-loan", "-183400.00", "A debt has no minus sign."),
    ("home-loan", "230000.00", "Is the new balance right?"),
    ("demo-fund", "184000.00", "is close to the balance of Home loan, and for Demo Fund it was $12,000.00 on 31 May 2031. Did the 2 change places?"),
])  # fmt: skip
def test_a_strange_balance_gets_a_question(user, account, value, text):
    said = ask(user, account, value)
    assert text in said and said.startswith("Sidon saved nothing yet. Ask the user: ") and said.endswith("with `--sure`.")


def test_the_user_is_sure(user):
    setup_flow.type_balance(user, "demo-fund", "120000.00", "2031-06-30", sure=True)
    assert user.load("balances")[-1]["amount"] == 12_000_000
    assert ask(user, "demo-fund", "121000.00", "2031-07-15") == ""  # The new balance is the one to compare with now.


def test_a_correction_of_the_same_day_compares_with_the_day_before(user):
    setup_flow.type_balance(user, "demo-fund", "120000.00", "2031-06-30", sure=True)
    setup_flow.type_balance(user, "demo-fund", "12100.00", "2031-06-30")
    assert user.load("balances")[-1]["amount"] == 1_210_000


def test_an_older_day_compares_with_the_balance_after_it(user):
    assert "A digit can be missing" in ask(user, "demo-fund", "1200.00", "2031-04-30") and ask(user, "demo-fund", "11800.00", "2031-04-30") == ""


def test_the_first_balance_has_nothing_to_compare_with(two):
    setup_flow.add_accounts(two, "investment", [{"name": "Demo Fund"}])
    two.update_account("demo-fund", source="manual")
    assert "Is the minus sign right?" in ask(two, "demo-fund", "-5") and ask(two, "demo-fund", "5") == ""
