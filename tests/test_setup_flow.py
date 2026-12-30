# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The guided setup. Every step uses a new Home, as if the user came back on another day."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from conftest import CODE, PASSCODE, add_reader

from sidon import intake, interview, passcode, runs, setup_flow
from sidon.home import Home, SidonError, write_json

LAST = ["income", "bills"]
FORMAT = {"type": "csv", "date_formats": ["%Y-%m-%d"], "columns": {"date": "Date", "text": "Text", "amount": "Amount", "balance": "Balance"}}
MONTH = "2031-06"
#: Accounts for which the user knows everything that Sidon asks.
EVERYDAY = {"name": "Everyday", "type": "checking", "institution": "Example Bank", "balance": "80.00"}
SAVINGS = {"name": "Savings", "type": "savings", "institution": "Example Bank", "balance": None, "rate": "2.1"}
CASH = {"name": "Cash", "type": "cash", "balance": {"amount": "10.00", "date": "2031-06-01"}}
CARD = {"name": "Card", "institution": "Sample Cards", "limit": 2000, "rate": "19.9", "payment": 35, "due_day": 12}


class User:
    """A user who closes the chat after each answer."""

    def __init__(self, path: Path) -> None:
        self.path = path

    @property
    def home(self) -> Home:
        return Home(self.path)

    @property
    def step(self) -> dict[str, Any]:
        first, second = setup_flow.question(self.home), setup_flow.question(self.home)
        assert first == second, "The same state must always give the same question"
        assert isinstance(first["id"], str) and first["ask"] and 1 <= first["step"] <= first["of"] == 8
        return first

    def say(self, expected: str, value: Any) -> None:
        assert self.step["id"] == expected
        following = setup_flow.answer(self.home, value)
        assert following == self.step

    def kinds(self, **given: Any) -> None:
        """Answer the question for each kind of account. A kind that is not given is an empty list.
        The user knows no detail that is not in the list."""
        for kind in setup_flow.KIND_QUESTIONS:
            self.say(kind, given.get(kind.replace("-", "_"), []))
            while (key := self.step["id"]).startswith("about:"):
                self.say(key, "skip all")

    def start(self, currency: str = "USD", **given: Any) -> None:
        self.say("track", "My bank and my card")
        self.say("currency", currency)
        self.kinds(**given)
        self.say("time_zone", "Europe/Oslo")
        self.say("income", [])
        self.say("bills", [])

    def statement(self, account: str, name: str = "a.csv", opening: str = "100.00", month: str = MONTH) -> None:
        """A file with one line of -20.00, and a reader for it."""
        add_reader(self.home, account, account=account, detect=[account], **FORMAT)
        after = f"{float(opening) - 20:.2f}"
        (self.home.inbox / name).write_text(f"Date,Text,Amount,Balance\n{month}-01,{account},-20.00,{after}\n{month}-30,Other,0.00,{after}\n")

    def refresh(self) -> None:
        runs.run_both(self.home, "refresh")
        self.home.dashboard.write_text("x")


@pytest.fixture
def user(tmp_path) -> User:
    return User(tmp_path / "my")


def test_the_whole_setup_with_statements(user, monkeypatch):
    user.start(bank=[{"name": "Everyday"}], card=["Card"], property=[{"name": "Home", "balance": {"amount": "250000.00", "date": "2031-06-01"}}])
    step = user.step
    assert step["id"] == "statements" and "Everyday, Card" in step["ask"] and step["accounts"] == ["everyday", "card"]

    user.statement("everyday")
    step = user.step
    assert step["id"] == "readers" and step["files"] == ["a.csv"] and step["readers"] == ["everyday"]
    assert intake.read_inbox(user.home)[0]["status"] == "added"
    assert user.step["id"] == "statements" and user.step["accounts"] == ["card"]
    user.statement("card", opening="0.00")
    intake.read_inbox(user.home)

    # What the user did not know is in the list of missing things, 1 time.
    assert any(m.startswith("Card: not known yet: ") for m in user.step["missing"])
    user.say("missing", "continue")
    step = user.step
    assert step["id"] == "passcode" and "Do not write it in this chat" in step["ask"]
    monkeypatch.setenv("SIDON_PASSCODE", PASSCODE)
    monkeypatch.setenv("SIDON_SETUP_CODE", CODE)
    step = user.step
    assert step["id"] == "opening" and [(b["account"], b["amount"], b["date"]) for b in step["balances"]] == [
        ("everyday", 10000, "2031-05-31"), ("home", 25000000, "2031-06-01"), ("card", 0, "2031-05-31")]  # fmt: skip
    user.say("opening", "approve")
    assert user.step["id"] == "dashboard"
    user.refresh()
    assert user.step["id"] == "done" and user.step["id"] == "done"


