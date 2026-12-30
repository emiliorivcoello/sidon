# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""CSV exports as banks really make them. Every name and amount is invented."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import add_reader

from sidon.readers import ReadError, auto, csv_reader, find_reader, read_with
from sidon.readers.loader import load_readers

COLUMNS = {"date": "Date", "text": "Text", "amount": "Amount", "balance": "Balance"}
PLAIN = {"type": "csv", "id": "x", "columns": COLUMNS, "date_formats": ["%Y-%m-%d"]}
ROWS = "Date,Text,Amount,Balance\n2031-01-02,Sample Salary,1000.00,1500.00\n2031-01-05,Demo Noodle Bar,-20.50,1479.50\n"


@pytest.fixture
def read(tmp_path):
    def run(data: str | bytes, currency: str = "USD", **changes: object):
        path = tmp_path / "file.csv"
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
        spec = {k: v for k, v in (PLAIN | changes).items() if v is not None}
        return csv_reader.read(path, spec, currency)

    return run


def changes_of(statement) -> list[int]:
    return [line.change for line in statement.lines]


def test_a_normal_file(read):
    found = read(ROWS)
    assert (found.start, found.end, found.opening, found.closing, found.gap()) == ("2031-01-02", "2031-01-05", 50000, 147950, 0)
    assert [(x.date, x.text, x.change) for x in found.lines] == [("2031-01-02", "Sample Salary", 100000), ("2031-01-05", "Demo Noodle Bar", -2050)]


@pytest.mark.parametrize("mark", [",", ";", "\t", "|"])
def test_every_delimiter(read, mark):
    assert read(ROWS.replace(",", mark)).closing == 147950


def test_a_semicolon_file_with_decimal_commas(read):
    text = 'Date;Text;"Amount, in EUR";Balance\n05.01.2031;"Shop; Sample";-1.020,50;479,50\n'
    found = read(text, "EUR", columns=COLUMNS | {"amount": "Amount, in EUR"}, date_formats=["%d.%m.%Y"], decimal=",")
    assert changes_of(found) == [-102050] and found.lines[0].text == "Shop; Sample" and found.opening == 150000


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "cp1252"])
@pytest.mark.parametrize("end", ["\n", "\r\n", "\r"])
def test_encodings_and_line_ends(read, encoding, end):
    found = read(ROWS.replace("Demo Noodle Bar", "Café Demo").replace("\n", end).encode(encoding))
    assert found.lines[1].text == "Café Demo" and found.closing == 147950


def test_an_old_encoding_needs_its_name_in_the_reader(read):
    raw = "日付,摘要,金額,残高\n2031/01/05,見本商店 購入,\"-1,200\",\"8,800\"\n".encode("shift_jis")
    columns = {"date": "日付", "text": "摘要", "amount": "金額", "balance": "残高"}
    found = read(raw, "JPY", encoding="shift_jis", columns=columns, date_formats=["%Y/%m/%d"])
    assert found.lines[0].text == "見本商店 購入" and found.opening == 10000
    with pytest.raises(ReadError):
        read(raw, "JPY", columns=columns)


@pytest.mark.parametrize("raw", [b"PK\x03\x04\x14\x00\x06\x00\x08\x00", b"\xd0\xcf\x11\xe0\x00\x00\x00", b"\x00\x01\x02\x03"])
def test_a_spreadsheet_with_the_name_of_a_csv_file(read, raw):
    with pytest.raises(ReadError, match="not a text file.*Export"):
        read(raw)


def test_quoted_fields_with_line_breaks_commas_and_quotes(read):
    text = 'Date,Text,Amount,Balance\n2031-01-02,"Sample\r\nSalary, ""January""","1,000.00","1,500.00"\n2031-01-05,Shop "Demo" One,-20.50,1479.50\n'
    found = read(text)
    assert [x.text for x in found.lines] == ['Sample Salary, "January"', 'Shop "Demo" One'] and found.closing == 147950


def test_quotes_that_a_bank_does_not_escape(read):
    assert read(ROWS.replace("Demo Noodle Bar", '"Bar "Demo" One"')).closing == 147950


