# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""What the user sees of the ledger: every transaction, every entry, and a total that is always 0."""

from __future__ import annotations

import re
from datetime import datetime

import pytest
from conftest import approve, keep, systems
from openpyxl import load_workbook
from test_compare import World

from sidon import dashboard, setup_flow, workbook
from sidon.home import Home


@pytest.fixture
def three(two: Home) -> Home:
    """A bank account, a card and savings. 1 transfer reaches the savings in July, and 1 goes to an account that Sidon does not know."""
    setup_flow.add_accounts(two, "bank", [{"name": "Reserve"}])
    keep(two, "everyday", "2031-06-01", "2031-06-30", 100_000, [
        ("2031-06-02", "Salary", 200_000), ("2031-06-04", "Demo Foods", -5_000), ("2031-06-20", "Transfer to card", -3_000), ("2031-06-25", "Transfer to a friend", -7_000), ("2031-06-30", "Transfer to Reserve", -10_000)])  # fmt: skip
    keep(two, "everyday", "2031-07-01", "2031-07-15", 275_000, [("2031-07-03", "Demo Foods", -1_000)])
    keep(two, "card", "2031-06-01", "2031-06-30", 4_000, [("2031-06-05", "Specimen Taxi", 1_500), ("2031-06-21", "Payment received", -3_000)])
    keep(two, "reserve", "2031-06-01", "2031-06-30", 0, [])
    keep(two, "reserve", "2031-07-01", "2031-07-15", 0, [("2031-07-02", "Transfer from Everyday", 10_000)])
    two.save("rules", {"text": [{"match": "Salary", "category": "Income"}, {"match": "Demo Foods", "category": "Groceries"}, {"match": "Taxi", "category": "Transport"}], "lines": {}})
    approve(two)
    assert systems(two).compared["open"] == []
    return two


def tab(home: Home, name: str) -> list[list]:
    return [[x.date().isoformat() if isinstance(x, datetime) else x for x in row] for row in load_workbook(workbook.write(home))[name].iter_rows(values_only=True)]


def test_every_transaction_with_a_real_date(three):
    rows = tab(three, "Transactions")
    assert rows[0] == ["Date", "Account", "Text", "Shop", "Category", "Amount", "Other account", "Day on the statement", "Question"]
    assert rows[1:] == [
        ["2031-07-03", "Everyday", "Demo Foods", "Demo Foods", "Groceries", -10, None, "2031-07-03", None],
        ["2031-07-02", "Reserve", "Transfer from Everyday", "Transfer from Everyday", "Transfer", 100, "Everyday", "2031-07-02", None],
        ["2031-06-30", "Everyday", "Transfer to Reserve", "Transfer to Reserve", "Transfer", -100, "Reserve", "2031-06-30", None],
        ["2031-06-25", "Everyday", "Transfer to a friend", "Transfer to a friend", "Transfer", -70, None, "2031-06-25", "other side not seen"],
        ["2031-06-21", "Card", "Payment received", "Payment received", "Transfer", 30, "Everyday", "2031-06-21", None],
        ["2031-06-20", "Everyday", "Transfer to card", "Transfer to card", "Transfer", -30, "Card", "2031-06-20", None],
        ["2031-06-05", "Card", "Specimen Taxi", "Specimen Taxi", "Transport", -15, None, "2031-06-05", None],
        ["2031-06-04", "Everyday", "Demo Foods", "Demo Foods", "Groceries", -50, None, "2031-06-04", None],
        ["2031-06-02", "Everyday", "Salary", "Salary", "Income", 2000, None, "2031-06-02", None],
    ]
    book = load_workbook(three.workbook)
    # The computer of the user chooses how a date looks. The buttons to filter are on the 2 long tabs.
    assert book["Transactions"]["A2"].is_date and book["Transactions"]["A2"].number_format == "mm-dd-yy"
    assert (book["Transactions"].auto_filter.ref, book["Ledger"].auto_filter.ref, book["Balances"].auto_filter.ref) == ("A1:I10", "A1:F12", None)


