# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""What the text of a move says about the accounts of the user.

"Examplecard Bank Payment 570000" pays a card, and "Example Invest" can be a fund of the user. Neither text says "transfer",
and often no statement shows the other side. The user still has the money, so it is not spending."""

from __future__ import annotations

import re
from typing import Any

from ..home import MARKET_KINDS, is_liability
from .lenders import words
from .loans import in_text

#: The bank prints the name of a card as 1 word. A gift card is a purchase, and a debit card pays in shops.
ONE_WORD = re.compile(r"\b(?!(?:gift|debit|bank|time|post|health|score|flash|phone|id)cards?\b)[^\W\d_]{3,}card\b", re.I)
PAID = re.compile(r"\b(payments?|pmt|pymt|e ?pay|epayment|autopay|auto pay|bill ?pay)\b", re.I)
#: A company that keeps the money of the user also sells other things.
SOLD = re.compile(r"\b(fees?|premiums?|insurance|policy|policies|bill|tax|taxes|membership|subscription|interest|dividends?|tuition)\b", re.I)

#: "Transfer to Sav ...4321": a bank often prints only the last digits of the other account, after dots, stars or its kind.
LAST_DIGITS = re.compile(r"(?:([.x*\u2022\u00b7])\1|\u2026|(?<![^\W_])(?:ending(?: in| with)?|acct|account|card|chk|checking|sav|savings|loan))[\s.:#*x\u2022\u00b7\u2026-]*(?P<digits>\d{3,4})(?!\d)", re.I)
#: Money to savings, or from checking, does not go to a card or a loan.
TO_BANK, FROM_BANK = (re.compile(rf"\b{way} (?:my )?(?:sav|savings|chk|checking)\b(?! (?:card|loan))", re.I) for way in ("to", "from"))


def pays(text: str) -> bool:
    return bool(PAID.search(words(text)))


def shown_number(x: dict[str, Any], accounts: dict[str, Any]) -> str:
    """The other account of the user whose last digits the text of this line prints, or an empty text."""
    ends = {m["digits"] for m in LAST_DIGITS.finditer(x["text"])}
    found = [i for i, a in accounts.items() if ends and i != x["account"] and a.get("details", {}).get("number") in ends]
    return found[0] if len(found) == 1 else ""


def cannot_be(x: dict[str, Any], other: str, accounts: dict[str, Any]) -> bool:
    """Does the text of this line say that the other side is not in the account `other`?"""
    if number := shown_number(x, accounts):
        return number != other
    return is_liability(accounts[other]) and bool((TO_BANK if x["flow"] < 0 else FROM_BANK).search(words(x["text"])))


def bank_of(account: dict[str, Any]) -> str:
    return (account.get("details", {}).get("institution") or "").casefold()


def named(text: str, account: dict[str, Any]) -> bool:
    """Does this text say the name of the account, or of its bank?"""
    return in_text(text, account["name"]) or in_text(text, bank_of(account))


def points_to(text: str, here: str, accounts: dict[str, Any]) -> set[str]:
    """The other accounts that this text clearly names: a name of 2 words or more, or a company that has 1 account of the user."""
    banks = [bank_of(a) for a in accounts.values()]
    return {i for i, a in accounts.items() if i != here and a["kind"] != "property" and (
        (" " in a["name"].strip() and in_text(text, a["name"])) or (banks.count(bank_of(a)) == 1 and in_text(text, bank_of(a))))}  # fmt: skip


def stays_mine(x: dict[str, Any], accounts: dict[str, Any], guess: str) -> bool:
    """Does this money go to a card or a fund of the user, or come from a fund?"""
    if x["buys"] or not x["flow"]:
        return False
    text = words(x["text"])
    if x["flow"] < 0 and not guess and ONE_WORD.search(text) and PAID.search(text):
        return True
    number = shown_number(x, accounts)
    kinds = {accounts[i]["kind"] for i in ({number} if number else points_to(text, x["account"], accounts))}
    if x["flow"] < 0 and "card" in kinds and PAID.search(text):
        return True
    return bool(kinds & set(MARKET_KINDS)) and guess != "Income" and not SOLD.search(text)
