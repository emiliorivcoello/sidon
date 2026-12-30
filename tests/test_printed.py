# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The details that a statement prints: Sidon takes them, and asks the user only for the rest."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import CODE, PASSCODE, approve
from test_sorting import CARDS, both_pdf, both_readers, by_file, card_pdf

from sidon import cli, demo, intake, interview, printed, setup_flow, sorting
from sidon.home import Home, SidonError, read_json, write_json

US = ["%m/%d/%Y"]
LONG = "123456789"  # An invented account number.


def look(path: Path, *rows: str | list[tuple[int, str]], kind: str = "card", formats: list[str] | None = US, currency: str = "USD", **details: str) -> dict:
    demo.pdf(path / "x.pdf", [[(50, "Example Harbor")], *([(50, r)] if isinstance(r, str) else r for r in rows)])
    return printed.details(path / "x.pdf", {"kind": kind, "details": details}, currency, "2031-06-01", "2031-06-30", formats)


CARD_ALL = {"limit": 300000, "payment": 3500, "due_day": 25, "rate": "21.9"}


@pytest.mark.parametrize("rows", [
    ["Credit limit $3,000.00", "Minimum payment due: $35.00", "Payment due date 07/25/2031", "Purchase APR 21.90%"],
    [[(50, "Total credit line"), (400, "$3,000")], [(50, "Minimum payment"), (400, "$35.00")], [(50, "Due date"), (400, "July 25, 2031")], [(50, "Interest rate on purchases"), (400, "21.9% p.a.")]],
    [[(50, "CREDIT LIMIT"), (230, "MINIMUM PAYMENT DUE"), (420, "PAYMENT DUE DATE")], [(50, "$3,000.00"), (236, "$35.00"), (420, "25 July 2031")], "Standard purchases (v) 21.90%"],
    ["Your credit limit is $3,000.00.", "Please pay by Friday, 25 Jul 2031", "Your minimum payment is $35.00.", "Purchases 1.664% 21.90%"],
    ["Credit limit", "$3,000.00", "Minimum amount due", "$35.00", "Next payment due date", "2031-07-25", "Annual percentage rate (APR) 21.90%"],
    [[(50, "Type of balance"), (200, "Annual percentage rate"), (420, "Interest")], [(50, "Purchases"), (200, "21.90% (v)"), (420, "$8.10")], [(50, "Cash advances"), (200, "29.99% (v)"), (420, "$0.00")],
     "Credit limit $3,000 Available credit $1,204", "Minimum payment due 35.00", "Your payment is due on the 25th of each month"],
])  # fmt: skip
def test_the_usual_forms_on_a_card(tmp_path, rows):
    assert look(tmp_path, *rows) == CARD_ALL


@pytest.mark.parametrize("rows", [
    ["Regular monthly payment $512.40", "Payment due date 07/01/2031", "Interest rate 6.250%", "Maturity date 08/01/2049"],
    [[(50, "Payment amount"), (230, "Next payment date"), (420, "Final payment")], [(50, "$512.40"), (230, "1 July 2031"), (420, "August 2049")], "Annual interest rate: 6.25%"],
    ["Monthly installment is $512.40", "Payment is due by 01.07.2031", "Annual percentage rate 6.25%", "Loan end date 08/2049", "Extra monthly payment $90.00", "Last payment $510.00"],
])  # fmt: skip
@pytest.mark.parametrize("kind", ["loan", "mortgage", "other-debt"])
def test_the_usual_forms_on_a_loan(tmp_path, rows, kind):
    assert look(tmp_path, *rows, kind=kind) == {"payment": 51240, "due_day": 1, "rate": "6.25", "ends": "2049-08"}


NOTHING = [
    "Available credit $1,204.00", "Available credit limit $1,204.00", "Cash advance credit limit $500.00", "Credit line available $1,204.00", "Credit limit 1", "Credit limit 2031", "Credit limit increased",
    "Only the minimum payment 17 years $9,413.00", "Minimum payment warning: if you pay $90.00 each month, you save", "Last payment due date 06/25/2031", "Past due date 06/25/2031",
    "Penalty APR 31.99%", "2% cash back on purchases 2.00%", "Balance transfers APR 24.90%", "Purchases 0.00% until 12/31/2031", "Purchases $512.40", "Daily purchase rate 0.06%",
    "Interest rate 1.53% per month", "Payment due date 07/25/2032", "Late payment due 07/25/2031 $40.00", "Purchases 21.90% 18.90%", "Your payment was due on the 1st of June",
]  # fmt: skip


