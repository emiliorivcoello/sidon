# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The release tool, in a small repository of its own."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest

from sidon import guard, update

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("release_tool", ROOT / "tools" / "release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)

ADDRESS = "https://github.com/example-owner/sidon"
LOG = "# What changed\n\n## 0.2.0\n\n- New thing.\n\n**Numbers:** No number changed.\n\n## 0.1.0\n\nFirst.\n\n**Numbers:** First version.\n"


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "src/sidon").mkdir(parents=True)
    (root / "src/sidon/__init__.py").write_text('__version__ = "0.2.0"\n')
    (root / "CHANGELOG.md").write_text(LOG)
    git(root, "init", "-q")
    git(root, "add", "-A")
    return root


@pytest.fixture
def ready(repo: Path) -> Path:
    assert release.main(["--address", ADDRESS], repo) == 0
    git(repo, "add", "-A")
    return repo


def test_the_list_has_the_address_the_version_and_the_files(ready):
    saved = json.loads((ready / guard.LIST).read_text())
    assert saved["source"] == ADDRESS and saved["version"] == "0.2.0"
    assert set(saved["files"]) == {"CHANGELOG.md", "src/sidon/__init__.py"}
    assert release.problems(ready) == [] == release.problems(ready, "v0.2.0")
    assert release.main(["--check", "--tag", "v0.2.0"], ready) == 0


def test_the_address_stays_when_nobody_gives_one(ready):
    (ready / "a.txt").write_text("new\n")
    git(ready, "add", "-A")
    assert release.main([], ready) == 0
    saved = json.loads((ready / guard.LIST).read_text())
    assert saved["source"] == ADDRESS and "a.txt" in saved["files"]


def test_the_first_list_needs_an_address(repo):
    with pytest.raises(SystemExit):
        release.main([], repo)
    assert not (repo / guard.LIST).exists()
    assert "missing" in release.problems(repo)[-1]


@pytest.mark.parametrize("change", [
    lambda r: (r / "CHANGELOG.md").write_text(LOG + "more\n"),
    lambda r: (r / "CHANGELOG.md").unlink() or (r / "CHANGELOG.md").write_text(LOG.replace("New", "Old")),
    lambda r: ((r / "b.txt").write_text("b"), git(r, "add", "b.txt")),
])  # fmt: skip
def test_an_old_list_fails(ready, change):
    change(ready)
    assert "is old" in release.problems(ready)[-1]
    assert release.main(["--check"], ready) == 1


@pytest.mark.parametrize(("old", "new", "text"), [
    ("## 0.2.0", "## 0.3.0", "top version"),
    ("## 0.1.0", "## 0.9.0", "not in order"),
    ("**Numbers:** No number changed.", "No number changed.", "**Numbers:**"),
    ("**Numbers:** No number changed.", "**Numbers:**", "**Numbers:**"),
    ("## 0.1.0", "## Version one", "not a version"),
])  # fmt: skip
def test_a_wrong_change_log_fails(ready, old, new, text):
    (ready / "CHANGELOG.md").write_text(LOG.replace(old, new))
    release.write(ready, ADDRESS)
    found = release.problems(ready)
    assert len(found) == 1 and text in found[0]


def test_work_for_the_next_version_is_fine_until_the_release(ready):
    (ready / "CHANGELOG.md").write_text(LOG.replace("## 0.2.0", "## Next\n\n- Soon.\n\n## 0.2.0"))
    release.write(ready, ADDRESS)
    assert release.problems(ready) == []
    assert "heading Next" in release.problems(ready, "v0.2.0")[0]


def test_a_tag_must_match_and_the_real_address_must_be_in_place(ready):
    assert "must be v0.2.0" in release.problems(ready, "v0.2.1")[0]
    (ready / "a.md").write_text(f"https://github.com/{release.PLACEHOLDER}\n")
    git(ready, "add", "-A")
    release.write(ready, f"https://github.com/{release.PLACEHOLDER}")
    assert release.problems(ready) == []
    assert len(release.problems(ready, "v0.2.0")) == 2


def test_a_new_picture_and_a_new_file_need_a_look(ready):
    (ready / "shot.png").write_bytes(b"x")
    git(ready, "add", "-A")
    (ready / "loose.txt").write_text("x")
    say = release.write(ready, ADDRESS)
    assert len(say) == 2 and "shot.png" in say[0] and "loose.txt" in say[1]
    assert release.write(ready, ADDRESS) == say[1:]


def test_notes_have_only_this_version(ready, capsys):
    assert release.main(["--notes"], ready) == 0
    shown = capsys.readouterr().out
    assert "New thing" in shown and "First." not in shown and "##" not in shown


def test_the_change_log_of_sidon_fits_the_update_command():
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert update.notes(text, "0.0.1").startswith("## ")
    assert update.notes(text, release.code_version(ROOT)) == ""
    assert not [p for p in release.problems(ROOT) if guard.LIST not in p]


def test_the_real_address_is_in_every_file():
    """The release stops on the first file that still has the placeholder. This finds it before the tag."""
    assert not [p for p in release.problems(ROOT, f"v{release.code_version(ROOT)}") if release.PLACEHOLDER in p]


def test_the_rule_for_the_main_branch_names_real_jobs():
    rules = json.loads((ROOT / ".github/protect-main.json").read_text())["rules"]
    needed = next(r for r in rules if r["type"] == "required_status_checks")["parameters"]["required_status_checks"]
    flows = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / ".github/workflows").glob("*.yml"))
    for check in needed:
        assert re.search(rf"(?m)^    name: {check['context']}$", flows)


def test_workflows_use_fixed_actions_and_no_unsafe_trigger():
    for path in (ROOT / ".github/workflows").glob("*.yml"):
        text = path.read_text(encoding="utf-8")
        used = re.findall(r"uses: (.*)", text)
        assert used and all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+", u) for u in used), path.name
        assert "pull_request_target" not in text
        assert len(re.findall(r"timeout-minutes:", text)) == len(re.findall(r"runs-on:", text)), path.name
        assert re.search(r"(?m)^permissions:\n  contents: read$", text), path.name
