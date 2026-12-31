# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Build the full journal from the statements, from the first day, on every run."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from itertools import accumulate
from typing import Any

from ..home import GIFT, Home, read_json, write_json
from ..months import between, day_shift, last_day, of
from ..twins import unite
from . import chart
from .change import changes
from .entry import Entry, Posting
from .halves import land
from .lenders import borrow, from_a_loan, opening_lines, raises_debt
from .loans import COST_LINE, COST_WORDS, NOT_A_COST, pay_lenders, plain
from .own import empty, ends_in, keeps, meant, rules_out
from .parts import pieces

BORROWS = ("TRANSFER", "CASH ADVANCE")  # the only words that make a purchase on a card a move
OWN_MONEY = {"TRANSFER", "CARD", "LOAN", "MORTGAGE", "SAVINGS", "RECEIVED", "CREDIT"}
WINDOW = 5
LONG_WINDOW = 10  # for a slow bank, and only when the texts leave no doubt
RETURNED = {"REFUND", "REFUNDED", "REVERSAL", "CHARGEBACK"}
OPEN_DAYS = 6  # so many days at the start of a download can miss a purchase that the bank put in the file before
TINY = 100  # below 1.00, equal amounts are often chance
MOVE_WORDS = ("TRANSFER", "PAYMENT RECEIVED", "PAYMENT THANK YOU", "THANK YOU", "AUTOPAY", "AUTO PAY",
              "CREDIT CARD PAYMENT", "CREDIT CARD PMT", "DIRECT DEBIT PAYMENT", "LOAN PAYMENT",
              "MORTGAGE PAYMENT", "STANDING ORDER TO SAVINGS")  # fmt: skip


def run(home: Home) -> dict[str, Any]:
    accounts = chart.build(home.load("accounts"))
    rulings = home.load("rules")
    by_account: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in unite([s for s in read_json(home.data / "statements.json", {}).values() if s["account"] in accounts], rulings):
        by_account[s["account"]].append(s)
    entries: list[Entry] = []
    balances = home.load("balances")
    for real in accounts.values():
        entries += open_account(real) + post_account(real, by_account[real.id], rulings)
    for e in entries:
        e.toward = e.toward if e.toward in accounts else ""  # The user can take an account out later.
    first_ideas = read_json(home.data / "guesses.json", {})
    known = chart.everyone(home.load("accounts"))
    by_ledger = {r.ledger: r for r in known.values()}
    pair_moves(entries, accounts, first_ideas, known)
    mine = {e.line for e in entries if e.kind == "open" and keeps(e, by_ledger[e.postings[0].account], known, first_ideas.get(e.text, ""))}
    entries += land(entries, accounts, by_account, lambda e, real: e.line in mine or _says_move(e, real))
    entries += empty(entries, accounts, by_account, balances)
    # The money of each move is in its account now. The rest of a new value is a change in value.
    for real in accounts.values():
        own = [e for e in entries if e.postings[0].account == real.ledger]
        entries += revalue(real, own, [b for b in balances if b["account"] == real.id], by_account[real.id])
    about_costs = {"lines": rulings["lines"], "text": [r for r in rulings["text"] if r["category"] not in NOT_A_COST]}
    ruled = lambda line, text: ruling(line, text, about_costs)  # noqa: E731
    pay_lenders(entries, accounts, {i for i, sheets in by_account.items() if sheets}, ruled)
    borrow(entries, accounts, first_ideas, ruled)
    settle(entries, accounts, first_ideas, mine)
    entries.sort(key=lambda e: (e.day, e.booked, e.line, e.text))
    result = report(entries, accounts)
    write_json(home.data / "books.json", result)
    return result


def open_account(real: chart.Real) -> list[Entry]:
    units = real.opening * real.side
    if not units:
        return []
    return [Entry(real.opening_day, real.opening_day, "Opening balance", "opening",
                  (Posting(real.ledger, units), Posting(chart.OPENING, -units)))]  # fmt: skip


