# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Both systems run each time, each run is in the log, and an old result never looks like a new one."""

from __future__ import annotations

import random
import subprocess
import sys
import time
from argparse import Namespace

import pytest
from conftest import approve, keep
from openpyxl import load_workbook

from sidon import cli, compare, dashboard, runs, setup_flow, workbook
from sidon.home import SidonError, read_json, write_json
from sidon.months import between, last_day
from sidon.readers.base import Line, Statement, to_json

RESULTS = ("tracker.json", "books.json", "comparison.json")


@pytest.fixture
def ready(two):
    keep(two, "everyday", "2031-05-01", "2031-05-31", 100_000, [("2031-05-02", "Shop", -1_000)])
    keep(two, "everyday", "2031-06-01", "2031-06-30", 99_000, [("2031-06-02", "Shop", -2_345)])
    approve(two)
    return two


@pytest.fixture
def break_system(monkeypatch):
    """Replace the program of 1 system with another one."""

    def change(system, code):
        start = subprocess.Popen

        def popen(command, **more):
            return start([sys.executable, "-c", code] if command[2] == f"sidon.{system}" else command, **more)

        monkeypatch.setattr(runs.subprocess, "Popen", popen)

    return change


def page(home):
    dashboard.write(home)
    return home.dashboard.read_text(encoding="utf-8")


@pytest.mark.parametrize("args", [{"command": "refresh"}, {"command": "close", "month": "2031-06", "accounts": '{"card": "later", "new": "no"}'}])
def test_both_systems_run_at_each_refresh_and_each_close(ready, args, capsys):
    cli.cmd_refresh(ready, Namespace(**args))
    started, finished = runs.log(ready)
    assert started["state"] == "started" and finished["state"] == "finished"
    assert (finished["kind"], finished["month"], finished["run"]) == (args["command"], args.get("month"), 1)
    assert finished["systems"] == {"tracker": "done", "books": "done", "comparison": "done"} and finished["status"] == "same"
    assert all((ready.data / r).exists() for r in RESULTS) and ready.dashboard.exists() and ready.workbook.exists()
    assert runs.warnings(ready) == [] and "Warning" not in page(ready)
    assert '"open": []' in capsys.readouterr().out


def test_the_systems_run_at_the_same_time(ready, monkeypatch):
    events, start = [], subprocess.Popen

    class Watched(start):
        def __init__(self, command, **more):
            events.append(f"start {command[2]}")
            super().__init__(command, **more)

        def communicate(self, *args, **more):
            events.append("wait")
            return super().communicate(*args, **more)

    monkeypatch.setattr(runs.subprocess, "Popen", Watched)
    runs.run_both(ready, "refresh")
    assert events == ["start sidon.tracker", "start sidon.books", "wait", "wait"]


def test_no_run_yet(ready):
    assert "The 2 systems have not run yet." in page(ready)


def test_no_run_without_a_starting_balance(two):
    with pytest.raises(SidonError, match="Finish the setup"):
        runs.run_both(two, "refresh")
    assert runs.log(two) == []


@pytest.mark.parametrize("system, name", [("tracker", "The tracker"), ("books", "The double-entry ledger")])
@pytest.mark.parametrize("code", ["raise ValueError('a <b>bad</b> file')", "pass"])
def test_a_failed_system(ready, break_system, system, name, code):
    cli.make(ready)
    runs.run_both(ready, "refresh")
    cli.make(ready)
    break_system(system, code)
    with pytest.raises(SystemExit):
        cli.cmd_refresh(ready, Namespace(command="refresh"))
    last = runs.log(ready)[-1]
    assert last["systems"][system] == "failed" and last["systems"]["comparison"] == "skipped"
    assert not (ready.data / f"{system}.json").exists() and not (ready.data / "comparison.json").exists()
    html = ready.dashboard.read_text(encoding="utf-8")
    assert f"{name} failed in the last run." in html and "The comparison did not run in the last run." in html
    assert "<b>bad</b>" not in html and ("a &lt;b&gt;bad" in html) == ("raise" in code)
    if system == "tracker":  # Without the tracker there is no number to show, and no old one either.
        assert "$976.55" not in html and "The last run gave no result." in html
        assert "Finish the setup" not in html


def test_a_failed_comparison(ready, monkeypatch):
    def broken(home):
        raise KeyError("x")

    monkeypatch.setattr(compare, "run", broken)
    row = runs.run_both(ready, "refresh")
    assert row["systems"]["comparison"] == "failed" and "KeyError" in row["errors"]["comparison"]
    assert "The comparison failed in the last run." in page(ready) and "No comparison" in page(ready)


def test_a_run_that_stops_in_the_middle(ready, monkeypatch):
    """The computer goes off during a run. The old page and the old workbook must not look current."""
    runs.run_both(ready, "refresh")
    cli.make(ready)
    assert "$966.55" in ready.dashboard.read_text(encoding="utf-8")

    def off(*args, **more):
        raise KeyboardInterrupt

    monkeypatch.setattr(runs.subprocess, "Popen", off)
    with pytest.raises(KeyboardInterrupt):
        runs.run_both(ready, "close", "2031-06")
    html = ready.dashboard.read_text(encoding="utf-8")
    assert "Run 2 stopped before it finished. Run it again." in html and "The close of June 2031 did not finish." in html
    assert "$966.55" not in html and not ready.workbook.exists() and not any((ready.data / r).exists() for r in RESULTS)
    monkeypatch.undo()
    assert runs.log(ready)[-1]["state"] == "started"


