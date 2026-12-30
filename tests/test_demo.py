# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The demo: an invented person, built with the same steps as a real user."""

from __future__ import annotations

import json
import os

import pytest

from sidon import demo, runs
from sidon.home import Home, SidonError, read_json


def test_demo_agrees_with_itself(demo_once):
    home = Home(demo_once)
    result = read_json(home.data / "comparison.json")
    assert result["status"] == "timing" and result["open"] == []
    assert not [i for i in result["items"] if i["why"] != "timing"]


def test_the_numbers_of_the_demo(demo_once):
    """Card payments, savings and the loan are not spending. The salary, the interest and the shops count."""
    home = Home(demo_once)
    tracker, books = (read_json(home.data / f) for f in ("tracker.json", "books.json"))
    assert tracker["months"] == books["months"]
    for n, month in enumerate(demo.MONTHS):
        assert tracker["months"][month]["income"] == 420_000 + 2_100 + 90 * n
        assert 130_000 < sum(tracker["months"][month]["spending"].values()) < 190_000
    # The payment, less the interest, lowers the loan.
    loan = [tracker["balances"][m]["home-loan"]["amount"] for m in ["2030-12", *demo.MONTHS]]
    interest = [sum(-x["flow"] for x in tracker["lines"].values() if x["text"] == "Interest charge" and x["month"] == m) for m in demo.MONTHS]
    assert [b - a for a, b in zip(loan, loan[1:], strict=False)] == [i - 118_000 for i in interest]
    assert not [x["text"] for x in tracker["lines"].values() if x["flags"]]


def test_each_month_of_the_demo_is_closed(demo_once, monkeypatch):
    monkeypatch.setenv("SIDON_TODAY", demo.TODAY)
    home = Home(demo_once)
    log = runs.log(home)
    assert [r["month"] for r in log if r["state"] == "finished"] == [None, *demo.MONTHS]
    assert all(set(r["systems"].values()) == {"done"} and r["tests"] == [] for r in log if r["state"] == "finished")
    assert runs.warnings(home) == []


def test_the_demo_says_that_it_is_fake(demo_once):
    assert "fake" in (demo_once / "THIS-IS-A-DEMO").read_text()
    assert "Demo, fake data" in (demo_once / "dashboard.html").read_text(encoding="utf-8")
    words = ("Example", "Sample", "Demo", "Specimen", "Placeholder")
    names = {x["text"] for x in read_json(demo_once / "data" / "tracker.json")["lines"].values()}
    plain = {"Interest earned", "Interest charge", "Payment received", "Payment received, thank you", "Transfer to savings", "Transfer from everyday",
             "Contribution received", "Your contribution", "Employer contribution"}
    assert not [n for n in names - plain if not any(w in n for w in words)]


def test_the_demo_never_replaces_real_data(tmp_path):
    folder = tmp_path / "real"
    folder.mkdir()
    (folder / "accounts.json").write_text(json.dumps([]))
    with pytest.raises(SidonError, match="is not a demo folder"):
        demo.build(folder)
    assert [p.name for p in folder.iterdir()] == ["accounts.json"]


def test_the_demo_leaves_the_environment_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("SIDON_PASSCODE", "1112223334")
    monkeypatch.setattr(demo, "ANSWERS", [])  # Stop in the middle.
    before = dict(os.environ)
    with pytest.raises((AssertionError, SidonError)):
        demo.build(tmp_path / "demo")
    assert dict(os.environ) == before
