# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""A closed month does not change in silence. Every name and number is invented."""

from __future__ import annotations

import re
from argparse import Namespace

import pytest
from conftest import approve, keep, systems

from sidon import cli, closed, dashboard, runs, setup_flow
from sidon.home import read_json, write_json


@pytest.fixture
def user(two):
    """June is closed. The statement of the card stops on 20 June."""
    keep(two, "everyday", "2031-06-01", "2031-06-30", 500_000, [("2031-06-05", "Example Foods", -8_000), ("2031-06-09", "Demo Studio", -2_000)])
    keep(two, "card", "2031-05-21", "2031-06-20", 0, [("2031-06-10", "Demo Fable", 4_000)])
    approve(two)
    runs.run_both(two, "close", "2031-06")
    return two


def texts(home):
    systems(home)
    return [(c["late"], c["text"]) for c in closed.changes(home)]


def without_june(home):
    """Take out the statement of the bank, and keep the one of the card."""
    write_json(home.data / "statements.json", {"card": read_json(home.data / "statements.json")["0001"]})


def test_nothing_changed(user):
    assert texts(user) == [] and "changed" not in dashboard._warnings([], dashboard.Page(user))
    # July is new, and it does not change June.
    keep(user, "everyday", "2031-07-01", "2031-07-15", 490_000, [("2031-07-02", "Example Foods", -700)])
    assert texts(user) == []


def test_the_lines_that_the_close_waited_for(user):
    keep(user, "card", "2031-06-21", "2031-07-18", 4_000, [("2031-06-25", "Demo Fable", 1_500), ("2031-07-02", "Demo Fable", 900)])
    assert texts(user) == [(True, "June 2031: the lines that were missing at the close are here now. Uncategorized +$15.00. 1 new line: Demo Fable, \u2212$15.00 on 25 Jun 2031.")]
    assert "closed month" not in dashboard._warnings([], dashboard.Page(user))  # This happens each month, so it is no warning.


def test_a_late_line_in_a_month_that_was_complete(user):
    without_june(user)
    keep(user, "everyday", "2031-06-01", "2031-06-30", 500_000, [("2031-06-05", "Example Foods", -8_000), ("2031-06-09", "Demo Studio", -2_000), ("2031-06-29", "Example Foods", -700)])
    [(late, text)] = texts(user)
    assert not late and text == "June 2031 changed after you closed it on 20 Jul 2031. Groceries +$7.00. 1 new line: Example Foods, \u2212$7.00 on 29 Jun 2031."
    page = re.sub("<[^>]*>", "", dashboard._warnings([], dashboard.Page(user)))
    assert "A closed month changed" in page and "Groceries +$7.00" in page


def test_a_new_rule(user):
    user.save("rules", {"text": [{"match": "Example Foods", "category": "Household"}], "lines": {}})
    [(late, text)] = texts(user)
    assert not late and "Groceries \u2212$80.00, Household +$80.00. 1 line has another category: Example Foods, \u2212$80.00 on 5 Jun 2031." in text


def test_a_balance_that_the_user_corrects(two):
    setup_flow.add_accounts(two, "property", [{"name": "Home", "balance": {"amount": "1000.00", "date": "2031-05-31"}}])
    keep(two, "everyday", "2031-06-01", "2031-06-30", 500_000, [])
    approve(two)
    setup_flow.type_balance(two, "home", "1100.00", "2031-06-30")
    runs.run_both(two, "close", "2031-06")
    setup_flow.type_balance(two, "home", "1150.00", "2031-06-30")
    assert any("The balance of Home is $1,150.00, and it was $1,100.00" in text for _, text in texts(two))


def test_the_same_line_from_another_file_is_no_change(user):
    without_june(user)
    user.save("rules", {"text": [{"match": "FOODS", "category": "Groceries"}], "lines": {}})
    keep(user, "everyday", "2031-06-01", "2031-06-30", 500_000, [("2031-06-06", "EXAMPLE FOODS 0042", -8_000), ("2031-06-09", "Demo Studio", -2_000)])
    assert texts(user) == []


