# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Statements enter only when their own numbers agree. Every name and amount is invented."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest
from conftest import add_reader, approve, keep

from sidon import intake, setup_flow
from sidon.demo import pdf
from sidon.home import SidonError, read_json, write_json
from sidon.readers import ReadError
from sidon.tracker.engine import pick_lines

HEAD = "Date,Text,Amount,Balance\n"
JAN = HEAD + "2031-01-05,Shop,-20.00,80.00\n2031-01-31,Pay,50.00,130.00\n"
FEB = HEAD + "2031-02-03,Shop,-30.00,100.00\n2031-02-28,Pay,50.00,150.00\n"
SPEC = {"account": "everyday", "type": "csv", "date_formats": ["%Y-%m-%d"], "detect": ["Date,Text,Amount,Balance"],
        "columns": {"date": "Date", "text": "Text", "amount": "Amount", "balance": "Balance"}}  # fmt: skip
NO_BALANCE = {**SPEC, "detect": ["When,What,Sum"], "columns": {"date": "When", "text": "What", "amount": "Sum"}}
BARE = "When,What,Sum\n2031-01-05,Shop,-20.00\n2031-01-20,Pay,50.00\n"
PDF_SPEC = {
    "account": "everyday", "type": "pdf-text", "detect": ["Example Harbor Bank"], "date_formats": ["%Y-%m-%d"], "period": r"From (?P<start>\S+) to (?P<end>\S+)",
    "opening": r"Opening (?P<amount>\S+)", "closing": r"Closing (?P<amount>\S+)", "line": r"^(?P<date>2\S+) (?P<text>.+) (?P<amount>-?[\d.]+)$",
}  # fmt: skip


@pytest.fixture
def bank(two):
    add_reader(two, "everyday", **SPEC)
    add_reader(two, "bare", **NO_BALANCE)
    add_reader(two, "paper", **PDF_SPEC)
    return two


def put(home, text: str | bytes, name: str = "jan.csv") -> Path:
    path = home.inbox / name
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    return path


def paper(path: Path, *lines: str, opening: str = "100.00", closing: str = "130.00", period: str = "From 2031-01-01 to 2031-01-31") -> Path:
    pdf(path, [[(50, x)] for x in ("Example Harbor Bank", period, f"Opening {opening}", *lines, f"Closing {closing}")])
    return path


def test_a_good_file_leaves_the_inbox_and_its_record_stays(bank):
    path = put(bank, JAN)
    [done] = intake.read_inbox(bank)
    assert done["status"] == "added" and (done["opening"], done["closing"], done["gap"], done["lines"]) == (10000, 13000, 0, 2)
    [record] = intake.store(bank).values()
    assert not path.exists() and (bank.path / record["file"]).read_text() == JAN and record["reader"] == "everyday"
    assert intake.problems(bank) == {} and intake.reread(bank) == []


def test_totals_that_do_not_agree_are_refused_with_the_numbers(bank):
    path = paper(bank.inbox / "a.pdf", "2031-01-05 Shop -20.00", closing="130.00")
    [done] = intake.read_inbox(bank)
    assert done["status"] == "problem" and "$100.00" in done["problem"] and "$130.00" in done["problem"] and "difference is $50.00" in done["problem"]
    assert path.exists() and intake.store(bank) == {} and intake.problems(bank) == {"a.pdf": done["problem"]}


def test_a_typed_balance_never_hides_printed_totals_that_do_not_agree(bank):
    path = paper(bank.inbox / "a.pdf", "2031-01-05 Shop -20.00", closing="130.00")
    with pytest.raises(SidonError, match="prints its own closing balance"):
        intake.add_file(bank, path, balance=(13000, "2031-01-31"))
    assert intake.store(bank) == {}


def test_a_statement_that_proves_nothing_is_refused(bank):
    add_reader(bank, "paper", **{k: v for k, v in PDF_SPEC.items() if k != "opening"})
    paper(bank.inbox / "a.pdf", "2031-01-05 Shop -20.00")
    assert "no opening balance" in intake.read_inbox(bank)[0]["problem"]


