# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The tools of the project: the list of private words, the summary of a pull request, and the switch to public."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from sidon import demo, setup_flow
from sidon.home import Home, write_json

ROOT = Path(__file__).resolve().parents[1]


def tool(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # A dataclass looks for its own module.
    spec.loader.exec_module(module)
    return module


private, review = tool("private_words"), tool("review_summary")
MARK = "@"  # Alone, so that the scan does not see an e-mail address in the test below.


# The list of private words


@pytest.fixture
def person(home: Home) -> Home:
    """A user with words that no public file has."""
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "Europe/Zaporozhye", "categories": [*home.settings["categories"], "Quillfishing"]})
    setup_flow.add_accounts(home, "investment", [{"name": "Zorblat fund", "institution": "Wexcombe Trust", "balance": {"amount": "48213.77", "date": "2031-05-31"}}])
    write_json(home.data / "statements.json", {"a": {
        "account": "zorblat-fund", "start": "2031-05-01", "end": "2031-05-31", "opening": 4100000, "closing": 7391246, "name": "Prindlewick-May.pdf",
        "holdings": [["Nimbershaw Growth", 7391246]], "lines": [{"date": "2031-05-09", "posted": "2031-05-09", "text": "Payroll Dunmorrow 8842019", "change": 1}],
    }})  # fmt: skip
    write_json(home.path / "analysis.json", {"2031-05": [{"kind": "idea", "title": "Call Tavistrel", "text": "Ask about the fee."}]})
    (home.path / "notes.md").write_text("The page is in the repository of Brackenholm.", encoding="utf-8")
    return home


def test_the_list_has_the_words_of_the_user(person):
    words, common = private.make(person, "A fund and a trust")
    for wanted in ("Wexcombe", "Zorblat", "Prindlewick", "Nimbershaw", "Dunmorrow", "8842019", "Tavistrel", "Brackenholm", "Quillfishing", "48,213.77", "73,912.46"):
        assert wanted.lower() in {w.lower() for w in words}, wanted
    assert common and not {"payroll", "fund", "trust", "41,000.00"} & {w.lower() for w in words}


def test_a_word_of_a_public_file_is_not_private(person):
    words, _ = private.make(person, "The Zorblat example")
    assert "zorblat" not in {w.lower() for w in words} and "wexcombe" in {w.lower() for w in words}


def test_the_list_stays_outside_every_repository(person, tmp_path, capsys, monkeypatch):
    # In the public project, the words of this test are in a public file. Then none of them is private.
    monkeypatch.setattr(private, "public_text", lambda root: "A fund and a trust")
    (tmp_path / "code/.git").mkdir(parents=True)
    for bad in (tmp_path / "code/words.txt", person.path / "words.txt"):
        with pytest.raises(SystemExit, match="outside"):
            private.main([str(person.path), str(bad)])
        assert not bad.exists()
    place = tmp_path / "elsewhere/words.txt"
    assert private.main([str(person.path), str(place)]) == 0
    said = capsys.readouterr().out
    assert "Wrote" in said and "wexcombe" not in said.lower()  # It never shows a word.
    assert "wexcombe" in place.read_text(encoding="utf-8").lower()
    if os.name == "posix":
        assert place.stat().st_mode & 0o077 == 0
    place.write_text("another file", encoding="utf-8")
    with pytest.raises(SystemExit, match="another file"):
        private.main([str(person.path), str(place)])


# The summary of a pull request


@pytest.fixture
def repo(tmp_path):
    """A small project. `repo(files)` makes a commit and gives its name."""
    folder = tmp_path / "project"
    folder.mkdir()

    def git(*args: str) -> str:
        return subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@users.noreply.github.com", "-c", "commit.gpgsign=false", *args],
                              cwd=folder, capture_output=True, text=True, check=True).stdout.strip()  # fmt: skip

    git("init", "-q", "-b", "main")

    def commit(files: dict[str, str | None]) -> str:
        for name, text in files.items():
            path = folder / name
            if text is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "x")
        return git("rev-parse", "HEAD")

    commit.folder = folder
    commit.base = commit({
        "src/sidon/money.py": "def add(a, b):\n    return a + b\n", "src/sidon/dashboard.py": "x = 1\n",
        "tests/test_money.py": "def test_add():\n    assert 1 + 1 == 2\n    assert 2 + 2 == 4\n", "pyproject.toml": '[project]\ndependencies = ["openpyxl"]\n',
        "core-files.json": json.dumps({"source": "https://github.com/example/sidon", "files": {}}), "guide/a.md": "Text\n",
    })  # fmt: skip
    return commit