def test_an_open_quote_never_hides_the_rows_after_it(read):
    with pytest.raises(ReadError, match="quote mark"):
        read(ROWS.replace("Sample Salary", '"Sample Salary'), columns={k: v for k, v in COLUMNS.items() if k != "balance"})


def test_preamble_rows_and_blank_lines(read):
    text = "Account,Example Harbor Bank\nFrom,2031-01-01\n\n" + ROWS + "\n,,,\n\n"
    assert read(text, skip_rows=2).closing == 147950
    assert read("\n\n" + ROWS).closing == 147950


def test_a_file_without_a_header(read):
    found = read(ROWS.split("\n", 1)[1], header=False, columns={"date": "column 1", "text": "column 2", "amount": "column 3", "balance": "column 4"})
    assert len(found.lines) == 2 and found.closing == 147950


def test_a_column_without_a_name_and_2_columns_with_one_name(read):
    text = "Date,Text,Amount,Currency,Balance,Currency,\n2031-01-02,Sample,5.00,USD,15.00,USD,S\n"
    found = read(text, columns=COLUMNS | {"currency": "Currency (2)", "type": "column 7"}, types={"S": "down"})
    assert changes_of(found) == [-500]


@pytest.mark.parametrize("order", ["oldest first", "newest first", "newest day first, each day in order", "oldest day first, each day turned"])
def test_the_balances_prove_the_order_of_the_rows(read, order):
    rows = [("02", 100, 600), ("02", -50, 550), ("02", -30, 520), ("05", -20, 500), ("05", 7, 507)]
    first, second = rows[:3], rows[3:]
    turned = {"oldest first": rows, "newest first": rows[::-1], "newest day first, each day in order": second + first,
              "oldest day first, each day turned": first[::-1] + second[::-1]}[order]  # fmt: skip
    found = read("Date,Text,Amount,Balance\n" + "".join(f"2031-01-{d},x,{a}.00,{b}.00\n" for d, a, b in turned))
    assert changes_of(found) == [10000, -5000, -3000, -2000, 700] and (found.opening, found.closing) == (50000, 50700)


def test_one_day_with_the_newest_line_first(read):
    found = read("Date,Text,Amount,Balance\n2031-01-02,b,-20.00,80.00\n2031-01-02,a,50.00,100.00\n")
    assert [x.text for x in found.lines] == ["a", "b"] and (found.opening, found.closing) == (5000, 8000)


def test_a_missing_row_breaks_the_balance_column(read):
    with pytest.raises(ReadError, match="does not follow the amounts at 2031-01-09"):
        read(ROWS + "2031-01-09,Shop,-1.00,1400.00\n")


IN_OUT = {"date": "Date", "text": "Text", "down": "Out", "up": "In"}


@pytest.mark.parametrize("rows", [
    "2031-01-02,Pay,,100.00\n2031-01-03,Shop,20.00,\n", "2031-01-02,Pay,-,100.00\n2031-01-03,Shop,20.00,\u2013\n",
    "2031-01-02,Pay,0.00,100.00\n2031-01-03,Shop,20.00,0.00\n", "2031-01-02,Pay,,100.00\n2031-01-03,Shop,-20.00,\n",
])  # fmt: skip
def test_columns_for_money_in_and_out(read, rows):
    assert changes_of(read("Date,Text,Out,In\n" + rows, columns=IN_OUT)) == [10000, -2000]


def test_a_minus_in_one_row_of_the_out_column_is_a_correction(read):
    found = read("Date,Text,Out,In\n2031-01-02,Shop,20.00,\n2031-01-03,Shop refund,-5.00,\n", columns=IN_OUT)
    assert changes_of(found) == [-2000, 500]


@pytest.mark.parametrize(("row", "why"), [("Shop,5.00,6.00", "both columns"), ("Shop,,", "no amount"), ("Shop,free,", "no amount")])
def test_a_row_without_one_clear_side_is_refused(read, row, why):
    with pytest.raises(ReadError, match=f"Row 2 .*{why}"):
        read(f"Date,Text,Out,In\n2031-01-02,{row}\n", columns=IN_OUT)


