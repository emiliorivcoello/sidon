# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The comparison: each difference is timing, missing data or error, and nothing is made to match."""

from __future__ import annotations

import random
from collections import defaultdict
from itertools import pairwise

import pytest
from conftest import approve, keep, systems

from sidon import compare, dashboard, intake, runs, setup_flow
from sidon.home import MARKET_KINDS, SidonError, is_liability, read_json, write_json
from sidon.months import between, day_shift, last_day, of
from sidon.readers.base import Line, Statement, to_json


def why(result, month=None):
    return sorted({i["why"] for i in result.compared["items"] if month in (None, i["month"])})


def test_both_agree(two):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 1_000, [("2031-06-02", "Shop", -10)])
    approve(two)
    result = systems(two)
    assert result.compared["status"] == "same" and result.compared["items"] == []


def test_a_card_in_the_middle_of_its_month(two):
    """The last printed balance of May is from the 17th. The purchase on the 20th counts too, so both systems have the same balance."""
    keep(two, "card", "2031-04-18", "2031-05-17", 0, [("2031-04-20", "Shop", 300)])
    keep(two, "card", "2031-05-18", "2031-06-17", 300, [("2031-05-20", "Shop", 500), ("2031-06-02", "Shop", 700)])
    approve(two)
    result = systems(two)
    assert result.compared["items"] == []
    assert result.tracker["balances"]["2031-05"]["card"] == {"amount": 800, "date": "2031-05-17", "later": 500}
    assert result.tracker["balances"]["2031-06"]["card"] == {"amount": 1_500, "date": "2031-06-17"}


def test_a_missing_statement(two):
    keep(two, "everyday", "2031-04-01", "2031-04-30", 1_000, [("2031-04-02", "Shop", -100)])
    keep(two, "everyday", "2031-06-01", "2031-06-30", 700, [("2031-06-02", "Shop", -10)])
    approve(two)
    result = systems(two)
    assert why(result) == ["missing data"] and result.compared["open"] == []
    assert "no statement covers 1 May 2031 to 31 May 2031. The balance moved by \u2212$2.00" in result.compared["items"][1]["text"]
    # The month without a statement does not look good, although no system has a number for it.
    assert result.compared["months"] == {"2031-03": "same", "2031-04": "same", "2031-05": "missing data", "2031-06": "missing data"}
    keep(two, "everyday", "2031-05-01", "2031-05-31", 900, [("2031-05-02", "Shop", -200)])
    assert systems(two).compared["status"] == "same"


def test_a_missing_statement_and_lines_after_the_last_balance(two):
    """The difference is only what the missing statement had. The lines after the last printed balance are in both systems."""
    keep(two, "card", "2031-04-18", "2031-05-17", 0, [("2031-04-20", "Shop", 300)])
    keep(two, "card", "2031-06-18", "2031-07-17", 2_242, [("2031-06-20", "Shop", 34_247), ("2031-07-02", "Shop", 700)])
    approve(two)
    result = systems(two)
    july = next(i for i in result.compared["items"] if i["id"] == "balance-card-2031-07")
    assert july["why"] == "missing data" and july["text"] == "Card: the ledger differs by \u2212$19.42 at the end of July 2031. The reason: a statement is missing."
    keep(two, "card", "2031-07-18", "2031-08-17", 37_189, [("2031-07-20", "Shop", 5_000)])
    july = next(i for i in systems(two).compared["items"] if i["id"] == "balance-card-2031-07")
    assert july["why"] == "missing data" and july["text"] == "Card: the ledger differs by \u2212$19.42 at the end of July 2031. The reason: a statement is missing."


def test_a_balance_that_the_user_typed_is_not_called_printed(two):
    keep(two, "everyday", "2031-05-01", "2031-05-31", 1_000, [("2031-05-02", "Shop", -100)])
    keep(two, "everyday", "2031-06-01", "2031-06-30", 990, [])
    records = intake.store(two)
    records["0001"]["typed_balance"] = [990, "2031-06-30"]
    write_json(two.data / "statements.json", records)
    approve(two)
    [item] = [i for i in systems(two).compared["items"] if i["id"] == "break-everyday-2031-06-01"]
    assert "comes from a balance that you typed" in item["text"] and "--take-back" in item["fix"]


