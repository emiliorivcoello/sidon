# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Build a reader without a person: try the usual layouts, and keep one only if it proves itself.

A guess counts only when opening balance + all lines = closing balance, no row was left out, and no
other guess gives another result. In every other case the answer is None, and the assistant builds the reader
from the file, with the skill `statement-reader`."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from itertools import combinations, product
from pathlib import Path
from typing import Any

from .. import money
from ..months import day_shift
from . import csv_reader, pdf_reader
from .base import ReadError, Statement

MONTH = r"(?:[Jj]an|[Ff]eb|[Mm]ar|[Aa]pr|[Mm]ay|[Jj]un|[Jj]ul|[Aa]ug|[Ss]ep|[Oo]ct|[Nn]ov|[Dd]ec|JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Za-z]{0,6}"
#: A date with a year: how it looks, and the ways to read it. 2 ways mean that the file must show which one is right.
FULL = (
    (r"\d{4}-\d{2}-\d{2}", (["%Y-%m-%d"],)), (r"\d{4}/\d{2}/\d{2}", (["%Y/%m/%d"],)),
    (r"\d{1,2}/\d{1,2}/\d{4}", (["%d/%m/%Y"], ["%m/%d/%Y"])), (r"\d{1,2}/\d{1,2}/\d{2}(?!\d)", (["%d/%m/%y"], ["%m/%d/%y"])),
    (r"\d{1,2}\.\d{1,2}\.\d{4}", (["%d.%m.%Y"],)), (r"\d{1,2}\.\d{1,2}\.\d{2}(?!\d)", (["%d.%m.%y"],)),
    (r"\d{1,2}-\d{1,2}-\d{4}", (["%d-%m-%Y"], ["%m-%d-%Y"])),
    (rf"\d{{1,2}} {MONTH} \d{{4}}", (["%d %b %Y", "%d %B %Y"],)), (rf"\d{{1,2}}-{MONTH}-\d{{4}}", (["%d-%b-%Y", "%d-%B-%Y"],)),
    (rf"\d{{1,2}} {MONTH} \d{{2}}(?!\d)", (["%d %b %y", "%d %B %y"],)), (rf"\d{{1,2}}-{MONTH}-\d{{2}}(?!\d)", (["%d-%b-%y", "%d-%B-%y"],)),
    (rf"{MONTH} \d{{1,2}}, ?\d{{4}}", (["%b %d, %Y", "%B %d, %Y", "%b %d,%Y", "%B %d,%Y"],)), (rf"{MONTH} \d{{1,2}} \d{{4}}", (["%b %d %Y", "%B %d %Y"],)),
)  # fmt: skip
SHORT = (
    (r"\d{1,2}/\d{1,2}(?![\d/])", (["%d/%m"], ["%m/%d"])), (r"\d{1,2}\.\d{1,2}\.?(?![\d.])", (["%d.%m", "%d.%m."],)), (r"\d{1,2}-\d{1,2}(?![\d-])", (["%d-%m"], ["%m-%d"])),
    (rf"\d{{1,2}} {MONTH}(?! \d{{4}})", (["%d %b", "%d %B"],)), (rf"{MONTH} \d{{1,2}}(?!\d|, ?\d{{4}}| \d{{4}})", (["%b %d", "%B %d"],)),
)  # fmt: skip
UNTIL = "(?:to|until|through|thru|-|\u2013|\u2014|\\s/\\s)"
OPENS = r"(?:opening|previous|beginning|starting|start|old|prior|last statement) (?:account |statement |principal |market |total )?(?:balance|value)|(?:balance|value) (?:at|on|from) (?:the )?(?:start|beginning|last statement|previous statement)|(?:balance )?brought forward"
CLOSES = r"(?:closing|ending|end|new|current|final) (?:account |statement |principal |market |total )?(?:balance|value)|(?:balance|value) (?:at|on) (?:the )?end|(?:balance )?carried forward"
#: A bank can use other words. Then the row needs a word for money, and a word that shows which of the 2 balances it is.
MONEY_WORDS = r"(?i)\b(?:balance|value|owe|owed|owing|debt|worth|forward)\b"
OLD = r"(?i)\b(?:open\w*|start\w*|begin\w*|previous|prior|old|before|brought|first|owed|last(?! day)|earlier)\b"
NEW = r"(?i)\b(?:clos\w*|end\w*|final|new|now|today|current|carried|latest|last day|equals?)\b"
HINTS = {r"\binterest\b": "interest", r"\b(?:annual|monthly|service|late|account|overdraft|maintenance|foreign transaction|cash advance) (?:payment )?fees?\b": "fee"}
PAID = {r"^(?:online |mobile |auto(?:matic)?[- ]?|direct debit )?payment\b|\bpayment (?:received|thank you)|\bautopay\b|thank you for your payment": "payment"}