def test_a_type_column_gives_the_hint(read):
    text = "Date,Text,Amount,Type\n2031-01-02,x,5.00,INT\n2031-01-03,y,-1.00,Fee\n2031-01-04,z,-1.00,Other\n"
    found = read(text, columns={"date": "Date", "text": "Text", "amount": "Amount", "type": "Type"}, types={"int": "interest", "fee": "fee"})
    assert [x.hint for x in found.lines] == ["interest", "fee", ""] and changes_of(found) == [500, -100, -100]


def test_a_type_column_gives_the_direction_of_amounts_without_a_sign(read):
    text = "Date,Text,Amount,Type\n2031-01-02,x,5.00,Credit\n2031-01-03,y,1.00,Debit\n2031-01-04,z,2.00,Charge\n"
    columns = {"date": "Date", "text": "Text", "amount": "Amount", "type": "Type"}
    types = {"credit": "up", "debit": "down", "charge": "down fee"}
    found = read(text, columns=columns, types=types)
    assert changes_of(found) == [500, -100, -200] and [x.hint for x in found.lines] == ["", "", "fee"]
    del types["charge"]
    with pytest.raises(ReadError, match="Row 4 .*'Charge'.*up.*down"):
        read(text, columns=columns, types=types)


def test_credit_marks(read):
    text = "Date,Text,Amount\n2031-01-02,x,5.00 CR\n2031-01-03,y,1.00 DR\n"
    columns = {k: v for k, v in COLUMNS.items() if k != "balance"}
    assert changes_of(read(text, columns=columns, cr_means="minus")) == [-500, 100]
    with pytest.raises(ReadError, match="cr_means"):
        read(text, columns=columns)


@pytest.mark.parametrize(("means", "shop"), [("change", -2050), ("opposite", 2050)])
def test_amount_means_for_a_card(read, means, shop):
    text = "Date,Text,Amount\n2031-01-05,Demo Noodle Bar,-20.50\n2031-01-06,Payment,100.00\n"
    found = read(text, columns={k: v for k, v in COLUMNS.items() if k != "balance"}, amount_means=means)
    assert changes_of(found) == [shop, 10000 if means == "change" else -10000] and found.closing is None


def test_a_debt_that_the_bank_prints_as_a_negative_balance(read):
    text = "Date,Text,Amount,Balance\n2031-01-05,Demo Noodle Bar,-20.00,-120.00\n2031-01-06,Payment,100.00,-20.00\n"
    found = read(text, amount_means="opposite", balance_means="opposite")
    assert (found.opening, found.closing, found.gap()) == (10000, 2000, 0)


def test_the_booking_date_sets_the_period(read):
    text = "Date,Booked,Text,Amount\n2030-12-30,2031-01-02,x,5.00\n2031-01-03,,y,5.00\n"
    found = read(text, columns={"date": "Date", "posted": "Booked", "text": "Text", "amount": "Amount"})
    assert (found.start, found.end) == ("2031-01-02", "2031-01-03") and found.lines[0].date == "2030-12-30"


def test_some_rows_without_a_balance(read):
    # The bank prints the balance only on the last row of each day. A row that is not final has none.
    text = "Date,Text,Amount,Balance\n2031-01-02,a,10.00,\n2031-01-02,b,5.00,115.00\n2031-01-03,c,-1.00,\n"
    found = read(text)
    assert found.opening == 10000 and found.closing is None
    assert read(text + "2031-01-03,d,-4.00,110.00\n").closing == 11000


def test_pending_rows_can_be_ignored(read):
    assert read(ROWS + "2031-01-06,PENDING Shop,-3.00,\n", ignore=["^2031\\S+ pending"]).closing == 147950


@pytest.mark.parametrize(("row", "why"), [
    ("2031-01-09,Shop,-1,234.56,5.00", "more cells"), ("Total,,980.00,", "'Total' does not match the date"), ("2031-01-09,Shop", "amount is empty"),
    ("2031-01-09,Shop,EUR 5.00,", "not an amount in USD"), ("2031-02-30,Shop,5.00,", "does not match the date"),
])  # fmt: skip
def test_a_strange_row_stops_the_file_and_names_the_row(read, row, why):
    with pytest.raises(ReadError, match=f"Row 4 .*{why}.*ignore"):
        read(ROWS + row + "\n")