def test_the_value_of_an_investment_can_change_without_a_line(bank):
    accounts = bank.load("accounts")
    bank.save("accounts", [*accounts, {"id": "fund", "name": "Fund", "kind": "investment", "source": "statements", "opening": None}])
    add_reader(bank, "paper", **{**PDF_SPEC, "account": "fund"})
    paper(bank.inbox / "a.pdf", closing="130.00")
    [done] = intake.read_inbox(bank)
    assert done["status"] == "added" and done["gap"] == 3000


@pytest.mark.parametrize(("period", "line", "why"), [
    ("From 2031-07-01 to 2031-07-31", "2031-07-05 Shop 30.00", "2031-07-31, which is in the future"),
    ("From 2031-05-01 to 2031-05-31", "2031-01-05 Shop 30.00", "2031-01-05 is far outside the period"),
])  # fmt: skip
def test_impossible_dates_are_refused(bank, period, line, why):
    paper(bank.inbox / "a.pdf", line, period=period)
    assert why in intake.read_inbox(bank)[0]["problem"]


def test_the_same_file_twice(bank):
    put(bank, JAN)
    intake.read_inbox(bank)
    path = put(bank, JAN, "copy of jan.csv")
    assert intake.read_inbox(bank) == [{"file": "copy of jan.csv", "status": "known", "account": "everyday"}]
    assert not path.exists() and len(intake.store(bank)) == 1


def test_a_new_download_of_the_same_statement(bank):
    put(bank, JAN)
    intake.read_inbox(bank)
    put(bank, JAN.replace("\n", "\r\n"), "again.csv")
    assert intake.read_inbox(bank)[0]["status"] == "known"
    assert len(intake.store(bank)) == 1 and list(bank.inbox.iterdir()) == []


def test_the_same_month_as_pdf_and_as_csv_counts_once(bank):
    put(bank, JAN)
    paper(bank.inbox / "jan.pdf", "2031-01-05 Shop No. 5 -20.00", "2031-01-31 Pay 50.00")
    assert [d["status"] for d in intake.read_inbox(bank)] == ["added", "added"]
    records = list(intake.store(bank).values())
    assert sum(x["change"] for x in pick_lines(records)) == 3000 and len(pick_lines(records)) == 2
    assert [m["type"] for m in intake.coverage(bank) if m["account"] == "everyday"] == ["old"]


def test_files_that_overlap_have_no_gap_and_count_once(bank):
    put(bank, JAN)
    put(bank, HEAD + "2031-01-31,Pay,50.00,130.00\n2031-02-03,Shop,-30.00,100.00\n", "b.csv")
    intake.read_inbox(bank)
    assert len(intake.store(bank)) == 2 and sum(x["change"] for x in pick_lines(list(intake.store(bank).values()))) == 0
    assert not [m for m in intake.coverage(bank) if m["type"] == "gap"]


def test_a_gap_in_the_dates(bank):
    put(bank, JAN)
    put(bank, FEB.replace("2031-02", "2031-03").replace("2031-03-28", "2031-03-31").replace("100.00\n", "90.00\n").replace("150.00", "140.00"), "mar.csv")
    intake.read_inbox(bank)
    [gap] = [m for m in intake.coverage(bank) if m["type"] == "gap"]
    assert (gap["from"], gap["to"]) == ("2031-02-01", "2031-03-02") and "Everyday: no statement covers 2031-02-01 to 2031-03-02" in gap["text"]


def test_quiet_days_between_2_files_are_not_a_gap(bank):
    put(bank, JAN)
    put(bank, FEB, "feb.csv")
    intake.read_inbox(bank)
    assert not [m for m in intake.coverage(bank) if m["type"] == "gap"]


def test_a_file_without_a_balance_needs_the_user(bank):
    path = put(bank, BARE)
    [done] = intake.read_inbox(bank)
    assert "last line is from 2031-01-20" in done["problem"] and "at the time of the download" in done["problem"] and "--balance" in done["problem"]
    done = intake.add_file(bank, path, balance=(13000, "2031-01-31"))
    assert (done["status"], done["opening"], done["closing"], done["end"]) == ("added", 10000, 13000, "2031-01-31")
    assert intake.problems(bank) == {} and not path.exists() and intake.reread(bank) == []