#: In an investment, a move of money is not growth.
GOES_IN = r"\b(?:contribution|deposit|transfers? in\b|employer match|rollovers? in\b|additions?\b|money (?:in|added)\b|you (?:put in|added)\b)"
GOES_OUT = r"\b(?:withdrawal|transfers? out\b|rollovers? out\b|subtractions?\b|money out\b|you (?:took out|withdrew)\b)"
MOVED = {f"{GOES_IN}|{GOES_OUT}": "transfer"}
#: A space in 1 row. A payment slip prints a date alone, and the amount 2 rows below: that is no line.
GAP = r"[^\S\n]"
START = rf"(?m:^){GAP}*"
#: A star after a date is a note, such as "the day when the payment arrived".
STAR = r"\*?"
LISTED = r"\b(?:holdings|positions|your investments|your funds|what you (?:own|hold)|your holdings|fund details|securities|assets in this account)\b"


def _amount(currency: str, spaces: bool = False) -> str:
    """How an amount looks. `spaces` is for "12 843,17". In other files, the first number can belong to the text."""
    places = money.decimals(currency)
    digits = r"(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d[\d.,']*)" if spaces else r"\d[\d.,']*"
    end = rf"[.,]\d{{{places}}}" if places else ""
    return rf"[-\u2212+(]?\s?[$\u20ac\u00a3\u00a5]?\s?[-\u2212]?{digits}{end}(?!\d)\)?(?:[-\u2212](?=\s|$))?(?:\s?(?:CR|DR)\b)?" if places else \
        r"[-\u2212+(]?\s?[\u00a5]?\s?[-\u2212]?\d{1,3}(?:,?\d{3})*(?!\d)\)?"  # fmt: skip


#: The name of a day that can stand between the words of a balance and its amount: "Ending balance on May 31, 2031".
A_DAY = "|".join([date for date, _ in FULL] + [date for date, _ in SHORT if MONTH in date])
#: The title of a part of the statement can say what its amounts do, when they have no sign.
CARD_UP, CARD_DOWN = r"purchase|charge|fee|interest|cash advance|balance transfer|debit", r"payment|credit|refund|return"
BANK_UP, BANK_DOWN = r"deposit|addition|credit|money in|paid in|received|incoming", r"withdrawal|subtraction|debit|purchase|payment|che(?:ck|que)s?\b(?! ?ing)|fee|charge|money out|paid out|outgoing"
NEUTRAL = r"transaction|activity|details|history"


#: The label of the 1 date that a bill or a statement always prints.
ITS_DATE = r"\b(?:statement|billing|bill|invoice|issue|closing|end|ending)(?: closing)? date"


def _same_order(way: list[str], ways: Iterable[list[str]]) -> list[str]:
    """The forms without a year that have the day and the month in the same order as this form with a year."""
    first = lambda form: form.index("%d") < min(form.index(m) for m in ("%m", "%b", "%B") if m in form)  # noqa: E731
    same = [form for w in ways for form in w if first(form) == first(way[0])]
    return same or [form for w in ways for form in w]


def periods(text: str) -> Iterator[dict[str, Any]]:
    """Each way to read the period: 2 dates in one row with "to" or a dash between them."""
    for (end, end_ways) in FULL:
        for start, _ in ((end, ()), *SHORT):
            pattern = rf"(?P<start>{start})\s*{UNTIL}\s*(?P<end>{end})"
            if re.search(pattern, text):
                for ways in end_ways:
                    short = [] if start == end else _same_order(ways, next(w for s, w in SHORT if s == start))
                    yield {"period": pattern, "period_formats": [*ways, *short]}
                return
    for short, short_ways in SHORT:  # "3/21 - 4/20", and the year stands only in the date of the statement.
        pattern = rf"(?<![\d/.-])(?P<start>{short})\s*{UNTIL}\s*(?P<end>{short})"
        for date, date_ways in FULL if re.search(pattern, text) else ():
            if label := re.search(rf"(?i)(?P<label>{ITS_DATE}\W{{0,3}}){date}", text):
                for ways in date_ways:
                    yield {"period": pattern, "period_formats": [*ways, *_same_order(ways, short_ways)], "near": rf"{re.escape(label['label'].rstrip())}\s*(?P<date>{date})"}
                return


def _in_row(amount: str) -> str:
    """The same amount, but its sign or its symbol does not come from the row above."""
    return amount.replace(r"\s?", rf"{GAP}?")


def _rows(text: str, date: str, amount: str) -> tuple[int, int]:
    """How many rows start with this date and end with an amount, and how many of them have a balance too."""
    amount = _in_row(amount)
    rows = re.findall(rf"(?m)^{GAP}*{date}{GAP}.*?{amount}{GAP}*$", text)
    return len(rows), sum(bool(re.search(rf"{amount}\s+{amount}\s*$", r)) for r in rows)