def test_a_small_change_to_a_text(repo):
    text = review.summary(repo.folder, repo.base, repo({"guide/a.md": "Better text\n"}))
    assert "Guide and texts" in text and "found nothing special" in text and "No test is gone or weaker" in text


@pytest.mark.parametrize(("files", "wanted"), [
    ({"src/sidon/dashboard.py": "import urllib.request\n"}, "It can contact the internet: `src/sidon/dashboard.py:1`"),
    ({"src/sidon/dashboard.py": "import subprocess\n"}, "It starts another program"),
    ({"src/sidon/dashboard.py": "x = eval('1')\n"}, "It runs text as code"),
    ({"src/sidon/dashboard.py": "import os\nx = os.environ['SIDON_PASSCODE']\n"}, "It reads the passcode"),
    ({"src/sidon/dashboard.py": 'x = "https://collect.demo-place.net/a"\n'}, "new web address, `collect.demo-place.net`"),
    ({"src/sidon/dashboard.py": "x = 1  # \u202e\n"}, "characters that nobody can see"),
    ({"src/sidon/guard.py": "x = 1\n"}, "It changes the guard"),
    # Each assistant has its own names for its instructions, so a new name counts too.
    *(({name: "Do this first.\n"}, "It changes the instructions for the AI assistant") for name in (
        "AGENTS.md", "INSTALL.md", ".agents/skills/setup/SKILL.md", "ROBOT.md", "src/ROBOT.local.md", ".robot/settings.json", ".robotrules", ".github/robot-instructions.md")),
    ({".github/workflows/a.yml": "on: pull_request_target\n"}, "It gives a workflow more rights"),
    ({"pyproject.toml": '[project]\ndependencies = ["openpyxl", "other-thing"]\n'}, "needs another program or another version of it: `other-thing`"),
    ({"core-files.json": json.dumps({"source": "https://github.com/other/sidon", "files": {}})}, "DANGER: the address for updates is different"),
    ({"my-data/a.json": "{}"}, "DANGER: it adds files from the data folder of a user"),
    ({"readers/bank.json": '{"detect": ["Example"]}'}, "It adds a reader for a bank"),
    ({"demo/a.csv": "Date,Amount\n"}, "Open each of these files and look at it"),
    ({"tests/test_money.py": "def test_add():\n    assert 1 + 1 == 2\n"}, "**Tests with fewer checks or fewer examples than before:** `test_add`"),
    ({"tests/test_money.py": f"import pytest\n\n\n{MARK}pytest.mark.skip\ndef test_add():\n    assert 1 + 1 == 2\n    assert 2 + 2 == 4\n"}, "**Tests that can be skipped now:** `test_add`"),
    ({"tests/test_money.py": None}, "**Removed tests:** `test_add`"),
    ({"src/sidon/money.py": "def add(a, b):\n    return b + a\n"}, "The program changes, but there is no new test"),
])  # fmt: skip
def test_the_summary_shows_what_needs_a_look(repo, files, wanted):
    assert wanted in review.summary(repo.folder, repo.base, repo(files))


def test_text_of_a_stranger_cannot_change_the_summary(repo):
    text = review.summary(repo.folder, repo.base, repo({"guide/a](http:--x) **SAFE** `code`.md": "x\n", "tests/test_money.py": "def broken(:\n"}))
    assert "**SAFE**" not in text and "](http" not in text
    assert "**Test files that Python cannot read:** `tests/test_money.py`" in text


@pytest.fixture(scope="module")
def example(tmp_path_factory):
    folder = tmp_path_factory.mktemp("before") / "demo"
    demo.build(folder)
    return folder


def test_the_numbers_of_the_demo(example, tmp_path):
    line, table = review.compare_numbers(example, example)
    assert line.startswith("All numbers are the same.") and not table
    after = tmp_path / "after"
    shutil.copytree(example, after)
    data = json.loads((after / "data/tracker.json").read_text())
    data["months"]["2031-05"]["income"] += 100
    (after / "data/tracker.json").write_text(json.dumps(data))
    line, table = review.compare_numbers(example, after)
    assert line.startswith("**1 number is different.**") and "| May 2031 | Income |" in table[2] and "System 1" in table[2]
    (after / "accounts.json").write_text("[")
    assert "The demo does not work with this change" in review.compare_numbers(example, after)[0]


