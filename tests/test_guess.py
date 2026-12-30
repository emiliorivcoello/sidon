# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The first category for a text without a rule. Both systems take it in the same way, and a rule always wins."""

from __future__ import annotations

import json

import pytest
from conftest import approve, keep, systems

from sidon import cli, guess
from sidon.home import CATEGORIES, write_json
from sidon.intake import store
from sidon.readers import csv_reader
from sidon.readers.base import to_json


@pytest.mark.parametrize("text, expected", [
    ("Placeholder Pharmacy 0042", "Health"), ("DEMO*NOODLES", "Eating out"), ("Example Foods", "Groceries"), ("Sample Payroll", "Income"), ("CITY PARKING 12", "Transport"),
    ("Annual fee", "Fees and interest"), ("Hotel Bar Sample", ""), ("Harbor Deli 12", "Eating out"), ("SAMPLE WINES", "Groceries"), ("Demo Cellular", "Utilities"), ("Example Garage", "Transport"), ("Barber Sample", "Health"), ("Transfer to Money Market", ""), ("Harbor Market 12", "Groceries"), ("EXAMPLE RENT A CAR SHELBY", "Travel"), ("Example Rent 0042", "Housing"), ("Sample Skin Care", "Health"), ("DEMO MKT", "Groceries"), ("Foreign exch rt adj fee", "Fees and interest"), ("Sample Studio", ""), ("Watermark Gallery", ""), ("Mobile payment", ""), ("Caf\u00e9 Muestra", "Eating out"),
])  # fmt: skip
def test_the_words(text, expected):
    assert guess.category(text) == expected


@pytest.mark.parametrize("kind, expected", [
    ("Merchandise & Supplies-Groceries", "Groceries"), ("Merchandise & Supplies-Internet Purchase", ""), ("Merchandise & Supplies-General Retail", "Shopping"), ("Restaurant-Bar & Caf\u00e9", "Eating out"), ("Transportation-Rail Services", "Transport"),
    ("Travel-Lodging", "Travel"), ("Business Services-Health Care Services", "Health"), ("Communications-Cable & Internet Comm", "Utilities"), ("Fees & Adjustments-Fees & Adjustments", "Fees and interest"),
    ("Payment", ""), ("Installment", ""), ("Other-Miscellaneous", ""), ("Food & Drink", "Eating out"), ("Gas", "Transport"), ("Personal", ""),
])  # fmt: skip
def test_the_category_of_the_bank(kind, expected):
    assert guess.of_bank(kind) == expected


def test_1_file_with_categories_helps_the_others(two):
    """The CSV prints a category. The PDF of the bank account has the same shop and prints none."""
    path = two.inbox / "card.csv"
    path.write_text("Date,Description,Amount (USD),Category\n06/09/2031,Unknown Place 0042,20.00,Restaurant-Restaurant\n06/10/2031,Example Foods,5.00,Travel-Airline\n"
                    "06/11/2031,Sample Studio 12,7.00,Other\n", encoding="utf-8")  # fmt: skip
    spec = csv_reader.draft(path, True)
    assert spec["columns"] == {"date": "Date", "text": "Description", "amount": "Amount (USD)", "kind": "Category"}
    sheet = csv_reader.read(path, spec, "USD")
    records = {"0": to_json("card", sheet) | {"reader": "test", "name": "test", "file": "test"}}
    write_json(two.data / "statements.json", records)
    keep(two, "everyday", "2031-06-01", "2031-06-30", 100_000, [("2031-06-02", "Unknown Place 0099", -900)])
    assert guess.fill(two) == {"Unknown Place 0042": "Eating out", "Unknown Place 0099": "Eating out", "Example Foods": "Groceries"}


def with_kinds(home, account, start, end, lines):
    """A file with a category for each line."""
    keep(home, account, start, end, 0, [x[:3] for x in lines])
    records = store(home)
    for x, (*_, kind) in zip(list(records.values())[-1]["lines"], lines, strict=True):
        x["kind"] = kind
    write_json(home.data / "statements.json", records)


def test_the_category_of_the_same_purchase_in_the_other_file(two):
    """The PDF cuts the name and adds words of the card. The account, the amount and the day show that it is the same purchase."""
    keep(two, "card", "2031-06-01", "2031-06-30", 0, [("2031-06-02", "SAMPLE LANTERN HOU Demo phone wallet", 900), ("2031-06-05", "Sample Orchid", 700), ("2031-06-20", "Sample Orchid", 700)])
    with_kinds(two, "card", "2031-06-01", "2031-06-30", [("2031-06-02", "Sample Lantern House", 900, "Restaurants"), ("2031-06-05", "Orchid 1", 700, "Travel"), ("2031-06-06", "Orchid 2", 700, "Groceries")])
    found = guess.fill(two)
    assert found["SAMPLE LANTERN HOU Demo phone wallet"] == found["Sample Lantern House"] == "Eating out"
    assert found["Sample Orchid"] == "Travel"  # Only the purchase of 5 June is in both files.


def test_a_credit_is_no_fee(two):
    with_kinds(two, "card", "2031-06-01", "2031-06-30", [("2031-06-02", "Sample statement credit", -900, "Fees & Adjustments"), ("2031-06-03", "Sample yearly amount", 900, "Fees & Adjustments")])
    assert guess.fill(two) == {"Sample yearly amount": "Fees and interest"}


@pytest.mark.parametrize("text, expected", [("Demo 12 Market St", ""), ("Demo Market", "Groceries"), ("Food & Wine Demo", ""), ("Demo Wine Shop", "Groceries"), ("Demo Wines", "Groceries")])
def test_a_word_with_2_meanings(text, expected):
    assert guess.category(text) == expected


def test_every_category_exists():
    assert set(guess.OF_BANKS) <= set(CATEGORIES)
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