def _ends(text: str, amount: str, between: str = r"[^\d\n]") -> Iterator[tuple[dict[str, str], str]]:
    """Each way to read the opening and the closing balance, with the words of the closing balance.
    `between` is what can stand between the words and the amount."""

    def exact(label: str) -> str:
        # The exact words of this file, so that another row with similar words is not taken.
        words = re.escape(re.split(A_DAY, label.strip())[0].rstrip(" -\u2212+($\u20ac\u00a3\u00a5"))
        return rf"{START if label in alone else ''}{words}(?:{between})*?(?P<amount>{amount})"

    alone: set[str] = set()
    usual = [re.search(rf"(?i)(?P<label>(?:{words})(?:{between})*?){amount}", text) for words in (OPENS, CLOSES)]
    if all(usual):
        pairs = [(usual[0]["label"], usual[1]["label"])]  # type: ignore[index]
    else:
        rows = dict.fromkeys(m["label"].strip() for m in re.finditer(rf"(?P<label>[^\d\n]{{3,80}}?){amount}", text) if re.search(MONEY_WORDS, m["label"]))
        old, new = ([r for r in rows if re.search(a, r) and not re.search(b, r)] for a, b in ((OLD, NEW), (NEW, OLD)))
        pairs = [(a, b) for a in old[:4] for b in new[:4]]
        # "Previous total balance" shows what "Total balance" is. The shorter words are in both rows, so they must start the row.
        twins = [(a, b) for a in old for b in rows if a.casefold().endswith(f" {b.casefold()}")]
        alone |= {b for _, b in twins}
        pairs += twins
    for first, last in pairs:
        yield {"opening": exact(first), "closing": exact(last)}, last.strip()
        if len(re.findall(exact(last), text)) > 1:  # Each page can carry a balance forward. The last one counts.
            yield {"opening": exact(first), "closing": rf"(?s:.*){exact(last)}"}, last.strip()
            if len(re.findall(exact(first), text)) > 1:  # A card can have 2 parts, each with its balances, and then the sum of both.
                yield {"opening": rf"(?s:.*){exact(first)}", "closing": rf"(?s:.*){exact(last)}"}, last.strip()


def value_guesses(path: Path, currency: str) -> Iterator[dict[str, Any]]:
    """An investment whose 2 values have no words of their own. The names stand above 2 columns, "Opening balance Closing balance",
    or both rows have the same words and another day: "Balance as of 31 March 2031"."""
    text, amount = "\n".join(pdf_reader.page_texts(path)), _in_row(_amount(currency))
    rows, found = text.splitlines(), []
    for n, row in enumerate(rows):
        if re.search(rf"(?i)(?:{OPENS})\W+(?:{CLOSES})\W*$", row):
            two = [m for r in rows[n + 1 : n + 16] if (m := re.match(rf"\s*(?P<label>[^\d\n]*?[^\W\d_]{{3}}[^\d\n]*?){GAP}+(?P<a>{amount}){GAP}+(?P<b>{amount})(?={GAP}|$)", r))]
            if two:  # The value of everything is the largest row of the table.
                label = rf"{START}{re.escape(max(two, key=lambda m: _size(m['b'], currency))['label'])}{GAP}+"
                found.append((rf"{label}(?P<amount>{amount})", rf"{label}{amount}{GAP}+(?P<amount>{amount})"))
            break
    for date, _ in () if found else FULL:
        same: dict[str, list[str]] = {}
        for m in re.finditer(rf"(?m)^{GAP}*(?P<label>[^\d\n]*?\b(?i:balance|value)\b[^\d\n]*?)(?P<day>{date}){GAP}[^\n]*?{amount}{GAP}*$", text):
            same.setdefault(m["label"], []).append(m["day"])
        for label, days in same.items():
            if len(set(days)) > 1:
                one = rf"{START}{re.escape(label)}{date}{GAP}[^\n]*?(?P<amount>{amount}){GAP}*(?m:$)"  # The last amount is the sum of the row.
                found.append((one, rf"(?s:.*){one}"))
    for opening, closing in found:
        for period in periods(text):
            yield {"type": "pdf-text", "opening": opening, "closing": closing, "hints": HINTS | MOVED} | period | {"date_formats": period["period_formats"]}


def _size(text: str, currency: str) -> int:
    try:
        return money.parse(text, currency)
    except money.NotMoney:
        return 0


def pdf_guesses(path: Path, currency: str, debt: bool, market: bool) -> Iterator[dict[str, Any]]:
    text = "\n".join(pdf_reader.page_texts(path))
    more = {"cr_means": "minus" if debt else "plus"} if re.search(r"\d\s?(?:CR|DR)\b", text) else {}
    hints = HINTS | (PAID if debt else MOVED if market else {})
    amounts = [_amount(currency), *([_amount(currency, True)] if re.search(r"\d[ \u00a0\u202f]\d{3}[.,]\d{2}(?!\d)", text) else [])]
    for amount, (ends, last) in ((a, e) for a in amounts for e in _ends(text, a)):
        yield from _text_guesses(text, {"type": "pdf-text"} | more | ends, hints, amount, market)
        if not market and amount == amounts[0]:
            yield from _column_guesses(path, text, last, {"type": "pdf-columns"} | more | ends, hints, currency)


