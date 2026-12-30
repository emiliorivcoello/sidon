# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""1 name for each shop on the dashboard. It changes no number. Every name and number is invented."""

from __future__ import annotations

import html
import re
from argparse import Namespace

import pytest
from conftest import approve, keep, systems
from openpyxl import load_workbook

from sidon import cli, dashboard, labels, split
from sidon.home import SidonError, read_json


@pytest.mark.parametrize(("text", "name"), [
    ("EXAMPLE FOODS #0042 SPRINGFIELD", "Example Foods"), ("POS PURCHASE 06/12 EXAMPLE FOODS 1234", "Example Foods"), ("EX *EXAMPLE FOODS", "Example Foods"),
    ("AMZ*X12Y3", "AMZ"), ("EXAMPLE.COM/BILL 800-555-0100", "Example"), ("www.example-shop.com", "example-shop"), ("DEMO STUDIO INC.", "Demo Studio"),
    ("THE HOUSE OF TEA", "The House of Tea"), ("DEMO-FABLE & CO.", "Demo-Fable"), ("Demo Tower A/C", "Demo Tower A/C"), ("DEMO SAMPLE - 5TH AVE", "Demo Sample - 5TH AVE"),
    ("Payment", "Payment"), ("Payment received", "Payment received"), ("PAYMENT - THANK YOU", "Payment - Thank YOU"), ("Check 1042", "Check 1042"), ("ATM WITHDRAWAL 0042", "ATM Withdrawal 0042"), ("*", "*"), ("\u30ab\u30d5\u30a7 \u30c7\u30e2", "\u30ab\u30d5\u30a7 \u30c7\u30e2"),
])  # fmt: skip
def test_the_name_of_a_shop(text, name):
    assert labels.names([text]) == {text: name}


def test_a_payment_service_in_front_of_many_shops():
    found = labels.names(["EXPAY *DEMO STUDIO", "EXPAY *SAMPLE BOOKS", "EXPAY *SPECIMEN CAFE", "EXPAY *Q81KD2"])
    assert list(found.values()) == ["Demo Studio", "Expay", "Sample Books", "Specimen Cafe"]


def test_the_spelling_with_small_letters_counts_for_all():
    assert set(labels.names(["DEMO MCFABLE 12", "DEMO MCFABLE 14", "Demo McFable 7"]).values()) == {"Demo McFable"}


def test_the_name_of_the_user_comes_first():
    chosen = [{"match": "exmpl", "name": "Example"}, {"match": "EXMPL FDS", "name": "Example Foods"}]
    assert labels.names(["EXMPL FDS 0042", "Exmpl Gas"], chosen) == {"EXMPL FDS 0042": "Example Foods", "Exmpl Gas": "Example"}


def test_shops_together():
    rows = [("Demo Marketplace SE", 1), ("Demo Marketplace Seller", 2), ("Example Foods", 3), ("EXAMPLE-FOODS", 4), ("Example Foods Shelby", 5), ("Demo", 6), ("Demo Cafe", 7)]
    assert {n: sorted(x) for n, x in labels.groups(rows)} == {"Demo": [6], "Demo Cafe": [7], "Example Foods": [3, 4, 5], "Demo Marketplace Seller": [1, 2]}


@pytest.fixture
def user(two):
    two.save("rules", {"text": [{"match": m, "category": "Groceries"} for m in ("example foods", "exmpl", "corner")], "lines": {}})
    keep(two, "card", "2031-06-01", "2031-06-30", 0, [("2031-06-02", "EXAMPLE FOODS #0042 SPRINGFIELD", 4_000), ("2031-06-09", "Example Foods 1187 Shelby", 6_000), ("2031-06-11", "EXMPL FDS", 1_000), ("2031-06-12", "Corner Shop & Sons", 500)])
    approve(two)
    systems(two)
    return two


def spending(home):
    found = dashboard._spending(dashboard.Page(home), "2031-06")
    return html.unescape(" ".join(re.sub(r"<[^>]+>", " ", found).split()))


def test_the_spending_shows_each_shop_1_time(user):
    said = spending(user)
    assert "Example Foods 2 times \u203a $100.00 2 Jun 2031 EXAMPLE FOODS #0042 SPRINGFIELD $40.00 9 Jun 2031 Example Foods 1187 Shelby $60.00" in said
    assert "Exmpl FDS 11 Jun 2031 $10.00" in said and "Corner Shop & Sons 12 Jun 2031 $5.00" in said


def test_a_name_changes_no_number(user, capsys):
    before = {f: read_json(user.data / f"{f}.json") for f in ("tracker", "books")}
    cli.cmd_name(user, Namespace(text="exmpl fds", name="Example Foods", off=False))
    systems(user)
    assert {f: read_json(user.data / f"{f}.json") for f in ("tracker", "books")} == before and "Example Foods 3 times \u203a $110.00" in spending(user)
    cli.cmd_name(user, Namespace(text=None, name=None, off=False))
    assert '"exmpl fds": "Example Foods"' in capsys.readouterr().out
    cli.cmd_name(user, Namespace(text="EXMPL FDS", name=None, off=True))
    assert "Exmpl FDS 11 Jun" in spending(user)
    for args in ({"text": "EXMPL FDS", "off": True}, {"text": "EXMPL", "off": False}):
        with pytest.raises(SidonError):
            cli.cmd_name(user, Namespace(**{"name": None} | args))
    with pytest.raises(SidonError, match="3 letters"):
        labels.save(user, "E", "Example")


def test_the_parts_of_a_line_and_the_workbook(user):
    key = next(i for i, x in read_json(user.data / "tracker.json")["lines"].items() if x["text"].startswith("Corner"))
    split.save(user, key, [{"category": "Groceries", "amount": "2.00"}, {"category": "Family", "amount": "rest", "note": "Gift"}])
    cli.cmd_refresh(user, Namespace(command="refresh"))
    assert "Corner Shop & Sons: Gift 12 Jun 2031 $3.00" in spending(user)
    rows = {r[2].value: r[3].value for r in load_workbook(user.workbook)["Transactions"].iter_rows()}
    assert rows["Text"] == "Shop" and rows["EXAMPLE FOODS #0042 SPRINGFIELD"] == "Example Foods" and rows["Corner Shop & Sons: Gift"] == "Corner Shop & Sons: Gift"