def test_the_row_number_counts_the_lines_of_the_file(read):
    with pytest.raises(ReadError, match="Row 7 "):
        read("Account 1\n\n" + ROWS.replace("Sample Salary", '"Sample\nSalary"') + "x,y,z,\n", skip_rows=1)


def test_a_row_in_another_currency_stops_the_file(read):
    text = "Date,Text,Amount,Currency\n2031-01-02,x,5.00,usd\n2031-01-03,y,1.00,EUR\n"
    columns = {"date": "Date", "text": "Text", "amount": "Amount", "currency": "Currency"}
    with pytest.raises(ReadError, match="Row 3 .*EUR.*USD"):
        read(text, columns=columns)
    assert len(read(text, columns=columns, ignore=["EUR"]).lines) == 1


@pytest.mark.parametrize("data", ["", "\n\n", "\ufeff", "   \n"])
def test_an_empty_file(read, data):
    with pytest.raises(ReadError, match="empty"):
        read(data)


def test_a_header_without_rows_and_a_header_with_other_names(read):
    with pytest.raises(ReadError, match="no lines"):
        read("Date,Text,Amount,Balance\n")
    with pytest.raises(ReadError, match="no column Amount.*layout is different"):
        read(ROWS.replace("Amount", "Sum"))
    with pytest.raises(ReadError, match='needs "date", "text"'):
        read(ROWS, columns={"date": "Date", "amount": "Amount"})


def test_month_names_of_another_language(read):
    names = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
    found = read(ROWS.replace("2031-01-02", "2 ene. 2031").replace("2031-01-05", "5 ENE 2031"), date_formats=["%d %b %Y"], month_names=names)
    assert (found.start, found.end) == ("2031-01-02", "2031-01-05")


# Finding the reader for a file


def write(home, text: str | bytes, name: str = "a.csv") -> Path:
    path = home.inbox / name
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    return path


def csv_spec(account: str = "everyday", **more: object) -> dict:
    return {"account": account, "type": "csv", "columns": COLUMNS, "date_formats": ["%Y-%m-%d"], "detect": ["Date,Text,Amount,Balance"], **more}


def test_find_reader(two):
    path = write(two, ROWS)
    assert find_reader(two, path) is None
    add_reader(two, "everyday", **csv_spec())
    assert find_reader(two, path)["id"] == "everyday" and find_reader(two, path, "card") is None
    assert find_reader(two, write(two, "Other;Header\n1;2\n", "b.csv")) is None


@pytest.mark.parametrize("encoding", ["utf-16", "cp1252"])
def test_find_reader_in_another_encoding(two, encoding):
    add_reader(two, "everyday", **csv_spec(detect=["Café"]))
    assert find_reader(two, write(two, ROWS.replace("Sample", "Café").encode(encoding)))["id"] == "everyday"


def test_find_reader_with_an_encoding_in_the_reader(two):
    add_reader(two, "a", **csv_spec())
    add_reader(two, "b", **csv_spec(detect=["日付"], encoding="shift_jis"))
    assert find_reader(two, write(two, "日付,摘要\n".encode("shift_jis")))["id"] == "b"


def test_a_file_that_fits_2_readers(two):
    path = write(two, ROWS)
    add_reader(two, "everyday", **csv_spec())
    # This reader fits the text, but the numbers do not agree with it. So it does not count.
    add_reader(two, "card", **csv_spec("card", amount_means="opposite"))
    assert find_reader(two, path)["id"] == "everyday"
    add_reader(two, "card", **csv_spec("card"))
    with pytest.raises(ReadError, match=r"More than one reader fits this file \(card, everyday\).*--account"):
        find_reader(two, path)
    assert find_reader(two, path, "card")["id"] == "card"


def test_one_detect_text_alone_is_a_text_and_not_letters(two):
    add_reader(two, "everyday", **csv_spec(detect="Date,Text"))
    assert find_reader(two, write(two, ROWS))["id"] == "everyday"
    assert find_reader(two, write(two, "Text,Date\n", "b.csv")) is None


@pytest.mark.parametrize("detect", [[], [""], [" "], None])
def test_a_reader_without_detect_texts_never_takes_a_file(two, detect):
    add_reader(two, "everyday", **csv_spec(detect=detect))
    assert find_reader(two, write(two, ROWS)) is None