def test_close_again(user, capsys):
    user.save("rules", {"text": [{"match": "Example Foods", "category": "Household"}], "lines": {}})
    cli.cmd_refresh(user, Namespace(command="refresh"))
    assert '"closed_months"' in capsys.readouterr().out and texts(user)  # A refresh is not a yes.
    cli.cmd_refresh(user, Namespace(command="close", month="2031-05", changed=False))
    assert texts(user)
    cli.cmd_refresh(user, Namespace(command="close", month="2031-05", changed=True))
    assert texts(user) == [] and {r["month"] for r in runs.log(user) if r["kind"] == "close"} == {"2031-05", "2031-06"}


def test_a_month_that_an_older_version_closed(user):
    (user.data / closed.FILE).unlink()
    runs.run_both(user, "refresh")
    assert list(closed.read(user)) == ["2031-06"] and texts(user) == []


def test_a_new_version_of_sidon(user):
    known = closed.read(user)
    known["2031-06"]["version"] = "0.0.1"
    write_json(user.data / closed.FILE, known)
    assert texts(user) == []
    user.save("rules", {"text": [{"match": "Example Foods", "category": "Household"}], "lines": {}})
    assert texts(user)[0][1].endswith("Sidon has a new version since then.")


def test_a_new_version_that_sorts_better_is_1_message(user):
    keep(user, "everyday", "2031-05-01", "2031-05-31", 510_000, [("2031-05-05", "Example Foods", -10_000)])
    user.save("accounts", [a | {"opening": None} for a in user.load("accounts")])
    approve(user)
    runs.run_both(user, "close", "2031-05")
    runs.run_both(user, "close", "2031-06")
    known = closed.read(user)
    write_json(user.data / closed.FILE, {m: k | {"version": "0.0.1"} for m, k in known.items()})
    user.save("rules", {"text": [{"match": "Example Foods", "category": "Household"}], "lines": {}})
    runs.run_both(user, "refresh")
    rows = closed.changes(user)
    assert [r["month"] for r in rows] == ["2031-05", "2031-06"]
    [text] = closed.texts(rows)
    assert text == ("Sidon has a new version since you closed May 2031 and June 2031. So 2 lines of these months have another category now. No line and no balance changed.")
    page = dashboard._warnings([], dashboard.Page(user))
    assert "2 closed months changed" in page and page.count("<li>") == 1
    assert closed.texts(rows[:1]) == [rows[0]["text"]] and "Household" in rows[0]["text"]


def test_many_changes_stay_short(two):
    lines = [(f"2031-06-{d:02d}", f"Demo Shop {c}", -100 * d) for d, c in enumerate("ABCDEFGH", 1)]
    keep(two, "everyday", "2031-06-01", "2031-06-30", 500_000, lines)
    approve(two)
    runs.run_both(two, "close", "2031-06")
    two.save("rules", {"text": [{"match": f"Demo Shop {c}", "category": two.settings["categories"][n]} for n, c in enumerate("ABCDEFGH")], "lines": {}})
    [(_, text)] = texts(two)
    assert "8 lines have another category" in text and "more categories" in text and len(text) < 260


def test_a_payment_to_an_own_account_is_named_1_time(two):
    """After the close, the user says that 20.00 went to a fund with typed values. The line has another category, and the fund gets the money."""
    setup_flow.add_accounts(two, "investment", [{"name": "Coins", "source": "manual", "balance": {"amount": "10.00", "date": "2031-05-31"}}])
    keep(two, "everyday", "2031-06-01", "2031-06-30", 500_000, [("2031-06-09", "Demo Studio", -2_000)])
    approve(two)
    runs.run_both(two, "close", "2031-06")
    two.save("rules", {"text": [{"match": "Demo Studio", "category": "Transfer", "account": "coins"}], "lines": {}})
    [(_, text)] = texts(two)
    assert text.count("Demo Studio") == 1 and "1 line has another category" in text and "new line" not in text and "balance of" not in text
