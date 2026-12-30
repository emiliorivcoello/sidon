# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The workbook: the user's numbers in a spreadsheet with 8 tabs.

Sidon calculates every number and writes it as a plain value, so no office program is necessary.
The workbook is a copy for the user. Sidon writes it again on each run and never reads it."""

from __future__ import annotations

import os
from collections import defaultdict
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE, Cell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import interview, money
from .dashboard import Page
from .home import Home, SidonError, is_liability
from .months import day_name, name, shift
from .setup_flow import EVERY

TABS = ("Balances", "One-Time Expenses", "Cash Flow", "Recurring Expenses", "Summary", "Net Worth Changes", "Accounts", "Portfolio")
HEAD, HEAD_FILL = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4E79")


def put(cell: Cell, value: Any) -> None:
    """A spreadsheet must show text as text, never run it as a formula. This is what a user does with an
    apostrophe in front of the text, but here the apostrophe does not show."""
    if isinstance(value, str):
        cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
        cell.data_type = "s"
        cell.quotePrefix = value[:1] in ("=", "+", "-", "@")
    else:
        cell.value = value


def write(home: Home) -> Path:
    currency, places = home.currency, money.decimals(home.currency)
    page = Page(home)
    accounts, tracker = list(page.accounts.values()), page.tracker
    plans = home.load("money")
    number = "#,##0" + ("." + "0" * places if places else "")
    book = Workbook()
    book.remove(book.active)
    sheets = {t: book.create_sheet(t) for t in TABS}

    def value(units: int | None) -> float | int | None:
        return None if units is None else (units / 10**places if places else units)

    def fill(tab: str, header: list[str], rows: list[list[Any]], amounts: set[int]) -> None:
        sheet = sheets[tab]
        for n, row in enumerate([header, *rows], 1):
            for column, x in enumerate(row, 1):
                cell = sheet.cell(n, column)
                put(cell, x)
                if n == 1:
                    cell.font, cell.fill, cell.alignment = HEAD, HEAD_FILL, Alignment(wrap_text=True, vertical="top")
                elif column in amounts:
                    cell.number_format = number
        for column in range(1, len(header) + 1):
            # The width fits the number as the user sees it. A narrow column shows only ####.
            texts = [header[column - 1], *(x if isinstance(x, str) else f"{x:,.{places}f}" for r in rows if (x := r[column - 1]) is not None)]
            sheet.column_dimensions[get_column_letter(column)].width = min(44, max(12, max(map(len, texts)) + 2))
        sheet.freeze_panes = "B2"

    rows = []
    for month in page.months:
        seen = tracker["balances"].get(month, {})
        # An account without a balance stays blank. A zero would say something false.
        rows.append([name(month), *(value(seen.get(a["id"], {}).get("amount")) for a in accounts), value(page.worth(month))])
    header = ["Month", *(a["name"] + (" (owed)" if is_liability(a) else "") for a in accounts), "Net worth"]
    fill("Balances", header, rows, set(range(2, len(header) + 1)))

    rows, totals = [], []
    last = None
    for month in page.months:
        income, spending = page.flow(month)
        spent = sum(spending.values())
        # The dashboard shows the same mark. A month without all of its statements is not a cheap month.
        note = "not over yet" if month >= page.now else "not complete yet" if page.not_complete(month) else None
        rows.append([name(month), value(income), value(spent), value(income - spent), note])
        # The first month has no month before it, so the change stays blank and is not an error.
        change = None if last is None else spent - last
        totals.append([*rows[-1][:4], value(change), value(page.worth(month)), note])
        last = spent
    fill("Cash Flow", ["Month", "Income", "Spending", "Kept", "Note"], rows, {2, 3, 4})
    fill("Summary", ["Month", "Income", "Spending", "Kept", "Change in spending", "Net worth", "Note"], totals, {2, 3, 4, 5, 6})

    # From the net worth of the month before to this one. The 5 parts add up to the change.
    rows = [[name(m), *(value(v) for v in (page.worth(shift(m, -1)), why["kept"], why["value"], why["one_side"], why["dates"], why["no_reason"], why["change"], page.worth(m)))]
            for m in page.months if (why := page.why(m))]  # fmt: skip
    fill("Net Worth Changes", ["Month", "Net worth before", "Kept", "Change in value", "Transfers with only 1 side", "Different dates", "No line explains it", "Change", "Net worth"],
         rows, set(range(2, 10)))  # fmt: skip

    matches = [b["match"].upper() for b in plans["bills"]]
    spent_on: dict[tuple[str, str], int] = defaultdict(int)
    for x in tracker["lines"].values():
        special = x["category"] in ("Income", "Transfer", "Value change", "Duplicate")
        if x["month"] in page.months and not special and not any(m in x["text"].upper() for m in matches):
            spent_on[(x["month"], x["category"])] -= x["flow"]
    fill("One-Time Expenses", ["Month", "Category", f"Amount ({currency})"],
         [[name(m), c, value(v)] for (m, c), v in sorted(spent_on.items())], {3})  # fmt: skip
    fill("Recurring Expenses", ["Bill", "Every", "Day", f"Amount ({currency})", "Per year"],
         [[b["name"], b["every"], b["day"], value(b["amount"]), value(b["amount"] * EVERY[b["every"]])] for b in plans["bills"]], {4, 5})  # fmt: skip

    header = ["Account", "Kind", "Type", "Bank or company", "Own or owe", "Balance", "Balance date", "Credit limit", "Interest % per year", "Monthly payment", "Payment day", "End date", "Not known yet"]
    rows = []
    for a in accounts:
        d = a.get("details", {})
        seen = next((tracker["balances"][m][a["id"]] for m in reversed(page.months) if a["id"] in tracker["balances"].get(m, {})), None) or d.get("balance") or {}
        rows.append([a["name"], a["kind"], d.get("type"), d.get("institution"), "owe" if is_liability(a) else "own", value(seen.get("amount")),
                     day_name(seen["date"]) if seen else None, value(d.get("limit")), float(d["rate"]) if "rate" in d else None, value(d.get("payment")), d.get("due_day"),
                     name(d["ends"]) if "ends" in d else None, ", ".join(interview.WORDS[f] for f in interview.unknown(a, bool(seen))) or None])  # fmt: skip
    fill("Accounts", header, rows, {6, 8, 10})

    rows = [[name(month), page.accounts[i]["name"], value(v["value"]), value(v["put_in"]), value(v["growth"])]
            for month in page.months for i, v in tracker["portfolio"].get(month, {}).items()]  # fmt: skip
    fill("Portfolio", ["Month", "Account", "Value", "Money put in", "Growth"], rows, {3, 4, 5})

    temp = home.workbook.with_name(".tmp-workbook.xlsx")
    book.save(temp)
    try:
        os.replace(temp, home.workbook)
    except PermissionError as exc:
        temp.unlink()
        raise SidonError(f"{home.workbook.name} is open in another program. Close it and run this again.") from exc
    return home.workbook
