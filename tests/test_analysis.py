# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The Analysis tab: the facts are correct, and a note can never hold a number that Sidon does not know."""

from __future__ import annotations

import json
import re

import pytest
from conftest import approve, keep

from sidon import analysis, cli, dashboard, runs, setup_flow
from sidon.home import Home, SidonError
from sidon.months import between, last_day


@pytest.fixture
def four(two):
    """4 months: 1,000.00 of income, 100.00 of food, and in June 100.00 more of shopping."""
    two.save("rules", {"text": [{"match": "Salary", "category": "Income"}, {"match": "Food", "category": "Groceries"}, {"match": "Shoes", "category": "Shopping"}], "lines": {}})
    have = 500_000
    for month in between("2031-03", "2031-06"):
        lines = [(f"{month}-01", "Salary", 100_000), (f"{month}-05", "Food shop", -10_000), *([(f"{month}-09", "Shoes shop", -10_000)] if month == "2031-06" else [])]
        keep(two, "everyday", f"{month}-01", last_day(month), have, lines)
        have += sum(x[2] for x in lines)
    return two


def page_of(home) -> dashboard.Page:
    approve(home)
    assert set(runs.run_both(home, "refresh")["systems"].values()) == {"done"}
    return dashboard.Page(home)


def titles(page, month="2031-06"):
    return {f["title"]: f for f in analysis.facts(page, month)}


def test_the_numbers_of_a_month(four):
    n = analysis.numbers(page_of(four), "2031-06")
    assert (n["income"], n["spending"], n["kept"], n["kept_percent"]) == (100_000, 20_000, 80_000, 80)
    assert (n["usual_spending"], n["more_than_usual"], n["more_than_usual_percent"], n["usual_kept_percent"]) == (10_000, 10_000, 100, 90)
    assert {c["name"]: (c["amount"], c["usual"], c["percent"]) for c in n["categories"]} == {"Groceries": (10_000, 10_000, 50), "Shopping": (10_000, 0, 50)}
    assert n["net_worth_change"] == 80_000


def test_what_stands_out(four):
    found = titles(page_of(four))
    assert found["You spent $100.00 more than usual"]["kind"] == "watch"
    assert found["You spent $100.00 more than usual"]["text"] == "You spent $200.00 in June 2031. The average of the 3 months before is $100.00. The change is 100%."
    assert found["Shopping: $100.00 more than usual"]["text"] == "$100.00 in June 2031. The average of the 3 months before is $0.00."
    assert "Food shop looks like a regular bill" in found
    assert list(found.values())[0]["kind"] == "watch"


def test_the_first_month_compares_with_nothing(four):
    page = page_of(four)
    assert not [t for t in titles(page, "2031-03") if "usual" in t or "regular" in t]
    assert "Your spending is about the same as before" in titles(page, "2031-05")


def test_a_month_with_a_missing_statement(four):
    """The card stops on 17 July. "Less than usual" would be wrong, because the rest is not there yet."""
    keep(four, "card", "2031-02-18", "2031-07-17", 0, [("2031-07-03", "Food shop", 2_000), ("2031-07-04", "Shoes shop", 30_000)])
    page = page_of(four)
    assert page.not_complete("2031-07") and page.latest() == "2031-06"
    found = titles(page, "2031-07")
    assert "Shopping: $266.67 more than usual" in found and "You spent $186.67 more than usual" in found
    assert not [t for t in found if "less than usual" in t or "same as before" in t or "You kept" in t]
    assert "is $133.33 each month" in next(f["text"] for t, f in found.items() if "bank accounts cover" in t)
    assert analysis.numbers(page, "2031-07")["not_complete"] == page.not_complete("2031-07")
    assert analysis.before(page, "2031-08") == []


def test_more_spending_than_income(two):
    two.save("rules", {"text": [{"match": "Salary", "category": "Income"}], "lines": {}})
    keep(two, "everyday", "2031-06-01", "2031-06-30", 50_000, [("2031-06-01", "Salary", 10_000), ("2031-06-02", "Shop", -30_000)])
    found = titles(page_of(two))
    assert found["You spent more than your income"]["text"] == "The difference is $200.00."
    assert found["Your bank accounts cover 1.0 months"]["kind"] == "info"


def test_debts(home):
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "card", [{"name": "Card", "limit": "1000", "rate": "20"}])
    setup_flow.add_accounts(home, "loan", [{"name": "Car loan", "rate": "12", "payment": "100"}, {"name": "Old loan", "rate": "12", "payment": "5"}])
    keep(home, "card", "2031-06-01", "2031-06-30", 40_000, [("2031-06-05", "Shop", 5_000)])
    keep(home, "car-loan", "2031-06-01", "2031-06-30", 100_000, [])
    keep(home, "old-loan", "2031-06-01", "2031-06-30", 100_000, [])
    page = page_of(home)
    found = titles(page)
    assert found["Card uses 45% of its limit"]["text"] == "You owe $450.00. The limit is $1,000.00."
    # 12% a year on 1,000.00 is 10.00 a month. The card had no interest line, so it counts nothing.
    assert "Interest costs about $20.00 each month" in found
    # 1,000.00 at 1% a month with 100.00: the 11th payment ends it.
    assert "Car loan ends in about May 2032" in found
    assert found["The payment for Old loan is too small"]["kind"] == "watch"


