# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""PDF statements, made at test time. Every name and amount is invented."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import add_reader
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen.canvas import Canvas

from sidon.demo import pdf
from sidon.readers import ReadError, find_reader, load_readers, pdf_reader, read_with

BANK = "Example Harbor Bank"
TEXT = {
    "id": "x", "type": "pdf-text", "date_formats": ["%d/%m/%Y"], "decimal": ".", "period": r"Period (?P<start>\S+) to (?P<end>\S+)",
    "opening": r"Opening (?P<amount>\S+)", "closing": r"Closing (?P<amount>\S+)",
    "line": r"^(?P<date>\d\d/\d\d/\d{4}) (?P<text>.+?) (?P<amount>-?[\d.,]+)$",
}  # fmt: skip
COLUMNS = {k: v for k, v in TEXT.items() if k != "line"} | {
    "type": "pdf-columns", "start_after": "^Date Details", "stop_at": "^Closing",
    "columns": {"date": [40, 115], "text": [115, 355], "down": [355, 435], "up": [435, 515], "balance": [515, 600]},
}  # fmt: skip
HEAD = [[(50, "Date"), (120, "Details"), (360, "Out"), (440, "In"), (520, "Balance")]]


def top(opening: str, period: str = "Period 01/01/2031 to 31/01/2031") -> list:
    return [[(50, BANK)], [(50, period)], [(50, f"Opening {opening}")]]


def line(*cells: str, at: tuple[int, ...] = (50, 120, 360, 440, 520)) -> list:
    return [(x, c) for x, c in zip(at, cells, strict=False) if c]


@pytest.fixture
def read(tmp_path):
    def run(rows: list, base: dict = TEXT, currency: str = "USD", **changes: object):
        path = tmp_path / "file.pdf"
        pdf(path, rows)
        spec = {k: v for k, v in (base | changes).items() if v is not None}
        return pdf_reader.read(path, spec, currency)

    return run


def changes_of(statement) -> list[int]:
    return [x.change for x in statement.lines]


# pdf-text


def simple(*lines: str, opening: str = "100.00", closing: str = "80.00", **more: str) -> list:
    return [*top(opening, **more), *([(50, x)] for x in lines), [(50, f"Closing {closing}")]]


def test_text(read):
    found = read(simple("05/01/2031 Demo Noodle Bar -20.50", "31/01/2031 Interest 0.50"))
    assert (found.start, found.end, found.opening, found.closing, found.gap()) == ("2031-01-01", "2031-01-31", 10000, 8000, 0)
    assert [(x.date, x.text, x.change) for x in found.lines] == [("2031-01-05", "Demo Noodle Bar", -2050), ("2031-01-31", "Interest", 50)]


def test_a_month_without_lines(read):
    found = read(simple(closing="100.00"))
    assert found.lines == [] and found.gap() == 0 and found.notes == ["The statement has no lines."]


def test_a_line_that_continues_on_the_next_line(read):
    found = read(simple("05/01/2031 Demo Noodle -20.00", "Bar   in Sample City", "06/01/2031 x 0.00"), text_continues=True, stop_at="^Closing")
    assert found.lines[0].text == "Demo Noodle Bar in Sample City" and found.lines[1].text == "x"


def test_text_on_2_pages(read):
    rows = [*top("0.00"), *([(50, f"{1 + n % 28:02d}/01/2031 Shop {n} 1.00")] for n in range(60)), [(50, "Closing 60.00")]]
    found = read(rows)
    assert len(found.lines) == 60 and found.gap() == 0


def test_dates_without_a_year_from_december_to_january(read):
    found = read(simple("Dec 30 Shop -5.00", "Jan 02 Shop -15.00", period="Period 2030-12-18 to 2031-01-17"), date_formats=["%b %d"],
                 period_formats=["%Y-%m-%d"], line=r"^(?P<date>\w{3} \d\d) (?P<text>.+?) (?P<amount>-?[\d.]+)$")  # fmt: skip
    assert [x.date for x in found.lines] == ["2030-12-30", "2031-01-02"]


