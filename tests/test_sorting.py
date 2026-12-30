# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""One place for all files: Sidon finds the account of each file and builds a reader that proves itself."""

from __future__ import annotations

import json
import random
import shutil
import zipfile
from pathlib import Path

import pytest
from conftest import CODE, PASSCODE, add_reader, approve, keep, systems

from sidon import cli, demo, intake, setup_flow, sorting
from sidon.home import Home
from sidon.readers import auto, find_reader, pdf_reader

BANK, CARDS = "Example Harbor Bank", "Sample Card House"


def page(*rows: str) -> list[list[tuple[int, str]]]:
    return [[(50, r)] for r in rows]


def bank_pdf(path: Path, month: str = "06", title: str = "Checking account statement", bank: str = BANK, start: float = 100, lines: tuple = (("Corner Shop", -20), ("Salary", 50))) -> None:
    """A statement with a running balance. The sign of an amount shows only in the balance."""
    rows, balance = [bank, title, f"Statement period {month}/01/2031 to {month}/30/2031", f"Beginning balance ${start:,.2f}"], start
    for day, (text, change) in enumerate(lines, 13):
        balance += change
        rows.append(f"{month}/{day}/2031 {text} {abs(change):,.2f} {balance:,.2f}")
    demo.pdf(path, page(*rows, f"Ending balance ${balance:,.2f}"))


def card_pdf(path: Path, ends: str = "", month: int = 6, start: float = 0, bank: str = CARDS, lines: tuple = (("Corner Shop", 20), ("Payment received", -5))) -> None:
    names = "Jan Feb Mar Apr May Jun Jul".split()
    rows = [bank, "Credit card statement" + (f" for the card ending in {ends}" if ends else ""),
            f"Billing period {names[month - 2]} 18, 2031 - {names[month - 1]} 17, 2031", f"Previous balance ${start:,.2f}", f"New balance ${start + sum(x[1] for x in lines):,.2f}"]  # fmt: skip
    rows += [f"{names[month - 1]} {day:02d} {text} {'-' if change < 0 else ''}${abs(change):,.2f}" for day, (text, change) in enumerate(lines, 3)]
    demo.pdf(path, page(*rows, "Thank you"))


@pytest.fixture
def user(home: Home) -> Home:
    """2 accounts at one bank and 2 cards of one company."""
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "bank", [{"name": "Everyday", "type": "checking", "institution": BANK}, {"name": "Reserve", "type": "savings", "institution": BANK}])
    setup_flow.add_accounts(home, "card", [{"name": "Blue card", "institution": CARDS}, {"name": "Green card", "institution": CARDS}])
    return home


def by_file(rows: list[dict]) -> dict[str, dict]:
    return {name: row for row in rows for name in row["files"]}


def test_all_files_of_the_demo_in_any_order_with_any_name(tmp_path, monkeypatch):
    monkeypatch.setenv("SIDON_PASSCODE", PASSCODE)
    monkeypatch.setenv("SIDON_SETUP_CODE", CODE)
    home = Home(tmp_path / "my")
    home.create()
    for item in demo.ANSWERS:
        setup_flow.answer(home, item)
    demo.files(tmp_path / "files")
    found = sorted((tmp_path / "files").iterdir())
    random.Random(4).shuffle(found)
    real = {f"download ({n}){path.suffix}": path.name for n, path in enumerate(found)}
    for path, name in zip(found, real, strict=True):
        shutil.copy(path, home.inbox / name)
    rows = sorting.sort(home)
    accounts = {"everyday": "everyday-account", "card": "juniper-card", "home-loan": "home-loan", "invest": "investments", "retirement": "retirement-plan"}
    for name, row in by_file(rows).items():
        kind = next((k for k in accounts if real[name].startswith(k)), None)
        if kind:
            assert (row["account"], row["next"]) == (accounts[kind], "read"), real[name]
        else:  # The CSV file names no bank and no account. Only 1 account has no file yet.
            assert row["next"] == "ask" and row["possible"][0] == "savings" and set(row["possible"]) == {"savings", *accounts.values()}
            assert row["say"].startswith("Ask the user which account this is: Savings, or a new one")
            csv = name
    [row] = sorting.sort(home, account_id="savings", names=[csv])
    assert row["next"] == "read"
    done = intake.read_inbox(home)
    assert len(done) == 32 and {x["status"] for x in done} == {"added"} and not intake.problems(home)
    # The automatic readers and the readers of the demo give the same numbers.
    approve(home)
    result = systems(home)
    assert result.compared["open"] == [] and result.tracker["balances"]["2031-06"]["juniper-card"]["amount"] > 0
    demo.build(tmp_path / "demo")
    expected = json.loads((tmp_path / "demo" / "data" / "tracker.json").read_text())
    assert result.tracker["balances"] == expected["balances"] and result.tracker["portfolio"] == expected["portfolio"]
    held = [[r["holdings"] for r in sorted(intake.store(h).values(), key=lambda r: (r["account"], r["end"]))] for h in (home, Home(tmp_path / "demo"))]
    assert held[0] == held[1] and sum(map(bool, held[0])) == 12


