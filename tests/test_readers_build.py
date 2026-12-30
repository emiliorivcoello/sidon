# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Sidon makes a reader without help for many layouts. All statements here are invented."""

from __future__ import annotations

import random
from datetime import date, timedelta
from pathlib import Path

import pytest

from sidon import intake, setup_flow, sorting
from sidon.demo import pdf
from sidon.home import Home
from sidon.readers import Statement, auto, pdf_reader

BANK, CARD = "Example Harbor Bank", "Example Harbor Card"
SHOPS = ("Demo Noodle Bar", "Example Foods", "Unknown Place 4411", "Sample Studio", "Interest Cafe", "Payment Demo Pharmacy", "Demo Books 12 / 34")


def rows(*texts: str) -> list[list[tuple[int, str]]]:
    """Each text is a row. "|" starts the next column."""
    at = (50, 120, 400, 480, 560)
    return [[(x, c) for x, c in zip(at, text.split("|"), strict=False) if c] for text in texts]


def make(path: Path, *texts: str) -> Path:
    pdf(path, rows(*texts))
    return path


def build(*paths: Path, debt: bool = False) -> dict | None:
    return auto.build(list(paths), "USD", "2031-07-20", debt, False)


def read(path: Path, debt: bool = False) -> Statement:
    spec = build(path, debt=debt)
    assert spec is not None
    found = pdf_reader.read(path, spec, "USD")
    assert found.gap() == 0
    return found


def short(found: Statement) -> list[tuple[str, int, str]]:
    return [(x.date[5:], x.change, x.text) for x in found.lines]


BANK_TOP = (BANK, "Statement period 05/01/2031 to 05/31/2031")
CARD_TOP = (CARD, "Billing period 05/18/2031 - 06/17/2031")


def test_parts_of_a_card_statement_without_signs(tmp_path):
    found = read(make(tmp_path / "a.pdf", *CARD_TOP, "Previous balance||||$500.00", "Payments and credits||||-$500.00", "Purchases||||$75.50", "Interest charged||||$8.25",
                      "New balance||||$83.75", "Payments and credits", "05/25|Payment received||$500.00", "Purchases", "Date|Description||Amount",
                      "05/20|Demo Noodle Bar||$25.50", "06/02|Example Foods||$50.00", "Total purchases|||$75.50", "Interest charged",
                      "Interest charge on purchases|||$8.25", "Interest charge on cash advances|||$0.00", "Total interest for this period|||$8.25"), debt=True)  # fmt: skip
    # The table at the top has the same words as the titles. The interest has no date, so it counts on the last day. An interest of 0.00 is no line.
    assert short(found) == [("05-25", -50000, "Payment received"), ("05-20", 2550, "Demo Noodle Bar"), ("06-02", 5000, "Example Foods"),
                            ("06-17", 825, "Interest charge on purchases")]  # fmt: skip
    assert [x.hint for x in found.lines] == ["payment", "", "", "interest"]


def test_parts_of_a_bank_statement_with_checks(tmp_path):
    found = read(make(tmp_path / "a.pdf", *BANK_TOP, "Beginning balance on May 1, 2031||||$1,000.00", "Ending balance on May 31, 2031||||$1,324.50",
                      "Deposits and additions", "05/03|Sample Studio||$500.00", "Checks paid", "1021|05/05||$100.00", "1022|05/09||$50.00",
                      "ATM and debit card withdrawals", "05/06|Demo Noodle Bar||$25.50", "Daily ending balance", "05/03|1,500.00|05/09|1,324.50"))  # fmt: skip
    assert short(found) == [("05-03", 50000, "Sample Studio"), ("05-05", -10000, "Check 1021"), ("05-09", -5000, "Check 1022"), ("05-06", -2550, "Demo Noodle Bar")]


def test_a_part_that_goes_on_on_the_next_page(tmp_path):
    found = read(make(tmp_path / "a.pdf", *BANK_TOP, "Opening balance||||$1,000.00", "Closing balance||||$1,424.50", "Money in", "05/03|Sample Studio||$500.00",
                      "Money out", "05/06|Demo Noodle Bar||$25.50", "Page 2 of 2", "Money out (continued)", "05/09|Example Foods||$50.00", "Total money out|||$75.50"))  # fmt: skip
    assert [x.change for x in found.lines] == [50000, -2550, -5000]


