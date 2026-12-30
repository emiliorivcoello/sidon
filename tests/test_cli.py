# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Every command, as the assistant runs it for a person who does not code: no traceback, a clear text, the right exit code."""

from __future__ import annotations

import json
import subprocess
import sys
from types import SimpleNamespace

import pytest
from conftest import PASSCODE, add_reader, approve
from openpyxl import load_workbook

from sidon import cli, interview
from sidon.home import Home

ROWS = "Date,Description,Amount,Balance\n2031-06-01,Sample Shop,-20.00,80.00\n2031-06-30,Sample Pay,50.00,130.00\n"


@pytest.fixture(autouse=True)
def own_repo(monkeypatch, tmp_path):
    """The commands work in an empty folder, never in the real repository."""
    root = tmp_path / "repo"
    root.mkdir()
    for name, module in list(sys.modules.items()):
        if name.startswith("sidon") and hasattr(module, "repo_root"):
            monkeypatch.setattr(module, "repo_root", lambda: root)
    return root


@pytest.fixture
def run(capsys):
    def call(*args: str) -> SimpleNamespace:
        capsys.readouterr()
        try:
            code = cli.main(list(args))
        except SystemExit as exc:
            code = exc.code or 0
        said = capsys.readouterr()
        assert "Traceback" not in said.err
        return SimpleNamespace(code=code, out=said.out, err=said.err, json=lambda: json.loads(said.out))

    return call


@pytest.fixture
def ready(run, two, tmp_path):
    """A user with a file and a reader for it."""
    (tmp_path / "june.csv").write_text(ROWS)
    add_reader(two, "everyday", account="everyday", type="csv", detect=["Date,Description,Amount"], date_formats=["%Y-%m-%d"],
               columns={"date": "Date", "text": "Description", "amount": "Amount", "balance": "Balance"})  # fmt: skip
    return SimpleNamespace(home=two, file=str(tmp_path / "june.csv"))


FILE = "FILE"
#: Each command before the setup: exit code, and a part of the text that tells what to do.
BEFORE = [
    (["read"], 2, "sidon setup"), (["read", FILE], 2, "sidon setup"), (["reader", "look", FILE], 2, "sidon setup"), (["reader", "draft", FILE], 2, "sidon setup"),
    (["reader", "test", FILE], 2, "sidon setup"), (["balance", "x", "1", "2031-01-01"], 2, "sidon setup"), (["refresh"], 2, "sidon setup"), (["split", "x"], 2, "sidon setup"), (["name"], 2, "sidon setup"), (["close", "2031-06"], 2, "sidon setup"),
    (["review"], 2, "sidon setup"), (["analysis"], 2, "sidon setup"), (["rule", "Sample", "Other"], 2, "sidon setup"), (["differences"], 2, "sidon setup"), (["save"], 2, "sidon setup"), (["publish"], 2, "sidon setup"),
    (["bill"], 2, "sidon setup"), (["plan"], 2, "sidon setup"), (["decision"], 2, "sidon setup"), (["check"], 2, "sidon setup"), (["open"], 2, "no saved data"), (["setup", "add", "card", '["Card"]'], 2, "sidon setup"),
    (["passcode", "change"], 2, "passcode"), (["passcode", "link", "https://example.com"], 2, "no passcode"),
    (["passcode", "link"], 2, "https"), (["status"], 0, "sidon setup"), (["passcode"], 0, "no passcode yet"), (["passcode", "cloud"], 0, "password manager"),
    (["setup"], 0, "Which accounts"), (["account"], 2, "sidon setup"), (["sort"], 2, "sidon setup"), (["category"], 2, "sidon setup"), (["statements"], 2, "sidon setup"), (["setup", "again", "bills"], 2, "sidon setup"), (["update", "--finish"], 0, ""), (["demo", "DEMO"], 0, "demo with fake data"),
]  # fmt: skip


@pytest.mark.parametrize(("args", "code", "text"), BEFORE, ids=lambda x: " ".join(x) if isinstance(x, list) else "")
def test_every_command_on_a_blank_folder(run, tmp_path, args, code, text):
    (tmp_path / "june.csv").write_text(ROWS)
    done = run(*[{FILE: str(tmp_path / "june.csv"), "DEMO": str(tmp_path / "demo")}.get(a, a) for a in args])
    assert done.code == code and text in (done.err if code else done.out)
    if code:
        assert done.err.startswith("Sidon: ") and done.out == "" and done.err.count("\n") == 1


def test_the_list_of_commands_is_complete():
    commands = set(cli.parser()._subparsers._group_actions[0].choices)
    assert commands == {args[0] for args, _, _ in BEFORE}


@pytest.mark.parametrize("args", [[], ["nope"], ["setup", "nope"], ["read", "--balance", "5"], ["balance", "x"], ["reader", "test"]])
def test_a_command_with_a_wrong_form_shows_the_usage(run, args):
    done = run(*args)
    assert done.code == 2 and "usage: sidon" in done.err


