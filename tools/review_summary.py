#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Say in plain words what a pull request changes, for a person who does not read code.

    python tools/review_summary.py BASE HEAD --repo FOLDER --before DEMO --after DEMO --out FILE

BASE and HEAD are commits in the git repository in FOLDER. The 2 demo folders come from `sidon demo`, one with
the old and one with the new code. GitHub does this for each pull request (.github/workflows/review.yml).

A pull request is untrusted. This program runs nothing from it and reads its files only as text. It never stops
a pull request: the exit code is always 0. It finds what is easy to see. It does not replace a review."""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sidon import money, months  # noqa: E402

#: What an AI assistant can read as an order. Each assistant has its own names for such files, so every unknown folder with a dot and every
#: unknown text file counts. A new one could replace the rules in AGENTS.md without a word.
ORDERS = r"\.(?!git)[^/]+(/.*)?|\.github/(?!workflows/|ISSUE_TEMPLATE/|pull_request_template\.md).*\.md|(?!(guide|demo|tools)/)(.*/)?(?!(README|CHANGELOG|CONTRIBUTING|SECURITY|NOTICE)\.md)[^/]+\.md"

#: The parts of Sidon in words. The first match counts.
PARTS = [
    (r"src/sidon/(tracker|books)/.*|src/sidon/(compare|money|months|runs)\.py", "Calculation of the numbers"),
    (r"src/sidon/readers/.*|src/sidon/intake\.py", "Reading of statements"),
    (r"src/sidon/(guard|crypt|vault|passcode|publish)\.py|src/sidon/assets/(lock\.html|sw\.js)|hooks/.*|\.git\w+|tools/(scan_private|private_words)\.py",
     "Security and private data"),
    (r"src/sidon/(update|migrate)\.py|core-files\.json|sidon(\.cmd)?", "Start and update of Sidon"),
    (r"src/sidon/demo\.py|demo/.*", "Demo"),
    (r"src/sidon/(dashboard|workbook)\.py|src/sidon/assets/.*", "Dashboard and workbook"),
    (r"src/sidon/.*", "Setup and commands"),
    (ORDERS, "Instructions for the AI assistant"),
    (r"\.github/workflows/.*", "Automatic checks on GitHub (workflows)"),
    (r"pyproject\.toml", "Programs that Sidon needs (dependencies)"),
    (r"tests/.*", "Tests"),
    (r"\.github/.*|tools/(?!guide/|build_guide).*", "Tools of the project"),
    (r"guide/.*|tools/.*|[^/]+\.md|LICENSE", "Guide and texts"),
    (r".*", "Other files"),
]  # fmt: skip

#: Files where a mistake or a trick does the most damage, and why.
SENSITIVE = [
    (r"src/sidon/guard\.py|hooks/.*", "the guard. It stops private files before they get into git"),
    (r"src/sidon/crypt\.py", "the encryption"),
    (r"src/sidon/vault\.py", "the sealed copy of the data"),
    (r"src/sidon/passcode\.py", "the passcode and the setup code"),
    (r"src/sidon/publish\.py|src/sidon/assets/(lock\.html|sw\.js)", "the locked page for the phone"),
    (r"src/sidon/update\.py|src/sidon/migrate\.py|sidon(\.cmd)?", "the start or the update. It runs on the computer of each user"),
    (r"src/sidon/intake\.py", "the check that each statement fits to the cent"),
    (r"\.github/workflows/.*", "the automatic checks on GitHub. This text can be wrong then, because a workflow makes it"),
    (r"tools/(scan_private|private_words|review_summary|release)\.py|\.git\w+", "the checks for private data and for this text"),
    (ORDERS, "the instructions for the AI assistant. The assistant of each user follows them"),
    (r"tests/(conftest|test_independence|test_guard|test_scan_private)\.py", "a test that protects the other tests, the 2 systems or private data"),
]  # fmt: skip

CODE = {".py", ".js", ".mjs", ".html", ".svg", ".css", ".sh", ".cmd", ".bat", ".ps1", ".yml", ".yaml", ".toml", ""}
#: What new code can do, and how it looks. A clever author can hide it, so a clean result proves nothing.
RISKS = [
    ("It can contact the internet", r"\b(?:urllib|httpx|aiohttp|http\.client|socket|ftplib|smtplib|websockets?|paramiko)\b|\bimport requests\b|\brequests\.\w+\("
     r"|\bfetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon|importScripts|\b(?:curl|wget|Invoke-WebRequest)\b"),
    ("It starts another program", r"\bsubprocess\b|\bos\.(?:system|popen|exec\w*|spawn\w*|startfile)\b|\bpty\.|child_process"),
    ("It runs text as code", r"(?<![\w.])(?:eval|exec|compile)\(|\b__import__\b|\bimportlib\b|\bnew Function\b|\b(?:pickle|marshal|ctypes|runpy)\b|\|\s*(?:sh|bash)\b"),
    ("It hides text in another form", r"\bb64decode\b|\bfromhex\b|\bunhexlify\b|\batob\(|(?:\\x[0-9a-f]{2}){8}|[A-Za-z0-9+/]{200}"),
    ("It reads the passcode, the setup code or the environment", r"SIDON_(?:OLD_)?(?:PASSCODE|SETUP_CODE)|\.config/sidon|\bos\.environ\b|\bgetenv\b"),
    ("It loads a program from the internet", r"\b(?:pip|npm|npx|uv|uvx|brew|apt|apt-get)\s+(?:install|add|run|--from)\b|^\s*(?:-\s+)?uses:"),
    ("It gives a workflow more rights", r"pull_request_target|workflow_run|\bwrite-all\b|:\s*write\b|\bsecrets\.|self-hosted"),
]  # fmt: skip
#: Characters that nobody sees, or that change the order of the text on the screen.
HIDDEN = re.compile("[\u00ad\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]")
ADDRESS = re.compile(r"https?://([\w.-]+)", re.I)
GENERATED = re.compile(r"core-files\.json|guide/.*|demo/.*")
LOOK_AT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".xlsx", ".csv", ".zip"}
LIMIT = 30


def safe(text: object, size: int = 90) -> str:
    """Text from the pull request, without signs that can change how this summary looks."""
    clean = re.sub(r"[^\w ./:+%$€£¥\u2212(),-]", "?", str(text)).replace("://", ":")
    return clean if len(clean) <= size else clean[:size] + "..."


def code(text: object) -> str:
    return f"`{safe(text)}`"


def some(names: list[str], limit: int = 8) -> str:
    more = f" and {len(names) - limit} more" if len(names) > limit else ""
    return ", ".join(code(n) for n in names[:limit]) + more


def count(number: int, one: str, many: str = "") -> str:
    return f"{number:,} {one if number == 1 else many or one + 's'}"


def git(repo: Path, *args: str) -> bytes:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if done.returncode:
        raise RuntimeError(f"git {args[0]} failed")
    return done.stdout


@dataclass
class File:
    path: str
    mode: str = ""
    data: bytes = b""

    @property
    def text(self) -> str:
        return "" if b"\0" in self.data[:8000] else self.data.decode("utf-8", "replace")


@dataclass
class Change:
    path: str
    old: File | None
    new: File | None
    added: list[tuple[int, str]] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)


def files(repo: Path, commit: str) -> dict[str, tuple[str, str]]:
    rows = git(repo, "ls-tree", "-r", "-z", "--full-tree", commit).decode("utf-8", "replace").split("\0")
    return {path: (facts.split()[0], facts.split()[2]) for facts, _, path in (r.partition("\t") for r in rows) if path}


def read(repo: Path, path: str, found: dict[str, tuple[str, str]]) -> File | None:
    if path not in found:
        return None
    mode, blob = found[path]
    return File(path, mode, b"" if mode == "160000" else git(repo, "cat-file", "blob", blob))


def changes(repo: Path, base: str, head: str) -> list[Change]:
    old, new = files(repo, base), files(repo, head)
    out = []
    for path in sorted(old.keys() | new.keys()):
        if old.get(path) == new.get(path):
            continue
        item = Change(path, read(repo, path, old), read(repo, path, new))
        # --text: a pull request can mark a file as "binary" to hide its lines. Settings in its files must not count here.
        rows = git(repo, "diff", "--text", "--no-ext-diff", "--no-textconv", "--no-renames", "--no-color", "--unified=0", base, head, "--", f":(literal){path}")
        at, started = 0, False
        for row in rows.decode("utf-8", "replace").split("\n"):
            if found := re.match(r"@@ -\S+ \+(\d+)", row):
                at, started = int(found[1]), True
            elif started and row.startswith("+"):
                item.added.append((at, row[1:]))
                at += 1
            elif started and row.startswith("-"):
                item.removed.append(row[1:])
        out.append(item)
    return out


def part(path: str) -> str:
    return next(name for pattern, name in PARTS if re.fullmatch(pattern, path))


def size(found: list[Change]) -> str:
    own = [c for c in found if not GENERATED.fullmatch(c.path) and Path(c.path).suffix not in LOOK_AT]
    new, gone = sum(len(c.added) for c in own), sum(len(c.removed) for c in own)
    word = "small" if new + gone <= 100 else "medium" if new + gone <= 400 else "large. A large change is hard to check. You can ask for smaller parts"
    return f"{word}. {count(len(found), 'file')}, {count(new, 'new line')}, {count(gone, 'removed line')}."


# What needs a close look


def warnings(repo: Path, base: str, found: list[Change]) -> list[str]:
    out = []
    for pattern, why in SENSITIVE:
        if names := [c.path for c in found if re.fullmatch(pattern, c.path)]:
            out.append(f"It changes {why}: {some(names)}.")
    out += dependencies(found) + update_address(found)
    # A line that only moved is not new.
    gone = Counter(line.strip() for c in found for line in c.removed)
    seen: dict[str, list[str]] = {}
    in_tests: dict[str, list[str]] = {}
    known = {h.lower() for h in ADDRESS.findall("\n".join(
        git(repo, "cat-file", "blob", blob).decode("utf-8", "replace") for mode, blob in files(repo, base).values() if mode != "160000"))}  # fmt: skip
    hosts: dict[str, list[str]] = {}
    for c in found:
        if GENERATED.fullmatch(c.path) and Path(c.path).suffix != ".html":
            continue
        for number, line in c.added:
            if gone[line.strip()] > 0:
                gone[line.strip()] -= 1
                continue
            place = f"{c.path}:{number}"
            if Path(c.path).suffix in CODE and not GENERATED.fullmatch(c.path):
                for why, pattern in RISKS:
                    if re.search(pattern, line, re.I if why.startswith("It gives") else 0):
                        (in_tests if c.path.startswith("tests/") else seen).setdefault(why, []).append(place)
            if HIDDEN.search(line):
                seen.setdefault("It has characters that nobody can see. This can be a trick", []).append(place)
            for host in ADDRESS.findall(line):
                if host.lower() not in known and not re.search(r"(?:^|\.)(?:example(?:\.\w+)?|test|invalid|localhost)$", host.lower()):
                    hosts.setdefault(host.lower(), []).append(place)
    out += [f"{why}: {some(places, 5)}." for why, places in seen.items()]
    out += [f"{why}, but only in a test: {some(places, 3)}." for why, places in in_tests.items()]
    out += [f"It has a new web address, {code(host)}: {some(places, 3)}." for host, places in sorted(hosts.items())]
    out += other_files(found)
    return out


def dependencies(found: list[Change]) -> list[str]:
    def needs(file: File | None) -> set[str]:
        data = tomllib.loads(file.text) if file else {}
        project = data.get("project", {})
        rows = [*project.get("dependencies", []), *data.get("build-system", {}).get("requires", []),
                *(d for group in project.get("optional-dependencies", {}).values() for d in group),
                *(d for group in data.get("dependency-groups", {}).values() for d in group if isinstance(d, str))]  # fmt: skip
        return set(rows)

    out = []
    for c in found:
        if c.path != "pyproject.toml":
            continue
        try:
            before, after = needs(c.old), needs(c.new)
        except (tomllib.TOMLDecodeError, AttributeError, TypeError):
            return ["The list of the programs that Sidon needs (`pyproject.toml`) is damaged."]
        if new := sorted(after - before):
            out.append(f"Sidon needs another program or another version of it: {some(new)}. Programs from other people can do everything that Sidon can do.")
        if gone := sorted(before - after):
            out.append(f"Sidon does not need this program or version any more: {some(gone)}.")
    return out


def update_address(found: list[Change]) -> list[str]:
    def source(file: File | None) -> str:
        try:
            return str(json.loads(file.text)["source"]) if file else ""
        except (ValueError, LookupError, TypeError):
            return "damaged"

    return [f"DANGER: the address for updates is different: {code(source(c.new))}. All users would get Sidon from there."
            for c in found if c.path == "core-files.json" and c.old and source(c.old) != source(c.new)]  # fmt: skip


def other_files(found: list[Change]) -> list[str]:
    out = []
    here = [c for c in found if c.new]
    if names := [c.path for c in here if Path(c.path).suffix.lower() in LOOK_AT or (c.new and c.new.data and not c.new.text)]:
        out.append(f"Open each of these files and look at it. It must show invented data only: {some(names, 12)}.")
    if names := [c.path for c in here if c.new and c.new.mode in ("120000", "160000")]:
        out.append(f"It adds a link to another place. Sidon needs no links: {some(names)}.")
    if names := [c.path for c in here if c.new and c.path.endswith(".json") and re.search(r'"detect"\s*:', c.new.text)]:
        out.append(f"It adds a reader for a bank. Readers belong in the folder of each user, not here: {some(names)}.")
    if names := [c.path for c in here if re.match(r"(?:my(?:-[^/]*)?|vault|docs)/", c.path.lower())]:
        out.append(f"DANGER: it adds files from the data folder of a user: {some(names)}.")
    return out


# The tests


@dataclass
class Test:
    asserts: Counter[str]
    examples: int
    off: bool


def tests_in(text: str) -> dict[str, Test] | None:
    """Each test with its checks. None: Python cannot read the file."""
    try:
        tree = ast.parse(text)
        out = {}
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                checks = [ast.unparse(n.test) for n in ast.walk(node) if isinstance(n, ast.Assert)]
                checks += [ast.unparse(n) for n in ast.walk(node) if isinstance(n, ast.Call) and ast.unparse(n.func) in ("pytest.raises", "pytest.warns")]
                marks = [ast.unparse(d) for d in node.decorator_list]
                calls = [ast.unparse(n.func) for n in ast.walk(node) if isinstance(n, ast.Call)]
                sets = [n for d in node.decorator_list if isinstance(d, ast.Call) for n in d.args[1:2] if isinstance(n, (ast.List, ast.Tuple))]
                out[node.name] = Test(Counter(checks), sum(len(n.elts) for n in sets),
                                      any(re.search(r"\b(?:skip|skipif|xfail)\b", m) for m in marks) or "pytest.skip" in calls)  # fmt: skip
        return out
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def compare_tests(repo: Path, base: str, head: str) -> dict[str, Any]:
    out: dict[str, Any] = {"damaged": []}
    sides = []
    for commit in (base, head):
        listed, found = files(repo, commit), {}
        for path in listed:
            if re.fullmatch(r"tests/.*\.py", path):
                here = tests_in(read(repo, path, listed).text)  # type: ignore[union-attr]
                if here is None:
                    out["damaged"].append(path)
                found |= {(path, name): test for name, test in (here or {}).items()}
        sides.append(found)
    old, new = sides
    out |= {"before": len(old), "after": len(new), "checks_before": sum(t.asserts.total() for t in old.values()), "checks_after": sum(t.asserts.total() for t in new.values())}
    # A test that moved to another file has the same name.
    names = lambda side, other: sorted(k for k in side if k not in other and Counter(n for _, n in side)[k[1]] > Counter(n for _, n in other)[k[1]])  # noqa: E731
    out["new"], out["gone"] = [n for _, n in names(new, old)], [n for _, n in names(old, new)]
    both = [(k[1], old[k], new[k]) for k in sorted(old.keys() & new.keys())]
    out["weaker"] = [n for n, a, b in both if b.asserts.total() < a.asserts.total() or b.examples < a.examples]
    out["off"] = [n for n, a, b in both if b.off and not a.off] + [k[1] for k in new if k not in old and new[k].off]
    out["different"] = [n for n, a, b in both if a.asserts - b.asserts and n not in out["weaker"]]
    return out


def about_tests(t: dict[str, Any], code_changed: bool) -> tuple[str, list[str]]:
    """One line for the short part, and the details."""
    bad = [(t["gone"], "Removed tests"), (t["weaker"], "Tests with fewer checks or fewer examples than before"),
           (t["off"], "Tests that can be skipped now"), (t["damaged"], "Test files that Python cannot read")]  # fmt: skip
    rows = [f"- **{what}:** {some(sorted(set(names)), 15)}." for names, what in bad if names]
    weak = bool(rows)
    if t["different"]:
        rows.append(f"- Tests that expect another result now: {some(t['different'], 15)}. Ask why.")
    if t["new"]:
        rows.append(f"- New tests: {some(t['new'], 15)}.")
    rows.append(f"- Checks inside the tests: {t['checks_before']:,} before, {t['checks_after']:,} after.")
    short = f"{t['before']:,} before, {t['after']:,} after. "
    short += "**Some tests are gone or weaker.** Ask why." if weak else "No test is gone or weaker."
    if code_changed and not t["new"] and not weak and not t["different"]:
        short += " The program changes, but there is no new test."
    return short, rows


# The numbers of the demo


def numbers(folder: Path) -> dict[tuple[str, str, str], str]:
    """Each number of a demo: (month, what, where) and the value as text."""
    load = lambda name: json.loads((folder / name).read_text(encoding="utf-8"))  # noqa: E731
    names = {a["id"]: a["name"] for a in load("accounts.json")}
    currency = load("settings.json").get("currency") or "USD"
    show = lambda v: money.show(v, currency) if type(v) is int else str(v)  # noqa: E731
    month = lambda m: months.name(m) if re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", m) else m  # noqa: E731
    out: dict[tuple[str, str, str], str] = {}
    for file, where in (("tracker", "System 1"), ("books", "System 2")):
        data = load(f"data/{file}.json")
        for m, row in data["months"].items():
            out[month(m), "Income", where] = show(row["income"])
            out |= {(month(m), f"Spending: {category}", where): show(v) for category, v in row["spending"].items()}
        for m, row in data["balances"].items():
            out |= {(month(m), f"Balance: {names.get(a, a)}", where): show(v["amount"] if isinstance(v, dict) else v) for a, v in row.items()}
        out["", "Number of lines", where] = str(len(data["lines"]))
    for why, times in Counter(i["why"] for i in load("data/comparison.json")["items"]).items():
        out["", f"Differences between the systems: {why}", "Comparison"] = str(times)
    return out | workbook(folder / "workbook.xlsx")


def workbook(path: Path) -> dict[tuple[str, str, str], str]:
    import openpyxl

    out = {}
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    for sheet in book.worksheets:
        rows = [list(r) for r in sheet.iter_rows(values_only=True)]
        head = rows[0] if rows else []
        for row in rows[1:]:
            label = [str(v) for v in row if isinstance(v, str)]
            when = label.pop(0) if head and head[0] == "Month" and label else ""
            for title, v in zip(head, row, strict=False):
                if isinstance(v, (int, float)):
                    out[when, ", ".join([sheet.title, *label, str(title)]), "Workbook"] = f"{v:,.2f}"
    return out


def compare_numbers(before: Path | None, after: Path | None) -> tuple[str, list[str]]:
    if not before or not after:
        return "not compared.", []
    try:
        old = numbers(before)
    except Exception as exc:
        return f"not compared. The demo of the main version is missing ({type(exc).__name__}).", []
    try:
        new = numbers(after)
    except Exception as exc:  # The files come from the pull request, so everything can be wrong in them.
        return f"**The demo does not work with this change** ({type(exc).__name__}). This is a problem, or this check did not run.", []
    rows: dict[tuple[str, str, str, str], list[str]] = {}
    for key in list(old) + [k for k in new if k not in old]:
        a, b = old.get(key, "none"), new.get(key, "none")
        if a != b:
            rows.setdefault((key[0], key[1], a, b), []).append(key[2])
    if not rows:
        return f"All numbers are the same. The program compared {len(old):,}.", []
    table = ["| Month | Number | Before | After | Where |", "|---|---|---|---|---|"]
    table += [f"| {safe(m) or 'All'} | {safe(what)} | {safe(a)} | {safe(b)} | {safe(', '.join(where))} |" for (m, what, a, b), where in list(rows.items())[:LIMIT]]
    if len(rows) > LIMIT:
        table.append(f"\nAnd {len(rows) - LIMIT} more.")
    return f"**{count(len(rows), 'number is', 'numbers are')} different.** The text of the pull request must say why.", table


# The full text


def about_ai(text: str) -> str:
    """Does the author say where and how AI helped? The answer itself is on the page of the pull request."""
    part = re.search(r"(?ims)^#+[^\n]*\bAI\b[^\n]*\n(.*?)(?=^#+ |\Z)", re.sub(r"<!--.*?-->", "", text.replace("\r\n", "\n"), flags=re.S))
    said = part[1] if part else ""
    if re.search(r"(?i)\bno AI\b", said):
        return "The author says that no AI helped."
    empty = [name for name in ("Where", "How", "Checked by a person") if not re.search(rf"(?i)\b{name}\b[:* \t]*[^\s:*]", said)]
    if empty:
        return f"The author does not say this yet: {', '.join(empty).lower()}. Ask before you accept."
    return "The author says where and how AI helped, and what a person checked. Read it on the page of the pull request."


def summary(repo: Path, base: str, head: str, before: Path | None = None, after: Path | None = None, body: str | None = None) -> str:
    found = changes(repo, base, head)
    if not found:
        return "# What this pull request changes\n\nIt changes no file."
    groups: dict[str, list[str]] = {}
    for c in found:
        groups.setdefault(part(c.path), []).append(c.path)
    order = {name: n for n, (_, name) in enumerate(PARTS)}
    look = warnings(repo, base, found)
    program = any(re.match(r"src/|hooks/|sidon(\.cmd)?$", c.path) for c in found)
    test_line, test_rows = about_tests(compare_tests(repo, base, head), program)
    number_line, number_rows = compare_numbers(before, after)
    if number_rows and any(c.path == "src/sidon/demo.py" for c in found):
        number_line += " The demo itself changed too, so this can be normal."
    out = ["# What this pull request changes", "",
           "A program wrote this text. It helps you to decide. It cannot say if the change is good, and it does not see every trick.",
           "", "## In short", "",
           f"- **Size:** {size(found)}",
           f"- **Parts:** {', '.join(sorted(groups, key=order.__getitem__))}.",
           f"- **Tests:** {test_line}",
           f"- **Numbers in the demo:** {number_line}",
           *([f"- **AI:** {about_ai(body)}"] if body is not None else []),
           f"- **Look closely:** {count(len(look), 'point')}." if look else "- **Look closely:** This program found nothing special.",
           ]  # fmt: skip
    if look:
        out += ["", "## Look closely", "", *(f"- {row}" for row in look)]
    if number_rows:
        out += ["", "## Numbers that are different", "", *number_rows]
    out += ["", "## Tests", "", *test_rows, "", "## Files", "", "| Part | Files |", "|---|---|"]
    out += [f"| {name} | {some(groups[name], 12)} |" for name in sorted(groups, key=order.__getitem__)]
    out += ["", "## What to do now", "",
            "Say to your AI assistant in your own copy of the project: \"Review the pull request\", and give its number. Only you can approve and merge it."]  # fmt: skip
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Say in plain words what a pull request changes.")
    p.add_argument("base", help="the commit before the change")
    p.add_argument("head", help="the commit with the change")
    p.add_argument("--repo", type=Path, default=Path.cwd(), help="the folder with the git repository")
    p.add_argument("--before", type=Path, help="a demo folder, made with the old code")
    p.add_argument("--after", type=Path, help="a demo folder, made with the new code")
    p.add_argument("--out", type=Path, help="also add the text to this file")
    args = p.parse_args(argv)
    try:
        text = summary(args.repo, args.base, args.head, args.before, args.after, os.environ.get("PULL_REQUEST_TEXT"))
    except Exception as exc:  # This text is help, not a check. It must never stop a pull request.
        text = f"# What this pull request changes\n\nThe summary did not work ({type(exc).__name__}). Ask your AI assistant to review the pull request."
    print(text)
    if args.out:
        with args.out.open("a", encoding="utf-8") as out:
            out.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
