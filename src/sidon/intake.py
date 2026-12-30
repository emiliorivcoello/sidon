# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Take statements from the inbox, read them, check them, and keep them.

A statement enters the books only after its own numbers agree: opening balance + all lines =
closing balance. Sidon keeps one record for each file, in `my/data/statements.json`. Both
systems read that file. It is input, not a result."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

from . import interview, money, monthly, printed
from .home import MARKET_KINDS, Home, SidonError, is_liability, read_json, write_json
from .months import day_name, day_shift, days_apart
from .readers import ReadError, find_readers, load_readers, moves, pdf_reader, read_with
from .readers.base import Line, Statement, to_json
from .readers.numbers import differ, numbers
from .readers.totals import missing_pair

SUFFIXES = {".pdf", ".csv", ".tsv", ".txt"}
#: Files that a computer puts in a folder by itself.
NOISE = {"thumbs.db", "desktop.ini"}


def store(home: Home) -> dict[str, Any]:
    return read_json(home.data / "statements.json", {})


NO_READER = "No reader"
NOT_PROVEN = "The opening balance comes from the typed balance."


def problems(home: Home) -> dict[str, str]:
    return read_json(home.data / "problems.json", {})


def waiting(home: Home) -> list[Path]:
    """Everything in the inbox that the user put there, also a folder or a file of a wrong type."""
    home.inbox.mkdir(parents=True, exist_ok=True)
    return [p for p in sorted(home.inbox.iterdir()) if not p.name.startswith(".") and p.name.lower() not in NOISE]


def free(path: Path) -> Path:
    """A path that no file uses yet. An older file with the same name stays."""
    out, number = path, 2
    while out.exists():
        out, number = path.with_name(f"{path.stem}-{number}{path.suffix}"), number + 1
    return out


def need_currency(home: Home) -> None:
    """The currency decides how many decimals an amount has, so no amount can come before it."""
    if not home.settings.get("currency"):
        raise SidonError("Sidon does not know your currency yet. Run `sidon setup` and answer the questions first.")


def check(home: Home, account: dict[str, Any], statement: Statement, path: Path | None = None, spec: dict[str, Any] | None = None) -> list[str]:
    """Every reason why this statement cannot be trusted. An empty list means that it can."""
    currency = home.currency
    out = []
    if statement.start > statement.end:
        out.append("The period starts after it ends.")
    if statement.end > home.today():
        out.append(f"The period ends on {statement.end}, which is in the future. Check the date format of the reader.")
    gap = statement.gap()
    if gap is not None and gap != 0 and account["kind"] not in MARKET_KINDS:
        out.append(
            "The lines do not add up to the printed balances. Opening "
            f"{money.show(statement.opening or 0, currency)} plus lines "
            f"{money.show(sum(x.change for x in statement.lines), currency, True)} is not the closing "
            f"{money.show(statement.closing or 0, currency)}. The difference is {money.show(gap, currency)}."
        )
    if path and account["kind"] in ("bank", "card") and (lost := missing_pair(path, statement, currency, is_liability(account), spec)):
        out.append(lost)
    if path and account["kind"] in MARKET_KINDS and (spec or {}).get("totals") is not False:
        text, sure = moves.wrong(path, statement, currency, spec)
        out += [text] if sure else []
    if account["kind"] in ("loan", "mortgage") and (statement.opening or 0) < 0:
        out.append(f"The loan would start with {money.show(statement.opening or 0, currency)}, so the lender would owe the user money. "
                   "A sign or a column of the reader is wrong. What the user owes is positive.")  # fmt: skip
    if statement.closing is None:
        out.append(f"The file shows no closing balance, and its last line is from {statement.end}. Ask the user which balance the bank showed at the time "
                   "of the download, and on which day that was. A balance from another moment does not fit the lines. Then run `sidon read FILE --balance AMOUNT DATE`.")  # fmt: skip
    elif statement.opening is None and account["kind"] not in MARKET_KINDS:
        out.append('The reader finds no opening balance, so nothing proves that every line is there. Add "opening" to the reader.')
    whole = sum(v for _, v in statement.holdings)
    if statement.holdings and statement.closing is not None and whole != statement.closing:
        out.append(f"The holdings add up to {money.show(whole, currency)}, but the statement closes with {money.show(statement.closing, currency)}. "
                   "One is missing, or the cash in the account is not in the list.")  # fmt: skip
    for line in statement.lines:
        if not day_shift(statement.start, -45) <= line.date <= day_shift(statement.end, 5):
            out.append(f"A line dated {line.date} is far outside the period.")
            break
    return out


