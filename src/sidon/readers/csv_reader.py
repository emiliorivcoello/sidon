# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Read a CSV export of any bank. The reader file says which column is which."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterator
from itertools import pairwise, permutations
from pathlib import Path
from typing import Any

from .. import money
from .base import Line, ReadError, Statement, first_break, hint_of, in_order, printed_ends
from .dates import parse_date

DATE_NAMES = ("transaction date", "date", "posting date", "posted date", "value date", "booking date")
TEXT_NAMES = ("description", "details", "payee", "merchant", "narrative", "text", "memo", "name")
AMOUNT_NAMES = ("amount", "value", "transaction amount")
OUT_NAMES = ("debit", "money out", "withdrawal", "withdrawals", "paid out", "charge")
IN_NAMES = ("credit", "money in", "deposit", "deposits", "paid in", "payment")
BALANCE_NAMES = ("balance", "running balance", "balance after", "closing balance")
TYPE_NAMES = ("type", "transaction type", "debit/credit", "dr/cr")
CURRENCY_NAMES = ("currency", "currency code")
#: The category that the bank gives to a purchase.
KIND_NAMES = ("category", "merchant category", "spending category", "merchant category description")
NAMES = {*DATE_NAMES, *TEXT_NAMES, *AMOUNT_NAMES, *OUT_NAMES, *IN_NAMES, *BALANCE_NAMES}
DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d", "%Y-%m-%d %H:%M:%S", "%d.%m.%Y", "%d.%m.%y", "%d %b %Y", "%d-%b-%Y", "%b %d, %Y",
                "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%m-%d-%Y", "%d/%m/%y", "%m/%d/%y")  # fmt: skip
DOUBT = "The oldest line can go the other way than the lines after it, and no number in the file shows it."
#: What a card says about its payments, and the words for the direction of an amount without a sign. The other words are not certain.
PAID = re.compile(r"(?i)\bpayment\b.*\bthank(?: you|s)\b|\bthank you\b.*\bpayment\b|\b(?:auto ?pay|online|mobile|web|electronic) payment\b|\bpayment received\b")
CARD_WORDS = {"purchase": "up", "sale": "up", "debit": "up", "cash advance": "up", "fee": "up fee", "interest": "up interest", "payment": "down payment", "credit": "down", "refund": "down", "return": "down"}
BANK_WORDS = {"debit": "down", "withdrawal": "down", "credit": "up", "deposit": "up", "fee": "down fee"}
#: The key of the cells after the last column of the header.
EXTRA = ""