def test_a_line_a_few_days_after_a_period_that_ends_in_december(read):
    found = read(simple("Jan 02 Shop -20.00", period="Period 2030-12-01 to 2030-12-31"), date_formats=["%b %d"],
                 period_formats=["%Y-%m-%d"], line=r"^(?P<date>\w{3} \d\d) (?P<text>.+?) (?P<amount>-?[\d.]+)$")  # fmt: skip
    assert found.lines[0].date == "2031-01-02"


@pytest.mark.parametrize(("printed", "start", "end"), [
    ("20 Dec - 19 Jan 2031", "2030-12-20", "2031-01-19"), ("20 Jan - 19 Feb 2031", "2031-01-20", "2031-02-19"),
    ("1 Jan - 31 Dec 2031", "2031-01-01", "2031-12-31"), ("29 Feb - 28 Mar 2032", "2032-02-29", "2032-03-28"),
    ("20 Dec 2030 - 19 Jan 2031", "2030-12-20", "2031-01-19"),
])  # fmt: skip
def test_a_period_with_one_year(read, printed, start, end):
    found = read(simple("x", closing="100.00", period=printed), period=r"(?P<start>\d+ \w{3}(?: \d{4})?) - (?P<end>\d+ \w{3} \d{4})", period_formats=["%d %b %Y", "%d %b"])
    assert (found.start, found.end) == (start, end)


def test_a_period_that_the_date_format_turns_around_is_refused(read):
    # Sidon must not move the start by a year when the statement prints the year.
    with pytest.raises(ReadError, match="date format of the reader is wrong"):
        read(simple(period="Period 01/12/2031 to 02/03/2031"), date_formats=["%d/%m/%Y"])


def test_29_february(read):
    spec = {"date_formats": ["%d %b"], "period_formats": ["%Y-%m-%d"], "line": r"^(?P<date>\d\d \w{3}) (?P<text>.+?) (?P<amount>-?[\d.]+)$"}
    assert read(simple("29 Feb Shop -20.00", period="Period 2032-02-01 to 2032-02-29"), **spec).lines[0].date == "2032-02-29"


@pytest.mark.parametrize("mark", ["CR", " CR", " cr"])
def test_credit_marks_on_a_card(read, mark):
    rows = simple("05/01/2031 Demo Noodle Bar 30.00", f"06/01/2031 Payment 50.00{mark}")
    spec = {"line": r"^(?P<date>\S+) (?P<text>.+?) (?P<amount>[\d.]+(?: ?CR)?)$" if mark != " cr" else r"^(?P<date>\S+) (?P<text>.+?) (?P<amount>[\d.]+(?: cr)?)$"}
    found = read(rows, cr_means="minus", **spec)
    assert changes_of(found) == [3000, -5000] and found.gap() == 0
    with pytest.raises(Exception, match='CR. Set "cr_means"|cr. Set "cr_means"'):
        read(rows, **spec)


def test_sections_give_the_sign_and_the_hint(read):
    rows = [*top("100.00"), [(50, "Payments")], [(50, "05/01/2031 Payment -50.00")], [(50, "Purchases")], [(50, "06/01/2031 Shop 20.00")],
            [(50, "07/01/2031 Shop refund -5.00")], [(50, "Total purchases")], [(50, "08/01/2031 not a line 99.00")], [(50, "Closing 65.00")]]  # fmt: skip
    sections = [{"start": "^Payments", "sign": -1, "hint": "payment"}, {"start": "^Purchases", "stop": "^Total", "sign": 1}]
    found = read(rows, sections=sections)
    # The refund goes the other way, because the other amounts of its section have no minus.
    assert changes_of(found) == [-5000, 2000, -500] and found.gap() == 0 and [x.hint for x in found.lines] == ["payment", "", ""]


