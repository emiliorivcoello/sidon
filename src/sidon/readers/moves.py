# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The money that went into an investment and out of it. New money is not growth, so a reader must not miss it.

Many statements print no transactions, only a summary: value at the start, contributions 500.00, change in value 112.00, value at
the end. Such a summary proves itself, if the start and all its rows lead to the end. Other statements list each deposit with its
day. A broker can print a table with 1 column for money out and 1 for money in: then the cash at the start and at the end proves it.
If a statement talks about deposits and Sidon cannot prove which amounts they are, it says so, and no growth is shown."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from .. import money
from ..months import day_shift
from . import pdf_reader
from .auto import CLOSES, FULL, GAP, GOES_IN, GOES_OUT, MONEY_WORDS, NEW, OLD, OPENS, SHORT, _amount
from .base import ReadError, Statement

#: These rows add up other rows, so they do not count again.
SUMS = r"(?i:\W*(?:sub ?)?(?:total|net|sum|all)\b)"
#: Such a row talks about another time, or about what can happen.
OTHER_TIME = r"(?i)\b(?:year|ytd|to date|since|lifetime|inception|limit|maximum|minimum|next|if you|pending|recurring|scheduled|last|previous|prior|rate|election|per pay|eligible|available|remaining|fees?)\b|%"
COSTS = r"(?i)\b(?:fees?|charges?|expenses|costs?|loss(?:es)?|tax(?:es)?)\b"
#: Money that comes back turns the way of a row around: a returned deposit went out. The other words say only that money moved.
BACK = r"\b(?:revers(?:al|als|ed)|returned|bounced|rejected)\b"
MOVES = rf"{GOES_IN}|{GOES_OUT}|{BACK}|\b(?:transfers?|wires?)\b"
#: The other rows in the table of a broker. They change what the account holds, and bring no new money.
TRADES = r"(?i)\b(?:buy|bought|purchases?d?|sell|sold|sales?|dividends?|divs?|interest|int|reinvest\w*|gains?|fees?|tax(?:es)?|split|redemptions?|coupons?|commissions?)\b"
#: The names of the 2 columns: money out and money in.
OUT_IN = ((r"debits?", r"credits?"), (r"withdrawals?", r"deposits?"))
#: A broker can write a deposit down some days after it was made.
LATE = 7
DAY = "|".join(form for form, _ in (*FULL, *SHORT))
Row = tuple[str, list[str], list[int]]


def _rows(text: str, currency: str) -> list[Row]:
    """Each row with an amount at its end: the words, the amounts as printed, and their values."""
    amount, out = _amount(currency).replace(r"\s?", f"{GAP}?"), []
    for row in text.splitlines():
        if found := re.fullmatch(rf"(?P<label>.*?[^\W\d_].*?)(?P<all>(?:\s+{amount})+)\s*", row):
            printed = [m[0].strip() for m in re.finditer(amount, found["all"])]
            try:
                out.append((found["label"].strip(), printed, [money.parse(t, currency) for t in printed]))
            except money.NotMoney:
                continue
    return out


def _is(label: str, words: str, more: str, less: str) -> bool:
    return bool(re.search(rf"(?i){words}", label) or (re.search(MONEY_WORDS, label) and re.search(more, label) and not re.search(less, label)))


def way(label: str) -> int:
    """1 for money that goes in, -1 for money that goes out, 2 if a row has both, 3 if the words do not say it, and 0 for each other row."""
    into, out = (bool(re.search(w, label, re.I)) for w in (GOES_IN, GOES_OUT))
    if re.search(BACK, label, re.I):
        return 3
    return 2 if into and out else into - out or (3 if re.search(MOVES, label, re.I) else 0)