def test_two_accounts_at_one_bank(user):
    bank_pdf(user.inbox / "1.pdf")
    bank_pdf(user.inbox / "2.pdf", title="Savings account statement", lines=(("Interest", 1.5),))
    found = by_file(sorting.sort(user))
    assert (found["1.pdf"]["account"], found["2.pdf"]["account"]) == ("everyday", "reserve")
    assert [x["account"] for x in intake.read_inbox(user)] == ["everyday", "reserve"]
    bank_pdf(user.inbox / "3.pdf", month="07", start=130, lines=())  # An empty month, and it ends in the future.
    assert intake.read_inbox(user)[0]["status"] == "problem"


def test_two_equal_cards_with_numbers_become_a_question_for_the_user(user):
    card_pdf(user.inbox / "a.pdf", "4321")
    card_pdf(user.inbox / "b.pdf", "8765", start=500)
    card_pdf(user.inbox / "c.pdf", "4321", month=5, start=0, lines=(("Shop", 9), ("Payment received", -9)))
    rows = sorting.sort(user)
    assert sorted(sorted(r["files"]) for r in rows) == [["a.pdf", "c.pdf"], ["b.pdf"]]
    assert all(r["next"] == "ask" and sorted(r["possible"]) == ["blue-card", "green-card"] and r["number_ends_in"] for r in rows)
    assert not list(user.readers.iterdir())
    # The user says which one is which. After that, each card has its own reader, for all later months too.
    assert sorting.sort(user, account_id="green-card", names=["a.pdf", "c.pdf"])[0]["next"] == "read"
    assert sorting.sort(user, account_id="blue-card", names=["b.pdf"])[0]["next"] == "read"
    card_pdf(user.inbox / "d.pdf", "8765", month=7, start=515)
    assert {x["file"]: x["account"] for x in intake.read_inbox(user)} == {"a.pdf": "green-card", "b.pdf": "blue-card", "c.pdf": "green-card", "d.pdf": "blue-card"}


def test_two_cards_that_look_the_same_never_get_one_reader(user):
    card_pdf(user.inbox / "a.pdf")
    card_pdf(user.inbox / "b.pdf", start=500)
    [row] = sorting.sort(user)
    assert row["next"] == "ask" and sorted(row["files"]) == ["a.pdf", "b.pdf"]
    # A reader for a.pdf would also take b.pdf. So Sidon builds none, and the assistant looks for a text that is different.
    [row] = sorting.sort(user, account_id="blue-card", names=["a.pdf"])
    assert row["next"] == "build" and not list(user.readers.iterdir())


def new_layout(path: Path, month: str = "07", start: float = 130) -> None:
    """The same words as `bank_pdf` at the top, and another order in the table."""
    rows = [BANK, "Checking account statement", f"Statement period {month}/01/2031 to {month}/28/2031", f"Beginning balance ${start:,.2f}"]
    demo.pdf(path, page(*rows, f"Corner Shop {month}/13/2031 20.00 {start - 20:,.2f}", f"Salary {month}/14/2031 50.00 {start + 30:,.2f}", f"Ending balance ${start + 30:,.2f}"))


def test_one_account_with_2_layouts_and_the_same_words(user, monkeypatch):
    monkeypatch.setattr(Home, "today", lambda self: "2031-08-10")
    bank_pdf(user.inbox / "a.pdf")
    new_layout(user.inbox / "b.pdf")
    add_reader(user, "by-hand", account="everyday", type="pdf-text", detect=[BANK, "Checking account statement"], date_formats=["%m/%d/%Y"], decimal=".", period=r"period (?P<start>\S+) to (?P<end>\S+)",
               opening=r"Beginning balance \$(?P<amount>\S+)", closing=r"Ending balance \$(?P<amount>\S+)", line=r"^(?P<text>[A-Z].+) (?P<date>\d\S+) (?P<amount>\d+\.\d\d) (?P<balance>\S+)$", sign_from_balance=True)  # fmt: skip
    # The words of the first reader are in both files. The balances show which reader is right.
    assert {n: r["next"] for n, r in by_file(sorting.sort(user, account_id="everyday", names=["a.pdf"])).items()} == {"a.pdf": "read"}
    assert sorted((x["file"], x["status"]) for x in intake.read_inbox(user)) == [("a.pdf", "added"), ("b.pdf", "added")]