def test_a_part_with_its_own_rows(read):
    """Checks have the number first, and interest has no date."""
    rows = [*top("100.00"), [(50, "Checks")], [(50, "1021 05/01/2031 30.00")], [(50, "Purchases")], [(50, "06/01/2031 Shop 20.00")],
            [(50, "Interest")], [(50, "Interest on purchases 1.50")], [(50, "Interest on cash 0.00")], [(50, "Closing 48.50")]]  # fmt: skip
    number, no_date = r"^(?P<text>\d{4}) (?P<date>\S+) (?P<amount>[\d.]+)$", r"^(?P<text>Interest .+) (?P<amount>[\d.]+)$"
    sections = [{"start": "^Checks", "sign": -1, "line": number, "text": "Check"}, {"start": "^Purchases", "sign": -1},
                {"start": "^Interest$", "stop": "^Closing", "sign": -1, "hint": "interest", "line": no_date, "no_date": True}]  # fmt: skip
    found = read(rows, sections=sections)
    assert [(x.date, x.change, x.text) for x in found.lines] == [("2031-01-05", -3000, "Check 1021"), ("2031-01-06", -2000, "Shop"), ("2031-01-31", -150, "Interest on purchases")]
    assert found.gap() == 0 and found.lines[2].hint == "interest"


def test_only_the_last_day_and_the_number_of_days(read):
    rows = [[(50, BANK)], [(50, "Last day 17/03/2031")], [(50, "Days in period: 28")], [(50, "Opening 100.00")], [(50, "20/02/2031 Shop -20.00")], [(50, "Closing 80.00")]]
    found = read(rows, period=r"Last day (?P<end>\S+)", days=r"Days in period: (?P<days>\d+)")
    assert (found.start, found.end, found.gap()) == ("2031-02-18", "2031-03-17", 0)
    with pytest.raises(ReadError, match="number of days"):
        read(rows, period=r"Last day (?P<end>\S+)", days=r"Days in cycle: (?P<days>\d+)")


def test_the_sign_comes_from_the_balance(read):
    pattern = r"^(?P<date>\S+) (?P<text>.+?) (?P<amount>[\d.]+) (?P<balance>[\d.]+)$"
    rows = simple("05/01/2031 Shop 30.00 70.00", "06/01/2031 Pay 10.00 80.00")
    assert changes_of(read(rows, line=pattern, sign_from_balance=True)) == [-3000, 1000]
    # Without the opening balance, the sign of the first line would be a guess.
    with pytest.raises(ReadError, match='needs "opening"'):
        read(rows, line=pattern, sign_from_balance=True, opening=None)


def test_the_date_only_on_the_first_line_of_a_day(read):
    rows = simple("05/01/2031 Shop -5.00", "Other shop -15.00")
    found = read(rows, line=r"^(?:(?P<date>\d\d/\d\d/\d{4}) )?(?P<text>(?!Closing|Opening).+?) (?P<amount>-?[\d.]+)$")
    assert [x.date for x in found.lines] == ["2031-01-05"] * 2 and found.gap() == 0


def test_a_statement_with_the_newest_line_first(read):
    pattern = r"^(?P<date>\S+) (?P<text>.+?) (?P<amount>-?[\d.]+) (?P<balance>[\d.]+)$"
    found = read(simple("06/01/2031 Pay 10.00 80.00", "05/01/2031 Shop -30.00 70.00"), line=pattern)
    assert [x.text for x in found.lines] == ["Shop", "Pay"]


def test_a_printed_balance_that_does_not_fit_stops_the_file(read):
    pattern = r"^(?P<date>\S+) (?P<text>.+?) (?P<amount>-?[\d.]+) (?P<balance>[\d.]+)$"
    with pytest.raises(ReadError, match="does not follow the amounts at 2031-01-06"):
        read(simple("05/01/2031 Shop -30.00 70.00", "06/01/2031 Pay 10.00 90.00"), line=pattern)


@pytest.mark.parametrize(("part", "why"), [("period", "period is not where"), ("opening", "opening balance is not where"), ("closing", "closing balance is not where")])
def test_a_part_that_is_not_on_the_page_is_named(read, part, why):
    with pytest.raises(ReadError, match=why):
        read(simple(), **{part: "(?P<start>nothing)(?P<end>)(?P<amount>)"})


