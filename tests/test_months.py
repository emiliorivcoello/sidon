# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Months are text, and they sort as text."""

from __future__ import annotations

import pytest

from sidon import months
from sidon.home import SidonError


@pytest.mark.parametrize(("month", "last"), [("2031-01", "31"), ("2031-02", "28"), ("2032-02", "29"), ("2100-02", "28"), ("2000-02", "29"), ("2031-04", "30"), ("2031-12", "31")])
def test_last_day(month, last):
    assert months.last_day(month) == f"{month}-{last}"


def test_shift_goes_over_the_end_of_a_year():
    assert months.shift("2030-12", 1) == "2031-01" and months.shift("2031-01", -1) == "2030-12"
    assert months.shift("2031-05", -17) == "2029-12" and months.shift("2031-05", 24) == "2033-05" and months.shift("2031-05", 0) == "2031-05"


def test_between():
    assert months.between("2030-11", "2031-02") == ["2030-11", "2030-12", "2031-01", "2031-02"]
    assert months.between("2031-02", "2031-02") == ["2031-02"] and months.between("2031-03", "2031-02") == []


def test_days():
    assert months.day_shift("2032-02-28", 1) == "2032-02-29" and months.day_shift("2031-02-28", 1) == "2031-03-01"
    assert months.day_shift("2031-01-01", -1) == "2030-12-31"
    assert months.days_apart("2030-12-31", "2031-01-02") == 2 == months.days_apart("2031-01-02", "2030-12-31")
    assert months.of("2031-02-28") == "2031-02"


def test_names():
    assert months.name("2031-02") == "February 2031" and months.name("2031-02", short=True) == "Feb 2031"
    assert months.day_name("2031-02-05") == "5 Feb 2031"


@pytest.mark.parametrize("text", ["2031-13", "2031-00", "2031-1", "31-01", "2031/01", "2031-01-05", "", "January", "2031-01\n", "0000-01"])
def test_a_wrong_month_is_an_error_that_shows_the_form(text):
    with pytest.raises(SidonError, match="YYYY-MM") as found:
        months.check(text)
    assert isinstance(found.value, ValueError)


def test_a_correct_month_comes_back():
    assert months.check("2031-12") == "2031-12"