def test_a_payment_with_its_parts_is_the_whole_payment(tmp_path):
    """The part that lowers the debt stands first. With that part, Sidon said that the payment is too small."""
    row = lambda *cells: [(50, cells[0]), *((200 + 90 * n, c) for n, c in enumerate(cells[1:]))]  # noqa: E731
    for amounts, payment in ((("600.00", "1,100.00", "1,700.00"), 170_000), (("$1,700.00", "$600.00", "$1,100.00"), 170_000), (("600.00", "1,100.00", "0.00", "1,700.00"), 170_000),
                             (("1,700.00", "0.00"), 170_000), (("1,700.00",), 170_000), (("600.00", "1,100.00"), None)):  # fmt: skip
        found = look(tmp_path, row("Description", "Principal", "Interest", "Total"), row("Scheduled payment", *amounts), kind="loan")
        assert found.get("payment") == payment, amounts


@pytest.mark.parametrize("row", NOTHING)
def test_a_text_that_says_something_else_gives_nothing(tmp_path, row):
    assert look(tmp_path, row) == {}


def test_two_answers_are_no_answer(tmp_path):
    assert look(tmp_path, "Credit limit $3,000.00", "Credit limit $4,000.00", "Purchase APR 21.90%", "Purchase APR 21.9 %") == {"rate": "21.9"}
    # The value on the right belongs to the next box of the page, and the one below is the limit.
    assert look(tmp_path, [(50, "Credit limit"), (300, "$612.40")], [(50, "$3,000.00"), (300, "Balance")]) == {}


def test_a_day_that_has_2_ways_to_read_it(tmp_path):
    assert look(tmp_path, "Due date 07/08/2031", formats=US) == {"due_day": 8}
    assert look(tmp_path, "Due date 07/08/2031", formats=["%d/%m/%Y"]) == {"due_day": 7}
    assert look(tmp_path, "Due date 07/08/2031", formats=None) == {}


def test_other_accounts_and_other_money(tmp_path):
    assert look(tmp_path, "Interest rate 4.05%", kind="bank", type="savings") == {"rate": "4.05"}
    assert look(tmp_path, "Annual percentage yield earned 4.05%", kind="bank", type="Savings account") == {"rate": "4.05"}
    assert look(tmp_path, "Interest rate 4.05%", kind="bank", type="checking") == {}
    assert look(tmp_path, "Credit limit $3,000.00", "Interest rate 4.05%", kind="investment") == {}
    assert look(tmp_path, "Credit limit 3.000,00 \u20ac", "Purchase rate 9,5 %", currency="EUR") == {"limit": 300000, "rate": "9.5"}
    assert look(tmp_path, "Credit limit \u00a5300,000", currency="JPY") == {"limit": 300000}


@pytest.mark.parametrize("rows, found", [
    (["Card ending in 4417"], "4417"), (["Account number xxxx-xxxx-xxxx-4417"], "4417"), (["Card **** 4417", "Card ending in 4417"], "4417"),
    (["Card ending in 4417", "Card ending in 9034"], ""), (["Transfer to account ending in 9034"], ""), (["06/02/2031 Card ending in 9034 5.00"], ""), (["Account number " + "7" * 8], "7777"),
    (["Account Number: " + "0" * 6 + LONG], "6789"), (["Account Ending 1-23456"], "3456"), (["Card number 1234 5678 1234 5678", "Card ending in 5678"], "5678"),
    (["Loan number: 55-0012-3456 Statement date 06/30/2031"], "3456"), (["Account number 05/31/2031"], ""), (["Account number 123,456.00"], ""), ([f"Account Number: {LONG}", f"Account Number: {LONG[::-1]}"], ""),
    (["Account #4417"], "4417"), (["12 Example Street #400"], ""), (["Fees ...... 120"], ""), (["Card number ... 4417"], "4417"), (["\u2022\u2022\u2022\u2022 4417"], "4417"),
])  # fmt: skip
def test_the_last_digits(rows, found):
    assert printed.number(rows) == found


def full_card(path: Path, ends: str = "4417", month: int = 6, limit: str = "$3,000.00", rate: str = "21.90%") -> None:
    """The card of the other tests, with a box of details at the end."""
    card_pdf(path, ends, month)
    due = f"{month + 1:02d}/12/2031"
    rows = [[(50, r)] for r in ("\n".join(sorting.pdf_reader.page_texts(path))).splitlines()]
    demo.pdf(path, [*rows, [(50, "Credit limit"), (230, "Minimum payment"), (420, "Payment due date")], [(50, limit), (230, "$35.00"), (420, due)], [(50, f"Purchase APR {rate}")]])