def test_two_groups_of_one_account_do_not_stop_each_other(user, monkeypatch):
    """The first group gets its reader, also when nobody can read the second one yet."""
    monkeypatch.setattr(sorting, "same_layout", lambda a, b: False)
    bank_pdf(user.inbox / "a.pdf")
    new_layout(user.inbox / "b.pdf")
    bank_pdf(user.inbox / "c.pdf", month="05", start=70)
    found = by_file(sorting.sort(user))
    assert [found[f"{n}.pdf"]["next"] for n in "abc"] == ["read", "build", "read"] and len(list(user.readers.iterdir())) == 1


@pytest.mark.parametrize("person", [
    ("Sam Sample", "350 Example St", "Springfield, EX 12345"), ("SAM SAMPLE", "PO Box 42"), ("sam@example.com",), ("Sam Sample", "12 Demo Road", "Fable Town", "SHELBY EX1 2MP"),
])  # fmt: skip
def test_the_name_and_the_address_of_the_user_are_no_mark(user, person):
    """After a move, the same bank prints another address. The reader must still know the layout."""
    demo.pdf(user.inbox / "a.pdf", page(BANK, *person, "Checking account statement", "Statement period 06/01/2031 to 06/28/2031", "Beginning balance $100.00",
                                        "06/13/2031 Corner Shop -20.00 80.00", "06/14/2031 Salary 50.00 130.00", "Ending balance $130.00"))  # fmt: skip
    [row] = sorting.sort(user)
    [reader] = [json.loads(p.read_text()) for p in user.readers.iterdir()]
    assert row["next"] == "read" and "Checking account statement" in reader["detect"]
    assert not [w for w in reader["detect"] if any(w.casefold() in p.casefold() for p in person)]


def test_the_name_of_the_user_without_an_address_is_no_mark(user):
    """2 banks print the same name in a row of its own. So this row says nothing about the layout."""
    demo.pdf(user.inbox / "a.pdf", page(BANK, "Sam Sample", "Checking account statement", "Statement period 06/01/2031 to 06/28/2031", "Beginning balance $100.00",
                                        "06/13/2031 Corner Shop -20.00 80.00", "06/14/2031 Salary 50.00 130.00", "Ending balance $130.00"))  # fmt: skip
    demo.pdf(user.inbox / "b.pdf", page(CARDS, "Sam Sample", "Credit card statement", "Billing period 05/18/2031 - 06/17/2031", "Previous balance $0.00", "New balance $20.00", "06/03/2031 Corner Shop $20.00"))
    sorting.sort(user)
    assert [r["next"] for r in sorting.sort(user, account_id="blue-card", names=["b.pdf"])] == ["read"]
    readers = [json.loads(p.read_text()) for p in user.readers.iterdir()]
    assert len(readers) == 2 and not [r for r in readers if "Sam Sample" in r["detect"]]


@pytest.mark.parametrize("more, dates", [
    ("Statement period 06/01/2031 to 06/30/2031", ("2031-06-01", "2031-06-30")), ("Old rates from 01/01/2020 to 12/31/2020\nStatement period 06/01/2031 to 06/30/2031", ("2031-06-01", "2031-06-30")),
    ("Agreement of 03/05/2024\n06/13/2031 Shop\n06/20/2031 Shop", ("2031-06-13", "2031-06-20")), ("No date", ("", "")),
])  # fmt: skip
def test_an_old_date_is_not_the_period(more, dates):
    assert sorting._dates(more) == dates


def test_a_csv_of_a_card(user):
    """The name of the file has the last digits of the card. Without them, Sidon asks, and it proposes a loan last."""
    setup_flow.add_accounts(user, "loan", [{"name": "Zebra loan", "institution": "Example Lender", "type": "car"}])
    user.update_account("green-card", details=user.account("green-card")["details"] | {"number": "4417"})
    text = "Transaction Date,Description,Category,Type,Amount\n06/12/2031,Corner Shop,Groceries,Sale,-20.00\n06/13/2031,Demo Table,Dining,Sale,-9.00\n"
    (user.inbox / "Demo4417_Activity20310630.csv").write_text(text)
    [row] = sorting.sort(user)
    assert row["account"] == "green-card"
    (user.inbox / "Demo4417_Activity20310630.csv").rename(user.inbox / "Activity.csv")
    [row] = sorting.sort(user)
    assert row["next"] == "ask" and user.account(row["possible"][0])["kind"] == "card" and row["possible"][-1] == "zebra-loan"


@pytest.mark.parametrize("name, value, right", [("Card Last Four", "4417", True), ("Account #", "-14417", True), ("Card number", "xxxx4417", True), ("Card Last Four", "9999", False), ("Reference", "4417", False)])
def test_a_csv_with_the_number_of_the_card_in_a_column(user, name, value, right):
    card = next(a["id"] for a in user.load("accounts") if a["kind"] == "card")
    user.update_account(card, details=user.account(card).get("details", {}) | {"number": "4417"})
    path = user.inbox / "activity.csv"
    path.write_text(f"Date,Description,{name},Amount\n06/12/2031,Corner Shop,{value},20.00\n06/14/2031,Example Foods,{value},9.00\n")
    assert (sorting.choose(user, [sorting.look(path)], "")[0] == card) is right