def test_a_half_line_in_the_log(ready):
    """The computer went off while Sidon wrote the log. The next run still works and still counts up."""
    runs.run_both(ready, "refresh")
    path = ready.data / "runs.jsonl"
    path.write_text(path.read_text() + path.read_text().splitlines()[0].replace('"run": 1', '"run": 2') + '\n{"run": 2, "sta')
    assert runs.warnings(ready)[0] == "Run 2 stopped before it finished. Run it again."
    assert runs.run_both(ready, "refresh")["run"] == 3
    assert [r["run"] for r in runs.log(ready)] == [1, 1, 2, 3, 3] and runs.warnings(ready) == []


@pytest.mark.parametrize("change", ["statement", "rule", "balance", "account"])
def test_new_data_makes_the_result_old(ready, change):
    runs.run_both(ready, "refresh")
    if change == "statement":
        keep(ready, "everyday", "2031-07-01", "2031-07-10", 96_655, [("2031-07-02", "Shop", -1)])
    elif change == "rule":
        ready.save("rules", {"text": [{"match": "Shop", "category": "Other"}], "lines": {}})
    elif change == "balance":
        ready.save("balances", [{"account": "x", "date": "2031-06-01", "amount": 1}])
    else:
        ready.update_account("everyday", opening={"date": "2031-04-30", "amount": 5})
    assert "Data changed after the last run of the 2 systems. Run a refresh." in page(ready)
    runs.run_both(ready, "refresh")
    assert runs.warnings(ready) == []


def test_a_close_that_failed_stays_on_the_page_until_it_is_done(ready, break_system, monkeypatch):
    break_system("books", "raise SystemExit(1)")
    runs.run_both(ready, "close", "2031-06")
    monkeypatch.undo()
    monkeypatch.setenv("SIDON_TODAY", "2031-07-20")
    runs.run_both(ready, "refresh")
    assert runs.warnings(ready) == ["The close of June 2031 did not finish."]
    runs.run_both(ready, "close", "2031-06")
    assert runs.warnings(ready) == []


def test_a_month_that_nobody_closed(ready, monkeypatch):
    runs.run_both(ready, "refresh")  # In July. June ended before the first run, so it is not due.
    assert runs.warnings(ready) == []
    monkeypatch.setenv("SIDON_TODAY", "2031-08-20")
    assert runs.warnings(ready) == []  # The statements for July still have time to arrive.
    monkeypatch.setenv("SIDON_TODAY", "2031-08-21")
    assert runs.warnings(ready) == ["July 2031 is not closed yet."]
    monkeypatch.setenv("SIDON_TODAY", "2032-01-05")
    assert runs.warnings(ready) == ["5 months are not closed yet, from July 2031 to November 2031."]
    monkeypatch.setenv("SIDON_TODAY", "2031-08-21")
    runs.run_both(ready, "close", "2031-07")
    assert runs.warnings(ready) == []


def test_the_open_differences_are_in_the_log(ready):
    keep(ready, "everyday", "2031-07-01", "2031-07-10", 5, [])
    row = runs.run_both(ready, "refresh")
    assert row["open"] == runs.log(ready)[-1]["open"] == ["break-everyday-2031-07-01"] and row["status"] == "error"


def test_the_workbook_of_a_failed_run_is_blank(ready, break_system):
    break_system("tracker", "raise SystemExit(1)")
    runs.run_both(ready, "refresh")
    assert load_workbook(workbook.write(ready))["Balances"].max_row == 1


def test_5_years_with_6_accounts_take_a_few_seconds(home):
    dice, records = random.Random(1), {}
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    for kind in ("bank", "bank", "card", "card", "loan", "investment"):
        account = setup_flow.add_accounts(home, kind, [{"name": f"Account {len(home.load('accounts'))}", "source": "statements"}])[0]
        balance = 100_000
        for month in between("2026-07", "2031-06"):
            days = sorted(dice.randrange(1, 29) for _ in range(30))
            lines = [Line(f"{month}-{d:02d}", f"Shop {dice.randrange(300)}", dice.randrange(-9_000, 9_000)) for d in days]
            sheet = Statement(f"{month}-01", last_day(month), lines, balance, balance := balance + sum(x.change for x in lines))
            records[f"{len(records):04d}"] = to_json(account, sheet)
    write_json(home.data / "statements.json", records)
    approve(home)
    start = time.process_time()  # The time of this work only. Other tests run on the same machine.
    assert runs.run_both(home, "refresh")["status"] == "same"
    cli.make(home)
    assert time.process_time() - start < 8  # About 4 seconds. It took 25 before.
    assert len(read_json(home.data / "tracker.json")["lines"]) == 6 * 60 * 30