@pytest.fixture
def user(home: Home) -> Home:
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "card", [{"name": "Blue card", "institution": CARDS}])
    return home


def read(home: Home) -> dict:
    assert all(r["next"] == "read" for r in sorting.sort(home))
    assert all(r["status"] == "added" for r in intake.read_inbox(home))
    return home.load("accounts")[0]


def test_the_statement_answers_the_questions(user):
    assert interview.left(user, user.account("blue-card"), True) == []
    full_card(user.inbox / "a.pdf")
    card = read(user)
    assert card["details"] == {"institution": CARDS, "number": "4417", "limit": 300000, "rate": "21.9", "payment": 3500, "due_day": 12}
    assert interview.left(user, card) == ["balance"] and interview.left(user, card, False) == []  # The statement has the balance.
    assert interview.from_statements(user) == ["Blue card: credit limit $3,000.00, interest rate 21.9%, monthly payment $35.00, payment day 12, last digits of the number 4417."]


def test_the_newest_statement_counts_and_a_typed_value_stays(user, capsys):
    full_card(user.inbox / "b.pdf", month=6, limit="$5,000.00", rate="23.40%")
    full_card(user.inbox / "a.pdf", month=5)
    assert {f: read(user)["details"][f] for f in ("limit", "rate")} == {"limit": 500000, "rate": "23.4"}
    assert not interview.differs(user)
    assert cli.main(["account", "blue-card", "limit", "4000"]) == 0 and cli.main(["account", "blue-card", "payment", "90"]) == 0
    card = user.account("blue-card")
    assert card["details"]["limit"] == 400000 and "limit" not in card["from_statements"] and card["details"]["rate"] == "23.4"
    # A card can ask for another payment each month. That is no difference to tell.
    [text] = interview.differs(user)
    assert text.startswith("Blue card: the statement prints the credit limit $5,000.00. You typed $4,000.00.") and "`sidon account blue-card limit statement`" in text
    assert cli.main(["account", "blue-card", "limit", "statement"]) == 0
    assert user.account("blue-card")["details"]["limit"] == 500000 and not interview.differs(user)
    capsys.readouterr()
    assert cli.main(["account", "blue-card", "ends", "statement"]) != 0 and "No statement of Blue card prints the end date" in capsys.readouterr().err
    assert cli.main(["account"]) == 0 and json.loads(capsys.readouterr().out)[0]["from_statements"] == ["due_day", "limit", "number", "rate"]


def test_a_statement_that_goes_back_takes_its_details_with_it(user):
    interview.keep(user, "blue-card", {"rate": "19", "limit": None})
    full_card(user.inbox / "a.pdf")
    card = read(user)
    assert card["details"]["limit"] == 300000 and card["details"]["rate"] == "19" and card["unknown"] == []
    intake.take_back(user, intake.listed(user)[0]["id"])
    assert user.account("blue-card")["details"] == {"institution": CARDS, "rate": "19"} and user.account("blue-card")["from_statements"] == []


def test_statements_from_before_this_version(user, secret):
    full_card(user.inbox / "a.pdf", month=5)
    full_card(user.inbox / "b.pdf", month=6, limit="$5,000.00")
    read(user)
    old = {k: {f: v for f, v in r.items() if f != "details"} for k, r in intake.store(user).items()}
    write_json(user.data / "statements.json", old)
    user.update_account("blue-card", details={"institution": CARDS, "rate": "19.9"}, from_statements=[])
    approve(user)
    assert cli.main(["refresh"]) == 0
    assert user.account("blue-card")["details"] == {"institution": CARDS, "rate": "19.9", "number": "4417", "limit": 500000, "payment": 3500, "due_day": 12}
    assert sum("details" in r for r in read_json(user.data / "statements.json").values()) == 1  # Only the newest file opens again.


PLAIN = "7" * 5 + "4321"


@pytest.mark.parametrize("rows, found", [
    (["Account Number:", PLAIN], "4321"), (["Page 1 of 3 Account number", f": {PLAIN} USD"], "4321"),
    (["Account Number Statement period Page", f"{PLAIN} 1 June to 30 June 1"], "4321"),
    ([f"Loan Number EX-{PLAIN}"], "4321"), ([f"Loan number: EX{PLAIN}"], "4321"), (["Loan Number", f"EX-{PLAIN}"], "4321"),
    (["Example Card, 350 Example St., #610"], ""), (["Example Card #6100"], "6100"), (["Card number ... 6100"], "6100"), (["Your card, page #1234"], ""),
    (["Account Number:", "06/30/2031"], ""), (["Account Number:", "1,234.56"], ""), (["Account number and other facts", "350 Example Street"], ""),
])  # fmt: skip
def test_more_forms_of_a_number(rows, found):
    assert printed.number(rows) == found