@pytest.mark.parametrize("kind, lines, closing", [("bank", [("2031-06-03", "Shop", -2_500)], 97_500), ("investment", [], 110_000)])
@pytest.mark.parametrize("day", ["2031-06-01", "2031-06-20", "2031-06-30"])
def test_a_typed_value_does_not_count_when_a_statement_has_its_day(two, kind, lines, closing, day):
    """The user typed the balance, and later the statements came."""
    account = setup_flow.add_accounts(two, kind, [{"name": "Other", "source": "manual"}])[0]
    setup_flow.type_balance(two, account, "111.00", day)
    setup_flow.change_account(two, account, "source", ["statements"])
    keep(two, account, "2031-06-01", "2031-06-30", 100_000, lines, closing=closing)
    approve(two)
    found = systems(two)
    assert found.compared["items"] == []
    assert found.tracker["balances"]["2031-06"][account]["amount"] == found.books["balances"]["2031-06"][account] == closing


def test_typed_values_before_and_after_the_statements_count(two):
    account = setup_flow.add_accounts(two, "investment", [{"name": "Other", "source": "manual"}])[0]
    for value, day in ("900.00", "2031-04-30"), ("950.00", "2031-05-31"), ("1200.00", "2031-07-15"):
        setup_flow.type_balance(two, account, value, day)
    two.update_account(account, opening={"date": "2031-04-30", "amount": 90_000})
    keep(two, account, "2031-06-01", "2031-06-30", 100_000, [], closing=110_000)
    found = systems(two)
    want = {"2031-04": 90_000, "2031-05": 95_000, "2031-06": 110_000, "2031-07": 120_000}
    assert found.compared["items"] == []
    assert {m: row[account]["amount"] for m, row in found.tracker["balances"].items() if account in row} == want
    assert {m: row[account] for m, row in found.books["balances"].items() if account in row} == want


def test_lines_from_another_file_fill_the_hole(two):
    """No false alarm when only the file in the middle has some days."""
    lines = [(f"2031-06-{d:02d}", f"Shop {d}", -d) for d in range(1, 31)]
    for first, last in ((1, 10), (8, 25), (20, 30)):
        opening = 1_000 + sum(x[2] for x in lines[: first - 1])
        keep(two, "everyday", f"2031-06-{first:02d}", f"2031-06-{last:02d}", opening, lines[first - 1 : last])
    approve(two)
    assert systems(two).compared["items"] == []


def test_a_file_that_ends_at_noon(two):
    """The last balance of June is from noon. The evening is in the next file, and both systems count it."""
    keep(two, "everyday", "2031-06-01", "2031-06-30", 1_000, [("2031-06-30", "Noon", -100)])
    keep(two, "everyday", "2031-06-30", "2031-07-15", 1_000, [("2031-06-30", "Noon", -100), ("2031-06-30", "Evening", -50), ("2031-07-02", "Shop", -5)])
    approve(two)
    result = systems(two)
    assert result.books["balances"]["2031-06"]["everyday"] == 850 and result.tracker["balances"]["2031-06"]["everyday"] == {"amount": 850, "date": "2031-06-30", "later": -50}
    assert result.compared["items"] == []


def test_a_real_disagreement_stays_visible(two):
    """The second statement does not start where the first one ended. Nobody can repair that with a rule."""
    keep(two, "everyday", "2031-05-01", "2031-05-31", 1_000, [("2031-05-02", "Shop", -100)])
    keep(two, "everyday", "2031-06-01", "2031-06-30", 5_000, [("2031-06-02", "Shop", -10)])
    approve(two)
    row = runs.run_both(two, "refresh")
    assert row["status"] == "error" and row["open"] == ["break-everyday-2031-06-01"]
    assert runs.log(two)[-1]["open"] == row["open"]
    tracker, books = (read_json(two.data / f) for f in ("tracker.json", "books.json"))
    assert tracker["balances"]["2031-06"]["everyday"]["amount"] == 4_990 and books["balances"]["2031-06"]["everyday"] == 890
    items = read_json(two.data / "comparison.json")["items"]
    assert [i.get("cause") for i in items] == ["break-everyday-2031-06-01", None]  # 1 origin, 1 open difference.
    page = dashboard.render(two)
    assert "1 open difference between the systems" in page
    assert "the statement from 1 Jun 2031 opens with $50.00, but the balance before it was $9.00" in page
    with pytest.raises(SidonError, match="no automatic fix"):
        compare.approve(two, row["open"][0], "Transfer")
    # It is still there after the next run and in the next month.
    keep(two, "everyday", "2031-07-01", "2031-07-15", 4_990, [("2031-07-02", "Shop", -5)])
    assert runs.run_both(two, "refresh")["open"] == row["open"]


