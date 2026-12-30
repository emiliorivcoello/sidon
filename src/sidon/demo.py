# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The demo: an invented person with invented accounts. Every name and number is fake.

It uses the same steps as a real user: statements in PDF and CSV, a reader for each layout, the
setup answers, both systems, and the dashboard. It lives in its own folder and never touches `my/`."""

from __future__ import annotations

import os
import random
import shutil
from pathlib import Path
from typing import Any

from . import analysis, dashboard, intake, runs, setup_flow, workbook
from .home import Home, write_json
from .months import between, day_shift, last_day, shift

TODAY = "2031-07-20"
MONTHS = between("2031-01", "2031-06")
BANK, CARD, HOUSE, FUND = "Example Harbor Bank", "Sample Juniper Card", "Demo Fable Home Loans", "Specimen Lantern Invest"
PLAN = "Placeholder Cedar Retirement"

RULES = {
    "Example Foods": "Groceries", "Corner Market Sample": "Groceries", "Demo Noodle Bar": "Eating out",
    "Sample Bakery": "Eating out", "City Transit Demo": "Transport", "Fuel Stop Sample": "Transport",
    "Demo Power and Water": "Utilities", "Sample Mobile": "Utilities", "Demo Fiber": "Utilities",
    "Placeholder Pharmacy": "Health", "Demo Dental Studio": "Health", "Sample Books": "Leisure",
    "Demo Cinema": "Leisure", "Example Outfitters": "Shopping", "Sample Home Goods": "Shopping",
    "Specimen Rail Travel": "Travel", "Sample Studio Salary": "Income", "Interest earned": "Income",
}  # fmt: skip


def pdf(path: Path, rows: list[list[tuple[int, str]]]) -> None:
    """A small PDF writer: each row holds (x position, text). It needs no extra package."""
    pages = [rows[i : i + 44] for i in range(0, len(rows), 44)] or [[]]
    objects: list[bytes] = [b"<</Type/Catalog/Pages 2 0 R>>", b"", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"]
    kids = []
    for page in pages:
        draw = []
        for n, row in enumerate(page):
            for x, text in row:
                clean = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
                draw.append(f"BT /F1 10 Tf {x} {740 - n * 16} Td ({clean}) Tj ET")
        stream = "\n".join(draw).encode("cp1252")
        objects.append(b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream))
        objects.append(b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F1 3 0 R>>>>/Contents %d 0 R>>" % len(objects))
        kids.append(b"%d 0 R" % len(objects))
    objects[1] = b"<</Type/Pages/Kids[%s]/Count %d>>" % (b" ".join(kids), len(kids))
    data, places = b"%PDF-1.4\n", []
    for n, item in enumerate(objects, 1):
        places.append(len(data))
        data += b"%d 0 obj%s\nendobj\n" % (n, item)
    table = b"".join(b"%010d 00000 n \n" % p for p in places)
    data += b"xref\n0 %d\n0000000000 65535 f \n%strailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, table, len(objects) + 1, len(data))  # fmt: skip
    path.write_bytes(data)


def cash(units: int) -> str:
    return f"{'-' if units < 0 else ''}{abs(units) // 100:,}.{abs(units) % 100:02d}"


def _world() -> dict[str, list[tuple[str, str, int]]]:
    """Every transaction of the invented person, as (day, text, change of the balance)."""
    dice = random.Random(2031)
    bank: list[tuple[str, str, int]] = []
    save = [("2030-12-31", "Interest earned", 2_050)]  # So the file holds all of January.
    card: list[tuple[str, str, int]] = []
    home: list[tuple[str, str, int]] = []
    owed = 18_400_000
    for n, m in enumerate(MONTHS):
        bank += [(f"{m}-01", "Sample Studio Salary", 420_000), (f"{m}-03", f"{HOUSE} payment", -118_000),
                 (f"{m}-07", "Demo Power and Water", -(9_200 + dice.randrange(3_600))), (f"{m}-10", "Demo Fiber", -4_500),
                 (f"{m}-12", "Transfer to savings", -35_000), (f"{m}-15", f"Transfer to {FUND}", -20_000), (f"{m}-{(20, 25, 19, 27, 22, 18)[n]}", "Corner Market Sample", -(3_100 + dice.randrange(2_400)))]  # fmt: skip
        save += [(f"{m}-12", "Transfer from everyday", 35_000), (last_day(m), "Interest earned", 2_100 + 90 * n)]
        interest = owed * 4 // 1200
        owed += interest - 118_000
        home += [(f"{m}-03", "Interest charge", interest), (f"{m}-04", "Payment received", -118_000)]
    for m in between("2030-12", "2031-07"):
        for text, low, high, times in (("Example Foods", 4_200, 9_800, 4), ("Demo Noodle Bar", 1_800, 5_600, 3), ("Sample Bakery", 450, 1_300, 3),
                                       ("City Transit Demo", 3_000, 3_001, 1), ("Fuel Stop Sample", 3_400, 5_200, 1), ("Sample Mobile", 2_900, 2_901, 1)):  # fmt: skip
            for n in range(times):
                # A bank prints a shop in different ways. The dashboard shows 1 name.
                printed = ("Example Foods #0042 SPRINGFIELD", "EX *Example Foods")[n % 2] if text == "Example Foods" else text
                card.append((f"{m}-{dice.randrange(1, 28):02d}", printed, dice.randrange(low, high)))
        text, low, high = dice.choice([("Example Outfitters", 6_000, 14_000), ("Sample Home Goods", 3_500, 12_000), ("Demo Cinema", 1_800, 3_600)])
        card.append((f"{m}-{dice.randrange(1, 28):02d}", text, dice.randrange(low, high)))
    card += [("2031-02-08", "Demo Dental Studio", 18_500), ("2031-04-11", "Specimen Rail Travel", 26_400), ("2031-04-24", "Example Outfitters refund", -4_800),
             ("2031-05-06", "Sample Books", 3_250), ("2031-06-14", "Placeholder Pharmacy", 2_175)]  # fmt: skip
    return {"bank": bank, "save": save, "card": card, "home": home}


def _card_cycles(card: list[tuple[str, str, int]], bank: list[tuple[str, str, int]]) -> list[dict[str, Any]]:
    """Card months run from the 18th to the 17th, so they never match the calendar."""
    out, balance = [], 61_240
    for m in [*MONTHS, shift(MONTHS[-1], 1)]:
        start, end = f"{shift(m, -1)}-18", f"{m}-17"
        rows = [x for x in card if start <= x[0] <= end]
        pay = f"{shift(m, -1)}-28"
        if balance > 0:
            rows.append((pay, "Payment received, thank you", -balance))
            if pay >= "2031-01-01":
                bank.append((day_shift(pay, -1), f"{CARD} payment", -balance))
        rows.sort()
        total = balance + sum(x[2] for x in rows)
        out.append({"start": start, "end": end, "opening": balance, "closing": total, "rows": rows})
        balance = total
    return out


def files(folder: Path) -> None:
    """Write the fake statements."""
    folder.mkdir(parents=True, exist_ok=True)
    world = _world()
    cycles = _card_cycles(world["card"], world["bank"])
    long = lambda d: f"{d[8:]}/{d[5:7]}/{d[:4]}"  # noqa: E731
    balance = 318_455
    for m in MONTHS:
        rows = sorted(x for x in world["bank"] if x[0][:7] == m)
        page = [[(50, BANK)], [(50, "Everyday account statement")], [(50, f"Statement period {long(m + '-01')} to {long(last_day(m))}")],
                [(50, f"Opening balance {cash(balance)}")], [], [(50, "Date"), (120, "Details"), (360, "Paid out"), (440, "Paid in"), (520, "Balance")]]  # fmt: skip
        for day, text, change in rows:
            balance += change
            page.append([(50, long(day)), (120, text), (440 if change > 0 else 360, cash(abs(change))), (520, cash(balance))])
        page.append([(50, f"Closing balance {cash(balance)}")])
        pdf(folder / f"everyday-{m}.pdf", page)
    balance, rows = 1_237_950, []
    for day, text, change in sorted(world["save"]):
        balance += change
        rows.append(f"{day},{text},{cash(change).replace(',', '')},{cash(balance).replace(',', '')}")
    (folder / "savings-2031.csv").write_text("Date,Description,Amount,Balance\n" + "\n".join(reversed(rows)) + "\n")
    names = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    short = lambda d: f"{names[int(d[5:7]) - 1]} {d[8:]}"  # noqa: E731
    for c in cycles:
        page = [[(50, CARD)], [(50, f"Billing period {short(c['start'])}, {c['start'][:4]} - {short(c['end'])}, {c['end'][:4]}")],
                [(50, f"Previous balance ${cash(c['opening'])}")], [(50, f"New balance ${cash(c['closing'])}")], [], [(50, "Transactions")]]  # fmt: skip
        page += [[(50, short(d)), (110, text), (480, f"{'-' if change < 0 else ''}${cash(abs(change))}")] for d, text, change in c["rows"]]
        page.append([(50, "End of transactions")])
        pdf(folder / f"card-{c['end'][:7]}.pdf", page)
    owed = 18_400_000
    for m in MONTHS:
        rows = [x for x in world["home"] if x[0][:7] == m]
        after = owed + sum(x[2] for x in rows)
        page = [[(50, HOUSE)], [(50, f"Loan statement {long(m + '-01')} to {long(last_day(m))}")], [(50, f"Balance at start {cash(owed)}")]]
        page += [[(50, long(d)), (120, text), (440, cash(change))] for d, text, change in rows]
        page.append([(50, f"Balance at end {cash(after)}")])
        pdf(folder / f"home-loan-{m}.pdf", page)
        owed = after
    # The value of an investment moves by itself, and new money goes in each month.
    plans = (
        ("invest", FUND, "Account summary", 2_650_000, (1.012, 0.991, 1.018, 1.004, 0.987, 1.021), [(15, "Contribution received", 20_000)],
         (("Sample World Stock Fund", 0.55), ("Demo Bond Fund", 0.25), ("Example Small Company Fund", 0.15), ("Cash", 0.05))),
        ("retirement", PLAN, "Plan statement", 4_120_000, (1.009, 0.994, 1.013, 1.006, 0.992, 1.016), [(1, "Your contribution", 25_000), (1, "Employer contribution", 12_500)],
         (("Placeholder 2055 Fund", 0.8), ("Demo Stable Value Fund", 0.2))),
    )  # fmt: skip
    for name, firm, title, value, growth, moves, parts in plans:
        for m, part in zip(MONTHS, growth, strict=True):
            after = round(value * part) + sum(x[2] for x in moves)
            held = [round(after * share) for _, share in parts]
            held[-1] += after - sum(held)
            page = [[(50, firm)], [(50, f"{title} {long(m + '-01')} to {long(last_day(m))}")], [(50, f"Value at start {cash(value)}")], [],
                    *([(50, long(f"{m}-{d:02d}")), (120, text), (440, cash(change))] for d, text, change in moves), [], [(50, "Your holdings")],
                    *([(50, what), (440, cash(v))] for (what, _), v in zip(parts, held, strict=True)), [(50, f"Total {cash(after)}")], [(50, f"Value at end {cash(after)}")]]  # fmt: skip
            pdf(folder / f"{name}-{m}.pdf", page)
            value = after


def readers() -> dict[str, dict[str, Any]]:
    """What the assistant writes during the setup. These are also the worked examples in the reader skill."""
    number = r"(?P<amount>-?[\d,]+\.\d\d)"
    day = r"\d\d/\d\d/\d{4}"
    held = {"start": "^Your holdings", "stop": "^Total", "line": r"^(?P<name>.+?) (?P<value>-?[\d,]+\.\d\d)$"}
    return {
        "everyday-pdf": {
            "account": "everyday-account", "type": "pdf-columns", "detect": [BANK, "Everyday account statement"],
            "date_formats": ["%d/%m/%Y"], "decimal": ".", "period": rf"Statement period (?P<start>{day}) to (?P<end>{day})",
            "opening": rf"Opening balance {number}", "closing": rf"Closing balance {number}", "start_after": r"^Date Details",
            "stop_at": r"^Closing balance", "text_continues": True,
            "columns": {"date": [40, 115], "text": [115, 355], "down": [355, 435], "up": [435, 515], "balance": [515, 600]},
        },
        "savings-csv": {
            "account": "savings", "type": "csv", "detect": ["Date,Description,Amount,Balance"], "date_formats": ["%Y-%m-%d"],
            "columns": {"date": "Date", "text": "Description", "amount": "Amount", "balance": "Balance"}, "amount_means": "change", "decimal": ".",
        },
        "card-pdf": {
            "account": "juniper-card", "type": "pdf-text", "detect": [CARD, "Billing period"], "date_formats": ["%b %d"], "period_formats": ["%b %d, %Y"], "decimal": ".",
            "period": r"Billing period (?P<start>\w{3} \d\d, \d{4}) - (?P<end>\w{3} \d\d, \d{4})",
            "opening": r"Previous balance (?P<amount>-?\$[\d,]+\.\d\d)", "closing": r"New balance (?P<amount>-?\$[\d,]+\.\d\d)",
            "start_after": "^Transactions", "stop_at": "^End of transactions",
            "line": r"^(?P<date>[A-Z][a-z]{2} \d\d) (?P<text>.+?) (?P<amount>-?\$[\d,]+\.\d\d)$", "hints": {"^payment received": "payment"},
        },
        "home-loan-pdf": {
            "account": "home-loan", "type": "pdf-text", "detect": [HOUSE, "Loan statement"], "date_formats": ["%d/%m/%Y"], "decimal": ".",
            "period": rf"Loan statement (?P<start>{day}) to (?P<end>{day})", "opening": rf"Balance at start {number}", "closing": rf"Balance at end {number}",
            "line": rf"^(?P<date>{day}) (?P<text>.+?) {number}$", "hints": {"^interest": "interest", "^payment": "payment"},
        },
        "invest-pdf": {
            "account": "investments", "type": "pdf-text", "detect": [FUND, "Account summary"], "date_formats": ["%d/%m/%Y"], "decimal": ".",
            "period": rf"Account summary (?P<start>{day}) to (?P<end>{day})", "opening": rf"Value at start {number}", "closing": rf"Value at end {number}",
            "line": rf"^(?P<date>{day}) (?P<text>.+?) {number}$", "hints": {"^contribution": "transfer"}, "holdings": held,
        },
        "retirement-pdf": {
            "account": "retirement-plan", "type": "pdf-text", "detect": [PLAN, "Plan statement"], "date_formats": ["%d/%m/%Y"], "decimal": ".",
            "period": rf"Plan statement (?P<start>{day}) to (?P<end>{day})", "opening": rf"Value at start {number}", "closing": rf"Value at end {number}",
            "line": rf"^(?P<date>{day}) (?P<text>.+?) {number}$", "hints": {"contribution": "transfer"}, "holdings": held,
        },
    }  # fmt: skip


ANSWERS: list[Any] = [
    "My bank, my card, my investments, my retirement plan, my home and the loan for it", "USD",
    [{"name": "Everyday account", "type": "checking", "institution": BANK, "balance": "4,310.00"},
     {"name": "Savings", "type": "savings", "institution": BANK, "balance": None, "rate": "2.1"}],
    [{"name": "Investments", "institution": FUND, "balance": None}], [{"name": "Retirement plan", "institution": PLAN, "balance": None}],
    [{"name": "Home", "type": "home", "balance": {"amount": "265000.00", "date": "2031-01-01"}}], [], [],
    [{"name": "Juniper card", "institution": CARD, "balance": None, "limit": "3000.00", "rate": "19.9", "payment": "35.00", "due_day": 28}], [],
    [{"name": "Home loan", "institution": HOUSE, "balance": None, "rate": "4.0", "payment": "1180.00", "due_day": 3, "ends": "2049-05"}], [],
    "America/Denver",
    [{"name": "Sample Studio Salary", "amount": "4200.00", "every": "month"}],
    [{"name": "Home loan", "amount": "1180.00", "day": 3, "match": HOUSE}, {"name": "Power and water", "amount": "110.00", "day": 7, "match": "Demo Power and Water"},
     {"name": "Mobile phone", "amount": "29.00", "day": 15, "match": "Sample Mobile"}],
]  # fmt: skip


def notes(page: dashboard.Page, month: str) -> list[dict[str, str]]:
    """What the assistant writes about a month. Here, the sentences take their numbers from the results."""
    n = analysis.readable(page, month)
    food = next(c for c in n["categories"] if c["name"] == "Eating out")
    if month != MONTHS[-1]:
        return [{"kind": "idea", "title": "Set a limit for eating out", "text": f"Eating out took {food['amount']} this month. Choose an amount for June and look at it in the middle of the month."}]
    better = food["more_than_usual"].startswith("\u2212")
    return [
        {"kind": "report", "state": "better" if better else "mixed", "title": "Your limit for eating out",
         "text": f"You spent {food['amount']} on eating out. Your usual amount is {food['usual']}." + (" The limit helped." if better else " One more month shows if the limit helps.")},
        {"kind": "good", "title": f"You kept {n['kept_percent']} of your income", "text": f"{n['kept']} stayed with you in June. The transfer to savings and the transfer to your investments went out as planned."},
        {"kind": "idea", "title": "Decide what your cash is for", "text": f"Your bank accounts hold more than you need for the next months. Choose how much stays as a reserve. Your card is fine: it uses only {next(d['limit_used_percent'] for d in n['debts'] if 'limit_used_percent' in d)} of its limit."},
    ]  # fmt: skip


def build(folder: Path) -> Path:
    """Make the demo from nothing. Only a folder that is a demo gets replaced."""
    if folder.exists() and any(folder.iterdir()):
        if not (folder / "THIS-IS-A-DEMO").exists():
            raise setup_flow.SidonError(f"{folder} is not a demo folder. Choose another one.")
        shutil.rmtree(folder)
    changed = {"SIDON_TODAY": TODAY, "SIDON_PASSCODE": "2718281830", "SIDON_SETUP_CODE": "fake" * 6}
    before = {k: os.environ.get(k) for k in changed}
    os.environ.update(changed)
    try:
        home = Home(folder)
        home.create()
        (folder / "THIS-IS-A-DEMO").write_text("All names and numbers in this folder are fake.\n")
        for item in ANSWERS:
            setup_flow.answer(home, item)
        for name, spec in readers().items():
            write_json(home.readers / f"{name}.json", spec)
        home.save("rules", {"text": [{"match": k, "category": v} for k, v in RULES.items()], "lines": {}})
        files(home.inbox)
        for done in intake.read_inbox(home):
            if done["status"] != "added":
                raise AssertionError(done)
        step = setup_flow.question(home)
        if step["id"] == "missing":
            step = setup_flow.answer(home, "continue")
        if step["id"] != "opening":
            raise AssertionError(step)
        setup_flow.answer(home, "approve")
        runs.run_both(home, "refresh")
        for month in MONTHS:
            os.environ["SIDON_TODAY"] = f"{shift(month, 1)}-20"  # As a user does it: each close is some days after the month.
            runs.run_both(home, "close", month)
        page = dashboard.Page(home)
        for month in MONTHS[-2:]:
            analysis.save(home, page, month, notes(page, month))
        workbook.write(home)
        return dashboard.write(home, demo=True)
    finally:
        for key, old in before.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
