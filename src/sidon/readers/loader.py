# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Find the reader for a file. Readers live in the user's folder, never in Sidon."""

from __future__ import annotations

import re
import sys
import types
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

from .. import money
from ..home import Home, SidonError, read_json
from . import csv_reader, pdf_reader
from .base import ReadError, Statement
from .numbers import numbers

TYPES = {"csv": csv_reader, "pdf-text": pdf_reader, "pdf-columns": pdf_reader}
#: These hold a list. One text alone means a list with one text.
LISTS = ("detect", "ignore", "date_formats", "period_formats")

#: Every option that a reader can have. A wrong name would do nothing, and nobody would see it.
OPTIONS = {"id", "account", "type", "detect", "date_formats", "month_names", "decimal", "amount_means", "balance_means", "cr_means", "shares_file", "hints", "columns"}
CSV_ONLY = {"types", "skip_rows", "header", "delimiter", "encoding", "ignore"}
PDF_ONLY = {"period", "period_formats", "days", "opening", "closing", "line", "sections", "start_after", "stop_at", "text_continues", "sign_from_balance", "holdings",
            "date_once_per_day", "row_tolerance", "totals", "near", "number", "money_out", "only"}  # fmt: skip


def load_readers(home: Home) -> dict[str, dict[str, Any]]:
    out = {}
    for path in sorted(home.readers.glob("*.json")):
        spec = read_json(path)
        if not isinstance(spec, dict) or not all(isinstance(spec.get(k), str) for k in ("type", "account")):
            raise SidonError(f'The reader {path.name} needs "type" and "account". Correct this file: {path}')
        spec |= {k: [spec[k]] for k in LISTS if isinstance(spec.get(k), str)}
        out[path.stem] = spec | {"id": path.stem}
    return out


def head(path: Path, encoding: str | None = None) -> str:
    """The text that identifies a statement layout."""
    if path.suffix.lower() == ".pdf":
        return "\n".join(pdf_reader.page_texts(path))
    text = csv_reader.decode(path.read_bytes(), encoding)[:4000]
    if not text.strip():
        raise ReadError("The file is empty. Export the statement again.")
    return text


def find_reader(home: Home, path: Path, account: str | None = None) -> dict[str, Any] | None:
    return next(iter(find_readers(home, path, account)), None)


def find_readers(home: Home, path: Path, account: str | None = None) -> list[dict[str, Any]]:
    """The reader whose `detect` texts are all in the file, or an empty list.

    A bank statement can name the user's card, so the text of one layout can appear in another.
    When more than one reader fits, only a reader that also reads the file to the cent counts.
    Some banks print 2 accounts in 1 file. Then each account has its own reader, all with "shares_file"."""
    kind = "pdf" if path.suffix.lower() == ".pdf" else "csv"

    @cache
    def printed() -> list[str]:
        return numbers([" ".join(r.split()) for r in "\n".join(pdf_reader.page_texts(path)).splitlines()], 99)

    @cache
    def text(encoding: str | None) -> str:
        try:
            return " ".join(head(path, encoding).split())
        except ReadError:
            return ""

    def fits(spec: dict[str, Any]) -> bool:
        wanted = [" ".join(str(d).split()) for d in spec.get("detect") or []]
        return (any(wanted) and spec["type"].split("-")[0] in (kind, "python") and account in (None, spec["account"])
                and all(d in text(spec.get("encoding")) for d in wanted) and (kind != "pdf" or not spec.get("number") or any(n.endswith(str(spec["number"])) for n in printed())))  # fmt: skip

    found = [spec for spec in load_readers(home).values() if fits(spec)]
    # 2 accounts can have the same last 4 digits. Then the reader that knows more digits of this number is right.
    marks = [str(s.get("number") or "") for s in found]
    found = [s for s, mark in zip(found, marks, strict=True) if not any(mark and other != mark and other.endswith(mark) for other in marks)]
    if kind == "csv" and len(found) > 1:
        # A bank can have a short and a long form, and the short names of the columns start the long ones. The exact row counts.
        rows = {" ".join(r.split()) for r in head(path).splitlines()[:40]}
        found = [s for s in found if any(" ".join(str(d).split()) in rows for d in s["detect"])] or found
    if not found:
        head(path)  # It raises an error with the cause when nobody can read the file, such as a scan.
    if len(found) > 1 and all(s.get("shares_file") for s in found) and len({s["account"] for s in found}) == len(found):
        return found
    if len(found) > 1:
        names = ", ".join(s["id"] for s in found)
        found = [spec for spec in found if _proves(home, path, spec)]
        if len(found) != 1:
            raise ReadError(f'More than one reader fits this file ({names}). Make their "detect" texts more exact. '
                            "If the files look the same, name the account: `sidon read FILE --account ID`.")  # fmt: skip
    return found


