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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import intake, interview, printed
from .home import LIABILITY_KINDS, MARKET_KINDS, Home, SidonError, write_json
from .months import day_name, days_apart
from .readers import ReadError, auto, csv_reader, find_reader, load_readers, pdf_reader, read_with
from .readers.dates import parse_date
from .readers.numbers import MONEY, STARTS, apart, differ, number, numbers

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
#: The rows of an address: the street, and the place with its code. The name of the user stands above them.
STREET = re.compile(r"(?i)(?:p\.? ?o\.? box|apt|unit|suite)\b|\d{1,5}[a-z]? (?!of\b|days?\b|page)[^\W\d_]{2,}(?! \d{4}\b)")
PLACE = re.compile(r"\b[A-Z]{2},? \d{5}(?:-\d{4})?$|\b[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2}$")
EDGE = " :-\u2013#*.$\u20ac\u00a3"
NUMBER_COLUMN = re.compile(r"(?i)(?:(?:card|account|acct)\W*(?:member )?(?:#|no\.?|number|num|last (?:four|4)(?: digits)?|ending(?: in)?)|last (?:four|4)(?: digits)?)")
MOST_FILES, MOST_BYTES = 2_000, 400_000_000


@dataclass
class Look:
    """What 1 file shows."""

    path: Path
    text: str = ""
    head: list[str] = field(default_factory=list)  # The first rows, before the transactions. In a CSV file, the names of the columns.
    above: list[str] = field(default_factory=list)  # The rows of a CSV file above the names of the columns, such as the name of the account.
    rest: str = ""  # Everything before and after the transactions, because a payment can name another account.
    column: str = ""  # The number of the card or the account, if a CSV file has a column with it.
    numbers: list[str] = field(default_factory=list)  # The numbers of the account. A transfer names another account, so it does not count.
    first: str = ""
    last: str = ""
    problem: str = ""

    @property
    def ends(self) -> list[str]:
        """The last 4 digits of each number."""
        return list(dict.fromkeys(n[-4:] for n in self.numbers))

    @property
    def pdf(self) -> bool:
        return self.path.suffix.lower() == ".pdf"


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
        out.numbers = (numbers(before, 99) or numbers(after, 99) or numbers(rows, 99))[:3]
    else:
        out.head = rows[:1]
        for n, row in enumerate(rows[:40]):
            cells = {c.strip().lower() for c in next(csv.reader([row], delimiter=csv_reader._delimiter(row)), [])}
            if len(csv_reader.NAMES & cells) >= 2:
                out.head, out.above, out.numbers = [row], rows[:n], numbers(rows[:n], 99)[:3]
                out.column = _column(rows[n:])
                break
    out.first, out.last = _dates(out.text)
    return out