def test_every_entry_says_from_where_and_to_where(three):
    rows = tab(three, "Ledger")
    assert rows[0] == ["Day in the ledger", "Text", "From", "To", "Amount", "Date"]
    found = {row[1]: row[2:5] for row in rows[1:]}
    assert found["Salary"] == ["Income", "Everyday", 2000] and found["Demo Foods"] == ["Everyday", "Spending: Groceries", 10] and found["Specimen Taxi"] == ["Card", "Spending: Transport", 15]
    assert found["Transfer to card"] == ["Everyday", "Transfers on the way", 30] and found["Payment received"] == ["Transfers on the way", "Card", 30]
    assert found["Transfer to a friend"] == ["Everyday", "Transfers with only 1 side", 70]
    assert ["2031-05-31", "Starting balance", "Starting balances", "Everyday", 1000, "2031-05-31"] in rows
    assert ["2031-05-31", "Starting balance", "Card", "Starting balances", 40, "2031-05-31"] in rows  # What the user owes.


def test_the_trial_balance(three):
    rows = tab(three, "Trial Balance")
    assert rows[0][1:] == ["June 2031", "July 2031"]
    assert {r[0]: r[1:] for r in rows[1:]} == {
        "Everyday": [2750, 2740], "Reserve": [0, 100], "Card": [-25, -25], "Transfers on the way": [100, 0], "Transfers with only 1 side": [70, 70], "Income": [-2000, -2000],
        "Spending: Groceries": [50, 60], "Spending: Transport": [15, 15], "Starting balances": [-960, -960], "Total, always 0": [0, 0],
    }  # fmt: skip


def words(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def test_the_way_from_the_starting_balances_to_the_net_worth(three):
    page = dashboard.Page(three)
    june, july = (words(dashboard._ledger(page, m)) for m in ("2031-06", "2031-07"))
    for text in ("Starting balances What you had minus what you owed on the first day of each account $960.00", "Income Since the start +$2,000.00", "Spending Since the start \u2212$65.00",
                 "Transfers with only 1 side No other account shows them \u2212$70.00", "in the next month \u2212$100.00", "Net worth in the ledger $2,725.00", "The ledger has 9 entries"):  # fmt: skip
        assert text in june, text
    assert "Transfers on the way" not in july and "Net worth in the ledger $2,815.00" in july and "Change in value" not in july
    assert dashboard._ledger(page, "2031-01") == "" and dashboard._ledger(page, "2031-06") in dashboard.render(three)


def test_without_a_run_there_is_no_ledger(two):
    assert all(len(tab(two, t)) == 1 for t in ("Transactions", "Ledger", "Trial Balance"))
    (two.data / "books.json").write_text('{"balances": {"2031-06": {}}, "months": {}, "lines": {}, "growth": {}, "entries": []}')  # From an older version.
    assert dashboard._ledger(dashboard.Page(two), "2031-06") == "" and len(tab(two, "Trial Balance")) == 1


@pytest.mark.parametrize("seed", range(6))
def test_the_ledger_of_a_random_household(home, seed):
    world = World(home, seed)
    books = world.print({i: world.monthly(i) for i in world.kind}).books
    for month in books["balances"]:
        assert sum(row[month] for row in books["accounts"].values()) == 0
        both = [books["accounts"].get(f"Suspense:{n}", {}).get(month, 0) for n in ("Transfers", "Only 1 side")]
        assert sum(both) == books["in_transit"][month]
    rows = tab(home, "Trial Balance")
    assert set(rows[-1][1:]) == {0} and rows[-1][0] == "Total, always 0"
    ledger = tab(home, "Ledger")
    assert len(ledger) - 1 == sum(len(e["postings"]) - 1 for e in books["entries"]) and all(row[4] >= 0 for row in ledger[1:])
