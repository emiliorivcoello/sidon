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
    "Income": "payroll|salary|wages|paycheck|pension payment|interest earned|dividends?|tax refund|cash ?back|social security|unemployment benefits?",
    "Groceries": "grocery|groceries|grocers?|supermarket|foods|food market|farmers market|butcher|greengrocer|meat market|fish market|fishmonger|produce|liquors?|wines?|cheese shop",
    "Eating out": "restaurant|cafe|caf\u00e9|coffee|pizza|pizzeria|burgers?|sushi|taqueria|tacos|grill|diner|bistro|bakery|noodles?|steakhouse|brewery|pub|bar|ice cream|catering|deli|delicatessen|kitchen|eatery|bagels?|donuts?|doughnuts?|juice|espresso|roasters|barbecue|bbq|ramen|burritos?|taco|sandwich(?:es)?|salads?|wings|chicken|creamery|gelato|frozen yogurt|tavern|cantina|trattoria|ristorante|osteria|brasserie|creperie|patisserie|dumplings?|cocktails?|cafeteria|food court|food truck",
    "Transport": "taxi|cab|metro|transit|bus|train|railway|parking|tolls?|fuel|gasoline|petrol|gas station|car wash|auto repair|tires?|mechanic|taxis|cabs|rideshare|ferry|shuttle|bike ?share|scooters?|garage|car park|oil change|auto parts|charging station|motor vehicles",
    "Health": "pharmacy|drugstore|clinic|dental|dentist|doctor|hospital|medical|optician|optical|physiotherapy|laboratory|health|dermatology|orthodontics?|orthopedics?|pediatrics?|eye ?care|chiropractic|therapy|therapist|counseling|urgent care|wellness",
    "Utilities": "electric|electricity|power|energy|water|sewer|gas company|internet|broadband|wireless|mobile phone|telecom|telephone|fiber|waste|cellular|utility|utilities|sewage|recycling|phone bill|phone service",
    "Housing": "rent|landlord|property management|apartments|homeowners association|plumber|plumbing|realty|leasing|condominium|condo|locksmith|movers|moving company|pest control|electrician|roofing",
    "Travel": "hotel|hostel|motel|airlines?|airways|airport|flight|car rental|cruise|resort|travel|inn|hotels|motels|lodge|suites|vacation rental|campground|cruises|airfare",
    "Leisure": "cinema|theater|theatre|movies?|museum|concert|tickets?|gym|fitness|yoga|golf|games|gaming|streaming|music|bowling|bookstore|books|theatres|theaters|aquarium|zoo|arcade|karaoke|pilates|climbing|swimming|skiing|theme park|amusement|festival|comics|newspaper|magazine",
    "Education": "school|university|college|tuition|academy|courses?|schools|tutoring|tutor|learning center|textbooks?",
    "Family": "daycare|childcare|child care|kindergarten|nursery|toys?|pets?|veterinary|kids|baby|preschool|pet supplies",
    "Shopping": "clothing|shoes|boutique|electronics|hardware|furniture|department store|jewelry|outfitters|home goods|florist|gifts?|apparel|fashion|mall|outlet|jewelers?|cosmetics|sporting goods|office supplies|stationery|crafts?|fabrics?|home improvement|home decor|mattress|appliances?|garden center|eyewear|footwear|sneakers|flowers|gift shop|thrift",
    "Fees and interest": "(?:annual|annual membership|late|monthly|service|maintenance|overdraft|atm|wire|transaction|cash advance|returned payment) fees?|finance charge|interest charged?",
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


def decided(rules: dict[str, Any], key: str, text: str) -> bool:
    """Did the user say what this line is?"""
    return key in rules["lines"] or any(r["match"].upper() in text.upper() for r in rules["text"])


def review(home: Home, lines: dict[str, dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """2 lists for the user, the largest sums first: the shops that are not clear, and the guesses.

    `text` is what all lines of a shop have in common, so it can be the rule. `texts` shows how the statements print it.
    `suggest` is what the user said before about the same shop. `also_fits` shows other texts that the rule would change too."""
    from .shops import names  # It uses the general words of this module.

    rules, guesses = home.load("rules"), read_json(home.data / "guesses.json", {})
    shop = names({x["text"] for x in lines.values()})
    unclear: dict[str, dict[str, Any]] = {}
    guessed: dict[str, dict[str, Any]] = {}
    before: dict[tuple[str, bool], dict[str, str]] = {}
    # Every text with the length of the longest rule that it has. A longer rule wins, so a new shorter one does not change that text.
    plain = {t: (t.casefold(), max((len(r["match"]) for r in rules["text"] if r["match"].upper() in t.upper()), default=0)) for t in shop}
    for key, x in sorted(lines.items(), key=lambda i: (i[1]["date"], i[0])):
        name = shop[x["text"]]
        if known := decided(rules, key, x["text"]) and not x["flags"]:
            before.setdefault((name.casefold(), x["flow"] > 0), {}).setdefault(x["category"], x["text"])
        if not x["flags"] and (known or guesses.get(x["text"]) != x["category"]):
            continue
        group = (unclear if x["flags"] else guessed).setdefault(name.casefold(), {"text": name, "now": x["category"], "times": 0, "sum": 0, "texts": [], "lines": []})
        if x["flags"]:
            group["why"] = sorted({*group.get("why", []), *x["flags"]})
        group["times"] += 1
        group["sum"] += x["flow"]
        group["texts"] += [x["text"]] if x["text"] not in (*group["texts"], name) else []
        group["lines"].append({"id": key, "date": x["date"], "flow": x["flow"], "text": x["text"]})
    out = []
    for groups in (unclear, guessed):
        for name, g in groups.items():
            earlier = before.get((name, g["sum"] > 0), {})
            if len(earlier) == 1 and groups is unclear:
                [(g["suggest"], g["because_of"])] = earlier.items()
            if others := sorted({shop[t] for t, (low, longest) in plain.items() if name in low and longest <= len(name) and shop[t].casefold() != name}):
                g["also_fits"] = others
            if not g["texts"]:
                del g["texts"]
        out.append(sorted(groups.values(), key=lambda g: (-abs(g["sum"]), g["text"])))
    return out[0], out[1]