def _spans(cells: list[dict[str, Any]]) -> Iterator[list[list[float]]]:
    """Where each of the 2 or 3 columns of amounts starts and ends. Most banks put the amounts at the right edge, some at the left."""
    for side in ("x1", "x0"):
        edges: list[float] = []
        for place in sorted(w[side] for w in cells):
            if not edges or place - edges[-1] > 4:
                edges.append(place)
        if len(edges) in (2, 3):
            if side == "x0":
                yield [[a - 1, b - 1] for a, b in zip(edges, [*edges[1:], 10_000], strict=True)]
            else:
                left = min(w["x0"] for w in cells if w["x1"] <= edges[0] + 4) - 1
                yield [[a, b + 4] for a, b in zip([left, *(e + 4 for e in edges)], edges, strict=False)]


def _column_guesses(path: Path, text: str, last: str, base: dict[str, Any], hints: dict[str, str], currency: str) -> Iterator[dict[str, Any]]:
    """Money in and money out in 2 columns, with or without a balance. The edges of the amounts show the columns.

    Which column is which, the balances prove. A bank can print the date only on the first line of a day."""
    amount, rows = _amount(currency), pdf_reader.page_rows(path)
    for date, ways in (*FULL, *SHORT):
        dated = [(row, len(m[0].split())) for row in rows if (m := re.match(rf"{date}(?=\s)", " ".join(w["text"] for w in row))) and len(row) > len(m[0].split()) + 1]
        dated = [(row, n) for row, n in dated if re.fullmatch(amount, row[-1]["text"])]
        if not dated:
            continue
        begin = min(row[n]["x0"] for row, n in dated) - 1
        # The names of the columns stand above the first line. On each page, the table goes from there to the closing balance.
        above = [" ".join(w["text"] for w in row) for row in rows[: next(n for n, row in enumerate(rows) if row is dated[0][0])]][-3:]
        titles = [t for h in reversed(above) if len(t := re.split(r"\d", h)[0].strip(" -+$\u20ac\u00a3")) >= 4]
        sections = [*({"sections": [{"start": f"^{re.escape(t)}", "stop": re.escape(last)}]} for t in titles), {}]
        places = list(_spans([w for row, n in dated for w in row[n + 1 :] if re.fullmatch(amount, w["text"])]))
        for spans, part, order, form, period, once in product(places, sections, (("down", "up"), ("up", "down")), ways, list(periods(text)), (False, True)):
            columns = {"date": [0, begin], "text": [begin, spans[0][0]]}
            names = [*order, "balance"][: len(spans)]
            yield base | period | part | {"date_formats": form, "columns": columns | dict(zip(names, spans, strict=True)), "hints": hints,
                                          "text_continues": True} | ({"date_once_per_day": True} if once else {})  # fmt: skip


def _text_guesses(text: str, base: dict[str, Any], hints: dict[str, str], amount: str, market: bool) -> Iterator[dict[str, Any]]:
    counts = [(*_rows(text, date, amount), date, ways) for date, ways in (*FULL, *SHORT)]
    most = max(c[0] for c in counts)
    yield from _amount_first(text, base, hints, amount)
    for period in periods(text):
        if not most and market:
            yield base | period | {"date_formats": period["period_formats"]}  # Only the value at the start and at the end.
        for count, balances, date, ways in counts:
            if not count or count < most:
                continue
            second, tail = rf"(?:(?P<posted>{date})\s+)?", rf"\s+(?P<balance>{amount})" if balances == count else ""
            line = rf"^\s*(?P<date>{date})\s+{second}(?P<text>.+?)\s+(?P<amount>{amount}){tail}\s*$"
            for form, sign in product(ways, [{}, {"amount_means": "opposite"}, *([{"sign_from_balance": True}] if tail else [])]):
                yield base | period | {"date_formats": form, "line": line, "hints": hints, **sign, "rows": rf"^{GAP}*(?P<day>{date}){GAP}.*?{_in_row(amount)}{GAP}*$"}


def _amount_first(text: str, base: dict[str, Any], hints: dict[str, str], amount: str) -> Iterator[dict[str, Any]]:
    """The amount and the balance stand between the date and the text."""
    for date, ways in (*FULL, *SHORT):
        row = rf"^\s*(?P<date>{date})\s+(?P<amount>{amount})\s+(?P<balance>{amount})\s+(?P<text>\S.*?)\s*$"
        if re.search(f"(?m){row}", text):
            for period, form, sign in product(list(periods(text)), ways, ({}, {"amount_means": "opposite"}, {"sign_from_balance": True})):
                yield base | period | {"date_formats": form, "line": row, "hints": hints, **sign, "rows": rf"^{GAP}*(?P<day>{date}){GAP}+{_in_row(amount)}"}