def _summary(rows: list[Row], opening: int, closing: int) -> tuple[Row, Row, int, list[tuple[Row, int]]] | None:
    """The first row, the last row, the column and the rows between them with their signs, if they lead from the start to the end."""
    day_words = re.compile(rf"(?i)\b(?:balance|value)\b.*(?:{DAY})")
    for a, (label, _, values) in enumerate(rows):
        for column in [n for n, v in enumerate(values) if v == opening and (_is(label, OPENS, OLD, NEW) or day_words.search(label))]:
            for b in range(a + 1, min(a + 30, len(rows))):
                last, _, ends = rows[b]
                if len(ends) != len(values) or ends[column] != closing or not (_is(last, CLOSES, NEW, OLD) or day_words.search(last)):
                    continue
                inside = [r for r in rows[a + 1 : b] if len(r[2]) == len(values)]
                for some in (inside, [r for r in inside if not re.match(SUMS, r[0])]):
                    for by_words in (False, True):
                        signed = [(r, -abs(v) if by_words and (way(r[0]) == -1 or (not way(r[0]) and re.search(COSTS, r[0]))) else v) for r in some for v in [r[2][column]]]
                        if signed and opening + sum(v for _, v in signed) == closing:
                            return rows[a], rows[b], column, signed
    return None


def _sums(signed: list[tuple[Row, int]]) -> tuple[int, int]:
    moved = [v for r, v in signed if way(r[0])]
    return sum(v for v in moved if v > 0), -sum(v for v in moved if v < 0)


def printed_moves(path: Path, statement: Statement, currency: str) -> tuple[int, int] | None:
    """What the summary says that went in and out, or None if no summary proves itself."""
    if path.suffix.lower() != ".pdf" or statement.opening is None or statement.closing is None:
        return None
    found = _summary(_rows("\n".join(pdf_reader.page_texts(path)), currency), statement.opening, statement.closing)
    return _sums(found[3]) if found else None


def _named(rows: list[Row]) -> list[tuple[str, int]]:
    """The rows that talk about money in or out, each with its first amount that is not 0."""
    return [(label, value) for label, _, values in rows if way(label) and not re.search(OTHER_TIME, label) and (value := next((v for v in values[:1] if v), 0))]


def wrong(path: Path, statement: Statement, currency: str, spec: dict[str, Any] | None = None) -> tuple[str, bool]:
    """What is not right with the money that went in and out, or "". True: the summary proves it. False: the statement talks about
    new money, the reader finds none, and only a person can see which amounts count."""
    if path.suffix.lower() != ".pdf":
        return "", False
    show = lambda v: money.show(v, currency, True)  # noqa: E731
    lines = [x.change for x in statement.lines if x.hint in ("transfer", "payment")]
    if (sums := printed_moves(path, statement, currency)) is not None:
        if sums[0] - sums[1] == sum(lines):
            return "", False
        return (f"The summary of the statement prints {show(sums[0])} that went in and {show(-sums[1])} that went out, but the lines with the hint \"transfer\" add up to "
                f"{show(sum(lines))}. New money is not growth. Correct the reader.", True)  # fmt: skip
    if (spec or {}).get("only"):
        return ("", False) if _cash(path, spec or {}, currency) else ("The rows of the table do not lead from the cash at the start to the cash at the end. Correct the reader.", True)
    rows = _named(_rows("\n".join(pdf_reader.page_texts(path)), currency))
    if any(lines):  # The reader finds new money. Then only a row such as "Reversal" can still be missing.
        rows = [r for r in rows if way(r[0]) == 3 and abs(r[1]) not in {abs(v) for v in lines}]
    return (f"The statement has the row {rows[0][0]!r} with {show(rows[0][1])}, but the reader finds no money that went in or out. Look at the file. "
            "Until the reader finds it, Sidon shows no growth for this account.", False) if rows else ("", False)  # fmt: skip


def _label(text: str) -> str:
    """The exact words of a row, with any day in place of the day of this month."""
    parts, at = [], 0
    for m in re.finditer(DAY, text):
        parts += [re.escape(text[at : m.start()]), f"(?:{DAY})"]
        at = m.end()
    return "".join([*parts, re.escape(text[at:])])


