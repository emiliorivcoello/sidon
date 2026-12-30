# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Amounts: Sidon reads them with certainty, or it refuses them."""

from __future__ import annotations

import pytest

from sidon import money
from sidon.money import NotMoney, parse, show


@pytest.mark.parametrize(("text", "currency", "units"), [
    ("1,234.56", "USD", 123456), ("1.234,56", "EUR", 123456), ("1234.56", "USD", 123456), ("0,5", "EUR", 50),
    ("1.234.567,89", "EUR", 123456789), ("1,234,567.89", "USD", 123456789), ("1,234,567", "USD", 123456700),
    (".50", "USD", 50), ("5.", "USD", 500), ("12.345", "USD", 1234500), ("0.500", "USD", 50), ("12.3400", "USD", 1234), ("0", "USD", 0),
    ("1,234", "JPY", 1234), ("1.234", "JPY", 1234), ("1234.00", "JPY", 1234), ("-500", "KRW", -500),
    ("1,234.500", "KWD", 1234500), ("1.23", "KWD", 1230), ("1234.567", "KWD", 1234567), ("0.500", "KWD", 500),
    ("1,23,456.78", "INR", 12345678), ("12,34,567", "INR", 123456700),
])  # fmt: skip
def test_marks_and_decimals(text, currency, units):
    assert parse(text, currency) == units


@pytest.mark.parametrize("text", ["1 234,56", "1\u00a0234,56", "1\u202f234,56", "1\u2009234,56", "1'234,56", "1\u2019234,56", "  1234,56 "])
def test_spaces_and_apostrophes_as_thousands_separator(text):
    assert parse(text, "EUR") == 123456


@pytest.mark.parametrize("text", [
    "-100.00", "100.00-", "- 100.00", "(100.00)", "($100.00)", "$(100.00)", "\u2212100.00", "\u2013100.00", "-$100.00",
    "$-100.00", "USD -100.00", "\u200e-100.00", "\uff0d100.00",
])  # fmt: skip
def test_every_way_to_print_a_minus(text):
    assert parse(text, "USD") == -10000


@pytest.mark.parametrize(("text", "currency", "units"), [
    ("$1,234.50", "USD", 123450), ("€ 5,00", "EUR", 500), ("5,00 €", "EUR", 500), ("5.00 GBP", "GBP", 500), ("Rs.100", "INR", 10000),
    ("R$ 10,50", "BRL", 1050), ("12,00 zł", "PLN", 1200), ("100 kr", "SEK", 10000), ("S/.100", "PEN", 10000), ("CHF 1'200.50", "CHF", 120050),
    ("\uffe5\uff11\uff0c\uff12\uff13\uff14", "JPY", 1234), ("1,234円", "JPY", 1234), ("\u0663\u0664\u066b\u0665\u0660", "EGP", 3450),
])  # fmt: skip
def test_signs_and_digits_of_other_countries(text, currency, units):
    assert parse(text, currency) == units


@pytest.mark.parametrize("text", [
    "", "  ", "-", "abc", "n/a", "2031-01-05", "05/01/2031", "5 Jan", "Room 5", "1e5", "3.5%", "12 34", "1,234,56", "12,34", "1.2.3",
    "--5", "(-5)", "-5-", "+-5", "(5", "5)", "5.00 6.00", "100\u00b9", "\u00bd", "001,234.00", "1.234.56", "1 234,567.00", "9" * 16,
])  # fmt: skip
def test_text_that_is_not_one_clear_amount_is_refused(text):
    with pytest.raises(NotMoney):
        parse(text, "USD", ".")


@pytest.mark.parametrize(("text", "currency"), [("1.234", "KWD"), ("1,234", "KWD"), ("-12.345", "BHD")])
def test_an_amount_with_2_meanings_is_refused_and_the_text_says_what_to_write(text, currency):
    with pytest.raises(NotMoney, match="2 ways.*decimal"):
        parse(text, currency)
    digits = text.strip("-").replace(",", ".")
    assert parse(digits + "0", currency) == int(digits.replace(".", ""))
    assert parse(text, currency, "." if "." in text else ",") in (1234, -12345)


