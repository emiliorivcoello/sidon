# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The commands. The AI assistant runs them for the user."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import (
    __version__,
    analysis,
    app,
    bills,
    closed,
    compare,
    dashboard,
    decisions,
    guess,
    intake,
    interview,
    labels,
    migrate,
    money,
    monthly,
    passcode,
    plans,
    publish,
    runs,
    setup_flow,
    shops,
    sorting,
    split,
    update,
    vault,
    workbook,
    year,
)
from .home import BLANK, GIFT, Home, SidonError, in_cloud, read_json, repo_root, write_json
from .months import check as month_check
from .months import name as month_name
from .months import shift
from .readers import ReadError, csv_reader, pdf_reader


def out(value: Any) -> None:
    print(value if isinstance(value, str) else json.dumps(value, indent=1, ensure_ascii=False), flush=True)


def protect(root: Path) -> None:
    """Turn on the commit check. Git does not turn it on by itself in a new copy."""
    if (root / ".git").exists() and (root / "hooks" / "pre-commit").exists():
        now = subprocess.run(["git", "config", "--local", "core.hooksPath"], cwd=root, capture_output=True, text=True)
        if now.stdout.strip() != "hooks":
            subprocess.run(["git", "config", "--local", "core.hooksPath", "hooks"], cwd=root, check=False)


def need_home(home: Home) -> None:
    if home.exists:
        return
    if (vault.folder() / "key.sidon").exists():
        raise SidonError("This copy has saved data, but it is not open in this session. Run `sidon open`.")
    raise SidonError("The setup has not started. Run `sidon setup`.")