def _own_number(path: Path) -> str:
    """The number of the account, if this PDF prints only 1. Sidon compares it and does not save it."""
    try:
        found = numbers([" ".join(r.split()) for r in "\n".join(pdf_reader.page_texts(path)).splitlines()], 99) if path.suffix.lower() == ".pdf" else []
    except ReadError:
        return ""
    return found[0] if len(found) == 1 else ""


def kept_number(home: Home, account_id: str) -> str:
    """The number that the newest statement of this account prints."""
    mine = sorted(((r["end"], r["file"]) for r in store(home).values() if r["account"] == account_id and r["file"].lower().endswith(".pdf")), reverse=True)
    return next((n for _, file in mine[:3] if (home.path / file).is_file() and (n := _own_number(home.path / file))), "")


def other_number(home: Home, account_id: str, path: Path) -> bool:
    """Do the last 4 digits agree, and the digits in front of them do not? Then the file belongs to another account at the same bank."""
    here, kept = _own_number(path), kept_number(home, account_id)
    return here[-4:] == kept[-4:] and differ(here, kept)


#: Banks print the day of the purchase or of the posting, so a balance can be some days early or late.
NEAR = 4


def _through(sheet: Any, day: str) -> set[int]:
    """Each balance that the account had around this day, line by line."""
    first, last = day_shift(day, -NEAR), day_shift(day, NEAR)
    now, out = sheet["opening"], {sheet["opening"]} if sheet["start"] >= first else set()
    for x in sorted(sheet["lines"], key=lambda x: x["posted"]):
        out |= {now} if x["posted"] >= first else set()
        now += x["change"]
        out |= {now} if first <= x["posted"] <= last else set()
        if x["posted"] > last:
            break
    else:
        out.add(now)
    return out


def _clash(home: Home, account: dict[str, Any], record: dict[str, Any]) -> str:
    """Another statement of this account for the same days, and their balances do not fit. Then 1 of them belongs to another account."""
    if account["kind"] in MARKET_KINDS or None in (record["opening"], record["closing"]) or record.get("typed_balance"):
        return ""
    for key, r in store(home).items():
        if r["account"] != account["id"] or None in (r["opening"], r["closing"]) or r.get("typed_balance"):
            continue
        a, b = sorted((r, record), key=lambda s: (s["start"], s["end"]))
        if day_shift(b["start"], 2 * NEAR) > min(a["end"], b["end"]):
            continue  # The day of a bill can move, so the first days say nothing.
        early, late = (a, b) if a["end"] <= b["end"] else (b, a)
        if b["opening"] not in _through(a, b["start"]) and early["closing"] not in _through(late, early["end"]):
            return (f"Sidon already has a statement of {account['name']} from {day_name(r['start'])} to {day_name(r['end'])}, and the balances of the 2 files do not fit together. "
                    f"So 1 of them belongs to another account. Sort this file with its account: `sidon sort --account ID FILE`. If the other file is wrong, take it back first: `sidon statements --take-back {key}`.")  # fmt: skip
    return ""


def with_balance(statement: Statement, closing: int, day: str) -> Statement:
    """Use a balance that the user reads on the bank's site for a file that prints none."""
    if statement.closing is not None:
        # A typed number must never hide that the printed numbers do not agree.
        raise SidonError(f"The file prints its own closing balance on {statement.end}. Read it without `--balance`.")
    if day < statement.end:
        raise SidonError(f"The balance must be from {statement.end} or later.")
    statement.closing = closing
    statement.end = day
    if statement.opening is None:
        statement.opening = closing - sum(line.change for line in statement.lines)
        statement.notes.append(NOT_PROVEN)
    statement.notes.append("The user typed the closing balance.")
    return statement


def with_period(statement: Statement, start: str, end: str) -> Statement:
    """Use the dates that the user chose for an export. Quiet days at the edges have no lines."""
    days = [x.posted or x.date for x in statement.lines]
    if start > end:
        raise SidonError("The period starts after it ends. Give the start date first.")
    if days and (min(days) < start or max(days) > end):
        raise SidonError(f"The file has lines outside {start} to {end}. Its lines go from {min(days)} to {max(days)}.")
    statement.start, statement.end, statement.guess = start, end, False
    return statement


