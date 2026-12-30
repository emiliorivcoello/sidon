# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The workbook: 12 tabs with plain values, and never a formula."""

from __future__ import annotations

import zipfile

import pytest
from conftest import approve, keep
from openpyxl import load_workbook

from sidon import dashboard, interview, runs, setup_flow, workbook
from sidon.home import Home, SidonError

TABS = ["Balances", "One-Time Expenses", "Cash Flow", "Recurring Expenses", "Summary", "Net Worth Changes", "Years", "Accounts", "Portfolio", "Transactions", "Ledger", "Trial Balance"]


def tables(home):
    book = load_workbook(workbook.write(home))
    assert book.sheetnames == TABS
    return {s.title: [list(row) for row in s.iter_rows(values_only=True)] for s in book}


def no_formula(home):
    """Look into the file itself: a formula is an <f> tag."""
    with zipfile.ZipFile(home.workbook) as z:
        sheets = [z.read(n).decode() for n in z.namelist() if n.startswith("xl/worksheets/sheet")]
    assert len(sheets) == len(TABS) and not any("<f>" in s or "<f " in s for s in sheets)
    return all(c.data_type in "snd" for s in load_workbook(home.workbook) for row in s for c in row)


def test_a_blank_workbook_has_11_tabs(home):
    found = tables(home)
    assert all(len(rows) == 1 and rows[0][0] for rows in found.values())
    assert found["Balances"] == [["Month", "Net worth"]] and no_formula(home)


def test_the_numbers(two):
    two.save("money", {"income": [], "bills": [{"name": "Rent", "amount": 50_000, "every": "month", "day": 2, "match": "Sample Rent"},
                                               {"name": "Permit", "amount": 1_250, "every": "quarter", "day": 2, "match": "Permit"}]})  # fmt: skip
    two.save("rules", {"text": [{"match": "Demo Foods", "category": "Groceries"}, {"match": "Sample Rent", "category": "Housing"},
                                {"match": "Salary", "category": "Income"}], "lines": {}})  # fmt: skip
    for month, foods in (("05", 10_050), ("06", 7_025)):
        keep(two, "everyday", f"2031-{month}-01", f"2031-{month}-30", 100_000 if month == "05" else 239_950,
             [(f"2031-{month}-02", "Salary", 200_000), (f"2031-{month}-03", "Sample Rent", -50_000), (f"2031-{month}-04", "Demo Foods", -foods)])  # fmt: skip
    keep(two, "card", "2031-05-01", "2031-06-30", 0, [("2031-06-04", "Demo Foods", 500)])
    approve(two)
    runs.run_both(two, "refresh")
    found = tables(two)
    # Both start in May. The card has no balance on paper in May, except the starting balance.
    assert found["Balances"][1:] == [["May 2031", 2399.5, 0, 2399.5], ["June 2031", 3829.25, 5, 3824.25]]
    assert found["Balances"][0] == ["Month", "Everyday", "Card (owed)", "Net worth"]
    assert found["Cash Flow"][1:] == [["May 2031", 2000, 600.5, 1399.5, None], ["June 2031", 2000, 575.25, 1424.75, None]]
    # The first month has no month before it: the cell is blank, not zero and not an error.
    assert [row[4] for row in found["Summary"][1:]] == [None, -25.25]
    assert found["One-Time Expenses"][1:] == [["May 2031", "Groceries", 100.5], ["June 2031", "Groceries", 75.25]]
    assert found["Recurring Expenses"][1:] == [["Rent", "month", 2, 500, 6000], ["Permit", "quarter", 2, 12.5, 50]]
    assert no_formula(two)


def test_a_month_that_is_not_complete_says_so(two):
    """The card reaches into July and the bank account does not. Without a word, July looks like a cheap month."""
    keep(two, "everyday", "2031-06-01", "2031-06-30", 100_000, [("2031-06-04", "Demo Foods", -500)])
    keep(two, "card", "2031-06-18", "2031-07-17", 0, [("2031-07-04", "Demo Foods", 500)])
    approve(two)
    runs.run_both(two, "refresh")
    found = tables(two)
    assert found["Cash Flow"][0][-1] == found["Summary"][0][-1] == "Note"
    assert {row[0]: row[-1] for row in found["Summary"][1:]} == {"June 2031": None, "July 2031": "not over yet"}
    two.save("settings", two.settings)
    page = dashboard.Page(two)
    assert page.not_complete("2031-07")