def test_the_version(run):
    from sidon import __version__

    assert run("--version").out.strip() == __version__


def test_setup_makes_a_blank_workbook_with_11_tabs(run, tmp_path):
    assert run("setup").json()["id"] == "track"
    home = Home()
    assert home.path == tmp_path / "my" and home.exists
    book = load_workbook(home.workbook)
    assert book.sheetnames == ["Balances", "One-Time Expenses", "Cash Flow", "Recurring Expenses", "Summary", "Net Worth Changes", "Years", "Accounts", "Portfolio", "Transactions", "Ledger", "Trial Balance"]
    assert all(sheet.max_row == 1 and sheet["A1"].value for sheet in book)


def test_setup_through_the_commands(run):
    assert run("setup", "answer", "My", "bank", "and", "my", "card").json()["id"] == "currency"
    assert run("setup", "answer", "USD").json()["id"] == "bank"
    assert Home().load("setup")["answers"]["track"] == "My bank and my card"
    assert run("setup", "answer", '[{"name": "Everyday"}]').json()["id"] == "about:everyday:type"
    assert run("setup", "answer", "a", "checking", "account").json()["ask"] == "At which bank or company is Everyday?"
    assert run("setup", "answer", '{"institution": "Example Bank", "balance": "130.00"}').json()["id"] == "investment"
    done = run("setup", "answer", "maybe")
    assert done.code == 2 and "Give a list of accounts" in done.err
    assert run("setup").json()["id"] == "investment"
    assert run("status").json()["setup"]["id"] == "investment"


@pytest.mark.parametrize(("args", "text"), [
    (["setup", "answer"], "Give the answer"), (["setup", "add"], "Give the kind and the list"), (["setup", "add", "card"], "Give the kind and the list"),
    (["setup", "add", "car", "[]"], "not a kind of account"), (["setup", "add", "card", "{"], "list of accounts"),
    (["read", "nope.pdf"], "There is no file nope.pdf"), (["read", FILE, "--account", "nope"], "no account 'nope'"),
    (["read", "--balance", "5", "2031-01-01"], "Name the file"), (["read", FILE, "--balance", "x", "2031-01-01"], "not an amount"),
    (["read", FILE, "--balance", "5", "June"], "not a date. Write it as YYYY-MM-DD"), (["read", FILE, "--period", "2031-06-01", "2032-06-01"], "future"),
    (["read", FILE, "--balance", "5", "2031-07-01"], "without `--balance`"),
    (["reader", "look", "nope.csv"], "There is no file"), (["reader", "test", FILE], "Name the reader"), (["reader", "test", FILE, "--reader", "x"], "no reader 'x'"),
    (["balance", "nope", "5", "2031-01-01"], "Accounts: everyday, card"), (["balance", "everyday", "5", "2031-01-01"], "uses statements"),
    (["rule", "Sample", "Nope"], "not a category"), (["rule", " ab ", "Other"], "at least 3 letters"), (["close", "2031-13"], "YYYY-MM"), (["close", "2031-07"], "has not ended"),
    (["refresh"], "Finish the setup"), (["differences"], "Run `sidon refresh`"), (["save"], "no passcode"), (["publish"], "Run `sidon refresh`"),
])  # fmt: skip
def test_mistakes_get_a_clear_text(run, ready, args, text):
    interview.keep(ready.home, "everyday", dict.fromkeys(interview.ASKS["bank"]))
    run("setup", "answer", "x")
    done = run(*[ready.file if a == FILE else a for a in args])
    assert done.code == 2 and done.err.startswith("Sidon: ") and text in done.err and done.err.count("\n") == 1


def test_reader_look_draft_and_test(run, ready, tmp_path):
    assert "Sample Shop" in run("reader", "look", ready.file).out
    spec = run("reader", "draft", ready.file).json()
    assert spec["columns"]["amount"] == "Amount" and spec["unsure"] == []
    done = run("reader", "test", ready.file, "--reader", "everyday")
    assert done.code == 0 and '"passed": true' in done.out and "Sample Shop" in done.out and '"closing": "$130.00"' in done.out
    old = tmp_path / "old.csv"
    old.write_bytes("日付,摘要,金額\n2031/06/01,見本商店,-500\n".encode("shift_jis"))
    assert "見本商店" in run("reader", "look", str(old), "--encoding", "shift_jis").out
    assert run("reader", "draft", str(old), "--encoding", "shift_jis").json()["encoding"] == "shift_jis"


def test_reader_look_at_a_pdf(run, ready, tmp_path):
    from sidon.demo import pdf

    path = tmp_path / "a.pdf"
    pdf(path, [[(50, "Example Harbor Bank"), (300, "5.00")]])
    assert run("reader", "look", str(path)).out == "Example Harbor Bank 5.00\n"
    assert "300-" in run("reader", "look", str(path), "--positions").out
    done = run("reader", "draft", str(path))
    assert done.code == 2 and "CSV files only" in done.err


