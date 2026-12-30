# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""One line of a statement in parts. Every name and number is invented."""

from __future__ import annotations

import random
from argparse import Namespace

import pytest
from conftest import approve, keep, systems
from openpyxl import load_workbook

from sidon import cli, guess, runs, setup_flow, split
from sidon.home import SidonError, read_json, write_json


@pytest.fixture
def user(two):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 500_000, [("2031-06-05", "Example Foods", -10_000), ("2031-06-09", "Demo Studio", -2_000), ("2031-06-20", "Example salary", 300_000)])
    keep(two, "card", "2031-06-01", "2031-06-30", 0, [("2031-06-10", "Demo Fable", 4_000)])
    approve(two)
    run(two)
    return two


def run(home):
    guess.fill(home)
    out = systems(home)
    ours, theirs = ({i: {k: x[k] for k in ("text", "flow", "category", "flags", "alone", "date", "booked")} for i, x in s["lines"].items()} for s in (out.tracker, out.books))
    assert ours == theirs and out.compared["open"] == [] and out.books["trial_balance"] == 0
    return out


def line(home, text):
    return next(i for i, x in read_json(home.data / "tracker.json")["lines"].items() if x["text"].startswith(text))


def june(result):
    return result.tracker["months"]["2031-06"]


def test_food_and_a_gift(user):
    before = june(run(user))
    key = line(user, "Example Foods")
    said = split.save(user, key, {"Groceries": "60.00", "Family": "rest"})
    assert said == "Example Foods, $100.00 on 5 Jun 2031: $60.00 Groceries, $40.00 Family"
    result = run(user)
    assert june(result)["spending"] == before["spending"] | {"Groceries": 6_000, "Family": 4_000} and june(result)["income"] == before["income"]
    lines = result.tracker["lines"]
    assert [(lines[i]["text"], lines[i]["flow"]) for i in (key, key + "+part2")] == [("Example Foods: part 1 of 2", -6_000), ("Example Foods: part 2 of 2", -4_000)]
    assert all(sum(p[1] for p in e["postings"]) == 0 for e in result.books["entries"])


def test_a_note_an_account_and_a_card(user):
    setup_flow.add_accounts(user, "investment", [{"name": "Demo Fund"}])
    user.update_account("demo-fund", source="manual", opening={"date": "2031-05-31", "amount": 0})
    setup_flow.type_balance(user, "demo-fund", "510.00", "2031-06-30")
    split.save(user, line(user, "Example salary"), [{"category": "Income", "amount": "2,600.00"}, {"category": "Travel", "amount": "rest", "note": "Hotel that the company pays back"}])
    split.save(user, line(user, "Demo Fable"), [{"category": "Shopping", "amount": 15}, {"category": "Leisure", "amount": "5.00"}, {"category": "Health", "amount": "rest"}])
    split.save(user, line(user, "Demo Studio"), [{"category": "Leisure", "amount": "12.00"}, {"category": "", "account": "demo-fund", "amount": "8.00"}])
    result = run(user)
    assert june(result) == {"income": 260_000, "spending": {"Groceries": 10_000, "Travel": -40_000, "Shopping": 1_500, "Leisure": 1_700, "Health": 2_000}}
    assert "Example salary: Hotel that the company pays back" in {x["text"] for x in result.tracker["lines"].values()}
    assert result.tracker["portfolio"]["2031-06"]["demo-fund"] == {"value": 51_000, "put_in": 800, "growth": 50_200}


@pytest.mark.parametrize(("parts", "text"), [
    ({"Groceries": "60.00", "Family": "30.00"}, 'The parts add up to $90.00, and the line is $100.00. Use "rest" for the last part.'),
    ({"Groceries": "60.00", "Family": "50.00"}, "The parts add up to $110.00, and the line is $100.00."),
    ({"Groceries": "100.00", "Family": "rest"}, "The parts add up to $100.00, and the line is $100.00."),
    ({"Groceries": "rest", "Family": "rest"}, 'Only 1 part can be "rest"'),
    ({"Groceries": "-60.00", "Family": "rest"}, "above 0"), ({"Groceries": "100.00"}, "2 parts or more"), ("60", "2 parts or more"), ([{"amount": "5"}, 3], "2 parts or more"),
    ({"Groceries": "60.00", "Food": "rest"}, "'Food' is not a category"), ({"Groceries": "60.00", "Duplicate": "rest"}, "is not a category"), ({"Groceries": "much", "Family": "rest"}, "not an amount"),
    ([{"category": "Groceries", "amount": "60.00"}, {"category": "x", "account": "nope", "amount": "rest"}], "nope"),
])  # fmt: skip
def test_parts_that_are_wrong(user, parts, text):
    with pytest.raises(SidonError) as error:
        split.save(user, line(user, "Example Foods"), parts)
    assert text in str(error.value) and "splits" not in user.load("rules")


