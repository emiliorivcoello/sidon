# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The printed summary of a statement finds a purchase and its refund that are both missing. Every name and number is invented."""

from __future__ import annotations

import pytest
from conftest import add_reader

from sidon import intake
from sidon.demo import pdf
from sidon.readers import auto, load_readers, read_with
from sidon.readers.base import Line, Statement
from sidon.readers.totals import missing_pair, printed_totals

LINES = (("06/03", "Payment thank you", "-50.00"), ("06/10", "Demo Foods", "40.00"), ("06/12", "Sample Bus", "80.00"))
#: A purchase and its refund in a form that the usual reader does not see. Each is 1,516.03.
PAIR = [[(50, "Adjustments")], [(50, "Example Airline 1,516.03 on June 8 and back 1,516.03 CR on June 8")]]


def row(label, amount):
    return [(50, label), (480, amount)]


def summary(*rows, opening="100.00", closing="170.00"):
    return [row("Previous balance", opening), *(row(*r) for r in rows), row("New balance", closing)]


def card(path, block, more=(), lines=LINES):
    pdf(path, [[(50, "Example Harbor Bank")], [(50, "Statement period 06/01/2031 to 06/30/2031")], *block, [(50, "Transactions")],
               *([(50, d), (120, t), (480, a)] for d, t, a in lines), *more])  # fmt: skip
    return path


@pytest.fixture
def look(two, tmp_path):
    """Read a file with a simple reader and check it. `block` is the summary."""

    def go(block, more=(), lines=LINES, account="card", **spec):
        path = card(tmp_path / "june.pdf", block, more, lines)
        add_reader(two, "demo", account=account, type="pdf-text", detect=["Example Harbor"], date_formats=["%m/%d"], period_formats=["%m/%d/%Y"],
                   period=r"(?P<start>\S+) to (?P<end>\S+/2031)", opening=r"(?:Previous|Beginning) balance (?P<amount>\$?\d\S*)", closing=r"(?:New|Ending) balance (?P<amount>\$?\d\S*)",
                   line=r"^(?P<date>\d\d/\d\d) (?P<text>.+?) (?P<amount>-?[\d,.]+)$", **spec)  # fmt: skip
        found = read_with(two, path, load_readers(two)["demo"])
        assert found.gap() == 0
        return printed_totals(path, found, "USD", account == "card"), intake.add_file(two, path)

    return go


FULL = (("Payments and credits", "-1,566.03"), ("Purchases", "1,636.03"))


def test_a_pair_is_missing(look):
    totals, result = look(summary(*FULL), PAIR)
    assert totals == (163_603, 156_603) and result["status"] == "problem"
    assert result["problem"] == ("Lines are missing. The summary of the statement prints $1,636.03 for purchases, fees and interest and $1,566.03 for payments and credits, "
                                 "but the lines add up to $120.00 and $50.00. $1,516.03 is missing on both sides, so the balances still agree.")  # fmt: skip


def test_the_reader_can_say_that_this_summary_counts_in_another_way(look):
    assert look(summary(*FULL), PAIR, totals=False)[1]["status"] == "added"


@pytest.mark.parametrize("block", [
    summary(("Payments", "-50.00"), ("Purchases", "+110.00"), ("Fees charged", "4.00"), ("Interest charged", "6.00")),
    summary(("Payments and credits", "50.00"), ("Purchases", "120.00"), ("Credit limit", "5,000.00")),
    [[(50, "Previous balance"), (200, "$100.00"), (330, "Credit limit"), (480, "$5,000.00")], [(50, "Payments"), (200, "-$50.00"), (330, "Available credit"), (480, "$4,830.00")],
     [(50, "Purchases"), (200, "$120.00"), (330, "Minimum payment due"), (480, "$25.00")], [(50, "New balance"), (200, "$170.00"), (330, "Payment due date"), (480, "07/25/2031")]],
    [[(50, "Previous balance"), (200, "Payments"), (330, "Purchases"), (480, "New balance")], [(50, "100.00"), (200, "-50.00"), (330, "120.00"), (480, "170.00")], *summary()],
    [*summary(), row("Total payments for this period", "50.00"), row("Total purchases", "120.00"), row("Total fees charged in 2031", "35.00")],
])  # fmt: skip
def test_a_summary_that_agrees(look, block):
    totals, result = look(block)
    assert totals == (12_000, 5_000) and result["status"] == "added"


@pytest.mark.parametrize("block", [
    summary(),
    summary(("Payments", "-50.00"), ("Purchases", "120.00"), ("Rewards", "3.00"), ("Plan amounts", "17.00"), ("Fees", "99.00")),  # It does not lead to the new balance.
    summary(("Payments and fees", "-1,566.03"), ("Other", "1,636.03")),  # The words do not say what it is.
])  # fmt: skip
def test_a_summary_that_proves_nothing_gives_no_alarm(look, block):
    totals, result = look(block, PAIR)
    assert totals is None and result["status"] == "added"


def test_a_refund_that_the_bank_takes_off_the_purchases(look):
    lines = (*LINES, ("06/20", "Demo Studio", "60.00"), ("06/22", "Demo Studio refund", "-60.00"))
    totals, result = look(summary(("Payments", "-50.00"), ("Purchases", "120.00")), lines=lines)
    assert totals == (12_000, 5_000) and result["status"] == "added"


def test_more_came_back_than_the_user_bought(look):
    lines = (("06/03", "Payment thank you", "-50.00"), ("06/22", "Demo Studio refund", "-20.00"))
    totals, result = look(summary(("Payments", "-50.00"), ("Purchases", "-20.00"), closing="30.00"), lines=lines)
    assert totals == (0, 7_000) and result["status"] == "added"


def test_a_bank_account(look):
    block = [row("Beginning balance", "100.00"), row("Deposits and additions", "570.00"), row("Interest paid", "2.00"), row("Checks paid", "-30.00"), row("Withdrawals and fees", "-442.00"), row("Ending balance", "200.00")]
    lines = (("06/03", "Example salary", "70.00"), ("06/09", "Interest", "2.00"), ("06/10", "Check 101", "-30.00"), ("06/15", "Monthly fee", "-2.00"))
    more = (("06/20", "Gift", "60.00"),)
    totals, result = look(block, lines=(*lines, *more), account="everyday")
    assert totals == (57_200, 47_200) and "$572.00 for money in and $472.00 for money out" in result["problem"] and "$440.00 is missing" in result["problem"]


@pytest.mark.parametrize(("block", "more", "works"), [(summary(*FULL), PAIR, False), (summary(("Payments", "-50.00"), ("Purchases", "120.00")), (), True), (summary(), (), True)])
def test_sidon_builds_no_reader_that_leaves_a_pair_out(tmp_path, block, more, works):
    path = card(tmp_path / "june.pdf", block, more)
    assert bool(auto.build([path], "USD", "2031-07-20", True, False)) is works


def test_a_csv_file_has_no_summary(tmp_path):
    sheet = Statement("2031-06-01", "2031-06-30", [Line("2031-06-10", "Demo Foods", 4_000)], 10_000, 14_000)
    assert missing_pair(tmp_path / "june.csv", sheet, "USD", True) == ""