def test_a_typed_balance_from_a_day_before_the_last_line(bank):
    with pytest.raises(SidonError, match="from 2031-01-20 or later"):
        intake.add_file(bank, put(bank, BARE), balance=(13000, "2031-01-19"))


def test_a_wrong_typed_balance_can_be_corrected(bank, tmp_path):
    path = tmp_path / "x.csv"
    path.write_text(BARE)
    intake.add_file(bank, path, balance=(99900, "2031-01-31"))
    assert intake.add_file(bank, path)["status"] == "known"
    assert intake.add_file(bank, path, balance=(13000, "2031-01-31"))["status"] == "added"
    [record] = intake.store(bank).values()
    assert record["closing"] == 13000 and record["opening"] == 10000


def test_a_file_that_has_a_reader_now(bank):
    """The first try found no reader. The assistant made one since then, and the file still waits."""
    path = put(bank, BARE)
    intake.note_problem(bank, path.name, "No reader knows this layout yet. Build one with the user's file.")
    assert "There is a reader for it now" in intake.coverage(bank)[-1]["text"]
    path.write_text("unknown")
    assert "No reader knows this layout yet" in intake.coverage(bank)[-1]["text"]


def test_the_period_of_an_export(bank):
    path = put(bank, BARE)
    for start, end in (("2031-01-06", "2031-01-31"), ("2031-01-01", "2031-01-19")):
        with pytest.raises(SidonError, match="lines go from 2031-01-05 to 2031-01-20"):
            intake.add_file(bank, path, period=(start, end))
    with pytest.raises(SidonError, match="starts after it ends"):
        intake.add_file(bank, path, period=("2031-01-31", "2031-01-01"))
    done = intake.add_file(bank, path, balance=(13000, "2031-01-31"), period=("2031-01-01", "2031-01-31"))
    assert (done["start"], done["end"]) == ("2031-01-01", "2031-01-31") and intake.reread(bank) == []


def test_a_file_outside_the_inbox_stays_where_it_is(bank, tmp_path):
    path = tmp_path / "downloads" / "jan.csv"
    path.parent.mkdir()
    path.write_text(JAN)
    assert intake.add_file(bank, path)["status"] == "added" and path.exists()
    assert intake.add_file(bank, path)["status"] == "known" and path.exists()
    path.write_text(JAN.replace("\n", "\r\n"))
    assert intake.add_file(bank, path)["status"] == "known" and path.exists()


@pytest.mark.skipif(os.name == "nt", reason="Windows does not let every user make links")
def test_a_link_in_the_inbox_goes_away_and_the_real_file_stays(bank, tmp_path):
    real = tmp_path / "jan.csv"
    real.write_text(JAN)
    (bank.inbox / "link.csv").symlink_to(real)
    assert intake.read_inbox(bank)[0]["status"] == "added"
    assert real.exists() and intake.read_inbox(bank) == []


def test_a_stop_in_the_middle_keeps_the_file_in_the_inbox(bank, monkeypatch):
    path = put(bank, JAN)

    def stop(*_: object) -> None:
        raise OSError("disk full")

    with monkeypatch.context() as m:
        m.setattr(intake, "write_json", stop)
        with pytest.raises(OSError, match="disk full"):
            intake.read_inbox(bank)
    assert path.exists()
    assert intake.read_inbox(bank)[0]["status"] == "added"


def test_wrong_kinds_of_files(bank):
    put(bank, b"x", "photo.PNG")
    put(bank, b"PK\x03\x04", "table.xlsx")
    put(bank, "x", ".hidden")
    put(bank, "x", "desktop.ini")
    found = {d["file"]: d["problem"] for d in intake.read_inbox(bank)}
    assert set(found) == {"photo.PNG", "table.xlsx"}
    assert "PDF and CSV files only" in found["photo.PNG"]
    assert {m["type"] for m in intake.coverage(bank)} == {"no-statement", "unreadable"}


