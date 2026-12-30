# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""A bill counts once when its tip comes later. Every name and number is invented."""

from __future__ import annotations

import random
from itertools import permutations

import pytest
from conftest import approve, keep, systems

from sidon import bills, cli, intake
from sidon.home import SidonError, write_json
from sidon.months import day_shift

NOODLES = "Demo Noodle Bar"


def download(home, start, end, lines, closing, account="card"):
    """A CSV file without a balance. The user types the balance that the bank shows at that time."""
    keep(home, account, start, end, closing - sum(x[2] for x in lines), lines)
    records = intake.store(home)
    records[max(records)]["typed_balance"] = [closing, end]
    write_json(home.data / "statements.json", records)


def spent(result):
    return [sum(-x["flow"] for x in system["lines"].values()) for system in (result.tracker, result.books)]


def ends(result, account="card"):
    """The last balance in both systems."""
    month = max(result.books["balances"])
    return result.tracker["balances"][month][account]["amount"], result.books["balances"][month][account]


def shops(day=18, amount=4_000):
    return [("2031-06-03", "Example Foods", 1_000), (f"2031-06-{day}", NOODLES, amount)]


def test_downloads_that_share_many_days_need_no_question(two):
    download(two, "2031-06-01", "2031-06-20", shops(), 5_000)
    download(two, "2031-06-05", "2031-07-05", [shops(amount=4_800)[1], ("2031-07-01", "Example Foods", 700)], 6_500)
    approve(two)
    result = systems(two)
    assert spent(result) == [6_500, 6_500] and ends(result) == (6_500, 6_500) and result.compared["items"] == []


def ask(two):
    """The dinner is on the only day that both downloads have."""
    download(two, "2031-06-01", "2031-06-18", shops(), 5_000)
    download(two, "2031-06-18", "2031-07-05", [shops(amount=4_800)[1], ("2031-07-01", "Example Foods", 700)], 6_500)
    approve(two)
    result = systems(two)
    [item] = [i for i in result.compared["items"] if "cause" not in i]
    assert item["text"] == "Demo Noodle Bar shows $40.00 and $48.00 on 18 Jun 2031. Is this 1 bill with a tip, or 2 bills?"
    assert result.compared["open"] == [item["id"]] and spent(result) == [10_500, 10_500]
    return item


def test_1_bill(two, capsys):
    item = ask(two)
    assert cli.main(["bill"]) == 0 and item["id"] in capsys.readouterr().out
    assert cli.main(["bill", item["id"], "one"]) == 0 and "1 bill, with the larger amount" in capsys.readouterr().out
    result = systems(two)
    assert spent(result) == [6_500, 6_500] and ends(result) == (6_500, 6_500) and result.compared["items"] == []
    # The user can change the answer.
    assert "asks again" in bills.answer(two, item["id"], "forget") and systems(two).compared["open"] == [item["id"]]
    with pytest.raises(SidonError, match="no answer"):
        bills.answer(two, item["id"], "forget")


def test_the_user_says_2_bills(two):
    """The typed balance does not fit then, so an error about the balance stays. It is not a question about the bill any more."""
    item = ask(two)
    assert "2 bills" in bills.answer(two, item["id"], "two")
    result = systems(two)
    assert spent(result) == [10_500, 10_500] and result.compared["open"] and not [i for i in result.compared["open"] if i.startswith(bills.KEY)]


def test_the_balances_prove_2_bills(two):
    download(two, "2031-06-01", "2031-06-18", shops(), 5_000)
    download(two, "2031-06-18", "2031-07-05", [shops(amount=4_800)[1]], 9_800)
    approve(two)
    result = systems(two)
    assert spent(result) == [9_800, 9_800] and ends(result) == (9_800, 9_800) and result.compared["items"] == []


def test_a_tip_that_no_file_shows(two):
    download(two, "2031-06-01", "2031-06-18", shops(), 5_000)
    download(two, "2031-06-19", "2031-07-05", [("2031-07-01", "Example Foods", 700)], 6_500)
    approve(two)
    result = systems(two)
    [item] = [i for i in result.compared["items"] if "cause" not in i]
    assert "Perhaps a bill got its tip of $8.00 later: Demo Noodle Bar, $40.00 on 18 Jun 2031." in item["text"]
    [line] = item["bills"]
    assert f"`sidon bill {line} 48.00`" in item["fix"]
    for wrong in ("40.00", "39.00", "61.00"):
        with pytest.raises(SidonError, match="must be larger"):
            bills.answer(two, line, wrong)
    assert "$48.00, with a tip of $8.00" in bills.answer(two, line, "48.00")
    result = systems(two)
    assert spent(result) == [6_500, 6_500] and ends(result) == (6_500, 6_500) and result.compared["items"] == []
    assert result.tracker["months"]["2031-06"]["spending"] == result.books["months"]["2031-06"]["spending"]
    assert sum(result.tracker["months"]["2031-06"]["spending"].values()) == 5_800