def test_a_part_that_is_not_in_each_month(tmp_path):
    may = make(tmp_path / "a.pdf", *BANK_TOP, "Opening balance||||$1,000.00", "Closing balance||||$1,500.00", "Deposits", "05/03|Sample Studio||$500.00")
    june = make(tmp_path / "b.pdf", BANK, "Statement period 06/01/2031 to 06/30/2031", "Opening balance||||$1,500.00", "Closing balance||||$1,474.50",
                "Withdrawals", "06/06|Demo Noodle Bar||$25.50")  # fmt: skip
    july = make(tmp_path / "c.pdf", BANK, "Statement period 07/01/2031 to 07/19/2031", "Opening balance||||$1,474.50", "Closing balance||||$1,474.50")
    spec = build(may, june, july)
    assert [[x.change for x in pdf_reader.read(p, spec, "USD").lines] for p in (may, june, july)] == [[50000], [-2550], []]
    assert build(july) is None  # Without 1 line, nothing shows that the reader finds the lines.


def test_a_text_that_goes_on_and_looks_like_a_title(tmp_path):
    found = read(make(tmp_path / "a.pdf", *BANK_TOP, "Opening balance||||$1,000.00", "Closing balance||||$1,424.50", "Deposits", "05/03|Sample Studio||$500.00",
                      "Withdrawals", "05/06|Demo Noodle Bar||$25.50", "|Payment ref abc", "05/09|Example Foods||$50.00"))  # fmt: skip
    assert [x.change for x in found.lines] == [50000, -2550, -5000]


@pytest.mark.parametrize("line", ["05/20|Demo Noodle Bar|2% $0.51|$25.50", "05/20|Demo Noodle Bar|$0.51|$25.50"])
def test_a_card_that_prints_a_reward_on_each_row(tmp_path, line):
    found = read(make(tmp_path / "a.pdf", *CARD_TOP, "Previous balance||||$100.00", "New balance||||$25.50", line, "05/25|Payment received|0% $0.00|-$100.00"), debt=True)
    assert short(found) == [("05-20", 2550, "Demo Noodle Bar"), ("05-25", -10000, "Payment received")]


def test_only_the_last_day_and_the_number_of_days(tmp_path):
    found = read(make(tmp_path / "a.pdf", CARD, "Closing date 06/17/2031", "Days in billing period: 31", "Previous balance||||$0.00", "New balance||||$75.50",
                      "05/20|Demo Noodle Bar||$25.50", "06/02|Example Foods||$50.00"), debt=True)  # fmt: skip
    assert (found.start, found.end) == ("2031-05-18", "2031-06-17")


@pytest.mark.parametrize(("period", "stamp", "first"), [("3/21 - 4/20", "Statement date 4/20/2031", "03-21"), ("Mar 21 to Apr 20", "Statement Date: April 22, 2031", "03-21"), ("21.03. - 20.04.", "Invoice date 20.04.2031", "03-21"),
                                                         ("4/03 - 5/02", "Closing date 05/02/2031", "04-03")])  # fmt: skip
def test_the_year_stands_in_another_date(tmp_path, period, stamp, first):
    day = {"3/21 - 4/20": "3/27", "Mar 21 to Apr 20": "Mar 27", "21.03. - 20.04.": "27.03.", "4/03 - 5/02": "4/27"}[period]
    found = read(make(tmp_path / "a.pdf", CARD, stamp, f"Billing period {period}", "Previous balance||||$0.00", "New balance||||$25.50", f"{day}|Demo Noodle Bar||$25.50"), debt=True)
    assert found.start == f"2031-{first}" and found.end == ("2031-05-02" if first == "04-03" else "2031-04-20") and found.lines[0].date[8:] == "27"


def test_the_period_goes_over_new_year(tmp_path):
    found = read(make(tmp_path / "a.pdf", CARD, "Statement date 1/20/2031", "12/21 - 1/20", "Previous balance||||$0.00", "New balance||||$25.50", "12/27|Demo Noodle Bar||$25.50"), debt=True)
    assert (found.start, found.end, found.lines[0].date) == ("2030-12-21", "2031-01-20", "2030-12-27")


def test_a_bill_that_prints_only_its_own_date(tmp_path):
    texts = (CARD, "Invoice date: 04/20/2031", "Previous balance||||$100.00", "New balance||||$25.50", "03/27/2031|Demo Noodle Bar||$25.50", "04/02/2031|Payment received||-$100.00")
    spec = build(make(tmp_path / "a.pdf", *texts), debt=True)
    assert spec and spec["days"] == "month"
    found = read(tmp_path / "a.pdf", debt=True)
    assert (found.start, found.end) == ("2031-03-21", "2031-04-20") and short(found)[0] == ("03-27", 2550, "Demo Noodle Bar")