def test_a_bill_that_did_not_come(four):
    four.save("money", {"income": [], "bills": [{"name": "Rent", "amount": 90_000, "every": "month", "day": 1, "match": "Rent"}, {"name": "Food", "amount": 10_000, "every": "month", "day": 1, "match": "Food"}]})
    found = titles(page_of(four))
    assert "No payment for Rent" in found and "No payment for Food" not in found and "Food shop looks like a regular bill" not in found


def note(text="You spent $200.00.", **more):
    return {"kind": "good", "title": "June", "text": text} | more


@pytest.mark.parametrize("text", ["You spent $200.00.", "You spent about $200.", "It is 80% of your income.", "Your 2 shops took USD 100.00 each.", "In June 2031 you had 4 lines.", "Net worth: $8,500.00, or $8,500."])
def test_a_note_with_known_numbers(four, text):
    page = page_of(four)
    analysis.save(four, page, "2031-06", [note(text)])
    assert four.load("analysis") == {"2031-06": [note(text)]}


@pytest.mark.parametrize("text, wrong", [("You spent $201.00.", "201.00"), ("It is 81% of your income.", "81%"), ("You can save 1,234 a year.", "1234"), ("You kept $800.00 and lost $3.50.", "3.50")])
def test_a_note_with_an_invented_number(four, text, wrong):
    page = page_of(four)
    with pytest.raises(SidonError, match=f"does not know these numbers for June 2031: {re.escape(wrong)}"):
        analysis.save(four, page, "2031-06", [note(), note(text)])
    assert four.load("analysis") == {}


@pytest.mark.parametrize("notes", ["text", [1], [{"kind": "good", "title": "x"}], [note(kind="secret")], [note(state="done")], [note(kind="report")], [note(kind="report", state="perfect")], [note(extra=1)], [note(title="x" * 81)], [note()] * 7])
def test_a_note_with_the_wrong_form(four, notes):
    with pytest.raises(SidonError):
        analysis.save(four, page_of(four), "2031-06", notes)
    assert four.load("analysis") == {}


def test_a_note_goes_away_when_its_number_changes(four):
    analysis.save(four, page_of(four), "2031-06", [note("You spent $200.00."), note("You kept something.")])
    four.save("rules", four.load("rules") | {"text": [{"match": "Shoes", "category": "Transfer"}, *four.load("rules")["text"][:2]]})
    good, old = analysis.notes(page_of(four), "2031-06")
    assert [n["text"] for n in good] == ["You kept something."] and old == 1
    assert "1 note used numbers that changed later" in dashboard.render(four)


def test_the_command(four, capsys):
    page_of(four)
    cli.main(["refresh"])
    capsys.readouterr()
    cli.main(["analysis"])
    shown = json.loads(capsys.readouterr().out)
    assert shown["month"] == "2031-06" and shown["spending"] == "$200.00" and shown["kept_percent"] == "80%" and shown["facts"] and shown["notes"] == []
    cli.main(["analysis", "2031-06", "--notes", json.dumps([note("<b>You</b> spent $200.00.", kind="report", state="better")])])
    page = four.dashboard.read_text(encoding="utf-8")
    assert "&lt;b&gt;You&lt;/b&gt; spent $200.00." in page and '<span class="badge better">Better</span>' in page
    cli.main(["analysis", "2031-06", "--notes", "[]"])
    assert four.load("analysis") == {} and "badge better" not in four.dashboard.read_text(encoding="utf-8")


def test_text_of_other_currencies(two):
    for code, text, good in (("JPY", "¥1,234", {"1234"}), ("CHF", "CHF 1,234.50 and 3%", {"1234.50"}), ("EUR", "€5 or 5 things", {"5"})):
        assert analysis._found(text, code)[0] == good


def test_the_notes_of_the_demo(demo_once):
    home = Home(demo_once)
    page = dashboard.Page(home)
    assert [len(analysis.notes(page, m)[0]) for m in ("2031-05", "2031-06")] == [1, 3]


def test_a_loan_that_starts_later_needs_no_cash_now(home):
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "bank", [{"name": "Everyday"}])
    setup_flow.add_accounts(home, "loan", [{"name": "New loan", "rate": "12", "payment": "500"}])
    keep(home, "everyday", "2031-05-01", "2031-06-30", 300_000, [("2031-05-05", "Corner Shop", -100_000)])
    keep(home, "new-loan", "2031-06-01", "2031-06-30", 0, [("2031-06-20", "Loan paid out", 900_000, "", "transfer")])
    page = page_of(home)
    assert "Your bank accounts cover 2.0 months" in {f["title"] for f in analysis.facts(page, "2031-05")}


def test_a_debt_that_goes_down_has_no_payment_that_is_too_small(home):
    """The payment on file can be only a part of the real one. The balances know better."""
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "loan", [{"name": "Old loan", "rate": "12", "payment": "5"}])
    keep(home, "old-loan", "2031-05-01", "2031-05-31", 100_000, [])
    keep(home, "old-loan", "2031-06-01", "2031-06-30", 100_000, [("2031-06-05", "Principal", -3_000, "", "payment")])
    found = titles(page_of(home))
    assert not [t for t in found if "too small" in t or "ends in" in t]
