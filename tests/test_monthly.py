# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The monthly check: Sidon says which account has no statement, and a month closes only when the user answered."""

from __future__ import annotations

import json
from argparse import Namespace

import pytest
from conftest import approve, keep, systems
from test_readers_forms import make

from sidon import cli, dashboard, intake, monthly, runs, setup_flow, sorting
from sidon.home import Home, SidonError, read_json, write_json


@pytest.fixture
def day(monkeypatch):
    return lambda text: monkeypatch.setenv("SIDON_TODAY", text)


@pytest.fixture
def card(home: Home, day) -> Home:
    """Example Card has a statement until the 20th of January, February and March 2031. The bank has every month."""
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "bank", [{"name": "Everyday"}])
    setup_flow.add_accounts(home, "card", [{"name": "Example Card"}])
    for n, last in enumerate((31, 28, 31, 30, 31), 1):
        paper(home, "everyday", f"2031-{n:02d}-01", f"2031-{n:02d}-{last}")
    paper(home, "example-card", "2030-12-21", "2031-01-20")
    paper(home, "example-card", "2031-01-21", "2031-02-20")
    paper(home, "example-card", "2031-02-21", "2031-03-20")
    day("2031-05-05")
    approve(home)
    return home


def paper(home: Home, account: str, start: str, end: str, opening: int = 1_000, lines: tuple = ()) -> None:
    """A statement of the bank, and not a download with dates that the user chose."""
    keep(home, account, start, end, opening, list(lines))
    records = intake.store(home)
    write_json(home.data / "statements.json", records | {(last := list(records)[-1]): records[last] | {"name": f"{last}.pdf"}})


def missing(home: Home, account: str = "") -> list[str]:
    return [m["text"] for m in intake.coverage(home) if not account or m["account"] == account]


def close(home: Home, capsys, month: str, said: dict | None = None, code: int = 0) -> dict:
    try:
        cli.cmd_refresh(home, Namespace(command="close", month=month, changed=False, accounts=json.dumps(said) if said else None))
        done = 0
    except SystemExit as stop:
        done = stop.code
    assert done == code
    return json.loads(capsys.readouterr().out)


def test_a_forgotten_statement(card, capsys, day):
    question = "Example Card: the statement for 21 Mar 2031 to about 20 Apr 2031 is not there. Did you forget it, does it come later, or is the account closed?"
    assert missing(card) == [question]
    # Sidon does not close April before the user answered. The systems did not run.
    found = close(card, capsys, "2031-04", code=3)
    assert found["closed"] is False and found["ask"] == [question, "Did you open a new account, a card or a loan in April 2031?"] and "--accounts" in found["how"]
    assert {a["account"]: a["state"] for a in found["accounts"]} == {"everyday": "here", "example-card": "missing"} and not runs.log(card)
    # The user adds the statement.
    paper(card, "example-card", "2031-03-21", "2031-04-20")
    assert missing(card) == [] and close(card, capsys, "2031-04", code=3)["ask"] == ["Did you open a new account, a card or a loan in April 2031?"]
    found = close(card, capsys, "2031-04", {"new": "no"})
    assert found["closed"] is True and found["accounts"]["Example Card"] == "here. Statements until 20 Apr 2031. The next one has the rest of the month."
    assert found["not_complete"] == ["Example Card: the statements reach 20 Apr 2031."]


def test_the_statement_comes_later(card, capsys, day):
    found = close(card, capsys, "2031-04", {"example-card": "later", "new": "no"})
    assert found["closed"] is True and found["accounts"]["Example Card"].startswith("comes later") and found["not_complete"]
    assert missing(card), "Sidon still says that it is not there"
    day("2031-06-05")
    # The next month asks again.
    assert "2 statements are not there, from 21 Mar 2031 to about 20 May 2031" in close(card, capsys, "2031-05", code=3)["ask"][0]


def test_the_account_is_closed(card, capsys, day):
    card.update_account("example-card", opening={"date": "2030-12-20", "amount": 0})
    records = intake.store(card)
    write_json(card.data / "statements.json", {k: r | ({"opening": 0, "closing": 0, "printed": dict.fromkeys(r["printed"], 0)} if r["account"] == "example-card" else {}) for k, r in records.items()})
    found = close(card, capsys, "2031-04", {"example-card": "closed 2031-03-25", "new": "no"})
    assert found["accounts"].get("Example Card") is None and card.account("example-card")["closed"] == "2031-03-25" and missing(card) == []
    day("2031-06-05")
    assert close(card, capsys, "2031-05", code=3)["ask"] == ["Did you open a new account, a card or a loan in May 2031?"]
    assert [a["state"] for a in monthly.look(card, "2031-03") if a["account"] == "example-card"] == ["closed"]
    # A statement after that day: perhaps the account is open again.
    paper(card, "example-card", "2031-04-21", "2031-05-20", 0)
    assert "Is it open again?" in missing(card, "example-card")[0]