def test_a_wrong_starting_balance_is_1_open_difference(two):
    for m, opening in (("04", 1_000), ("05", 900), ("06", 800)):
        keep(two, "everyday", f"2031-{m}-01", last_day(f"2031-{m}"), opening, [(f"2031-{m}-20", "Shop", -100)])
    two.update_account("everyday", opening={"date": "2031-04-10", "amount": 1_050})
    result = systems(two)
    assert why(result) == ["error"] and result.compared["open"] == ["break-everyday-2031-04-11"]
    assert "closes with $9.00, but the starting balance leads to $9.50" in result.compared["items"][1]["text"]


def test_a_wrong_total_cannot_hide(two):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 1_000, [("2031-06-02", "Shop", -10)])
    approve(two)
    result = systems(two)
    result.books["months"]["2031-06"]["spending"]["Uncategorized"] += 1
    write_json(two.data / "books.json", result.books)
    assert compare.run(two)["open"] == ["total-2031-06-Uncategorized"]
    result.books["balances"]["2031-06"]["everyday"] += 1
    result.books["trial_balance"] = 1
    write_json(two.data / "books.json", result.books)
    assert set(compare.run(two)["open"]) == {"balance-everyday-2031-06", "ledger", "total-2031-06-Uncategorized"}


@pytest.fixture
def disagree(two):
    """1 line that the systems read in 2 ways: they compare the dotless i with different methods."""
    two.save("rules", {"text": [{"match": "KAPI", "category": "Shopping"}], "lines": {}})
    keep(two, "card", "2031-06-01", "2031-06-30", 0, [("2031-06-02", "Demo Kap\u0131 Market", 900), ("2031-06-03", "Demo Kapi", 100)])
    approve(two)
    return two


def test_approve_repairs_an_error_and_keeps_a_test(disagree):
    row = runs.run_both(disagree, "refresh")
    item = next(i for i in read_json(disagree.data / "comparison.json")["items"] if i["id"] in row["open"])
    assert item["why"] == "error" and item["choices"] == ["Shopping", "Uncategorized"] and "Choose the correct category" in item["fix"]
    assert "Open difference" in dashboard.render(disagree) and "the ledger says Uncategorized" in dashboard.render(disagree)
    for wrong in ("Shoping", ""):
        with pytest.raises(SidonError, match="not a category"):
            compare.approve(disagree, item["id"], wrong)
    compare.approve(disagree, item["id"], "Shopping")
    row = runs.run_both(disagree, "refresh")
    assert (row["status"], row["open"], row["tests"]) == ("same", [], [])
    assert read_json(disagree.data / "books.json")["months"]["2031-06"]["spending"] == {"Shopping": 1_000}
    assert len(list(disagree.tests.glob("*.json"))) == 1

    # A regression: the rule goes away. The saved test finds it, in the log and on the dashboard.
    disagree.save("rules", {"text": [], "lines": {}})
    row = runs.run_both(disagree, "refresh")
    assert row["status"] == "same" and len(row["tests"]) == 2  # Both systems are wrong in the same way.
    assert "says Uncategorized for a line that must be Shopping" in dashboard.render(disagree)
    disagree.save("rules", {"text": [], "lines": {item["line"]: "Duplicate"}})
    assert "does not count a line that must be Shopping" in runs.run_both(disagree, "refresh")["tests"][0]


