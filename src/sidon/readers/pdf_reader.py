# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Read a PDF statement of any bank with a layout file that the AI assistant writes for it.

Two ways exist, and the reader file picks one:

- "pdf-text": patterns (regular expressions) on the text of the page.
- "pdf-columns": the horizontal position of each column. Use it when the page has separate
  columns for money in and money out, because the text alone does not show which is which.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import pdfplumber

from .. import money
from ..months import day_shift, month_before
from .base import Line, ReadError, Statement, first_break, hint_of, in_order, printed_ends
from .csv_reader import balance_sign, column_sign, has_amount, two_columns
from .dates import parse_date as read_date

#: Some banks hide marks for their own programs in the page: "*end*details". On the page, such a mark can touch the next date.
MARK = r"(\*(?:start|begin|end)\*[^\W\d]*)[^\S\n]*(?=\d{1,4}[/.-]\d)"
OPEN_MARK, END_MARK = re.compile(r"(?m)^\*(?:start|begin)\*(?P<name>[^\W\d_][^\d\n]{2,40}?)\s*$"), re.compile(r"(?m)^(?P<mark>\*(?:start|begin|end)\*)(?P<rest>\S.*)$")


def _mixed(row: str, names: list[str]) -> tuple[str, str] | None:
    """The mark and the text below it, if the page mixes their letters: "*end*transac0tion detail3/26" is "*end*transaction
    detail" on top of "03/26". `names` are the marks that stand alone in another row."""
    found = END_MARK.match(row)
    for name in names if found else ():
        text, extra, n = found["rest"], "", 0  # type: ignore[index]
        while n < len(name) and text and len(extra) < 3:
            if text[0] == name[n]:
                n += 1
            else:
                extra += text[0]
            text = text[1:]
        if n == len(name) and (extra or text.strip()):
            return found["mark"] + name, (extra + text).strip()  # type: ignore[index]
    return None


def _clean(texts: list[str]) -> list[str]:
    """The pages, with each hidden mark in a row of its own."""
    names = sorted({m["name"] for t in texts for m in OPEN_MARK.finditer(t)}, key=len, reverse=True)
    out = []
    for text in texts:
        rows = [(_mixed(r, names) if names and r.startswith("*") else None) or (r,) for r in text.split("\n")]
        out.append(re.sub(rf"(?m)^{MARK}", r"\1\n", "\n".join(p for r in rows for p in r)))
    return out


def parse_date(text: str, spec: dict[str, Any], start: str = "", end: str = "", formats: Any = None) -> str:
    return read_date(text, formats or spec["date_formats"], start, end, spec.get("month_names"))


def _stamp(path: Path) -> tuple[Path, int, int]:
    found = path.stat()
    return path, found.st_mtime_ns, found.st_size


def page_texts(path: Path) -> list[str]:
    return _texts(*_stamp(path))


@lru_cache(maxsize=64)
def _texts(path: Path, changed: int, size: int) -> list[str]:
    """The search for a reader opens the same file many times, so the text of an unchanged file stays in memory."""
    try:
        with pdfplumber.open(path) as pdf:
            texts = _clean([page.extract_text() or "" for page in pdf.pages])
    except Exception as exc:
        name = type(exc).__name__
        if "Password" in name or "password" in str(exc).lower():
            raise ReadError("The PDF has a password. Open it, save a copy without a password, and add the copy.") from exc
        raise ReadError(f"The PDF is damaged and cannot be opened ({name}). Download it again.") from exc
    if not "".join(texts).strip():
        raise ReadError("The PDF is a picture (a scan) and has no text. Download the original PDF or a CSV file from the bank's site.")
    return texts


def page_rows(path: Path, tolerance: float = 3) -> list[list[dict[str, Any]]]:
    """Words of each printed row, from left to right, with their positions."""
    page_texts(path)
    return _words(*_stamp(path), tolerance)


@lru_cache(maxsize=64)
def _words(path: Path, changed: int, size: int, tolerance: float) -> list[list[dict[str, Any]]]:
    out = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            rows: list[list[dict[str, Any]]] = []
            for word in sorted(page.extract_words(), key=lambda w: (w["top"], w["x0"])):
                if rows and abs(rows[-1][0]["top"] - word["top"]) <= tolerance:
                    rows[-1].append(word)
                else:
                    rows.append([word])
            out += [part for row in rows for part in _without_mark(sorted(row, key=lambda w: w["x0"]))]
    return out