@pytest.mark.parametrize("columns", [False, True])
def test_a_hidden_mark_touches_the_first_date(tmp_path, columns):
    table = ("03/26|Sample Studio||$40.00|$140.00", "*end*det03/27|Example Foods|$12.00||$128.00") if columns else ("03/26 Sample Studio 40.00", "*end*det03/27 Example Foods -12.00")
    path = make(tmp_path / "a.pdf", BANK, "Statement period 03/21/2031 to 04/20/2031", "Opening balance||||$100.00", *table, "Closing balance||||$128.00")
    assert [(d, c) for d, c, _ in short(read(path))] == [("03-26", 4000), ("03-27", -1200)]
    assert "*end*det" in "\n".join(pdf_reader.page_texts(path)).splitlines()  # The mark stays, on its own row, for a reader that uses it.


def test_a_loan_row_with_principal_interest_and_the_full_payment(tmp_path):
    texts = (CARD, "Statement period 03/01/2031 to 03/31/2031", "Previous balance||||$9,000.00", "New balance||||$8,700.00", "3/05/2031|Payment|300.00|200.00|500.00")
    assert short(read(make(tmp_path / "a.pdf", *texts), debt=True)) == [("03-05", -30000, "Payment")]


@pytest.mark.parametrize("title", ["Date|Description|||Amount", "Payments and credits"])
def test_a_row_without_a_date_between_the_lines(tmp_path, title):
    texts = (*CARD_TOP, "Previous balance||||$100.00", "Credit limit||||$3,000.00", "New balance||||$74.50", title, "05/25|Payment received||-$25.00", "|Cash Back Adjustment||-$0.50")
    found = read(make(tmp_path / "a.pdf", *texts), debt=True)
    assert short(found) == [("05-25", -2500, "Payment received"), ("06-17", -50, "Cash Back Adjustment")]
    # The sum is wrong by 1 cent, so the row proves nothing.
    assert build(make(tmp_path / "b.pdf", *(t.replace("$74.50", "$74.51") for t in texts)), debt=True) is None


def test_a_loan_without_transactions(tmp_path):
    found = read(make(tmp_path / "a.pdf", "Example Harbor Mortgage", "Statement period 05/01/2031 to 05/31/2031", "Previous principal balance||||$200,000.00",
                      "Principal|||$600.00", "Interest|||$1,000.00", "Escrow|||$400.00", "New principal balance||||$199,400.00"), debt=True)  # fmt: skip
    assert short(found) == [("05-31", -60000, "Principal")] and found.lines[0].hint == "payment"


def test_day_and_month_when_only_1_order_gives_a_month(tmp_path):
    found = read(make(tmp_path / "a.pdf", CARD, "Statement period 04/05/2031 to 05/05/2031", "Previous balance||||$0.00", "New balance||||$30.00",
                      "Purchases", "04/07/2031|Demo Noodle Bar||$20.00", "04/16/2031|Example Foods||$10.00"), debt=True)  # fmt: skip
    assert (found.start, found.end) == ("2031-04-05", "2031-05-05")


def test_a_shop_number_is_not_a_part_of_the_amount(tmp_path):
    texts = (*BANK_TOP, "Opening balance||||$1,000.00", "Closing balance||||$1,100.00", "Deposits", "05/03|Demo Books 34 500.00", "Withdrawals", "05/06|Demo Books 34 400.00")
    assert short(read(make(tmp_path / "a.pdf", *texts))) == [("05-03", 50000, "Demo Books 34"), ("05-06", -40000, "Demo Books 34")]
    # Without an amount such as 1,234.56, the file does not show how it writes a thousand. Then Sidon does not choose.
    assert build(make(tmp_path / "b.pdf", *(t.replace("$1,0", "$").replace("$1,1", "$1") for t in texts))) is None


def test_no_reader_when_the_parts_prove_nothing(tmp_path):
    good = (*BANK_TOP, "Opening balance||||$1,000.00", "Closing balance||||$1,474.50", "Deposits", "05/03|Sample Studio||$500.00", "Withdrawals", "05/06|Demo Noodle Bar||$25.50")
    assert build(make(tmp_path / "a.pdf", *good))
    assert build(make(tmp_path / "b.pdf", *(t.replace("1,474.50", "1,474.51") for t in good))) is None  # The sum is wrong by 1 cent.
    # 2 titles that do not say the sign, with the same amounts: + and - fit in 2 ways.
    same = (*BANK_TOP, "Opening balance||||$1,000.00", "Closing balance||||$1,000.00", "Card activity", "05/03|Sample Studio||$25.50", "Other activity", "05/06|Demo Noodle Bar||$25.50")
    assert build(make(tmp_path / "c.pdf", *same)) is None


