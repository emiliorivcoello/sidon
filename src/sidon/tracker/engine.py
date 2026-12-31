# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The tracker method, from the statements and the user's answers to monthly totals."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from ..home import GIFT, MARKET_KINDS, PORTFOLIO_KINDS, Home, is_liability, read_json, write_json
from ..months import between, day_shift, days_apart, last_day, of
from ..twins import unite
from .change import changes
from .halves import HALF, add_halves, close_at_zero
from .lenders import firsts, is_lent, loan_money, take_loans
from .loans import BORROWED, NO_COST, split_payments
from .own import cannot_be, named, points_to, shown_number, stays_mine
from .parts import divide

#: "Card payment to Example Foods" is a purchase with a debit card.
TRANSFER_WORDS = re.compile(
    r"\b(transfer|payment received|payment thank you|thank you|autopay|auto pay|credit card payment|card payment(?! (?:to|at) )|"
    r"credit card pmt|direct debit payment|loan payment|mortgage payment|standing order to savings)\b",
    re.I,
)
#: A purchase on a card can say "auto pay". It is a move only with these words, or if another account shows the other side.
CARD_MOVES = re.compile(r"\b(transfer|cash advance)\b", re.I)
#: "Example Electric autopay" is a bill, and "card autopay" is not.
OWN_MONEY = re.compile(r"\b(transfer|card|loan|mortgage|savings|received|credit)\b", re.I)
#: The 2 sides of a move are at most this many days apart. A slow bank needs more, so then both sides must be clear.
PAIR_DAYS, SLOW_DAYS = 5, 10
#: 2 amounts below 1.00 are often equal by chance. So the texts must be clear.
SMALL = 100
#: A shop sends money back. A tax refund is not from a shop.
SENT_BACK, TAX = re.compile(r"\b(refund|refunded|reversal|chargeback)\b", re.I), re.compile(r"\btax(es)?\b", re.I)
#: A bank can put a purchase of the first days in the file before. So these days of a download are not complete.
FIRST_DAYS = 6
#: The end of the id of a tip that no file shows.
TIP = "+tip"
#: The user must look at a move when only 1 side shows that it is one.
HALF_SURE = "only the other side looks like a transfer"


def run(home: Home) -> dict[str, Any]:
    accounts = {a["id"]: a for a in home.load("accounts") if a.get("opening")}
    rules = home.load("rules")
    statements = unite([s for s in read_json(home.data / "statements.json", {}).values() if s["account"] in accounts], rules)
    lines: list[dict[str, Any]] = []
    for account_id, account in accounts.items():
        mine = [s for s in statements if s["account"] == account_id]
        for line in one_bill(pick_lines(mine), rules):
            if line["counts_from"] <= account["opening"]["date"]:
                continue
            flow = -line["change"] if is_liability(account) else line["change"]
            lines.append({**line, "account": account_id, "flow": flow, "buys": account["kind"] == "card" and flow < 0, "category": None, "flags": []})
    lines, rules = divide(lines, rules)
    everyone = {a["id"]: a for a in home.load("accounts")}  # A text can name an account that has no balance yet.
    falls, lent = sort_lines(lines, accounts, rules, read_json(home.data / "guesses.json", {}), home.load("balances"), statements, everyone)
    balances, months, new = month_balances(home, accounts, statements, lines, {i for i, c in rules["lines"].items() if c == "Duplicate"}), totals(lines), began(accounts, lent)
    result = {
        "balances": balances,
        "months": months,
        "new": sorted(new),
        "changes": changes(accounts, lines, balances, months, falls, new),
        "portfolio": portfolio(accounts, lines, balances, {s["account"] for s in statements} - {s["account"] for s in statements if s.get("moves")}),
        "lines": {x["id"]: {"account": x["account"], "date": x["date"], "booked": x["counts_from"], "month": of(x["date"]),
                            "text": x["text"], "flow": x["flow"], "category": x["category"],
                            "flags": x["flags"], "alone": x["alone"]} | {k: x[k] for k in ("loan", "other", "part") if x.get(k)} for x in lines},
    }  # fmt: skip
    write_json(home.data / "tracker.json", result)
    return result