def _without_mark(row: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """The mark and the rest of the row, as 2 rows. The first word can hold both."""
    first = row[0]
    if mark := re.match(MARK, first["text"]):
        left = first["x0"] + (first["x1"] - first["x0"]) * mark.end() / len(first["text"])
        return [[first | {"text": mark[1], "x1": left}], [first | {"text": first["text"][mark.end() :], "x0": left}, *row[1:]]]
    return [row[:1], row[1:]] if len(row) > 1 and re.match(MARK, f"{first['text']} {row[1]['text']}") else [row]


def read(path: Path, spec: dict[str, Any], currency: str) -> Statement:
    text = "\n".join(page_texts(path))
    start, end = _period(text, spec)
    opening = _printed(text, spec, "opening", currency)
    closing = _printed(text, spec, "closing", currency)
    found = _column_lines(path, spec, currency, start, end) if spec["type"] == "pdf-columns" else _text_lines(text, spec, currency)
    lines = _lines(found, spec, currency, start, end)
    if spec.get("only"):  # The table has purchases of shares too, and only the new money counts.
        lines = [x for x in lines if x.hint == spec["only"]]
    if first_break(lines, opening):
        lines = in_order(lines, opening)
    if day := first_break(lines, opening):
        raise ReadError(f"The printed balance does not follow the amounts at {day}. A line is missing or a sign is wrong.")
    first, last = printed_ends(lines)
    statement = Statement(start, end, lines, first if opening is None else opening, last if closing is None else closing, guess=spec.get("days") == "month")
    if not lines:
        statement.notes.append("The statement has no lines.")
    if spec.get("holdings"):
        statement.holdings = _holdings(text, spec, currency)
    return statement


def _holdings(text: str, spec: dict[str, Any], currency: str) -> list[tuple[str, int]]:
    """What an investment account holds on the last day. The same name on 2 rows counts as 1 holding."""
    part = spec["holdings"]
    found: dict[str, int] = {}
    for row, _ in _between(text.splitlines(), {"sections": [part]}, str):
        if match := re.search(part["line"], row):
            name = " ".join(match["name"].split())
            found[name] = found.get(name, 0) + _amount(match["value"], spec, currency)
    if not found:
        raise ReadError("The holdings are not where the reader looks for them.")
    return list(found.items())


def _period(text: str, spec: dict[str, Any]) -> tuple[str, str]:
    found = re.search(spec["period"], text)
    if not found:
        raise ReadError("The statement period is not where the reader looks for it.")
    formats, near = spec.get("period_formats"), ""
    if spec.get("near"):  # "21 Mar - 20 Apr" has no year. Another date of the file shows it.
        if not (other := re.search(spec["near"], text)):
            raise ReadError("The date that shows the year is not where the reader looks for it.")
        near = parse_date(other["date"], spec, formats=formats)
    end = parse_date(found["end"], spec, near, near, formats)
    if spec.get("days") == "month":  # Some bills print only their own date. They cover the month before it.
        return day_shift(month_before(end), 1), end
    if spec.get("days"):  # Some cards print only the last day, and how many days the period has.
        count = re.search(spec["days"], text)
        if not count:
            raise ReadError("The number of days in the period is not where the reader looks for it.")
        return day_shift(end, 1 - int(count["days"])), end
    start = parse_date(found["start"], spec, end, end, formats)
    if start > end and not _has_year(found["start"], spec, formats):  # "20 Dec - 19 Jan 2031": the start is in the year before.
        start = f"{int(start[:4]) - 1}{start[4:]}"
    if start > end:
        raise ReadError(f"The period starts on {start}, after it ends on {end}. The date format of the reader is wrong.")
    return start, end


def _has_year(text: str, spec: dict[str, Any], formats: Any) -> bool:
    try:
        return bool(parse_date(text, spec, formats=formats))
    except ReadError:
        return False


def _printed(text: str, spec: dict[str, Any], which: str, currency: str) -> int | None:
    if not spec.get(which):
        return None
    found = re.search(spec[which], text)
    if not found:
        raise ReadError(f"The {which} balance is not where the reader looks for it.")
    return balance_sign(spec) * _amount(found["amount"], spec, currency)


def _amount(text: str, spec: dict[str, Any], currency: str) -> int:
    return money.parse(text, currency, spec.get("decimal"), spec.get("cr_means"))


def _between(rows: list[Any], spec: dict[str, Any], as_text: Any) -> list[tuple[Any, dict[str, Any]]]:
    """Rows inside the sections of the statement that hold lines, with the rules of the section."""
    sections = spec.get("sections") or [{"start": spec.get("start_after"), "stop": spec.get("stop_at")}]
    out = []
    active: dict[str, Any] | None = next((s for s in sections if not s.get("start")), None)
    for row in rows:
        text = as_text(row)
        opened = next((s for s in sections if s.get("start") and re.search(s["start"], text)), None)
        if opened:
            active = opened
            continue
        if active is not None and active.get("stop") and re.search(active["stop"], text):
            active = None
        if active is not None:
            out.append((row, active))
    return out


#: The parts of a printed line, its amount, and the rules of its section.
Found = tuple[dict[str, Any], int, dict[str, Any]]


def _text_lines(text: str, spec: dict[str, Any], currency: str) -> list[Found]:
    if not spec.get("line"):  # A statement that shows only the value at the start and at the end.
        return []
    out: list[Found] = []
    balance = _printed(text, spec, "opening", currency) if spec.get("sign_from_balance") else None
    for row, section in _between(text.splitlines(), spec, str):
        match = re.search(section.get("line") or spec["line"], row)
        if not match:
            if spec.get("text_continues") and out and row.strip():
                out[-1][0]["text"] = f"{out[-1][0].get('text') or ''} {row.strip()}"
            continue
        parts = match.groupdict()
        value = _amount(parts["amount"], spec, currency)
        if section.get("no_date") and not parts.get("date") and not value:
            continue  # "Interest on cash advances 0.00" is not a transaction.
        if section.get("text"):
            parts["text"] = f"{section['text']} {parts.get('text') or ''}"
        if spec.get("sign_from_balance"):
            if balance is None or not parts.get("balance"):
                raise ReadError(f'"sign_from_balance" needs "opening" in the reader and a balance on each line. See {row.strip()!r}.')
            printed = balance_sign(spec) * _amount(parts["balance"], spec, currency)
            value = abs(value) if printed >= balance else -abs(value)
            balance = printed
        out.append((parts, value, section))
    return out


def _column_lines(path: Path, spec: dict[str, Any], currency: str, start: str, end: str) -> list[Found]:
    columns = spec["columns"]
    found: list[tuple[dict[str, Any], dict[str, Any]]] = []
    rows = page_rows(path, spec.get("row_tolerance", 3))
    for row, section in _between(rows, spec, lambda r: " ".join(w["text"] for w in r)):
        cells = {name: "" for name in columns}
        for word in row:
            middle = (word["x0"] + word["x1"]) / 2
            for name, (left, right) in columns.items():
                if left <= middle < right:
                    cells[name] = (cells[name] + " " + word["text"]).strip()
        amounts = any(has_amount(cells.get(c)) for c in ("up", "down", "amount"))
        if not cells["date"]:
            if amounts and spec.get("date_once_per_day"):
                found.append((cells, section))
            elif spec.get("text_continues") and found and cells.get("text") and not amounts:
                found[-1][0]["text"] += " " + cells["text"]
            continue
        try:
            parse_date(cells["date"], spec, start, end)
        except ReadError:
            continue
        if amounts:
            found.append((cells, section))
    signs = {way: column_sign([cells.get(way, "") for cells, _ in found], currency, spec) for way in ("up", "down")}
    out = []
    for cells, section in found:
        if has_amount(cells.get("amount")):
            value = _amount(cells["amount"], spec, currency)
        else:
            value = two_columns(cells.get("up", ""), cells.get("down", ""), currency, spec, signs)
        out.append((cells, value, section))
    return out


def _lines(found: list[Found], spec: dict[str, Any], currency: str, start: str, end: str) -> list[Line]:
    #: The largest amount of each section. If every amount of a section has a minus, the minus says nothing new.
    top: dict[int, int] = {}
    for _, value, section in found:
        top[id(section)] = max(value, top.get(id(section), value))
    out: list[Line] = []
    for parts, value, section in found:
        if section.get("sign") in (1, -1):
            value *= section["sign"] * (1 if top[id(section)] > 0 else -1)
        elif spec.get("amount_means") == "opposite":
            value = -value
        text = " ".join((parts.get("text") or "").split())
        if spec.get("money_out") and re.search(spec["money_out"], text, re.I):  # "Withdrawals 50.00" goes out, also without a minus.
            value = -abs(value)
        hint = hint_of(text, spec, section.get("hint", ""))
        if parts.get("date"):
            day = parse_date(parts["date"], spec, start, end)
        elif section.get("no_date"):  # Interest and fees often have no date. They belong to the last day of the period.
            day = end
        elif out:  # Many banks print the date only on the first line of a day.
            day = out[-1].date
        else:
            raise ReadError(f"The first line has no date: {text!r}.")
        posted = parse_date(parts["posted"], spec, start, end) if parts.get("posted") else ""
        printed = balance_sign(spec) * _amount(parts["balance"], spec, currency) if has_amount(parts.get("balance")) else None
        out.append(Line(day, text, value, posted, hint, printed))
    return out