def post_account(real: chart.Real, statements: list[dict[str, Any]], rulings: dict[str, Any]) -> list[Entry]:
    """Post each complete statement in full, and then the days that only another file covers. A file whose balance the user
    typed is never the first choice, because the bank can add a purchase after the download."""
    spine = best_spine([s for s in statements if s["opening"] is not None and s["closing"] is not None and not s.get("typed_balance")])
    taken = [(_booked(line, s), line, s) for s in spine for line in s["lines"]]
    done = list(spine)
    rest = [s for s in statements if not any(s is t for t in spine)]
    printed = sorted((s for s in rest if not s.get("typed_balance")), key=lambda s: (s["start"], s["end"]))
    # The newest download comes first: it has the final amount of a bill, and an older one can have the amount without the tip.
    downloads = sorted((s for s in rest if s.get("typed_balance")), key=lambda s: (s["end"], s["start"]), reverse=True)
    for s in printed + downloads:
        taken += _missing(s, done, taken)
        done.append(s)
    taken = _with_tips(taken, rulings)
    taken.sort(key=lambda t: t[0])
    entries = [post_line(real, piece, booked, s, own) for booked, line, s in _own_ids(real, taken) if booked > real.opening_day for piece, own in pieces(line, rulings)]
    return [e for e in entries if e.kind != "duplicate"]


def _with_tips(taken: list[tuple[str, dict[str, Any], dict[str, Any]]], rulings: dict[str, Any]) -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    """Use the answers of the user: 2 amounts that are 1 bill, and a tip that is in no file."""
    final, tips = rulings.get("same_bill", {}), rulings.get("tips", {})
    ids = {line["id"] for _, line, _ in taken}
    rows = [row for row in taken if not (row[1]["id"] in final and final[row[1]["id"]] in ids)]
    return rows + [(tips[x["id"]]["day"], x | {"id": f"{x['id']}+tip", "change": tips[x["id"]]["amount"]}, s) for _, x, s in rows if x["id"] in tips]


def _solid(sheet: dict[str, Any]) -> str:
    """The first day on which this file is complete, if nothing else ends it."""
    return day_shift(sheet["start"], OPEN_DAYS if sheet.get("typed_balance") else 1)


def _booked(line: dict[str, Any], sheet: dict[str, Any]) -> str:
    return min(max(line["posted"], sheet["start"]), sheet["end"])


def _missing(s: dict[str, Any], done: list[dict[str, Any]], taken: list[tuple[str, dict[str, Any], dict[str, Any]]]) -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    """What one more file knows and the files in `done` do not.

    A day in the middle of a file is complete. Its first and its last day may not be, because the
    user can download a file at any hour. On such a day only a line that is really new counts.
    """
    # Lines on complete days first: they take their match before a line that can be new.
    fresh = sorted(((_booked(x, s), x) for x in s["lines"]), key=lambda row: not _complete(row[0], s, done))
    near = [(b, x) for b, x, _ in taken if s["start"] <= b <= s["end"] or s["start"] <= x["date"] <= s["end"]]
    # Between its first and its last day, the file holds each known line, also with other dates.
    solid = _solid(s)
    inside = [solid <= min(b, x["date"]) and max(b, x["date"]) < s["end"] for b, x in near]
    likeness = [
        lambda b, x: (x["change"], b, x["date"], x["text"]), lambda b, x: (x["change"], b, x["date"]),
        lambda b, x: (x["change"], x["date"], x["text"]), lambda b, x: (x["change"], x["date"]), lambda b, x: (x["change"], b),
    ]  # fmt: skip
    known = [row for row, yes in zip(near, inside, strict=True) if yes]
    for like in (*likeness, lambda b, x: x["change"]):
        fresh, known = _cancel(fresh, known, like)
    known = [row for row, yes in zip(near, inside, strict=True) if not yes]
    for like in likeness:
        fresh, known = _cancel(fresh, known, like)
    if s.get("typed_balance"):
        fresh = _other_day(fresh, known, taken)
    return [(b, x, s) for b, x in fresh if not _complete(b, s, done)]


def _other_day(fresh: list[Any], known: list[Any], taken: list[Any]) -> list[Any]:
    """A printed statement can show the day of the purchase, and a download the day of the posting."""
    in_print = {id(x) for _, x, s in taken if not s.get("typed_balance")}
    out = list(fresh)
    for _, x in known:
        if id(x) not in in_print:
            continue
        day = date.fromisoformat(x["date"])
        twin = next((n for n, (_, y) in enumerate(out) if (y["change"], y["text"]) == (x["change"], x["text"]) and abs((date.fromisoformat(y["date"]) - day).days) <= WINDOW), None)
        if twin is not None:
            del out[twin]
    return out