def pick_lines(statements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each real transaction once, also when statements overlap.

    A statement with printed balances always counts in full, the newest first. Another file adds
    only the days that no file before it covers. A file whose balance the user typed comes after the
    printed ones: the user can download it before the bank writes down the last purchases, or before
    a tip arrives. So the newest download comes first here too.
    """
    proven: list[dict[str, Any]] = []
    loose: list[dict[str, Any]] = []
    for s in sorted(statements, key=lambda s: (not s.get("typed_balance"), s["end"], s["start"]), reverse=True):
        balanced = s["opening"] is not None and s["closing"] is not None
        clash = any(s["start"] <= p["end"] and p["start"] <= s["end"] for p in proven)
        (loose if clash or not balanced or s.get("typed_balance") else proven).append(s)
    out = [{**x, "counts_from": within(x["posted"], s), "sheet": (s["start"], s["end"]), "typed": bool(s.get("typed_balance"))} for s in proven for x in s["lines"]]
    for n, s in enumerate(loose):
        out += new_lines(s, proven + loose[:n], out)
    return number(out, statements)


def one_bill(lines: list[dict[str, Any]], rules: dict[str, Any]) -> list[dict[str, Any]]:
    """What the user said about bills with a tip. The first amount goes away if the final one is there too. A tip that no file shows
    gets its own line, on the day of the bill. The balance has it from the first day after the download."""
    there = {x["id"] for x in lines}
    out = [x for x in lines if rules.get("same_bill", {}).get(x["id"]) not in there]
    for x in [x for x in out if x["id"] in rules.get("tips", {})]:
        tip = rules["tips"][x["id"]]
        out.append({**x, "id": x["id"] + TIP, "change": tip["amount"], "posted": tip["day"], "counts_from": tip["day"]})
    return out


def half_known(s: dict[str, Any]) -> str:
    """The last day at the start of a file that is not complete."""
    return day_shift(s["start"], FIRST_DAYS - 1) if s.get("typed_balance") else s["start"]


def within(day: str, s: dict[str, Any]) -> str:
    return min(max(day, s["start"]), s["end"])


def new_lines(s: dict[str, Any], before: list[dict[str, Any]], have: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The lines of a file that the files before it do not have.

    The first and the last day of a file can be half full: a user can download it at noon. So on
    these 2 days a longer file still adds the lines that are missing. A download without its own balance
    has more such days at its start.
    """
    starts = {id(p): half_known(p) for p in before}

    def new_day(x: dict[str, Any]) -> bool:
        return not any(
            p["start"] <= x["counts_from"] <= p["end"]
            and (starts[id(p)] < x["counts_from"] or p["start"] <= s["start"])
            and (x["counts_from"] < p["end"] or s["end"] <= p["end"]) for p in before
        )  # fmt: skip

    # The lines on days that are already covered come first, so they find their match first.
    mine = sorted(({**x, "counts_from": within(x["posted"], s), "sheet": (s["start"], s["end"]), "typed": bool(s.get("typed_balance"))} for x in s["lines"]), key=new_day)
    deep, edge, first = [], [], half_known(s)
    for x in have:
        low, high = sorted((x["date"], x["counts_from"]))
        if first < low and high < s["end"]:
            deep.append(x)  # A file is complete between its first and its last day, so it has this line.
        elif high >= s["start"] and low <= s["end"]:
            edge.append(x)
    # The best match goes first. The text and the dates of a line can differ between a PDF and a CSV.
    fields = [("text", "date", "counts_from"), ("date", "counts_from"), ("text", "date"), ("date",), ("counts_from",)]
    for known, tries in ((deep, [*fields, ()]), (edge, fields)):
        for names in tries:
            waiting = defaultdict(list)
            for x in known:
                waiting[(x["change"], *(x[f] for f in names))].append(x)
            mine = [x for x in mine if not (same := waiting[(x["change"], *(x[f] for f in names))]) or not same.pop()]
            known = [x for rest in waiting.values() for x in rest]
    if first > s["start"]:
        # A PDF and a download of 1 bank can show 2 days for 1 purchase. 2 downloads show the same day.
        for x in [x for x in edge if not x["typed"]]:
            same = [y for y in mine if y["change"] == x["change"] and y["text"] == x["text"] and days_apart(x["date"], y["date"]) <= PAIR_DAYS]
            if x in known and same:
                mine.remove(same[0])
    return [x for x in mine if new_day(x)]


def number(lines: list[dict[str, Any]], statements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Two equal lines on two statements have the same id. Give the later one its own id."""
    if len({x["id"] for x in lines}) < len(lines):
        from ..readers.base import Line, line_ids  # Slow to load, and most runs do not need it.

        lines = sorted(lines, key=lambda x: x["counts_from"])
        ids = line_ids(statements[0]["account"], [Line(x["date"], x.get("raw", x["text"]), x["change"]) for x in lines])
        lines = [{**x, "id": i} for x, i in zip(lines, ids, strict=True)]
    return lines


def rule_for(text: str, rules: dict[str, Any], flow: int = 0) -> dict[str, Any]:
    """The longest user rule that is in the text. A person who gives money can also get some, and that is no gift to the user."""
    text = text.upper()
    found = [r for r in rules["text"] if r["match"].upper() in text and not (flow < 0 and r["category"] == GIFT)]
    return max(found, key=lambda r: len(r["match"])) if found else {}


def sort_lines(lines: list[dict[str, Any]], accounts: dict[str, Any], rules: dict[str, Any], guesses: dict[str, str],
               typed: list[dict[str, Any]], statements: list[dict[str, Any]], everyone: dict[str, Any]) -> tuple[dict[str, list[tuple[str, int]]], dict[str, int]]:  # fmt: skip
    """Give each line its category. The answer has the typed balances of loans that a payment explains, and the money of
    each new loan that starts with the whole debt."""
    unsure = []
    for line in lines:
        kind = accounts[line["account"]]["kind"]
        rule = {"category": c, "account": rules.get("between", {}).get(line["id"])} if (c := rules["lines"].get(line["id"])) else rule_for(line["text"], rules, line["flow"])
        other = rule.get("account")
        # The account of the user that the money went to or came from, if the user said it.
        line["with"] = other if other in accounts and other != line["account"] else None
        if choice := rule.get("category"):
            line["category"] = choice
        elif kind in MARKET_KINDS:
            line["category"] = "Transfer" if line["hint"] in ("transfer", "payment") else "Value change"
        elif line["hint"] in ("transfer", "payment"):
            line["category"] = "Transfer"
        elif line["hint"] in ("interest", "fee"):
            earned = line["hint"] == "interest" and line["flow"] > 0 and not is_liability(accounts[line["account"]])
            line["category"] = "Income" if earned else "Fees and interest"
        else:
            unsure.append(line)
    paired = match_transfers(lines, accounts, guesses, everyone)
    costs = {**rules, "text": [r for r in rules["text"] if r["category"] not in NO_COST]}
    mine = {x["id"] for x in unsure if stays_mine(x, everyone, guesses.get(x["text"], ""))}
    add_halves(lines, accounts, paired, statements, lambda x: x["id"] in mine or says_transfer(x))
    lines += close_at_zero(lines, accounts, statements, typed)
    chosen = lambda x: rules["lines"].get(x["id"]) or rule_for(x["text"], costs).get("category")  # noqa: E731
    falls = split_payments(lines, accounts, paired, {s["account"] for s in statements}, typed, chosen)
    lent = take_loans(lines, accounts, paired, guesses, chosen)
    starts = firsts(lines, accounts)
    for line in unsure:
        if line["category"]:
            continue
        account, guess = accounts[line["account"]], guesses.get(line["text"], "")
        debt = is_liability(account)
        borrowed = is_lent(line, account, line["id"] in starts) or (line["flow"] > 0 and (account["kind"] in BORROWED or (not debt and loan_money(line["text"]))))
        a_bill = line["flow"] < 0 and guess not in ("", "Income") and not OWN_MONEY.search(plain(line["text"]))
        if (says_transfer(line) and not a_bill) or borrowed or line["id"] in mine:
            line["category"] = "Transfer"
            line["flags"].append("other side not seen")
        elif line["flow"] > 0 and not debt and not sent_back(line):
            line["category"] = "Income"
            if guess != "Income":
                line["flags"].append("no rule")
        elif guess and guess != "Income":
            line["category"] = guess
        else:
            line["category"] = "Uncategorized"
            line["flags"].append("no rule")
    owner = {x["id"]: x["account"] for x in lines}
    for line in lines:
        half = paired.get(line["id"], "")  # The line in the other account, or the loan that this payment is for.
        line["other"] = half if half in accounts else owner.get(half)
        # Money that left or came in, and no other account of the user shows it.
        line["alone"] = line["category"] == "Transfer" and line["flow"] != 0 and line["id"] not in paired
    return falls, lent


def plain(text: str) -> str:
    return re.sub(r"[\W_]+", " ", text)


def says_transfer(line: dict[str, Any]) -> bool:
    return bool((CARD_MOVES if line["buys"] else TRANSFER_WORDS).search(plain(line["text"])))


def sent_back(line: dict[str, Any]) -> bool:
    """Money from a shop that comes back lowers the spending. It is not income."""
    return bool(SENT_BACK.search(line["text"])) and not TAX.search(line["text"])


def match_transfers(lines: list[dict[str, Any]], accounts: dict[str, Any], guesses: dict[str, str], everyone: dict[str, Any]) -> dict[str, str]:
    """Find the two sides of a move between the user's own accounts. The answer has the partner of each line."""
    arrived = defaultdict(list)
    for x in lines:
        x["sure"] = x["category"] == "Transfer" or says_transfer(x) or accounts[x["account"]]["kind"] in BORROWED
        # A text that says what the money was for, such as "pharmacy", is not a move.
        x["other"] = not x["sure"] and (bool(guesses.get(x["text"])) or bool(SENT_BACK.search(x["text"])))
        if x["category"] in (None, "Transfer") and x["flow"] > 0:
            arrived[x["flow"]].append(x)
    options, slow, half, told = [], [], set(), set()
    for a in lines:
        if a["category"] not in (None, "Transfer") or a["flow"] >= 0:
            continue
        for b in arrived[-a["flow"]]:
            days = days_apart(a["date"], b["date"])
            if a["account"] == b["account"] or days > SLOW_DAYS or a["with"] not in (None, b["account"]) or b["with"] not in (None, a["account"]):
                continue
            here, there = accounts[a["account"]], accounts[b["account"]]
            told_by_user = bool(a["with"] or b["with"])
            if not told_by_user and (cannot_be(a, b["account"], everyone) or cannot_be(b, a["account"], everyone)):
                continue
            said = told_by_user or bool(shown_number(a, everyone) or shown_number(b, everyone)) or named(a["text"], there) or named(b["text"], here)
            pays_card = is_liability(there) and "PAYMENT" in f"{a['text']} {b['text']}".upper()
            loan = here["kind"] in BORROWED or there["kind"] in BORROWED
            if not said and not (a["sure"] and b["sure"]) and (b["flow"] < SMALL or points_to(a["text"], a["account"], everyone) or points_to(b["text"], b["account"], everyone)):
                continue  # Equal by chance, or a text that names a third account of the user.
            if said:
                told.add((a["id"], b["id"]))
            # A text that names the other account is the best proof, also when another line has the same amount on the same day.
            row = (not said, 2 - a["sure"] - b["sure"], days, min(a["date"], b["date"]), a["id"], b["id"])
            if days > PAIR_DAYS:
                if (a["sure"] and b["sure"]) or (said and (a["sure"] or b["sure"])):
                    slow.append(row)
            elif (a["sure"] or b["sure"] or pays_card) and (said or loan or not (a["other"] or b["other"])):
                options.append(row)
                if not (said or loan or is_liability(there) or (a["sure"] and b["sure"])):
                    half.add((a["id"], b["id"]))
    options.sort()
    partner: dict[str, str] = {}
    can = defaultdict(list)
    for *_, a_id, b_id in options:
        can[a_id].append(b_id)
        if a_id not in partner and b_id not in partner:
            partner[a_id], partner[b_id] = b_id, a_id
    # With 2 equal moves in 1 week, the nearest pair can take the partner of the other one. Then change partners.
    for a_id in [i for i in can if i not in partner]:
        for b_id in can[a_id]:
            other = partner[b_id]
            clear = (other, b_id) in told  # This pair has a name, so only another pair with a name can take its place.
            free = next((i for i in can[other] if i not in partner and (not clear or (other, i) in told)), None)
            if free:
                partner |= {a_id: b_id, b_id: a_id, other: free, free: other}
                break
    for *_, a_id, b_id in sorted(slow):
        if a_id not in partner and b_id not in partner:
            partner[a_id], partner[b_id] = b_id, a_id
    for x in lines:
        if x["id"] in partner:
            unclear = x["category"] is None and not x["sure"]
            x["category"] = "Transfer"
            if unclear and ((x["id"], partner[x["id"]]) in half or (partner[x["id"]], x["id"]) in half):
                x["flags"].append(HALF_SURE)
    return partner


def month_balances(home: Home, accounts: dict[str, Any], statements: list[dict[str, Any]], lines: list[dict[str, Any]], duplicates: set[str]) -> dict[str, Any]:  # fmt: skip
    """For each month and account: the last balance that somebody saw, plus the lines after it.

    `date` is the day of that balance, and `later` is what the lines after it add."""
    seen: dict[str, dict[str, int]] = {}
    mine: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for x in lines:
        if x["category"] != "Duplicate":
            mine[x["account"]].append(x)
    for account_id, account in accounts.items():
        first = account["opening"]
        points = {first["date"]: first["amount"]}
        sheets = [s for s in statements if s["account"] == account_id and s["closing"] is not None]
        # For the same day the newer file is right: the older one can end in the middle of it.
        for s in sorted(statements, key=lambda s: (s["end"], s["start"])):
            if s["account"] == account_id and s["closing"] is not None and not (s.get("typed_balance") and in_print(s["end"], sheets)):
                points |= {d: v for d, v in s["printed"].items() if d > first["date"]}
        # The user types values until the first statement arrives. In the time of the statements, a typed value does not count.
        for typed in home.load("balances"):
            proven = sheets and min(s["start"] for s in sheets) <= typed["date"] <= max(s["end"] for s in sheets)
            if typed["account"] == account_id and typed["date"] > first["date"] and not proven:
                points[typed["date"]] = typed["amount"]
        seen[account_id] = points
    if not seen:
        return {}
    first_month = min(of(min(p)) for p in seen.values())
    last_month = max([of(max(p)) for p in seen.values()] + [of(day_shift(home.today(), -home.now().day))])
    out: dict[str, Any] = {}
    for month in between(first_month, last_month):
        row = {}
        for account_id, points in seen.items():
            days = [d for d in points if d <= last_day(month)]
            if days:
                day = max(days)
                after = sum(x["change"] for x in mine[account_id] if day < x["counts_from"] <= last_day(month))
                if accounts[account_id]["kind"] not in MARKET_KINDS and day > accounts[account_id]["opening"]["date"]:
                    after += rest_of_day([s for s in statements if s["account"] == account_id], mine[account_id], day, duplicates)
                row[account_id] = {"amount": points[day] + after, "date": day} | ({"later": after} if after else {})
        out[month] = row
    return out


def in_print(day: str, statements: list[dict[str, Any]]) -> bool:
    """Does a statement with printed balances have this day? Then a balance that the user typed for a file adds nothing."""
    return any(s["start"] <= day <= s["end"] for s in statements if not s.get("typed_balance"))


def rest_of_day(statements: list[dict[str, Any]], lines: list[dict[str, Any]], day: str, duplicates: set[str]) -> int:
    """What the printed balance of a day does not hold yet. A file can end at noon, and the next file has the afternoon."""
    source = [s for s in sorted(statements, key=lambda s: (s["end"], s["start"])) if day in s["printed"]]
    if not source:
        return 0
    if source[-1].get("typed_balance"):
        return after_download(source[-1], lines, duplicates)
    there = sum(x["change"] for x in source[-1]["lines"] if within(x["posted"], source[-1]) == day and x["id"] not in duplicates)
    return sum(x["change"] for x in lines if x["counts_from"] == day) - there


def after_download(s: dict[str, Any], lines: list[dict[str, Any]], duplicates: set[str]) -> int:
    """What changed in the days of a download after the user made it: a late purchase or a tip. An older file can have a purchase
    of the first days that this download leaves out. The balance of the bank has that one already."""
    known = [x["change"] for x in s["lines"] if x["id"] not in duplicates]
    now = [x for x in lines if s["start"] <= x["counts_from"] <= s["end"]]
    left, before = list(known), 0
    for x in now:
        if x["change"] in left:
            left.remove(x["change"])
        elif x["counts_from"] <= half_known(s) and x["sheet"][1] < s["end"]:
            before += x["change"]
    return sum(x["change"] for x in now) - sum(known) - before


def began(accounts: dict[str, Any], lent: dict[str, int]) -> dict[str, int]:
    """The accounts that did not exist before their first balance, with the money that a new loan paid out.

    A loan that starts at 0 is new, and so is a loan whose money arrived in another account. The user can say it for every account."""
    empty = {i for i, a in accounts.items() if a.get("new") or (a["kind"] in BORROWED and not a["opening"]["amount"])}
    return dict.fromkeys(empty, 0) | lent


def portfolio(accounts: dict[str, Any], lines: list[dict[str, Any]], balances: dict[str, Any], proven: set[str]) -> dict[str, Any]:
    """For each month and investment: the value, the money that went in, and the rest, which is growth.

    New money is not growth. The first value counts as money that went in, because nobody knows what
    came before it. An account with typed values shows no moves. So its growth is not known (None), until
    the user says which money went there. The same is true if a statement shows new money that no line has."""
    known = proven | {x["account"] for x in lines if x["id"].endswith(HALF)}
    out: dict[str, Any] = {}
    for month, row in balances.items():
        for i in row:
            if accounts[i]["kind"] not in PORTFOLIO_KINDS:
                continue
            value = row[i]["amount"]
            moved = sum(x["flow"] for x in lines if x["account"] == i and x["category"] == "Transfer" and x["counts_from"] <= last_day(month))
            put_in = accounts[i]["opening"]["amount"] + moved if i in known else None
            out.setdefault(month, {})[i] = {"value": value, "put_in": put_in, "growth": None if put_in is None else value - put_in}
    return out


def totals(lines: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, dict[str, Any]] = defaultdict(lambda: {"income": 0, "spending": defaultdict(int)})
    for line in lines:
        month, category = of(line["date"]), line["category"]
        if category in ("Transfer", "Value change", "Duplicate"):
            continue
        if category in ("Income", GIFT):
            out[month]["income"] += line["flow"]
        else:
            out[month]["spending"][category] -= line["flow"]
    return {m: {"income": v["income"], "spending": dict(v["spending"])} for m, v in sorted(out.items())}