def test_a_short_and_a_long_form_of_a_csv(user):
    """The names of the columns of the short form are the start of the long one."""
    short = "Date,Description,Amount"
    for name, header in (("short", short), ("long", f"{short},Category,Balance")):
        add_reader(user, name, account="everyday", type="csv", detect=[header], columns={"date": "Date", "text": "Description", "amount": "Amount"}, date_formats=["%m/%d/%Y"])
    (user.inbox / "a.csv").write_text(f"{short}\n06/12/2031,Corner Shop,-20.00\n")
    (user.inbox / "b.csv").write_text(f"{short},Category,Balance\n06/12/2031,Corner Shop,-20.00,Food,80.00\n")
    assert [find_reader(user, user.inbox / f)["id"] for f in ("a.csv", "b.csv")] == ["short", "long"]


def test_a_transfer_does_not_give_the_number_of_the_account(user):
    """The first number in the file belongs to another account of the user."""
    long = "0" * 6 + "12345"
    for month, start in (("05", 70), ("06", 100)):
        bank_pdf(user.inbox / f"{month}.pdf", month=month, start=start, title=f"Checking account statement, Account Number: {long}6789",
                 lines=(("Transfer to account ending 1234", -20), ("Salary", 50)) if month == "05" else (("Corner Shop", -20), ("Salary", 50)))  # fmt: skip
    [row] = sorting.sort(user)
    assert row["next"] == "read" and row["number_ends_in"] == ["6789"]
    [reader] = [json.loads(p.read_text()) for p in user.readers.iterdir()]
    assert reader["number"] == "6789" and long not in json.dumps(reader) and "1234" not in json.dumps(reader["detect"])
    # The other account of the same bank, with the same words. Its number is another one, so this reader does not take it, and Sidon asks.
    assert {x["status"] for x in intake.read_inbox(user)} == {"added"} and user.account("everyday")["details"]["number"] == "6789"
    bank_pdf(user.inbox / "x.pdf", title=f"Checking account statement, Account Number: {long}1234")
    [row] = sorting.sort(user)
    assert row["next"] == "ask" and set(row["possible"]) == {"everyday", "reserve"}


def test_a_bank_that_is_not_in_the_list(user):
    bank_pdf(user.inbox / "x.pdf", bank="Specimen Union")
    [row] = sorting.sort(user)
    assert row["next"] == "new" and row["looks_like"] == "bank" and row["first_rows"][0] == "Specimen Union"
    assert (row["from"], row["to"]) == ("2031-06-01", "2031-06-30") and "offer to add it" in row["say"]
    # The user never said where this account is, so it is possible.
    setup_flow.add_accounts(user, "bank", [{"name": "Old account", "institution": None}])
    assert sorting.sort(user)[0]["possible"] == ["old-account"]


def test_a_transfer_to_another_bank_of_the_user(user):
    """The date stands only on the first line of a day, so the transfer has none. It names the other bank, and even the type of the other account."""
    setup_flow.add_accounts(user, "bank", [{"name": "Rainy day", "type": "savings", "institution": "Specimen Meadow Savings"}])
    rows = ["Statement from 06/01/2031 to 06/30/2031", "Balance at the start 100.00", "06/02/2031 Rent for the flat 40.00 60.00", "Standing order to Specimen Meadow Savings 10.00 50.00",
            "to Specimen Meadow Savings", "06/20/2031 Shop 5.00 45.00", "Specimen Meadow Savings 5.00 40.00", "Balance at the end 40.00"]  # fmt: skip
    demo.pdf(user.inbox / "a.pdf", page(BANK, "Everyday account", *rows))
    assert sorting.sort(user, build=False)[0]["account"] == "everyday"
    # The name of the own bank is only in a picture. Then Sidon asks, and does not take the other bank.
    demo.pdf(user.inbox / "a.pdf", page("Your account", *rows))
    assert sorting.sort(user, build=False)[0]["next"] in ("ask", "new")
    # The own bank is only in the last row.
    demo.pdf(user.inbox / "a.pdf", page("Your savings and checking", *rows, f"{BANK} is a member of the Example Fund"))
    row = sorting.sort(user, build=False)[0]
    assert row.get("account", "everyday") in ("everyday", "reserve") and "rainy-day" not in row.get("possible", [])