def test_a_line_that_1_system_does_not_count(two):
    keep(two, "everyday", "2031-06-01", "2031-06-30", 1_000, [("2031-06-02", "Shop", -10), ("2031-06-03", "Shop twice", -20)])
    approve(two)
    result = systems(two)
    line = next(i for i, x in result.books["lines"].items() if x["text"] == "Shop twice")
    del result.books["lines"][line]
    write_json(two.data / "books.json", result.books)
    item = next(i for i in compare.run(two)["items"] if i["id"] == f"line-{line}")
    assert item["why"] == "error" and item["choices"] == ["Uncategorized", "Duplicate"] and "only the tracker counts" in item["text"]
    compare.approve(two, item["id"], "Duplicate")
    result = systems(two)
    assert not [i for i in result.compared["items"] if "line" in i] and compare.run_tests(two) == []
    # The choice was wrong: the bank did count the line. So the balance now differs, and Sidon says it.
    assert result.compared["open"] == ["balance-everyday-2031-06"]


def test_the_same_line_from_a_pdf_and_a_csv(two):
    """Each system can choose another file. The text differs, but it is 1 line and no error."""
    two.save("rules", {"text": [{"match": "Demo Foods", "category": "Groceries"}, {"match": "BUS CITY", "category": "Transport"}], "lines": {}})
    pdf = [("2031-05-20", "Demo Foods", 500, "2031-05-21"), ("2031-05-31", "Demo Foods", 800, "2031-06-02"), ("2031-06-08", "Sample Bus", 300, "2031-06-09")]
    csv = [(x[3], f"{'The ' if 'Bus' in x[1] else ''}{x[1]} City".upper(), x[2]) for x in pdf]
    keep(two, "card", "2031-05-01", "2031-05-31", 0, pdf[:1])
    keep(two, "card", "2031-06-01", "2031-06-30", 500, pdf[1:])
    keep(two, "card", "2031-05-15", "2031-07-10", 0, [*csv, ("2031-07-02", "NEW", 100)], running=True)
    approve(two)
    result = systems(two)
    assert len(result.tracker["lines"]) == len(result.books["lines"]) == 4
    items = {i["why"]: i for i in result.compared["items"]}
    # 31 May or 2 June: that is timing. The bus has another start and another day, so its category is a question for the user.
    assert set(items) == {"timing", "error"} and "counted in June 2031 by one system and in May 2031 by the other" in items["timing"]["text"]
    assert "SAMPLE BUS" in items["error"]["text"].upper() and "twin" in items["error"]
    compare.approve(two, items["error"]["id"], "Transport")
    assert systems(two).compared["open"] == [] and compare.run_tests(two) == []


# A random user. The test knows the truth, so it also finds a mistake that both systems make.

SHOPS = {"Demo Foods": "Groceries", "Sample Bus": "Transport", "Example Noodles": "Eating out"}
KINDS = ["bank", "card", "card", "loan", "mortgage", "investment", "other-debt", "crypto"]


