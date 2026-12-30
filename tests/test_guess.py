# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The first category for a text without a rule. Both systems take it in the same way, and a rule always wins."""

from __future__ import annotations

import json

import pytest
from conftest import approve, keep, systems

from sidon import cli, guess
from sidon.home import CATEGORIES


@pytest.mark.parametrize("text, expected", [
    ("Placeholder Pharmacy 0042", "Health"), ("DEMO*NOODLES", "Eating out"), ("Example Foods", "Groceries"), ("Sample Payroll", "Income"), ("CITY PARKING 12", "Transport"),
    ("Annual fee", "Fees and interest"), ("Hotel Bar Sample", ""), ("Harbor Deli 12", "Eating out"), ("SAMPLE WINES", "Groceries"), ("Demo Cellular", "Utilities"), ("Example Garage", "Transport"), ("Barber Sample", ""), ("Sample Studio", ""), ("Watermark Gallery", ""), ("Mobile payment", ""), ("Caf\u00e9 Muestra", "Eating out"),
])  # fmt: skip
def test_the_words(text, expected):
    assert guess.category(text) == expected


def test_every_category_exists():
    assert set(guess.WORDS) - {"Income"} <= set(CATEGORIES)


@pytest.fixture
def lines(two):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 100_000, [
        ("2031-06-02", "Example Foods", -4_000), ("2031-06-03", "Sample Payroll", 90_000), ("2031-06-04", "Example Foods", 500), ("2031-06-05", "Unknown Place", -700),
        ("2031-06-06", "Example Foods transfer", -900), ("2031-06-07", "Specimen Taxi", -1_100), ("2031-06-08", "Payroll service", -300)])  # fmt: skip
    keep(two, "card", "2031-06-01", "2031-06-30", 0, [("2031-06-09", "Example Foods", 2_000), ("2031-06-10", "Example Foods", -250)])
    approve(two)
    guess.fill(two)
    return two


def test_both_systems_use_the_guess(lines):
    done = systems(lines)
    assert done.compared["open"] == [] and {k: (v["category"], v["flags"]) for k, v in done.tracker["lines"].items()} == {k: (v["category"], v["flags"]) for k, v in done.books["lines"].items()}
    found = [(x["text"], x["flow"], x["category"], x["flags"]) for x in sorted(done.tracker["lines"].values(), key=lambda x: (x["account"] == "card", x["date"]))]
    assert found == [
        ("Example Foods", -4_000, "Groceries", []), ("Sample Payroll", 90_000, "Income", []),
        ("Example Foods", 500, "Income", ["no rule"]),  # Money in that is not a salary is not clear.
        ("Unknown Place", -700, "Uncategorized", ["no rule"]), ("Example Foods transfer", -900, "Transfer", ["other side not seen"]), ("Specimen Taxi", -1_100, "Transport", []),
        ("Payroll service", -300, "Uncategorized", ["no rule"]), ("Example Foods", -2_000, "Groceries", []), ("Example Foods", 250, "Groceries", []),
    ]  # fmt: skip


def run(capsys, *args):
    code = cli.main(list(args))
    done = capsys.readouterr()
    return done.out if code == 0 else done.err


def test_the_user_sees_what_is_not_clear_and_what_was_guessed(lines, capsys):
    systems(lines)
    found = json.loads(run(capsys, "review"))
    assert [g["text"] for g in found["not_clear"]] == ["Example Foods transfer", "Unknown Place", "Example Foods", "Payroll service"]
    assert [(g["text"], g["now"], g["times"]) for g in found["guessed"]] == [("Sample Payroll", "Income", 1), ("Example Foods", "Groceries", 3), ("Specimen Taxi", "Transport", 1)]
    assert "Saved: 3 rules" in run(capsys, "rule", '{"Example Foods": "Shopping", "Unknown Place": "Leisure", "Payroll service": "Other"}')
    done = systems(lines)
    assert done.compared["open"] == [] and "Groceries" not in done.tracker["months"]["2031-06"]["spending"]
    found = json.loads(run(capsys, "review", "--lines"))
    assert found["not_clear"] == [] and [g["text"] for g in found["guessed"]] == ["Sample Payroll", "Specimen Taxi"]
    # One line only: the other lines with this text keep their category.
    key = found["guessed"][1]["lines"][0].split()[0]
    assert "Saved: 1 line" in run(capsys, "rule", "--line", key, "Travel")
    done = systems(lines)
    assert done.tracker["lines"][key]["category"] == done.books["lines"][key]["category"] == "Travel"


def test_wrong_rules_save_nothing(lines, capsys):
    systems(lines)
    for args in (["rule", '{"Example Foods": "Shopping", "Unknown Place": "Nope"}'], ["rule", "Shop"], ["rule", "a", "b", "c"], ["rule", "--line", "nope", "Travel"], ["rule", '{"ab": "Other"}']):
        assert run(capsys, *args).startswith("Sidon: ")
    assert lines.load("rules") == {"text": [], "lines": {}}


def test_the_list_of_categories(lines, capsys):
    assert json.loads(run(capsys, "category")) == CATEGORIES
    assert json.loads(run(capsys, "category", "add", "Music lessons"))[-1] == "Music lessons"
    assert "already a category" in run(capsys, "category", "add", "music Lessons") and "already a category" in run(capsys, "category", "add", "transfer")
    run(capsys, "rule", "Unknown Place", "Music lessons")
    assert "still uses" in run(capsys, "category", "remove", "Music lessons")
    assert "Groceries" not in json.loads(run(capsys, "category", "remove", "Groceries"))
    # Without the category, there is no guess for it.
    assert "Example Foods" not in guess.fill(lines)