@pytest.mark.parametrize("text", ["[]", "{}", '{"type": "csv"}', '{"account": "x"}', "{"])
def test_a_broken_reader_file_is_named(two, text):
    (two.readers / "mine.json").write_text(text)
    with pytest.raises(Exception, match=r"mine\.json") as found:
        load_readers(two)
    assert type(found.value).__name__ == "SidonError"


@pytest.mark.parametrize("changes", [
    {"type": "excel"}, {"columns": ["Date"]}, {"columns": None}, {"date_formats": None}, {"ignore": ["("]}, {"skip_rows": "two"}, {"types": ["x"], "columns": COLUMNS | {"type": "Text"}},
])  # fmt: skip
def test_a_wrong_part_in_a_reader_is_a_clear_problem(two, changes):
    add_reader(two, "everyday", **(csv_spec() | changes))
    with pytest.raises(ReadError, match="reader everyday|does not match|in the reader"):
        read_with(two, write(two, ROWS), load_readers(two)["everyday"])


# The draft of a reader


def draft(tmp_path, text: str, liability: bool = False) -> dict:
    path = tmp_path / "file.csv"
    path.write_text(text)
    return csv_reader.draft(path, liability)


def test_draft_reads_its_own_file(tmp_path, read):
    found = draft(tmp_path, ROWS.replace("Text", "Description"))
    assert found["columns"] == {"date": "Date", "text": "Description", "amount": "Amount", "balance": "Balance"}
    assert found["date_formats"] == ["%Y-%m-%d"] and found["decimal"] == "." and found["unsure"] == []
    assert read(ROWS.replace("Text", "Description"), **found).gap() == 0


def test_draft_finds_the_header_below_other_rows(tmp_path, read):
    text = "Example Harbor Bank;;;\nAccount;Everyday, main;;\n\nDate;Details;Debit;Credit;Balance\n05.01.2031;Shop;20,50;;79,50\n28.01.2031;Pay;;100,00;179,50\n"
    found = draft(tmp_path, text)
    assert found["skip_rows"] == 3 and found["decimal"] == "," and found["date_formats"] == ["%d.%m.%Y"] and not found["unsure"]
    assert found["columns"] == {"date": "Date", "text": "Details", "down": "Debit", "up": "Credit", "balance": "Balance"}
    assert read(text, "EUR", **found).opening == 10000


def test_draft_for_a_debt_turns_the_columns(tmp_path):
    columns = draft(tmp_path, "Date,Details,Debit,Credit\n2031-01-31,Shop,5.00,\n", liability=True)["columns"]
    assert columns["up"] == "Debit" and columns["down"] == "Credit"


def test_draft_with_names_in_another_language(tmp_path):
    found = draft(tmp_path, "Konto;Buchung;Vorgang;Betrag EUR\nA1;30.06.2031;Laden an der Ecke;-11,14\nA1;02.06.2031;Zinsen;200,00\n")
    assert found["columns"] == {"date": "Buchung", "text": "Vorgang", "amount": "Betrag EUR"} and found["date_formats"] == ["%d.%m.%Y"] and found["decimal"] == ","


def test_draft_asks_what_the_file_does_not_say(tmp_path):
    unsure = " ".join(draft(tmp_path, "Date,Description,Amount\n01/02/2031,Shop,5.00\n")["unsure"])
    assert "%d/%m/%Y and %m/%d/%Y" in unsure and "purchase" in unsure and "no balance column" in unsure
    unsure = " ".join(draft(tmp_path, "Date,Description,Amount,Type,Balance\n2031-01-02,Shop,5,Debit,10\n")["unsure"])
    assert "Debit" in unsure and '"up" or "down"' in unsure
    unsure = " ".join(draft(tmp_path, "Datum;Zweck;Betrag\n2031-01-02;Laden;5,00\n")["unsure"])
    assert "by what they hold" in unsure and "purchase" in unsure
    unsure = " ".join(draft(tmp_path, "Datum;Zweck;A;B\n2031-01-02;Laden;5,00;7,00\n")["unsure"])
    assert "Which column holds the amount?" in unsure
    unsure = " ".join(draft(tmp_path, "A;B\nx;5,00\ny;6,00\n")["unsure"])
    assert "Which column is the date?" in unsure and "Which column is the text?" in unsure