def test_questions_come_in_one_fixed_order(user):
    seen = []
    values = {"track": "x", "bank": [{"name": "A", "type": "checking"}], "currency": "USD", "time_zone": "UTC", "statements": {"skip": ["a"]}, "missing": "continue",
              "about:a:institution": "Example Bank", "about:a:balance": "10.00"}  # fmt: skip
    while (step := user.step)["id"] not in seen:
        seen.append(step["id"])
        if step["id"] == "passcode":
            break
        setup_flow.answer(user.home, values.get(step["id"], []))
    kinds = list(setup_flow.KIND_QUESTIONS)
    # The statement prints the balance. So Sidon asks for it only when the user has no statement.
    assert seen == ["track", "currency", "bank", "about:a:institution", *kinds[1:], "time_zone", *LAST, "statements", "about:a:balance", "missing", "passcode"]
    assert user.step["step"] == 8


WRONG = {
    "track": [None, "", "   "],
    "bank": ["checking", None, {"name": "x"}, [5.5], [None], [{}], [{"name": ""}], [{"name": None}], [{"name": "A"}, {"name": "a "}], [{"name": "A", "source": "email"}]],
    "currency": ["dollars", "YEN", "$", None, ["USD"], 5],
    "time_zone": ["Oslo", "", None, ["UTC"], {}],
    "income": ["none", [5], ["Salary"], [{"name": "S"}], [{"amount": "5"}], [{"name": "S", "amount": "a lot"}], [{"name": "S", "amount": "5", "every": "day"}], [{"name": "S", "amount": None}],
               [{"name": "S", "amount": "5", "every": ["month"]}]],
    "bills": [{}, [{"name": "B", "amount": "5", "day": 32}], [{"name": "B", "amount": "5", "day": "5th"}], [{"name": "B", "amount": "5", "day": 0}], [{"name": "B", "amount": True}]],
    "about:everyday:type": ["", [], {}, {"color": "red"}, "account 1234 5678 9012", {"type": "checking", "rate": "high"}],
    "about:home:balance": ["a lot", {}, {"amount": "x", "date": "2031-06-01"}, {"amount": "5", "date": "01/06/2031"}, {"amount": "5", "date": "2031-07-22"}, {"amount": None}, []],
    "about:card:limit": ["much", {"limit": "5", "due_day": 32}, []],
    "about:card:rate": ["high", "-1", "2000", [], {"rate": "nan"}],
    "about:card:due_day": [0, 32, "Monday", "1.5", []],
    "about:mortgage:ends": ["2039", "soon", "2039-13", 2039, []],
    "statements": ["done", None, {}, {"skip": []}, {"skip": ["nope"]}, {"skip": "nope"}, {"skip": ["everyday", "nope"]}, {"skip": 5}],
}  # fmt: skip
GOOD = {
    "track": "x", "bank": [{"name": "Everyday"}], "property": [{"name": "Home", "type": "home"}], "card": ["Card"], "mortgage": ["Mortgage"], "currency": "usd", "time_zone": "UTC",
    "about:everyday:type": "checking", "about:home:balance": {"amount": 5, "date": "2031-06-01"}, "about:card:limit": "2,000.00", "about:card:rate": "19,9 %", "about:card:due_day": "12th",
    "about:mortgage:ends": "2039-06", "statements": {"skip": ["everyday", "card", "mortgage"]},
}  # fmt: skip


def saved(home: Home) -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(home.path.glob("*.json"))}


def test_a_wrong_answer_gives_a_clear_error_and_changes_nothing(user):
    tried = set()
    while (key := user.step["id"]) != "missing":
        tried.add(key)
        before = saved(user.home)
        for value in WRONG.get(key, []):
            with pytest.raises(SidonError) as found:
                setup_flow.answer(user.home, copy.deepcopy(value))
            text = str(found.value)
            assert len(text) > 15 and "Error" not in text, (key, value, text)
            assert saved(user.home) == before, (key, value)
            assert user.step["id"] == key
        user.say(key, GOOD.get(key, "skip" if key.startswith("about:") else []))
    assert set(WRONG) <= tried


