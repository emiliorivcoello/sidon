# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""What a statement prints about its account: the limit, the interest rate, the payment, the payment day and the end.

Sidon takes a value only if its label says clearly what it is, and if the whole file gives 1 answer. 2 different answers
are no answer. Then the user gets the question. The words are general, and never the words of 1 company."""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

from . import money
from .months import day_shift
from .readers import ReadError, auto, pdf_reader
from .readers.dates import parse_date

#: The labels of each detail. The first list that finds a value decides, because it is the clearest one.
LABELS: dict[str, dict[str, tuple[str, ...]]] = {
    "card": {
        "limit": (r"(?:total |your |account |revolving |approved |current )?credit (?:limit|line)(?: amount)?", r"(?:total )?(?:spending|account) limit"),
        "payment": (r"(?:total |your )?minimum (?:monthly )?(?:payment|amount)(?: due| amount)?|minimum due",),
        "rate": (r"(?:standard |regular |retail )?purchases?(?: rate| apr| balance| interest rate)?", r"(?:(?:annual )?percentage rate(?: \(apr\))?|apr|(?:annual |yearly )?interest rate)(?: (?:for|on) purchases)?"),
    },
    "loan": {
        "payment": (r"(?:regular |scheduled |current |normal |your |total )?monthly (?:payment|instal+ment|repayment)(?: amount| due)?",
                    r"(?:regular|scheduled|current) (?:payment|instal+ment|repayment)(?: amount| due)?|(?:payment|instal+ment|repayment) amount(?: due)?|instal+ment", r"payment due"),
        "rate": (r"(?:(?:annual|current|nominal|yearly|your|note) )?interest rate|rate of interest", r"annual percentage rate(?: \(apr\))?|apr"),
        "ends": (r"(?:loan )?maturity(?: date)?|(?:loan|contract|term) end(?:s| date)?(?: on| in)?|end (?:date )?of (?:the |your )?(?:loan|term|contract)|final (?:payment|instal+ment|repayment)(?: date| due| on| in)*",),
    },
    "bank": {"rate": (r"(?:(?:annual|current|nominal|yearly|your|gross) )?interest rate|rate of interest", r"annual percentage yield(?: \(apy\))?(?: earned)?|apy(?: earned)?|aer")},
}  # fmt: skip
DUE = (r"(?:(?:next|minimum|your|monthly) )?payment(?: is)? due(?: date| on| by)?|due (?:date|on|by)|date due|(?:payment|pay|please pay)(?: this)? by|next payment(?: date| due| on)?|direct debit (?:date|on)",)
EVERY_MONTH = r"(?i)\b(?:due|payments?|paid|debit)\b[^.\d]{0,40}\b(?P<day>\d{1,2})(?:st|nd|rd|th) (?:day )?(?:of )?(?:each|every|the|a) month"
#: A label with one of these words in front of it is about something else.
OTHER = r"(?:available|remaining|unused|cash|advances?|over|past|last|late|previous|prior|extra|additional|daily|monthly periodic|periodic|penalty|default|missed|returned|overdue|introductory|promotional|promo|without|only|than|less|below|above|exceed\w*|if|make|made|making|no|not|new|old|increase\w*|temporary)"
NOT_A_RATE = r"(?i)\b(?:back|rewards?|points?|(?<!yield )(?<!apy )earn\w*|miles|bonus|promo\w*|introduct\w*|offers?|foreign|fees?|transfers?|advances?|penalty|default|discount|tax|margin|index|prime|until|expires?)\b"
FILL = r"(?:[^\w$\u20ac\u00a3\u00a5+-]|(?<=\s)-(?=\s)|\b(?i:is|of|on|by|was|the|your|at|in|as|a|v|f|fixed|variable|annual|apr|apy|aer|due|date|(?:mon|tue|wed|thu|fri|sat|sun)(?:day|sday|nesday|rsday|urday)?)\b)*"
PERCENT = r"(?<![\d.,])(?P<value>\d{1,2}(?:[.,]\d{1,5})?)\s?%"
MONTH_YEAR = ((rf"{auto.MONTH},? \d{{4}}", ("%b %Y", "%B %Y")), (r"(?:0?[1-9]|1[0-2])/\d{4}", ("%m/%Y",)), (r"\d{4}-(?:0[1-9]|1[0-2])", ("%Y-%m",)))

ENDS = re.compile(r"(?:ending(?: in| with)?|x{2,}|\*{2,}|\u2022{2,}|\u00b7{2,}|\.{3,}|#)[\s-]*(\d{3,4})(?!\d)", re.I)
STARTS = re.compile(rf"(?:{'|'.join(form for form, _ in (*auto.FULL, *auto.SHORT))})\s")
MONEY = re.compile(r"\d[.,]\d{2}(?!\d)")

Cell = tuple[str, float, float]  # A text and its place on the row.


def details(path: Path, account: dict[str, Any], currency: str, start: str, end: str, formats: list[str] | None = None) -> dict[str, Any]:
    """What this file says about its account, in the form of `interview.checked`. A CSV file prints nothing of this."""
    kind = {"mortgage": "loan", "other-debt": "loan"}.get(account["kind"], account["kind"])
    if path.suffix.lower() != ".pdf":
        return {}
    try:
        rows = [_cells(row) for row in pdf_reader.page_rows(path)]
    except ReadError:
        return {}
    texts = [" ".join(c[0] for c in row) for row in rows]
    out: dict[str, Any] = {"number": found} if (found := number(texts)) else {}
    for field, labels in LABELS.get(kind, {}).items():
        if kind == "bank" and "saving" not in str(account.get("details", {}).get("type", "")).casefold():
            continue
        reader = {"rate": _rate, "ends": lambda t: _month(t, end, formats)}.get(field, lambda t: _amount(t, currency))
        found = _one(rows, labels, reader, rate=field == "rate")
        if found is not None and not (field in ("limit", "payment") and found == 0 and (kind, field) != ("card", "payment")):
            out[field] = found
    if kind in ("card", "loan"):
        due = _one(rows, DUE, lambda t: _day(t, start, end, formats))
        fixed = {int(m["day"]) for t in texts for m in re.finditer(EVERY_MONTH, t)}
        if due is None and len(fixed) == 1 and 1 <= min(fixed) <= 31:
            due = fixed.pop()
        if due is not None:
            out["due_day"] = due
    return out


def number(rows: list[str]) -> str:
    """The last digits of the account number, if the rows above the first transaction print only 1 of them."""
    found = set()
    for row in rows:
        if STARTS.match(row) and MONEY.search(row):
            break
        if re.search(r"(?i)\b(?:to|from|transfers?|payments?|sent)\b", row):
            continue  # Such a row names the other account of a move.
        # A "#" or "..." can also stand in an address or before a page.
        clear = re.search(r"(?i)\b(?:account|acct|card|loan|mortgage|number|ending)\b", row)
        found |= {m[1][-4:] for m in ENDS.finditer(row) if clear or m[0][0] not in "#."}
    return found.pop() if len(found) == 1 else ""


def _cells(row: list[dict[str, Any]]) -> list[Cell]:
    """The words of a row, together where only a normal space is between them. A wide space starts a new cell."""
    out: list[Cell] = []
    for w in row:
        if out and w["x0"] - out[-1][2] <= 0.6 * (w["bottom"] - w["top"]):
            out[-1] = (f"{out[-1][0]} {w['text']}", out[-1][1], w["x1"])
        else:
            out.append((w["text"], w["x0"], w["x1"]))
    return out


def _one(rows: list[list[Cell]], labels: tuple[str, ...], reader: Any, rate: bool = False) -> Any:
    """The 1 value that the first label with a value gives. Nothing, if the file gives 2 different ones."""
    for label in labels:
        found = []
        for n, row in enumerate(rows):
            # A value on the right can belong to the next box of the page. Then the value below is another one, and Sidon takes none.
            for text in (*_after(row, label, rate), *_below(rows, n, label, rate)):
                if (value := reader(text)) is not None:
                    found.append(value)
        if found:
            return found[0] if len(set(found)) == 1 else None
    return None


def _label(label: str) -> str:
    return rf"(?i)(?<![\w-])(?:{label})(?![\w-])"


def _after(row: list[Cell], label: str, rate: bool) -> list[str]:
    """The text after the label in the same row."""
    whole = "  ".join(c[0] for c in row)
    if rate and re.search(NOT_A_RATE, whole):
        return []
    return [whole[m.end() :] for m in re.finditer(_label(label), whole) if not re.search(rf"(?i)\b{OTHER}\s*$", whole[: m.start()])]


def _below(rows: list[list[Cell]], n: int, label: str, rate: bool) -> Iterator[str]:
    """The cell under a label, in a table that prints its labels above its values. A label can have a 2nd row."""
    for text, left, right in rows[n]:
        if not re.fullmatch(rf"{_label(label)}[\s:*]*", text):
            continue
        for row in rows[n + 1 : n + 3]:
            under = [c for c in row if c[1] < right and c[2] > left]
            if len(under) != 1:
                break
            if re.search(r"\d", under[0][0]):
                if not (rate and re.search(NOT_A_RATE, " ".join(c[0] for c in row))):
                    yield under[0][0]
                break
            if not re.fullmatch(r"(?i)(?:due|date|amount|due date|\(?apr\)?|rate|payment)", under[0][0]):
                break


def _amount(text: str, currency: str) -> int | None:
    """An amount directly after the label. A single digit is a mark for a note, and 07/12 is a date."""
    sign = r"[$\u20ac\u00a3\u00a5]|[A-Z]{1,3}\$|[A-Z]{3}(?=\s?\d)"
    found = re.match(rf"{FILL}(?P<value>(?P<sign>{sign})?\s?\d{{1,3}}(?:[.,'\u00a0]\d{{3}})*(?:[.,]\d{{2}})?|(?P<bare>\d{{4,}}(?:[.,]\d{{2}})?))(?![\w/%]|[.,-]?\d)", text)
    if not found or not (found["sign"] or found["bare"] or re.search(r"[.,']\d{2,3}$", found["value"])):
        return None
    if re.fullmatch(r"\s*(?:19|20)\d\d", found["bare"] or ""):
        return None  # It can be a year.
    try:
        return abs(money.parse(found["value"].strip(), currency))
    except money.NotMoney:
        return None


def _rate(text: str) -> str | None:
    """A yearly rate. Some statements print the rate of a month or a day next to it, which is much smaller."""
    first = re.match(rf"{FILL}{PERCENT}", text)
    if not first:
        return None
    every = [float(m["value"].replace(",", ".")) for m in re.finditer(PERCENT, text)]
    top = max(every)
    if any(v != top and v > top / 9 for v in every):
        return None
    if len(every) == 1 and re.match(r"(?i) ?\(?(?:monthly|daily|(?:per|a|each) (?:month|day))\b", text[first.end() :]):
        return None
    return f"{top:.5f}".rstrip("0").rstrip(".")


def _dates(text: str, start: str, end: str, formats: list[str] | None, forms: Any = (*auto.FULL, *auto.SHORT)) -> set[str]:
    """The date directly after the label, in every way to read it."""
    out = set()
    for pattern, ways in forms:
        if not (found := re.match(rf"{FILL}(?P<value>{pattern})", text)):
            continue
        same = [w for w in ways if formats and any(f.replace("%Y", "%y").startswith(w[0].replace("%Y", "%y")[:2]) for f in formats)] if len(ways) > 1 else ways
        for way in same or ways:
            try:
                out.add(parse_date(found["value"], way, start, day_shift(end, 45)))
            except ReadError:
                continue
        return out
    return out


def _day(text: str, start: str, end: str, formats: list[str] | None) -> int | None:
    """The day of the month of a payment. The payment comes in the weeks after the statement."""
    days = {int(d[8:]) for d in _dates(text, start, end, formats) if start <= d <= day_shift(end, 62)}
    return days.pop() if len(days) == 1 else None


def _month(text: str, end: str, formats: list[str] | None) -> str | None:
    """The month in which a loan ends."""
    found = {d[:7] for d in _dates(text, end, end, formats, auto.FULL)}
    for pattern, ways in MONTH_YEAR if not found else ():
        if m := re.match(rf"{FILL}(?P<value>{pattern})(?![\d/-])", text):
            for way in ways:
                try:
                    found.add(parse_date(m["value"].replace(",", ""), [way])[:7])
                except ReadError:
                    continue
    later = {m for m in found if end[:7] < m <= f"{date.fromisoformat(end).year + 60}-12"}
    return later.pop() if len(later) == 1 else None