class World:
    def __init__(self, home, seed: int) -> None:
        self.home, self.dice, self.used = home, random.Random(seed), set()
        home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
        home.save("rules", {"text": [{"match": k, "category": v} for k, v in (SHOPS | {"Sample Salary": "Income"}).items()], "lines": {}})
        for n, kind in enumerate(["bank", *self.dice.choices(KINDS, k=self.dice.randint(1, 5))]):
            setup_flow.add_accounts(home, kind, [{"name": f"Account {n}", "source": "statements"}])
        self.kind = {a["id"]: a["kind"] for a in home.load("accounts")}
        self.lines = {i: [] for i in self.kind}
        self.income, self.spending = defaultdict(int), defaultdict(int)
        for month in between("2030-12", "2031-07"):
            self.live(month)
        self.value = {i: self.balances(i) for i in self.kind}

    def add(self, account, day, text, change, lag=0, hint="", what=None):
        self.lines[account].append((day, text, change, day_shift(day, lag), hint))
        flow = -change if is_liability({"kind": self.kind[account]}) else change
        if what == "Income":
            self.income[of(day)] += flow
        elif what:
            self.spending[of(day), what] -= flow

    def fresh(self, low, high):
        """An amount that no other line has, so 2 strangers never look like the halves of a move."""
        while (value := self.dice.randrange(low, high)) in self.used:
            pass
        self.used.add(value)
        return value

    def day(self, month):
        return f"{month}-{self.dice.randrange(1, int(last_day(month)[8:]) + 1):02d}"

    def live(self, month):
        """1 month: salary, shops, refunds, fees, card and loan payments, and moves to other accounts."""
        dice, banks = self.dice, [i for i, k in self.kind.items() if k == "bank"]
        self.add(banks[0], f"{month}-01", "Sample Salary", self.fresh(200_000, 400_000), what="Income")
        for i, kind in self.kind.items():
            cost = 1 if is_liability({"kind": kind}) else -1
            if kind in ("bank", "card"):
                for _ in range(dice.randint(0, 9)):
                    shop, sign = dice.choice(list(SHOPS)), dice.choice([cost] * 9 + [-cost])
                    amount = dice.choice([250, self.fresh(100, 9_000)])  # Equal lines are normal.
                    for _ in range(dice.choice([1, 1, 1, 2])):
                        self.add(i, self.day(month), f"{shop} {dice.randrange(9)}", amount * sign, dice.choice([0, 0, 1, 3]), what=SHOPS[shop])
                self.add(i, self.day(month), "Unknown Kiosk", self.fresh(100, 9_000) * cost, what="Uncategorized")
                self.add(i, self.day(month), "Paper", self.fresh(100, 900) * cost, hint="fee", what="Fees and interest")
            pay, day, late = self.fresh(10_000, 90_000), self.day(month), dice.randint(0, 4)
            if kind == "card":
                self.add(dice.choice(banks), day, "Sample Juniper Card payment", -pay)
                self.add(i, day_shift(day, late), "Payment received, thank you", -pay, dice.choice([0, 1]), dice.choice(["", "payment"]))
            elif cost == 1:
                self.add(dice.choice(banks), day, "Demo Fable Home Loans", -pay)
                self.add(i, day_shift(day, late), "Received", -pay)
                self.add(i, self.day(month), "Charge", self.fresh(100, 5_000), hint="interest", what="Fees and interest")
            elif i != banks[0]:
                for _ in range(dice.choice([0, 1, 2])):
                    self.add(banks[0], day := self.day(month), f"Transfer {i}", -pay)
                    self.add(i, day_shift(day, late), "Received", pay, hint="transfer" if kind in MARKET_KINDS else "")

    def balances(self, account):
        """The true balance at the end of each day. The value of an investment also moves by itself."""
        cut = self.dice.choice([1, 1, self.dice.randint(2, 28)])
        self.lines[account].sort(key=lambda x: x[3])
        moves, now, out = defaultdict(int), self.dice.randrange(50_000, 9_000_000), {}
        for x in self.lines[account]:
            moves[x[3]] += x[2]
        out[day_shift(f"2031-01-{cut:02d}", -1)] = now
        for n in range(200):
            day = day_shift(f"2031-01-{cut:02d}", n)
            drift = self.dice.randrange(-5_000, 5_000) if self.kind[account] in MARKET_KINDS and self.dice.random() < 0.1 else 0
            now += moves[day] + drift
            out[day] = now
        return out

    def monthly(self, account):
        first = day_shift(min(self.value[account]), 1)
        starts = [m + first[7:] for m in between("2031-01", "2031-07")]
        return [(a, day_shift(b, -1)) for a, b in pairwise(starts) if b <= "2031-07-20"]

    def overlapping(self, account):
        """Files of any length that share some days, and some more files on top."""
        out, at, last = [], day_shift(min(self.value[account]), 1), self.monthly(account)[-1][1]
        first = at
        while not out or out[-1][1] < last:
            out.append((at, min(last, day_shift(at, self.dice.randrange(5, 60)))))
            at = max(first, day_shift(out[-1][1], self.dice.choice([1, 0, -3, -10])))
        for _ in range(self.dice.randint(0, 3)):
            start = day_shift(first, self.dice.randrange(0, 150))
            out.append((start, max(start, min(last, day_shift(start, self.dice.randrange(0, 90))))))
        return [w for w in out if w[1] <= last]

    def print(self, windows, csv=False):
        """Write the statements. `csv` gives some files another text and only the day of the posting."""
        records = []
        for i, files in windows.items():
            for start, end in files:
                other, now, rows = csv and self.dice.random() < 0.5, self.value[i][day_shift(start, -1)], []
                running = self.dice.random() < 0.5 and self.kind[i] not in MARKET_KINDS
                for day, text, change, posted, hint in self.lines[i]:
                    if start <= posted <= end:
                        now += change
                        rows.append(Line(posted if other else day, f"{text.upper()} CITY" if other else text, change, posted, hint, now if running else None))
                sheet = Statement(start, end, rows, self.value[i][day_shift(start, -1)], self.value[i][end])
                records.append(to_json(i, sheet) | {"reader": "test", "name": "test", "file": "test"})
        self.dice.shuffle(records)
        write_json(self.home.data / "statements.json", {f"{n:04d}": r for n, r in enumerate(records)})
        approve(self.home)
        return systems(self.home)

    def check_truth(self, result):
        """Income and spending of each full month, and the ledger balance at the end of each month."""
        for month in between("2031-02", "2031-05"):
            spent = {c: v for (m, c), v in self.spending.items() if m == month and v}
            for system in (result.tracker, result.books):
                got = system["months"][month]
                assert (got["income"], {c: v for c, v in got["spending"].items() if v}) == (self.income[month], spent)
            for i, balance in result.books["balances"][month].items():
                if self.kind[i] not in MARKET_KINDS:
                    assert balance == self.value[i][last_day(month)]
        # A line explains each balance, and each payment has 2 sides, except at the start and the end.
        assert not any(row["no_reason"] for system in (result.tracker, result.books) for row in system["changes"].values())
        assert not any(result.books["changes"][m]["one_side"] for m in between("2031-03", "2031-05"))