def decode(raw: bytes, encoding: str | None = None) -> str:
    """The text of a file. Banks use several encodings. "encoding" in the reader names a rare one."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        ways = ["utf-16"]
    elif raw[1:2] == b"\0":
        ways = ["utf-16-le"]
    elif raw[:1] == b"\0":
        ways = ["utf-16-be"]
    else:
        ways = [encoding] if encoding else ["utf-8-sig", "cp1252"]
    for way in ways:
        try:
            text = raw.decode(way).rstrip("\x1a")  # Old programs end a file with this sign.
        except (UnicodeDecodeError, LookupError):
            continue
        if not re.search(r"[\x00-\x08\x0e-\x1f]", text):
            return text
    raise ReadError('This is not a text file that Sidon can read. Export the statement again as CSV or PDF. '
                    'If it is a CSV file in an old encoding, set "encoding" in the reader, such as "shift_jis". '
                    "To look at it, run `sidon reader look FILE --encoding shift_jis`.")  # fmt: skip


def _physical(text: str) -> list[str]:
    return re.split(r"\r\n|\r|\n", text)


def table(path: Path, spec: dict[str, Any]) -> tuple[list[str], list[tuple[int, dict[str, str]]]]:
    """The column names, and each row with its line number in the file."""
    skip = int(spec.get("skip_rows", 0))
    lines = _physical(decode(path.read_bytes(), spec.get("encoding")))
    while skip < len(lines) and not lines[skip].strip():
        skip += 1
    if skip >= len(lines):
        raise ReadError("The file is empty. Export the statement again.")
    delimiter = spec.get("delimiter") or _delimiter(lines[skip])
    rows = _cells("\n".join(lines[skip:]), delimiter, skip)
    has_header = spec.get("header", True)
    first = [name.strip() for name in rows[0][1]] if has_header else [""] * max(len(cells) for _, cells in rows)
    names: list[str] = []
    for number, name in enumerate(first, 1):
        # Every column gets its own name, also when the bank prints none or prints one twice.
        name, base, times = name or f"column {number}", name or f"column {number}", 2
        while name in names:
            name, times = f"{base} ({times})", times + 1
        names.append(name)
    out = []
    for number, cells in rows[1 if has_header else 0 :]:
        row = {name: cell.strip() for name, cell in zip(names, cells, strict=False)}
        row[EXTRA] = " ".join(cells[len(names) :]).strip()
        out.append((number, row))
    return names, out


def _cells(text: str, delimiter: str, skip: int) -> list[tuple[int, list[str]]]:
    def read_all(strict: bool) -> list[tuple[int, list[str]]]:
        source = csv.reader(io.StringIO(text), delimiter=delimiter, strict=strict)
        return [(skip + source.line_num, cells) for cells in source if any(c.strip() for c in cells)]

    try:
        return read_all(True)
    except csv.Error as exc:
        if "unexpected end" in str(exc) or "field limit" in str(exc):
            # An open quote swallows every row after it, and nobody would see that they are missing.
            raise ReadError("A quote mark in the file has no end, so rows would get lost. Export the file again.") from exc
    return read_all(False)


def _delimiter(header: str) -> str:
    return max(",;\t|", key=re.sub(r'"[^"]*"', "", header).count)


def read(path: Path, spec: dict[str, Any], currency: str) -> Statement:
    columns = spec["columns"]
    if not {"date", "text"} <= set(columns) or not ("amount" in columns or {"up", "down"} <= set(columns)):
        raise ReadError('"columns" in the reader needs "date", "text", and "amount" or both "up" and "down".')
    names, rows = table(path, spec)
    if missing := [c for c in columns.values() if c not in names]:
        raise ReadError(f"The file has no column {', '.join(missing)}. The layout is different.")
    rows = [(number, row) for number, row in rows
            if not any(re.search(p, " ".join(v for v in row.values() if v), re.I) for p in spec.get("ignore", []))]  # fmt: skip

    if "balance" not in columns and len(rows) > 2 and (found := by_sums(names, [row for _, row in rows])):
        # Without this, a reader that takes the balance for the amount could pass with a balance that the user typed.
        raise ReadError(f'The column "{found["balance"]}" is a balance: it follows the amounts from row to row. Add it to "columns" as "balance". '
                        f"The amounts are in {' and '.join(found[k] for k in ('amount', 'up', 'down') if k in found)}.")

    def day_of(text: str) -> str:
        return parse_date(text, spec["date_formats"], month_names=spec.get("month_names"))

    signs = {way: column_sign([row.get(columns.get(way, "no"), "") for _, row in rows], currency, spec) for way in ("up", "down")}
    lines: list[Line] = []
    for number, full in rows:
        row = {name: full.get(column, "") for name, column in columns.items()}
        try:
            if full[EXTRA]:
                raise ReadError("It has more cells than the header.")
            if row.get("currency") and row["currency"].upper() != currency:
                raise ReadError(f"The amount is in {row['currency']}, and Sidon counts in {currency}.")
            day = day_of(row["date"])
            change = _change(row, currency, spec, signs)
            posted = day_of(row["posted"]) if row.get("posted") else ""
            balance = None
            if has_amount(row.get("balance")):
                balance = balance_sign(spec) * money.parse(row["balance"], currency, spec.get("decimal"), spec.get("cr_means"))
        except (ReadError, money.NotMoney) as exc:
            # A line that is skipped in silence makes a month too low. Stop instead.
            raise ReadError(f'Row {number} cannot be read. {exc} If the row is not a transaction, add its text to "ignore" in the reader.') from exc
        text = " ".join(row["text"].split())
        lines.append(Line(day, text, change, posted, hint_of(text, spec, _type(row, spec)[1]), balance, " ".join(row.get("kind", "").split())))
    if not lines:
        raise ReadError("The file has a header but no lines. If the account had no activity, leave the file out.")
    lines = in_order(lines)
    if day := first_break(lines):
        raise ReadError(
            f"The balance column does not follow the amounts at {day}. "
            "The sign rule of the reader or the order of the rows is wrong."
        )
    days = sorted(line.posted or line.date for line in lines)
    return Statement(days[0], days[-1], lines, *printed_ends(lines))


def balance_sign(spec: dict[str, Any]) -> int:
    """Some banks print a debt as a negative balance. Sidon keeps what a person owes as positive."""
    return -1 if spec.get("balance_means") == "opposite" else 1


def has_amount(cell: str | None) -> bool:
    """Many banks print a dash or nothing in a column without an amount."""
    return bool(cell and re.search(r"\d", cell))


def _side(cell: str, currency: str, spec: dict[str, Any]) -> int:
    return money.parse(cell, currency, spec.get("decimal"), "plus") if has_amount(cell) else 0


def column_sign(cells: list[str], currency: str, spec: dict[str, Any]) -> int:
    """Some banks print every amount in the "money out" column with a minus. If only some have one,
    those are corrections and go the other way."""
    try:
        values = [v for cell in cells if (v := _side(cell, currency, spec))]
    except money.NotMoney:
        return 1  # The row itself reports this problem, with its number.
    return -1 if values and max(values) < 0 else 1


def two_columns(up: str, down: str, currency: str, spec: dict[str, Any], signs: dict[str, int]) -> int:
    """The change from a pair of columns, such as money in and money out."""
    if not has_amount(up) and not has_amount(down):
        raise ReadError("It has no amount.")
    more, less = signs["up"] * _side(up, currency, spec), signs["down"] * _side(down, currency, spec)
    if more and less:
        raise ReadError("It has an amount in both columns.")
    return more - less


def _change(row: dict[str, str], currency: str, spec: dict[str, Any], signs: dict[str, int]) -> int:
    if "amount" not in row:
        return two_columns(row["up"], row["down"], currency, spec, signs)
    value = money.parse(row["amount"], currency, spec.get("decimal"), spec.get("cr_means"))
    way = _type(row, spec)[0]
    if way:
        return abs(value) if way == "up" else -abs(value)
    if any(_way(t) for t in (spec.get("types") or {}).values()):
        raise ReadError(f'"types" in the reader does not say if {row.get("type")!r} is "up" or "down".')
    return -value if spec.get("amount_means") == "opposite" else value


def _way(value: str) -> str:
    return next((w for w in value.split() if w in ("up", "down")), "")


def _type(row: dict[str, str], spec: dict[str, Any]) -> tuple[str, str]:
    """What "types" says about this row: the direction ("up" or "down") and the hint, such as "down fee"."""
    for word, value in (spec.get("types") or {}).items():
        if word.lower() == row.get("type", "").lower():
            return _way(value), " ".join(w for w in value.split() if w not in ("up", "down"))
    return "", ""


def _find_header(path: Path, encoding: str | None) -> dict[str, Any]:
    """The place of the header. Many banks print the account and the dates above it."""
    lines = _physical(decode(path.read_bytes(), encoding))[:40]
    for number, line in enumerate(lines):
        cells = [c.strip().lower() for c in next(csv.reader([line], delimiter=_delimiter(line)), [])]
        if len(NAMES.intersection(cells)) >= 2:
            return {"skip_rows": number} if number else {}
    # The names are in another language. The table is where most cells are.
    bare = [re.sub(r'"[^"]*"', "", line) for line in lines]
    number = max(range(len(bare)), key=lambda n: max(bare[n].count(d) for d in ",;\t|"))
    return {"skip_rows": number} if number else {}


def draft(path: Path, liability: bool, encoding: str | None = None) -> dict[str, Any]:
    """Guess a reader from the header. The assistant shows the guess and then tests it."""
    place = _find_header(path, encoding) | ({"encoding": encoding} if encoding else {})
    head, numbered = table(path, place)
    unsure: list[str] = []
    if any(_fits(cell, fmt) for cell in head for fmt in DATE_FORMATS):
        place["header"] = False
        head, numbered = table(path, place)
        unsure.append("The file has no header row, so the columns have numbers. Look at the file to see what each one holds.")
    rows = [row for _, row in numbered]
    if not rows:
        raise ReadError("The file has a header but no lines. Use a file from a month with activity.")
    names = {re.sub(r"\s*\([a-z]{3}\)$", "", name.lower()): name for name in reversed(head)}  # "Amount (USD)"
    proof = by_sums(head, rows)
    taken = {v for v in (proof or {}).values() if isinstance(v, str)}

    def pick(options: tuple[str, ...]) -> str | None:
        return next((names[o] for o in options if o in names and names[o] not in taken), None)

    columns: dict[str, str] = {}
    for key, options in (("date", DATE_NAMES), ("text", TEXT_NAMES), ("balance", BALANCE_NAMES), ("currency", CURRENCY_NAMES), ("kind", KIND_NAMES)):
        if found := pick(options):
            columns[key] = found
    amount, out, into, means = pick(AMOUNT_NAMES), pick(OUT_NAMES), pick(IN_NAMES), "change"
    if proof:
        # From row to row, 1 column follows the amounts. That shows the balance, the amounts and the signs, whatever the names are.
        columns["balance"], amount, out, into = proof["balance"], proof.get("amount"), None, None
        debt = liability and sum((v > 0) - (v < 0) for row in rows if (v := _cents(row.get(proof["balance"], "")))) < 0
        if "doubt" in proof:
            unsure.append(f'{DOUBT} Look at this row in: {", ".join(proof["doubt"])}. If a column shows it, set "type" and "types" in the reader.')
        if debt:  # The bank prints what a person owes with a minus.
            place["balance_means"] = "opposite"
        if types := proof.get("types"):
            columns["type"], turn = proof["type"], {"up": "down", "down": "up"} if debt else {}
            place["types"] = {word: turn.get(way, way) for word, way in types.items()}
        if amount:
            means = "opposite" if (proof["sign"] < 0) != debt else "change"
        else:
            columns["up"], columns["down"] = (proof["down"], proof["up"]) if debt else (proof["up"], proof["down"])
    elif not {"date", "text"} <= set(columns) and not (amount or out or into):
        amount = _by_content(head, rows).get("amount")
    if not {"date", "text"} <= set(columns):
        # The names are unusual or in another language, or there are none. The cells show what each column holds.
        more = {k: v for k, v in _by_content(head, rows).items() if k in ("date", "text") and k not in columns and v not in columns.values()}
        columns |= more
        if more or amount and not proof:
            unsure.append("Sidon chose the columns by what they hold, not by their names. Look at the file to see if they are right.")
    unsure += [f"Which column is the {key}?" for key in ("date", "text") if key not in columns]
    if amount:
        columns["amount"] = amount
    elif out and into:
        # On a card, a charge makes the balance (the debt) go up.
        columns["up"], columns["down"] = (out, into) if liability else (into, out)
    elif not proof:
        unsure.append("Which column holds the amount?")
    if amount and not proof and (kind := pick(TYPE_NAMES)):
        columns["type"] = kind
        kinds = sorted({row.get(kind, "") for row in rows} - {""})
        words, known = ", ".join(kinds[:12]), CARD_WORDS if liability else BANK_WORDS
        if len({(v or 0) < 0 for row in rows if (v := _cents(row.get(amount, "")))}) == 1 and all(row.get(kind, "").lower() in known for row in rows) and len(kinds) > 1:
            place["types"] = {word: known[word.lower()] for word in kinds}
        else:
            unsure.append(f'The column "{kind}" holds: {words}. If it shows the direction, set "types" to "up" or "down" for each word.')
    formats = [fmt for fmt in DATE_FORMATS if "date" in columns and all(_fits(row.get(columns["date"], ""), fmt) for row in rows)]
    if not formats:
        unsure.append("What is the date format?")
    elif len(formats) > 1:
        unsure.append(f"The dates fit {' and '.join(formats)}. Keep only the correct one.")
    cells = [row.get(columns[k], "") for row in rows for k in ("amount", "up", "down", "balance") if k in columns]
    marks = {m[1] for cell in cells if (m := re.search(r"([.,])\d{1,2}\D*$", cell))}
    if len(marks) == 1:
        place["decimal"] = marks.pop()
    elif any(re.search(r"[.,]", cell) for cell in cells):
        unsure.append('Which mark is the decimal mark? Set "decimal" to "." or ",".')
    if amount and "balance" not in columns and "types" not in place and not (sign := _by_payments(rows, amount, columns.get("text", "")) if liability else ""):
        unsure.append("Does a purchase show as a positive or a negative amount? "
                      'Set "amount_means" to "change" or "opposite".')  # fmt: skip
    elif amount and "balance" not in columns and "types" not in place:
        means = sign
    if "balance" not in columns:
        unsure.append("The file has no balance column. Ask the user which balance the bank showed at the time of the download, and on which day that was.")
        plans = sorted({t for row in rows if re.search(r"(?i)\binstal+ments?\b", t := row.get(columns.get("text", ""), ""))})
        if liability and plans:
            unsure.append(f'Some lines are parts of a purchase, such as {plans[0]!r}. If the balance of this account holds the full price from the first day, a part changes nothing. '
                          'Then add its text to "ignore". Ask the user, or compare it with a statement.')  # fmt: skip
    return {"type": "csv", "columns": columns, "date_formats": formats, "amount_means": means, **place,
            "unsure": unsure}  # fmt: skip


def _by_payments(rows: list[dict[str, str]], amount: str, text: str) -> str:
    """A payment to a card makes the debt smaller. If all payments have 1 sign and most other lines have the other one, the sign rule is clear."""
    paid, other = [], []
    for row in rows:
        if value := _cents(row.get(amount, "")):
            (paid if PAID.search(row.get(text, "")) else other).append(value > 0)
    if not paid or len(set(paid)) > 1 or sum(way != paid[0] for way in other) * 2 <= len(other):
        return ""
    return "opposite" if paid[0] else "change"


def _by_content(head: list[str], rows: list[dict[str, str]]) -> dict[str, str]:
    """The date, the amount and the text, if the cells leave no doubt."""
    cells = {name: [row.get(name, "") for row in rows] for name in head}
    dates = [n for n, c in cells.items() if any(all(_fits(x, fmt) for x in c) for fmt in DATE_FORMATS)]
    holds = {n: [bool(re.fullmatch(r"[-\u2212+(]?\D{0,4}\d[\d.,' ]*[.,]\d{2}\)?\D{0,4}", x)) for x in c] for n, c in cells.items() if n not in dates}
    amounts = [n for n, found in holds.items() if all(found)]
    texts = [n for n, c in cells.items() if n not in (*dates, *amounts) and sum(bool(re.search(r"[^\W\d_]{3}", x)) for x in c) * 2 > len(c)]
    out = {"date": dates[0]} if dates else {}
    if texts:
        out["text"] = max(texts, key=lambda n: len(set(cells[n])))
    if len(amounts) == 1 and sum(any(found) for found in holds.values()) == 1:  # With amounts in another column too, the full one can be the balance.
        out["amount"] = amounts[0]
    return out


def _cents(cell: str) -> int | None:
    """An amount, whatever its marks are: the last mark counts as the decimal mark if 1 or 2 digits follow it. None if it is no amount."""
    if not re.fullmatch(r"\s*[^\d\s]{0,4}\s?[-\u2212+]?\s?\d[\d.,'\s]*\)?[-\u2212]?\s?[^\d\s]{0,4}\s*", cell):
        return None
    tail = re.search(r"[.,](\d{1,2})\D*$", cell)
    value = int(re.sub(r"\D", "", cell)) * 10 ** (2 - len(tail[1]) if tail else 2)
    return -value if re.search(r"[-\u2212(]", cell) else value


def by_sums(names: list[str], rows: list[dict[str, str]]) -> dict[str, Any] | None:
    """The balance and the amounts, found by adding: in each row, the balance moves by exactly the amount of that row.

    The result has "balance", and "amount" with its "sign", or "up" and "down". An amount without a sign comes with "type", the column
    whose words show the direction, and "types". The file can start with the oldest or the newest row."""
    found = list(_sums(names, rows))
    named = [f for f in found if f["balance"].lower() in BALANCE_NAMES]
    if len(rows) == 2 and len(found) > 1 and not named:
        return None  # 1 sum alone can be an accident.
    return next(iter(named or found), None)


def _sums(names: list[str], rows: list[dict[str, str]]) -> Iterator[dict[str, Any]]:
    cells = {n: [_cents(row.get(n, "")) for row in rows] for n in names}
    cells = {n: c for n, c in cells.items() if any(v is not None for v in c)}
    exact = {n for n in cells if any(re.search(r"[.,]\d{1,2}\D*$", row.get(n, "")) for row in rows)}
    for balance, saldo in cells.items():
        if None in saldo or (exact and balance not in exact):
            continue
        rises = [b - a for a, b in pairwise(saldo)]  # type: ignore[operator]
        for first, steps in ((1, rises), (0, [-v for v in rises])):
            # A column that counts the rows is no balance.
            if not any(steps) or (not exact and len(set(steps)) == 1):
                continue
            parts = {n: c[first : first + len(steps)] for n, c in cells.items() if n != balance}
            for name, part in parts.items():
                if None in cells[name] or [abs(v) for v in part] != [abs(v) for v in steps]:  # type: ignore[arg-type]
                    continue
                for sign in (1, -1):
                    if [sign * v for v in part] == steps:  # type: ignore[operator]
                        yield {"balance": balance, "amount": name, "sign": sign} | _doubt([n for n in names if n not in cells], rows, first, steps, cells[name])
                if found := _direction([n for n in names if n not in cells], rows, first, steps):
                    yield {"balance": balance, "amount": name, "sign": 1} | found
            for up, down in permutations(parts, 2):
                pairs = [(abs(a or 0), abs(b or 0)) for a, b in zip(parts[up], parts[down], strict=True)]
                if [a - b for a, b in pairs] == steps and all(bool(a) != bool(b) for a, b in zip(cells[up], cells[down], strict=True)):
                    yield {"balance": balance, "up": up, "down": down}


def _doubt(names: list[str], rows: list[dict[str, str]], first: int, steps: list[int], amounts: list[int | None]) -> dict[str, Any]:
    """The oldest row has no balance before it. If no amount has a sign, and another column has a word that only this row has,
    such as Credit between many times Debit, then nothing proves the direction of this row."""
    if len({v > 0 for v in amounts if v}) > 1 or len({s > 0 for s in steps if s}) > 1:
        return {}
    alone = rows[0] if first else rows[-1]
    words = {n: [row.get(n, "") for row in rows] for n in names}
    found = [n for n, w in words.items() if len(set(w)) <= min(6, len(rows) - 1) and w.count(alone.get(n, "")) == 1]
    return {"doubt": found} if found else {}


def _direction(names: list[str], rows: list[dict[str, str]], first: int, steps: list[int]) -> dict[str, Any] | None:
    """The column whose words, such as Debit and Credit, say which way the balance goes."""
    for name in names:
        words: dict[str, set[str]] = {}
        for row, step in zip(rows[first:], steps, strict=False):
            if step:
                words.setdefault(row.get(name, ""), set()).add("up" if step > 0 else "down")
        if 2 <= len(words) <= 6 and all(len(w) == 1 for w in words.values()) and {row.get(name, "") for row in rows} <= set(words):
            return {"type": name, "types": {word: next(iter(way)) for word, way in words.items()}}
    return None


def _fits(text: str, fmt: str) -> bool:
    try:
        return bool(parse_date(text, [fmt]))
    except ReadError:
        return False
