# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The summary that a statement prints: payments 1,566.03, purchases 1,636.03. It finds a pair of lines that is missing.

If a purchase and its refund are both missing, the lines still lead from the opening to the closing balance. But then the
printed totals are larger than the lines. Sidon uses a summary only if it proves itself: opening balance + totals = closing
balance. A layout that Sidon does not understand gives no answer, and never a false alarm."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from .. import money
from .auto import BANK_DOWN, BANK_UP, CLOSES, MONEY_WORDS, NEW, OLD, OPENS, _amount
from .base import ReadError, Statement
from .pdf_reader import page_rows

#: A row with one of these words is about something else.
NOT_A_TOTAL = r"(?i)\b(?:limit|available|minimum|due|past|year|to date|ytd|rates?|apr|apy|average|daily|points?|rewards?|miles|number of|count|days?|if you|estimated)\b"
CARD_UP = r"purchase|charge|fee|interest|cash advance|balance transfer|debit|new activity"
CARD_DOWN = r"payment|credit|refund|return"
INTEREST_IN = r"interest (?:earned|paid|credited|received|added)|(?:earned|credit) interest"
Row = tuple[str, int]


def _pairs(path: Path, currency: str) -> list[list[Row]]:
    """The labels of each printed row with their amounts. A table can also print its labels above its amounts."""
    amount = _amount(currency)
    out: list[list[Row]] = []
    above: list[str] = []
    for words in page_rows(path):
        cells: list[tuple[str, float]] = []
        for w in words:
            if cells and w["x0"] - cells[-1][1] <= 0.6 * (w["bottom"] - w["top"]):
                cells[-1] = (f"{cells[-1][0]} {w['text']}", w["x1"])
            else:
                cells.append((w["text"], w["x1"]))
        texts = [c for c, _ in cells if re.search(r"\w", c)]
        if len(texts) >= 3 and len(texts) == len(above) and all(re.fullmatch(rf"[=\s]*{amount}", t) for t in texts):
            out.append([(label, value) for label, t in zip(above, texts, strict=True) if (value := _value(t, currency)) is not None])
        else:
            row = " ".join(c for c, _ in cells)
            found = [(m["label"], _value(m["amount"], currency)) for m in re.finditer(rf"(?P<label>[^\d]*?[A-Za-z][^\d]*?)\s*(?P<amount>{amount})(?=\s|$)", row)]
            out.append([(label, value) for label, value in found if value is not None])
        above = texts if not re.search(r"\d", "".join(texts)) else []
    return out


def _value(text: str, currency: str) -> int | None:
    try:
        return money.parse(text.strip("= "), currency)
    except money.NotMoney:
        return None


def _way(label: str, debt: bool) -> int:
    """1 if this total makes the balance larger, -1 if it makes it smaller, and 0 if the words do not say it."""
    if re.search(NOT_A_TOTAL, label):
        return 0
    ways = (CARD_UP, CARD_DOWN) if debt else (rf"{BANK_UP}|{INTEREST_IN}", BANK_DOWN)
    up, down = (bool(re.search(rf"(?i)\b(?:{w})", label)) for w in ways)
    if not debt and re.search(rf"(?i)\b(?:{INTEREST_IN})", label):
        down = False
    # "Purchases and other debits" is clear. "Payments and fees" is not.
    return up - down


def _blocks(rows: list[list[Row]], opening: int, closing: int) -> Iterator[list[Row]]:
    """The rows that can be the summary: between the 2 balances, or each row that starts with "Total"."""
    starts, ends = [], []
    flat = [(label, value) for row in rows for label, value in row]
    for n, (label, value) in enumerate(flat):
        for amount, words, more, places in ((opening, OPENS, OLD, starts), (closing, CLOSES, NEW, ends)):
            if abs(value) == abs(amount) and (re.search(rf"(?i){words}", label) or (re.search(MONEY_WORDS, label) and re.search(more, label))):
                places.append(n)
    for a in starts[:4]:
        for b in [n for n in ends if n > a][:2]:
            yield flat[a + 1 : b]
    seen: dict[Row, None] = dict.fromkeys((" ".join(label.upper().split()), value) for label, value in flat if re.match(r"(?i)\W*total\b", label))
    yield list(seen)


def printed_totals(path: Path, statement: Statement, currency: str, debt: bool) -> tuple[int, int] | None:
    """What the statement says that went in and out, if its summary leads from 1 balance to the other one."""
    if path.suffix.lower() != ".pdf" or statement.opening is None or statement.closing is None:
        return None
    try:
        rows = _pairs(path, currency)
    except ReadError:
        return None
    for block in _blocks(rows, statement.opening, statement.closing):
        parts = [(way, value) for label, value in block if (way := _way(label, debt))]
        for signed in (False, True):  # "Purchases -20.00" can mean that more came back than the user bought.
            values = [way * abs(value) if not signed or way < 0 else value for way, value in parts]
            if values and statement.opening + sum(values) == statement.closing:
                return sum(v for v in values if v > 0), -sum(v for v in values if v < 0)
    return None


def missing_pair(path: Path, statement: Statement, currency: str, debt: bool, spec: dict[str, Any] | None = None) -> str:
    """The text about lines that must be there and are not, or "". A statement can take a refund off the purchases. Then its
    totals are smaller than the lines, and that is fine."""
    if (spec or {}).get("totals") is False or statement.gap() != 0 or not (found := printed_totals(path, statement, currency, debt)):
        return ""
    up, down = (sum(abs(x.change) for x in statement.lines if (x.change > 0) == way) for way in (True, False))
    lost = found[0] - up
    if lost <= 0 or found[1] - down != lost:
        return ""
    show = lambda v: money.show(v, currency)  # noqa: E731
    more, less = ("purchases, fees and interest", "payments and credits") if debt else ("money in", "money out")
    return (f"Lines are missing. The summary of the statement prints {show(found[0])} for {more} and {show(found[1])} for {less}, but the lines add up to "
            f"{show(up)} and {show(down)}. {show(lost)} is missing on both sides, so the balances still agree.")  # fmt: skip