# pdf-columns


def test_columns(read):
    rows = [*top("1,000.00"), *HEAD, line("05/01/2031", "Demo Noodle Bar", "20.50", "", "979.50"), line("06/01/2031", "Salary", "", "1,000.00", "1,979.50"),
            [(50, "Closing 1,979.50")]]  # fmt: skip
    found = read(rows, COLUMNS)
    assert changes_of(found) == [-2050, 100000] and found.gap() == 0 and [x.balance for x in found.lines] == [97950, 197950]


def test_columns_on_2_pages_with_text_that_continues(read):
    body = [row for n in range(30) for row in (line(f"{1 + n % 28:02d}/01/2031", f"Shop {n}", "1.00", "", f"{99 - n}.00"), line("", "Sample City"))]
    rows = [*top("100.00"), *HEAD, *body[:38], *HEAD, *body[38:], [(50, "Closing 70.00")]]
    found = read(rows, COLUMNS, text_continues=True)
    assert len(found.lines) == 30 and found.gap() == 0 and {x.text for x in found.lines} == {f"Shop {n} Sample City" for n in range(30)}


@pytest.mark.parametrize("empty", ["-", "0.00", "\u2013"])
def test_a_column_with_a_dash_for_nothing(read, empty):
    rows = [*top("100.00"), *HEAD, line("05/01/2031", "Shop", "20.00", empty, "80.00"), line("06/01/2031", "Pay", empty, "5.00", "85.00"), [(50, "Closing 85.00")]]
    assert changes_of(read(rows, COLUMNS)) == [-2000, 500]


def test_an_amount_in_both_columns_is_refused(read):
    with pytest.raises(ReadError, match="both columns"):
        read([*top("100.00"), *HEAD, line("05/01/2031", "Shop", "20.00", "5.00"), [(50, "Closing 85.00")]], COLUMNS)


def test_columns_with_the_date_once_per_day(read):
    rows = [*top("100.00"), *HEAD, line("05/01/2031", "Shop", "20.00"), line("", "Shop 2", "10.00", "", "70.00"), [(50, "Closing 70.00")]]
    assert read(rows, COLUMNS).gap() == -1000  # Without the setting, the total shows the missing line.
    found = read(rows, COLUMNS, date_once_per_day=True)
    assert [(x.date, x.change) for x in found.lines] == [("2031-01-05", -2000), ("2031-01-05", -1000)] and found.gap() == 0


def test_a_balance_column_replaces_a_missing_opening_and_closing_balance(read):
    rows = [*top("x"), *HEAD, line("05/01/2031", "Shop", "20.00", "", "80.00"), line("06/01/2031", "Pay", "", "5.00", "85.00"), [(50, "Closing")]]
    found = read(rows, COLUMNS, opening=None, closing=None)
    assert (found.opening, found.closing) == (10000, 8500)


def test_spaces_in_the_amounts(read):
    rows = [*top("0,00"), *HEAD, line("05/01/2031", "Pay", "", "1 234,56 €", "1 234,56 €"), [(50, "Closing 1234,56")]]
    assert changes_of(read(rows, COLUMNS, "EUR", decimal=",")) == [123456]


# Files that nobody can read


def test_a_scan_has_no_text(tmp_path):
    path = tmp_path / "scan.pdf"
    canvas = Canvas(str(path))
    canvas.rect(50, 50, 200, 200, fill=1)
    canvas.showPage()
    canvas.save()
    with pytest.raises(ReadError, match="picture.*no text.*Download"):
        pdf_reader.page_texts(path)


def locked(tmp_path, user: str) -> Path:
    path = tmp_path / "locked.pdf"
    pdf(path, simple("05/01/2031 Shop -20.00"))
    out = PdfWriter(clone_from=PdfReader(path))
    out.encrypt(user, "owner")
    out.write(path)
    return path


def test_a_pdf_with_a_password(tmp_path):
    with pytest.raises(ReadError, match="has a password.*save a copy without"):
        pdf_reader.page_texts(locked(tmp_path, "secret"))


