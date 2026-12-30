# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""1 name for each shop on the dashboard. "EX *EXAMPLE FOODS 0042" and "Example Foods Springfield" are the same shop.

A name is only for the eyes. It never changes an id, a rule, a category or a transfer, because a wrong name must not
change a number. The text of the bank always stays next to it."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from typing import Any

from . import shops
from .home import Home, SidonError

WEB = re.compile(r"(?i)^(?:https?://)?(?:www\.)|(?<=\w)\.(?:com|net|org|io|co|shop|store|app)(?:\.[a-z]{2})?(?:/\S*)?(?=\s|$)")
FORM = re.compile(r"(?i)[\s,]+(?:inc|llc|ltd|corp|gmbh|plc|co|s\.?a)\.?$")
#: "Payment received" is not a purchase in the shop "received".
NO_SHOP = {"received", "sent", "thank", "you", "thanks", "made", "posted", "completed", "scheduled", "processed"}
SMALL = {"and", "of", "the", "de", "la", "el", "du", "von", "y"}
#: "BAR" and "THE" are words. "ATM" is not.
SPOKEN = re.compile(r"THE|[^AEIOU\W\d_][AEIOU][A-Z]")
#: A name that starts like another one is the same shop, if so many letters are equal. Banks cut long names.
SAME = 10
#: So many different shops after the same word before a star: then the word is a payment service.
SERVICE = 3


def key(name: str) -> str:
    """What 2 spellings of 1 name have in common."""
    return re.sub(r"[\W_]+", "", name).casefold()


def base(line: dict[str, Any]) -> str:
    """The text of the bank, without the name of a part that the user made."""
    return str(line["text"]).removesuffix(f": {line['part']}") if line.get("part") else str(line["text"])


def _star(name: str, services: set[str]) -> str:
    """"EX *DEMO CAFE": a short code of a payment service, and then the shop. "EXAMPLE*WEB ORDER": the shop comes first."""
    left, star, right = name.partition("*")
    left, right = left.strip(), right.strip(" *")
    if not star or not right:
        return left or name
    # "EX*Q81KD2": after the star comes only a number of the order.
    right = " ".join(w for w in right.split() if re.fullmatch(r"(?i)\d+(?:st|nd|rd|th)", w) or not (any(c.isdigit() for c in w) and any(c.isalpha() for c in w)))
    if shops._names_a_shop(right) and (len(left) <= 4 or left.casefold() in services):
        return right
    return left if not right or (shops._names_a_shop(left) and not shops._names_a_shop(right)) else f"{left} {right}"


def _case(name: str) -> str:
    """A name in capitals is hard to read. A short word can be an abbreviation, so it stays."""
    if any(c.islower() for c in name):
        return name
    words = [w.lower() if n and w.casefold() in SMALL else w.capitalize() if len(re.sub(r"\W", "", w)) > 3 or SPOKEN.fullmatch(w) else w for n, w in enumerate(name.split())]
    return " ".join(re.sub(r"(?<=[\s&/-])([a-z])(?=[a-z]{2})", lambda m: m[1].upper(), w) for w in words)


def names(texts: Iterable[str], chosen: list[dict[str, str]] | None = None) -> dict[str, str]:
    """The name to show for each text. The user's own names come first, and the longest one wins."""
    texts = sorted(set(texts))
    found = {t: t if set(re.findall(r"\w+", name.casefold())) <= NO_SHOP else name for t, name in shops.names(texts).items()}
    left = defaultdict(set)
    for name in found.values():
        if "*" in name:
            before, _, after = name.partition("*")
            if shops._names_a_shop(after):
                left[before.strip().casefold()].add(key(after))
    services = {w for w, after in left.items() if len(after) >= SERVICE}
    out = {}
    for t, name in found.items():
        clean = FORM.sub("", WEB.sub("", _star(name, services))).strip(" -:,.&/#")
        out[t] = _case(clean) if len(key(clean)) >= 2 else t
    # Of 2 spellings, the page shows the usual one. A spelling with small letters comes from the bank and is better.
    spellings: dict[str, Counter[tuple[bool, str]]] = defaultdict(Counter)
    for t, name in out.items():
        spellings[key(name)][(any(c.islower() for c in found[t]), name)] += 1
    best = {k: max(c, key=lambda n: (n[0], c[n], n[1])) for k, c in spellings.items()}
    out = {t: best[key(name)][1] for t, name in out.items()}
    for t in out:
        mine = [r for r in chosen or [] if r["match"].casefold() in t.casefold()]
        if mine:
            out[t] = max(mine, key=lambda r: len(r["match"]))["name"]
    return out


def groups(rows: list[tuple[str, dict[str, Any]]]) -> list[tuple[str, list[dict[str, Any]]]]:
    """The lines of each shop together. `rows` has a name and a line."""
    out: dict[str, tuple[str, list[dict[str, Any]]]] = {}
    for name, line in sorted(rows, key=lambda r: (len(key(r[0])), key(r[0]))):
        k = key(name)
        same = k if k in out else next((o for o in out if len(o) >= SAME and k.startswith(o)), k)
        short, lines = out.setdefault(same, (name, []))
        lines.append(line)
        if name.casefold().startswith(short.casefold()) and name[len(short) :][:1].isalnum():
            out[same] = (name, lines)  # The other bank cut the name in the middle of a word.
    return list(out.values())


def save(home: Home, match: str, name: str) -> None:
    """The user's name for each text with these words."""
    match, name = " ".join(match.split()), " ".join(name.split())
    if len(match) < (3 if match.isascii() else 2) or not 0 < len(name) <= 40:
        raise SidonError('Give at least 3 letters of the text and a name with at most 40 letters: `sidon name "EXMPL FDS" "Example Foods"`.')
    rules = home.load("rules")
    rules["names"] = [*(r for r in rules.get("names", []) if r["match"].casefold() != match.casefold()), {"match": match, "name": name}]
    home.save("rules", rules)


def remove(home: Home, match: str) -> None:
    rules = home.load("rules")
    left = [r for r in rules.get("names", []) if r["match"].casefold() != match.casefold()]
    if len(left) == len(rules.get("names", [])):
        raise SidonError(f"No name uses the text {match!r}. Run `sidon name` to see the names.")
    rules["names"] = left
    home.save("rules", rules)
