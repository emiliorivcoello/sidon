# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The part of a text that stays the same for 1 shop, so that the user answers 1 question for it.

A bank prints "Purchase 06/12 Example Foods #1234 Springfield" today and "Example Foods #0871 Shelby" next week. The words
before the number of the store are the shop. Sidon learns the names of places from the user's own lines: many shops end with
them. A group is a proposal for the user or for the assistant. It never gives a line a category by itself."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable

from .guess import PATTERNS

#: What a bank prints in front of the shop. The names of companies are not in this list.
LEAD = re.compile(
    r"(?i)(?:(?:pos|pin|debit|credit|card|check ?card|contactless|online|mobile|recurring|web|ach|signature|external|point of sale|pre-?authorized|authorized|direct|international)[\s:*-]+)*"
    r"(?:pos|check ?card|purchases?|payments?|sale|transaction|withdrawal|refund|return|debit)(?:[\s:*-]+(?:authorized|return|refund|on|at|to|from|by|of|card|ref|date|with|purchase))*(?=[\s:*-])")  # fmt: skip
#: The pay service of a phone in front of the shop, such as "DemoPay Example Foods". "Autopay" at the start is not a shop either.
PHONE = re.compile(r"(?i)[a-z]{1,7}[ ]?pay[\s:*-]+(?=\w)")
#: A web address after the name of the shop. Banks cut it at any letter.
WEB = re.compile(r"(?i)(?:https?:|www\.).*|[\w-]+(?:\.[\w-]+)*\.(?:com|net|org|io|co|app)(?:[./].*)?")
MONTHS = re.compile(r"(?i)(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?")
#: These words at the end belong to the number after them. These words alone name no shop.
LABELS = {"ref", "reference", "no", "nr", "nbr", "number", "id", "auth", "code", "card", "trace", "seq", "conf", "confirmation", "on", "at", "of", "date", "terminal", "term", "xx", "x"}
GENERAL = LABELS | {
    "the", "and", "shop", "shops", "store", "stores", "market", "station", "company", "service", "services", "center", "centre", "city", "group", "inc", "llc", "ltd", "corp", "co", "pos",
    "pay", "payment", "payments", "purchase", "transfer", "transfers", "deposit", "withdrawal", "check", "cheque", "bill", "online", "mobile", "debit", "credit", "bank", "account", "to", "from",
    "direct", "web", "ach", "wire", "transaction", "fee", "fees", "interest", "charge", "refund", "return", "external", "internal", "recurring", "mr", "mrs", "sale",
}  # fmt: skip
MANY = 3  # So many shops must end with the same words before these words are a place.
#: So many shops with the same 2 words or more at the end: the bank or the card writes these words, such as "paid with a phone".
PHRASE, LONGEST = 6, 7
#: So many letters after a name can be a code, such as "Example Labs Ab-Txgekdn". It has another code each time.
CODE = 6

Word = tuple[str, int, int]


def _words(text: str) -> list[Word]:
    return [(m[0], m.start(), m.end()) for m in re.finditer(r"[^\s*]+", text)]


def _is_code(word: str) -> bool:
    """A number of a store, a date or a reference. "7-Eleventh" is a name, and "F3421" is not. "Qfdx99" has no vowel, so nobody can say it."""
    digits, letters = sum(c.isdigit() for c in word), "".join(c for c in word if c.isalpha())
    if not digits or digits >= len(letters):
        return digits > 0
    mixed = len(re.findall(r"[^\W\d_]+", word)) > 1 and digits > 1 and "-" not in word
    return digits + len(letters) >= 5 and letters.isascii() and (mixed or not re.search(r"(?i)[aeiouy]", letters))


def _codes(words: list[Word]) -> list[bool]:
    out = [_is_code(w) for w, *_ in words]
    for n, (w, *_) in enumerate(words):  # "12 Jun" and "Jun 12"
        if n and WEB.fullmatch(w):
            out[n] = True
        if MONTHS.fullmatch(w) and ((n and _is_code(words[n - 1][0])) or (n + 1 < len(words) and _is_code(words[n + 1][0]))):
            out[n] = True
    return out


def _names_a_shop(text: str, least: int = 4) -> bool:
    """General words alone, such as "farmers market", are too short a rule: they fit other shops too."""
    plain = re.sub(r"[\W_]+", " ", text).casefold()
    for pattern in PATTERNS.values():
        plain = pattern.sub(" ", plain)
    left = [w for w in plain.split() if w not in GENERAL and not w.isdigit()]
    return sum(map(len, left)) >= (least if plain.isascii() else 2)  # Some scripts write a full name with 2 signs.