def test_names(user):
    user.say("track", "x")
    user.say("currency", "USD")
    user.say("bank", [{"name": "  Main   account "}, {"name": "銀行"}, {"name": "Сбережения"}, {"name": "Café 1"}, "Main-Account", 401])
    accounts = user.home.load("accounts")
    assert [a["name"] for a in accounts] == ["Main account", "銀行", "Сбережения", "Café 1", "Main-Account", "401"]
    ids = [a["id"] for a in accounts]
    assert ids == ["main-account", "account", "account-2", "caf-1", "main-account-2", "401"]
    # The same name for a card would make 2 accounts look the same on the dashboard.
    while user.step["id"] != "investment":
        user.say(user.step["id"], "skip all")
    before = saved(user.home)
    with pytest.raises(SidonError, match="already an account with the name 'MAIN ACCOUNT'.*another name"):
        user.say("investment", [{"name": "New"}, {"name": "MAIN ACCOUNT"}])
    assert saved(user.home) == before


def test_no_account_at_all_asks_again(user):
    user.say("track", "x")
    user.say("currency", "USD")
    user.kinds()
    step = user.step
    assert step["id"] == "bank" and "at least one account" in step["ask"] and "sidon setup add" in step["answer_form"]
    setup_flow.add_later(user.home, "card", ["Card"])
    assert user.step["id"] == "about:card:institution" and user.home.account("card")["kind"] == "card"


def test_only_manual_accounts_never_ask_for_a_statement(user, secret):
    user.start(bank=[{"name": "Cash", "type": "cash", "balance": {"amount": "120.50", "date": "2031-07-01"}}],
               other_debt=[{"name": "Family loan", "balance": {"amount": 900, "date": "2031-07-02"}, "rate": 0, "payment": 50, "due_day": 1, "ends": "2032-12"}])  # fmt: skip
    assert [b["owed"] for b in user.step["balances"]] == [False, True]
    user.say("opening", "Approve")
    user.refresh()
    assert user.step["id"] == "done"
    assert user.home.account("family-loan")["opening"] == {"date": "2031-07-02", "amount": 90000}


def test_yen_has_no_decimals(user, secret):
    user.say("track", "x")
    user.say("currency", "jpy")
    user.say("bank", [{"name": "貯金", "type": "cash"}])
    with pytest.raises(SidonError, match="more decimals than JPY"):
        setup_flow.answer(user.home, {"amount": "1000.50", "date": "2031-07-01"})
    user.say("about:account:balance", {"amount": "120,000", "date": "2031-07-01"})
    while user.step["id"] != "opening":
        user.say(user.step["id"], "UTC" if user.step["id"] == "time_zone" else [])
    assert user.step["balances"][0]["shown"] == "¥120,000" and user.home.load("balances")[0]["amount"] == 120000


def test_skip_an_account_and_bring_it_back(user, secret):
    user.start(bank=[EVERYDAY, SAVINGS])
    user.say("statements", {"skip": "savings"})
    user.statement("everyday")
    intake.read_inbox(user.home)
    step = user.step
    assert step["id"] == "missing" and step["missing"] == ["Savings: there is no statement yet."]
    user.say("missing", " Continue ")
    assert [b["account"] for b in user.step["balances"]] == ["everyday"]
    user.say("opening", "approve")
    user.refresh()
    assert user.step["id"] == "done"
    # Weeks later the user finds the statement. It gets the same steps.
    user.statement("savings", "b.csv")
    assert user.step["id"] == "readers"
    intake.read_inbox(user.home)
    assert [b["account"] for b in user.step["balances"]] == ["savings"]


def test_skip_every_account_still_needs_one(user, secret):
    user.start(bank=[EVERYDAY | {"balance": None}])
    user.say("statements", {"skip": ["everyday"]})
    user.say("missing", "continue")
    assert user.step["id"] == "statements" and "at least one account" in user.step["ask"]


def test_without_a_statement_the_typed_balance_is_the_start(user, secret):
    user.start(bank=[EVERYDAY])
    user.say("statements", {"skip": ["everyday"]})
    user.say("missing", "continue")
    [row] = user.step["balances"]
    assert (row["amount"], row["date"]) == (8000, "2031-07-20") and "no statement yet" in row["why"]


def test_a_typed_value_of_today_hides_the_earlier_months(user, secret):
    user.start(bank=[EVERYDAY], property=[{"name": "Van", "balance": {"amount": "9000.00", "date": "2031-07-20"}}])
    user.statement("everyday", month="2031-01")
    intake.read_inbox(user.home)
    user.say("missing", "continue")
    late = {b["account"]: b.get("note", "") for b in user.step["balances"]}
    assert "starts only in July 2031" in late["van"] and "sidon balance van" in late["van"] and not late["everyday"]
    interview.save_balance(user.home, "van", 950_000, "2030-12-31")
    assert not any("note" in b for b in setup_flow.proposals(user.home))