def value(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return text


def typed_balance(home: Home, args: argparse.Namespace) -> tuple[int, str] | None:
    if not args.balance:
        return None
    return setup_flow.amount(home, args.balance[0]), setup_flow.day(home, args.balance[1])


def typed_period(home: Home, args: argparse.Namespace) -> tuple[str, str] | None:
    return (setup_flow.day(home, args.period[0]), setup_flow.day(home, args.period[1])) if args.period else None


def cmd_setup(home: Home, args: argparse.Namespace) -> None:
    if not home.exists and (vault.folder() / "key.sidon").exists():
        need_home(home)
    if args.action == "answer":
        if not args.value:
            raise SidonError("Give the answer: `sidon setup answer VALUE`. Run `sidon setup` to see the question.")
        # Words without quotes arrive as separate values. They belong together.
        out(setup_flow.answer(home, value(" ".join(args.value))))
    elif args.action == "add":
        need_home(home)
        if len(args.value) < 2:
            raise SidonError("Give the kind and the list: `sidon setup add card '[{\"name\": \"...\"}]'`.")
        out(setup_flow.add_later(home, args.value[0], value(" ".join(args.value[1:]))))
    elif args.action == "app":
        need_home(home)
        app.save(home, " ".join(args.value))
        if home.dashboard.exists():
            dashboard.write(home)
        out({"yes": "Go on with the skill `publish`.", "later": "Sidon suggests it 1 more time, after the next closed month.", "no": "Sidon does not suggest it again."}[app.said(home)["said"]])
    elif args.action == "again":
        need_home(home)
        out(setup_flow.again(home, " ".join(args.value)))
    else:
        out(setup_flow.question(home))
    if not home.workbook.exists():
        workbook.write(home)


def cmd_account(home: Home, args: argparse.Namespace) -> None:
    need_home(home)
    if args.account and args.field:
        out(setup_flow.change_account(home, args.account, args.field, args.value))
        return
    show = lambda v: money.show(v, home.currency)  # noqa: E731
    rows = [r for r in interview.table(home) if not args.account or r["id"] == home.account(args.account)["id"]]
    for row in rows:
        row |= {k: show(row[k]) for k in ("limit", "payment") if k in row}
        if "balance" in row:
            row["balance"] = f"{show(row['balance']['amount'])} on {row['balance']['date']}, typed by the user"
    out(rows)


def cmd_read(home: Home, args: argparse.Namespace) -> None:
    need_home(home)
    if args.file:
        found = [intake.add_file(home, Path(args.file), args.account, typed_balance(home, args), typed_period(home, args))]
    elif args.account or args.balance or args.period:
        raise SidonError("Name the file too: `sidon read FILE --balance AMOUNT DATE`.")
    else:
        found = intake.read_inbox(home)
    out({"files": found, "missing": [m["text"] for m in intake.coverage(home)]})


def cmd_sort(home: Home, args: argparse.Namespace) -> None:
    need_home(home)
    if bool(args.account) != bool(args.files):
        raise SidonError("Name the account and its files: `sidon sort --account ID FILE FILE`.")
    if args.account:
        home.account(args.account)
    out(sorting.sort(home, not args.look, args.account or "", args.files))


def cmd_statements(home: Home, args: argparse.Namespace) -> None:
    need_home(home)
    if args.take_back:
        name = intake.take_back(home, args.take_back)
        out(f"This statement does not count any more. {f'The file {name} is in the inbox again. ' if name else ''}Run `sidon refresh` when the files are right.")
        return
    if args.account:
        home.account(args.account)
    out(intake.listed(home, args.account))


def cmd_reader(home: Home, args: argparse.Namespace) -> None:
    need_home(home)
    path = Path(args.file)
    if not path.is_file():
        raise SidonError(f"There is no file {path}. Check the name and the folder.")
    if args.action == "look":
        if path.suffix.lower() != ".pdf":
            out("\n".join(csv_reader.decode(path.read_bytes(), args.encoding).splitlines()[:40]))
        elif args.positions:
            for row in pdf_reader.page_rows(path):
                print("  ".join(f"{w['x0']:.0f}-{w['x1']:.0f}:{w['text']}" for w in row))
        else:
            out("\n--- next page ---\n".join(pdf_reader.page_texts(path)))
    elif args.action == "draft":
        if path.suffix.lower() == ".pdf":
            raise SidonError("`draft` reads CSV files only. For a PDF, run `sidon reader look FILE` and write the reader from it.")
        out(csv_reader.draft(path, args.debt, args.encoding))
    else:
        if not args.reader:
            raise SidonError("Name the reader: `sidon reader test FILE --reader NAME`.")
        done = intake.test_reader(home, args.reader, path, typed_balance(home, args), typed_period(home, args))
        show = lambda v: None if v is None else money.show(v, home.currency)  # noqa: E731
        lines = done.pop("lines")
        out(done | {k: show(done[k]) for k in ("opening", "closing", "gap")} | {"count": len(lines)})
        for x in lines:
            print(f"{x['date']}  {show(x['change']):>16}  {x['hint']:<9} {x['text']}")


def make(home: Home, demo: bool = False) -> None:
    """Every output comes from here, so no output can be older than another one. The workbook comes last,
    because it can be open in another program, and then only the workbook is missing."""
    dashboard.write(home, demo)
    workbook.write(home)


def cmd_refresh(home: Home, args: argparse.Namespace) -> None:
    need_home(home)
    month = None
    if args.command == "close":
        month = month_check(args.month)
        if month >= home.today()[:7]:
            raise SidonError(f"{month_name(month)} has not ended yet.")
        if getattr(args, "accounts", None):
            monthly.answer(home, month, value(args.accounts))
        if ask := monthly.questions(home, month):
            out({"closed": False, "why": f"{month_name(month)} is not closed yet. Sidon must know the state of each account first.", "ask": ask, "accounts": monthly.look(home, month),
                 "how": monthly.HOW.format(month=month)})  # fmt: skip
            raise SystemExit(3)
    intake.look_again(home)
    row = runs.run_both(home, args.command, month, getattr(args, "changed", False))
    make(home)
    result = {"run": row["run"], "systems": row["systems"], "errors": row["errors"], "status": row.get("status"),
              "warnings": runs.warnings(home), "missing": [m["text"] for m in intake.coverage(home)],
              "dashboard": str(home.dashboard), "workbook": str(home.workbook)}  # fmt: skip
    if months := closed.changes(home):
        result["closed_months"] = [*("Expected: " + c["text"] for c in months if c["late"]), *closed.texts([c for c in months if not c["late"]])]
    if changed := interview.differs(home):
        result["details"] = changed
    if row["systems"]["comparison"] == "done":
        found = read_json(home.data / "comparison.json")["items"]
        result["differences"] = [f"{i['why'].upper()}: {i['text']}" for i in found if not month or i["month"] == month]
        result["open"] = row["open"]
    if month:
        result |= {"closed": all(v == "done" for v in row["systems"].values()), "not_complete": dashboard.Page(home).not_complete(month),
                   "accounts": {a["name"]: f"{a['state']}. {a['note']}." for a in monthly.look(home, month)}}  # fmt: skip
        if result["closed"] and (more := plans.ask(home, month)):
            result["next_month"] = more
    out(result)
    if any(v != "done" for v in row["systems"].values()):
        raise SystemExit(3)


def cmd_review(home: Home, args: argparse.Namespace) -> None:
    need_home(home)
    lines = read_json(home.data / "tracker.json", {"lines": {}})["lines"]
    show = lambda v: money.show(v, home.currency)  # noqa: E731
    found = []
    reviewed = guess.review(home, lines)
    same_start = [{"text": next(iter(sorted(group))).partition("*")[0] + "*", "shops": len(group), "sum": show(sum(g["sum"] for g in reviewed[0] if g["text"] in group))}
                  for group in shops.families(g["text"] for g in reviewed[0]).values()]  # fmt: skip
    for rows in reviewed:
        for g in rows:
            g["lines"] = [f"{x['id']} {x['date']} {show(x['flow'])}" + (f" {x['text']}" if x["text"] != g["text"] else "") for x in g["lines"][:12]]
            g |= {"sum": show(g["sum"])} | {k: [*g[k][:6], f"and {len(g[k]) - 6} more"] if len(g[k]) > 6 else g[k] for k in ("texts", "also_fits") if k in g}
        found.append(rows)
    if not args.lines:
        found = [[{k: v for k, v in g.items() if k != "lines"} for g in rows] for rows in found]
    out({"not_clear": found[0]} | ({"same_start": same_start} if same_start else {}) | {"guessed": found[1], "categories": home.settings["categories"]})


def cmd_rule(home: Home, args: argparse.Namespace) -> None:
    """One rule, or many at once in a JSON object. Everything is checked before anything is saved."""
    need_home(home)
    if args.account:
        if len(args.rule) != 1:
            raise SidonError('Give the text and the account: `sidon rule "Sample Fund" --account ID`. The category is always Transfer.')
        name = home.account(args.account)["name"]
        wanted = [(args.rule[0].strip(), "Transfer")]
    elif len(args.rule) == 1 and isinstance(many := value(args.rule[0]), dict):
        wanted = [(str(k).strip(), str(v)) for k, v in many.items()]
    elif len(args.rule) == 2:
        wanted = [(args.rule[0].strip(), args.rule[1])]
    else:
        raise SidonError('Give the text and the category: `sidon rule "Example Foods" Groceries`. Or many at once: `sidon rule \'{"Example Foods": "Groceries"}\'`.')
    known = [*home.settings["categories"], "Income", GIFT, "Transfer", "Value change", *(["Duplicate"] if args.line else [])]
    rules, lines = home.load("rules"), read_json(home.data / "tracker.json", {"lines": {}})["lines"]
    for match, category in wanted:
        if category not in known:
            raise SidonError(f"{category!r} is not a category. Categories: {', '.join(known)}. To add one, run `sidon category add NAME`.")
        if args.line and match not in lines:
            raise SidonError(f"There is no line {match!r}. Run `sidon review --lines` to see the lines with their ids.")
        if not args.line and len(match) < (3 if match.isascii() else 2):  # Some scripts write a full name with 2 signs.
            raise SidonError("Use at least 3 letters, or the rule fits too many lines.")
    for match, category in wanted:
        if args.line:
            rules["lines"][match] = category
            between = {i: a for i, a in rules.get("between", {}).items() if i != match} | ({match: args.account} if args.account else {})
            rules |= {"between": between} if between or "between" in rules else {}
        else:
            row = {"match": match, "category": category} | ({"account": args.account} if args.account else {})
            rules["text"] = [*(r for r in rules["text"] if r["match"].upper() != match.upper()), row]
    home.save("rules", rules)
    said = f"a line with {wanted[0][0]!r} is {wanted[0][1]}" if len(wanted) == 1 and not args.line else "1 line" if args.line and len(wanted) == 1 else f"{len(wanted)} rules"
    said += f" to or from {name}" if args.account else ""
    fits = [x["text"] for x in lines.values() if len(wanted) == 1 and wanted[0][0].upper() in x["text"].upper()] if not args.line else []
    shown = sorted({n.casefold(): n for n in shops.names(sorted(set(fits))).values()}.values())
    many = f" It fits {len(fits)} lines: {', '.join(shown[:6])}{f' and {len(shown) - 6} more' if len(shown) > 6 else ''}." if len(shown) > 1 else ""
    out(f"Saved: {said}.{many} Run `sidon refresh` to use it.")


def cmd_split(home: Home, args: argparse.Namespace) -> None:
    """Divide 1 line into parts. Without parts, it shows the lines with a text and their ids."""
    need_home(home)
    if args.off:
        out(f"{split.undo(home, args.line)} is 1 line again. Run `sidon refresh` to use it.")
    elif args.parts:
        out(f"Saved: {split.save(home, args.line, value(args.parts))}. Run `sidon refresh` to use it.")
    else:
        found = split.find(home, args.line)
        out("\n".join([*found[:20], *([f"and {len(found) - 20} more. Use a longer text."] if len(found) > 20 else [])]) or f"No line has the text {args.line!r}.")


def cmd_bill(home: Home, args: argparse.Namespace) -> None:
    """The answer of the user about a bill whose tip came later."""
    need_home(home)
    if not args.line:
        found = [i for i in (read_json(home.data / "comparison.json") or {"items": []})["items"] if i["id"].startswith(bills.KEY) or "bills" in i]
        out([{k: i[k] for k in ("id", "text", "bills", "fix") if k in i} for i in found])
        return
    if not args.answer:
        raise SidonError("Give the answer: `sidon bill ID one`, `sidon bill ID two`, or the final amount: `sidon bill ID 48.00`.")
    out(f"Saved: {bills.answer(home, args.line, args.answer)}. Run `sidon refresh` to use it.")


def cmd_plan(home: Home, args: argparse.Namespace) -> None:
    """The large costs that the user expects in the next month."""
    need_home(home)
    if args.costs is None:
        month = month_check(args.month) if args.month else plans.next_month(home)
        said = plans.costs(home, month)
        out(plans.ask(home) if said is None and not args.month else {"month": month, "large_costs": None if said is None else {c["name"]: money.show(c["amount"], home.currency) for c in said}})
        return
    found = plans.save(home, month_check(args.month), value(args.costs))
    names = ", ".join(f"{c['name']} {money.show(c['amount'], home.currency)}" for c in found) or "no large costs"
    out(f"Saved for {month_name(args.month)}: {names}. Run `sidon refresh` to see the forecast.")


def cmd_decision(home: Home, args: argparse.Namespace) -> None:
    """Keep a decision of the user with its date, or show all of them."""
    need_home(home)
    if args.words is None:
        out(decisions.read(home) or "There is no decision yet.")
        return
    decisions.add(home, args.words, args.result or "")
    out("Saved the decision.")


def cmd_name(home: Home, args: argparse.Namespace) -> None:
    """The name that the dashboard shows for a shop. It changes no number and no category."""
    need_home(home)
    if args.off:
        labels.remove(home, args.text or "")
        out(f"Taken away: the name for {args.text!r}. Run `sidon refresh` to use it.")
    elif args.text and args.name:
        labels.save(home, args.text, args.name)
        out(f"Saved: a text with {args.text!r} shows as {args.name!r}. Run `sidon refresh` to use it.")
    elif args.text:
        raise SidonError('Give the text and the name: `sidon name "EXMPL FDS" "Example Foods"`.')
    else:
        out({r["match"]: r["name"] for r in home.load("rules").get("names", [])})


def cmd_category(home: Home, args: argparse.Namespace) -> None:
    need_home(home)
    settings = home.settings
    if args.action:
        name = " ".join(args.name.split()) if args.name else ""
        if not name:
            raise SidonError("Give the name: `sidon category add NAME`.")
        if args.action == "add" and name.casefold() in [c.casefold() for c in (*settings["categories"], "Income", GIFT, "Transfer", "Value change", "Duplicate", "Uncategorized")]:
            raise SidonError(f"There is already a category {name!r}.")
        if args.action == "remove":
            rules = home.load("rules")
            if name not in settings["categories"]:
                raise SidonError(f"There is no category {name!r}.")
            if name in [*(r["category"] for r in rules["text"]), *rules["lines"].values(), *(p["category"] for s in rules.get("splits", {}).values() for p in s["parts"])]:
                raise SidonError(f"A rule still uses {name}. Change that rule first.")
        settings["categories"] = [*settings["categories"], name] if args.action == "add" else [c for c in settings["categories"] if c != name]
        home.save("settings", settings)
    out(settings["categories"])


def cmd_analysis(home: Home, args: argparse.Namespace) -> None:
    """The numbers of a month as text. The assistant writes the notes from them."""
    need_home(home)
    page = dashboard.Page(home)
    over = [m for m in page.months if m < page.now]
    if args.month and re.fullmatch(r"\d{4}", args.month):
        if args.notes is not None:
            raise SidonError("Notes are for a month. Give the month as YYYY-MM.")
        if args.month not in year.years(page):
            raise SidonError(f"Sidon shows a year when {year.LEAST} of its months are over. It has {len(year.months(page, args.month))} for {args.month}.")
        out(year.readable(page, args.month))
        return
    month = month_check(args.month) if args.month else over[-1] if over else ""
    if month not in page.months:
        raise SidonError(f"Sidon has no numbers for {month_name(month)}." if month else "No month is over yet.")
    if args.notes is None:
        out(analysis.readable(page, month) | {"notes": page.notes.get(month, []), "notes_of_last_month": page.notes.get(shift(month, -1), [])})
        return
    analysis.save(home, page, month, value(args.notes))
    if home.dashboard.exists():
        dashboard.write(home)
    out(f"Saved the notes of {month_name(month)}. They are on the dashboard now.")


def cmd_differences(home: Home, args: argparse.Namespace) -> None:
    need_home(home)
    if args.approve:
        saved = compare.approve(home, *args.approve)
        out(f"Saved the choice and a test for it: {saved['category']}. Both systems run again now.")
        args.command = "refresh"
        cmd_refresh(home, args)
        return
    found = read_json(home.data / "comparison.json")
    if found is None:
        raise SidonError("There is no comparison. Run `sidon refresh`.")
    out(found["items"])


def cmd_balance(home: Home, args: argparse.Namespace) -> None:
    need_home(home)
    setup_flow.type_balance(home, args.account, args.amount, args.date, args.sure)
    out("Saved. Run `sidon refresh` to use it.")


def cmd_passcode(home: Home, args: argparse.Namespace) -> None:
    saved = vault.exists()
    if not saved:
        home.create()
    if args.new_code and args.action not in ("window", "set", "cloud"):
        raise SidonError("`--new-code` goes with `window`, `set` or `cloud`.")
    if args.action == "status":
        out(passcode.state(home) + "\nOn this computer: `sidon passcode window`. In a cloud session: `sidon passcode cloud`.")
    elif args.action == "cloud":
        known = passcode.known_code(home)
        if saved and not known:
            raise SidonError(f"This copy has saved data. Put the passcode and the setup code that you have in {passcode.ENV_PASSCODE} and "
                             f"{passcode.ENV_CODE}, in the environment variables of the cloud environment of your assistant. Then start a new session.")  # fmt: skip
        if known and not args.new_code:
            # The chat keeps what this command prints. So it never prints a code that is in use.
            if passcode.from_environment(passcode.ENV_CODE):
                out("The setup code is in the environment variables of this session already. Leave it there. If the passcode is not there yet, add this line:\n\n"
                    f"{passcode.ENV_PASSCODE}=your-10-digits\n\nReplace the words with your {passcode.DIGITS} digits. Do not write them in the chat. Then start a new session.")
            else:
                out("This copy has a setup code already. Use the one from your password manager. To see it on this computer, run `sidon passcode code`.\n\n"
                    "Add these 2 lines to the environment variables of the cloud environment of your assistant:\n\n"
                    f"{passcode.ENV_PASSCODE}=your-10-digits\n{passcode.ENV_CODE}=your-setup-code\n\n"
                    "Replace the words with your own passcode and setup code. Do not write them in the chat. Then start a new session.")
            return
        out("Add these 2 lines to the environment variables of the cloud environment of your assistant. Replace the word with your "
            f"{passcode.DIGITS} digits. Then start a new session.\n\n{passcode.ENV_PASSCODE}=your-10-digits\n{passcode.ENV_CODE}={passcode.new_code()}\n\n"
            "Keep both in a password manager. Nobody can bring them back.")  # fmt: skip
    elif args.action in ("window", "set"):
        passcode.check_place(home)
        if saved and not args.restore:
            if not passcode.known_code(home):
                raise SidonError("This copy has saved data. Use `--restore`, with the passcode and the setup code that you have.")
            vault.check(home)
        if args.action == "window":
            digits, code = passcode.ask(passcode.window, args.restore)
        else:
            digits, code = passcode.ask(passcode.terminal, args.restore)
        old = passcode.get(home, to_open=True) if saved and not args.restore else None
        if args.restore:
            vault.opens((digits, code))
        elif args.new_code:
            code = passcode.new_code()
        # The file keeps the old passcode until the saved copy uses the new one.
        code = passcode.save(home, digits, code)
        if old:
            vault.change_secret(home, old, passcode.get(home))
        if saved:
            passcode.forget_before(home)
        out("The passcode is saved on this computer, outside the repository."
            + ("" if args.restore else "\n" + _show_code(code) + "\nKeep the passcode and the setup code in a password manager. Nobody can bring them back.")
            + ("\nRun `sidon open` now." if saved and not home.exists else "")
            + ("\nThe saved copy uses the new passcode now. Commit and push the vault folder. Then run `sidon publish`." if old else ""))  # fmt: skip
    elif args.action == "code":
        code = passcode.get(home, to_open=True)[1]
        said = _show_code("-".join(code[i : i + 6] for i in range(0, len(code), 6)))
        if passcode.in_environment():
            said = "This session takes the setup code from its environment variables. You see it there, in the settings of the environment."
        out(said)
    elif args.action == "change":
        new = passcode.get(home)
        if not saved:
            raise SidonError("There is no saved copy yet, so there is nothing to change. Run `sidon publish` to lock the page again.")
        old_digits = passcode.plain(passcode.from_environment("SIDON_OLD_PASSCODE"))
        old_code = passcode.from_environment("SIDON_OLD_SETUP_CODE") or new[1]
        try:
            vault.opens(new)
        except SidonError:
            if not old_digits:
                raise SidonError("Put the old passcode in SIDON_OLD_PASSCODE, in the environment variables. If the setup code changed too, "
                                 "put the old one in SIDON_OLD_SETUP_CODE. Then start a new session.") from None  # fmt: skip
            vault.change_secret(home, (old_digits, passcode.clean_code(old_code)), new)
        out("The saved copy uses the new passcode now. Commit and push the vault folder. Then run `sidon publish` to lock the page again.")
    else:
        if not args.address or not args.address.startswith("https://"):
            raise SidonError("Give the https address of your page.")
        page = args.address.split("#")[0]
        link = f"{page}#code={passcode.get(home)[1]}"
        if passcode.in_environment() or not passcode.reveal("Your private link. It is in the clipboard too. Send it only to your own devices.", link):
            # In the chat, the link would show the setup code. The page asks for the code, so the user can paste it there.
            out(f"Open {page} on the new device. Paste your setup code from the password manager, and then type the passcode.")
        else:
            out("A window on the computer shows the private link with the setup code. It is in the clipboard too.")


def _show_code(code: str) -> str:
    """Give the setup code to the user without a copy in the chat."""
    if passcode.reveal("Your setup code for new devices. It is in the clipboard too. Paste it in your password manager now.", code):
        return "A window on the computer shows the setup code for new devices. It is in the clipboard too."
    if sys.stdout.isatty():
        return f"Your setup code for new devices: {code}"
    return "To see the setup code for new devices, run `sidon passcode code` by yourself in a terminal."


def cmd_save(home: Home, args: argparse.Namespace) -> None:
    need_home(home)
    then = "They are on this computer only. Make a backup of the folder of Sidon." if where()[0]["repository"] == "none" else "Commit and push the vault folder now."
    out(f"Saved {vault.save(home)} files in sealed form in the vault folder. {then}")


def cmd_open(home: Home, args: argparse.Namespace) -> None:
    count, aside = vault.open_(home, keep_both=args.keep_both)
    out(f"Opened {count} files." + (f" The work that was not saved is in {aside}. Compare the two. That folder is not in the saved copy." if aside else ""))


def cmd_publish(home: Home, args: argparse.Namespace) -> None:
    need_home(home)
    page = publish.publish(home, Path(args.to) if args.to else None, args.anyway)
    if (page.parent / ".git").exists() or (not args.to and where()[0]["repository"] == "the user's own copy"):
        app.save(home, "yes")  # The page is on its way to the web, so there is nothing to suggest.
    out(f"The locked page is in {page.parent}. " + ("Commit and push that folder to publish it." if args.to or where()[0]["repository"] != "none" else "To see it, open index.html there."))


def where() -> tuple[dict[str, str], list[str]]:
    """The place of this copy: a cloud session or a computer, and the repository that it belongs to."""
    root, out = repo_root(), {"place": "cloud" if in_cloud() else "computer"}
    try:
        done = subprocess.run(["git", "remote", "get-url", "origin"], cwd=root, capture_output=True, text=True)
        address = done.stdout.strip() if done.returncode == 0 and (root / ".git").exists() else ""
    except OSError:
        address = ""
    source = str((read_json(root / update.LIST) or {}).get("source", ""))
    same = bool(address) and update.repository(address) == update.repository(source)
    out["repository"] = "none" if not address else "the public Sidon repository" if same else "the user's own copy"
    warnings = ["This folder is linked to the public Sidon repository, not to a private copy of the user. Never commit or push here. "
                "INSTALL.md says how to make a private copy, or how to work without one."] if same else []  # fmt: skip
    return out, warnings


def cmd_status(home: Home, args: argparse.Namespace) -> None:
    place, warnings = where()
    if not home.exists:
        saved = (vault.folder() / "key.sidon").exists()
        out({"version": __version__, **place, "started": False, "saved_data": saved, "warnings": warnings,
             "next": "sidon open" if saved else "sidon setup"})  # fmt: skip
        return
    step = setup_flow.question(home)
    out({"version": __version__, **place, "started": True, "setup": "done" if step["id"] == "done" else step,
         "accounts": [f"{a['id']}: {a['name']} ({a['kind']}, {a['source']})" for a in home.load("accounts")],
         "statements": len(intake.store(home)), "missing": [m["text"] for m in intake.coverage(home)], "not_known": interview.gaps(home), "details": interview.differs(home),
         "closed_months": closed.texts(closed.changes(home)), "warnings": warnings + runs.warnings(home), "passcode": passcode.state(home),
         **({"suggest": found} if (found := app.suggestion(home)) else {}), "saved_before": vault.exists(), "unsaved_work": not home.blank and vault.unsaved(home)})  # fmt: skip


def cmd_check(home: Home, args: argparse.Namespace) -> None:
    need_home(home)
    for name in ("settings", *BLANK):
        home.load(name)  # A damaged file stops here, with its name.
    found = [*intake.reread(home), *compare.run_tests(home)]
    out({"passed": not found, "problems": found})
    if found:
        raise SystemExit(1)


def cmd_update(home: Home, args: argparse.Namespace) -> None:
    # The numbers from before the update. The file is there until the update has compared them.
    numbers = home.path / "numbers-before-update.json"
    if args.finish:
        # A fresh process with the new code: move the data forward and compare the numbers.
        migrate.run(home)
        if home.exists and any(a.get("opening") for a in home.load("accounts")):
            row = runs.run_both(home, "refresh")
            make(home)
            before, after = read_json(numbers, {}), (read_json(home.data / "tracker.json") or {}).get("months", {})
            changed = [m for m in sorted(set(before) | set(after)) if before.get(m) != after.get(m)]
            out({"systems": row["systems"], "months_with_changed_numbers": changed})
        numbers.unlink(missing_ok=True)
        return
    if not home.exists and vault.exists():
        need_home(home)
    stopped = numbers.exists()  # The last update did not get to its end.
    if home.exists and not stopped:
        write_json(numbers, (read_json(home.data / "tracker.json") or {}).get("months", {}))
    try:
        done = update.run(args.version)
    except SidonError:
        if not stopped:
            numbers.unlink(missing_ok=True)
        raise
    if not done["new"] and not stopped:
        out(done)
        numbers.unlink(missing_ok=True)
        migrate.run(home)
        return
    root = repo_root()
    last = subprocess.run([str(root / ("sidon.cmd" if os.name == "nt" else "sidon")), "update", "--finish"], stdout=subprocess.PIPE)
    text = last.stdout.decode("utf-8", "replace").strip()
    try:
        out(done | json.loads(text or "{}"))
    except (ValueError, TypeError):  # The new version can write more than 1 result.
        out(done)
        print(text)
    raise SystemExit(last.returncode)


def cmd_demo(home: Home, args: argparse.Namespace) -> None:
    from . import demo

    out(f"The demo with fake data is ready: {demo.build(Path(args.folder) if args.folder else repo_root() / 'my-demo')}")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sidon", description="A private personal finance tracker.")
    p.add_argument("--version", action="version", version=__version__)
    s = p.add_subparsers(dest="command", required=True)

    def add(name: str, function: Any, text: str) -> argparse.ArgumentParser:
        q = s.add_parser(name, help=text, description=text)
        q.set_defaults(function=function)
        return q

    q = add("setup", cmd_setup, "Show the next setup question, answer it, or add an account later.")
    q.add_argument("action", nargs="?", choices=["answer", "add", "again", "app"])
    q.add_argument("value", nargs="*", help="answer: VALUE. add: KIND LIST. again: income, bills, time_zone or currency. app: yes, later or no.")
    q = add("account", cmd_account, "Show the accounts with their details, or correct one.")
    q.add_argument("account", nargs="?")
    q.add_argument("field", nargs="?", help=f"{', '.join(f for f in interview.WORDS if f != 'balance')}, name, kind, source, start, new, closed or remove")
    q.add_argument("value", nargs="*")
    add("status", cmd_status, "Show where the user is and what is missing.")
    q = add("sort", cmd_sort, "Sort the files in the inbox: which account, which dates, and a reader for each new layout that Sidon can prove.")
    q.add_argument("files", nargs="*", help="only these files, with --account")
    q.add_argument("--account", help="the user said that these files belong to this account")
    q.add_argument("--look", action="store_true", help="build no reader")
    q = add("read", cmd_read, "Read the statements in the inbox, or one file.")
    q.add_argument("file", nargs="?")
    q.add_argument("--account")
    q.add_argument("--balance", nargs=2, metavar=("AMOUNT", "DATE"), help="the balance that the user sees, for a file without one")
    q.add_argument("--period", nargs=2, metavar=("START", "END"), help="the dates that the user chose for the export")
    q = add("statements", cmd_statements, "List the statements that Sidon keeps, or take one back out.")
    q.add_argument("account", nargs="?")
    q.add_argument("--take-back", metavar="ID", help="it belongs to another account or was read in a wrong way")
    q = add("reader", cmd_reader, "Look at a file, draft a CSV reader, or test a reader.")
    q.add_argument("action", choices=["look", "draft", "test"])
    q.add_argument("file")
    q.add_argument("--reader")
    q.add_argument("--positions", action="store_true", help="show the horizontal position of each word")
    q.add_argument("--debt", action="store_true", help="the file is from a card or a loan")
    q.add_argument("--encoding", help="look and draft: the encoding of an old CSV file, such as shift_jis")
    q.add_argument("--balance", nargs=2, metavar=("AMOUNT", "DATE"))
    q.add_argument("--period", nargs=2, metavar=("START", "END"), help="the dates that the user chose for the export")
    q = add("balance", cmd_balance, "Type a balance for an account without statements.")
    for item in ("account", "amount", "date"):
        q.add_argument(item)
    q.add_argument("--sure", action="store_true", help="the user said that this strange balance is right")
    add("refresh", cmd_refresh, "Run both systems, compare them, and make the dashboard and the workbook.")
    q = add("close", cmd_refresh, "Close a month: the same as refresh, with a record for the month.")
    q.add_argument("month", help="YYYY-MM")
    q.add_argument("--accounts", metavar="JSON", help='what the user said about the accounts of this month, such as {"old-card": "closed 2031-06-17", "new": "no"}')
    q.add_argument("--changed", action="store_true", help="also close again each closed month that changed, after the user said yes")
    q = add("review", cmd_review, "List the texts that are not clear, and the categories that Sidon guessed.")
    q.add_argument("--lines", action="store_true", help="show each line with its id")
    q = add("analysis", cmd_analysis, "Show the numbers of a month or of a year as text, or save the notes of the assistant about it.")
    q.add_argument("month", nargs="?", metavar="YYYY-MM", help="the last month that is over, if you leave it out. A year, such as 2031, shows the whole year")
    q.add_argument("--notes", metavar="JSON", help="a list of notes, each with kind, title and text. [] takes them away")
    q = add("rule", cmd_rule, "Save a rule: every line with this text gets this category. Or many rules at once.")
    q.add_argument("rule", nargs="+", metavar="TEXT CATEGORY", help="or a JSON object with many")
    q.add_argument("--account", metavar="ID", help="give no category: this is money that goes to or comes from this account of the user")
    q.add_argument("--line", action="store_true", help="the text is the id of 1 line, and only that line gets the category")
    q = add("split", cmd_split, "Divide 1 line into parts, such as food and a gift. With a text alone, it lists the lines and their ids.")
    q.add_argument("line", metavar="ID or TEXT")
    q.add_argument("parts", nargs="?", metavar="JSON", help='such as \'{"Groceries": "60.00", "Family": "rest"}\'')
    q.add_argument("--off", action="store_true", help="take the parts away")
    q = add("bill", cmd_bill, "Say if 2 amounts are 1 bill with a tip or 2 bills. Alone, it lists the open questions.")
    q.add_argument("line", nargs="?", metavar="ID")
    q.add_argument("answer", nargs="?", help="one, two, or the final amount of the bill. forget: ask again")
    q = add("plan", cmd_plan, "The large costs that the user expects in the next month. Only the forecast uses them.")
    q.add_argument("month", nargs="?")
    q.add_argument("costs", nargs="?", help="none, or the costs with their amounts as JSON")
    q = add("decision", cmd_decision, "Keep a decision of the user with its date, or show all of them.")
    q.add_argument("words", nargs="?", help="what the user said")
    q.add_argument("result", nargs="?", help="what happened after it")
    q = add("name", cmd_name, "Choose the name that the dashboard shows for a shop, or list the names.")
    q.add_argument("text", nargs="?", help="a part of the text that the bank prints")
    q.add_argument("name", nargs="?")
    q.add_argument("--off", action="store_true", help="take the name away")
    q = add("category", cmd_category, "List the categories, add one, or remove one.")
    q.add_argument("action", nargs="?", choices=["add", "remove"])
    q.add_argument("name", nargs="?")
    q = add("differences", cmd_differences, "List the differences, or save the choice of the user for one.")
    q.add_argument("--approve", nargs=2, metavar=("ID", "CATEGORY"))
    q = add("passcode", cmd_passcode, "Create or change the passcode, or make the private link for a phone.")
    q.add_argument("action", nargs="?", default="status", choices=["status", "window", "set", "code", "cloud", "change", "link"])
    q.add_argument("address", nargs="?")
    q.add_argument("--restore", action="store_true", help="use the setup code that the user already has")
    q.add_argument("--new-code", action="store_true", help="make a new setup code too. Every device needs it")
    add("save", cmd_save, "Seal the data folder into the vault folder.")
    q = add("open", cmd_open, "Bring the saved data back into this session.")
    q.add_argument("--keep-both", action="store_true")
    q = add("publish", cmd_publish, "Lock the dashboard and put it in the docs folder.")
    q.add_argument("--to", metavar="FOLDER", help="put the locked page in another repository that holds nothing else")
    q.add_argument("--anyway", action="store_true", help="publish a page with an open error. Only when the user says so")
    add("check", cmd_check, "Read every statement again and run every saved test.")
    q = add("update", cmd_update, "Get a new version of Sidon. It never changes the user's data.")
    q.add_argument("version", nargs="?")
    q.add_argument("--finish", action="store_true", help=argparse.SUPPRESS)
    q = add("demo", cmd_demo, "Build the demo with fake data, separate from the user's data.")
    q.add_argument("folder", nargs="?")
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    protect(repo_root())
    home = Home()
    try:
        args.function(home, args)
    except (SidonError, ReadError, money.NotMoney) as exc:
        print(f"Sidon: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        what = f" ({exc.filename})" if exc.filename else ""
        print(f"Sidon: a file or a folder does not work: {exc.strerror or exc}{what}. Nothing is lost. Correct this and run the same command again.", file=sys.stderr)
        return 2
    except (IndexError, KeyError, TypeError, AttributeError) as exc:
        if args.command != "setup":
            raise
        print(f"Sidon: the answer has the wrong form ({exc!r}). Run `sidon setup` to see the form.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