def test_an_account_with_files_stays_possible(user):
    """A bank can have 2 layouts, and Sidon can be wrong about another file."""
    bank_pdf(user.inbox / "a.pdf")
    (user.inbox / "b.csv").write_text("Buchung;Vorgang;Betrag\n02.06.2031;Zinsen;5,00\n03.06.2031;Laden;-4,00\n")
    row = by_file(sorting.sort(user))["b.csv"]
    assert row["next"] == "ask" and "everyday" not in row["possible"][:3] and row["possible"][3] == "everyday"
    assert "or a new one" in row["say"] and row["say"].endswith("It can also be Everyday.")


def test_a_payment_to_a_card_does_not_make_it_a_card_statement(user):
    bank_pdf(user.inbox / "x.pdf", lines=((f"{CARDS} payment", -20), ("Transfer to savings", -5)))
    [row] = sorting.sort(user)
    assert row["account"] == "everyday" and row["next"] == "read"


def test_only_look(user):
    bank_pdf(user.inbox / "x.pdf")
    [row] = sorting.sort(user, build=False)
    assert (row["account"], row["next"]) == ("everyday", "build") and not list(user.readers.iterdir())


def test_folders_and_zip_files(user, tmp_path):
    folder = user.inbox / "2031" / "june"
    folder.mkdir(parents=True)
    bank_pdf(folder / "statement.pdf")
    (folder / ".DS_Store").write_text("x")
    bank_pdf(tmp_path / "statement.pdf", title="Savings account statement")
    with zipfile.ZipFile(tmp_path / "inner.zip", "w") as box:
        box.write(tmp_path / "statement.pdf", "../../../statement.pdf")
        box.write(tmp_path / "statement.pdf", "__MACOSX/._statement.pdf")
    with zipfile.ZipFile(user.inbox / "all.zip", "w") as box:
        box.write(tmp_path / "inner.zip", "more/inner.zip")
    sorting.gather(user)
    assert sorted(p.name for p in user.inbox.iterdir()) == ["statement-2.pdf", "statement.pdf"]
    assert not list(tmp_path.glob("../statement*.pdf"))
    assert {r["account"] for r in sorting.sort(user)} == {"everyday", "reserve"}


def test_a_zip_file_that_does_not_open_stays_and_says_why(user, monkeypatch):
    (user.inbox / "bad.zip").write_bytes(b"PK\x03\x04 nothing")
    with zipfile.ZipFile(user.inbox / "large.zip", "w") as box:
        box.writestr("a.csv", "x")
    monkeypatch.setattr(sorting, "MOST_BYTES", 0)
    found = by_file(sorting.sort(user))
    assert "damaged" in found["bad.zip"]["say"] and "too large" in found["large.zip"]["say"]
    assert {x["status"] for x in intake.read_inbox(user)} == {"problem"} and len(list(user.inbox.iterdir())) == 2
    with zipfile.ZipFile(user.inbox / "bad.zip", "w") as box:
        box.writestr("a.csv", "x")
        box.infolist()[0].flag_bits |= 1
    assert "password" in by_file(sorting.sort(user))["bad.zip"]["say"]


def test_files_that_nobody_can_read(user):
    (user.inbox / "photo.png").write_bytes(b"x")
    demo.pdf(user.inbox / "scan.pdf", [])
    found = by_file(sorting.sort(user))
    assert "PDF and CSV files only" in found["photo.png"]["say"] and "scan" in found["scan.pdf"]["say"]
    assert {r["next"] for r in found.values()} == {"problem"}


def test_a_statement_that_does_not_follow_the_one_before_it(user):
    keep(user, "everyday", "2031-05-01", "2031-05-31", 10_000, [("2031-05-03", "Shop", -500)])
    keep(user, "everyday", "2031-06-01", "2031-06-30", 9_500, [])
    assert not [m for m in intake.coverage(user) if m["type"] == "break"]
    keep(user, "blue-card", "2031-05-01", "2031-05-31", 10_000, [])
    keep(user, "blue-card", "2031-06-01", "2031-06-30", 77_700, [])
    [found] = [m for m in intake.coverage(user) if m["type"] == "break"]
    assert "opens with $777.00, but the one before it closed with $100.00" in found["text"] and "another account" in found["text"]


def test_take_a_statement_back(user, capsys):
    bank_pdf(user.inbox / "x.pdf")
    sorting.sort(user)
    intake.read_inbox(user)
    [row] = intake.listed(user)
    assert (row["account"], row["file"], row["lines"]) == ("everyday", "x.pdf", 2)
    assert cli.main(["statements", "--take-back", row["id"]]) == 0 and "x.pdf is in the inbox again" in capsys.readouterr().out
    assert intake.listed(user) == [] and [p.name for p in user.inbox.iterdir()] == ["x.pdf"] and not list(user.files.rglob("*.pdf"))
    assert cli.main(["statements", "--take-back", "nope"]) == 2