def _proves(home: Home, path: Path, spec: dict[str, Any]) -> bool:
    try:
        return read_with(home, path, spec).gap() == 0
    except (ReadError, money.NotMoney):
        return False


def read_with(home: Home, path: Path, spec: dict[str, Any]) -> Statement:
    if spec["type"] == "python":
        return _read_python(home, path, spec)
    if spec["type"] not in TYPES:
        raise ReadError(f"The reader {spec['id']} has an unknown type {spec['type']!r}.")
    if wrong := sorted(set(spec) - OPTIONS - (CSV_ONLY if spec["type"] == "csv" else PDF_ONLY)):
        raise ReadError(f"The reader {spec['id']} has an option that does nothing for the type {spec['type']}: {', '.join(wrong)}. Correct its name or take it out.")
    try:
        return TYPES[spec["type"]].read(path, spec, home.currency)
    except money.NotMoney as exc:
        raise ReadError(f"An amount cannot be read: {exc}") from exc
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, re.error) as exc:
        raise ReadError(f"The reader {spec['id']} is not complete or has a wrong part: {exc!r}. Correct the reader.") from exc


def _read_python(home: Home, path: Path, spec: dict[str, Any]) -> Statement:
    """For a layout that the reader file cannot describe: `read(path, currency)` in a .py file."""
    file = home.readers / f"{spec['id']}.py"
    if not file.exists():
        raise ReadError(f"The reader file {file.name} is missing.")
    module = types.ModuleType(f"sidon_reader_{spec['id'].replace('-', '_')}")
    module.__file__ = str(file)
    sys.modules[module.__name__] = module  # A dataclass in the file needs this.
    try:
        # No import, so an old compiled copy never runs in place of a new text.
        # It is a reader that the assistant wrote for this user, in the folder of this user. An update never brings one.
        exec(compile(file.read_text(encoding="utf-8"), str(file), "exec"), module.__dict__)  # nosec B102
        statement = module.read(path, home.currency)
    except ReadError:
        raise
    except (Exception, SystemExit) as exc:
        raise ReadError(f"The reader file {file.name} stopped with an error: {type(exc).__name__}: {exc}. Correct the reader.") from exc
    if why := _wrong(statement):
        raise ReadError(f"The reader file {file.name} gives a wrong result: {why}. Correct the reader.")
    return statement


def _wrong(statement: Any) -> str:
    """What is not right in the result of a python reader, or ""."""
    if not isinstance(statement, Statement):
        return f"`read` must give a Statement, and it gives {type(statement).__name__}"
    amounts = [statement.opening, statement.closing, *(x.balance for x in statement.lines)]
    if any(type(v) is not int for v in [v for v in amounts if v is not None] + [x.change for x in statement.lines]):
        return "every amount must be a whole number of the smallest unit"
    for day in [statement.start, statement.end, *(d for x in statement.lines for d in (x.date, x.posted or x.date))]:
        try:
            good = date.fromisoformat(day).isoformat() == day
        except (TypeError, ValueError):
            good = False
        if not good:
            return f"{day!r} is not a date in the form YYYY-MM-DD"
    if statement.start > statement.end:
        return "the period starts after it ends"
    return ""
