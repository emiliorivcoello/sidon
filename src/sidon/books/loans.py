# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Payments to a lender, as entries with 3 postings: the bank account pays the whole amount, the debt
takes the principal through the clearing account, and an expense takes the cost."""

from __future__ import annotations

from datetime import date
from typing import Any

from ..home import GIFT
from . import chart
from .entry import Entry, Posting

DEBT_WORDS = {"LOAN", "LOANS", "MORTGAGE", "MTG"}
PAYMENT_WORDS = {"PAYMENT", "PAYMENTS", "PMT", "PYMT", "AUTOPAY", "INSTALLMENT", "INSTALMENT", "INSTALLMENTS", "INSTALMENTS"} | DEBT_WORDS
WINDOW = 5
COST_LINE, COST_WORDS = "+cost", ": interest, escrow and fees"
NOT_A_COST = {"Income", GIFT, "Transfer", "Value change", "Duplicate"}


def plain(text: str) -> str:
    """The words in capitals, without signs, and with a space around each one."""
    return f" {' '.join(''.join(c if c.isalnum() else ' ' for c in text.upper()).split())} "


def _has(text: str, name: str) -> bool:
    return bool(plain(name).strip()) and plain(name) in plain(text)


def pay_lenders(entries: list[Entry], accounts: dict[str, chart.Real], printed: set[str], ruled: Any) -> None:
    """Find what each payment took off the debt, and post the rest as an expense.

    `printed` has the accounts with statements. `ruled` gives the category that the user wants for a cost, or None."""
    owner = {r.ledger: r for r in accounts.values()}
    queue: dict[str, list[Entry]] = {r.id: [] for r in accounts.values() if r.loan}
    if not queue:
        return
    unsure: list[tuple[Entry, list[chart.Real]]] = []
    for e in sorted((e for e in entries if e.line and not e.paired and e.kind in ("open", "move")), key=lambda e: (e.day, e.line)):
        payer = owner[e.postings[0].account]
        if e.postings[0].units < 0 and not payer.loan and not payer.market:
            debts = debts_of(e, payer, accounts)
            usual = [r for r in debts if r.payment == -e.postings[0].units and r.id not in printed]
            if len(sure := debts if len(debts) == 1 else usual) == 1 and (_speaks(e) or _has(e.text, sure[0].name)):
                queue[sure[0].id].append(e)
            elif debts:
                unsure.append((e, debts))
    for lender_id, payments in queue.items():
        real = accounts[lender_id]
        mine = [e for e in entries if e.postings[0].account == real.ledger and not e.paired]
        if lender_id in printed:
            _match_lines([(a, b, real.payment) for b in _credits(entries, real) for a in payments], ruled)
        else:
            _match_balances(real, payments, [e for e in mine if e.kind == "value" and not e.line], ruled)
    # 1 lender can have 2 debts of the user. The debt with a line for the payment got it.
    _match_lines([(e, b, real.payment) for e, debts in unsure for real in debts for b in _credits(entries, real)], ruled)


def _credits(entries: list[Entry], real: chart.Real) -> list[Entry]:
    """The lines on the statements of a debt that lower it, and that no payment explains yet."""
    return [e for e in entries if e.postings[0].account == real.ledger and not e.paired and e.line and e.kind in ("open", "move") and e.postings[0].units > 0]


def _speaks(e: Entry) -> bool:
    """The text says that this is a payment, or the user said it. The name of a lender alone needs a line on the statement of the debt."""
    return bool(e.toward) or e.kind == "move" or bool(set(plain(e.text).split()) & PAYMENT_WORDS) or _has(e.text, "auto pay")


def debts_of(e: Entry, payer: chart.Real, accounts: dict[str, chart.Real]) -> list[chart.Real]:
    """Who can get this payment. The name of the debt comes first, then its bank, then the amount of its usual payment."""
    debts = [r for r in accounts.values() if r.loan]
    if e.toward:
        return [r for r in debts if r.id == e.toward]
    words = set(plain(e.text).split())
    usual = [r for r in debts if _speaks(e) and r.payment and r.payment == -e.postings[0].units]
    choice = [r for r in debts if _has(e.text, r.name)]
    if not choice:
        rest = [r for r in accounts.values() if not r.loan]
        if "CARD" in words or any(_has(e.text, r.name) for r in rest if r is not payer and not r.home):
            return []
        shared = {r.bank.casefold() for r in rest}
        choice = [r for r in debts if _has(e.text, r.bank) and (words & DEBT_WORDS or r.bank.casefold() not in shared)] or usual
    if len(choice) > 1:
        choice = [r for r in choice if e.day > r.opening_day or (r.opening and not r.new)] or choice  # The others did not exist yet.
    return choice


def _match_lines(pairs: list[tuple[Entry, Entry, int]], ruled: Any) -> None:
    """The statement of the lender shows the principal as a line. Without a day of its own, it stands on the last day.
    So a line on the last day comes after the others, and looks at the whole statement first and then at the next days."""
    rows = []
    for a, b, usual in pairs:
        if b.postings[0].units > -a.postings[0].units:
            continue
        gap = abs((date.fromisoformat(a.day) - date.fromisoformat(b.day)).days)
        start, _, end = b.statement.partition("/")
        turn = 0 if b.day != end else 1 if start <= a.day <= end else 2
        if gap <= WINDOW or turn == 1:
            rows.append((turn == 2, usual != -a.postings[0].units, turn, gap, -b.postings[0].units, a.postings[0].units, a.day, a.line, b.line, a, b))
    for *_, a, b in sorted(rows, key=lambda r: r[:9]):
        if a.paired or b.paired:
            continue
        b.move(b.postings[1].account, chart.CLEARING)
        b.kind, b.paired = "move", True
        _post(a, b.postings[0].units, ruled)


def _match_balances(real: chart.Real, payments: list[Entry], steps: list[Entry], ruled: Any) -> None:
    """The user types what is left of the debt. Each step down is the principal of the payments since the step before."""
    after = real.opening_day
    for step in sorted(steps, key=lambda e: e.day):
        here = [e for e in payments if after < e.day <= step.day]
        after, principal = step.day, step.postings[0].units
        total = -sum(e.postings[0].units for e in here)
        if principal <= 0 or principal > total:
            continue  # The debt grew, or somebody paid from an account that Sidon does not know.
        step.move(chart.VALUE, chart.CLEARING)
        step.kind, step.paired, step.text = "move", True, "Paid back, from the balance that the user typed"
        left = principal
        for e in here[:-1]:
            share = principal * -e.postings[0].units // total
            _post(e, share, ruled)
            left -= share
        _post(here[-1], left, ruled)


def _post(e: Entry, principal: int, ruled: Any) -> None:
    bank = e.postings[0]
    cost = -bank.units - principal
    e.kind, e.paired = "move", True
    e.postings = (bank, Posting(chart.CLEARING, principal))
    if cost:
        category = ruled(e.line + COST_LINE, e.text + COST_WORDS)
        e.postings += (Posting(chart.SPENDING + (category if category and category not in NOT_A_COST else "Fees and interest"), cost),)
    e.check()
