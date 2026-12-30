# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The double-entry ledger: each entry sums to zero, and the accounts come from the setup."""

from __future__ import annotations

import subprocess
import sys

import pytest
from conftest import approve, keep

from sidon import setup_flow
from sidon.books import journal
from sidon.books.entry import Entry, Posting, UnbalancedEntry
from sidon.home import ASSET_KINDS, LIABILITY_KINDS, Home, is_liability, read_json
from sidon.months import last_day
from sidon.tracker import engine

LEDGER = ("Assets", "Liabilities", "Equity", "Income", "Expenses", "Suspense")


def sums(books, month):
    """The sum of each part of the ledger at the end of a month."""
    out = dict.fromkeys(LEDGER, 0)
    for e in books["entries"]:
        for account, units in e["postings"]:
            if e["booked"] <= last_day(month):
                out[account.split(":")[0]] += units
    return out


def balanced(books):
    """Assets minus liabilities = equity + income minus expenses, in each month. A move that is on
    its way between 2 accounts at the end of the month waits in Suspense."""
    for e in books["entries"]:
        assert len(e["postings"]) >= 2 and sum(units for _, units in e["postings"]) == 0
    for month, balances in books["balances"].items():
        s = sums(books, month)
        # In the ledger, a debit is positive. So debts, equity and income have a minus.
        assert s["Assets"] - -s["Liabilities"] == -s["Equity"] + -s["Income"] - s["Expenses"] - s["Suspense"]
        assert s["Suspense"] == books["in_transit"][month]
        ledger = {a.partition(":")[2] for e in books["entries"] if e["booked"] <= last_day(month)
                  for a, _ in e["postings"] if a.startswith(("Assets", "Liabilities"))}  # fmt: skip
        assert ledger <= set(balances)
    assert books["trial_balance"] == 0
    return True


def test_an_entry_out_of_balance_cannot_exist():
    with pytest.raises(UnbalancedEntry):
        Entry("2031-06-01", "2031-06-01", "x", "open", (Posting("Assets:a", 5), Posting("Expenses:b", -4)))
    with pytest.raises(UnbalancedEntry):
        Entry("2031-06-01", "2031-06-01", "x", "open", (Posting("Assets:a", 0),))


def test_the_code_runs_directly(demo_once, tmp_path):
    """No other program and no other part of Sidon is necessary."""
    data = tmp_path / "copy" / "data"
    data.mkdir(parents=True)
    for name in ("settings.json", "accounts.json", "rules.json", "balances.json"):
        (tmp_path / "copy" / name).write_bytes((demo_once / name).read_bytes())
    (data / "statements.json").write_bytes((demo_once / "data" / "statements.json").read_bytes())
    subprocess.run([sys.executable, "-m", "sidon.books", str(tmp_path / "copy")], check=True, timeout=60)
    assert read_json(data / "books.json") == read_json(demo_once / "data" / "books.json")


def test_the_demo_ledger_is_in_balance(demo_once):
    assert balanced(read_json(Home(demo_once).data / "books.json"))


@pytest.mark.parametrize("kind", ASSET_KINDS + LIABILITY_KINDS)
@pytest.mark.parametrize("source", ["manual", "statements"])
def test_each_kind_of_account_is_in_the_net_worth_of_both_systems(two, kind, source):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 1_000, [])
    # The name is not in any list. The code only knows the kind.
    new = setup_flow.add_accounts(two, kind, [{"name": "Zebra 77", "source": source}])[0]
    if source == "manual":
        setup_flow.type_balance(two, new, "400.00", "2031-05-31")
        setup_flow.type_balance(two, new, "450.00", "2031-06-30")
    else:
        keep(two, new, "2031-06-01", "2031-06-30", 40_000, [("2031-06-09", "Something", 5_000)])
    approve(two)
    tracker, books = engine.run(two), journal.run(two)
    owed = is_liability({"kind": kind})
    for month, amount in (("2031-05", 40_000), ("2031-06", 45_000)):
        assert tracker["balances"][month][new]["amount"] == books["balances"][month][new] == amount
        s = sums(books, month)
        assert s["Assets"] + s["Liabilities"] == 1_000 - amount if owed else 1_000 + amount
    assert any(a == f"{'Liabilities' if owed else 'Assets'}:{new}" for e in books["entries"] for a, _ in e["postings"])
    assert balanced(books)


def test_an_account_without_a_starting_balance_waits(two):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 1_000, [("2031-06-02", "Shop", -10)])
    assert engine.run(two)["lines"] == {} and journal.run(two)["entries"] == []


def test_a_move_over_the_end_of_a_month(two):
    keep(two, "everyday", "2031-06-01", "2031-07-15", 9_000, [("2031-06-30", "Card payment", -4_000)])
    keep(two, "card", "2031-06-01", "2031-07-15", 4_000, [("2031-07-02", "Payment received", -4_000)])
    approve(two)
    books = journal.run(two)
    assert books["in_transit"] == {"2031-05": 0, "2031-06": 4_000, "2031-07": 0}
    assert books["months"] == {} and balanced(books)


def test_a_line_from_a_month_before_the_first_balance(two):
    """The first statement of a card holds a purchase that is older than the starting balance."""
    keep(two, "card", "2031-06-04", "2031-07-03", 0, [("2031-05-02", "Old purchase", 800, "2031-06-05")])
    approve(two)
    assert engine.run(two)["months"] == journal.run(two)["months"] == {"2031-05": {"income": 0, "spending": {"Uncategorized": 800}}}


def test_the_value_of_an_investment_follows_each_printed_balance(two):
    fund = setup_flow.add_accounts(two, "investment", [{"name": "Fund"}])[0]
    keep(two, fund, "2031-05-10", "2031-05-31", 100_000, [], closing=100_000)
    keep(two, fund, "2031-06-10", "2031-07-09", 90_000, [("2031-06-12", "Bought", 5_000), ("2031-07-01", "Bought", 1_000)], running=True)
    approve(two)
    books = journal.run(two)
    assert engine.run(two)["balances"]["2031-06"][fund]["amount"] == books["balances"]["2031-06"][fund] == 95_000
    assert books["months"] == {} and balanced(books)


def test_a_loan_never_gets_a_change_in_value(two):
    """The ledger must not hide a statement that does not fit."""
    keep(two, "everyday", "2031-06-01", "2031-06-30", 1_000, [("2031-06-02", "Shop", -10)])
    keep(two, "everyday", "2031-07-01", "2031-07-15", 5_000, [])
    approve(two)
    books = journal.run(two)
    assert books["balances"]["2031-06"]["everyday"] == 990 and "value" not in {e["kind"] for e in books["entries"]}


def test_nothing_to_do(home):
    assert journal.run(home)["entries"] == []
