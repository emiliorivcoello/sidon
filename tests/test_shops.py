# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""1 question for each shop: the part of a text that stays the same, and what the user said before."""

from __future__ import annotations

import json

import pytest
from conftest import approve, keep, systems

from sidon import cli, guess
from sidon.shops import names


@pytest.mark.parametrize("text, name", [
    ("EXAMPLE FOODS #1234 SPRINGFIELD", "EXAMPLE FOODS"), ("Purchase 06/12 Example Foods #1234", "Example Foods"), ("POS DEBIT 12 JUN Demo Pharmacy 0042", "Demo Pharmacy"),
    ("Checkcard 0612 Sample Garden Ref 88121", "Sample Garden"), ("Direct debit: SAMPLE POWER 8812031", "SAMPLE POWER"), ("7-Eleventh 34211", "7-Eleventh"), ("F34211 Demo Fuel", "Demo Fuel"),
    ("Demo*Noodles 4411", "Demo*Noodles"), ("Exampleton1234", "Exampleton"), ("DEMO.EXAMPLE/BILL 2X4AB9", "DEMO.EXAMPLE/BILL"), ("Online payment to Demo Fund 1234", "Demo Fund"),
    ("Online transfer to Demo Fund REF 991", "Online transfer to Demo Fund"), ("Card Kingdom 12", "Card Kingdom"), ("\u898b\u672c\u5e97 12", "\u898b\u672c\u5e97"), ("Sample Mart Aug 14", "Sample Mart"),
    ("AplPay 7 EXAMPLE HARBOR", "7 EXAMPLE HARBOR"), ("AplPay 12 HARBOR DELI", "12 HARBOR DELI"), ("7 HARBOR EXAMPLE", "7 HARBOR EXAMPLE"), ("Purchase 12 HARBOR EXAMPLE", "HARBOR EXAMPLE"), ("4417 HARBOR EXAMPLE", "HARBOR EXAMPLE"),
    ("EXAMPLE CAFE SPRINGFIELD", "EXAMPLE CAFE SPRINGFIELD"), ("AplPay EXAMPLE CAFE SPRINGFIELD", "EXAMPLE CAFE SPRINGFIELD"), ("Demopay 4417", "Demopay"),
    ("Pl*Exampleproperty Web Pmts 9Xr449 Web ID: 1", "Pl*Exampleproperty Web Pmts"), ("Pl*Exampleproperty Web Pmts Qfdx99 Web ID: 1", "Pl*Exampleproperty Web Pmts"), ("Pl*Exampleproperty Web Pmts X4rt9q Web ID: 1", "Pl*Exampleproperty Web Pmts"),
    ("Studio54 Example", "Studio54 Example"), ("Sample B2B Tools", "Sample B2B Tools"),
    ("EXAMPLE TRIP HTTPS://HELP.EXAMPLE.CO", "EXAMPLE TRIP"), ("EXAMPLE TRIP HTTPS://HELP.EXAMPLE.COCA", "EXAMPLE TRIP"), ("AplPay Example Trip help.example.com CA", "Example Trip"), ("Example.com order", "Example.com order"),
])  # fmt: skip
def test_the_name_of_the_shop(text, name):
    assert names([text]) == {text: name}


@pytest.mark.parametrize("text", ["TRANSFER 8812", "TRANSFER TO 1234", "Farmers Market 22", "Annual fee", "Payment", "Mobile payment", "Interest charge on purchases", "Store 12 the city", "1234", "Pay 0612", ""])
def test_a_text_without_the_name_of_a_shop_stays_whole(text):
    """A rule such as "transfer to" or "farmers market" fits lines that have nothing to do with each other."""
    assert names([text]) == {text: text}


