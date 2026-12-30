# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""1 purchase in 2 files has 1 text, so it has 1 category in both systems. Every name and number is invented."""

from __future__ import annotations

from conftest import approve, keep, systems

from sidon import guess, intake
from sidon.home import read_json, write_json
from sidon.twins import unite


def texts(result):
    return [sorted((x["date"], x["text"], x["category"]) for x in system["lines"].values()) for system in (result.tracker, result.books)]


def files(home, pdf, csv):
    """The CSV is longer, so 1 system takes its lines, and the other one takes the lines of the PDF."""
    keep(home, "card", "2031-05-01", "2031-06-20", 0, csv)
    keep(home, "card", "2031-06-01", "2031-06-30", sum(x[2] for x in csv if x[0] < "2031-06"), pdf)
    approve(home)
    guess.fill(home)
    return systems(home)


def test_a_cut_text_has_the_category_of_the_whole_one(two):
    result = files(two, [("2031-06-05", "EXAMPLE HOTEL SHELBY", 9_000)], [("2031-06-05", "EXAMPLE HOTSHELBY", 9_000)])
    ours, theirs = texts(result)
    assert ours == theirs == [("2031-06-05", "EXAMPLE HOTEL SHELBY", "Travel")] and result.compared["items"] == []


def test_a_rule_of_the_user_still_finds_its_text(two):
    two.save("rules", {"text": [{"match": "HOTSHELBY", "category": "Leisure"}], "lines": {}})
    ours, theirs = texts(files(two, [("2031-06-05", "EXAMPLE HOTEL SHELBY", 9_000)], [("2031-06-05", "EXAMPLE HOTSHELBY", 9_000)]))
    assert ours == theirs == [("2031-06-05", "EXAMPLE HOTSHELBY", "Leisure")]


def test_the_ids_stay(two):
    """A choice of the user for 1 line has its id. So the other text must not give the line another id."""
    two.save("rules", {"text": [], "lines": {}})
    pdf, csv = [("2031-06-05", "EXAMPLE HOTEL SHELBY", 9_000)] * 2, [("2031-06-05", "EXAMPLE HOTSHELBY", 9_000)] * 2
    files(two, pdf, csv)
    before = {x["id"] for s in intake.store(two).values() for x in s["lines"]}
    result = files(two, pdf, csv)
    assert set(result.tracker["lines"]) | set(result.books["lines"]) <= before


def test_which_lines_are_the_same():
    def sheet(*lines, start="2031-06-01", end="2031-06-30", account="card"):
        return {"account": account, "start": start, "end": end, "lines": [{"id": f"{account}{n}{t}", "date": d, "posted": d, "text": t, "change": c} for n, (d, t, c) in enumerate(lines)]}

    def after(a, b):
        return [[x["text"] for x in s["lines"]] for s in unite([a, b], {"text": []})]

    # The day of the purchase and the day of the posting: the texts start in the same way.
    assert after(sheet(("2031-06-05", "Example Foods Shelby", 500)), sheet(("2031-06-07", "EXAMPLE FOODS", 500))) == [["Example Foods Shelby"], ["Example Foods Shelby"]]
    assert after(sheet(("2031-06-05", "Sample Foods Shelby", 500)), sheet(("2031-06-07", "EXAMPLE FOODS", 500))) == [["Sample Foods Shelby"], ["EXAMPLE FOODS"]]
    # 2 purchases with 1 amount on 1 day: each one finds its own text.
    assert after(sheet(("2031-06-05", "Sample Shop 1", 500), ("2031-06-05", "Example Shop 1", 500)), sheet(("2031-06-05", "EXAMPLE SHOP", 500), ("2031-06-05", "SAMPLE SHOP", 500))) == [
        ["Sample Shop 1", "Example Shop 1"], ["Example Shop 1", "Sample Shop 1"]]  # fmt: skip
    # Nothing is certain here, so nothing changes. Other accounts and other days have no twins.
    assert after(sheet(("2031-06-05", "Sample Shop 1", 500)), sheet(("2031-06-05", "EXAMPLE", 500), ("2031-06-05", "ANOTHER", 500))) == [["Sample Shop 1"], ["EXAMPLE", "ANOTHER"]]
    assert after(sheet(("2031-06-05", "Sample Shop 1", 500)), sheet(("2031-06-05", "SAMPLE", 500), account="bank")) == [["Sample Shop 1"], ["SAMPLE"]]
    assert after(sheet(("2031-06-05", "Sample Shop 1", 500)), sheet(("2031-07-05", "SAMPLE", 500), start="2031-07-01", end="2031-07-31")) == [["Sample Shop 1"], ["SAMPLE"]]


def test_the_statements_on_the_disk_do_not_change(two):
    path = two.data / "statements.json"
    keep(two, "card", "2031-06-01", "2031-06-30", 0, [("2031-06-05", "EXAMPLE HOTEL SHELBY", 9_000)])
    keep(two, "card", "2031-06-01", "2031-06-30", 0, [("2031-06-05", "EXAMPLE HOTSHELBY", 9_000)])
    before = read_json(path)
    write_json(path, before)
    approve(two)
    systems(two)
    assert read_json(path) == before
