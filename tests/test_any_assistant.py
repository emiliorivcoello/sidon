# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Sidon works with every AI assistant, so its texts, its code and the names of its files prefer none of them."""

from __future__ import annotations

import html
import re
import subprocess
from pathlib import Path

import pytest

from sidon.home import CLOUD_MARKS, in_cloud

ROOT = Path(__file__).resolve().parents[1]
#: The word Cursor is not here, because each design of a page uses it.
PRODUCTS = ("claude", "anthropic", "codex", "chatgpt", "openai", "gemini", "antigravity", "copilot")
#: The places that need names: the list of examples, the marks of the services, and the check for links to a private chat.
PLACES = {"README.md", "tools/guide/setup-guide.html", "guide/setup-guide.html", "src/sidon/home.py", "tools/scan_private.py", "tests/test_scan_private.py", "tests/test_any_assistant.py"}
#: The 3 examples in the list. They have the same weight, and the alphabet gives the order.
EXAMPLES = ("Antigravity", "ChatGPT", "Claude")


def files() -> list[str]:
    names = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
    return [n for n in names if (ROOT / n).is_file()] or pytest.skip("this copy of Sidon has no git")


def products(text: str) -> set[str]:
    return {p for p in PRODUCTS if p in text.lower()}


def test_only_the_places_that_need_it_name_a_product():
    found = {}
    for name in files():
        if name in PLACES or Path(name).suffix in (".png", ".gif", ".pdf", ".woff2", ".ico"):
            continue
        # A long code without a space is a picture or a sealed page, so a name in it is chance.
        text = re.sub(r"[A-Za-z0-9+/=]{200,}", "", (ROOT / name).read_text(encoding="utf-8", errors="ignore"))
        if named := products(text) | products(name):
            found[name] = named
    assert found == {}


def test_the_list_of_examples_prefers_nobody():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert [len(re.findall(rf"\b{name}\b", readme)) for name in EXAMPLES] == [1, 1, 1]
    guide = (ROOT / "tools/guide/setup-guide.html").read_text(encoding="utf-8")
    table = guide.split('<h3 id="assistant">')[1].split("</table>")[0]
    assert re.findall(r'<td data-l="Assistant"><b>([^<]+)</b>', table) == [*EXAMPLES, "Another assistant"]
    rest = guide.replace(table, "").split("<footer")[0]
    assert products(html.unescape(rest)) == set()


def test_the_instructions_are_in_the_open_form():
    names = files()
    assert "AGENTS.md" in names and any(n.startswith(".agents/skills/") for n in names)
    # A file or a folder that only 1 assistant reads could hide AGENTS.md, or say something else.
    assert {n.split("/")[0] for n in names if n.startswith(".") and "/" in n} == {".agents", ".github"}
    assert "`.agents/skills/NAME/SKILL.md`" in (ROOT / "AGENTS.md").read_text(encoding="utf-8")


def test_the_place_of_a_session(monkeypatch):
    for name in ("SIDON_PLACE", *CLOUD_MARKS):
        monkeypatch.delenv(name, raising=False)
    assert not in_cloud()
    for mark in CLOUD_MARKS:
        monkeypatch.setenv(mark, "true")
        assert in_cloud()
        monkeypatch.setenv("SIDON_PLACE", "computer")  # The word of the assistant counts more than a mark.
        assert not in_cloud()
        monkeypatch.delenv(mark)
        monkeypatch.setenv("SIDON_PLACE", "Cloud")
        assert in_cloud()
        monkeypatch.delenv("SIDON_PLACE")
