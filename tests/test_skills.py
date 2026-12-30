# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The instructions for the AI assistant must be true: every command, option, path and example in them must work."""

from __future__ import annotations

import argparse
import json
import re
import shlex
from pathlib import Path

import pytest

from sidon import cli, demo, intake, setup_flow
from sidon.home import Home, write_text

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / ".agents" / "skills"
NAMES = ["monthly-update", "propose-improvement", "publish", "reconcile", "review-proposal", "setup", "statement-reader", "update-sidon"]
TEXTS = [ROOT / "AGENTS.md", *(SKILLS / n / "SKILL.md" for n in NAMES),
         *(p for p in [ROOT / "README.md"] if p.exists())]  # fmt: skip
#: Folders of the user, or folders that Sidon makes. They are not in a fresh copy.
MADE = ("my", "vault", "docs", ".venv")
#: Long options of git and other programs.
FOREIGN = {"--no-verify", "--all", "--staged", "--admin"}


def label(path: Path) -> str:
    return str(path.relative_to(ROOT))


def code(text: str) -> list[str]:
    """Each command line in a code block, and each piece of code in a sentence."""
    blocks = re.findall(r"(?ms)^ *```(\w*)\n(.*?)^ *```", text)
    rest = re.sub(r"(?ms)^ *```.*?^ *```", "", text)
    return [row.strip() for kind, block in blocks if kind in ("", "sh", "bash", "text") for row in block.splitlines() if row.strip()] + re.findall(r"`([^`\n]+)`", rest)


def commands(text: str) -> list[str]:
    found = (re.sub(r"^(?:[A-Z_]+=\S* )+", "", c) for c in code(text))
    return [c for c in found if re.match(r"(?:\./)?sidon(?: |$)", c)]


def subcommands() -> dict[str, argparse.ArgumentParser]:
    return next(a for a in cli.parser()._actions if isinstance(a, argparse._SubParsersAction)).choices


def accepted(command: str) -> bool:
    words = shlex.split(command, comments=True)[1:]
    if len(words) <= 1 and (not words or words[0] in subcommands()):
        return True  # Only the name of a command.
    try:
        cli.parser().parse_args(words)
    except SystemExit as stop:
        return stop.code == 0
    return True


@pytest.mark.parametrize("name", NAMES)
def test_front_matter(name: str) -> None:
    text = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
    found = re.match(r"---\nname: ([a-z0-9-]+)\ndescription: (.+)\n---\n", text)
    assert found, "The front matter must have a name and a description, on one line each."
    assert found[1] == name
    assert len(found[2]) < 1024
    assert ": " not in found[2] and " #" not in found[2] and found[2][0].isalpha(), "YAML reads this text in another way."


def test_no_skill_is_forgotten() -> None:
    assert sorted(p.name for p in SKILLS.iterdir()) == NAMES
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert [n for n in NAMES if f"| `{n}` |" not in text] == []
    assert len(text.splitlines()) < 120


@pytest.mark.parametrize("path", TEXTS, ids=label)
def test_commands_exist(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert [c for c in commands(text) if not accepted(c)] == []
    known = {o for p in subcommands().values() for a in p._actions for o in a.option_strings} | {"--version"} | FOREIGN
    alone = {w for c in code(text) for w in c.split() if c.startswith("--") and re.fullmatch(r"--[a-z-]+", w)}
    assert alone - known == set()


def test_the_check_of_the_commands_works() -> None:
    assert commands("Run `./sidon status`.\n```\nA=1 ./sidon save\nls\n```") == ["./sidon save", "./sidon status"]
    assert accepted("./sidon rule") and accepted("./sidon --version") and accepted("./sidon close 2031-06  # a note")
    for wrong in ("./sidon nothing", "./sidon save --fast", "./sidon passcode show", "./sidon close 2031-06 now"):
        assert not accepted(wrong)


@pytest.mark.parametrize("path", TEXTS, ids=label)
def test_paths_exist(path: Path) -> None:
    here = {p.name for p in ROOT.iterdir()} | {"src", ".agents", ".github", "core-files.json", "CHANGELOG.md"}
    text = path.read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'(?:src|srcset|href)="([^"\s]+)"', text)
    links = [w.split("#")[0] for w in links if "://" not in w]
    words = [w for c in code(text) for w in re.split(r"[\s'\"=:]+", c)] + links
    names = {w.removeprefix("./").rstrip("/.,") for w in words}
    named = {n for n in names if n.split("/")[0] in here and n.split("/")[0] not in MADE and ("/" in n or "." in n) and "NAME" not in n}
    assert [n for n in sorted(named) if not (ROOT / n).exists()] == []


@pytest.mark.parametrize("path", TEXTS, ids=label)
def test_words(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert "\u2014" not in text


def test_the_answers_in_the_setup_skill_work(home: Home) -> None:
    """The table shows one answer for each question, in the order of the questions."""
    text = (SKILLS / "setup" / "SKILL.md").read_text(encoding="utf-8")
    rows = re.findall(r"(?m)^\| `([^`]+)` \|[^|]*\| `(\./sidon setup answer [^`]+)` \|$", text)
    for key, command in rows:
        assert setup_flow.question(home)["id"] == key
        setup_flow.answer(home, cli.value(shlex.split(command)[-1]))
    assert setup_flow.question(home)["id"] == "statements"


def test_the_readers_in_the_skill_work(home: Home) -> None:
    """Each example of a reader reads the fake statements of the demo to the cent."""
    text = (SKILLS / "statement-reader" / "SKILL.md").read_text(encoding="utf-8")
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "bank", ["Everyday account", "Savings"])
    setup_flow.add_accounts(home, "investment", ["Investments"])
    setup_flow.add_accounts(home, "card", ["Juniper card"])
    setup_flow.add_accounts(home, "mortgage", ["Home loan"])
    specs = [json.loads(b) for b in re.findall(r"(?ms)^```json\n(.*?)^```", text)]
    assert {s["type"] for s in specs} == {"csv", "pdf-text", "pdf-columns", "python"}
    for spec in specs:
        write_text(home.readers / f"{spec['account']}.json", json.dumps(spec))
    write_text(home.readers / "home-loan.py", re.search(r"(?ms)^```python\n(.*?)^```", text)[1])  # type: ignore[index]
    demo.files(home.inbox)
    done = [x for x in intake.read_inbox(home) if not x["file"].startswith("retirement")]
    assert {x["account"] for x in done} == {s["account"] for s in specs}
    assert all(x["status"] == "added" and x["gap"] == 0 and x["lines"] for x in done if x["account"] != "investments")
    funds = [r for r in intake.store(home).values() if r["account"] == "investments"]
    assert funds and all(r["holdings"] and r["lines"] and all(x["hint"] == "transfer" for x in r["lines"]) for r in funds)


def test_the_skill_names_every_option_of_a_reader() -> None:
    text = (SKILLS / "statement-reader" / "SKILL.md").read_text(encoding="utf-8")
    source = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "src" / "sidon" / "readers").glob("*.py"))
    used = set(re.findall(r'\b(?:spec|section|s|active)(?:\.get\(|\[)"(\w+)"', source)) - {"id"}
    assert len(used) > 15
    assert [o for o in sorted(used) if not re.search(rf'[`"]{o}[`"]', text)] == []
