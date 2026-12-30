# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Build a reader without a person: try the usual layouts, and keep one only if it proves itself.

A guess counts only when opening balance + all lines = closing balance, no row was left out, and no
other guess gives another result. In every other case the answer is None, and Claude builds the reader
from the file, with the skill `statement-reader`."""

from __future__ import annotations

import re
from collections.abc import Iterator
from itertools import product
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
NEW = r"(?i)\b(?:clos\w*|end\w*|final|new|now|today|current|carried|latest|last day)\b"
HINTS = {r"\binterest\b": "interest", r"\b(?:annual|monthly|service|late|account|overdraft|maintenance|foreign transaction|cash advance) (?:payment )?fees?\b": "fee"}
PAID = {r"^(?:online |mobile |auto(?:matic)?[- ]?|direct debit )?payment\b|\bpayment (?:received|thank you)|\bautopay\b|thank you for your payment": "payment"}


#: In an investment, a move of money is not growth.
GOES_IN, GOES_OUT = r"\b(?:contribution|deposit|transfer in|employer match)", r"\b(?:withdrawal|transfer out)"
MOVED = {f"{GOES_IN}|{GOES_OUT}": "transfer"}
LISTED = r"\b(?:holdings|positions|your investments|your funds|what you (?:own|hold)|your holdings|fund details|securities|assets in this account)\b"


def _amount(currency: str, spaces: bool = False) -> str:
    """How an amount looks. `spaces` is for "12 843,17". In other files, the first number can belong to the text."""
    places = money.decimals(currency)
    digits = r"(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d[\d.,']*)" if spaces else r"\d[\d.,']*"
    end = rf"[.,]\d{{{places}}}" if places else ""
    return rf"[-\u2212+(]?\s?[$\u20ac\u00a3\u00a5]?\s?[-\u2212]?{digits}{end}(?!\d)\)?(?:[-\u2212](?=\s|$))?(?:\s?(?:CR|DR)\b)?" if places else \
        r"[-\u2212+(]?\s?[\u00a5]?\s?[-\u2212]?\d{1,3}(?:,?\d{3})*(?!\d)\)?"  # fmt: skip


def periods(text: str) -> Iterator[dict[str, Any]]:
    """Each way to read the period: 2 dates in one row with "to" or a dash between them."""
    for (end, end_ways) in FULL:
        for start, _ in ((end, ()), *SHORT):
            pattern = rf"(?P<start>{start})\s*{UNTIL}\s*(?P<end>{end})"
            if re.search(pattern, text):
                for ways in end_ways:
                    short = [] if start == end else [f for s, w in SHORT if s == start for form in w for f in form]
                    yield {"period": pattern, "period_formats": [*ways, *short]}
                return


def _rows(text: str, date: str, amount: str) -> tuple[int, int]:
    """How many rows start with this date and end with an amount, and how many of them have a balance too."""
    rows = re.findall(rf"(?m)^\s*{date}\s.*?{amount}\s*$", text)
    return len(rows), sum(bool(re.search(rf"{amount}\s+{amount}\s*$", r)) for r in rows)


def _ends(text: str, amount: str) -> Iterator[tuple[dict[str, str], str]]:
    """Each way to read the opening and the closing balance, with the words of the closing balance."""

    def exact(label: str) -> str:
        # The exact words of this file, so that another row with similar words is not taken.
        words = re.escape(label.strip().rstrip(" -\u2212+($\u20ac\u00a3\u00a5"))
        return rf"{words}[^\d\n]*?(?P<amount>{amount})"

    usual = [re.search(rf"(?i)(?P<label>(?:{words})[^\d\n]*?){amount}", text) for words in (OPENS, CLOSES)]
    if all(usual):
        pairs = [(usual[0]["label"], usual[1]["label"])]  # type: ignore[index]
    else:
        rows = dict.fromkeys(m["label"].strip() for m in re.finditer(rf"(?P<label>[^\d\n]{{3,80}}?){amount}", text) if re.search(MONEY_WORDS, m["label"]))
        old, new = ([r for r in rows if re.search(a, r) and not re.search(b, r)] for a, b in ((OLD, NEW), (NEW, OLD)))
        pairs = [(a, b) for a in old[:4] for b in new[:4]]
    for first, last in pairs:
        yield {"opening": exact(first), "closing": exact(last)}, last.strip()
        if len(re.findall(exact(last), text)) > 1:  # Each page can carry a balance forward. The last one counts.
            yield {"opening": exact(first), "closing": rf"(?s:.*){exact(last)}"}, last.strip()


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
                yield base | period | {"date_formats": form, "line": line, "hints": hints, **sign, "rows": rf"^\s*{date}\s.*?{amount}\s*$"}


def _amount_first(text: str, base: dict[str, Any], hints: dict[str, str], amount: str) -> Iterator[dict[str, Any]]:
    """The amount and the balance stand between the date and the text."""
    for date, ways in (*FULL, *SHORT):
        row = rf"^\s*(?P<date>{date})\s+(?P<amount>{amount})\s+(?P<balance>{amount})\s+(?P<text>\S.*?)\s*$"
        if re.search(f"(?m){row}", text):
            for period, form, sign in product(list(periods(text)), ways, ({}, {"amount_means": "opposite"}, {"sign_from_balance": True})):
                yield base | period | {"date_formats": form, "line": row, "hints": hints, **sign, "rows": rf"^\s*{date}\s+{amount}"}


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
    if out.opening is None or out.closing is None or out.end > today or (out.gap() and not market) or not (out.lines or market):
        return None
    if any(not day_shift(out.start, -45) <= x.date <= day_shift(out.end, 5) for x in out.lines):
        return None
    if "rows" in spec and len(re.findall(rf"(?m){spec['rows']}", "\n".join(pdf_reader.page_texts(path)))) != len(out.lines):
        return None
    return out


def build(paths: list[Path], currency: str, today: str, debt: bool, market: bool) -> dict[str, Any] | None:
    """A reader that reads every one of these files to the cent, or None."""
    first = paths[0]
    if first.suffix.lower() == ".pdf":
        guesses = list(pdf_guesses(first, currency, debt, market))
    else:
        guesses = list(csv_guesses(first, debt))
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
    if debt and first.suffix.lower() != ".pdf":
        # With every sign turned around, a file with a balance column agrees too. What a person owes is positive.
        good = [g for g in good if sum((b > 0) - (b < 0) for r in g[1] for b in r[2:4]) > 0]
    if not good or any(g[1] != good[0][1] for g in good):
        return None  # No guess fits, or 2 guesses fit and give different numbers.
    out = {k: v for k, v in good[0][0].items() if k != "rows"}
    if market and first.suffix.lower() == ".pdf" and (part := _holdings(paths, out, currency)):
        out["holdings"] = part
    return out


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