def test_a_file_that_is_not_there_and_an_account_that_is_not_there(bank):
    with pytest.raises(SidonError, match="There is no file"):
        intake.add_file(bank, bank.inbox / "nope.csv")
    with pytest.raises(SidonError, match="no account 'nope'.*everyday, card"):
        intake.add_file(bank, put(bank, JAN), "nope")


def test_no_amount_comes_before_the_currency(bank):
    # Sidon would read yen with 2 decimals, and every number would be 100 times too high.
    bank.save("settings", bank.settings | {"currency": None})
    path = put(bank, JAN)
    with pytest.raises(SidonError, match="does not know your currency.*sidon setup"):
        intake.read_inbox(bank)
    with pytest.raises(SidonError, match="currency"):
        intake.test_reader(bank, "everyday", path)
    assert path.exists()


def test_one_bad_file_does_not_stop_the_others(bank):
    add_reader(bank, "wrong", **{**SPEC, "account": "gone", "detect": ["Odd"]})
    put(bank, "Odd\n", "a.csv")
    put(bank, "x,y\n1,2\n", "b.csv")
    put(bank, b"not a pdf", "c.pdf")
    put(bank, "", "d.csv")
    put(bank, JAN, "e.csv")
    found = {d["file"]: d.get("problem", d["status"]) for d in intake.read_inbox(bank)}
    assert "names a wrong account" in found["a.csv"] and "No reader knows this layout" in found["b.csv"] and "damaged" in found["c.pdf"]
    assert "file is empty" in found["d.csv"] and found["e.csv"] == "added"


def test_a_problem_goes_away_with_its_file(bank):
    path = put(bank, "x,y\n", "a.csv")
    intake.read_inbox(bank)
    path.unlink()
    assert intake.read_inbox(bank) == [] and intake.problems(bank) == {}
    # The user puts the correct file in its place, and Sidon knows that one already.
    put(bank, JAN)
    intake.read_inbox(bank)
    path.write_text("x,y\n")
    intake.read_inbox(bank)
    path.write_text(JAN)
    intake.read_inbox(bank)
    assert intake.problems(bank) == {}


def test_the_inbox_folder_comes_back(bank):
    shutil.rmtree(bank.inbox)
    assert intake.read_inbox(bank) == [] and bank.inbox.is_dir()


def test_reread_finds_a_changed_reader(bank):
    put(bank, JAN)
    intake.read_inbox(bank)
    add_reader(bank, "everyday", **{**SPEC, "columns": {**SPEC["columns"], "text": "Amount"}})
    assert intake.reread(bank) == ["everyday 2031-01-05 to 2031-01-31: the reader now gives a different result."]
    add_reader(bank, "everyday", **{**SPEC, "columns": {**SPEC["columns"], "text": "Gone"}})
    assert "no column Gone" in intake.reread(bank)[0]
    (bank.readers / "everyday.json").unlink()
    assert "the reader or the file is missing" in intake.reread(bank)[0]


def test_reread_finds_a_changed_or_missing_file(bank):
    put(bank, JAN)
    intake.read_inbox(bank)
    [record] = intake.store(bank).values()
    (bank.path / record["file"]).write_text(JAN.replace("Shop", "Other"))
    assert "different result" in intake.reread(bank)[0]
    (bank.path / record["file"]).unlink()
    assert "missing" in intake.reread(bank)[0]


def test_coverage_of_each_account(bank):
    found = {m["account"]: m["type"] for m in intake.coverage(bank)}
    assert found == {"everyday": "no-statement", "card": "no-statement"}
    put(bank, JAN)
    intake.read_inbox(bank)
    [old] = [m for m in intake.coverage(bank) if m["account"] == "everyday"]
    assert old["type"] == "old" and "5 statements are not there, from 1 Feb 2031 to about 30 Jun 2031" in old["text"]
    bank.update_account("everyday", closed=True)
    bank.update_account("card", source="manual")
    # The closed account still has a balance, so it counts in the net worth. Sidon asks where the money went.
    assert [(m["account"], m["type"]) for m in intake.coverage(bank)] == [("everyday", "closed"), ("card", "no-balance")]