def csv_guesses(path: Path, debt: bool) -> Iterator[dict[str, Any]]:
    try:
        spec = csv_reader.draft(path, debt)
    except ReadError:
        return
    if any(text.startswith(csv_reader.DOUBT) for text in spec.pop("unsure")):
        return
    if "balance" not in spec["columns"] or not {"date", "text"} <= set(spec["columns"]):
        return  # Without a balance, nothing in the file can prove the signs.
    if "amount" in spec["columns"]:
        spec["columns"].pop("type", None)
    for form, means in product(spec["date_formats"], ("change", "opposite")):
        yield spec | {"date_formats": [form], "amount_means": means}
        if debt:
            yield spec | {"date_formats": [form], "amount_means": means, "balance_means": "opposite"}


def _result(path: Path, spec: dict[str, Any], currency: str, today: str, market: bool) -> Statement | None:
    """The statement, if this guess reads the file and the file proves it."""
    try:
        module = csv_reader if spec["type"] == "csv" else pdf_reader
        out = module.read(path, spec, currency)
    except (ReadError, money.NotMoney, KeyError, ValueError, re.error):
        return None
    if out.opening is None or out.closing is None or out.end > today or (out.gap() and not market) or not (out.lines or market or "rows" in spec):
        return None
    if any(not day_shift(out.start, -45) <= x.date <= day_shift(out.end, 5) for x in out.lines):
        return None
    if "rows" in spec:
        usual = out.lines
        if any("line" in s for s in spec.get("sections", [])):  # A part with its own rows does not count here.
            rest = [{k: v for k, v in s.items() if k not in ("line", "no_date")} for s in spec["sections"]]
            try:
                usual = module.read(path, spec | {"sections": rest}, currency).lines
            except (ReadError, money.NotMoney):
                return None
        if sum(_counts(m["day"], spec, out) for m in re.finditer(rf"(?m){spec['rows']}", "\n".join(pdf_reader.page_texts(path)))) != len(usual):
            return None
    return out


def _counts(day: str, spec: dict[str, Any], found: Statement) -> bool:
    """Must the reader find a line on this day? A statement can also list old purchases, such as those that the user pays in parts."""
    try:
        return pdf_reader.parse_date(day, spec, found.start, found.end) >= day_shift(found.start, -45)
    except ReadError:
        return True


def build(paths: list[Path], currency: str, today: str, debt: bool, market: bool) -> dict[str, Any] | None:
    """A reader that reads every one of these files to the cent, or None."""
    first = paths[0]
    if first.suffix.lower() != ".pdf":
        return _proven(paths, csv_guesses(first, debt), currency, today, debt, market)
    found = _proven(paths, pdf_guesses(first, currency, debt, market), currency, today, debt, market)
    if market:
        from .moves import add  # It imports this module.

        # If the signs in the list prove nothing, the 2 values and the rows for new money are enough.
        values = ({k: v for k, v in g.items() if k not in ("line", "rows")} for g in pdf_guesses(first, currency, debt, market))
        found = found or _proven(paths, value_guesses(first, currency), currency, today, debt, market) or _proven(paths, values, currency, today, debt, market)
        return add(paths, found, currency) if found and "line" not in found else found
    if found:
        return found
    for last_try in (False, True):
        if found := _proven(paths, harder_guesses(paths, currency, debt, last_try), currency, today, debt, market):
            return found
    return None


def _proven(paths: list[Path], guesses: Iterator[dict[str, Any]], currency: str, today: str, debt: bool, market: bool) -> dict[str, Any] | None:
    """The guess that reads every file to the cent, if no other guess gives another result."""
    from .totals import missing_pair  # It imports this module.

    first = paths[0]
    good: list[tuple[dict[str, Any], list[Any], list[Statement]]] = []
    for spec in guesses:
        results: list[Statement] = []
        for path in paths:
            done = _result(path, spec, currency, today, market)
            if done is None:
                break
            results.append(done)
        else:
            good.append((spec, [(r.start, r.end, r.opening, r.closing, [(x.date, x.change) for x in r.lines]) for r in results], results))
    if market:
        # The value of an investment also moves without a line, so the sum proves no sign. The words do: a contribution goes in.
        good = [g for g in good if all((x.change > 0) == bool(re.search(GOES_IN, x.text, re.I)) for r in g[2] for x in r.lines if re.search(f"{GOES_IN}|{GOES_OUT}", x.text, re.I))]
    elif first.suffix.lower() == ".pdf":
        # A purchase and its refund that are both missing leave the balances right. The printed summary shows them.
        good = [g for g in good if not any(missing_pair(p, r, currency, debt) for p, r in zip(paths, g[2], strict=True))]
    if debt and first.suffix.lower() != ".pdf":
        # With every sign turned around, a file with a balance column agrees too. What a person owes is positive.
        good = [g for g in good if sum((b > 0) - (b < 0) for r in g[1] for b in r[2:4]) > 0]
    # A month without transactions is fine, but some file must have a line. Without one, nothing shows that the reader finds them.
    good = [g for g in good if market or any(r.lines for r in g[2])]
    if any(g[1] != good[0][1] for g in good):
        # 05/04/2031 to 05/05/2031 is a month in one order of day and month, and 1 day in the other order.
        good = [g for g in good if all(day_shift(r.start, 26) <= r.end <= day_shift(r.start, 35) and all(x.date >= day_shift(r.start, -7) for x in r.lines) for r in g[2])]
    if not good or any(g[1] != good[0][1] for g in good):
        return None  # No guess fits, or 2 guesses fit and give different numbers.
    out = {k: v for k, v in good[0][0].items() if k != "rows"}
    if market and first.suffix.lower() == ".pdf" and (part := _holdings(paths, out, currency)):
        out["holdings"] = part
    return out


