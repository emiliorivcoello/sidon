# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The questions about each account, and the corrections that come later."""

from __future__ import annotations

import json

import pytest
from conftest import CODE, PASSCODE, approve, keep

from sidon import cli, interview, setup_flow
from sidon.home import Home, SidonError


@pytest.fixture
def at_home(home: Home) -> Home:
    """A user who chose the currency. The next question is about bank accounts."""
    setup_flow.answer(home, "Everything")
    setup_flow.answer(home, "USD")
    return home


def ask_all(home: Home, value: object = "skip") -> list[str]:
    """Skip every question about the accounts, before and after the statements. Returns the questions."""
    out, rest = [], {"time_zone": "UTC", "statements": {"skip": [a["id"] for a in home.load("accounts")]}}
    while (step := setup_flow.question(home))["id"] != "missing":
        if step["id"].startswith("about:"):
            out.append(step["field"])
        setup_flow.answer(home, value if step["id"].startswith("about:") else rest.get(step["id"], []))
    return out


def go_to(home: Home, kind: str) -> None:
    while setup_flow.question(home)["id"] != kind:
        setup_flow.answer(home, [])


@pytest.mark.parametrize("kind", list(interview.ASKS))
def test_each_kind_has_its_own_questions(at_home, kind):
    go_to(at_home, kind)
    step = setup_flow.answer(at_home, [{"name": "Zebra"}])
    assert step["ask"].count("Zebra") == 1 and step["ask"].endswith(("?", "date.")) and step["number"].startswith("1 of ")
    asked = ask_all(at_home)
    assert asked == [f for f in interview.ASKS[kind] if not (kind == "bank" and f == "rate")]
    account = at_home.load("accounts")[0]
    assert account["unknown"] == sorted(asked) and account["details"] == {}
    [gap] = interview.gaps(at_home) or [""]
    assert all(interview.WORDS[f] in gap for f in asked if f != "balance") and "balance" not in gap
    # The questions that a statement can answer come after the statements.
    first = [f for f in asked if account["source"] == "manual" or f in ("type", "institution")]
    assert interview.now(at_home, account, True) == first and interview.now(at_home, account, False) == asked[len(first):]


def test_every_question_is_plain(at_home):
    for kind, asks in interview.ASKS.items():
        for field in asks:
            text = interview.text_for({"name": "Zebra", "kind": kind}, field)
            assert "Zebra" in text and "?" in text and "_" not in text, (kind, field)


def test_the_answers_of_a_card(at_home):
    go_to(at_home, "card")
    setup_flow.answer(at_home, ["Blue card"])
    step = setup_flow.question(at_home)
    assert step["field"] == "institution" and step["next"] == {} and step["number"] == "1 of 1 about Blue card"
    setup_flow.answer(at_home, "Sample Cards")
    go_to(at_home, "time_zone")
    for value in ("UTC", [], [], {"skip": "blue-card"}):
        setup_flow.answer(at_home, value)
    assert setup_flow.question(at_home)["next"] == {f: interview.WORDS[f] for f in ("limit", "rate", "payment", "due_day")}
    assert setup_flow.question(at_home)["ask"].startswith("How much do you owe on Blue card now?")
    setup_flow.answer(at_home, "1,250.00")
    # The user says 3 things in 1 message, and does not know the last one.
    setup_flow.answer(at_home, {"limit": "5000", "rate": "21,9%", "payment": "35.00"})
    assert setup_flow.question(at_home)["field"] == "due_day"
    setup_flow.answer(at_home, "I don't know")
    [card] = at_home.load("accounts")
    assert card["details"] == {"institution": "Sample Cards", "balance": {"amount": 125000, "date": "2031-07-20"}, "limit": 500000, "rate": "21.9", "payment": 3500}
    assert card["unknown"] == ["due_day"]
    assert interview.gaps(at_home) == ["Blue card: not known yet: payment day."]
    assert interview.facts(at_home, card, 125000) == ["21.9% interest", "25% of the $5,000.00 limit in use"]


def test_what_the_user_said_in_the_list_is_not_asked_again(at_home):
    setup_flow.answer(at_home, [{"name": "Main", "type": "checking", "institution": "Example Bank", "balance": {"amount": "10", "date": "2031-07-01"}},
                                {"name": "Reserve", "type": "Savings account", "institution": "Example Bank"}])  # fmt: skip
    assert ask_all(at_home) == ["balance", "rate"]