def test_a_new_missing_thing_asks_again(user):
    user.start(bank=[EVERYDAY, SAVINGS])
    user.say("statements", {"skip": ["everyday", "savings"]})
    user.say("missing", "continue")
    assert user.step["id"] == "passcode"
    user.statement("everyday", month="2031-01")
    intake.read_inbox(user.home)
    assert user.step["id"] == "missing" and any("Everyday account: 5 statements are not there" in m or "statements are not there" in m for m in user.step["missing"])


def test_leave_files_out_and_lose_none(user):
    user.start(bank=[EVERYDAY])
    for name in ("a.csv", "b.csv"):
        (user.home.inbox / name).write_text(f"unknown {name}")
    intake.read_inbox(user.home)
    assert set(user.step["problems"]) == {"a.csv", "b.csv"}
    for value in ({"leave_out": ["a.csv", "nope.csv"]}, {"leave_out": "../setup.json"}, "a.csv", {"leave_out": []}):
        with pytest.raises(SidonError):
            setup_flow.answer(user.home, value)
    assert len(list(user.home.inbox.iterdir())) == 2 and "left_out" not in user.home.load("setup")["answers"]
    user.say("readers", {"leave_out": "a.csv"})
    assert user.step["files"] == ["b.csv"] and list(user.step["problems"]) == ["b.csv"]
    # Another file with the same name must not replace the first one.
    (user.home.inbox / "a.csv").write_text("second")
    user.say("readers", {"leave_out": ["a.csv", "b.csv", "a.csv"]})
    aside = user.home.path / "left-out"
    assert {p.name: p.read_text() for p in aside.iterdir()} == {"a.csv": "unknown a.csv", "a-2.csv": "second", "b.csv": "unknown b.csv"}
    assert user.home.load("setup")["answers"]["left_out"] == ["a.csv", "b.csv"] and user.step["id"] == "statements"


def test_a_file_with_a_wrong_total_is_not_a_task_for_a_reader(user):
    user.start(bank=[EVERYDAY])
    write_json(user.home.data / "problems.json", {"a.csv": "The lines do not add up to the printed balances."})
    (user.home.inbox / "a.csv").write_text("x")
    with pytest.raises(SidonError, match="a.csv: The lines do not add up.*Ask the bank for a new file, or leave it out"):
        setup_flow.answer(user.home, "continue")


def test_a_folder_in_the_inbox_is_not_overlooked(user):
    user.start(bank=[EVERYDAY])
    user.statement("everyday")
    (user.home.inbox / "january").mkdir()
    (user.home.inbox / "a.csv").rename(user.home.inbox / "january" / "a.csv")
    assert user.step["id"] == "readers" and user.step["files"] == ["january"]
    with pytest.raises(SidonError, match="is a folder"):
        intake.add_file(user.home, user.home.inbox / "january")
    assert [x["status"] for x in intake.read_inbox(user.home)] == ["added"]


def test_correct_an_opening_balance(user, secret):
    user.start(bank=[EVERYDAY])
    user.statement("everyday")
    intake.read_inbox(user.home)
    for value in ("yes, all fine", {}, None, {"nope": {"amount": "5", "date": "2031-05-31"}}, {"everyday": "5"}, {"everyday": {"amount": "5"}}):
        before = saved(user.home)
        with pytest.raises(SidonError):
            setup_flow.answer(user.home, value)
        assert saved(user.home) == before
    user.say("opening", {"everyday": {"amount": "90.00", "date": "2031-05-30"}})
    [row] = user.step["balances"]
    assert (row["amount"], row["date"], row["why"]) == (9000, "2031-05-30", "you corrected it")
    user.say("opening", "approve")
    assert user.home.account("everyday")["opening"] == {"amount": 9000, "date": "2031-05-30"}


def test_an_approved_opening_balance_does_not_change_in_silence(user, secret):
    user.start(bank=[EVERYDAY])
    user.statement("everyday")
    intake.read_inbox(user.home)
    user.say("opening", "approve")
    user.refresh()
    setup_flow.add_later(user.home, "property", [{"name": "Car", "type": "car"}])
    user.say("about:car:balance", {"amount": 5000, "date": "2031-07-01"})
    with pytest.raises(SidonError, match="already approved"):
        setup_flow.answer(user.home, {"everyday": {"amount": "1.00", "date": "2031-05-31"}})