@pytest.mark.parametrize(("text", "currency", "decimal"), [
    ("1.234", "USD", "."), ("1234.5", "JPY", None), ("1.2345", "KWD", None), ("1,234.56", "EUR", ","), ("1.234,56", "USD", "."),
])  # fmt: skip
def test_wrong_decimals_are_refused_and_never_rounded(text, currency, decimal):
    with pytest.raises(NotMoney):
        parse(text, currency, decimal)


def test_the_decimal_mark_of_a_reader_must_be_a_mark():
    with pytest.raises(NotMoney, match='must be "."'):
        parse("5.00", "USD", "comma")


@pytest.mark.parametrize(("text", "currency"), [("€5.00", "USD"), ("EUR 5.00", "USD"), ("5.00 CAD", "USD"), ("$5.00", "EUR"), ("£5", "JPY"), ("CA$5.00", "USD")])
def test_an_amount_in_another_currency_is_refused(text, currency):
    with pytest.raises(NotMoney, match=f"not an amount in {currency}"):
        parse(text, currency)


@pytest.mark.parametrize("text", ["100.00CR", "100.00 CR", "CR 100.00", "$100.00 Cr.", "100.00 C", "100.00 H", "-100.00 CR"])
def test_a_credit_mark_needs_its_meaning(text):
    with pytest.raises(NotMoney, match="cr_means"):
        parse(text, "USD")
    assert parse(text, "USD", cr_means="plus") == 10000
    assert parse(text, "USD", cr_means="minus") == -10000


@pytest.mark.parametrize("text", ["100.00DR", "100.00 dr", "100.00 D", "100.00 S", "100.00 DB"])
def test_a_debit_mark_is_the_opposite(text):
    assert parse(text, "USD", cr_means="plus") == -10000
    assert parse(text, "USD", cr_means="minus") == 10000


def test_2_marks_are_refused():
    with pytest.raises(NotMoney, match="2 marks"):
        parse("CR 5.00 DR", "USD", cr_means="plus")


def test_numbers_from_json():
    assert parse(12, "USD") == 1200 and parse(12.5, "USD") == 1250 and parse(-0.1, "USD") == -10
    assert parse(0.1 + 0.2, "USD") == 30 and parse(1200, "JPY") == 1200 and parse(1.234, "KWD") == 1234


@pytest.mark.parametrize("value", [True, None, [], {}, float("nan"), float("inf"), 1e30, 1.234, "1.234\n5"])
def test_a_wrong_value_is_a_clear_error_and_not_a_crash(value):
    with pytest.raises(NotMoney):
        parse(value, "USD")


def test_each_error_names_the_text():
    for text in ("abc", "1,23,45", "5 EUR", "1e5"):
        with pytest.raises(NotMoney) as found:
            parse(text, "USD")
        assert repr(text) in str(found.value) and str(found.value).endswith(".")


@pytest.mark.parametrize("currency", ["USD", "EUR", "JPY", "KWD", "CHF", "MXN", "CAD", "AUD", "BRL", "INR", "KRW", "GBP"])
@pytest.mark.parametrize("units", [0, 7, -7, 99999, -1234567, 100000000])
def test_what_sidon_shows_it_can_read_again(currency, units):
    assert parse(show(units, currency), currency, ".") == units


def test_show():
    assert show(123456, "USD") == "$1,234.56" and show(-5, "USD") == "\u2212$0.05"
    assert show(1234, "JPY") == "¥1,234" and show(1234567, "KWD") == "KWD 1,234.567"
    assert show(500, "USD", sign=True) == "+$5.00" and show(0, "USD", sign=True) == "$0.00"


def test_the_lists_of_currencies_fit_together():
    known = money.CODES
    assert money.NO_DECIMALS | money.THREE_DECIMALS | set(money.SYMBOLS) <= known
    assert {code for codes in money.SIGNS.values() for code in codes.split()} <= known
    assert "YEN" not in known and "RMB" not in known
