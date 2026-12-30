#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Make the list of words that must stay private, for `tools/scan_private.py --words`.

    python3 tools/private_words.py MY-FOLDER LIST

MY-FOLDER is the data folder of the user. LIST is a new file outside every git repository. Start this in a
clean copy of the public repository: a word that the public files of Sidon already have cannot give away
anything, so the list leaves it out. This program never shows a word, only how many there are.

The list cannot be complete. The name of the user, for example, is often only inside a statement."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]

import scan_private as scan  # noqa: E402

from sidon import money  # noqa: E402
from sidon.home import CATEGORIES, Home, SidonError, read_json  # noqa: E402

TITLE = "# Private words. Do not share this file, and delete it after the check."
#: Words that stand on the statements of everybody. Most common words are in the public files of Sidon anyway.
COMMON = {*" ".join(CATEGORIES).lower().split(), *"""
    account accounts amount annual atm auto autopay balance bank banking bill bills bonus branch business cash charge charged charges
    check checking city com company contactless corp credit currency current customer date debit deposit details direct dividend
    electric energy every example exchange fee fees fixed foreign fuel gas gift group help home hotel house income insurance interest
    international internet invest investment investments invoice joint late limit llc loan loans local main market member merchant minimum
    mobile monthly month mortgage music national net new number old online open opening order other paid parking partial pay payment payments
    payroll pension personal phone plan point points pos power premium private protection purchase purchases received recurring reference
    refund regular rent repair restaurant retail returned reward rewards salary sale sales sample savings school service services shop
    shopping standard statement statements store street subscription supermarket tax taxes taxi terminal thank ticket total train transaction
    transactions transfer transferred transfers transit travel trip utility value visit wages water week weekly wire withdrawal
    withdrawals year yearly your
    january february march april may june july august september october november december""".split()}  # fmt: skip


def texts(value: Any) -> list[str]:
    """Every text inside a list or a dict."""
    if isinstance(value, str):
        return [value]
    inside = value.values() if isinstance(value, dict) else value if isinstance(value, list) else []
    return [t for v in inside for t in texts(v)]


def collect(home: Home) -> tuple[set[str], set[str], set[str], set[int]]:
    """Names, texts of transactions, free texts of the user, and balances."""
    accounts, plan, settings = home.load("accounts"), home.load("money"), home.settings
    records = read_json(home.data / "statements.json", {}).values()
    details = [a.get("details", {}) for a in accounts]
    names = {a["name"] for a in accounts} | {d[k] for d in details for k in ("institution", "type") if k in d}
    names |= {name for r in records for name, _ in r.get("holdings", [])}
    names |= {row[k] for row in plan["income"] + plan["bills"] for k in ("name", "match") if k in row}
    names |= {r["match"] for r in home.load("rules")["text"]} | set(settings.get("categories") or []) - set(CATEGORIES)
    names |= {part.replace("_", " ") for part in (settings.get("time_zone") or "").split("/")[1:]}
    names |= {t for p in home.readers.glob("*.json") for t in texts(read_json(p).get("detect"))}
    names |= {p.stem for p in [*home.readers.glob("*.*"), *home.inbox.rglob("*.*")]} | {Path(r.get("name") or "").stem for r in records}
    free = {p.read_text(encoding="utf-8", errors="replace") for p in home.path.glob("*.md")} | set(texts(home.load("setup"))) | set(texts(home.load("analysis")))
    sums = {row["amount"] for row in home.load("balances") + [a["opening"] for a in accounts if a.get("opening")]}
    sums |= {r[k] for r in records for k in ("opening", "closing")}
    sums |= {v["amount"] if isinstance(v, dict) else v for d in details for k, v in d.items() if k in ("balance", "limit")}
    return names, {x["text"] for r in records for x in r["lines"]}, free, sums - {None}


def split(text: str) -> list[str]:
    return [p for p in re.split(r"[\W_]+", scan.fold(text)) if p]


def from_name(text: str) -> set[str]:
    """The full name and each part of it. The last digits of an account number count too."""
    parts = split(text)
    short = [p for p in parts if not p.isdigit()]
    numbers = {p for p in parts if p.isdigit() and len(p) >= 4 and not re.fullmatch(r"(?:19|20)\d\d(?:\d\d){0,2}", p)}
    return {" ".join(parts if short else []), " ".join(short), *(p for p in short if len(p) >= 3)} | numbers