#: So many days, a bank can send a bill earlier or later than 1 month after the last one.
MOVES = 7


def _join(records: dict[str, Any], account_id: str) -> None:
    """A bill that prints only its last day starts on the day after the bill before it."""
    mine = sorted((r for r in records.values() if r["account"] == account_id), key=lambda r: r["end"])
    for before, r in zip([None, *mine], mine, strict=False):
        if guess := r.get("guess"):
            begins = day_shift(before["end"], 1) if before else guess
            r["start"] = begins if begins <= r["end"] and days_apart(begins, guess) <= MOVES else guess


def add_file(home: Home, path: Path, account_id: str | None = None, balance: tuple[int, str] | None = None,
             period: tuple[str, str] | None = None) -> dict[str, Any]:  # fmt: skip
    """Read one file. Keep it if it passes the check. Record the problem if it does not."""
    need_currency(home)
    if account_id:
        home.account(account_id)  # An unknown account is an error of the command, not of the file.
    if path.is_dir():
        raise SidonError(f"{path.name} is a folder. Put it in the inbox and run `sidon sort`.")
    if not path.exists():
        raise SidonError(f"There is no file {path}. Check the name and the folder.")
    if path.suffix.lower() == ".zip" and path.name in problems(home):
        return {"file": path.name, "status": "problem", "problem": problems(home)[path.name]}
    if path.suffix.lower() not in SUFFIXES:
        return _problem(home, path, "Sidon reads PDF and CSV files only. Download the statement as PDF or CSV, or leave this file out.")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:20]
    records = store(home)
    old = [r for key, r in records.items() if key.partition("-")[0] == digest and account_id in (None, r["account"])]
    if old and not (balance or period):  # New typed numbers correct the old ones.
        _done(home, path)
        return {"file": path.name, "status": "known", "account": old[0]["account"]}
    found, issues = [], []
    try:
        specs = find_readers(home, path, account_id)
        if not specs:
            wanted = f" for the account {account_id}" if account_id else ""
            raise ReadError(f"{NO_READER}{wanted} knows this layout yet. Build one with the user's file.")
        for spec in specs:
            account = _account_of(home, spec)
            if not account_id and other_number(home, account["id"], path):
                raise ReadError(f"The last 4 digits of the account number are the same as for {account['name']}, but the digits before them are not. "
                                "So this is another account. Run `sidon sort`.")  # fmt: skip
            found.append((spec, account, _full(home, path, spec, balance, period)))
            issues += check(home, account, found[-1][2], path, spec)
            if clash := _clash(home, account, to_json(account["id"], found[-1][2]) | ({"typed_balance": balance} if balance else {})):
                issues.append(clash)
    except ReadError as exc:
        return _problem(home, path, str(exc))
    if issues:
        return _problem(home, path, " ".join(issues))
    # Every account in the file is right, so now all of them can be kept.
    rows = [_keep(home, path, digest if len(found) == 1 else f"{digest}-{n}", *item, balance, period) for n, item in enumerate(found, 1)]
    _done(home, path)
    return rows[0] | ({"more": rows[1:]} if rows[1:] else {})


def _keep(home: Home, path: Path, key: str, spec: dict[str, Any], account: dict[str, Any], statement: Statement, balance: Any, period: Any) -> dict[str, Any]:
    records = store(home)
    record = to_json(account["id"], statement) | {"reader": spec["id"], "name": path.name}
    record |= {k: list(v) for k, v in (("typed_balance", balance), ("typed_period", period)) if v}
    twin = next((r for r in records.values() if _same(r, record)), None)
    if twin:
        return {"file": path.name, "status": "known", "account": account["id"]}
    if "-" not in key:  # In a file with 2 accounts, nothing shows which account a limit or a rate belongs to.
        record["details"] = _details(home, path, account, record, spec)
    if account["kind"] in MARKET_KINDS:
        record["moves"] = moves.wrong(path, statement, home.currency, spec)[0] if spec.get("totals") is not False else ""
    kept = home.files / account["id"] / f"{key}{path.suffix.lower()}"
    kept.parent.mkdir(parents=True, exist_ok=True)
    if not kept.exists():
        shutil.copy2(path, kept)
    record["file"] = kept.relative_to(home.path).as_posix()
    records[key] = record
    _join(records, account["id"])
    write_json(home.data / "statements.json", records)
    interview.refill(home, account["id"])
    return {"file": path.name, "status": "added", "account": account["id"], "start": record["start"],
            "end": record["end"], "lines": len(record["lines"]), "opening": record["opening"],
            "closing": record["closing"], "gap": statement.gap()} | ({"look": record["moves"]} if record.get("moves") else {})  # fmt: skip


