# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""2 accounts at 1 bank whose last 4 digits are the same, and a statement that is in the wrong account. All numbers are invented."""

from __future__ import annotations

import pytest
from test_readers_forms import make

from sidon import intake, setup_flow, sorting
from sidon.demo import pdf
from sidon.home import read_json
from sidon.readers import ReadError, find_reader
from sidon.readers.numbers import apart, differ, numbers

LOAN = """
Example Lender loan statement
Account Ending {number}
Statement period {start} - {end}
Previous balance ${a}
{day} Payment -$200.00
Ending balance ${b}
"""


def loan(path, number, start, end, day, a, b):
    return make(path, LOAN.format(number=number, start=start, end=end, day=day, a=a, b=b))


@pytest.fixture
def loans(home):
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "loan", [{"name": n, "institution": "Example Lender", "type": "personal"} for n in ("Kitchen", "Car")])
    return home


def first(home, name="first.pdf"):
    return loan(home.inbox / name, "2-34567", "05/01/2031", "05/31/2031", "05/20/2031", "5,000.00", "4,800.00")


def second(home, name="second.pdf"):
    return loan(home.inbox / name, "8-34567", "05/04/2031", "06/03/2031", "05/21/2031", "900.00", "700.00")


def where(home):
    return {r["name"]: r["account"] for r in intake.store(home).values()}


def test_both_files_at_once(loans):
    """Sidon asks 2 times, because nothing in the 2 files says which loan is which. The question shows the digits that are different."""
    first(loans)
    second(loans)
    rows = sorting.sort(loans)
    assert [(r["next"], r["files"], r["number_ends_in"]) for r in rows] == [("ask", ["first.pdf"], ["234567"]), ("ask", ["second.pdf"], ["834567"])]
    sorting.sort(loans, account_id="kitchen", names=["first.pdf"])
    sorting.sort(loans, account_id="car", names=["second.pdf"])
    assert {r["status"] for r in intake.read_inbox(loans)} == {"added"}
    assert where(loans) == {"first.pdf": "kitchen", "second.pdf": "car"}
    # The next month goes to the right loan without a question.
    loan(loans.inbox / "a.pdf", "8-34567", "06/04/2031", "07/03/2031", "06/21/2031", "700.00", "500.00")
    loan(loans.inbox / "b.pdf", "2-34567", "06/01/2031", "06/30/2031", "06/20/2031", "4,800.00", "4,600.00")
    assert {r["files"][0]: r["account"] for r in sorting.sort(loans)} == {"a.pdf": "car", "b.pdf": "kitchen"}
    assert {r["status"] for r in intake.read_inbox(loans)} == {"added"}
    assert where(loans)["a.pdf"] == "car" and where(loans)["b.pdf"] == "kitchen"


def test_the_second_loan_comes_later(loans):
    """The reader of the first loan knows only 4 digits. The kept statement shows that the new file has another number."""
    first(loans)
    sorting.sort(loans, account_id="kitchen", names=["first.pdf"])
    assert read_json(loans.readers / "kitchen.json")["number"] == "4567"
    intake.read_inbox(loans)
    path = second(loans)
    assert "another account" in intake.add_file(loans, path)["problem"]
    [row] = sorting.sort(loans)
    assert row.get("account", row.get("possible")) in ("car", ["car"])
    sorting.sort(loans, account_id="car", names=["second.pdf"])
    assert read_json(loans.readers / "car.json")["number"] == "834567" and find_reader(loans, path)["account"] == "car"
    assert intake.add_file(loans, path)["account"] == "car"


def test_the_same_days_with_other_balances(loans):
    """The user says that the file belongs to the loan, but another statement of the same days is there. The 2 balances cannot both be right."""
    first(loans)
    sorting.sort(loans, account_id="kitchen", names=["first.pdf"])
    intake.read_inbox(loans)
    done = intake.add_file(loans, second(loans), "kitchen") if find_reader(loans, second(loans), "kitchen") else {}
    assert done["status"] == "problem" and "do not fit together" in done["problem"] and "--take-back" in done["problem"]


@pytest.mark.parametrize("start, end, opening, day, closing, fits", [
    ("05/16/2031", "06/15/2031", "4,900.00", "05/20/2031", "4,700.00", False),
    ("05/16/2031", "06/15/2031", "5,000.00", "05/20/2031", "4,800.00", True),
    ("05/28/2031", "06/27/2031", "777.00", "06/20/2031", "577.00", True),
])  # fmt: skip
def test_which_balances_fit(loans, start, end, opening, day, closing, fits):
    """The second file starts in the middle of the first one. A bill can also start some days early: then nothing is known."""
    first(loans)
    sorting.sort(loans, account_id="kitchen", names=["first.pdf"])
    intake.read_inbox(loans)
    path = loan(loans.inbox / "b.pdf", "2-34567", start, end, day, opening, closing)
    assert (intake.add_file(loans, path)["status"] == "added") == fits


def test_digits():
    assert numbers(["Account Ending 2-34567"]) == ["4567"] and numbers(["Account Ending 2-34567", "Loan xxxx4567"], 99) == ["234567"]
    assert differ("234567", "834567") and not differ("234567", "4567") and not differ("", "4567")
    assert apart("234567", ["834567"]) == "234567" and apart("234567", ["239999"]) == "4567" and apart("12834567", ["11834567"]) == "2834567"


def test_a_scan_says_nothing(loans, tmp_path):
    pdf(tmp_path / "a.pdf", [[]])
    with pytest.raises(ReadError):
        find_reader(loans, tmp_path / "a.pdf")
    assert not intake.other_number(loans, "kitchen", tmp_path / "a.pdf")