def test_a_pdf_that_only_forbids_changes_opens(tmp_path):
    assert BANK in pdf_reader.page_texts(locked(tmp_path, ""))[0]


@pytest.mark.parametrize("cut", [0, 5, 300])
def test_a_damaged_pdf(tmp_path, cut):
    path = tmp_path / "bad.pdf"
    pdf(path, simple())
    path.write_bytes(path.read_bytes()[:cut])
    with pytest.raises(ReadError, match="damaged.*Download it again"):
        pdf_reader.page_texts(path)


def test_find_reader_says_why_a_pdf_cannot_be_read(two, tmp_path):
    add_reader(two, "everyday", account="everyday", type="pdf-text", detect=[BANK])
    with pytest.raises(ReadError, match="password"):
        find_reader(two, locked(tmp_path, "secret"))
    assert find_reader(two, locked(tmp_path, ""))["id"] == "everyday"


@pytest.mark.parametrize("changes", [{"line": "("}, {"line": "^(?P<text>x)"}, {"period": None}, {"period": r"to (?P<end>\S+)"}])
def test_a_wrong_part_in_a_reader_is_a_clear_problem(two, tmp_path, changes):
    add_reader(two, "everyday", account="everyday", detect=[BANK], **{k: v for k, v in (TEXT | changes).items() if v is not None and k != "id"})
    pdf(tmp_path / "a.pdf", [*simple("x"), [(50, "x")]])
    with pytest.raises(ReadError, match="reader everyday is not complete.*Correct the reader|not where the reader looks"):
        read_with(two, tmp_path / "a.pdf", load_readers(two)["everyday"])


# The python type

GOOD = """
from __future__ import annotations
from dataclasses import dataclass
from sidon.readers import Line, Statement

@dataclass
class Row:
    day: str

def read(path, currency):
    first = Row(path.read_text().split()[0])
    return Statement(first.day, first.day, [Line(first.day, "Shop", -500)], 1000, 500)
"""


@pytest.fixture
def python_reader(two):
    add_reader(two, "my-reader", account="everyday", type="python", detect=["2031"])
    (two.inbox / "a.txt").write_text("2031-01-05 x")

    def run(code: str):
        (two.readers / "my-reader.py").write_text(code)
        return read_with(two, two.inbox / "a.txt", load_readers(two)["my-reader"])

    return run


def test_a_python_reader(two, python_reader):
    assert python_reader(GOOD).gap() == 0
    assert find_reader(two, two.inbox / "a.txt")["id"] == "my-reader"
    # The new text of the file counts at once, also when it has the same length.
    assert python_reader(GOOD.replace("-500", "-400")).gap() == -100
    assert not (two.readers / "__pycache__").exists()


@pytest.mark.parametrize(("code", "why"), [
    ("def read(path, currency):\n    return 1 / 0", "ZeroDivisionError"), ("def read(", "SyntaxError"), ("x = 1", "AttributeError"),
    ("import nothing_like_this", "nothing_like_this"), ("def read(path, currency):\n    raise SystemExit(1)", "SystemExit"),
    ("def read(path, currency):\n    return {}", "must give a Statement, and it gives dict"), (GOOD.replace("-500", "-5.5"), "whole number"),
    (GOOD.replace("[Line(first.day", '[Line("5 Jan"'), "'5 Jan' is not a date"), (GOOD.replace("1000, 500", '"10", 500'), "whole number"),
    ("from sidon.readers import ReadError\ndef read(path, currency):\n    raise ReadError('Page 2 is missing.')", "Page 2 is missing"),
])  # fmt: skip
def test_an_error_in_a_python_reader_is_a_clear_problem(python_reader, code, why):
    with pytest.raises(ReadError, match=why):
        python_reader(code)


def test_a_python_reader_without_its_file(two, python_reader):
    python_reader(GOOD)
    (two.readers / "my-reader.py").unlink()
    with pytest.raises(ReadError, match=r"my-reader\.py is missing"):
        read_with(two, two.inbox / "a.txt", load_readers(two)["my-reader"])