@pytest.mark.parametrize("start, says", [
    ("2030-12-31", ""),  # The day before the statement: the normal start.
    ("2031-01-15", "for 1 Jan 2031 to 15 Jan 2031, but it counts this account only after 15 Jan 2031"),
    ("2031-07-20", "for 1 Jan 2031 to 31 Jan 2031, but it counts this account only after 20 Jul 2031"),
])  # fmt: skip
def test_statements_from_before_the_starting_balance(bank, start, says):
    """The file is there, but its lines do not count. The user must know that, and the way back must work."""
    keep(bank, "everyday", "2031-01-01", "2031-01-31", 100_000, [("2031-01-04", "Shop", -1_000)])
    bank.update_account("everyday", opening={"date": start, "amount": 99_000 if says else 100_000})
    early = [m for m in intake.coverage(bank) if m["type"] == "early"]
    assert [says in m["text"] and "`sidon account everyday start again`" in m["text"] for m in early] == ([True] if says else [])
    setup_flow.change_account(bank, "everyday", "start", ["again"])
    approve(bank)
    assert bank.account("everyday")["opening"] == {"date": "2030-12-31", "amount": 100_000}
    assert "early" not in {m["type"] for m in intake.coverage(bank)}


def test_a_start_that_the_user_chose_needs_no_warning(bank):
    keep(bank, "everyday", "2031-01-01", "2031-01-31", 100_000, [("2031-01-04", "Shop", -1_000)])
    setup_flow.change_account(bank, "everyday", "start", ["990.00", "2031-01-31"])
    approve(bank)
    assert bank.account("everyday")["opening"]["date"] == "2031-01-31" and "early" not in {m["type"] for m in intake.coverage(bank)}


def test_a_damaged_list_of_statements_is_an_error(bank):
    path = put(bank, JAN)
    (bank.data / "statements.json").write_text("{")
    with pytest.raises(SidonError, match=r"statements\.json is damaged"):
        intake.read_inbox(bank)
    assert path.exists()


# Testing a reader


def test_a_reader_test_keeps_nothing(bank):
    path = put(bank, JAN)
    done = intake.test_reader(bank, "everyday", path)
    assert done["issues"] == [] and done["gap"] == 0 and len(done["lines"]) == 2
    assert path.exists() and read_json(bank.data / "statements.json") is None


def test_a_reader_test_says_what_is_wrong(bank):
    path = put(bank, JAN)
    with pytest.raises(SidonError, match="no reader 'nope'.*Readers: bare, everyday, paper"):
        intake.test_reader(bank, "nope", path)
    with pytest.raises(ReadError, match="no column Sum, When, What"):
        intake.test_reader(bank, "bare", path)
    write_json(bank.readers / "everyday.json", SPEC | {"detect": ["Other"]})
    assert intake.test_reader(bank, "everyday", path)["issues"] == ['The "detect" texts of the reader do not find this file.']
    write_json(bank.readers / "everyday.json", SPEC)
    write_json(bank.readers / "card.json", SPEC | {"account": "card"})
    [issue] = intake.test_reader(bank, "everyday", path)["issues"]
    assert "More than one reader fits this file (card, everyday)" in issue


def loan_file(two, balance):
    """A loan whose file prints no balance."""
    setup_flow.add_accounts(two, "loan", [{"name": "Sample loan"}])
    add_reader(two, "sample-loan", account="sample-loan", type="csv", detect=["Day,What"], columns={"date": "Day", "text": "What", "amount": "Moved"}, date_formats=["%Y-%m-%d"])
    path = two.inbox / "loan.csv"
    path.write_text("Day,What,Moved\n2031-06-01,Interest,10.00\n2031-06-20,Payment,-300.00\n")
    return intake.test_reader(two, "sample-loan", path, (balance, "2031-06-30"), ("2031-06-01", "2031-06-30"))


def test_a_typed_balance_proves_nothing(two):
    done = loan_file(two, 400_000)
    assert done["passed"] == "not proven" and done["issues"] == [] and done["opening"] == 429_000
    assert "ask the user if the balance on 2031-05-31 was $4,290.00" in done["note"]


def test_a_loan_cannot_start_below_zero(two):
    done = loan_file(two, -100_000)
    assert done["passed"] is False and "the lender would owe the user money" in done["issues"][0]
