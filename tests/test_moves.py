# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""New money is not growth: a reader must find what went into an investment, also if the statement prints no list. All invented."""

from __future__ import annotations

import pytest
from conftest import approve, systems
from test_readers_forms import BROKER, PLAN, make

from sidon import cli, dashboard, intake, setup_flow, sorting, year
from sidon.home import read_json, write_json
from sidon.readers import auto, moves, pdf_reader

FUND = """
Example Fund House Statement Period: {start} - {end}
Summary This period Year to date
Beginning value ${a} $900.00
Contributions {into} 700.00
Withdrawals {out} 0.00
Dividends 3.00 6.00
Change in value 12.00 50.00
Ending value ${b} ${b}
Total contributions since 2020 $9,000.00
"""
APRIL = FUND.format(start="04/01/2031", end="04/30/2031", a="1,000.00", into="500.00", out="40.00", b="1,475.00")
MAY = FUND.format(start="05/01/2031", end="05/31/2031", a="1,475.00", into="0.00", out="90.00", b="1,400.00")
QUIET = FUND.format(start="04/01/2031", end="04/30/2031", a="1,000.00", into="0.00", out="0.00", b="1,015.00")
TITLE = "Example Fund House Statement Period: 04/01/2031 - 04/30/2031\n"
VALUES = TITLE + "Beginning value $1,000.00\nEnding value $1,475.00\n"


def build(tmp_path, *files):
    paths = [make(tmp_path / f"{n}.pdf", *([f] if isinstance(f, str) else f)) for n, f in enumerate(files)]
    spec = auto.build(paths, "USD", "2031-07-20", False, True)
    return spec, [[(x.date, x.text, x.change, x.hint) for x in pdf_reader.read(p, spec, "USD").lines] for p in paths] if spec else []


@pytest.mark.parametrize("files, lines", [
    ([PLAN], [[("2031-06-30", "Payroll Contributions", 100_000, "transfer")]]),
    ([BROKER], [[("2031-04-02", "Web Deposit", 23_000, "transfer")]]),
    ([APRIL], [[("2031-04-30", "Contributions", 50_000, "transfer"), ("2031-04-30", "Withdrawals", -4_000, "transfer")]]),
    ([QUIET, MAY], [[], [("2031-05-31", "Withdrawals", -9_000, "transfer")]]),
    ([VALUES + "Your deposits this year $700.00"], [[]]),
    ([VALUES + "04/09/2031 Deposit 500.00\n04/20/2031 Withdrawal 40.00"], [[("2031-04-09", "Deposit", 50_000, "transfer"), ("2031-04-20", "Withdrawal", -4_000, "transfer")]]),
])  # fmt: skip
def test_the_reader_finds_the_new_money(tmp_path, files, lines):
    """The summary proves the rows: the value at the start and each row lead to the value at the end. A sum of a year does not count."""
    assert build(tmp_path, *files)[1] == lines


@pytest.mark.parametrize("more", ["Deposits $500.00", "Deposits $500.00\nDeposits of the company $20.00", "Web Deposit 04/02/2031 $230.00\nDeposits $500.00"])
def test_no_reader_if_nothing_proves_the_new_money(tmp_path, more):
    """Then the assistant looks at the file. A reader that is silent about the 500.00 calls it growth."""
    assert build(tmp_path, VALUES + more)[0] is None


@pytest.fixture
def fund(home):
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "investment", [{"name": "Example Fund House", "institution": "Example Fund House"}])
    return home


def test_a_later_month_uses_the_same_reader(fund):
    make(fund.inbox / "a.pdf", QUIET)
    assert [r["next"] for r in sorting.sort(fund)] == ["read"]
    make(fund.inbox / "b.pdf", MAY.replace("$1,475.00 $900", "$1,015.00 $900").replace("1,400.00", "940.00"))
    assert [r["status"] for r in intake.read_inbox(fund)] == ["added", "added"]
    approve(fund)
    got = systems(fund)
    assert got.tracker["portfolio"]["2031-05"]["example-fund-house"] == {"value": 94_000, "put_in": 91_000, "growth": 3_000}
    assert got.compared["items"] == []


def plain_reader(home, text):
    """A reader that somebody wrote for the 2 values only."""
    path = make(home.inbox / "a.pdf", text)
    spec = {"account": "example-fund-house", "type": "pdf-text", "detect": ["Example Fund House"], "date_formats": ["%m/%d/%Y"], "period": r"Period: (?P<start>\S+) - (?P<end>\S+)",
            "opening": r"Beginning value (?P<amount>\S+)", "closing": r"Ending value (?P<amount>\S+)"}  # fmt: skip
    write_json(home.readers / "example-fund-house.json", spec)
    return path


def test_sidon_refuses_a_reader_that_misses_proven_deposits(fund):
    path = plain_reader(fund, APRIL)
    done = intake.add_file(fund, path)
    assert done["status"] == "problem" and "+$500.00" in done["problem"] and "\u2212$40.00" in done["problem"]
    plain_reader(fund, QUIET)
    assert intake.add_file(fund, path)["status"] == "added"


def test_no_growth_if_a_deposit_is_not_clear(fund):
    """The page must not say that 475.00 is growth, because the statement talks about deposits."""
    done = intake.add_file(fund, plain_reader(fund, VALUES + "Deposits $500.00"))
    assert done["status"] == "added" and "'Deposits' with +$500.00" in done["look"]
    approve(fund)
    got = systems(fund)
    assert got.tracker["portfolio"]["2031-04"]["example-fund-house"] == {"value": 147_500, "put_in": None, "growth": None} and got.compared["items"] == []
    page = dashboard.render(fund)
    assert "Sidon does not count it yet" in page and "You type this value" not in page and "Your investments grew" not in page
    assert "Sidon does not count yet" in year._portfolio(dashboard.Page(fund), "2031")
    assert [m["type"] for m in intake.coverage(fund) if m["type"] == "moves"] == ["moves"]


def test_an_old_statement_gets_the_check_too(fund):
    intake.add_file(fund, plain_reader(fund, VALUES + "Deposits $500.00"))
    file = fund.data / "statements.json"
    [(key, record)] = read_json(file).items()
    write_json(file, {key: {k: v for k, v in record.items() if k != "moves"}})
    approve(fund)
    assert cli.main(["refresh"]) == 0
    assert "Deposits" in read_json(file)[key]["moves"]


def test_a_month_inside_a_long_statement_says_so(fund):
    make(fund.inbox / "a.pdf", FUND.format(start="04/01/2031", end="06/30/2031", a="0.00", into="500.00", out="40.00", b="475.00"))
    sorting.sort(fund)
    assert [r["status"] for r in intake.read_inbox(fund)] == ["added"]
    approve(fund)
    systems(fund)
    page = dashboard.Page(fund)
    assert "prints no value for 30 Apr 2031" in page.no_value("2031-04")[0] and page.no_value("2031-06") == []


def test_growth_from_almost_nothing_has_no_percent(fund):
    make(fund.inbox / "a.pdf", TITLE + "Beginning value $1.00\nEnding value $1,475.00")
    sorting.sort(fund)
    intake.read_inbox(fund)
    approve(fund)
    systems(fund)
    page = dashboard.Page(fund)
    assert page.portfolio("2031-04")["growth_percent"] > 1_000 and "In percent" not in dashboard._portfolio(page, "2031-04")


@pytest.mark.parametrize("label, way", [("Employer contributions", 1), ("Transfers out", -1), ("Net deposits and withdrawals", 2), ("Change in value", 0), ("Dividends", 0), ("Additions", 1)])
def test_what_a_row_says(label, way):
    assert moves.way(label) == way