def test_change_the_parts_and_take_them_away(user):
    key, first = line(user, "Example Foods"), run(user).tracker
    user.save("rules", user.load("rules") | {"lines": {key: "Travel"}})
    write_json(user.tests / f"{key}.json", {"line": key, "category": "Travel", "why": "x"})
    split.save(user, key, {"Groceries": "60.00", "Family": "rest"})
    assert june(run(user))["spending"]["Groceries"] == 6_000 and not list(user.tests.glob("*.json"))
    split.save(user, key, {"Groceries": "10.00", "Family": "rest"})  # The whole line is still 100.00.
    assert june(run(user))["spending"]["Family"] == 9_000
    with pytest.raises(SidonError, match="no line"):
        split.save(user, key + "+part2", {"Groceries": "10.00", "Family": "rest"})
    assert split.undo(user, key) == "Example Foods" and run(user).tracker == first
    with pytest.raises(SidonError, match="no parts"):
        split.undo(user, key)


def test_the_choice_for_1_part_counts(user):
    key = line(user, "Example Foods")
    split.save(user, key, {"Groceries": "60.00", "Family": "rest"})
    rules = user.load("rules")
    user.save("rules", rules | {"lines": rules["lines"] | {key + "+part2": "Travel"}})
    assert june(run(user))["spending"]["Travel"] == 4_000


def test_a_split_that_lost_its_line(user):
    split.save(user, line(user, "Example Foods"), {"Groceries": "60.00", "Family": "rest"})
    runs.run_both(user, "refresh")
    assert runs.warnings(user) == []
    records = read_json(user.data / "statements.json")
    write_json(user.data / "statements.json", {"card": records["0001"]})
    keep(user, "everyday", "2031-06-01", "2031-06-30", 500_000, [("2031-06-05", "EXAMPLE FOODS 0042", -10_000)])
    runs.run_both(user, "refresh")
    assert runs.warnings(user) == ["You divided Example Foods of 5 Jun 2031 into parts. That line is not the same any more, so the parts do not count. Divide it again."]


def test_the_command_and_the_workbook(user, capsys):
    cli.cmd_split(user, Namespace(line="example f", parts=None, off=False))
    key = capsys.readouterr().out.split()[0]
    assert key == line(user, "Example Foods")
    cli.cmd_split(user, Namespace(line=key, parts='{"Groceries": "60.00", "Family": "rest"}', off=False))
    cli.cmd_refresh(user, Namespace(command="refresh"))
    texts = [r[2].value for r in load_workbook(user.workbook)["Transactions"].iter_rows()]
    assert "Example Foods: part 1 of 2" in texts and "Example Foods: part 2 of 2" in texts
    with pytest.raises(SidonError, match="A rule still uses Family"):
        cli.cmd_category(user, Namespace(action="remove", name="Family"))
    cli.cmd_split(user, Namespace(line=key, parts=None, off=True))
    cli.cmd_split(user, Namespace(line="nothing like this", parts=None, off=False))
    assert "is 1 line again" in (said := capsys.readouterr().out) and "No line has the text" in said


@pytest.mark.parametrize("seed", range(25))
def test_random_parts_change_no_balance(two, seed):
    r = random.Random(seed)
    setup_flow.add_accounts(two, "bank", [{"name": "Savings"}])
    texts = ["Example Foods", "Transfer to savings", "Payment received", "Demo Fable", "Demo refund", "Interest"]
    for account in ("everyday", "card", "savings"):
        keep(two, account, "2031-06-01", "2031-06-30", 100_000, sorted((f"2031-06-{r.randint(1, 30):02d}", r.choice(texts), r.choice([-1, 1]) * r.choice([1_000, 2_000, 5_000])) for _ in range(6)))
    approve(two)
    first = run(two)
    for i, x in list(first.tracker["lines"].items()):
        if r.random() < 0.5 and "+" not in i:
            size = r.randint(1, abs(x["flow"]) - 1)
            split.save(two, i, [{"category": r.choice(["Groceries", "Transfer", "Income", "Travel"]), "amount": f"{size / 100:.2f}"}, {"category": r.choice(["Family", "Transfer"]), "amount": "rest"}])
    second = run(two)
    assert second.tracker["balances"] == first.tracker["balances"] and sum(x["flow"] for x in second.tracker["lines"].values()) == sum(x["flow"] for x in first.tracker["lines"].values())