def test_an_investment_statement_with_only_a_closing_value(user, secret):
    user.start(investment=[{"name": "Fund", "institution": "Example Fund House"}])
    write_json(user.home.data / "statements.json", {"x": {"account": "fund", "start": "2031-06-01", "end": "2031-06-30", "opening": None, "closing": 5000, "lines": [], "printed": {}}})
    [row] = user.step["balances"]
    assert (row["amount"], row["date"]) == (5000, "2031-06-30") and "closing balance" in row["why"]


def test_an_account_later_uses_the_same_steps(user, secret):
    with pytest.raises(SidonError, match="not started"):
        setup_flow.add_later(user.home, "card", ["Card"])
    user.start(bank=[CASH])
    user.say("opening", "approve")
    user.refresh()
    assert user.step["id"] == "done"
    with pytest.raises(SidonError, match="complete"):
        setup_flow.answer(user.home, "hello")
    with pytest.raises(SidonError, match="not a kind of account. Kinds: bank"):
        setup_flow.add_later(user.home, "creditcard", ["Card"])
    assert setup_flow.add_later(user.home, "card", ["Card"])["id"] == "about:card:institution"
    user.say("about:card:institution", {k: v for k, v in CARD.items() if k != "name"} | {"balance": "80.00"})
    assert user.step["id"] == "statements"
    user.statement("card")
    intake.read_inbox(user.home)
    assert [b["account"] for b in user.step["balances"]] == ["card"]
    user.say("opening", "approve")
    # The old dashboard does not know the new account, so Sidon makes a new one.
    assert user.step["id"] == "dashboard"
    user.refresh()
    assert user.step["id"] == "done"


def test_the_first_month_alone_is_enough(user, secret):
    user.start(bank=[EVERYDAY], income=[])
    user.statement("everyday", month="2031-06")
    intake.read_inbox(user.home)
    user.say("opening", "approve")
    user.refresh()
    assert user.step["id"] == "done"


def test_a_typed_balance_replaces_the_one_of_the_same_day(user):
    user.start(property=[{"name": "Home", "balance": {"amount": 100, "date": "2031-06-01"}}], bank=[EVERYDAY])
    setup_flow.type_balance(user.home, "home", "200.00", "2031-06-01")
    setup_flow.type_balance(user.home, "home", "150.00", "2031-05-01")
    assert [(b["date"], b["amount"]) for b in user.home.load("balances")] == [("2031-05-01", 15000), ("2031-06-01", 20000)]
    with pytest.raises(SidonError, match="uses statements"):
        setup_flow.type_balance(user.home, "everyday", "1.00", "2031-06-01")


def test_income_and_bills_are_saved_as_money(user):
    user.say("track", "x")
    user.say("currency", "EUR")
    user.kinds(bank=["A"])
    user.say("time_zone", "UTC")
    user.say("income", [{"name": "Salary", "amount": "1.200,50", "every": "two weeks"}])
    user.say("bills", [{"name": "Rent", "amount": -800, "day": "3"}, {"name": "Power", "amount": 30.5, "every": "quarter", "match": "Demo Power"}])
    assert user.home.load("money") == {
        "income": [{"name": "Salary", "amount": 120050, "every": "two weeks"}],
        "bills": [{"name": "Rent", "amount": 80000, "every": "month", "day": 3, "match": "Rent"}, {"name": "Power", "amount": 3050, "every": "quarter", "day": 1, "match": "Demo Power"}],
    }  # fmt: skip


def test_the_passcode_is_never_a_question_and_never_in_the_folder(user):
    user.start(bank=[CASH])
    step = user.step
    assert step["id"] == "passcode" and "Never ask for the passcode in the chat" in step["answer_form"]
    with pytest.raises(SidonError, match="does not take an answer") as found:
        setup_flow.answer(user.home, PASSCODE)
    assert PASSCODE not in str(found.value)
    passcode.save(user.home, PASSCODE, CODE)
    assert user.step["id"] == "opening"
    user.say("opening", "approve")
    user.refresh()
    assert user.step["id"] == "done"
    inside = b"".join(p.read_bytes() for p in user.home.path.rglob("*") if p.is_file())
    assert PASSCODE.encode() not in inside and CODE.encode() not in inside
    assert user.home.path not in passcode.secret_file(user.home).parents