@pytest.mark.parametrize("seed", range(40))
def test_random_users(home, seed):
    world = World(home, seed)
    result = world.print({i: world.monthly(i) for i in world.kind})
    assert set(why(result)) <= {"timing"}
    world.check_truth(result)


@pytest.mark.parametrize("seed", range(40))
def test_random_users_with_overlapping_statements(home, seed):
    world = World(home, seed)
    result = world.print({i: world.monthly(i) if k in MARKET_KINDS else world.overlapping(i) for i, k in world.kind.items()})
    assert set(why(result)) <= {"timing"}
    world.check_truth(result)


@pytest.mark.parametrize("seed", range(20))
def test_random_users_with_a_missing_statement(home, seed):
    world = World(home, seed)
    windows = {i: world.monthly(i) for i in world.kind}
    windows["account-0"].pop(2)
    result = world.print(windows)
    assert "missing data" in why(result) and "error" not in why(result)


@pytest.mark.parametrize("seed", range(20))
def test_random_users_with_pdf_and_csv(home, seed):
    world = World(home, seed)
    assert set(why(world.print({i: world.monthly(i) for i in world.kind}, csv=True))) <= {"timing"}


def test_random_mistakes_never_go_away(home):
    """Change 1 printed balance or 1 line, and the comparison must say it."""
    for seed in range(8):
        world = World(home, seed)
        world.print({i: world.monthly(i) for i in world.kind})
        records = read_json(home.data / "statements.json")
        record = next(r for r in records.values() if r["account"] == "account-0" and r["start"][:7] == "2031-03")
        record["lines"][seed % len(record["lines"])]["change"] += 1_234
        write_json(home.data / "statements.json", records)
        assert "error" in why(systems(home))
        home.save("accounts", [])


@pytest.mark.parametrize("end", ["2031-04-04", "2031-03-31"])
def test_a_purchase_that_came_after_the_download(two, end):
    """The user downloaded a CSV and typed its balance. The PDF of the same days has a purchase that the bank wrote down later."""
    march = [("2031-03-05", "Example Foods", 1_000), ("2031-03-20", "Example Foods", 2_000)]
    late = (end[:8] + "02" if end > "2031-04" else "2031-03-30", "EXAMPLE HOTEL", 5_000)
    keep(two, "card", "2031-03-02", end, 10_000, march)
    records = intake.store(two)
    records["0000"]["typed_balance"] = [13_000, end]
    write_json(two.data / "statements.json", records)
    keep(two, "card", "2031-03-10", "2031-04-09", 11_000, [march[1], late, ("2031-04-08", "Example Foods", 300)])
    approve(two)
    result = systems(two)
    assert result.compared["items"] == []
    for system in (result.tracker, result.books):
        assert sorted(-x["flow"] for x in system["lines"].values()) == [300, 1_000, 2_000, 5_000]
    assert result.books["balances"]["2031-04"]["card"] == 18_300
    assert result.tracker["balances"]["2031-03"]["card"]["amount"] == (13_000 if late[0] > "2031-04" else 18_000)