def test_a_tip_on_a_bank_account(two):
    download(two, "2031-06-01", "2031-06-18", [("2031-06-18", NOODLES, -4_000)], 96_000, "everyday")
    download(two, "2031-06-19", "2031-07-05", [], 95_200, "everyday")
    approve(two)
    [item] = [i for i in systems(two).compared["items"] if "cause" not in i]
    bills.answer(two, next(iter(item["bills"])), "48.00")
    result = systems(two)
    assert spent(result) == [4_800, 4_800] and ends(result, "everyday") == (95_200, 95_200) and result.compared["items"] == []


def test_a_download_and_a_printed_statement(two):
    download(two, "2031-06-01", "2031-06-20", shops(), 5_000)
    keep(two, "card", "2031-06-01", "2031-06-30", 0, shops(amount=4_800))
    approve(two)
    result = systems(two)
    assert spent(result) == [5_800, 5_800] and result.compared["items"] == []


def test_the_first_days_of_a_download_are_not_complete(two):
    """The bank put a purchase of 16 June in the file before, and it wrote down a purchase of 17 June after the first download."""
    first = [("2031-06-03", "Example Foods", 1_000), ("2031-06-16", "Sample Bus", 900)]
    download(two, "2031-06-01", "2031-06-18", first, 1_900)
    download(two, "2031-06-15", "2031-07-05", [("2031-06-17", "Example Foods", 2_000), ("2031-07-01", "Example Foods", 700)], 4_600)
    approve(two)
    result = systems(two)
    assert spent(result) == [4_600, 4_600] and ends(result) == (4_600, 4_600) and result.compared["items"] == []


def test_a_bill_that_a_later_file_corrects_needs_no_old_answer(two):
    """The answer names the tip. Then a third file shows the final amount, so the tip does not count 2 times."""
    test_a_tip_that_no_file_shows(two)
    download(two, "2031-06-05", "2031-07-10", [shops(amount=4_800)[1], ("2031-07-01", "Example Foods", 700)], 6_500)
    result = systems(two)
    assert spent(result) == [6_500, 6_500] and result.compared["items"] == []


@pytest.mark.parametrize("change", [{"text": "Another Shop"}, {"amount": 9_000}])
def test_what_is_no_tip(two, change):
    download(two, "2031-06-01", "2031-06-18", shops(), 5_000)
    download(two, "2031-06-18", "2031-07-05", [("2031-06-18", change.get("text", NOODLES), change.get("amount", 4_800))], 5_000 + 777)
    approve(two)
    assert not [i for i in systems(two).compared["items"] if i["id"].startswith(bills.KEY)]


class Card:
    """A card with tips that come 1 to 3 days late, and downloads that share some days, 1 day or no day."""

    def __init__(self, seed):
        dice = random.Random(seed)
        self.lines, amount = [], iter(dice.sample(range(1_000, 9_000), 80))
        for n in range(1, 60):
            for _ in range(dice.choice([0, 1, 1, 2])):
                day, bill = day_shift("2031-05-01", n), next(amount)
                tip = bill // 5 if dice.random() < 0.4 else 0
                self.lines.append((day, f"{dice.choice(['Demo Noodle Bar', 'Example Foods', 'Sample Bus'])} {len(self.lines)}", bill, tip, day_shift(day, dice.randint(1, 3))))
        self.files, start = [], "2031-05-01"
        while start < "2031-06-28":
            end = min("2031-06-30", day_shift(start, dice.randint(12, 25)))
            seen = [(d, t, a + (tip if late <= end else 0)) for d, t, a, tip, late in self.lines if start <= d <= end]
            balance = sum(a + (tip if late <= end else 0) for d, _, a, tip, late in self.lines if d <= end)
            self.files.append((start, end, seen, balance))
            start = day_shift(end, dice.choice([1, 0, -3, -9]))

    def true_amount(self, text):
        return next(a + tip for _, t, a, tip, _ in self.lines if t == text)


@pytest.mark.parametrize("seed", range(60))
def test_60_cards_in_6_orders(two, seed):
    """The order of the files changes nothing, and after the answers each bill counts once with its tip."""
    card, results = Card(seed), []
    orders = list(permutations(range(len(card.files))))
    for order in orders[:: max(1, len(orders) // 6)][:6]:
        write_json(two.data / "statements.json", {})
        two.save("rules", {"text": [], "lines": {}})
        for n in order:
            download(two, *card.files[n][:2], *card.files[n][2:])
        approve(two)
        result = systems(two)
        for _ in range(20):
            lines = result.tracker["lines"]
            ask = [i for i in result.compared["items"] if i["id"].startswith(bills.KEY)]
            open_bills = [i for i in result.compared["items"] if "bills" in i]
            if ask:
                bills.answer(two, ask[0]["id"], "one")
            elif late := [(i, true) for item in open_bills for i in item["bills"] if (true := card.true_amount(lines[i]["text"])) > -lines[i]["flow"]]:
                bills.answer(two, late[0][0], f"{late[0][1] / 100:.2f}")
            else:
                break
            result = systems(two)
        results.append([sorted((x["date"], x["text"], -x["flow"]) for x in system["lines"].values()) for system in (result.tracker, result.books)])
        assert results[-1][0] == results[-1][1] == results[0][0]
        assert result.compared["items"] == []
