# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The license, the notice for the name and the logo, and the link to the code on each page."""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from pathlib import Path

import pytest

from sidon import NOTICE, SOURCE, dashboard, demo, publish
from sidon.home import Home

ROOT = Path(__file__).parents[1]
FILES = json.loads((ROOT / "core-files.json").read_text(encoding="utf-8"))["files"]
CODE = [n for n in FILES if n.endswith((".py", ".js", ".css", ".sh", ".cmd")) or n in ("sidon", "hooks/pre-commit")]


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def test_the_license_is_the_complete_agpl():
    # The official text, as GitHub offers it. Any other word makes it a different license.
    assert hashlib.sha256(read("LICENSE").encode()).hexdigest() == "8486a10c4393cee1c25392769ddd3b2d6c242d6ec7928e1414efff7dfb2f07ef"
    project = tomllib.loads(read("pyproject.toml"))["project"]
    assert project["license"] == "AGPL-3.0-only" and project["license-files"] == ["LICENSE", "NOTICE.md"]


@pytest.mark.parametrize("name", CODE)
def test_every_code_file_names_the_owner_and_the_license(name):
    top = "\n".join(read(name).splitlines()[:4])
    assert f"SPDX-FileCopyrightText: 2026 the owner of {SOURCE} and the contributors" in top
    assert "SPDX-License-Identifier: AGPL-3.0-only" in top


@pytest.mark.parametrize("name", ["README.md", "CONTRIBUTING.md", "NOTICE.md", "CHANGELOG.md", ".github/pull_request_template.md", "guide/setup-guide.html"])
def test_the_texts_name_the_same_license(name):
    assert "AGPL" in read(name) and not re.search(r"\bMIT license|\[MIT\]", read(name))


def test_the_notice_names_every_file_of_the_logo():
    text = read("NOTICE.md")
    logos = [p.name for p in (ROOT / "src/sidon/assets").iterdir() if p.suffix in (".svg", ".png")]
    assert logos and all(n in text or (n.startswith("icon-") and "icon-*.png" in text) for n in logos)


def test_each_page_leads_to_the_code(tmp_path):
    demo.build(tmp_path / "demo")
    page = dashboard.render(Home(tmp_path / "demo"))
    locked = publish.lock(page, "2718281830", "fake" * 6)
    for text in (page, locked):
        assert NOTICE in text[:600] and f'<a href="{SOURCE}" target="_blank" rel="noopener noreferrer">' in text
    assert SOURCE == json.loads(read("core-files.json"))["source"]