def harder_guesses(paths: list[Path], currency: str, debt: bool, last_try: bool = False) -> Iterator[dict[str, Any]]:
    """Layouts that need more than the usual rows: amounts without a sign in parts with a title, a part for checks,
    interest without a date, more than 1 amount on a row, or only the last day of the period.

    The last try is for a file that nothing else reads: a row between the lines has no date, or a bill prints only its own date."""
    texts = ["\n".join(pdf_reader.page_texts(p)) for p in paths]
    text = texts[0]
    base: dict[str, Any] = {"type": "pdf-text", "hints": HINTS | (PAID if debt else {})}
    base |= {"cr_means": "minus" if debt else "plus"} if re.search(r"\d\s?(?:CR|DR)\b", text) else {}
    # "Shop 34 204.62" is not an amount of 34,204.62 in a file that writes "1,234.56".
    spaces = re.search(r"\d[ \u00a0\u202f]\d{3}[.,]\d{2}(?!\d)", text) and not re.search(r"\d(?:,\d{3}\.|\.\d{3},)\d{2}(?!\d)", "\n".join(texts))
    days = [*periods(text), *_last_day(text)] or [*(_bill(text) if last_try else ())]
    for amount in [_amount(currency), *([_amount(currency, True)] if spaces else [])]:
        for (ends, _), period in product(list(_ends(text, amount, rf"{A_DAY}|[^\d\n]")), days):
            if debt:
                yield from (base | ends | period | {"date_formats": period["period_formats"]} | way for way in _principal(text, amount))
            for date, ways in (*FULL, *SHORT):
                here = _in_row(amount)
                other = f"(?!{LIMITS})" if re.search(rf"(?m)^{GAP}*{date}{STAR}{GAP}{LIMITS}", "\n".join(texts)) else ""
                begin = rf"^\s*(?P<date>{date}){STAR}\s+{other}(?:(?P<posted>{date})\s+)?(?!{amount}\s+(?:{date}|{amount}))(?P<text>.+?)"
                rows = rf"^{GAP}*(?P<day>{date}){STAR}{GAP}+{other}(?!{here}{GAP}+(?:{date}|{here})).*?{here}{GAP}*$"
                if not re.search(f"(?m){rows}", "\n".join(texts)):
                    continue
                reward = r"(?:\s+\d{1,2}(?:[.,]\d+)?\s?%)?"  # Some cards print what the person gets back, in percent and in money.
                # Not each row has it: a refund brings nothing back. The amount in another currency is only on some rows too.
                tails = [rf"\s+(?P<amount>{amount})\s+(?P<balance>{amount})", rf"(?:{reward}\s+{amount})?\s+(?P<amount>{amount})", rf"\s+(?P<amount>{amount})"]
                if re.search(rf"(?m)^\s*{date}\s.*?{amount}\s+{amount}\s+{amount}\s*$", "\n".join(texts)):  # A loan: principal, interest and the full payment.
                    one = rf"(?P<amount>{amount})"
                    tails = [r"\s+" + r"\s+".join(one if n == at else amount for n in range(3)) for at in range(3)] + tails
                parts_of = [_open_parts(p, date, amount, texts) for p in _parts(texts, date, amount, debt)] if last_try else list(_parts(texts, date, amount, debt))
                for tail, parts, form in product(tails, [p for p in parts_of if p], ways):
                    for sign in [{}] if any("sign" in p for p in parts) else [{}, {"amount_means": "opposite"}]:
                        yield base | ends | period | sign | {"date_formats": form, "line": rf"{begin}{tail}\s*$", "rows": rows} | ({"sections": parts} if any(parts) else {})


#: A row of a summary in 2 blocks: the day of the payment on the left, and the credit limit on the right.
LIMITS = r".*\b(?i:credit (?:limit|line)|available credit|minimum payment)\b"


