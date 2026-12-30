# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""A first category for each text that no rule of the user covers, from general words such as "pharmacy".

A guess is an input of both systems, like a rule. A rule of the user always wins. When the words fit
2 categories or none, the category that the bank prints in its file counts. If there is none too, there is no guess, and the
user sees the line in the list of unclear lines."""

from __future__ import annotations

import re
from typing import Any

from .home import Home, is_liability, read_json, write_json

#: General words only. Names of companies belong in the rules of the user.
WORDS = {
    "Income": "payroll|salary|wages|paycheck|pension payment|interest earned|dividends?|tax refund|cash ?back|social security|unemployment benefits?",
    "Groceries": "grocery|groceries|grocers?|supermarket|foods|food market|farmers market|butcher|greengrocer|meat market|fish market|fishmonger|produce|liquors?|wines|wine (?:shop|store|merchants?)|cheese shop|(?<!money )(?<!flea )(?<!stock )(?<!capital )markets?(?! (?:st|street|sq|square|ave|avenue|pl|place|plaza|rd|road)\\b)|mkt|mini ?mart|convenience|bodega|kiosco|candy|supermercado|fruteria",
    "Eating out": "restaurant|cafe|caf\u00e9|coffee|pizza|pizzeria|burgers?|sushi|taqueria|tacos|grill|diner|bistro|bakery|noodles?|steakhouse|brewery|pub|bar|ice cream|catering|deli|delicatessen|kitchen|eatery|bagels?|donuts?|doughnuts?|juice|espresso|roasters|barbecue|bbq|ramen|burritos?|taco|sandwich(?:es)?|salads?|wings|chicken|creamery|gelato|frozen yogurt|tavern|cantina|trattoria|ristorante|osteria|brasserie|creperie|patisserie|dumplings?|cocktails?|cafeteria|food court|food truck|eats|steaks?|hamburgers?|hamburguesas|restaurantes?|taquerias?|parrilla|caffe|panaderia|cerveceria|chefs?",
    "Transport": "taxi|cab|metro|transit|bus|train|railway|parking|tolls?|fuel|gasoline|petrol|gas station|car wash|auto repair|tires?|mechanic|taxis|cabs|rideshare|ferry|shuttle|bike ?share|scooters?|garage|car park|oil change|auto parts|charging station|motor vehicles|rides?|trips?|paygo",
    "Health": "pharmacy|drugstore|clinic|dental|dentist|doctor|hospital|medical|optician|optical|physiotherapy|laboratory|health|dermatology|orthodontics?|orthopedics?|pediatrics?|eye ?care|chiropractic|therapy|therapist|counseling|urgent care|wellness|hair|hairdresser|salon|spa|barbers?|barbershop|massage|skin ?care|farmacia|nails?",
    "Utilities": "electric|electricity|power|energy|water|sewer|gas company|internet|broadband|wireless|mobile phone|telecom|telephone|fiber|waste|cellular|utility|utilities|sewage|recycling|phone bill|phone service",
    "Housing": "rent(?! an? )|landlord|property management|apartments|homeowners association|plumber|plumbing|realty|leasing|condominium|condo|locksmith|movers|moving company|pest control|electrician|roofing|laundry|laundromat|dry clean(?:ing|ers?)",
    "Travel": "hotel|hostel|motel|airlines?|air lines|airways|lodging|baggage|rent an? (?:car|van)|rental cars?|car hire|airport|flight|car rental|cruise|resort|travel|inn|hotels|motels|lodge|suites|vacation rental|campground|cruises|airfare",
    "Leisure": "cinema|theater|theatre|movies?|museum|concert|tickets?|gym|fitness|yoga|golf|games|gaming|streaming|music|bowling|bookstore|books|theatres|theaters|aquarium|zoo|arcade|karaoke|pilates|climbing|swimming|skiing|theme park|amusement|festival|comics|newspaper|magazine|sports?|entertainment",
    "Education": "school|university|college|tuition|academy|courses?|schools|tutoring|tutor|learning center|textbooks?",
    "Family": "daycare|childcare|child care|kindergarten|nursery|toys?|pets?|veterinary|kids|baby|preschool|pet supplies",
    "Shopping": "clothing|shoes|boutique|electronics|hardware|furniture|department store|jewelry|outfitters|home goods|florist|gifts?|apparel|fashion|mall|outlet|jewelers?|cosmetics|sporting goods|office supplies|stationery|crafts?|fabrics?|home improvement|home decor|mattress|appliances?|garden center|eyewear|footwear|sneakers|flowers|gift shop|thrift|shipping|mailing|post office|postage|regalos",
    "Fees and interest": "(?:annual|annual membership|late|monthly|service|maintenance|overdraft|atm|wire|transaction|cash advance|returned payment) fees?|foreign (?:exchange|exch|transaction|currency)(?: \\w+){0,3} fees?|membership renewal|renewal membership|finance charge|interest charged?",
}  # fmt: skip
#: Words that only a bank uses in the column for the category. "Merchandise" says less than the word after it.
OF_BANKS = {
    "Groceries": "supermarkets?|grocery|groceries", "Eating out": "restaurants?|bars?|dining|food (?:and|&) drinks?|fast food", "Transport": "transportation|taxis?|coach|rail|automotive|auto|gas|fuel",
    "Travel": "travel|lodging|airlines?|hotels?", "Health": "health ?care|medical|pharmac(?:y|ies)|personal care", "Utilities": "cable|communications?|telecom\\w*|utilities",
    "Leisure": "entertainment|recreation", "Education": "education", "Housing": "home|rent", "Family": "pets?|children|kids", "Fees and interest": "fees?|interest",
    "Shopping": "merchandise|shopping|retail|clothing|electronics|department stores?",
}  # fmt: skip
#: These words say how the user paid, and not what for.
SAYS_NOTHING = re.compile(r"\b(?:internet|online|web|mail|phone) (?:purchases?|orders?|sales?)\b|\b(?:other|miscellaneous|uncategorized)\b", re.I)
BANK_PATTERNS = {category: re.compile(rf"\b(?:{words})\b", re.I) for category, words in OF_BANKS.items()}
PATTERNS = {category: re.compile(rf"\b(?:{words})\b", re.I) for category, words in WORDS.items()}


def category(text: str) -> str:
    """The category that the words show, or an empty text."""
    plain = re.sub(r"[\W_]+", " ", text)
    found = [c for c, pattern in PATTERNS.items() if pattern.search(plain)]
    return found[0] if len(found) == 1 else ""


def of_bank(kind: str) -> str:
    """The category for the words of the bank, such as "Merchandise & Supplies-Groceries". The last part says more than the first one."""
    parts = [p for p in re.split(r"\s*[-:>/]\s*", kind) if p]
    if not parts or SAYS_NOTHING.search(parts[-1]):
        return ""  # "Merchandise-Internet Purchase" can be food, a film or shoes.
    for part in reversed(parts):
        plain = re.sub(r"[^\w&]+", " ", part)
        found = [c for c in BANK_PATTERNS if BANK_PATTERNS[c].search(plain) or (c in PATTERNS and PATTERNS[c].search(plain))]
        if len(found) == 1:
            return found[0]
    return ""


def _from_banks(home: Home, texts: set[str]) -> dict[str, str]:
    """What the files say about the lines whose words say nothing. 1 file can print it, and it counts for the same shop in the other files.

    The same purchase can have another text in the PDF of the same days. Its account, amount and day show that it is the same."""
    from .shops import names  # It uses the general words of this module.
    from .twins import pairs

    said: dict[str, set[str]] = {}
    debts = {a["id"] for a in home.load("accounts") if is_liability(a)}
    sheets = list(read_json(home.data / "statements.json", {}).values())
    of_line: dict[int, str] = {}
    for s in sheets:
        for x in s["lines"]:
            comes_back = (x["change"] < 0) == (s["account"] in debts)
            if (kind := x.get("kind")) and (found := of_bank(kind)) and not (comes_back and found == "Fees and interest"):  # A credit is no fee.
                said.setdefault(x["text"], set()).add(found)
                of_line[id(x)] = found
    for x, y in pairs(sheets) if of_line else ():
        for a, b in ((x, y), (y, x)):
            if id(a) in of_line and id(b) not in of_line:
                said.setdefault(b["text"], set()).add(of_line[id(a)])
    if not said:
        return {}
    shop, shops = names(texts), {}
    for t, found in said.items():
        shops.setdefault(shop[t].casefold(), set()).update(found)
    fits = {t: said.get(t) or shops.get(shop[t].casefold(), set()) for t in texts}
    return {t: next(iter(c)) for t, c in fits.items() if len(c) == 1}


def fill(home: Home) -> dict[str, str]:
    """Save a guess for each text on the statements. Only categories that the user has."""
    known = {*home.settings.get("categories", []), "Income"}
    texts = {x["text"] for s in read_json(home.data / "statements.json", {}).values() for x in s["lines"]}
    banks = _from_banks(home, texts)
    out = {t: c for t in sorted(texts) if (c := category(t) or banks.get(t)) in known}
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
            if groups is unclear and "suggest" not in g and g["sum"] > 0 and g["now"] in ("Income", "Transfer"):
                own = ", or did you move it from an account of yours" if g["now"] == "Transfer" else ""
                g["ask"] = f"Is money from {g['text']} income, a gift or support, or does this sender pay you back{own}?"
            if not g["texts"]:
                del g["texts"]
        out.append(sorted(groups.values(), key=lambda g: (-abs(g["sum"]), g["text"])))
    return out[0], out[1]