def test_the_lines_of_the_user_show_what_a_place_is():
    ends = ["Demo Noodle Bar", "Specimen Taxi", "Placeholder Books"]
    found = names([*(f"{e} SPRINGFIELD" for e in ends), *(f"{e} NORTH HAVEN" for e in ends), "Sample Studio SPRINGFIELD", "Sample Studio NORTH HAVEN", "Example Foods SPRINGFIELD"])
    assert found["Sample Studio SPRINGFIELD"] == found["Sample Studio NORTH HAVEN"] == "Sample Studio"
    assert found["Example Foods SPRINGFIELD"] == "Example Foods SPRINGFIELD"  # There is only 1, so nothing is certain.
    # A word after the number of a store is a place too. "Books" is the end of many shops, but it says what they sell.
    found = names(["Demo Noodle Bar 12 OGDEN", "Specimen Taxi 14 OGDEN", "Sample Studio OGDEN", "Sample Studio 7", "Amber Books", "Cedar Books", "Orchid Books", "Amber Garden", "Cedar Garden", "Orchid Garden"])
    assert found["Sample Studio OGDEN"] == found["Sample Studio 7"] == "Sample Studio" and found["Amber Books"] == "Amber Books" and found["Orchid Garden"] == "Orchid Garden"
    # The short name of a state is a place too, if 3 shops have it.
    found = names([*(f"{e} NY" for e in ends), "Sample Studio NY", "Sample Studio"])
    assert found["Sample Studio NY"] == "Sample Studio"
    # 2 shops are not enough to know that a word is a place.
    alone = ["Demo Studio North", "Demo Studio South", "Sample Books North", "Sample Books South"]
    assert names(alone) == {t: t for t in alone}


def test_every_name_is_a_part_of_its_text():
    texts = ["A 1", "POS 1 POS 2", "Purchase", "Purchase of", "*** 12", "Refund Refund 12 Example", "X\u00e9xample  Foods 12", "- - 12 -", "Ref 12 Ref 13 Demo Ref 14", "12 Jun 13 Jul"]
    assert all(name and name in text for text, name in names(texts).items())


@pytest.fixture
def lines(two):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 100_000, [
        ("2031-06-02", "Sample Studio #11 Springfield", -4_000), ("2031-06-03", "SAMPLE STUDIO #12 Shelby", -500), ("2031-06-04", "Sample Studio Express 7", -200),
        ("2031-06-05", "Unknown Place 1", -700), ("2031-06-09", "Unknown Place 2", -800), ("2031-06-10", "Unknown Place 3", 100), ("2031-06-11", "Specimen Taxi 1", -900), ("2031-06-12", "Specimen Taxi 2", -900)])  # fmt: skip
    approve(two)
    guess.fill(two)
    systems(two)
    return two


def run(capsys, *args):
    code = cli.main(list(args))
    done = capsys.readouterr()
    return done.out if code == 0 else done.err


def test_1_question_for_each_shop(lines, capsys):
    found = json.loads(run(capsys, "review"))
    assert [(g["text"], g["times"], g["sum"]) for g in found["not_clear"]] == [("Sample Studio", 2, "\u2212$45.00"), ("Unknown Place", 3, "\u2212$14.00"), ("Sample Studio Express", 1, "\u2212$2.00")]
    assert found["not_clear"][0]["texts"] == ["Sample Studio #11 Springfield", "SAMPLE STUDIO #12 Shelby"]
    # The rule would also change a line of another shop, so the assistant looks at it first.
    assert found["not_clear"][0]["also_fits"] == ["Sample Studio Express"] and "also_fits" not in found["not_clear"][1]
    assert [(g["text"], g["times"]) for g in found["guessed"]] == [("Specimen Taxi", 2)]
    assert run(capsys, "review", "--lines").count("Unknown Place 2") == 2
    # The rule is the text of the group, and it fits every line of the shop.
    assert "It fits 3 lines: Sample Studio, Sample Studio Express." in run(capsys, "rule", "Sample Studio", "Leisure")
    assert "It fits" not in run(capsys, "rule", "Unknown Place", "Shopping")
    done = systems(lines)
    assert done.compared["open"] == [] and json.loads(run(capsys, "review"))["not_clear"] == []


