# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The 2 systems do not know each other. If they did, they could make the same mistake together."""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import sidon
from sidon.home import read_json

SOURCE = Path(sidon.__file__).parent
OTHER = {"tracker": "books", "books": "tracker"}


def imports(path: Path) -> set[str]:
    """The full name of each module that a file imports, also inside a function."""
    package = ["sidon", *path.relative_to(SOURCE).parent.parts]
    out = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = ".".join([*package[: len(package) - node.level + 1], *([node.module] if node.module else [])]) if node.level else node.module
            out |= {base} | {f"{base}.{a.name}" for a in node.names}
    return out


@pytest.mark.parametrize("system", OTHER)
def test_neither_imports_the_other(system):
    """Follow each import to its end, so that a shared helper cannot bring in the other system."""
    todo, seen = {f"sidon.{system}.{p.stem}" for p in (SOURCE / system).glob("*.py")}, set()
    assert len(todo) >= 3
    while todo:
        module = todo.pop()
        seen.add(module)
        path = SOURCE.joinpath(*module.split(".")[1:])
        file = path / "__init__.py" if path.is_dir() else path.with_suffix(".py")
        if file.exists():
            todo |= {m for m in imports(file) if m.startswith("sidon.")} - seen
    wrong = [m for m in seen if m.startswith((f"sidon.{OTHER[system]}", "sidon.compare", "sidon.runs", "sidon.dashboard"))]
    assert not wrong


@pytest.mark.parametrize("system", OTHER)
def test_no_mention_of_the_other_result(system):
    text = "".join(p.read_text(encoding="utf-8") for p in (SOURCE / system).glob("*.py"))
    code = "".join(ast.unparse(n) for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Constant) and "\n" not in str(n.value))
    assert f"{OTHER[system]}.json" not in code and "comparison.json" not in code and "subprocess" not in code


WATCH = """
import json, sys
opened = []
sys.addaudithook(lambda event, args: opened.append([str(args[0]), str(args[1])]) if event == "open" else None)
import runpy
system, home = sys.argv[1:]
sys.argv = [system, home]
runpy.run_module(f"sidon.{system}", run_name="__main__")
print(json.dumps([x for x in opened if x[0].startswith(home)]))
"""


@pytest.mark.parametrize("system", OTHER)
def test_each_opens_only_its_own_files(demo_once, tmp_path, system):
    copy = tmp_path / "copy"
    shutil.copytree(demo_once, copy)
    before = read_json(copy / "data" / f"{system}.json")
    for result in ("tracker.json", "books.json", "comparison.json"):
        (copy / "data" / result).write_text("not a result")  # To read it would be an error.
    found = subprocess.run([sys.executable, "-c", WATCH, system, str(copy)], check=True, capture_output=True, text=True, timeout=60)
    opened = {Path(p).relative_to(copy).as_posix() for p, _ in json.loads(found.stdout)}
    read = {name for name in opened if not Path(name).name.startswith(".tmp-")}
    assert read == {"accounts.json", "balances.json", "rules.json", "settings.json", "data/statements.json", "data/guesses.json"} - ({"settings.json"} if system == "books" else set())
    assert read_json(copy / "data" / f"{system}.json") == before
    assert (copy / "data" / f"{OTHER[system]}.json").read_text() == "not a result"