def test_a_closed_account_that_still_counts(card):
    setup_flow.change_account(card, "example-card", "closed", ["2031-03-25"])
    [text] = missing(card, "example-card")
    assert text.startswith("Example Card: it is closed, but $10.00 still counts as debt.")


def test_the_bank_sends_no_statement(card, capsys, day):
    """A card that nobody uses. The bank sends no statement for a month without a purchase."""
    found = close(card, capsys, "2031-04", {"example-card": "none", "new": "no"})
    assert found["accounts"]["Example Card"].startswith("no statement") and found["not_complete"] == [] and missing(card) == []
    day("2031-06-05")
    assert "the statement for 21 Apr 2031 to about 20 May 2031 is not there" in missing(card)[0], "only the months of the answer are quiet"


def test_the_rhythm_of_each_account(home, day):
    """A plan with 1 statement each quarter is not late in May. A card is late 7 days after its usual day."""
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "retirement", [{"name": "Example Plan"}])
    paper(home, "example-plan", "2030-10-01", "2030-12-31")
    paper(home, "example-plan", "2031-01-01", "2031-03-31")
    for today, late in (("2031-05-20", False), ("2031-07-06", False), ("2031-07-07", True)):
        day(today)
        assert bool(missing(home)) == late
    assert "from" not in missing(home)[0] and "1 Apr 2031 to about 30 Jun 2031" in missing(home)[0]
    assert [a["state"] for m in ("2031-05", "2031-06") for a in monthly.look(home, m)] == ["not due yet", "missing"]
    assert monthly.look(home, "2031-03")[0]["state"] == "here" and "ask" not in (row := monthly.look(home, "2031-05")[0]) and "The next one has this month" in row["note"]


def test_a_hole_that_the_balance_hides(card):
    """The balance is the same before and after the forgotten month, so the balances do not show it."""
    paper(card, "example-card", "2031-04-21", "2031-05-20")
    [found] = [m for m in intake.coverage(card) if m["account"] == "example-card"]
    assert (found["type"], found["from"], found["to"]) == ("gap", "2031-03-21", "2031-04-20")
    assert dashboard.Page(card).not_complete("2031-04")
    monthly.answer(card, "2031-04", {"example-card": "none"})
    assert missing(card, "example-card") == []


def test_a_typed_value(card, capsys, day):
    setup_flow.add_accounts(card, "other-debt", [{"name": "Family loan", "balance": "500.00", "date": "2031-03-31"}])
    setup_flow.add_accounts(card, "property", [{"name": "Home", "source": "manual", "balance": "9000.00", "date": "2030-12-31"}])
    paper(card, "example-card", "2031-03-21", "2031-04-20")
    assert missing(card) == []
    day("2031-05-07")
    [text] = missing(card)
    assert text == "Family loan: the newest value is from 31 Mar 2031. How much do you owe on it now, or did it not change? Or is the account closed?"
    assert close(card, capsys, "2031-04", code=3)["ask"][0] == text
    found = close(card, capsys, "2031-04", {"family-loan": "same", "new": "no"})
    assert found["closed"] and found["accounts"]["Family loan"] == "here. Value of 30 Apr 2031." and {"account": "family-loan", "date": "2031-04-30", "amount": 50_000} in card.load("balances")
    day("2032-01-20")
    assert any(t.startswith("Home: the newest value is from 31 Dec 2030") for t in missing(card))


def test_an_older_month_does_not_ask_about_new_accounts(card, capsys):
    assert close(card, capsys, "2031-02")["closed"] is True


def test_an_account_that_opened_later(card, day):
    setup_flow.add_accounts(card, "card", [{"name": "New card"}])
    assert [a["state"] for a in monthly.look(card, "2031-04") if a["account"] == "new-card"] == ["missing"]
    paper(card, "new-card", "2031-04-10", "2031-05-09")
    assert [a["account"] for a in monthly.look(card, "2031-03")] == ["everyday", "example-card"]


