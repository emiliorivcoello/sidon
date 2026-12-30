# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The installation: the 1 sentence, the instructions for the assistant, and the way without a GitHub account from start to end."""

from __future__ import annotations

import html
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from sidon import update
from sidon.home import CLOUD_MARKS

ROOT = Path(__file__).resolve().parents[1]
INSTALL = (ROOT / "INSTALL.md").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
GUIDE = html.unescape((ROOT / "guide/setup-guide.html").read_text(encoding="utf-8"))
SENTENCE = "Install Sidon from https://github.com/emiliorivcoello/sidon and start the guided setup."
FORM = "https://github.com/new?template_owner=emiliorivcoello&template_name=sidon&owner=@me&name=my-sidon&visibility=private"


def part(title: str) -> str:
    """The text under a heading of INSTALL.md, up to the next heading of the same level."""
    level = re.search(rf"(?m)^(#+) {re.escape(title)}$", INSTALL)[1]
    return re.split(rf"(?m)^#{{1,{len(level)}}} ", INSTALL.split(f"{level} {title}\n", 1)[1])[0]


def test_everybody_gets_the_same_sentence_and_the_same_link():
    works = html.unescape((ROOT / "guide/how-sidon-works.html").read_text(encoding="utf-8"))
    assert all(SENTENCE in text for text in (README, GUIDE, works))
    assert all(FORM in text for text in (README, INSTALL, GUIDE))
    assert update.repository(json.loads((ROOT / "core-files.json").read_text())["source"]) == "emiliorivcoello/sidon"
    assert "[INSTALL.md](INSTALL.md)" in README.split("## Look inside")[0]  # The assistant must see it early.


def test_the_guide_shows_the_real_question():
    question = " ".join(re.search(r"(?m)((?:^> .+\n)+)", part("Step 1: say what happens and ask 1 question"))[1].replace("\n>", "").split()[1:])
    assert question in GUIDE


def test_every_step_and_name_in_the_text_exists():
    for number in set(re.findall(r"[Ss]tep (\d)", INSTALL)):
        assert f"## Step {number}: " in INSTALL
    for name in re.findall(r'"([A-Z][^"]+)" (?:above|below)', INSTALL):
        assert re.search(rf"(?m)^#+ {re.escape(name)}$", INSTALL), name
    for path in (".agents/skills/setup/SKILL.md", "guide/setup-guide.pdf", "AGENTS.md", "core-files.json"):
        assert path in INSTALL and (ROOT / path).exists()


def test_the_copy_is_private_before_any_data():
    make = part("Make the private copy")
    assert "--private" in make and "--public" not in INSTALL
    check = part("Check that it is private")
    assert "--jq .private" in check and "stop. Take no data" in check
    assert INSTALL.index("### Check that it is private") < INSTALL.index("## Step 6")
    assert "gh repo fork" not in INSTALL and "Never press **Fork**" in INSTALL


@pytest.mark.skipif(os.name != "posix" or not shutil.which("git"), reason="needs git and a Unix shell")
def test_the_way_without_github_works(tmp_path):
    """The commands of step 4 in their order. A local folder stands in for the public project."""
    names = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
    if not names:
        pytest.skip("this copy of Sidon has no git")
    public = tmp_path / "public"
    for name in names:
        if (ROOT / name).is_file():
            (public / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, public / name)
    git = ["git", "-c", "user.name=x", "-c", "user.email=x@users.noreply.github.com", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
    for step in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "x"]):
        subprocess.run([*git, *step], cwd=public, check=True, capture_output=True)
    home = tmp_path / "home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SIDON", "GIT_")) and k not in CLOUD_MARKS} | {
        "HOME": str(home), "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{public.as_uri()}.insteadOf", "GIT_CONFIG_VALUE_0": "https://github.com/emiliorivcoello/sidon.git"}
    commands = re.search(r"(?s)```\n(.*?)```", part("Step 4: without a GitHub account"))[1].splitlines()
    assert len(commands) == 3
    for command in commands:
        done = subprocess.run(shlex.split(command), cwd=home, env=env, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
    assert done.stdout == ""  # No connection to the public project is left.
    run = lambda *a: subprocess.run([sys.executable, "-m", "sidon", *a], cwd=home / "Sidon", env=env | {"PYTHONPATH": str(home / "Sidon/src")}, capture_output=True, text=True)  # noqa: E731
    status = json.loads(run("status").stdout)
    assert (status["place"], status["repository"], status["next"], status["warnings"]) == ("computer", "none", "sidon setup", [])
    assert json.loads(run("setup").stdout)["id"] == "track"
    # An update must still work later, and git must still protect the data.
    assert subprocess.run(["git", "status", "--porcelain"], cwd=home / "Sidon", env=env, capture_output=True, text=True).stdout == ""