def test_a_balance_from_a_statement_is_known(two):
    """The user skipped the balance in the interview, and the statement has it."""
    two.update_account("everyday", unknown=["balance", "type"])
    keep(two, "everyday", "2031-06-01", "2031-06-30", 100_000, [("2031-06-04", "Demo Foods", -500)])
    approve(two)
    runs.run_both(two, "refresh")
    row = next(r for r in tables(two)["Accounts"] if r[0] == "Everyday")
    assert row[5] == 995 and "balance" not in row[-1] and row[-1]
    assert "balance" not in next(a for a in interview.table(two) if a["id"] == "everyday")["unknown"]


def test_the_tab_with_the_answers_about_each_account(two):
    interview.keep(two, "everyday", {"type": "checking", "institution": "Example Bank", "balance": {"amount": 5_000, "date": "2031-07-01"}})
    interview.keep(two, "card", {"institution": "Sample Cards", "limit": 200_000, "rate": "19.9", "payment": 3_500, "due_day": 12, "balance": None})
    setup_flow.add_accounts(two, "mortgage", [{"name": "Home loan", "ends": "2049-05", "rate": None}])
    rows = tables(two)["Accounts"]
    assert [r[0] for r in rows] == ["Account", "Everyday", "Card", "Home loan"]
    assert rows[1][1:7] == ["bank", "checking", "Example Bank", "own", 50, "1 Jul 2031"]
    assert rows[2][3:] == ["Sample Cards", "owe", None, None, 2000, 19.9, 35, 12, None, "balance"]
    assert rows[3][-2:] == ["May 2049", "interest rate"]
    assert no_formula(two)


@pytest.mark.parametrize("bad", ["=1+1", "+1+1", "-1+1", "@SUM(A1)", '=HYPERLINK("https://example.com")', "#N/A", "\t=1+1", "a\x07b"])
def test_text_never_becomes_a_formula(home, bad):
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC", "categories": [bad]})
    account = setup_flow.add_accounts(home, "bank", [{"name": "x"}])[0]
    home.update_account(account, name=bad)  # Also as the header of a column.
    home.save("money", {"income": [], "bills": [{"name": bad, "amount": 1, "every": "month", "day": 1, "match": "nothing"}]})
    home.save("rules", {"text": [{"match": "Shop", "category": bad}], "lines": {}})
    keep(home, account, "2031-06-01", "2031-06-30", 1_000, [("2031-06-02", "Shop", -10)])
    approve(home)
    runs.run_both(home, "refresh")
    found = tables(home)
    text = bad.replace("\x07", "")  # A spreadsheet cannot hold a control character.
    assert found["Balances"][0][1] == found["One-Time Expenses"][1][1] == found["Recurring Expenses"][1][0] == text
    assert found["Transactions"][1][1] == found["Transactions"][1][4] == found["Trial Balance"][1][0] == text and found["Ledger"][2][3] == f"Spending: {text}"
    assert no_formula(home)
    if bad[0] in "=+-@":  # The program shows it as text also after the user edits the cell.
        assert load_workbook(home.workbook)["Balances"]["B1"].quotePrefix


def test_a_currency_without_cents(two):
    two.save("settings", two.settings | {"currency": "JPY"})
    keep(two, "everyday", "2031-06-01", "2031-06-30", 1_234_567, [("2031-06-02", "Shop", -67)])
    approve(two)
    runs.run_both(two, "refresh")
    assert tables(two)["Balances"][1] == ["June 2031", 1_234_500, None, 1_234_500]
    assert load_workbook(two.workbook)["Balances"]["B2"].number_format == "#,##0"


def test_wide_columns_for_large_numbers(two):
    keep(two, "everyday", "2031-06-01", "2031-06-30", -1_234_567_890, [])
    approve(two)
    runs.run_both(two, "refresh")
    sheet = load_workbook(workbook.write(two))["Balances"]
    assert sheet.column_dimensions["B"].width >= len("-12,345,678.90")


def test_an_open_workbook_gives_a_clear_message(two, monkeypatch):
    def locked(*args):
        raise PermissionError("in use")

    monkeypatch.setattr(workbook.os, "replace", locked)
    with pytest.raises(SidonError, match="open in another program"):
        workbook.write(two)
    assert not list(two.path.glob(".tmp-workbook*"))


def test_the_demo_workbook(demo_once):
    book = load_workbook(Home(demo_once).workbook)
    assert book.sheetnames == TABS
    assert [row[0].value for row in book["Summary"]][1:] == [f"{m} 2031" for m in ("January", "February", "March", "April", "May", "June", "July")]
    assert book["Summary"]["E2"].value is None and isinstance(book["Summary"]["E3"].value, (int, float))
    assert no_formula(Home(demo_once))