@pytest.mark.parametrize(("said", "why"), [
    ("no", "Give the answers"), ({"nope": "later"}, "There is no account"), ({"example-card": "forgot"}, "is not an answer for Example Card"), ({"new": "yes"}, "add it first"),
    ({"example-card": "same"}, "is not an answer"), ({"example-card": "closed"}, "When was Example Card closed"), ({"example-card": "closed soon"}, "not a date"), ({"example-card": "closed 2031-09-01"}, "in the future"),
])  # fmt: skip
def test_a_wrong_answer_saves_nothing(card, said, why):
    with pytest.raises(SidonError, match=why):
        monthly.answer(card, "2031-04", {"everyday": "later"} | said if isinstance(said, dict) else said)
    assert monthly.answers(card) == {} and not card.account("example-card").get("closed")


def test_a_download_with_chosen_dates_goes_to_the_end_of_the_month(card):
    records = intake.store(card)
    keep(card, "example-card", "2031-03-21", "2031-04-10", 1_000, [])
    records = intake.store(card)
    last = list(records)[-1]
    write_json(card.data / "statements.json", records | {last: records[last] | {"typed_period": ["2031-03-21", "2031-04-10"]}})
    assert "11 Apr 2031 to about 30 Apr 2031" in [a for a in monthly.look(card, "2031-04") if a["account"] == "example-card"][0]["ask"]


def test_the_dashboard_shows_each_account(card):
    runs.run_both(card, "refresh")
    page = dashboard.Page(card)
    html = dashboard._accounts(page, "2031-04")
    assert "Your accounts in April 2031" in html and html.count("Here") == 1 and html.count("Missing") == 1
    assert read_json(card.data / monthly.FILE) is None


BILL = """
Example Card bill
Invoice date: {day}
Previous balance ${a}
{bought} Demo Noodle Bar $20.00
New balance ${b}
"""


def bill(home, day_text, bought, a, b):
    text = BILL.format(day=day_text, bought=bought, a=a, b=b)
    return make(home.inbox / f"{day_text.replace('/', '-')}.pdf", text)


@pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0), (1, 2, 0)])
def test_a_bill_date_that_moves(home, day, order):
    """Each bill prints only its own date: 29 January, 27 February and 30 March. Between them is no hole, and no day counts 2 times."""
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "card", [{"name": "Example Card", "institution": "Example Card"}])
    day("2031-04-02")
    bills = [("01/29/2031", "01/05/2031", "100.00", "120.00"), ("02/27/2031", "02/03/2031", "120.00", "140.00"), ("03/30/2031", "02/28/2031", "140.00", "160.00")]
    for b in bills:
        bill(home, *b)
    [row] = sorting.sort(home)
    assert row["next"] == "read"
    for n in order:
        assert intake.add_file(home, home.inbox / f"{bills[n][0].replace('/', '-')}.pdf")["status"] == "added"
    kept = sorted((r["start"], r["end"]) for r in intake.store(home).values())
    assert kept == [("2030-12-30", "2031-01-29"), ("2031-01-30", "2031-02-27"), ("2031-02-28", "2031-03-30")]
    assert not missing(home) and intake.reread(home) == []
    approve(home)
    got = systems(home)
    assert got.compared["items"] == [] and got.tracker["balances"]["2031-03"]["example-card"]["amount"] == 16_000
    # The same file again is known, although its first day is another one now.
    bill(home, *bills[1])
    assert intake.add_file(home, home.inbox / "02-27-2031.pdf")["status"] == "known"
    # Without the bill of February, the next one has its own guess again, and Sidon asks for the lost one.
    key = next(k for k, r in intake.store(home).items() if r["end"] == "2031-02-27")
    intake.take_back(home, key)
    assert sorted(r["start"] for r in intake.store(home).values()) == ["2030-12-30", "2031-03-01"] and missing(home, "example-card")


def test_typed_dates_of_a_bill_keep_its_rhythm(card):
    """The user typed the period of a PDF. The bank still sends the next one a month later, and not for the last 3 days of the month."""
    paper(card, "example-card", "2031-03-21", "2031-04-27")
    records = intake.store(card)
    last = list(records)[-1]
    write_json(card.data / "statements.json", records | {last: records[last] | {"typed_period": ["2031-03-21", "2031-04-27"]}})
    assert "ask" not in [a for a in monthly.look(card, "2031-04") if a["account"] == "example-card"][0]