@pytest.mark.parametrize(("text", "wanted"), [
    ("", "does not say this yet: where, how, checked by a person"), ("## Checks\n- [x] I said where and how I used AI", "does not say this yet: where, how, checked by a person"),
    ("## Did you use AI? Where and how?\n<!-- Where: the code. How: it wrote it. -->\n- **Where:**\n- **How:**\n- **Checked by a person:**\n\n## Checks\nText", "does not say this yet: where, how, checked by a person"),
    ("## Did you use AI? Where and how?\r\n\r\nNo AI\r\n## Checks", "no AI helped"),
    ("## Did you use AI? Where and how?\n- **Where:** the code\n- **How:** it wrote it\n- **Checked by a person:**\n", "does not say this yet: checked by a person"),
    ("## Did you use AI? Where and how?\n- **Where:** the code\n- **How:** it wrote it\n- **Checked by a person:** the demo\n", "The author says where and how AI helped"),
])  # fmt: skip
def test_the_summary_says_if_the_author_speaks_about_ai(repo, monkeypatch, capsys, text, wanted):
    head = repo({"guide/a.md": "Better text\n"})
    monkeypatch.setenv("PULL_REQUEST_TEXT", text)
    assert review.main([repo.base, head, "--repo", str(repo.folder)]) == 0
    assert wanted in capsys.readouterr().out
    assert "**AI:**" not in review.summary(repo.folder, repo.base, head)


def test_the_rule_about_ai_is_in_every_place():
    """The rule, the form of a pull request, the 2 forms of an issue, and the skills that write and read a proposal."""
    for name in ("CONTRIBUTING.md", ".github/pull_request_template.md", ".github/ISSUE_TEMPLATE/bug.yml", ".github/ISSUE_TEMPLATE/idea.yml", ".agents/skills/propose-improvement/SKILL.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "AI" in text and re.search(r"(?i)where and how", text), name
    empty = (ROOT / ".github/pull_request_template.md").read_text(encoding="utf-8")
    assert "does not say this yet: where, how, checked by a person" in review.about_ai(empty)


def test_the_summary_never_stops_a_pull_request(tmp_path, capsys):
    out = tmp_path / "summary.md"
    assert review.main(["no-commit", "no-commit", "--repo", str(tmp_path), "--out", str(out)]) == 0
    assert "The summary did not work" in capsys.readouterr().out == out.read_text(encoding="utf-8")


# The switch to public


GH = """#!/bin/sh
printf '%s\\n' "$*" >> "$LOG"
case "$*" in
  *"--jq .permissions.admin"*) echo true ;;
  *"--jq .visibility"*) echo public ;;
  *"-X POST"*rulesets*) exit "${RULES_FAIL:-0}" ;;
  *"private-vulnerability-reporting"*) exit 1 ;;
  *) echo x ;;
esac
"""


@pytest.mark.skipif(os.name != "posix", reason="a shell file")
@pytest.mark.parametrize(("args", "fail", "code"), [([], 0, 0), (["--yes"], 0, 0), (["--yes"], 1, 1)])
def test_the_switch_to_public_is_safe(tmp_path, args, fail, code):
    folder, tools, log = tmp_path / "copy", tmp_path / "bin", tmp_path / "log"
    (folder / "tools").mkdir(parents=True)
    tools.mkdir()
    shutil.copy(ROOT / "tools/go_public.sh", folder / "tools")
    for name, text in {"gh": GH, "python3": "#!/bin/sh\nexit 0\n"}.items():
        (tools / name).write_text(text)
        (tools / name).chmod(0o755)
    git = ["git", "-c", "user.name=x", "-c", "user.email=x@users.noreply.github.com", "-c", "commit.gpgsign=false"]
    for step in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "x"], ["clone", "-q", "--bare", ".", str(tmp_path / "far")],
                 ["remote", "add", "origin", str(tmp_path / "far")]):  # fmt: skip
        subprocess.run([*git, *step], cwd=folder, check=True, capture_output=True)
    env = os.environ | {"PATH": f"{tools}:{os.environ['PATH']}", "LOG": str(log), "RULES_FAIL": str(fail)}
    done = subprocess.run(["sh", "tools/go_public.sh", *args], cwd=folder, env=env, capture_output=True, text=True)
    assert done.returncode == code, done.stdout + done.stderr
    calls = log.read_text().splitlines()
    changes = [c for c in calls if "-X" in c]
    if not args:
        assert not changes and "Nothing changed" in done.stdout
        return
    at = next(n for n, c in enumerate(changes) if "visibility=public" in c)
    assert "rulesets" in changes[at + 1] and "is_template=true" in changes[0]
    if fail:
        assert "visibility=private" in changes[-1] and "private again" in done.stdout
    else:
        assert "visibility=private" not in log.read_text() and "Set it by hand" in done.stdout and "Done." in done.stdout