@pytest.mark.parametrize("args", [["sort", "a.pdf"], ["sort", "--account", "everyday"], ["sort", "--account", "nope", "a.pdf"], ["sort", "--account", "everyday", "a.pdf"], ["statements", "nope"]])
def test_wrong_commands(user, capsys, args):
    assert cli.main(args) == 2 and capsys.readouterr().err.startswith("Sidon: ")


# One file with 2 accounts


def both_pdf(path: Path, savings_end: str = "505.00") -> None:
    demo.pdf(path, page(BANK, "Combined statement 06/01/2031 to 06/30/2031", "CHECKING", "Checking opening 100.00", "06/13/2031 Shop -20.00", "Checking closing 80.00",
                        "SAVINGS", "Savings opening 500.00", "06/30/2031 Interest 5.00", f"Savings closing {savings_end}"))  # fmt: skip


def both_readers(home: Home, **more: object) -> None:
    number = r"(?P<amount>-?[\d.,]+)"
    for account, word in (("everyday", "Checking"), ("reserve", "Savings")):
        add_reader(home, account, account=account, type="pdf-text", detect=[BANK, "Combined statement"], date_formats=["%m/%d/%Y"], decimal=".",
                   period=r"(?P<start>\S+) to (?P<end>\S+)", opening=f"{word} opening {number}", closing=f"{word} closing {number}",
                   start_after=f"^{word.upper()}", stop_at=f"^{word} closing", line=rf"^(?P<date>\d\d/\d\d/\d+) (?P<text>.+?) {number}$", **more)  # fmt: skip


def test_one_file_with_2_accounts(user):
    both_readers(user, shares_file=True)
    both_pdf(user.inbox / "x.pdf")
    [done] = intake.read_inbox(user)
    assert (done["status"], done["account"], done["closing"]) == ("added", "everyday", 8_000)
    assert [(m["account"], m["closing"]) for m in done["more"]] == [("reserve", 50_500)]
    assert len(intake.listed(user)) == 2 and intake.reread(user) == []
    both_pdf(user.inbox / "again.pdf")
    assert intake.read_inbox(user)[0]["status"] == "known" and len(intake.listed(user)) == 2
    assert intake.test_reader(user, "reserve", user.path / intake.store(user).popitem()[1]["file"])["issues"] == []
    # Both leave together, because the file is 1 file.
    intake.take_back(user, intake.listed(user)[0]["id"])
    assert intake.listed(user) == [] and len(list(user.inbox.iterdir())) == 1


def test_if_1_of_2_accounts_is_wrong_nothing_is_kept(user):
    both_readers(user, shares_file=True)
    both_pdf(user.inbox / "x.pdf", savings_end="999.00")
    assert intake.read_inbox(user)[0]["status"] == "problem" and intake.listed(user) == []


def test_without_the_mark_2_readers_are_a_mistake(user):
    both_readers(user)
    both_pdf(user.inbox / "x.pdf")
    assert "More than one reader fits" in intake.read_inbox(user)[0]["problem"]


# The automatic reader proves itself, or there is none.


def build(path: Path, debt: bool = False, market: bool = False) -> dict | None:
    return auto.build([path], "USD", "2031-07-20", debt, market)


@pytest.mark.parametrize("date, period", [
    (("2031-06-13", "2031-06-14"), "2031-06-01 to 2031-06-30"), (("13/06/2031", "14/06/2031"), "01/06/2031 - 30/06/2031"), (("06/13/31", "06/14/31"), "06/01/31 through 06/30/31"),
    (("13.06.2031", "14.06.2031"), "01.06.2031 - 30.06.2031"), (("13.06.", "14.06."), "01.06.2031 - 30.06.2031"), (("13 Jun", "14 Jun"), "1 June 2031 to 30 June 2031"),
    (("Jun 13", "Jun 14"), "June 1, 2031 to June 30, 2031"), (("06/13", "06/14"), "06/01/2031 to 06/30/2031"), (("13 Jun 2031", "14 Jun 2031"), "01 Jun 2031 to 30 Jun 2031"),
    (("13-Jun-2031", "14-Jun-2031"), "01-Jun-2031 to 30-Jun-2031"), (("JUN 13", "JUN 14"), "Jun 1 - Jun 30, 2031"),
])  # fmt: skip
def test_the_usual_forms_of_a_date(tmp_path, date, period):
    demo.pdf(tmp_path / "x.pdf", page(BANK, f"Period {period}", "Opening balance 100.00", f"{date[0]} Shop -20.00", f"{date[1]} Pay 50.00", "Closing balance 130.00"))
    spec = build(tmp_path / "x.pdf")
    assert spec
    done = auto.pdf_reader.read(tmp_path / "x.pdf", spec, "USD")
    assert (done.start, done.end, [(x.date, x.text, x.change) for x in done.lines]) == ("2031-06-01", "2031-06-30", [("2031-06-13", "Shop", -2000), ("2031-06-14", "Pay", 5000)])