def test_from_the_inbox_to_the_lines(home: Home):
    """Sidon makes the reader, checks it and reads the file, and nobody writes a pattern."""
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "card", [{"name": "Blue card", "institution": CARD}])
    make(home.inbox / "a.pdf", *CARD_TOP, "Credit card statement", "Previous balance||||$500.00", "New balance||||$83.75", "Payments and credits", "05/25|Payment received||$500.00",
         "Purchases", "05/20|Demo Noodle Bar||$25.50", "06/02|Example Foods||$50.00", "Interest charged", "Interest charge on purchases|||$8.25")  # fmt: skip
    [row] = sorting.sort(home)
    assert row["next"] == "read" and row["account"] == "blue-card"
    [done] = intake.read_inbox(home)
    assert done["status"] == "added"
    [saved] = intake.store(home).values()
    assert [(x["change"], x["hint"]) for x in saved["lines"]] == [(-50000, "payment"), (2550, ""), (5000, ""), (825, "interest")]


def random_statement(rng: random.Random, path: Path, debt: bool, start: date, opening: int, look: dict) -> tuple[str, str, int, int, list[tuple[str, int]]]:
    """1 invented statement in parts, and what a reader must find in it."""
    end = start + timedelta(days=30)
    cash = lambda cents, mark="$": f"{'-' if cents < 0 else ''}{mark}{abs(cents) / 100:,.2f}"  # noqa: E731
    parts = []
    for title, sign, kind in look["parts"]:
        lines = [(start + timedelta(days=d), rng.choice(SHOPS), rng.randint(1, 90000)) for d in sorted(rng.randint(0, 30) for _ in range(rng.randint(1, 6)))]
        parts.append((title, sign, kind, [(end, "Interest charge on purchases", lines[0][2])] if kind == "interest" else lines))
    truth = [(d.isoformat(), sign * cents) for _, sign, _, lines in parts for d, _, cents in lines]
    closing = opening + sum(change for _, change in truth)
    out = [CARD if debt else BANK, f"Statement period {start:{look['period']}} to {end:{look['period']}}", f"Previous balance||||{cash(opening)}"]
    out += [f"{title}||||{cash(sum(c for *_, c in lines) * sign)}" for title, sign, _, lines in parts] if look["summary"] else []
    out.append(f"New balance||||{cash(closing)}")
    for title, _, kind, lines in parts:
        out += [title, "Date|Description||Amount"] if look["header"] else [title]
        for n, (day, text, cents) in enumerate(lines):
            out.append({"interest": f"{text}|||{cash(cents)}", "check": f"{1000 + n}|{day:{look['day']}}||{cash(cents, '')}"}.get(kind, f"{day:{look['day']}}|{text}||{cash(cents, look['mark'])}"))
            out += ["Page 2 of 3", f"{title} (continued)"] if look["pages"] and n == 1 and len(lines) > 2 else []
        out += [f"Total {title.lower()}|||{cash(sum(c for *_, c in lines))}"] if look["total"] else []
    make(path, *out, "Questions? Call the demo line.")
    return start.isoformat(), end.isoformat(), opening, closing, sorted(truth)


@pytest.mark.parametrize("seed", range(40))
def test_random_statements_in_parts(tmp_path, seed):
    """A reader that Sidon makes gives exactly the lines of the statement. No reader is also correct, but it must be rare."""
    rng = random.Random(seed)
    debt = seed % 2 == 0
    card = [[("Payments and credits", -1, ""), ("Purchases", 1, ""), ("Interest charged", 1, "interest")], [("Payments", -1, ""), ("Purchases and debits", 1, ""), ("Cash advances", 1, "")]]
    bank = [[("Deposits and additions", 1, ""), ("Checks paid", -1, "check"), ("Electronic withdrawals", -1, ""), ("Fees", -1, "")], [("Money in", 1, ""), ("Money out", -1, "")]]
    look = {"parts": rng.choice(card if debt else bank), "period": rng.choice(["%m/%d/%Y", "%B %d, %Y"]), "day": rng.choice(["%m/%d", "%m/%d/%y", "%b %d"]), "mark": rng.choice(["$", ""])}
    look |= {name: rng.random() < 0.5 for name in ("summary", "header", "pages", "total")}
    first = random_statement(rng, tmp_path / "a.pdf", debt, date(2031, 1, 13), 250000, look)
    second = random_statement(rng, tmp_path / "b.pdf", debt, date(2031, 2, 13), first[3], look)
    spec = build(tmp_path / "a.pdf", tmp_path / "b.pdf", debt=debt)
    assert spec is not None
    for name, truth in (("a.pdf", first), ("b.pdf", second)):
        found = pdf_reader.read(tmp_path / name, spec, "USD")
        assert (found.start, found.end, found.opening, found.closing, sorted((x.date, x.change) for x in found.lines)) == truth