def test_what_the_user_said_before_about_a_shop(lines, capsys):
    run(capsys, "rule", "Sample Studio #11", "Leisure")
    first = json.loads(run(capsys, "review", "--lines"))["not_clear"][1]["lines"]
    assert [x.split(" ", 2)[2] for x in first] == ["\u2212$7.00 Unknown Place 1", "\u2212$8.00 Unknown Place 2", "$1.00 Unknown Place 3"]
    run(capsys, "rule", "--line", first[0].split()[0], "Travel")
    systems(lines)
    found = {g["text"]: g for g in json.loads(run(capsys, "review"))["not_clear"]}
    assert (found["SAMPLE STUDIO"]["suggest"], found["SAMPLE STUDIO"]["because_of"]) == ("Leisure", "Sample Studio #11 Springfield")
    assert (found["Unknown Place"]["suggest"], found["Unknown Place"]["because_of"]) == ("Travel", "Unknown Place 1")
    assert "suggest" not in found["Sample Studio Express"]
    # 2 different answers for 1 shop are no suggestion.
    run(capsys, "rule", "Sample Studio #11", "Leisure")
    keep(lines, "everyday", "2031-07-01", "2031-07-15", 91_600, [("2031-07-02", "Unknown Place 4", -300), ("2031-07-03", "Unknown Place 5", -300)])
    systems(lines)
    second = next(g for g in json.loads(run(capsys, "review", "--lines"))["not_clear"] if g["text"] == "Unknown Place")["lines"]
    run(capsys, "rule", "--line", next(x for x in second if "Place 4" in x).split()[0], "Health")
    systems(lines)
    assert "suggest" not in next(g for g in json.loads(run(capsys, "review"))["not_clear"] if g["text"] == "Unknown Place")


def test_a_longer_rule_keeps_its_line(lines, capsys):
    run(capsys, "rule", "Sample Studio Express", "Transport")
    systems(lines)
    assert "also_fits" not in json.loads(run(capsys, "review"))["not_clear"][0]


def test_a_long_list_is_short(two, capsys):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 100_000, [("2031-06-02", f"Unknown Place {n}", -100) for n in range(1, 41)])
    approve(two)
    systems(two)
    [group] = json.loads(run(capsys, "review"))["not_clear"]
    assert group["times"] == 40 and len(group["texts"]) == 7 and group["texts"][-1] == "and 34 more"


def test_a_code_that_changes_each_time_is_no_name():
    texts = ["Example Labs Ab-Txgekdn", "Example Labs Ab-Qrvwoxz", "Example Labs Ab-Hhplmzi", "Sample Studio Garden", "Sample Studio Window", "Sample Studio Orange"]
    found = names(texts)
    assert {found[t] for t in texts[:3]} == {"Example Labs"} and [found[t] for t in texts[3:]] == texts[3:]
    assert names(texts[:2]) == {t: t for t in texts[:2]}  # 2 times can be 2 names.


def test_words_that_the_card_adds_to_each_shop():
    """6 shops end with the same words, so these words are not a name. "Car wash" says what a shop sells."""
    shops = ["Example Foods", "Sample Lantern", "Harbor Diner", "Demo Fable", "Orchid House", "Amber Lane"]
    texts = [f"{s} paid with my phone" for s in shops]
    assert list(names(texts).values()) == shops
    assert names(texts[:5]) == {t: t for t in texts[:5]}
    washes = [f"{s} car wash" for s in shops]
    assert names(washes) == {t: t for t in washes}


def test_a_name_that_the_bank_prints_2_times():
    assert names(["HARBOR DINER HARBOR DINER SHELBY EX", "Example Example Foods", "New New Garden Demo"]) == {
        "HARBOR DINER HARBOR DINER SHELBY EX": "HARBOR DINER", "Example Example Foods": "Example Example Foods", "New New Garden Demo": "New New Garden Demo"}  # fmt: skip


def test_1_rule_for_a_delivery_service(two, capsys):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 100_000, [
        ("2031-06-02", "DEMODASH *FABLE HOUSE", -1_000), ("2031-06-03", "DEMODASH *ORCHID", -2_000), ("2031-06-04", "DEMODASH *AMBER LANE", -3_000), ("2031-06-05", "DEMOPAY *CEDAR", -100)])  # fmt: skip
    approve(two)
    systems(two)
    [start] = json.loads(run(capsys, "review"))["same_start"]
    assert (start["text"], start["shops"]) == ("DEMODASH *", 3) and "60.00" in start["sum"]
    run(capsys, "rule", '{"DEMODASH *": "Eating out"}')
    systems(two)
    left = json.loads(run(capsys, "review"))
    assert [g["text"] for g in left["not_clear"]] == ["CEDAR"] and "same_start" not in left