@pytest.mark.parametrize("amounts", [("(20.00)", "50.00"), ("20.00-", "50.00"), ("$-20.00", "$50.00"), ("-$20.00", "$50.00"), ("20.00 DR", "50.00 CR"), ("\u221220.00".replace("\u2212", "-"), "50.00")])
def test_the_usual_forms_of_an_amount(tmp_path, amounts):
    demo.pdf(tmp_path / "x.pdf", page(BANK, "Period 06/01/2031 to 06/30/2031", "Opening balance 100.00", f"06/13 Shop {amounts[0]}", f"06/14 Pay {amounts[1]}", "Closing balance 130.00"))
    spec = build(tmp_path / "x.pdf")
    assert spec and [x.change for x in auto.pdf_reader.read(tmp_path / "x.pdf", spec, "USD").lines] == [-2000, 5000]


def test_no_reader_when_the_file_proves_nothing(tmp_path):
    def case(*rows: str, debt: bool = False) -> dict | None:
        demo.pdf(tmp_path / "x.pdf", page(BANK, *rows))
        return build(tmp_path / "x.pdf", debt)

    period, ends = "Period 06/01/2031 to 06/30/2031", ("Opening balance 100.00", "Closing balance 130.00")
    assert case(period, *ends, "06/13 Shop -20.00", "06/14 Pay 50.00")
    assert not case(period, *ends, "06/13 Shop -20.00", "06/14 Pay 50.01")
    assert not case(period, *ends, "06/13 Shop 20.00", "06/14 Pay 50.00"), "the signs are not there"
    assert not case(period, "Opening balance 100.00", "06/13 Shop -20.00", "06/14 Pay 50.00"), "no closing balance"
    assert not case(*ends, "06/13 Shop -20.00", "06/14 Pay 50.00"), "no period"
    same = ("Opening balance 100.00", "Closing balance 100.00")
    assert not case(period, *same, "06/13 Shop 20.00", "06/14 Back -20.00"), "with every sign turned around, it also adds up"
    assert not case("Period 01/02/2031 to 02/03/2031", *ends, "01/02/2031 Shop -20.00", "02/02/2031 Pay 50.00"), "day and month are not clear"
    assert not case(period, *ends)


@pytest.mark.parametrize("right", [True, False])
@pytest.mark.parametrize("balance", [True, False])
def test_two_columns_of_amounts_and_the_date_once_per_day(tmp_path, right, balance):
    """2 pages. Each page carries the balance forward, and a long text goes on in the next row."""

    def at(edge: int, text: str) -> tuple[float, str]:
        return (edge - sum(2.78 if c in ".," else 5.56 for c in text) if right else edge - 50, text)

    def line(day: str, text: str, out: str = "", into: str = "", left: str = "") -> list:
        cells = [(400, out), (470, into), *([(540, left)] if balance else [])]
        return [(50, day), (120, text), *(at(x, v) for x, v in cells if v)] if day else [(120, text), *(at(x, v) for x, v in cells if v)]

    top = [[(50, "Specimen Union")], [(50, "Period 01 Jun 2031 to 30 Jun 2031")], [(50, "Day"), (120, "What"), (370, "Out"), (440, "In")]]
    rows = [*top, [(120, "Brought forward"), at(540, "1,000.00")], line("02 Jun 31", "Rent for the flat", "890.00"), line("", "Transfer to Example Harbor Bank", "50.00", "", "60.00"),
            line("03 Jun 31", "Corner Shop", "9.50", "", "50.50"), [(120, "at the old mill")], [(120, "Carried forward"), at(540, "50.50")]]  # fmt: skip
    rows += [[(50, "Page 2")]] * (44 - len(rows))
    rows += [*top, [(120, "Brought forward"), at(540, "50.50")], line("25 Jun 31", "Salary", "", "2,100.00", "2,150.50"), line("", "Fee", "3.00", "", "2,147.50"),
             [(120, "Carried forward"), at(540, "2,147.50")], [(50, "Total in 2,100.00 Total out 952.50")]]  # fmt: skip
    demo.pdf(tmp_path / "x.pdf", rows)
    spec = build(tmp_path / "x.pdf")
    assert spec and spec["type"] == "pdf-columns"
    done = auto.pdf_reader.read(tmp_path / "x.pdf", spec, "USD")
    assert [(x.date[-2:], x.text, x.change) for x in done.lines] == [
        ("02", "Rent for the flat", -89_000), ("02", "Transfer to Example Harbor Bank", -5_000), ("03", "Corner Shop at the old mill", -950), ("25", "Salary", 210_000), ("25", "Fee", -300)]  # fmt: skip
    assert (done.opening, done.closing) == (100_000, 214_750)