def _open_parts(parts: list[dict[str, Any]], date: str, amount: str, texts: list[str]) -> list[dict[str, Any]]:
    """The same parts, and a row without a date counts too, such as "Cash back adjustment 0.50". The balances prove it."""
    other = r"(?i:balance|total|limit|line|due|minimum|available|value|owed?|summary)"
    words = r"(?:[^\d\n]|\d{1,2}(?:[.,]\d+)?\s?%)"  # "Reward adjustment -3% 0.30"
    line = rf"^\s*(?:(?P<date>{date}){STAR}\s+(?:(?P<posted>{date})\s+)?)?(?P<text>(?(date).+?|(?![^\n]*\b{other}\b){words}*?[^\W\d_]{{3}}{words}*?))\s+(?P<amount>{amount})\s*$"
    if parts != [{}]:
        return [{"line": line, "no_date": True} | p for p in parts]
    # Without titles, the table starts under the row above its first line.
    above = [rows[n - 1] for text in texts for rows in [text.splitlines()] for n in [next((n for n, r in enumerate(rows) if re.match(rf"\s*{date}{STAR}\s.*{amount}\s*$", r)), 0)] if n]
    title = above[0].strip() if above else ""
    return [{"line": line, "no_date": True} | ({"start": rf"^\s*{re.escape(title)}\s*$"} if title and not re.search(r"\d", title) and all(a.strip() == title for a in above) else {})]


def _bill(text: str) -> Iterator[dict[str, Any]]:
    """A bill that prints only its own date covers the month before it."""
    for date, ways in FULL:
        if found := re.search(rf"(?i)(?P<label>{ITS_DATE}\W{{0,3}}){date}", text):
            for form in ways:
                yield {"period": rf"{re.escape(found['label'].rstrip())}\s*(?P<end>{date})", "period_formats": form, "days": "month"}
            return


def _last_day(text: str) -> Iterator[dict[str, Any]]:
    """The last day of the period and its number of days, when the statement does not print the first day."""
    count = re.search(r"(?i)\bdays in (?:the |this |your )?(?:billing |statement )?(?:period|cycle)\D{0,3}(?P<days>\d{2})(?!\d)", text)
    for end, ways in FULL if count else ():
        if found := re.search(rf"(?i)\b(?P<label>(?:statement |billing |account )?(?:closing|end|ending|statement) date\W{{0,3}}){end}", text):
            for form in ways:
                yield {"period": rf"{re.escape(found['label'].rstrip())}\s*(?P<end>{end})", "period_formats": form,
                       "days": rf"{re.escape(count[0][: -len(count['days'])])}(?P<days>\d{{2}})"}  # type: ignore[index]  # fmt: skip


def _principal(text: str, amount: str) -> Iterator[dict[str, Any]]:
    """A loan statement can have no transactions. The part of the payment that lowers the debt is the only change."""
    for label in dict.fromkeys(m[1] for m in re.finditer(rf"(?im)^\s*([^\d\n]*?\bprincipal\b[^\d\n]*?)\s+{amount}\s*$", text)):
        if not re.search(MONEY_WORDS, label):
            yield {"line": rf"^\s*(?P<text>{re.escape(label)})\s+(?P<amount>{amount})\s*$", "sections": [{"sign": -1, "hint": "payment", "no_date": True}]}


#: A sentence is no title, and a row about the next payment or a limit is none. The names of 2 columns are none: "Principal Interest Total".
NO_TITLE = re.compile(r"(?i)\b(?:is|are|was|were|be|has|have|can|if|will|that|which|due|limit|available|minimum)\b|[.?!;,]$")
COLUMNS = {"date", "dates", "description", "amount", "amounts", "balance", "total", "principal", "interest", "fees", "escrow", "type", "debit", "debits", "credit", "credits", "withdrawals", "deposits", "payment", "check", "number", "reference"}


def _way(title: str, debt: bool) -> int | None:
    """What the title of a part does to the balance: 1, -1, 0 if it is not clear, or None if this is no title of a part."""
    names = re.findall(r"[^\W\d_]+|&", title.casefold())
    if NO_TITLE.search(title) or len(names) > 8 or (len(names) > 1 and set(names) <= COLUMNS):
        return None
    title = re.sub(r"(?i)\b(?:credit|debit) card\b", "card", title)
    up, down = (re.search(rf"(?i)\b(?:{words})", title) for words in ((CARD_UP, CARD_DOWN) if debt else (BANK_UP, BANK_DOWN)))
    if up or down:
        return 0 if up and down else 1 if up else -1
    return 0 if re.search(rf"(?i)\b(?:{NEUTRAL})", title) else None