def guesses(text: str, spec: dict[str, Any], opening: int, closing: int, currency: str) -> Iterator[dict[str, Any]]:
    """The same reader with the rows for the money that went in and out: from a list with days, or from the summary."""
    amount = _amount(currency).replace(r"\s?", f"{GAP}?")
    either = f"(?i:{MOVES})"
    more = {"hints": spec.get("hints", {}) | {MOVES: "transfer"}, "money_out": rf"^(?!.*(?:{GOES_IN})).*(?:{GOES_OUT})"}
    # The list has the day of each deposit, so it comes first. A statement for 3 months has deposits in each of them.
    for date, ways in (*FULL, *SHORT):
        for line in (rf"^\s*(?P<text>[^\d\n]*?{either}[^\d\n]*?)\s+(?:(?:{date}|-+)\s+)*(?P<date>{date})\s+(?P<amount>{amount})\s*$",
                     rf"^\s*(?P<date>{date})\s+(?P<text>[^\n]*?{either}[^\n]*?)\s+(?P<amount>{amount})\s*$"):  # fmt: skip
            if re.search(f"(?m){line}", text):
                for form in sorted(ways, key=lambda w: w != spec["date_formats"]):
                    yield spec | more | {"line": line, "date_formats": form}
    if found := _summary(_rows(text, currency), opening, closing):
        first, last, column, signed = found
        size = len(first[2])
        no_sums = "" if any(re.match(SUMS, r[0]) for r, _ in signed) else f"(?!{SUMS})"
        line = rf"^\s*{no_sums}(?P<text>[^\n]*?{either}[^\n]*?)" + "".join(rf"\s+{'(?P<amount>' if n == column else '(?:'}{amount})" for n in range(size)) + r"\s*$"
        yield spec | more | {"line": line, "sections": [{"start": rf"^\s*{_label(first[0])}\s", "stop": rf"^\s*{_label(last[0])}\s", "no_date": True}]}


def add(paths: list[Path], spec: dict[str, Any], currency: str) -> dict[str, Any] | None:
    """The reader of an investment, with its deposits and withdrawals. None if the files talk about them and nothing proves the amounts."""
    try:
        plain = [pdf_reader.read(p, spec, currency) for p in paths]
        if any(s.opening is None or s.closing is None for s in plain):
            return spec
        if not any(wrong(p, s, currency)[0] for p, s in zip(paths, plain, strict=True)):
            summary = next((g for p, s in zip(paths, plain, strict=True) for g in guesses("\n".join(pdf_reader.page_texts(p)), spec, s.opening or 0, s.closing or 0, currency) if "sections" in g), None)
            # Nothing went in or out in these files. If the summary has rows for it, the reader knows them for the next month.
            return summary if summary and _right(paths, summary, currency) else spec
    except (ReadError, money.NotMoney):
        return None
    for path, sheet in zip(paths, plain, strict=True):
        for guess in (*guesses("\n".join(pdf_reader.page_texts(path)), spec, sheet.opening or 0, sheet.closing or 0, currency), *_tables(path, spec)):
            if _right(paths, guess, currency):
                return guess
    return None