def _cancel(left: list[Any], right: list[Any], likeness: Any) -> tuple[list[Any], list[Any]]:
    """Strike out pairs, one from each list, that are the same under `likeness`."""
    groups: dict[Any, tuple[list[Any], list[Any]]] = defaultdict(lambda: ([], []))
    for side, rows in enumerate((left, right)):
        for row in rows:
            groups[likeness(*row)][side].append(row)
    both = [(a[len(b):], b[len(a):]) for a, b in groups.values()]
    return [x for a, _ in both for x in a], [x for _, b in both for x in b]


def _complete(day: str, s: dict[str, Any], done: list[dict[str, Any]]) -> bool:
    for t in done:
        after_start = _solid(t) <= day or (t["start"] <= day and s["start"] >= t["start"])
        before_end = day < t["end"] or (t["end"] == day and s["end"] <= t["end"])
        if after_start and before_end:
            return True
    return False


def _own_ids(real: chart.Real, taken: list[tuple[str, dict[str, Any], dict[str, Any]]]) -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    """Equal lines on two statements share an id. A ledger line needs its own."""
    if len({line["id"] for _, line, _ in taken}) == len(taken):
        return taken
    from ..readers.base import Line, line_ids  # Slow to load, and most runs do not need it.

    fresh = line_ids(real.id, [Line(x["date"], x.get("raw", x["text"]), x["change"]) for _, x, _ in taken])
    return [(booked, {**x, "id": i}, s) for i, (booked, x, s) in zip(fresh, taken, strict=True)]


