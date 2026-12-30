# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Sort the files that the user dropped in one place, in any order and with any name.

For each file: what kind of statement it is, which dates it holds, and which account of the user it
belongs to. Files with the same layout make 1 group. A group with a clear account gets a reader, if
Sidon can prove one. Everything else comes back with the next step: a question for the user, or a
reader that the assistant builds."""

from __future__ import annotations

import csv
import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import intake, interview, printed
from .home import LIABILITY_KINDS, MARKET_KINDS, Home, SidonError, write_json
from .months import day_name
from .printed import ENDS, MONEY, STARTS
from .readers import ReadError, auto, csv_reader, find_reader, load_readers, pdf_reader, read_with
from .readers.dates import parse_date

#: Words that a statement of each kind prints. They are general words, and never the name of a company.
WORDS = {
    "card": ("credit card", "credit limit", "available credit", "minimum payment", "cash advance", "payment due date", "card number", "billing period"),
    "mortgage": ("mortgage", "escrow", "home loan"),
    "loan": ("loan statement", "loan number", "loan", "principal", "payoff", "installment", "instalment", "outstanding principal"),
    "retirement": ("retirement", "pension", "vested", "employer contribution", "rollover"),
    "investment": ("portfolio", "holdings", "shares", "securities", "market value", "dividend", "brokerage", "investment", "value at end"),
    "crypto": ("wallet", "staking", "token", "crypto"),
    "bank": ("checking", "savings", "current account", "everyday account", "deposits", "withdrawals", "overdraft", "debit card", "direct deposit", "paid in", "paid out", "money in"),
}  # fmt: skip
GENERAL = {"bank", "banks", "card", "cards", "credit", "union", "national", "first", "federal", "financial", "finance", "savings", "trust", "group", "company", "loan", "loans",
           "home", "mortgage", "invest", "investments", "insurance", "community", "american", "international", "online", "direct", "house", "the", "and", "services", "service"}  # fmt: skip
EDGE = " :-\u2013#*.$\u20ac\u00a3"
MOST_FILES, MOST_BYTES = 2_000, 400_000_000


@dataclass
class Look:
    """What 1 file shows."""

    path: Path
    text: str = ""
    head: list[str] = field(default_factory=list)  # The first rows, before the transactions. In a CSV file, the names of the columns.
    above: list[str] = field(default_factory=list)  # The rows of a CSV file above the names of the columns, such as the name of the account.
    rest: str = ""  # Everything before and after the transactions, because a payment can name another account.
    first: str = ""
    last: str = ""
    problem: str = ""

    @property
    def pdf(self) -> bool:
        return self.path.suffix.lower() == ".pdf"

    @property
    def ends(self) -> list[str]:
        """The last digits of an account number, as statements print them."""
        found = Counter(ENDS.findall(self.text))
        return [n for n, _ in found.most_common(3)]


def gather(home: Home) -> None:
    """Bring every file to the top of the inbox: out of folders and out of ZIP files."""
    for _ in range(5):  # A ZIP file can hold another one.
        more = False
        for path in intake.waiting(home):
            if path.is_dir() and not path.is_symlink():
                for inner in sorted(p for p in path.rglob("*") if p.is_file() and not _noise(p.relative_to(path).as_posix())):
                    inner.replace(intake.free(home.inbox / inner.name))
                    more = True
                _remove(path)
            elif path.suffix.lower() == ".zip" and path.is_file():
                more = _unzip(home, path) or more
        if not more:
            return


def _noise(name: str) -> bool:
    return any(p.startswith((".", "__MACOSX")) and p not in (".", "..") for p in name.split("/")) or name.split("/")[-1].lower() in intake.NOISE


def _remove(folder: Path) -> None:
    for path in sorted(folder.rglob("*"), reverse=True):
        path.rmdir() if path.is_dir() else path.unlink()
    folder.rmdir()


def _unzip(home: Home, path: Path) -> bool:
    """Take the files out of a ZIP file. Only the last part of each name counts, so nothing leaves the inbox."""
    try:
        with zipfile.ZipFile(path) as box:
            items = [i for i in box.infolist() if not i.is_dir() and not _noise(i.filename)]
            if any(i.flag_bits & 1 for i in items):
                raise ReadError("The ZIP file has a password. Open it and add the files that are in it.")
            if len(items) > MOST_FILES or sum(i.file_size for i in items) > MOST_BYTES:
                raise ReadError("The ZIP file is too large. Open it and add the statements that are in it.")
            for item in items:
                name = Path(item.filename.replace("\\", "/")).name
                intake.free(home.inbox / name).write_bytes(box.read(item))
    except (zipfile.BadZipFile, NotImplementedError, OSError, RuntimeError, ReadError) as exc:
        text = str(exc) if isinstance(exc, ReadError) else "The ZIP file is damaged. Download it again, or add the files that are in it."
        intake.note_problem(home, path.name, text)
        return False
    path.unlink()
    return True


def look(path: Path) -> Look:
    out = Look(path)
    if path.suffix.lower() not in intake.SUFFIXES:
        out.problem = "Sidon reads PDF and CSV files only."
        return out
    try:
        out.text = "\n".join(pdf_reader.page_texts(path)) if out.pdf else csv_reader.decode(path.read_bytes())
    except ReadError as exc:
        out.problem = str(exc)
        return out
    rows = [" ".join(r.split()) for r in out.text.splitlines() if r.strip()]
    if out.pdf:
        before, after = _around(rows)
        out.head, out.rest = before[:10] or after[:10], " ".join(before + after).casefold()
    else:
        out.head = rows[:1]
        for n, row in enumerate(rows[:40]):
            cells = {c.strip().lower() for c in next(csv.reader([row], delimiter=csv_reader._delimiter(row)), [])}
            if len(csv_reader.NAMES & cells) >= 2:
                out.head, out.above = [row], rows[:n]
                break
    out.first, out.last = _dates(out.text)
    return out


def _around(rows: list[str]) -> tuple[list[str], list[str]]:
    """The rows before the first transaction, and the rows after the last one.

    A bank can print the date 1 time per day, and a long text on 2 rows. So a row between 2 transactions says nothing
    about the account, also when it has no date: "Standing order to" and the name of another bank."""
    dated = [n for n, r in enumerate(rows) if STARTS.match(r)]
    lines = [n for n in dated if MONEY.search(rows[n])] or dated
    if not lines:
        return rows, []
    # The last day can have more transactions. They have an amount, and a balance has its word.
    after = [r for r in rows[lines[-1] + 1 :] if not MONEY.search(r) or re.search(f"(?i){auto.OPENS}|{auto.CLOSES}", r)]
    return [r for r in rows[: lines[0]] if not STARTS.match(r)], after


def _dates(text: str) -> tuple[str, str]:
    """The period, if 2 dates stand in 1 row with "to" between them. Otherwise the first and the last date.

    The period counts first, also when another date of the file has another form, such as the day of a payment."""
    for whole in (True, False):
        for pattern, ways in auto.FULL:
            pair = re.search(rf"(?P<a>{pattern})\s*{auto.UNTIL}\s*(?P<b>{pattern})", text) if whole else None
            found = [pair["a"], pair["b"]] if pair else [] if whole else re.findall(pattern, text)
            for form in ways if found else ():
                try:
                    days = [parse_date(t, form) for t in found]
                except ReadError:
                    continue
                if not whole or days[0] <= days[1]:
                    return min(days), max(days)
    return "", ""


def _words(item: Look) -> set[str]:
    return set(re.findall(r"[^\W\d_]{3,}", " ".join(item.head).casefold()))


def _titles(item: Look) -> list[str]:
    """The rows above a CSV table that are the same each month. A row with a number changes, such as the period."""
    return [r for r in item.above if not re.search(r"\d", r)]


def same_layout(a: Look, b: Look) -> bool:
    if a.pdf != b.pdf:
        return False
    if not a.pdf:
        return a.head == b.head and _titles(a) == _titles(b)
    x, y = _words(a), _words(b)
    return bool(x and y) and len(x & y) / len(x | y) >= 0.6 and not (a.ends and b.ends and a.ends[0] != b.ends[0])


def kind_of(item: Look) -> str:
    """The kind of statement, or an empty text if the words do not show it."""
    text, top = item.text.casefold(), " ".join(item.head).casefold()
    score = {k: sum(bool(re.search(rf"\b{re.escape(w)}\b", text)) + bool(re.search(rf"\b{re.escape(w)}\b", top)) for w in words) for k, words in WORDS.items()}
    best, second = sorted(score.values(), reverse=True)[:2]
    return max(score, key=lambda k: score[k]) if best > second else ""


def _has(text: str, words: str) -> bool:
    return bool(words) and bool(re.search(rf"(?<!\w){re.escape(' '.join(words.casefold().split()))}(?!\w)", text))


def _own_words(bank: str) -> list[str]:
    """The words that only this bank has in its name. The user can write "Harbor" for "Example Harbor Bank"."""
    return [w for w in re.findall(r"[^\W\d_]{4,}", bank.casefold()) if w not in GENERAL]


def score(home: Home, account: dict[str, Any], group: list[Look], kind: str) -> int:
    """How well a group fits an account. The name of the bank counts most, and the wrong side counts against it."""
    details, head, text = account.get("details", {}), " ".join(group[0].above + group[0].head).casefold(), group[0].rest
    if first_bank(home, group[0]) not in ("", details.get("institution", "").casefold()) and "institution" in details:
        return -5  # The first rows name another bank of the user.
    names = " ".join(re.sub(r"[\W_]+", " ", p.path.stem.casefold()) for p in group)
    bank, last = details.get("institution", ""), details.get("number", "")
    known = bool(last) and (last[-4:] == _number(group[0]) or (_has(names, last) and not re.fullmatch(r"(?:19|20)\d\d", last)))
    # `known` is the proof of 1 account. Another number says nothing, because a lost card gets a new one. In the name of a file, 2031 is a year.
    out = 4 if _has(head, bank) else 3 if _has(text, bank) or any(_has(head, w) for w in _own_words(bank)) else 0
    if bank and not out and not known and group[0].pdf:
        return -5  # A PDF names its bank, and it is another one.
    out += 2 * _has(head, account["name"]) + 2 * _has(head, details.get("type", ""))
    out += _has(names, details.get("institution", "")) + _has(names, account["name"]) + 4 * known
    if limit := details.get("limit"):
        whole = f"{limit // 100:,}"
        out += 2 * bool(re.search(rf"limit\D{{0,20}}{re.escape(whole)}(?:\.00)?(?![\d,])", text))
    if kind:
        same = account["kind"] == kind or {account["kind"], kind} in ({"mortgage", "loan"}, {"investment", "retirement"})
        out += 2 if same else -4 if (account["kind"] in LIABILITY_KINDS) != (kind in LIABILITY_KINDS) else -1
    return out


def _number(item: Look) -> str:
    """The last digits of the account number that the file prints before its transactions."""
    return printed.number(item.above or [" ".join(r.split()) for r in item.text.splitlines()]) if item.pdf or item.above else ""


def _shows(home: Home, item: Look, kind: str) -> dict[str, str]:
    """What the file prints about its account, so that the user knows which one it is."""
    if not item.pdf or not item.last:
        return {}
    found = printed.details(item.path, {"kind": kind}, home.currency, item.first, item.last)
    return {f: interview.shown(home, f, found[f]) for f in interview.WORDS if f in found}


def first_bank(home: Home, item: Look) -> str:
    """The bank that the statement names first. A lower row can name another bank of the user, for example in a transfer."""
    banks = {a["details"]["institution"].casefold() for a in home.load("accounts") if a.get("details", {}).get("institution")}
    for row in item.head if item.pdf else item.above:
        if len(named := {b for b in banks if _has(row.casefold(), b)}) == 1:
            return named.pop()
    return ""


def choose(home: Home, group: list[Look], kind: str) -> tuple[str, list[str]]:
    """The account of a group, or the accounts that are possible."""
    accounts = [a for a in home.load("accounts") if a["source"] == "statements"]
    ranked = sorted(((score(home, a, group, kind), a["id"]) for a in accounts), reverse=True)
    if not ranked:
        return "", []
    best = ranked[0][0]
    if best >= 4 and (len(ranked) == 1 or ranked[1][0] <= best - 2):
        return ranked[0][1], []
    possible = [i for s, i in ranked if s >= max(2, best - 1)]
    if best < 3 and group[0].pdf:
        # A PDF names its bank. An account whose bank is known to be another one is not possible.
        possible = [a["id"] for a in accounts if a["id"] in possible and "institution" not in a.get("details", {})]
    elif best < 3:
        possible = [i for s, i in ranked if s >= -1]  # A CSV file often names nothing.
    return "", possible


def _detect(group: list[Look], institution: str) -> list[str]:
    """Texts that every file of the group has, so that Sidon knows this layout next time."""
    texts = [" ".join(p.text.split()) for p in group]
    if not group[0].pdf:
        return group[0].head + _titles(group[0])
    wanted = []
    if found := re.search(re.escape(institution), texts[0], re.I) if institution else None:
        wanted.append(found[0])
    for row in group[0].head:
        label = re.sub(rf"\b{auto.MONTH}$", "", re.split(r"\d", row)[0].strip(EDGE)).strip(EDGE)  # Another month prints another name.
        if len(label) >= 6 and not any(label in w for w in wanted):
            wanted.append(label)
    if group[0].ends and (mark := ENDS.search(texts[0])):
        wanted.insert(1, mark[0])
    return [w for w in wanted if all(w in t for t in texts)][:4]


def _like(home: Home, path: Path) -> str:
    """A reader of the user that reads this file to the cent, but does not know its text."""
    for name, spec in load_readers(home).items():
        if spec["type"] == "python" or spec["type"].split("-")[0] != ("pdf" if path.suffix.lower() == ".pdf" else "csv"):
            continue
        try:
            done = read_with(home, path, spec)
        except ReadError:
            continue
        if done.lines and done.gap() == 0:
            return name
    return ""


def _build(home: Home, account_id: str, group: list[Look], others: list[Look]) -> str:
    """Make a reader for the group and save it, if it reads every file to the cent. Returns its name.

    `others` are the files that do not belong to this account. The reader must not take one of them."""
    account = home.account(account_id)
    paths, side = [p.path for p in group], (account["kind"] in LIABILITY_KINDS, account["kind"] in MARKET_KINDS)
    copy = _like(home, paths[0])
    spec = {k: v for k, v in load_readers(home)[copy].items() if k != "id"} if copy else auto.build(paths, home.currency, home.today(), *side)
    detect = _detect(group, account.get("details", {}).get("institution", ""))
    if not spec or not detect or any(all(w in " ".join(p.text.split()) for w in detect) for p in others if p.pdf == group[0].pdf and p.pdf):
        return ""
    name, number = account_id, 2
    while name in load_readers(home):
        name, number = f"{account_id}-{number}", number + 1
    target = home.readers / f"{name}.json"
    write_json(target, spec | {"account": account_id, "detect": detect})
    try:
        good = all(intake.test_reader(home, name, p)["issues"] == [] for p in paths)
    except (ReadError, SidonError):
        good = False
    if not good:
        target.unlink()
        return ""
    return name


def sort(home: Home, build: bool = True, account_id: str = "", names: list[str] | None = None) -> list[dict[str, Any]]:
    """Sort the inbox. `account_id` with `names` is the answer of the user: these files belong to this account."""
    intake.need_currency(home)
    gather(home)
    files = intake.waiting(home)
    everything = [p for p in map(look, files) if not p.problem]
    if names:
        there = {p.name: p for p in files}
        if wrong := [n for n in names if Path(n).name not in there]:
            raise SidonError(f"{wrong[0]} is not in the inbox. Files there: {', '.join(there) or 'none'}.")
        files = [there[Path(n).name] for n in names]
    groups: list[list[Look]] = []
    kinds: list[str] = []
    chosen: list[tuple[str, list[str]]] = []
    out: list[dict[str, Any]] = []
    ready: dict[str, list[str]] = {}
    seen = {p.path: p for p in everything}
    for path in files:
        item = seen.get(path) or look(path)
        if item.problem:
            out.append({"files": [path.name], "next": "problem", "say": intake.problems(home).get(path.name) or item.problem})
            continue
        try:
            spec = find_reader(home, path, account_id or None)
        except ReadError:
            spec = None
        if spec:
            ready.setdefault(spec["account"], []).append(path.name)
            continue
        kind = kind_of(item)
        fits = (account_id, []) if account_id else choose(home, [item], kind)
        at = next((n for n, g in enumerate(groups) if chosen[n] == fits and same_layout(g[0], item)), None)
        if at is None:
            groups.append([item])
            kinds.append(kind)
            chosen.append(fits)
        else:
            groups[at].append(item)
    title = {a["id"]: a["name"] for a in home.load("accounts")}
    # An account that has files already is less likely than one that has none. It stays possible: a bank can have 2 layouts.
    busy = {a for a, _ in chosen if a} | set(ready) | {r["account"] for r in intake.store(home).values()}
    out += [{"files": f, "account": a, "next": "read", "say": f"{title.get(a, a)}: Sidon knows this layout."} for a, f in ready.items()]
    for group, kind, (account, possible) in zip(groups, kinds, chosen, strict=True):
        likely = [i for i in possible if i not in busy] or possible
        possible = likely + [i for i in possible if i not in likely]
        days = [d for p in group for d in (p.first, p.last) if d]
        row: dict[str, Any] = {"files": [p.path.name for p in group], "looks_like": kind or "not clear", "first_rows": (group[0].above + group[0].head)[:4]}
        row |= {"from": min(days), "to": max(days)} if days else {}
        row |= {"number_ends_in": group[0].ends} if group[0].ends else {}
        when = f", from {day_name(min(days))} to {day_name(max(days))}" if days else ""
        if account:
            home.account(account)
            name = _build(home, account, group, [p for p in everything if p not in group]) if build else ""
            row |= {"account": account, "next": "read" if name else "build"}
            row["say"] = f"{title[account]}{when}: " + (f"Sidon built the reader {name}. It reads every file of this group to the cent." if name else "build a reader for this layout.")
            if name and "line" not in load_readers(home)[name] and group[0].pdf:
                row["say"] += " It found no transactions, only the value at the start and at the end. Look at 1 file to see if that is right."
        elif possible:
            row |= {"shows": shows} if (shows := _shows(home, group[0], kind)) else {}
            more = f" The file prints: {', '.join(shows.values())}." if shows else ""
            more += f" It can also be {', '.join(title[i] for i in possible[len(likely) :])}." if len(possible) > len(likely) else ""
            row |= {"possible": possible, "next": "ask", "say": f"Ask the user which account this is: {', '.join(title[i] for i in likely)}, or a new one{when}.{more}"}
        else:
            row |= {"shows": shows} if (shows := _shows(home, group[0], kind)) else {}
            row |= {"next": "new", "say": f"No account in the list fits{when}. Ask the user what it is, and offer to add it."}
        out.append(row)
    order = ("ask", "new", "build", "problem", "read")
    return sorted(out, key=lambda r: order.index(r["next"]))