def _details(home: Home, path: Path, account: dict[str, Any], record: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    formats = [*spec.get("period_formats", []), *spec.get("date_formats", [])]
    return printed.details(path, account, home.currency, record["start"], record["end"], formats)


def _look_at_moves(home: Home) -> None:
    """Look for new money in the statements of investments that came in before Sidon checked it."""
    records, readers = store(home), load_readers(home)
    market = {a["id"] for a in home.load("accounts") if a["kind"] in MARKET_KINDS}
    old = [r for r in records.values() if r["account"] in market and "moves" not in r]
    for r in old:
        path, spec = home.path / r["file"], readers.get(r["reader"], {})
        r["moves"] = ""
        if path.is_file() and spec.get("totals") is not False:
            sheet = Statement(r["start"], r["end"], [Line(x["date"], x["text"], x["change"], hint=x["hint"]) for x in r["lines"]], r["opening"], r["closing"])
            try:
                r["moves"] = moves.wrong(path, sheet, home.currency)[0]
            except ReadError:
                continue  # A file that was kept can be a scan that a reader of the user reads.
    if old:
        write_json(home.data / "statements.json", records)


def look_again(home: Home) -> None:
    """Take the details from the newest statement of each account that came in before Sidon could read them."""
    _look_at_moves(home)
    records, readers, changed = store(home), load_readers(home), []
    for a in home.load("accounts"):
        mine = [(r["end"], key) for key, r in records.items() if r["account"] == a["id"]]
        key = max(mine)[1] if mine else ""
        if not key or "-" in key or "details" in (record := records[key]):
            continue
        path = home.path / record["file"]
        record["details"] = _details(home, path, a, record, readers.get(record["reader"], {})) if path.is_file() else {}
        changed.append(a["id"])
    if changed:
        write_json(home.data / "statements.json", records)
    for account_id in changed:
        interview.refill(home, account_id)


def _account_of(home: Home, spec: dict[str, Any]) -> dict[str, Any]:
    try:
        return home.account(spec["account"])
    except SidonError as exc:
        raise ReadError(f"The reader {spec['id']} names a wrong account. {exc}") from exc


def _full(home: Home, path: Path, spec: dict[str, Any], balance: Any = None, period: Any = None) -> Statement:
    statement = read_with(home, path, spec)
    if period:
        statement = with_period(statement, *period)
    return with_balance(statement, *balance) if balance else statement


def _same(a: dict[str, Any], b: dict[str, Any]) -> bool:
    keys = ("account", "end", "opening", "closing")
    return (a.get("guess") or a["start"]) == (b.get("guess") or b["start"]) and all(a[k] == b[k] for k in keys) and [x["id"] for x in a["lines"]] == [x["id"] for x in b["lines"]]


def note_problem(home: Home, name: str, text: str) -> None:
    write_json(home.data / "problems.json", problems(home) | {name: text})


def _problem(home: Home, path: Path, text: str) -> dict[str, Any]:
    note_problem(home, path.name, text)
    return {"file": path.name, "status": "problem", "problem": text}


def _clear_problem(home: Home, name: str) -> None:
    known = problems(home)
    if known.pop(name, None) is not None:
        write_json(home.data / "problems.json", known)


def _done(home: Home, path: Path) -> None:
    """Take a file that is done out of the inbox. A file outside the inbox stays where it is."""
    if path.parent.resolve() == home.inbox:
        path.unlink()
    _clear_problem(home, path.name)


def read_inbox(home: Home) -> list[dict[str, Any]]:
    from .sorting import gather  # It imports this module.

    gather(home)
    files = waiting(home)
    for name in set(problems(home)) - {p.name for p in files}:
        _clear_problem(home, name)
    return [add_file(home, path) for path in files]


def test_reader(home: Home, reader_id: str, path: Path, balance: tuple[int, str] | None = None,
                period: tuple[str, str] | None = None) -> dict[str, Any]:  # fmt: skip
    """Read a file and show the result, but keep nothing."""
    spec = load_readers(home).get(reader_id)
    if spec is None:
        known = ", ".join(load_readers(home)) or "none yet"
        raise SidonError(f"There is no reader {reader_id!r} in {home.readers}. Readers: {known}.")
    need_currency(home)
    account = _account_of(home, spec)
    statement = _full(home, path, spec, balance, period)
    issues = check(home, account, statement, path, spec)
    try:
        if reader_id not in [r["id"] for r in find_readers(home, path)]:
            issues.append('The "detect" texts of the reader do not find this file.')
    except ReadError as exc:
        issues.append(str(exc))
    # A typed balance makes the opening balance from the lines. So the sum always agrees, also when a column is wrong.
    open_question = NOT_PROVEN in statement.notes
    note = ("The file prints no balance, so no number in it proves the lines. Compare each line with the file. Then ask the user if the balance on "
            f"{day_shift(statement.start, -1)} was {money.show(statement.opening or 0, home.currency)}.") if open_question else ""  # fmt: skip
    return {"passed": False if issues else "not proven" if open_question else True} | ({"note": note} if note else {}) | {
        "account": account["name"], "liability": is_liability(account), "start": statement.start,
        "end": statement.end, "opening": statement.opening, "closing": statement.closing,
        "gap": statement.gap(), "issues": issues,
        "lines": [vars(line) for line in statement.lines],
    }  # fmt: skip


def listed(home: Home, account_id: str | None = None) -> list[dict[str, Any]]:
    """The statements that Sidon keeps, the oldest first."""
    rows = [{"id": key, "account": r["account"], "start": r["start"], "end": r["end"], "lines": len(r["lines"]), "file": r["name"], "reader": r["reader"]}
            for key, r in store(home).items() if account_id in (None, r["account"])]  # fmt: skip
    return sorted(rows, key=lambda r: (r["account"], r["start"], r["end"]))


def take_back(home: Home, key: str) -> str:
    """Take a statement out of the books, such as one that belongs to another account. The file goes back to the inbox."""
    records = store(home)
    if key not in records:
        raise SidonError(f"There is no statement {key!r}. Run `sidon statements` to see the list.")
    digest = key.partition("-")[0]
    names, owners = [], set()
    for other in [k for k in records if k.partition("-")[0] == digest]:  # Every account of a file goes out together.
        record = records.pop(other)
        owners.add(record["account"])
        kept = home.path / record["file"]
        if kept.is_file() and not names:
            home.inbox.mkdir(parents=True, exist_ok=True)
            names.append(free(home.inbox / record["name"]).name)
            shutil.copy2(kept, home.inbox / names[0])
        kept.unlink(missing_ok=True)
    for account_id in owners:
        _join(records, account_id)
    write_json(home.data / "statements.json", records)
    for account_id in owners:
        interview.refill(home, account_id)
    return names[0] if names else ""


def reread(home: Home) -> list[str]:
    """Read every kept file again. A reader change must not change an accepted statement."""
    readers = load_readers(home)
    out = []
    for record in store(home).values():
        label = f"{record['account']} {record['start']} to {record['end']}"
        spec = readers.get(record["reader"])
        path = home.path / record["file"]
        if spec is None or not path.exists():
            out.append(f"{label}: the reader or the file is missing.")
            continue
        try:
            statement = _full(home, path, spec, record.get("typed_balance"), record.get("typed_period"))
        except (ReadError, SidonError) as exc:
            out.append(f"{label}: {exc}")
            continue
        if not _same(to_json(record["account"], statement), record):
            out.append(f"{label}: the reader now gives a different result.")
    return out



def _has_reader(home: Home, path: Path) -> bool:
    try:
        return path.is_file() and bool(find_readers(home, path))
    except ReadError:
        return False


def _too_early(account: dict[str, Any], mine: list[dict[str, Any]], own_start: dict[str, Any]) -> dict[str, Any] | None:
    """Statements from before the starting balance. Their lines do not count, and the user must know that.
    If the user chose the day of the starting balance, it is right."""
    begins = (account.get("opening") or {}).get("date", "")
    early = [r for r in mine if r["start"] <= begins and r["opening"] is not None]
    if not early or account["id"] in own_start:
        return None
    first, last = early[0]["start"], min(begins, max(r["end"] for r in early))
    return {"account": account["id"], "name": account["name"], "type": "early", "from": first, "to": last,
            "text": f"{account['name']}: Sidon has statements for {day_name(first)} to {day_name(last)}, but it counts this account only after {day_name(begins)}. "
                    f"To count the earlier days too, run `sidon account {account['id']} start again`."}  # fmt: skip


def coverage(home: Home) -> list[dict[str, Any]]:
    """What is missing, for each account: no statement, a gap in the dates, or an old statement."""
    records = store(home)
    today = home.today()
    own_start = home.load("setup").get("openings", {})
    out = []
    for account in home.load("accounts"):
        mine = sorted((r for r in records.values() if r["account"] == account["id"]), key=lambda r: (r["start"], r["end"]))
        if account.get("closed"):
            if strange := monthly.after_the_end(home, account, mine, lambda v: money.show(v, home.currency)):
                out.append({"account": account["id"], "name": account["name"], "type": "closed", "text": strange})
            continue
        if account["source"] == "manual":
            typed = [b["date"] for b in home.load("balances") if b["account"] == account["id"]]
            if not typed:
                out.append({"account": account["id"], "name": account["name"], "type": "no-balance",
                            "text": f"{account['name']}: type a balance."})  # fmt: skip
            elif ask := monthly.old_value(home, account, typed, day_shift(today, -monthly.WAIT)):
                out.append({"account": account["id"], "name": account["name"], "type": "old-value", "text": ask})
            continue
        if not mine:
            out.append({"account": account["id"], "name": account["name"], "type": "no-statement",
                        "text": f"{account['name']}: there is no statement yet."})  # fmt: skip
            continue
        if unread := [r for r in mine if r.get("moves")]:
            out.append({"account": account["id"], "name": account["name"], "type": "moves",
                        "text": f"{account['name']}: its statement until {day_name(unread[-1]['end'])} shows money that went in or out, and Sidon does not count it yet. "
                                "So it shows no growth for this account. Ask your assistant to correct the reader."})  # fmt: skip
        if early := _too_early(account, mine, own_start):
            out.append(early)
        reach, closing, lost = mine[0]["end"], mine[0]["closing"], monthly.overdue(home, account, mine)
        for r in mine[1:]:
            # Days without a line are not a gap when the next file opens with the last balance.
            joined = closing is not None and r["opening"] == closing
            if r["start"] > day_shift(reach, 1) and not joined:
                first, last = day_shift(reach, 1), day_shift(r["start"], -1)
                out.append({"account": account["id"], "name": account["name"], "type": "gap",
                            "from": first, "to": last,
                            "text": f"{account['name']}: no statement covers {first} to {last}."})  # fmt: skip
                lost = [x for x in lost if not first <= x[0] <= last]
            elif r["start"] == day_shift(reach, 1) and None not in (closing, r["opening"]) and not joined and account["kind"] not in MARKET_KINDS:
                out.append({"account": account["id"], "name": account["name"], "type": "break", "from": r["start"], "to": r["start"],
                            "text": f"{account['name']}: the statement from {r['start']} opens with {money.show(r['opening'], home.currency)}, but the one before it "
                                    f"closed with {money.show(closing, home.currency)}. One of the 2 can belong to another account."})  # fmt: skip
            if r["end"] >= reach:
                reach, closing = r["end"], r["closing"]
        # The balance before and after the hole is the same, but the bank sends a statement for each month.
        for kind, some in (("gap", [x for x in lost if x[0] <= reach]), ("old", [x for x in lost if x[0] > reach])):
            if some:
                out.append({"account": account["id"], "name": account["name"], "type": kind, "from": some[0][0], "to": some[-1][1], "text": monthly.text(account, some)})
    for name, text in sorted(problems(home).items()):
        if text.startswith(NO_READER) and _has_reader(home, home.inbox / name):
            text = "There is a reader for it now. Run `sidon read`."
        out.append({"account": None, "name": name, "type": "unreadable", "text": f"{name}: {text}"})
    return out