def test_cash_has_no_bank_and_no_statement(at_home):
    setup_flow.answer(at_home, ["Wallet"])
    setup_flow.answer(at_home, "cash")
    assert setup_flow.question(at_home)["field"] == "balance"
    setup_flow.answer(at_home, {"amount": "40", "date": "2031-07-02"})
    assert at_home.account("wallet")["source"] == "manual"
    assert at_home.load("balances") == [{"account": "wallet", "date": "2031-07-02", "amount": 4000}]


def test_an_account_in_another_currency_gets_a_typed_value(at_home):
    setup_flow.answer(at_home, [{"name": "Abroad", "currency": "eur", "type": "checking", "institution": "Example Bank"}])
    account = at_home.account("abroad")
    assert account["source"] == "manual" and account["currency"] == "EUR"
    assert "in USD, because Sidon adds up 1 currency" in setup_flow.question(at_home)["ask"]


@pytest.mark.parametrize("item", [{"name": "Card 4000 1234 5678 9010"}, {"name": "Main", "institution": "Example Bank 1234567890"}, "12345678"])
def test_a_full_account_number_is_never_saved(at_home, item):
    with pytest.raises(SidonError, match="does not need it"):
        setup_flow.answer(at_home, [item])
    assert at_home.load("accounts") == [] and "bank" not in at_home.load("setup")["answers"]


def test_a_wrong_detail_in_the_list_saves_no_account(at_home):
    go_to(at_home, "card")
    with pytest.raises(SidonError, match="1 to 31"):
        setup_flow.answer(at_home, [{"name": "A"}, {"name": "B", "due_day": 40}])
    assert at_home.load("accounts") == []


def test_the_typed_balance_and_the_statement_do_not_agree(two):
    interview.keep(two, "everyday", {"balance": {"amount": 9000, "date": "2031-06-10"}})
    keep(two, "everyday", "2031-06-01", "2031-06-30", 10000, [("2031-06-05", "Example Foods", -500), ("2031-06-20", "Example Foods", -700)])
    [row] = setup_flow.proposals(two)
    assert row["amount"] == 10000 and row["note"].startswith("For 10 Jun 2031 you said $90.00. The statements give $95.00.")
    interview.keep(two, "everyday", {"balance": {"amount": 9500, "date": "2031-06-10"}})
    assert "note" not in setup_flow.proposals(two)[0]


def test_a_cloud_session_asks_for_the_passcode_before_any_data(home, monkeypatch):
    monkeypatch.setenv("SIDON_PLACE", "cloud")
    step = setup_flow.question(home)
    assert step["id"] == "passcode" and step["step"] == 1
    monkeypatch.setenv("SIDON_PASSCODE", PASSCODE)
    monkeypatch.setenv("SIDON_SETUP_CODE", CODE)
    assert setup_flow.question(home)["id"] == "track"


def run(capsys: pytest.CaptureFixture[str], *args: str) -> str:
    code = cli.main(list(args))
    done = capsys.readouterr()
    return done.out if code == 0 else done.err


def test_the_account_command_shows_and_corrects(two, capsys):
    run(capsys, "account", "card", "limit", "2,000.00")
    run(capsys, "account", "card", "rate", "19.9")
    run(capsys, "account", "card", "name", "Purple", "card")
    [row] = json.loads(run(capsys, "account", "card"))
    assert (row["name"], row["limit"], row["rate"], row["side"]) == ("Purple card", "$2,000.00", "19.9", "owe")
    assert len(json.loads(run(capsys, "account"))) == 2
    assert "already an account" in run(capsys, "account", "card", "name", "Everyday")
    assert "Give the new value" in run(capsys, "account", "card", "limit")
    assert "not a detail" in run(capsys, "account", "card", "color", "red")
    assert "There is no account 'nope'" in run(capsys, "account", "nope", "rate", "1")
    assert "can be: card, loan" in run(capsys, "account", "card", "kind", "bank")
    run(capsys, "account", "card", "kind", "loan")
    assert two.account("card")["kind"] == "loan"
    run(capsys, "account", "card", "rate", "skip")
    assert two.account("card")["unknown"] == ["rate"] and "rate" not in two.account("card")["details"]
    run(capsys, "account", "card", "closed", "2031-07-01")
    assert two.account("card")["closed"] == "2031-07-01" and not interview.gaps(two)
    run(capsys, "account", "card", "closed", "no")
    assert not two.account("card")["closed"]