def test_draft_sees_that_a_file_has_no_header(tmp_path):
    found = draft(tmp_path, "2031-01-02,Shop,5.00\n2031-01-03,Shop,6.00\n")
    assert found["header"] is False and "no header row" in found["unsure"][0]


@pytest.mark.parametrize("text", ["", "Date,Description,Amount\n"])
def test_draft_of_an_empty_file(tmp_path, text):
    with pytest.raises(ReadError, match="empty|no lines"):
        draft(tmp_path, text)


LOAN = "Value date;Entry;Charged;Received;Left to pay\n01/06/2031;Interest;12,50;;4.012,50\n10/06/2031;Instalment;;300,00;3.712,50\n30/06/2031;Interest;11,60;;3.724,10\n"


def test_draft_finds_the_balance_by_adding(tmp_path, read):
    """No name in this file says "balance". The numbers do: each row adds its amount to the row before."""
    path = tmp_path / "loan.csv"
    path.write_text(LOAN)
    spec = csv_reader.draft(path, True)
    assert spec["columns"] == {"date": "Value date", "text": "Entry", "balance": "Left to pay", "up": "Charged", "down": "Received"}
    found = read(LOAN, **{k: v for k, v in spec.items() if k != "unsure"})
    assert (found.opening, found.closing, found.gap(), changes_of(found)) == (400000, 372410, 0, [1250, -30000, 1160])


@pytest.mark.parametrize("columns", [{"date": "Value date", "text": "Entry", "amount": "Left to pay"}, {"date": "Value date", "text": "Entry", "up": "Charged", "down": "Received"}])
def test_a_reader_that_overlooks_the_balance_is_refused(read, columns):
    with pytest.raises(ReadError, match='"Left to pay" is a balance.*Charged and Received'):
        read(LOAN, columns=columns, date_formats=["%d/%m/%Y"], decimal=",")


def turn(text: str) -> str:
    head, *rows = text.splitlines()
    return "\n".join([head, *reversed(rows)]) + "\n"


SIGNED = "Day,What,Moved,Then\n2031-06-01,Salary,100.00,300.00\n2031-06-02,Shop,-20.00,280.00\n2031-06-03,Shop,-30.00,250.00\n"
WORDED = "Day,What,Way,Moved,Then\n2031-06-01,Salary,Into,100.00,300.00\n2031-06-02,Shop,Out of,20.00,280.00\n2031-06-03,Shop,Out of,30.00,250.00\n"
MORE = "2031-06-04,Refund,Into,30.00,280.00\n2031-06-05,Shop,Out of,30.00,250.00\n"


@pytest.mark.parametrize("text", [SIGNED, turn(SIGNED), WORDED + MORE, turn(WORDED + MORE), SIGNED.replace(",-", ",").replace("Salary,100", "Salary,-100")])
def test_the_sums_show_the_signs(tmp_path, read, text):
    path = tmp_path / "sums.csv"
    path.write_text(text)
    spec = csv_reader.draft(path, False)
    assert (spec["columns"]["amount"], spec["columns"]["balance"]) == ("Moved", "Then")
    found = read(text, **{k: v for k, v in spec.items() if k != "unsure"})
    assert (found.opening, found.closing, sum(changes_of(found)), found.gap()) == (20000, 25000, 5000, 0)


def test_a_word_that_only_the_oldest_row_has(tmp_path):
    """Only "Into" says that the salary came in. No sum can prove it, so no reader is built without a person."""
    path = tmp_path / "way.csv"
    path.write_text(WORDED)
    assert [x for x in csv_reader.draft(path, False)["unsure"] if x.startswith(csv_reader.DOUBT) and "Way" in x]
    assert auto.build([path], "USD", "2031-12-31", False, False) is None