def test_from_the_file_to_the_dashboard(run, ready, secret):
    home = ready.home
    home.save("accounts", home.load("accounts")[:1])
    interview.keep(home, "everyday", {"type": "checking", "institution": "Example Bank", "balance": {"amount": 13_000, "date": "2031-06-30"}})
    home.save("setup", {"answers": {k: "answered" for k in ("track", "income", "bills", *cli.setup_flow.KIND_QUESTIONS)}})
    [found] = run("read", ready.file).json()["files"]
    assert found["status"] == "added" and found["lines"] == 2
    assert run("setup").json()["id"] == "opening"
    assert run("setup", "answer", "approve").json()["id"] == "dashboard"
    assert run("refresh").code == 0
    assert run("status").json()["setup"] == "done" and PASSCODE not in run("status").out
    assert [row["text"] for row in run("review").json()["not_clear"]] == ["Sample Pay", "Sample Shop"]
    assert run("rule", " sample shop ", "Shopping").code == 0
    assert run("rule", "Sample Shop", "Groceries").code == 0
    assert home.load("rules")["text"] == [{"match": "Sample Shop", "category": "Groceries"}]
    assert run("rule", "見本", "Shopping").code == 0
    assert run("refresh").code == 0
    assert [row["text"] for row in run("review").json()["not_clear"]] == ["Sample Pay"]
    assert run("check").json() == {"passed": True, "problems": []}


def test_a_typed_balance(run, two):
    two.update_account("everyday", source="manual")
    assert "sidon refresh" in run("balance", "everyday", "-12.50", "2031-07-01").out
    assert two.load("balances") == [{"account": "everyday", "date": "2031-07-01", "amount": -1250}]


def test_the_account_list_shows_a_typed_balance(run, two):
    two.update_account("everyday", source="manual")
    run("balance", "everyday", "10.00", "2031-06-01")
    run("balance", "everyday", "12.50", "2031-07-01")
    assert run("account", "everyday").json()[0]["balance"] == "$12.50 on 2031-07-01, typed by the user"


def test_a_damaged_file_is_one_clear_line(run, two):
    (two.path / "accounts.json").write_text("{")
    for args in (["setup"], ["status"], ["read"], ["refresh"]):
        done = run(*args)
        assert done.code == 2 and "accounts.json is damaged" in done.err


def test_check_fails_when_a_kept_statement_changes(run, ready):
    run("read", ready.file)
    [record] = json.loads((ready.home.data / "statements.json").read_text()).values()
    (ready.home.path / record["file"]).unlink()
    done = run("check")
    assert done.code == 1 and not done.json()["passed"]


# Where this copy lives


@pytest.mark.parametrize(("address", "repository", "warned"), [
    (None, "none", False), ("https://github.com/person/my-sidon.git", "the user's own copy", False), ("git@github.com:Example/sidon.git", "the public Sidon repository", True),
])  # fmt: skip
def test_status_says_where_this_copy_lives(run, two, own_repo, address, repository, warned):
    subprocess.run(["git", "init", "-q", str(own_repo)], check=True)
    if address:
        subprocess.run(["git", "remote", "add", "origin", address], cwd=own_repo, check=True)
    (own_repo / "core-files.json").write_text('{"source": "https://github.com/example/sidon"}')
    found = run("status").json()
    assert (found["place"], found["repository"]) == ("computer", repository)
    assert any("Never commit or push here" in w for w in found["warnings"]) == warned


def test_status_says_if_work_is_not_saved(run, home, own_repo, secret, monkeypatch):
    assert run("status").json()["unsaved_work"] is False
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    assert run("status").json()["unsaved_work"] is True
    done = run("save")
    assert done.code == 0 and "Make a backup" in done.out and "push" not in done.out  # There is no repository here.
    found = run("status").json()
    assert found["unsaved_work"] is False and found["saved_before"] is True
    monkeypatch.setenv("SIDON_PLACE", "cloud")
    assert run("status").json()["place"] == "cloud"


def test_a_workbook_that_is_open_leaves_a_new_dashboard(run, ready, monkeypatch, secret):
    run("read", ready.file)
    approve(ready.home)
    monkeypatch.setattr(cli.workbook, "write", lambda home: (_ for _ in ()).throw(cli.SidonError("The workbook is open in another program.")))
    done = run("refresh")
    assert done.code == 2 and "open in another program" in done.err and "June 2031" in ready.home.dashboard.read_text(encoding="utf-8")


def test_a_full_disk_is_one_clear_line(run, ready, monkeypatch):
    monkeypatch.setattr(cli.intake, "add_file", lambda *a: (_ for _ in ()).throw(OSError(28, "No space left on device", "/x/y")))
    done = run("read", ready.file)
    assert done.code == 2 and "No space left on device (/x/y)" in done.err and done.err.count("\n") == 1


def test_check_finds_a_damaged_settings_file(run, two):
    (two.path / "money.json").write_text("{")
    assert "money.json is damaged" in run("check").err