@pytest.mark.parametrize("first, last", [
    ("Balance last month USD", "Balance now USD"), ("You owed", "You owe now"), ("Debt before", "Latest debt"), ("Value on the first day", "Value on the last day"),
])  # fmt: skip
@pytest.mark.parametrize("turned", [False, True])
def test_other_words_for_the_2_balances(tmp_path, first, last, turned):
    """The words say which balance is which. With the 2 turned around, all signs would be wrong and the sum still right."""
    ends = [f"{first} 100.00", f"{last} 130.00"]
    demo.pdf(tmp_path / "x.pdf", page(CARDS, "Period 2031-06-01 / 2031-06-30", *(ends[::-1] if turned else ends), "Least payment 25.00", "2031-06-13 Shop 50.00", "2031-06-14 Payment 20.00 CR"))
    spec = build(tmp_path / "x.pdf", debt=True)
    assert spec
    done = auto.pdf_reader.read(tmp_path / "x.pdf", spec, "USD")
    assert (done.opening, done.closing, [x.change for x in done.lines]) == (10_000, 13_000, [5_000, -2_000])


def test_words_that_do_not_say_which_balance_it_is(tmp_path):
    demo.pdf(tmp_path / "x.pdf", page(CARDS, "Period 2031-06-01 to 2031-06-30", "Balance A 100.00", "Balance B 130.00", "2031-06-13 Shop 50.00", "2031-06-14 Payment -20.00"))
    assert build(tmp_path / "x.pdf", debt=True) is None


def test_an_automatic_reader_for_csv_needs_a_balance_column(tmp_path):
    path = tmp_path / "x.csv"
    path.write_text("Date,Description,Amount,Balance\n2031-06-13,Shop,-20.00,80.00\n2031-06-14,Pay,50.00,130.00\n")
    assert build(path)["amount_means"] == "change"
    path.write_text("Date,Description,Amount\n2031-06-13,Shop,-20.00\n")
    assert build(path) is None
    path.write_text("Date,Description,Amount,Balance\n2031-06-13,Shop,20.00,-120.00\n2031-06-14,Payment,-50.00,-70.00\n")
    spec = build(path, debt=True)
    assert spec["balance_means"] == "opposite" and [x.change for x in auto.csv_reader.read(path, spec, "USD").lines] == [2000, -5000]


def lines_of(path, currency="SEK"):
    return pdf_reader.read(path, auto.build([path], currency, "2031-12-31", False, False), currency)


def test_the_amount_and_the_balance_before_the_text(tmp_path):
    """Spaces in the thousands, the word for the currency after the amount, and the text at the end of the row."""
    rows = ["Sample Skerry Bank", "Period 01-06-2031 \u2013 30-06-2031", "Balance at the start 12 843,17 kr", "Date Amount Balance Narrative",
            "02-06-2031 -2 140,00 10 703,17 Sample Rent 4417", "13-06-2031 -84,60 10 618,57 Demo Foods", "30-06-2031 +9 312,75 19 931,32 Wages", "Balance at the end 19 931,32 kr"]  # fmt: skip
    path = tmp_path / "skerry.pdf"
    demo.pdf(path, page(*rows))
    found = lines_of(path)
    assert (found.opening, found.closing, found.gap()) == (1284317, 1993132, 0)
    assert [(x.change, x.text) for x in found.lines] == [(-214000, "Sample Rent 4417"), (-8460, "Demo Foods"), (931275, "Wages")]


CSV_TITLE = "Sample Pebble Society\n{}\nDownloaded for,1 June 2031,30 June 2031\n\nCompleted,Reference,Paid out,Paid in,Running total\n{}"


def test_the_rows_above_a_csv_table_name_the_account(user):
    setup_flow.add_accounts(user, "bank", [{"name": "Easy account", "institution": "Sample Pebble Society"}, {"name": "Holiday pot", "institution": "Sample Pebble Society"}])
    easy = "30 Jun 2031,Fee,9.00,,691.00\n12 Jun 2031,Pay,,500.00,700.00\n10 Jun 2031,Shop,50.00,,200.00\n"
    pot = "30 Jun 2031,Interest,,1.00,61.00\n12 Jun 2031,Gift,,20.00,60.00\n10 Jun 2031,Shop,5.00,,40.00\n"
    (user.inbox / "data.csv").write_text(CSV_TITLE.format("Easy account", easy))
    (user.inbox / "data (1).csv").write_text(CSV_TITLE.format("Holiday pot", pot))
    found = {row["account"]: (row["next"], row["files"]) for row in sorting.sort(user)}
    assert found == {"easy-account": ("read", ["data.csv"]), "holiday-pot": ("read", ["data (1).csv"])}
    assert {r["status"] for r in intake.read_inbox(user)} == {"added"}
