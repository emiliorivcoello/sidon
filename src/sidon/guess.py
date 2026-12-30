# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""A first category for each text that no rule of the user covers, from general words such as "pharmacy".

A guess is an input of both systems, like a rule. A rule of the user always wins. When the words fit
2 categories or none, there is no guess, and the user sees the line in the list of unclear lines."""

from __future__ import annotations

import re
from typing import Any

from .home import Home, read_json, write_json

#: General words only. Names of companies belong in the rules of the user.
WORDS = {
    "Income": "payroll|salary|wages|paycheck|pension payment|interest earned|dividends?",
    "Groceries": "grocery|groceries|grocers?|supermarket|foods|food market|farmers market|butcher|greengrocer",
    "Eating out": "restaurant|cafe|caf\u00e9|coffee|pizza|pizzeria|burgers?|sushi|taqueria|tacos|grill|diner|bistro|bakery|noodles?|steakhouse|brewery|pub|bar|ice cream|catering",
    "Transport": "taxi|cab|metro|transit|bus|train|railway|parking|tolls?|fuel|gasoline|petrol|gas station|car wash|auto repair|tires?|mechanic",
    "Health": "pharmacy|drugstore|clinic|dental|dentist|doctor|hospital|medical|optician|optical|physiotherapy|laboratory|health",
    "Utilities": "electric|electricity|power|energy|water|sewer|gas company|internet|broadband|wireless|mobile phone|telecom|telephone|fiber|waste",
    "Housing": "rent|landlord|property management|apartments|homeowners association|plumber|plumbing",
    "Travel": "hotel|hostel|motel|airlines?|airways|airport|flight|car rental|cruise|resort|travel|inn",
    "Leisure": "cinema|theater|theatre|movies?|museum|concert|tickets?|gym|fitness|yoga|golf|games|gaming|streaming|music|bowling|bookstore|books",
    "Education": "school|university|college|tuition|academy|courses?",
    "Family": "daycare|childcare|child care|kindergarten|nursery|toys?|pets?|veterinary",
    "Shopping": "clothing|shoes|boutique|electronics|hardware|furniture|department store|jewelry|outfitters|home goods|florist|gifts?",
    "Fees and interest": "(?:annual|late|monthly|service|maintenance|overdraft|atm|wire|transaction) fees?|finance charge|interest charged?",
}  # fmt: skip
PATTERNS = {category: re.compile(rf"\b(?:{words})\b", re.I) for category, words in WORDS.items()}


def category(text: str) -> str:
    """The category that the words show, or an empty text."""
    plain = re.sub(r"[\W_]+", " ", text)
    found = [c for c, pattern in PATTERNS.items() if pattern.search(plain)]
    return found[0] if len(found) == 1 else ""


def fill(home: Home) -> dict[str, str]:
    """Save a guess for each text on the statements. Only categories that the user has."""
    known = {*home.settings.get("categories", []), "Income"}
    texts = {x["text"] for s in read_json(home.data / "statements.json", {}).values() for x in s["lines"]}
    out = {t: c for t in sorted(texts) if (c := category(t)) in known}
    if out != read_json(home.data / "guesses.json", {}):
        write_json(home.data / "guesses.json", out)
    return out


def review(home: Home, lines: dict[str, dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """2 lists for the user, the largest sums first: the texts that are not clear, and the guesses."""
    rules, guesses = home.load("rules"), read_json(home.data / "guesses.json", {})
    unclear: dict[str, dict[str, Any]] = {}
    guessed: dict[str, dict[str, Any]] = {}
    for key, x in lines.items():
        by_guess = guesses.get(x["text"]) == x["category"] and key not in rules["lines"] and not any(r["match"].upper() in x["text"].upper() for r in rules["text"])
        if not x["flags"] and not by_guess:
            continue
        group = (unclear if x["flags"] else guessed).setdefault(x["text"], {"text": x["text"], "now": x["category"], "times": 0, "sum": 0, "lines": []})
        if x["flags"]:
            group["why"] = x["flags"]
        group["times"] += 1
        group["sum"] += x["flow"]
        group["lines"].append({"id": key, "date": x["date"], "flow": x["flow"]})
    order = [sorted(g.values(), key=lambda g: (-abs(g["sum"]), g["text"])) for g in (unclear, guessed)]
    return order[0], order[1]