def test_a_new_starting_balance_needs_the_approval_again(two, capsys, secret):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 10000, [])
    approve(two)
    assert "approves it" in run(capsys, "account", "everyday", "start", "95.00", "2031-05-31")
    assert two.account("everyday")["opening"] is None
    assert [(r["amount"], r["why"]) for r in setup_flow.proposals(two)] == [(9500, "you corrected it")]
    run(capsys, "account", "everyday", "start", "again")
    assert [r["amount"] for r in setup_flow.proposals(two)] == [10000]
    assert "Give the amount and the date" in run(capsys, "account", "everyday", "start", "95.00")


def test_remove_an_account_only_without_history(two, capsys):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 10000, [])
    assert "stays in the history" in run(capsys, "account", "everyday", "remove")
    assert "not in Sidon any more" in run(capsys, "account", "card", "remove")
    assert [a["id"] for a in two.load("accounts")] == ["everyday"]


def test_a_balance_for_the_starting_day_corrects_the_start(home):
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "property", [{"name": "Home", "balance": {"amount": 100, "date": "2031-06-01"}}])
    approve(home)
    setup_flow.type_balance(home, "home", "250.00", "2031-06-01")
    assert home.account("home")["opening"] == {"amount": 25000, "date": "2031-06-01"}


def test_ask_a_question_again(at_home, capsys):
    setup_flow.answer(at_home, [{"name": "Main", "type": "checking", "institution": "Example Bank", "balance": None}])
    go_to(at_home, "time_zone")
    setup_flow.answer(at_home, "UTC")
    setup_flow.answer(at_home, [{"name": "Salary", "amount": 1200}])
    setup_flow.answer(at_home, [])
    step = json.loads(run(capsys, "setup", "again", "income"))
    assert step["id"] == "income" and step["saved_before"] == ["Salary: $1,200.00 every month"]
    setup_flow.answer(at_home, [{"name": "Salary", "amount": 1300}])
    assert at_home.load("money")["income"][0]["amount"] == 130000
    assert setup_flow.again(at_home, "time_zone")["id"] == "time_zone"
    assert "currency cannot change" in run(capsys, "setup", "again", "currency")
    assert "Only these" in run(capsys, "setup", "again", "bank") and "no answer yet" in run(capsys, "setup", "again", "nothing")


def test_the_currency_can_change_before_the_first_amount(at_home):
    assert setup_flow.again(at_home, "currency")["id"] == "currency"
    setup_flow.answer(at_home, "EUR")
    assert at_home.currency == "EUR"


@pytest.mark.parametrize(("kind", "good", "bad"), [("loan", ("car", "Student loan", "other"), "Example/City"), ("bank", ("Savings account", "cash"), "Example Bank"), ("property", ("house", "A van"), "9000")])
def test_a_type_that_does_not_exist(home, kind, good, bad):
    """Sidon saves nothing when the type is wrong, and it shows the types."""
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    with pytest.raises(SidonError, match="is not a type of .* Types: "):
        setup_flow.add_accounts(home, kind, [{"name": "First", "type": good[0]}, {"name": "Second", "type": bad}])
    assert home.load("accounts") == []
    ids = setup_flow.add_accounts(home, kind, [{"name": f"Account {n}", "type": t} for n, t in enumerate(good)])
    with pytest.raises(SidonError, match="is not a type of"):
        setup_flow.change_account(home, ids[0], "type", [bad])
    assert home.account(ids[0])["details"]["type"] == good[0]


def test_the_date_of_a_new_account_counts(home):
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    [fund] = setup_flow.add_accounts(home, "investment", [{"name": "Example Fund", "source": "manual", "balance": "100.00", "date": "2031-01-31"}])
    assert home.load("balances") == [{"account": fund, "date": "2031-01-31", "amount": 10_000}]
    for wrong in ({"date": "2031-01-31"}, {"date": "2031-01-31", "balance": {"amount": "5", "date": "2031-02-01"}}, {"balances": "100.00"}):
        with pytest.raises(SidonError, match="has no balance|is not a detail"):
            setup_flow.add_accounts(home, "investment", [{"name": "Other Fund", **wrong}])
    assert len(home.load("accounts")) == 1
