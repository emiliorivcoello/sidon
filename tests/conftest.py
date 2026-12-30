# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Shared parts of the tests. Every name, account and number in the tests is invented."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from sidon import compare, demo, intake, passcode, setup_flow
from sidon.books import journal
from sidon.home import CLOUD_MARKS, Home, write_json
from sidon.readers.base import Line, Statement, to_json
from sidon.tracker import engine

TODAY = "2031-07-20"
PASSCODE = "2718281830"
CODE = "fake" * 6


@pytest.fixture(autouse=True)
def safe(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """No test reads or writes the real data, the real passcode or the real clock."""
    monkeypatch.setenv("SIDON_HOME", str(tmp_path / "my"))
    monkeypatch.setenv("SIDON_CONFIG", str(tmp_path / "config"))
    monkeypatch.setenv("SIDON_TODAY", TODAY)
    for name in ("SIDON_PASSCODE", "SIDON_SETUP_CODE", "SIDON_OLD_PASSCODE", "SIDON_OLD_SETUP_CODE", "SIDON_DEVELOP", "SIDON_PLACE", *CLOUD_MARKS):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(passcode, "reveal", lambda title, secret: False)  # No test opens a window.


@pytest.fixture
def secret(monkeypatch: pytest.MonkeyPatch) -> tuple[str, str]:
    monkeypatch.setenv("SIDON_PASSCODE", PASSCODE)
    monkeypatch.setenv("SIDON_SETUP_CODE", CODE)
    return PASSCODE, CODE


@pytest.fixture
def home(tmp_path: Path) -> Home:
    """A blank start: only the folders and the blank settings files."""
    out = Home(tmp_path / "my")
    out.create()
    return out


@pytest.fixture
def two(home: Home) -> Home:
    """A user with one bank account and one card, in dollars. No statement yet."""
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "bank", [{"name": "Everyday"}])
    setup_flow.add_accounts(home, "card", [{"name": "Card"}])
    return home


@pytest.fixture(scope="session")
def demo_once(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("demo") / "my-demo"
    demo.build(folder)
    return folder


def add_reader(home: Home, name: str, **spec: object) -> None:
    write_json(home.readers / f"{name}.json", spec)


def keep(home: Home, account: str, start: str, end: str, opening: int | None, lines: list[tuple], *,
         closing: int | None = None, running: bool = False, holdings: list[tuple[str, int]] | None = None) -> None:  # fmt: skip
    """Store a statement as if Sidon had read a file. A line is (date, text, change, posted, hint);
    the last 2 are optional. `running` prints a balance on each line, as many CSV files do."""
    rows, balance = [], opening or 0
    for day, text, change, *more in lines:
        balance += change
        rows.append(Line(day, text, change, *more, balance=balance if running else None))
    sheet = Statement(start, end, rows, opening, balance if closing is None else closing, holdings=holdings or [])
    records = intake.store(home)
    records[f"{len(records):04d}"] = to_json(account, sheet) | {"reader": "test", "name": "test", "file": "test"}
    write_json(home.data / "statements.json", records)


def approve(home: Home) -> None:
    """Say yes to every starting balance that Sidon proposes."""
    for row in setup_flow.proposals(home):
        home.update_account(row["account"], opening={"date": row["date"], "amount": row["amount"]})


def systems(home: Home) -> SimpleNamespace:
    """Run both systems and the comparison in this process. It is faster than `runs.run_both`."""
    return SimpleNamespace(tracker=engine.run(home), books=journal.run(home), compared=compare.run(home))