def _tables(path: Path, spec: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """The table of a broker: 1 row for each purchase and each deposit, and 2 columns for the amounts. The place of an amount says
    if the money went in or out, also for "Transfer" and "Reversal"."""
    every = pdf_reader.page_rows(path)
    for n, row in enumerate(every):
        names = [w["text"].casefold() for w in row]
        pair = next(((names.index(a), names.index(b)) for out, into in OUT_IN for a in names if re.fullmatch(out, a) for b in names if re.fullmatch(into, b)), None)
        if not pair or min(pair) == 0 or "date" not in names:
            continue
        first, second = sorted(pair)
        edges = [(row[first - 1]["x1"] + row[first]["x0"]) / 2, (row[first]["x1"] + row[second]["x0"]) / 2, (row[second]["x1"] + row[second + 1]["x0"]) / 2 if len(row) > second + 1 else 10_000]
        spans = [edges[:2], edges[1:]]
        # Another table can follow, with its columns in other places. This one ends at its sums.
        rest = every[n + 1 :]
        rows = rest[: next((k for k, r in enumerate(rest) if re.match(SUMS, r[0]["text"])), len(rest))]
        for date, ways in (*FULL, *SHORT):
            places = [found for r in rows if (found := _place(r, date))]
            if not places:
                continue
            left, right = min(p[0] for p in places) - 1, max(p[1] for p in places if p[0] - 1 <= min(q[0] for q in places) + 4) + 1
            text = [0, left] if any(w["x1"] < left for r in rows if _place(r, date) for w in r) else [right, edges[0]]
            columns = {"text": text, "date": [left, right], "down": spans[pair[0] > pair[1]], "up": spans[pair[0] < pair[1]]}
            part = {"start": f"^{re.escape(' '.join(w['text'] for w in row))}$", "stop": r"(?i)^\s*total\b"}
            for form in sorted(ways, key=lambda w: w != spec["date_formats"]):
                yield {k: v for k, v in spec.items() if k not in ("line", "rows", "money_out")} | {
                    "type": "pdf-columns", "columns": columns, "sections": [part], "date_formats": form, "hints": {MOVES: "transfer"}, "only": "transfer"}  # fmt: skip


def _place(row: list[dict[str, Any]], date: str) -> tuple[float, float] | None:
    """Where the first date of this row starts and ends."""
    for a in range(len(row)):
        for b in range(a + 1, min(a + 4, len(row)) + 1):
            if re.fullmatch(date, " ".join(w["text"] for w in row[a:b])):
                return row[a]["x0"], row[b - 1]["x1"]
    return None


def _cash(path: Path, spec: dict[str, Any], currency: str) -> bool:
    """Do all rows of the table lead from the cash at the start to the cash at the end, or to the 2 sums below the table?"""
    whole = pdf_reader.read(path, {k: v for k, v in spec.items() if k != "only"}, currency)
    rows = _rows("\n".join(pdf_reader.page_texts(path)), currency)
    if not whole.lines:
        return not any(way(label) for label, _ in _named(rows))
    if any(not x.hint and not re.search(TRADES, x.text) for x in whole.lines):
        return False  # Nobody knows what this row is.
    into, out = (sum(abs(x.change) for x in whole.lines if (x.change > 0) == up) for up in (True, False))
    sums = [out, into] if spec["columns"]["down"][0] < spec["columns"]["up"][0] else [into, out]
    cash = [v for label, _, v in rows if len(v) == 2 and re.search(r"(?i)\b(?:cash|balance|sweep|money market)\b", label)]
    return any(v == sums and re.match(SUMS, label) for label, _, v in rows) or any(b - a == into - out and (a, b) != (whole.opening, whole.closing) for a, b in cash)


def _right(paths: list[Path], spec: dict[str, Any], currency: str) -> bool:
    """Do the lines agree with the summary of each file? Without a summary, each row about new money must be a line or the sum of lines."""
    for path in paths:
        try:
            done = pdf_reader.read(path, spec, currency)
        except (ReadError, money.NotMoney, KeyError, ValueError):
            return False
        if any(not day_shift(done.start, -LATE) <= x.date <= done.end for x in done.lines):
            return False
        into, out = (sum(abs(x.change) for x in done.lines if (x.change > 0) == up) for up in (True, False))
        sums = printed_moves(path, done, currency)
        if sums is not None:
            if sums != (into, out):
                return False
            continue
        if spec.get("only"):
            if not _cash(path, spec, currency):
                return False
            continue
        known = {into, out, abs(into - out)} | {abs(x.change) for x in done.lines}
        if any(abs(v) not in known or way(label) == 3 for label, v in _named(_rows("\n".join(pdf_reader.page_texts(path)), currency))):
            return False
    return True