def from_line(text: str) -> set[str]:
    """A transaction: all its words, the first 2 (often the shop), each long word, and each long number."""
    parts = split(text)
    short = [p for p in parts if not re.search(r"\d", p)]
    return {" ".join(short), " ".join(short[:2]), *(p for p in short if len(p) >= 4), *(p for p in parts if re.search(r"\d", p) and len(p) >= 6)}


def from_free(text: str) -> set[str]:
    """In a sentence of the user, only words with a capital letter and numbers can be names. Some scripts have no capital letters."""
    parts = split(text)
    return {p for p in parts if len(p) >= 3 and not p.isdigit() and (p[0] != p[0].lower() or p.lower() == p.upper())} | {p for p in parts if p.isdigit() and len(p) >= 6}


def from_amount(units: int, currency: str) -> set[str]:
    """The forms that a person or a bank writes. A round or a small amount says nothing, and it is in many examples."""
    if len(str(abs(units)).rstrip("0")) < 5:
        return set()
    text = re.sub(r"[^\d.,]", "", money.show(abs(units), currency))
    whole, point, part = text.replace(",", "").partition(".")
    pairs = ",".join([*re.findall(r"\d{1,2}(?=(?:\d\d)*$)", whole[:-3]), whole[-3:]])  # 12,34,567 in India
    return {text, pairs + point + part}


def public_text(root: Path) -> str:
    """The files of the public repository, as they were before the change. Only the fresh copy has them as `origin`."""
    def git(*args: str) -> bytes:
        return subprocess.run(["git", *args], cwd=root, capture_output=True).stdout

    for name in ("origin/HEAD", "origin/main"):
        if commit := git("rev-parse", "--verify", "--quiet", f"refs/remotes/{name}^{{commit}}").decode().strip():
            break
    else:
        return ""
    out = []
    for row in git("ls-tree", "-r", "-z", commit).decode("utf-8", "replace").split("\0"):
        facts, _, path = row.partition("\t")
        if path and path.split("/")[0] not in ("vault", "docs"):
            data = git("cat-file", "blob", facts.split()[2])
            out.append(path + "\n" + ("" if b"\0" in data[:8000] else data.decode("utf-8", "replace")))
    return scan.fold(scan.CODED.sub("", "\n".join(out)))


def is_common(word: str, public: str, low: str) -> bool:
    parts = word.lower().split()
    if any(p in COMMON for p in parts) and all(p in COMMON or p.isdigit() for p in parts):
        return True
    # The first test is fast. Most private words end there.
    return all(p in low for p in re.split(r"[\W_]+", word.lower())) and bool(scan.pattern([word]).search(public))


def make(home: Home, public: str) -> tuple[list[str], int]:
    """The words for the list, and how many common words are not in it."""
    names, lines, free, sums = collect(home)
    found = {w for t in names for w in from_name(t)} | {w for t in lines for w in from_line(t)} | {w for t in free for w in from_free(t)}
    found = {w for w in found if w} | {w for units in sums for w in from_amount(units, home.currency)}
    low = public.lower()
    keep = sorted(w for w in found if not is_common(w, public, low))
    return keep, len(found) - len(keep)


def write(path: Path, home: Home, words: list[str]) -> None:
    path = path.absolute()
    for folder in path.resolve().parents:
        if (folder / ".git").exists() or folder == home.path:
            raise SystemExit("The list must be outside every git repository and outside the data folder. Choose another place, such as a new temporary folder.")
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not path.read_bytes().startswith(TITLE.encode()):
            raise SystemExit("There is another file with this name. Choose a new name.")
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Only the user can read it, from the first moment.
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        out.write("\n".join([TITLE, *words]) + "\n")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Make the list of words that must stay private.")
    p.add_argument("folder", type=Path, metavar="MY-FOLDER", help="the data folder of the user")
    p.add_argument("list", type=Path, metavar="LIST", help="the new file, outside every git repository")
    args = p.parse_args(argv)
    home = Home(args.folder)
    if not home.exists:
        raise SystemExit("There is no data of Sidon in this folder. Nothing was written.")
    try:
        public = public_text(ROOT)
        words, common = make(home, public)
    except SidonError as exc:
        raise SystemExit(str(exc)) from None
    if not words:
        print("There is no private word in this data yet. The check does not need a list.")
        return 0
    write(args.list, home, words)
    print(f"Wrote {len(words)} private words to {args.list}. Only this user can read the file. {common} common words are not in it.")
    if not public:
        print("This is not a fresh copy of the public repository, so some common words can be in the list too.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