def _parts(texts: list[str], date: str, amount: str, debt: bool) -> Iterator[list[dict[str, Any]]]:
    """The parts of the statements that hold lines, with a sign for each part. The balances prove the signs."""
    titles: dict[str, dict[str, Any]] = {}
    ways: dict[str, int] = {}
    bare = False
    number = rf"^\s*(?P<text>\d{{3,6}})\*?\s+(?P<date>{date})\s+(?P<amount>{amount})\s*$"
    loose = rf"^\s*(?:(?P<date>{date})\s+(?:(?P<posted>{date})\s+)?)?(?P<text>(?(date).+?|[^\d\n]*?[^\W\d_]{{3}}[^\d\n]*?))\s+(?P<amount>{amount})\s*$"
    doubt: list[str] = []  # A long text can go on in the next row, and that row can look like a title: "Payment ref abc".
    for text in texts:
        title, at, seen, rows = "", 0, False, [" ".join(r.split()) for r in text.splitlines()]
        for n, row in enumerate(rows):
            way = None if re.search(r"\d", row) or len(row) < 4 else _way(row, debt)
            dated, check = re.match(rf"{date}{STAR}\s.*{amount}$", row), re.match(number, row)
            if way is not None and not re.match(r"(?i)total\b", row):
                name = re.sub(r"(?i)\s*\(?continued\)?$", "", row)
                title, at, below = name, n, next((r for r in rows[n + 1 : n + 3] if not re.match(r"(?i)date\b", r)), "")
                if re.search(r"(?i)\b(?:interest|fees?)\b", name) and re.match(loose, below) and not re.match(rf"(?i)total\b|{date}\s", below):
                    titles[name] = {"line": loose, "no_date": True}
                    ways[name] = way
            elif title and (dated or check):
                if title not in titles and seen and at > 0 and re.match(rf"{date}\s.*{amount}$", rows[at - 1]):
                    doubt.append(title)
                titles.setdefault(title, {})
                ways[title] = _way(title, debt) or 0
                if check:
                    titles[title] = {"line": number, "text": "Check"}
            elif dated and not seen:
                bare = True
            seen = seen or bool(dated or check)
    left_out = [set(some) for size in range(len(doubt) + 1) for some in combinations(doubt, size)] if len(doubt) <= 4 else [set(), set(doubt)]
    for out in left_out:
        yield from _signs({t: more for t, more in titles.items() if t not in out}, ways, bare, debt)


def _signs(titles: dict[str, dict[str, Any]], ways: dict[str, int], bare: bool, debt: bool) -> Iterator[list[dict[str, Any]]]:
    """The parts with these titles. If a title does not say its sign, each sign is possible."""
    if not titles or len(titles) > 12:
        yield [{}]
        return
    unclear = [t for t in titles if not ways[t]]
    for signs in product((None, 1, -1), repeat=len(unclear)) if len(unclear) <= 3 else [(None,) * len(unclear)]:
        sign = {t: w for t, w in ways.items() if w} | {t: w for t, w in zip(unclear, signs, strict=True) if w}
        yield [*([{}] if bare else []), *({"start": rf"(?i)^\s*{re.escape(t)}(?:\s*\(?continued\)?)?\s*$", "stop": r"(?i)^\s*total\b"}
                                           | ({"sign": sign[t]} if t in sign else {}) | _kind(t, debt) | more for t, more in titles.items())]  # fmt: skip


def _kind(title: str, debt: bool) -> dict[str, str]:
    """A part with 1 kind of lines gives each of them its hint."""
    found = [hint for words, hint in (("interest", "interest"), ("fees?", "fee"), ("payments?", "payment")) if re.search(rf"(?i)\b{words}\b", title)]
    mixed = re.search(r"(?i)\b(?:credits?|refunds?|returns?|purchases?|adjustments?|deposits?|withdrawals?)\b", title)
    return {"hint": found[0]} if len(found) == 1 and not mixed and (debt or found[0] != "payment") else {}


def _holdings(paths: list[Path], spec: dict[str, Any], currency: str) -> dict[str, str] | None:
    """The part of the statement that lists what is in the account. Its values must add up to the closing value in each file."""
    texts = ["\n".join(pdf_reader.page_texts(p)) for p in paths]
    amount = _amount(currency)
    line = rf"^\s*(?P<name>\S*[^\W\d_]{{2}}.*?)(?:\s+[-+]?[\d.,]+\s?%?)*\s+(?P<value>{amount})\s*$"
    for title in dict.fromkeys(row.strip() for row in texts[0].splitlines() if re.search(LISTED, row, re.I) and not re.search(rf"{amount}\s*$", row)):
        part = {"start": f"^\\s*{re.escape(title)}", "stop": r"(?i)^\s*(?:grand )?total\b", "line": line}
        try:
            done = [pdf_reader.read(p, spec | {"holdings": part}, currency) for p in paths]
        except (ReadError, money.NotMoney):
            continue
        if all(sum(v for _, v in s.holdings) == s.closing for s in done):
            return part
    return None
