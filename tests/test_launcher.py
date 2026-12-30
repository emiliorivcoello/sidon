# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""`./sidon` in a fresh copy. A stand-in for uv and pip writes down what it gets, so no test downloads anything."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from sidon import guard

ROOT = Path(guard.__file__).resolve().parents[2]
CMD = (ROOT / "sidon.cmd").read_bytes()
#: A Python that makes a virtual environment with itself in it, and that only writes down what pip gets.
PYTHON = f"""#!/bin/sh
case "$1 $2" in
  "-m venv") mkdir -p "$3/bin" && cp "$0" "$3/bin/python"; echo "venv" >> "$LOG"; exit ;;
  "-m pip") [ "$3" = --version ] || echo "pip $*" >> "$LOG"; [ -z "$OFFLINE" ] || [ "$3" = --version ]; exit ;;
esac
exec "{sys.executable}" "$@"
"""
UV = """#!/bin/sh
echo "uv $*" >> "$LOG"
[ -z "$OFFLINE" ] || [ "$1" = venv ] || exit 1
[ "$1" != venv ] || { for last; do :; done; mkdir -p "$last/bin" && cp "$(command -v python3)" "$last/bin/python"; }
"""


def program(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


class Fresh:
    def __init__(self, base):
        self.base, self.path, self.log = base, base / "my copy of it", base / "log.txt"
        self.path.mkdir()
        shutil.copytree(ROOT / "src", self.path / "src", ignore=shutil.ignore_patterns("__pycache__", ".tmp-*"))
        for name in ("sidon", "pyproject.toml"):
            shutil.copy2(ROOT / name, self.path / name)
        self.set_version("9.9.9")
        program(base / "tools/python3", PYTHON)
        # The programs of this computer, without uv and without another Python.
        rest = [d for d in os.environ["PATH"].split(":") if d and not (Path(d) / "uv").exists()]
        self.env = {"PATH": ":".join([str(base / "tools"), *rest]), "HOME": str(base), "LOG": str(self.log), "SIDON_CONFIG": str(base / "config")}
        for n in range(11, 20):
            program(base / f"tools/python3.{n}", "#!/bin/sh\nexit 127\n")

    def set_version(self, version):
        file = self.path / "src/sidon/__init__.py"
        # Python can take the old compiled file if a new file has the same size and time.
        shutil.rmtree(file.parent / "__pycache__", ignore_errors=True)
        file.write_text(re.sub(r'__version__ = "[^"]+"', f'__version__ = "{version}"', file.read_text()))

    def with_uv(self):
        program(self.base / "tools/uv", UV)

    def start(self, launcher=None, cwd="/", **more):
        """Returns the exit code, the output and what was installed in this start."""
        self.log.write_text("")
        done = subprocess.run([str(launcher or self.path / "sidon"), "status"], cwd=cwd, env=self.env | more, capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr, self.log.read_text()


@pytest.fixture
def fresh(tmp_path):
    if os.name == "nt":
        pytest.skip("this is the launcher for Mac and Linux. The workflow Tests starts the one for Windows")
    return Fresh(tmp_path)


@pytest.mark.parametrize("uv", [True, False])
def test_the_first_start_installs_and_the_second_does_not(fresh, uv):
    if uv:
        fresh.with_uv()
    code, text, log = fresh.start()
    assert code == 0 and '"version": "9.9.9"' in text and "This happens once" in text
    assert ("uv pip install" in log) is uv and f"-e {fresh.path}" in log
    code, text, log = fresh.start(cwd=fresh.path)
    assert code == 0 and log == "" and "installs" not in text


def test_new_dependencies_after_an_update(fresh):
    fresh.start()
    with (fresh.path / "pyproject.toml").open("a") as file:
        file.write("# another package\n")
    code, _, log = fresh.start()
    assert code == 0 and "pip" in log and "venv" not in log
    assert fresh.start()[2] == ""


def test_through_a_link(fresh):
    (fresh.base / "links").mkdir()
    (fresh.base / "links/one").symlink_to("../my copy of it/sidon")
    (fresh.base / "two").symlink_to(fresh.base / "links/one")
    for link in (fresh.base / "links/one", fresh.base / "two"):
        code, text, _ = fresh.start(link)
        assert code == 0 and "9.9.9" in text


def test_a_copied_folder_uses_its_own_code(fresh):
    fresh.start()
    shutil.copytree(fresh.path, fresh.base / "second")
    fresh.set_version("1.1.1")
    assert '"version": "9.9.9"' in fresh.start(fresh.base / "second/sidon")[1]
    assert '"version": "1.1.1"' in fresh.start()[1]


@pytest.mark.parametrize("uv", [True, False])
def test_no_internet(fresh, uv):
    if uv:
        fresh.with_uv()
    code, text, _ = fresh.start(OFFLINE="1")
    assert code == 1 and "Check the internet connection" in text
    code, text, log = fresh.start()
    assert code == 0 and "pip" in log


def test_a_broken_environment_is_made_again(fresh):
    fresh.start()
    (fresh.path / ".venv/bin/python").unlink()
    code, _, log = fresh.start()
    assert code == 0 and "venv" in log
    # A stop in the middle of the first start.
    shutil.rmtree(fresh.path / ".venv")
    (fresh.path / ".venv").mkdir()
    assert fresh.start()[0] == 0


def test_python_is_too_old(fresh):
    program(fresh.base / "tools/python3", "#!/bin/sh\nexit 1\n")
    program(fresh.base / "tools/python", "#!/bin/sh\nexit 1\n")
    code, text, _ = fresh.start()
    assert code == 1 and "Python 3.11 or newer" in text and not (fresh.path / ".venv").exists()


def test_the_exit_code_comes_through(fresh):
    fresh.start()
    done = subprocess.run([str(fresh.path / "sidon"), "refresh"], env=fresh.env, capture_output=True, text=True)
    assert done.returncode == 2 and "setup has not started" in done.stderr


def test_the_windows_launcher_does_the_same():
    """It cannot run here, so this compares the parts that must be there."""
    shell = (ROOT / "sidon").read_text()
    text = CMD.decode("ascii").replace("\r\n", "\n")
    for line in re.findall(r'echo "(Sidon [^"]+)"', shell):
        assert line in text
    for part in ("sys.version_info < (3, 11)", "-m venv", "ensurepip", "pip install --quiet --disable-pip-version-check -e"):
        assert part in shell and part in text
    assert 'fc /b "%HERE%pyproject.toml" "%STAMP%"' in text and 'copy /y "%HERE%pyproject.toml" "%STAMP%"' in text
    assert 'set "PYTHONPATH=%HERE%src"' in text
    # The update replaces this file while it runs, so the last command and the exit are on one line.
    line = next(x for x in text.split("\n") if x.startswith('"%PY%" -m sidon %* & if errorlevel 3 (exit /b 3)'))
    assert line.endswith("else exit /b 1") and not re.search(r"exit /b(?! \d)", line), "without a number, Windows always reports 0"
    # Every jump has its label.
    assert set(re.findall(r"goto (\w+)", text)) == set(re.findall(r"(?m)^:(\w+)", text))


def test_line_ends():
    """Windows needs CRLF in a .cmd file. The shell needs LF."""
    assert CMD.count(b"\r\n") == CMD.count(b"\n")
    assert b"\r" not in (ROOT / "sidon").read_bytes() + (ROOT / "hooks/pre-commit").read_bytes()
    names = ["sidon", "sidon.cmd", "vault/files/a.sidon", "docs/index.html", "guide/a.pdf", "a.png", "hooks/pre-commit"]
    out = subprocess.run(["git", "check-attr", "text", "eol", "--", *names], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    rules = {tuple(line.split(": ")[:2]): line.split(": ")[2] for line in out.splitlines()}
    assert rules["sidon.cmd", "eol"] == "crlf" and rules["sidon", "eol"] == rules["hooks/pre-commit", "eol"] == "lf"
    assert all(rules[n, "text"] == "unset" for n in ("vault/files/a.sidon", "guide/a.pdf", "a.png"))