def best_spine(statements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Statements that do not overlap and together cover the most days."""
    rows = sorted(statements, key=lambda s: (s["end"], s["start"]))
    best: list[tuple[int, int, list[dict[str, Any]]]] = [(0, 0, [])]
    for i, s in enumerate(rows):
        before = next((j + 1 for j in range(i - 1, -1, -1) if rows[j]["end"] < s["start"]), 0)
        days = (date.fromisoformat(s["end"]) - date.fromisoformat(s["start"])).days + 1
        held = best[before]
        # On equal days, more statements win: 12 monthly ones instead of the yearly summary.
        best.append(max(best[i], (held[0] + days, held[1] + 1, [*held[2], s]), key=lambda b: b[:2]))
    return best[-1][2]


def post_line(real: chart.Real, line: dict[str, Any], booked: str, sheet: dict[str, Any], rulings: dict[str, Any]) -> Entry:
    units = line["change"] * real.side
    account, kind, flags = other_side(real, line, units, rulings)
    goal = _toward(line, rulings) or ""
    return Entry(line["date"], booked, line["text"], kind,
                 (Posting(real.ledger, units), Posting(account, -units)),
                 line["id"], f"{sheet['start']}/{sheet['end']}", flags, toward="" if goal == real.id else goal)  # fmt: skip


def ruling(line: str, text: str, rulings: dict[str, Any], units: int = 0) -> str | None:
    """What the user decided for this line, or for the longest words that are in its text. Money that goes to a person is never a gift that the user got."""
    category = rulings["lines"].get(line)
    if not category:
        length = 0
        for rule in rulings["text"]:
            if units < 0 and rule["category"] == GIFT:
                continue
            needle = rule["match"].casefold()
            if needle in text.casefold() and len(needle) > length:
                category, length = rule["category"], len(needle)
    return category


def _toward(line: dict[str, Any], rulings: dict[str, Any]) -> str | None:
    """The account that the user named for this line, or for the longest words that are in its text."""
    if line["id"] in rulings["lines"]:
        return rulings.get("between", {}).get(line["id"])
    fits = [r for r in rulings["text"] if r["match"].casefold() in line["text"].casefold()]
    return max(fits, key=lambda r: len(r["match"])).get("account") if fits else None


def other_side(real: chart.Real, line: dict[str, Any], units: int, rulings: dict[str, Any]) -> tuple[str, str, list[str]]:
    category = ruling(line["id"], line["text"], rulings, units)
    if category == "Duplicate":
        return chart.CLEARING, "duplicate", []
    if category == "Transfer":
        return chart.CLEARING, "move", []
    if category == "Value change":
        return chart.VALUE, "value", []
    if category == "Income":
        return chart.INCOME, "income", []
    if category == GIFT:
        return chart.GIFTS, "income", []
    if category:
        return chart.SPENDING + category, "expense", []
    if line["hint"] in ("transfer", "payment"):
        return chart.CLEARING, "move", []
    if real.market:
        return chart.VALUE, "value", []
    if line["hint"] in ("interest", "fee"):
        if line["hint"] == "interest" and units > 0 and not real.debt:
            return chart.INCOME, "income", []
        return chart.SPENDING + "Fees and interest", "expense", []  # A fee that comes back lowers the fees.
    return chart.SPENDING + chart.UNKNOWN, "open", []


def pair_moves(entries: list[Entry], accounts: dict[str, chart.Real], first_ideas: dict[str, str], everyone: dict[str, chart.Real]) -> None:
    """Send both halves of a move between own accounts through the clearing account."""
    owner = {r.ledger: r for r in accounts.values()}
    halves: dict[int, tuple[list[Entry], list[Entry]]] = defaultdict(lambda: ([], []))
    known, spent = {}, {}
    for e in entries:
        units = e.postings[0].units
        if e.kind in ("open", "move") and units:
            halves[abs(units)][units > 0].append(e)
            known[id(e)] = e.kind == "move" or _says_move(e, owner[e.postings[0].account]) or owner[e.postings[0].account].loan
            # The text says what was bought or who paid, so it takes more than an equal amount to call it a move.
            spent[id(e)] = not known[id(e)] and (first_ideas.get(e.text, "") != "" or bool(RETURNED & set(plain(e.text).split())))
    doubt: list[Entry] = []
    for outs, ins in halves.values():
        ranked, late = [], []
        for a in outs:
            for b in ins:
                gap = abs((date.fromisoformat(a.day) - date.fromisoformat(b.day)).days)
                giver, taker = owner[a.postings[0].account], owner[b.postings[0].account]
                if gap > LONG_WINDOW or giver is taker or {a.toward, taker.id} - {"", taker.id} or {b.toward, giver.id} - {"", giver.id}:
                    continue
                by_user = bool(a.toward or b.toward)
                if not by_user and (rules_out(a, giver, taker, everyone) or rules_out(b, taker, giver, everyone)):
                    continue
                signs = known[id(a)] + known[id(b)]  # How many of the 2 sides look like a move.
                told = by_user or bool(ends_in(a, giver, everyone) or ends_in(b, taker, everyone)) or _mentions(a.text, taker) or _mentions(b.text, giver)
                if signs < 2 and not told and (b.postings[0].units < TINY or meant(a.text, giver, everyone) or meant(b.text, taker, everyone)):
                    continue  # Only the amount speaks for this pair, or a text means another account.
                # A name beats every other sign, also a nearer day.
                row = (not told, -signs, gap, min(a.day, b.day), a.line, b.line, a, b)
                if gap > WINDOW:
                    if signs == 2 or (signs and told):
                        late.append(row)
                    continue
                if not signs and not (taker.debt and "payment" in f"{a.text} {b.text}".casefold()):
                    continue
                if told or giver.loan or taker.loan or not (spent[id(a)] or spent[id(b)]):
                    ranked.append(row)
        ranked.sort(key=lambda r: r[:6])
        pairs = _couple([(a, b, not no_name) for no_name, *_, a, b in ranked])
        taken = {id(e) for pair in pairs for e in pair}
        for *_, a, b in sorted(late, key=lambda r: r[:6]):
            if not taken & {id(a), id(b)}:
                pairs.append((a, b))
                taken |= {id(a), id(b)}
        for a, b in pairs:
            giver, taker = owner[a.postings[0].account], owner[b.postings[0].account]
            clear = a.toward or b.toward or giver.loan or taker.debt or _mentions(a.text, taker) or _mentions(b.text, giver)
            if known[id(a)] != known[id(b)] and not clear:
                doubt.append(b if known[id(a)] else a)
            for e in (a, b):
                e.paired = True
                if e.kind == "open":
                    e.move(e.postings[1].account, chart.CLEARING)
                    e.kind = "move"
    for e in doubt:
        e.flags.append("only the other side looks like a transfer")


def _couple(ranked: list[tuple[Entry, Entry, bool]]) -> list[tuple[Entry, Entry]]:
    """Each half gets 1 partner at most, the best pair first. A half that stays alone can take the
    partner of another half, if that one has a second choice. A pair with a name (`told`) changes only to a pair with a name."""
    source: dict[str, Entry] = {}  # the id of the line that came in, and the entry that went out
    busy: set[str] = set()
    for a, b, _ in ranked:
        if a.line not in busy and b.line not in source:
            source[b.line] = a
            busy.add(a.line)
    for a, b, _ in ranked:
        if a.line in busy:
            continue
        rival = source[b.line]
        fixed = any(told for x, y, told in ranked if x is rival and y is b)
        spare = next((y for x, y, told in ranked if x is rival and y.line not in source and told >= fixed), None)
        if spare:
            source[spare.line], source[b.line] = rival, a
            busy.add(a.line)
    return [(a, b) for a, b, _ in ranked if source.get(b.line) is a]


def _says_move(e: Entry, real: chart.Real) -> bool:
    bought = real.debt and not real.loan and e.postings[0].units < 0
    said = plain(e.text)
    # "Card payment to Example Foods" is a purchase with a debit card.
    by_card = not bought and " CARD PAYMENT " in said and " CARD PAYMENT TO " not in said and " CARD PAYMENT AT " not in said
    return by_card or any(f" {words} " in said for words in (BORROWS if bought else MOVE_WORDS))


def _mentions(text: str, real: chart.Real) -> bool:
    return any(plain(name).strip() and plain(name) in plain(text) for name in real.called)


def _from_a_shop(text: str) -> bool:
    """A refund lowers the spending. Money back from the tax office does not."""
    words = set(plain(text).split())
    return bool(words & RETURNED) and not words & {"TAX", "TAXES"}


def settle(entries: list[Entry], accounts: dict[str, chart.Real], first_ideas: dict[str, str], mine: set[str]) -> None:
    """Give each entry that is still open its final account, with a flag if nothing says what it is."""
    owner = {r.ledger: r for r in accounts.values()}
    starts = opening_lines(entries, accounts)
    for e in entries:
        if e.kind != "open":
            continue
        real, units = owner[e.postings[0].account], e.postings[0].units
        waiting = e.postings[1].account
        borrowed = raises_debt(e, real, starts) or (units > 0 and (real.loan or (not real.debt and from_a_loan(e.text))))
        idea = first_ideas.get(e.text)
        a_bill = units < 0 and idea not in (None, "", "Income") and not OWN_MONEY & set(plain(e.text).split())
        if (_says_move(e, real) and not a_bill) or borrowed or e.line in mine:
            e.move(waiting, chart.CLEARING)
            e.kind = "move"
            e.flags.append("other side not seen")
        elif units > 0 and not real.debt and not _from_a_shop(e.text):
            e.move(waiting, chart.INCOME)
            e.kind = "income"
            e.flags += [] if first_ideas.get(e.text) == "Income" else ["no rule"]
        else:
            e.kind = "expense"
            if idea in (None, "Income"):
                e.flags.append("no rule")
            else:
                e.move(waiting, chart.SPENDING + idea)


def revalue(real: chart.Real, posted: list[Entry], typed: list[dict[str, Any]],
            statements: list[dict[str, Any]]) -> list[Entry]:  # fmt: skip
    """The value of an investment or a house moves without a line. Post the difference as a
    change in value. A bank account, a card or a loan never gets this: its lines must explain it.
    A typed value stands only for days before the first statement or after the last one."""
    printed = sorted(d for s in statements if s["closing"] is not None for d in (s["start"], s["end"]))
    targets = {b["date"]: b["amount"] for b in typed if not printed or not printed[0] <= b["date"] <= printed[-1]}
    if real.market:
        for s in sorted(statements, key=lambda s: (s["end"], s["start"])):
            if s["closing"] is not None:
                targets.update(s["printed"])
    moves = sorted((e.booked, e.postings[0].units) for e in posted)
    out: list[Entry] = []
    have, n = 0, 0
    for day, amount in sorted(targets.items()):
        while n < len(moves) and moves[n][0] <= day:
            have += moves[n][1]
            n += 1
        change = amount * real.side - have
        if change and day > real.opening_day:
            out.append(Entry(day, day, "Change in value", "value",
                             (Posting(real.ledger, change), Posting(chart.VALUE, -change))))  # fmt: skip
            have += change
    return out


def report(entries: list[Entry], accounts: dict[str, chart.Real]) -> dict[str, Any]:
    if not entries and not accounts:
        return {"balances": {}, "months": {}, "changes": {}, "lines": {}, "growth": {}, "accounts": {}, "entries": [], "trial_balance": 0}
    days = [e.booked for e in entries] + [r.opening_day for r in accounts.values()]
    months = between(of(min(days)), of(max(days)))
    # The statement day decides the balance. The day of the transaction decides income and spending.
    moved: dict[str, dict[str, int]] = defaultdict(lambda: dict.fromkeys(months, 0))
    flows: dict[str, dict[str, Any]] = {}
    shown: dict[str, dict[str, int]] = defaultdict(lambda: dict.fromkeys(months, 0))
    for e in entries:
        for p in e.postings:
            moved[p.account][of(e.booked)] += p.units
            shown[chart.ONE_SIDE if p.account == chart.CLEARING and e.alone else p.account][of(e.booked)] += p.units
            if p.account in (chart.INCOME, chart.GIFTS) or p.account.startswith(chart.SPENDING):
                flow = flows.setdefault(of(e.day), {"income": 0, "spending": defaultdict(int)})
                if p.account in (chart.INCOME, chart.GIFTS):
                    flow["income"] -= p.units
                else:
                    flow["spending"][p.account.removeprefix(chart.SPENDING)] += p.units
    running = {account: dict(zip(months, accumulate(by_month.values()), strict=True)) for account, by_month in moved.items()}
    still = dict.fromkeys(months, 0)
    balances = {m: {r.id: running.get(r.ledger, still)[m] * r.side for r in accounts.values() if r.opening_day <= last_day(m)}
                for m in months}  # fmt: skip
    # Growth is everything in an investment that is not the first value and not a move of money.
    grown = {r.id: dict.fromkeys(months, 0) for r in accounts.values() if r.invested}
    owner = {r.ledger: r.id for r in accounts.values() if r.invested}
    for e in entries:
        if e.postings[0].account in owner and e.postings[1].account not in (chart.CLEARING, chart.OPENING):
            grown[owner[e.postings[0].account]][of(e.booked)] += e.postings[0].units
    growth = {i: dict(zip(months, accumulate(by_month.values()), strict=True)) for i, by_month in grown.items()}
    names = {chart.CLEARING: "Transfer", chart.LENT: "Transfer", chart.VALUE: "Value change", chart.INCOME: "Income", chart.GIFTS: GIFT}
    lines = {}
    for e in entries:
        for n, p in enumerate(e.postings[1:] if e.line else ()):  # The third posting is the cost of a loan payment.
            lines[e.line + COST_LINE * n] = {
                "account": e.postings[0].account.partition(":")[2], "date": e.day, "booked": e.booked,
                "month": of(e.day), "text": e.text + COST_WORDS * n, "flow": -p.units, "flags": [] if n else e.flags,
                "category": names.get(p.account, p.account.removeprefix(chart.SPENDING)), "alone": e.alone and not n,
            }  # fmt: skip
    return {
        "balances": balances, "months": dict(sorted(flows.items())), "changes": changes(entries, accounts, months),
        "lines": lines, "growth": growth,
        "in_transit": running.get(chart.CLEARING, still), "entries": [e.to_json() for e in entries],
        "accounts": {account: dict(zip(months, accumulate(by_month.values()), strict=True)) for account, by_month in shown.items()},
        "trial_balance": sum(p.units for e in entries for p in e.postings),
    }  # fmt: skip