def _parts(text: str) -> tuple[str, str]:
    """The words before the number of the store, and the words after it. The whole text, if they do not name a shop."""
    phone = PHONE.match(text)
    begin = phone.end() if phone and _names_a_shop(text[phone.end() :]) else 0
    lead = LEAD.match(text, begin)
    begin = lead.end() if lead else begin
    words = [w for w in _words(text) if w[1] >= begin]
    codes = _codes(words)
    first = next((n for n, c in enumerate(codes) if not c and any(x.isalpha() for x in words[n][0])), None)
    if first is None:
        return text, ""
    stop = last = next((n for n in range(first, len(words)) if codes[n]), len(words))
    # "7 Example Harbor" is a name. After "Purchase", the number is a date or a store.
    if first == 1 and not lead and re.fullmatch(r"\d{1,3}", words[0][0]):
        first = 0
    plain = [w.casefold() for w, *_ in words[first:last]]
    # "HARBOR DINER HARBOR DINER SHELBY": the name of the shop and the name of the seller are the same.
    if twice := next((n for n in range(len(plain) // 2, 1, -1) if plain[:n] == plain[n : 2 * n] and _names_a_shop(" ".join(plain[:n]))), 0):
        last = first + twice
    while last > first + 1 and words[last - 1][0].casefold().strip("#.:-") in LABELS | {""}:
        last -= 1
    end = words[last - 1][1] + len(re.sub(r"[#-]?\d{2,}$", "", words[last - 1][0]))
    name = text[words[first][1] : end].strip(" #-:,.&/")
    after = " ".join(w for (w, *_), code in zip(words[stop:], codes[stop:], strict=True) if not code)
    return (name, after) if _names_a_shop(name) else (text, "")


def names(texts: Iterable[str]) -> dict[str, str]:
    """The name of the shop in each text. It is always a part of the text, so it can be a rule."""
    found = {t: _parts(t) for t in texts}
    found |= _without_phrase(found)
    found |= _without_code(found)
    places = _places(found)
    # Only a text without a number can have the place in its name. In the others, the place comes after the number.
    short = {t: _without_place(name, places) if t.endswith(name) else name for t, (name, _) in found.items()}
    shared: dict[str, set[str]] = defaultdict(set)
    for t, head in short.items():
        shared[head.casefold()].add(found[t][0].casefold())
    return {t: head if len(shared[head.casefold()]) > 1 else found[t][0] for t, head in short.items()}


def _without_code(found: dict[str, tuple[str, str]]) -> dict[str, tuple[str, str]]:
    """The same words with another last word each time, which nobody can say: that word is a code of the payment, and not a part of the name."""
    ends = defaultdict(set)
    for name, _ in found.values():
        head, _, end = name.rpartition(" ")
        if len(end) >= CODE and _names_a_shop(head):
            ends[head.casefold(), re.sub(r"[^\W\d_]", "a", end)].add(end)
    codes = {k for k, words in ends.items() if len(words) >= MANY and sum(bool(re.search(r"(?i)[^aeiouy\W\d_]{4}", w)) for w in words) * 2 > len(words)}
    out = {}
    for t, (name, after) in found.items():
        head, _, end = name.rpartition(" ")
        if (head.casefold(), re.sub(r"[^\W\d_]", "a", end)) in codes:
            out[t] = (head, after)
    return out


def _without_phrase(found: dict[str, tuple[str, str]]) -> dict[str, tuple[str, str]]:
    """The same words at the end of many different shops. "Car wash" says what a shop sells, so it stays."""
    ends = defaultdict(set)
    for name, _ in found.values():
        words = name.casefold().split()
        for n in range(2, min(LONGEST, len(words) - 1) + 1):
            ends[tuple(words[-n:])].add(words[0])
    phrases = {e for e, shops in ends.items() if len(shops) >= PHRASE and not any(p.search(" ".join(e)) for p in PATTERNS.values())}
    out = {}
    for t, (name, after) in found.items():
        words = [(m[0].casefold(), m.end()) for m in re.finditer(r"\S+", name)]
        for n in range(min(LONGEST, len(words) - 1), 1, -1):
            head = name[: words[-n - 1][1]].rstrip(" -,")
            if tuple(w for w, _ in words[-n:]) in phrases and _names_a_shop(head):
                out[t] = (head, after)
                break
    return out


def families(found: Iterable[str]) -> dict[str, set[str]]:
    """The names with the same words before a star, such as "DEMODASH *NOODLES" and "DEMODASH *SUSHI". 1 rule can be enough for all of them."""
    out = defaultdict(set)
    for name in found:
        before, star, after = name.partition("*")
        if star and after.strip() and _names_a_shop(before):
            out[before.casefold() + star].add(name)
    return {k: v for k, v in out.items() if len(v) >= MANY}


def _places(found: dict[str, tuple[str, str]]) -> set[tuple[str, ...]]:
    """The ends that many shops share. "Books" is the end of many shops too, but it says what they sell."""
    after_number, at_the_end = defaultdict(set), defaultdict(set)
    for text, (name, after) in found.items():
        words = name.casefold().split()
        if after:
            after_number[tuple(after.casefold().split())].add(words[0])
        elif text.endswith(name):
            for n in range(1, min(4, len(words) - 1)):
                at_the_end[tuple(words[-n:])].add(words[0])
    clear = {end for end, shops in after_number.items() if len(shops) >= 2}
    return {end for end in clear | {e for e, shops in at_the_end.items() if len(shops) >= MANY} if _names_a_shop(" ".join(end), 2) or end in clear}


def _without_place(name: str, places: set[tuple[str, ...]]) -> str:
    words = [(m[0], m.start(), m.end()) for m in re.finditer(r"\S+", name)]
    for n in range(min(3, len(words) - 1), 0, -1):
        if tuple(w.casefold() for w, *_ in words[-n:]) in places:
            head = name[: words[-n - 1][2]].rstrip(" -,")
            if _names_a_shop(head) and tuple(head.casefold().split()) not in places:
                return head
    return name