def test_a_debt_with_a_minus_and_unusual_names(tmp_path, read):
    text = "Day,What,Moved,Then\n2031-06-01,Shop,-10.00,-110.00\n2031-06-02,Shop,-20.00,-130.00\n2031-06-03,Payment,100.00,-30.00\n"
    path = tmp_path / "card.csv"
    path.write_text(text)
    spec = csv_reader.draft(path, True)
    found = read(text, **{k: v for k, v in spec.items() if k != "unsure"})
    assert (found.opening, found.closing, changes_of(found)) == (10000, 3000, [1000, 2000, -10000])


def test_a_column_that_counts_the_rows_is_no_balance(tmp_path):
    path = tmp_path / "count.csv"
    path.write_text("Number,Day,What,Moved\n1,2031-06-01,Shop,-1\n2,2031-06-02,Shop,-1\n3,2031-06-03,Shop,-1\n")
    assert "balance" not in csv_reader.draft(path, False)["columns"]


def test_hints_from_the_text(read):
    found = read(ROWS, hints={"salary": "transfer", "^demo": "fee"})
    assert [x.hint for x in found.lines] == ["transfer", "fee"]


def test_an_option_that_does_nothing_is_refused(two):
    path = two.inbox / "a.csv"
    path.write_text(ROWS)
    add_reader(two, "everyday", **{"account": "everyday", "type": "csv", "detect": ["Date,Text"], "columns": COLUMNS, "date_formats": ["%Y-%m-%d"], "sections": []})
    with pytest.raises(ReadError, match="an option that does nothing for the type csv: sections"):
        read_with(two, path, load_readers(two)["everyday"])


def test_installments_in_a_file_without_a_balance(tmp_path):
    text = "Date,Description,Amount\n2031-06-01,Example Phone,600.00\n2031-06-20,MONTHLY INSTALLMENT 1 OF 24,25.00\n"
    found = " ".join(draft(tmp_path, text, liability=True)["unsure"])
    assert "'MONTHLY INSTALLMENT 1 OF 24'" in found and '"ignore"' in found and "at the time of the download" in found
    assert "ignore" not in " ".join(draft(tmp_path, text)["unsure"])


def test_the_payments_of_a_card_show_the_signs(tmp_path):
    """No column has the balance, but a payment makes the debt smaller."""
    rows = "Date,Description,Amount\n2031-06-02,Example Foods,{a}20.00\n2031-06-03,ONLINE PAYMENT - THANK YOU,{b}50.00\n2031-06-04,Sample Studio,{a}7.00\n2031-06-05,Demo Books,{a}8.00\n"
    path = tmp_path / "card.csv"
    for a, b, means in (("", "-", "change"), ("-", "", "opposite")):
        path.write_text(rows.format(a=a, b=b), encoding="utf-8")
        spec = csv_reader.draft(path, True)
        assert spec["amount_means"] == means and not any("positive or a negative" in q for q in spec["unsure"])
        assert [x.change for x in csv_reader.read(path, spec, "USD").lines] == [2_000, -5_000, 700, 800]
        assert any("positive or a negative" in q for q in csv_reader.draft(path, False)["unsure"])  # On a bank account, it can be a payment to the user.
    path.write_text(rows.format(a="", b=""), encoding="utf-8")  # 1 sign for all, so nothing is certain.
    assert any("positive or a negative" in q for q in csv_reader.draft(path, True)["unsure"])


def test_the_words_of_a_card_show_the_direction(tmp_path):
    path = tmp_path / "card.csv"
    text = "Date,Description,Type,Amount (USD)\n2031-06-02,Example Foods,PURCHASE,20.00\n2031-06-03,Autopay,PAYMENT,50.00\n2031-06-04,Interest,INTEREST,1.25\n"
    path.write_text(text, encoding="utf-8")
    spec = csv_reader.draft(path, True)
    assert spec["columns"]["amount"] == "Amount (USD)" and spec["types"] == {"PURCHASE": "up", "PAYMENT": "down payment", "INTEREST": "up interest"}
    assert [(x.change, x.hint) for x in csv_reader.read(path, spec, "USD").lines] == [(2_000, ""), (-5_000, "payment"), (125, "interest")]
    path.write_text(text.replace("INTEREST", "ADJUSTMENT"), encoding="utf-8")  # This word can go both ways.
    spec = csv_reader.draft(path, True)
    assert "types" not in spec and any("ADJUSTMENT" in q for q in spec["unsure"])