def _column(rows: list[str]) -> str:
    """The digits in the column "Card Last Four" or "Account #", if each row has the same ones."""
    table = [[c.strip() for c in r] for r in csv.reader(rows, delimiter=csv_reader._delimiter(rows[0]))]
    for n, name in enumerate(table[0]):
        if NUMBER_COLUMN.fullmatch(name):
            found = {re.sub(r"\D", "", r[n]) for r in table[1:] if len(r) > n and r[n]}
            return found.pop() if len(found) == 1 and len(min(found)) >= 3 else ""
    return ""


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

    The period counts first, also when another date of the file has another form, such as the day of a payment. The rules of a card
    can print an old period too, such as "from 01/01/2020 to 12/31/2020", so the newest one counts."""
    for pattern, ways in auto.FULL:
        pairs = [(m["a"], m["b"]) for m in re.finditer(rf"(?P<a>{pattern})\s*{auto.UNTIL}\s*(?P<b>{pattern})", text)]
        for form in ways if pairs else ():
            try:
                days = [(parse_date(a, form), parse_date(b, form)) for a, b in pairs]
            except ReadError:
                continue
            if days := [d for d in days if d[0] <= d[1]]:
                return max(days, key=lambda d: (d[1], d[0]))
    for pattern, ways in auto.FULL:
        found = re.findall(pattern, text)
        for form in ways if found else ():
            try:
                single = sorted(parse_date(t, form) for t in found)
            except ReadError:
                continue
            # A statement has at most a year. An older date stands in a sentence, such as the day of a contract.
            return next(d for d in single if days_apart(d, single[-1]) <= 370), single[-1]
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
    return bool(x and y) and len(x & y) / len(x | y) >= 0.6 and not (a.numbers and b.numbers and differ(a.numbers[0], b.numbers[0]))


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
    if group[0].pdf and intake.other_number(home, account["id"], group[0].path):
        return -5  # Only the last 4 digits are the same.
    names = " ".join(re.sub(r"[\W_]+", " ", p.path.stem.casefold()) for p in group)
    bank, last = details.get("institution", ""), details.get("number", "")
    known = bool(last) and (last[-4:] == _number(group[0]) or all(p.column.endswith(last) for p in group) or (bool(re.search(rf"(?<!\d){re.escape(last)}(?!\d)", names)) and not re.fullmatch(r"(?:19|20)\d\d", last)))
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


def _other_number(account: dict[str, Any], item: Look) -> bool:
    """Only a card gets a new number. On the statement of a bank account, another number is a reason to ask."""
    last = account.get("details", {}).get("number", "")
    return bool(last) and account["kind"] != "card" and _number(item) not in ("", last[-4:])


def _number(item: Look) -> str:
    """The last digits of the account number that the file prints before its transactions."""
    return number(item.above or [" ".join(r.split()) for r in item.text.splitlines()]) if item.pdf or item.above else ""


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
    # Cards and banks offer CSV files. A lender almost never does, so a loan comes last if nothing else decides.
    usual = {a["id"]: ("card", "bank").index(a["kind"]) if a["kind"] in ("card", "bank") else 2 + (a["kind"] in LIABILITY_KINDS) for a in accounts}
    ranked = sorted(((score(home, a, group, kind), a["id"]) for a in accounts), key=lambda r: (-r[0], usual[r[1]] if not group[0].pdf else 0, r[1]))
    if not ranked:
        return "", []
    best = ranked[0][0]
    if best >= 4 and (len(ranked) == 1 or ranked[1][0] <= best - 2):
        if not _other_number(home.account(ranked[0][1]), group[0]):
            return ranked[0][1], []
        return "", [i for s, i in ranked if s >= 2]
    possible = [i for s, i in ranked if s >= max(2, best - 1)]
    if best < 3 and group[0].pdf:
        # A PDF names its bank. An account whose bank is known to be another one is not possible.
        possible = [a["id"] for a in accounts if a["id"] in possible and "institution" not in a.get("details", {})]
    elif best < 3:
        possible = [i for s, i in ranked if s >= -1]  # A CSV file often names nothing.
    return "", possible


def _personal(rows: list[str]) -> set[int]:
    """The rows with the name, the address or the e-mail of the user. They say nothing about the layout, and they can change."""
    out = {n for n, r in enumerate(rows) if "@" in r}
    for n, r in enumerate(rows):
        if STREET.match(r) or PLACE.search(r):
            out |= {n, n - 1}
    return out


def _detect(group: list[Look], institution: str, others: list[Look]) -> list[str]:
    """Texts that every file of the group has, so that Sidon knows this layout next time. A row that a file of another bank
    has too, such as the name of the user, says nothing about the layout."""
    texts = [" ".join(p.text.split()) for p in group]
    if not group[0].pdf:
        return group[0].head + _titles(group[0])
    wanted = []
    if found := re.search(re.escape(institution), texts[0], re.I) if institution else None:
        wanted.append(found[0])
    skip = _personal(group[0].head)
    shared = {r.casefold() for p in others if p.pdf and not same_layout(p, group[0]) for r in p.head}
    skip |= {n for n, r in enumerate(group[0].head) if r.casefold() in shared}
    for n, row in enumerate(group[0].head):
        if n in skip:
            continue
        label = re.sub(rf"\b{auto.MONTH}$", "", re.split(r"\d", row)[0].strip(EDGE)).strip(EDGE)  # Another month prints another name.
        if len(label) >= 6 and not any(label in w for w in wanted):
            wanted.append(label)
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


def _reads(home: Home, name: str, paths: list[Path]) -> bool:
    try:
        return all(intake.test_reader(home, name, p)["issues"] == [] for p in paths)
    except (ReadError, SidonError):
        return False


def _agrees(home: Home, path: Path, spec: dict[str, Any]) -> bool:
    """False if the reader finds no lines or no balance in this file, or if the lines do not add up."""
    try:
        done = read_with(home, path, spec)
    except (ReadError, SidonError):
        return False
    return done.gap() in (0, None) or home.account(spec["account"])["kind"] in MARKET_KINDS


def _known(home: Home, path: Path) -> str:
    """The account whose reader reads this file to the cent, or an empty text."""
    try:
        spec = find_reader(home, path)
    except ReadError:
        return ""
    return spec["account"] if spec and _agrees(home, path, spec) else ""


def _ends_in(item: Look, mark: str) -> bool:
    return any(n.endswith(mark) for n in item.numbers)


def _mark(home: Home, account_id: str, group: list[Look], others: list[Look]) -> str:
    """The last 4 digits that each file of the group prints. If another account of the user has the same 4, as many digits as it takes."""
    mine = next((n for n in group[0].numbers if all(_ends_in(p, n[-4:]) for p in group)), "")
    there = [p.numbers[0] for p in others if p.numbers] + [intake.kept_number(home, a["id"]) for a in home.load("accounts") if a["id"] != account_id]
    mark = apart(mine, [n for n in there if n]) if mine else ""
    return mark if all(_ends_in(p, mark) for p in group) else mine[-4:]


def _build(home: Home, account_id: str, group: list[Look], others: list[Look], mine: list[Look]) -> str:
    """Make a reader for the group and save it, if it reads every file to the cent. Returns its name.

    `others` are the files that can belong to another account. The reader must not take one of them. `mine` are more files of
    this account, in another layout. They can print the same words. Then the reader that reads the file to the cent counts."""
    account = home.account(account_id)
    paths, side = [p.path for p in group], (account["kind"] in LIABILITY_KINDS, account["kind"] in MARKET_KINDS)
    if name := next((r["id"] for r in load_readers(home).values() if r["account"] == account_id and _reads(home, r["id"], paths)), ""):
        return name  # The reader of another group of this account reads these files too.
    copy = _like(home, paths[0])
    spec = {k: v for k, v in load_readers(home)[copy].items() if k not in ("id", "number")} if copy else auto.build(paths, home.currency, home.today(), *side)
    detect = _detect(group, account.get("details", {}).get("institution", ""), others + mine) or _detect(group, "", [])
    mark = _mark(home, account_id, group, others) if group[0].pdf else ""
    if not spec or not detect or any(all(w in " ".join(p.text.split()) for w in detect) and (not mark or _ends_in(p, mark)) for p in others if p.pdf and group[0].pdf):
        return ""
    before = [p.path for p in mine if _known(home, p.path)]
    name, number = account_id, 2
    while name in load_readers(home):
        name, number = f"{account_id}-{number}", number + 1
    target = home.readers / f"{name}.json"
    write_json(target, spec | {"account": account_id, "detect": detect} | ({"number": mark} if mark else {}))
    if not _reads(home, name, paths) or not all(_known(home, p) for p in before):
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
    old: list[Path] = []
    for path in files:
        item = seen.get(path) or look(path)
        if item.problem:
            out.append({"files": [path.name], "next": "problem", "say": intake.problems(home).get(path.name) or item.problem})
            continue
        try:
            spec = find_reader(home, path, account_id or None)
        except ReadError:
            spec = None
        if spec and build and not _agrees(home, path, spec):
            # The words are the same, but the reader does not read this file to the cent. The bank can have a new layout.
            old.append(path)
            account_of = spec["account"]
        elif spec and not account_id and intake.other_number(home, spec["account"], path):
            account_of = ""  # 2 accounts have the same last 4 digits.
        elif spec:
            ready.setdefault(spec["account"], []).append(path.name)
            continue
        else:
            account_of = account_id
        kind = kind_of(item)
        fits = (account_of, []) if account_of else choose(home, [item], kind)
        at = next((n for n, g in enumerate(groups) if chosen[n] == fits and same_layout(g[0], item)), None)
        if at is None:
            groups.append([item])
            kinds.append(kind)
            chosen.append(fits)
        else:
            groups[at].append(item)
    owner = {there: a for a, some in ready.items() for there in some} | {p.path.name: a for g, (a, _) in zip(groups, chosen, strict=True) for p in g if a}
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
        near = [p.numbers[0] for p in everything if p not in group and p.numbers]
        row |= {"number_ends_in": [apart(n, near) for n in group[0].numbers]} if group[0].numbers else {}
        when = f", from {day_name(min(days))} to {day_name(max(days))}" if days else ""
        if account:
            home.account(account)
            again = all(p.path in old for p in group)
            rest = [p for p in everything if p not in group]
            mine = [p for p in rest if owner.get(p.path.name) == account or (p.path not in files and _known(home, p.path) == account)]
            name = _build(home, account, group, [p for p in rest if p not in mine], mine) if build else ""
            if again and not name:  # `read` tells what is wrong with this file.
                out.append({"files": row["files"], "account": account, "next": "read", "say": f"{title[account]}: Sidon knows this layout."})
                continue
            row |= {"account": account, "next": "read" if name else "build"}
            row["say"] = f"{title[account]}{when}: " + (f"Sidon built the reader {name}. It reads every file of this group to the cent." if name else "build a reader for this layout.")
            if name and not {"line", "columns"} & set(load_readers(home)[name]) and group[0].pdf:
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