def test_the_number_finds_the_card(home):
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "card", [{"name": "Blue card", "institution": CARDS, "number": "x4417"}, {"name": "Green card", "institution": CARDS, "number": 9034}])
    full_card(home.inbox / "a.pdf", "9034")
    full_card(home.inbox / "b.pdf", "4417")
    (home.inbox / "activity_9034.csv").write_text("Date,Text,Amount\n2031-07-01,Shop,-5.00\n")
    full_card(home.inbox / "c.pdf", "5555")
    rows = by_file(sorting.sort(home))
    assert (rows["a.pdf"]["account"], rows["b.pdf"]["account"], rows["activity_9034.csv"]["account"]) == ("green-card", "blue-card", "green-card")
    # A lost card gets a new number, so another number is no proof against an account.
    assert rows["c.pdf"]["next"] == "ask" and sorted(rows["c.pdf"]["possible"]) == ["blue-card", "green-card"]
    assert "The file prints: credit limit $3,000.00, interest rate 21.9%, monthly payment $35.00, payment day 12, last digits of the number 5555." in rows["c.pdf"]["say"]
    assert rows["c.pdf"]["shows"]["number"] == "last digits of the number 5555"


def test_a_year_in_the_name_of_a_file_is_no_number(home):
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "card", [{"name": "Blue card", "number": "2031"}, {"name": "Green card", "number": "4417"}])
    for name in ("export 2031-06.csv", "export 4417.csv"):
        (home.inbox / name).write_text(f"Date,Text,Amount\n2031-07-01,{name},-5.00\n")
    rows = by_file(sorting.sort(home))
    assert rows["export 2031-06.csv"]["next"] == "ask" and rows["export 4417.csv"]["account"] == "green-card"


@pytest.mark.parametrize("value", ["4000123456784417", "44", "ab", ""])
def test_only_the_last_digits_are_saved(home, value):
    home.save("settings", home.settings | {"currency": "USD"})
    with pytest.raises(SidonError, match="only the last 3 or 4 digits"):
        setup_flow.add_accounts(home, "card", [{"name": "Blue card", "number": value}])
    assert home.load("accounts") == []


def test_the_setup_asks_only_what_no_statement_prints(home, monkeypatch):
    """The questions of a card: the bank before the statement, and nothing after it if the statement prints the rest."""
    monkeypatch.setenv("SIDON_PASSCODE", PASSCODE)
    monkeypatch.setenv("SIDON_SETUP_CODE", CODE)
    given = {"track": "2 cards", "currency": "USD", "card": ["Blue card", {"name": "Green card", "institution": "Specimen Union"}], "time_zone": "UTC",
             "about:blue-card:institution": CARDS, "statements": {"skip": ["green-card"]}, "about:green-card:balance": "50", "about:green-card:limit": "skip all"}  # fmt: skip
    seen = []
    while (step := setup_flow.question(home))["id"] != "missing":
        seen.append(step["id"])
        if step["id"] == "statements" and not intake.store(home):
            full_card(home.inbox / "a.pdf")
        elif step["id"] == "readers":
            read(home)
        else:
            setup_flow.answer(home, given.get(step["id"], []))
    assert [s for s in seen if "card" in s] == ["card", "about:blue-card:institution", "about:green-card:balance", "about:green-card:limit"]
    assert seen.index("readers") < seen.index("about:green-card:balance")
    step = setup_flow.answer(home, "continue")
    assert step["id"] == "opening" and "details that I found on your statements" in step["ask"] and step["details"][0].startswith("Blue card: credit limit $3,000.00")


def test_a_file_with_2_accounts_gives_no_details(home):
    """Nothing shows which of the accounts a limit belongs to."""
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "bank", [{"name": "Everyday", "type": "checking"}, {"name": "Reserve", "type": "savings"}])
    both_readers(home, shares_file=True)
    both_pdf(home.inbox / "both.pdf")
    intake.read_inbox(home)
    intake.look_again(home)
    assert len(intake.store(home)) == 2 and not any("details" in r for r in intake.store(home).values())


def test_the_period_counts_before_a_date_with_another_form():
    assert sorting._dates("Payment due 07/12/2031\nBilling period Jun 18, 2031 - Jul 17, 2031") == ("2031-06-18", "2031-07-17")
    assert sorting._dates("From 05/06/2031 to 06/05/2031") == ("2031-05-06", "2031-06-05")
    assert sorting._dates("Printed 2031-06-30, sent 2031-07-02") == ("2031-06-30", "2031-07-02")
