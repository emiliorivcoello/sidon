# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The real git hook, with real commits in a temporary copy."""

import base64
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import CODE, PASSCODE

from sidon import dashboard, guard, vault

ROOT = Path(guard.__file__).resolve().parents[2]
PLAIN = f'<meta name="generator" content="{dashboard.PLAIN_MARK}"><p>Demo Noodle Bar</p>'


def card_number(start="4539", length=16):
    """A number with a correct check digit. It is made here, so that no file holds one."""
    body = (start + "1480335109267245")[: length - 1]
    return next(body + str(d) for d in range(10) if guard._luhn(body + str(d)))


def oldest_python():
    """Python 3.9 if this computer has it, because the hook must work with it."""
    places = [shutil.which("python3.9"), *Path.home().glob(".local/share/uv/python/cpython-3.9*/bin/python3.9")]
    return next((str(p) for p in places if p), sys.executable)


def few_programs(folder):
    """A folder with only a few programs, and the Python of the hook is the oldest one. Windows keeps all its programs."""
    if os.name == "nt":
        return os.environ["PATH"]
    tools = folder / "tools"
    tools.mkdir()
    for name in ("git", "sh", "cat", "env"):
        (tools / name).symlink_to(shutil.which(name))
    (tools / "python3").symlink_to(oldest_python())
    return str(tools)


WINDOWS = {k: v for k, v in os.environ.items() if os.name == "nt" and k.upper() in ("SYSTEMROOT", "TEMP", "TMP", "PATHEXT", "COMSPEC", "USERPROFILE", "LOCALAPPDATA")}
not_windows = pytest.mark.skipif(os.name == "nt", reason="Windows has no such links and shell files")


class Copy:
    def __init__(self, path):
        self.path = path
        self.env = {"PATH": few_programs(path.parent), "HOME": str(path.parent), "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C.UTF-8", "SIDON_CONFIG": str(path.parent / "config"),
                    **WINDOWS, **{f"GIT_{who}_{what}": "fake@example.org" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}}  # fmt: skip
        self.git("init", "-q", "-b", "main")
        self.git("config", "core.hooksPath", "hooks")
        for name in ("hooks/pre-commit", "src/sidon/guard.py", "src/sidon/assets/icon-180.png", ".gitignore", ".gitattributes"):
            self.put(name, (ROOT / name).read_bytes())
        (path / "hooks/pre-commit").chmod(0o755)
        self.put("README.md", "Sidon")
        self.make_list()
        assert self.commit() is None

    def git(self, *args, check=True):
        return subprocess.run(["git", *args], cwd=self.path, env=self.env, capture_output=True, text=True, check=check)

    def put(self, name, data):
        path = self.path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
        return path

    def make_list(self):
        names = ["README.md", ".gitignore", ".gitattributes", *(p.relative_to(self.path).as_posix() for d in ("hooks", "src") for p in (self.path / d).rglob("*") if p.is_file())]
        self.put(guard.LIST, json.dumps({"source": "x", "version": "0.1.0", "files": {n: guard.fingerprint((self.path / n).read_bytes()) for n in names}}))

    def use(self):
        """A person uses this copy now."""
        self.put("my/settings.json", "{}")

    def commit(self, *names):
        """None if the commit went through, or what the hook said. The commit is taken back."""
        self.git("add", "-f", "--", *names) if names else self.git("add", "-A")
        return self.try_commit()

    def try_commit(self):
        done = self.git("commit", "-q", "-m", "x", check=False)
        if done.returncode == 0:
            return None
        assert "Traceback" not in done.stderr and "Nothing was saved to git" in done.stderr or "nothing was saved to git" in done.stderr, done.stderr
        self.git("reset", "-q")
        return done.stderr


@pytest.fixture
def copy(tmp_path):
    (tmp_path / "a copy").mkdir()
    return Copy(tmp_path / "a copy")


@pytest.mark.parametrize("used", [False, True])
@pytest.mark.parametrize(("name", "data"), [
    ("statement.pdf", b"x"), ("June.CSV", b"x"), ("a/b/money.xlsx", b"x"), ("export.ofx", b"x"), ("letter.docx", b"x"), ("screen.PNG", b"x"), ("photo.heic", b"x"),
    ("statement", b"%PDF-1.7 x"), ("notes.txt", b"PK\x03\x04 x"), ("picture.dat", b"\x89PNG x"),
    (".env", b"x"), ("deep/.env.local", b"x"), ("prod.env", b"x"), ("x.passcode", b"x"),
    ("my/notes.txt", b"x"), ("my-before-1a2b3c/notes.txt", b"x"), ("My/notes.txt", b"x"),
    ("vault/notes.txt", b"x"), ("vault/files/a.sidon", b"x"), ("vault/index.sidon", b"plain"), ("vault/index.sidon", vault.MAGIC + b"readable words " * 30),
    ("docs/notes.txt", b"x"), ("docs/index.html", b"<html>x"), ("docs/sub/index.html", b"x"),
    ("page.html", PLAIN.encode()), ("docs/index.html", PLAIN.encode()),
])  # fmt: skip
def test_private_files_never_get_in(copy, used, name, data):
    if used:
        copy.use()
    copy.put(name, data)
    assert name in copy.commit(name)


@pytest.mark.parametrize("name", ["with space.pdf", 'quote".pdf', "it's.pdf", "\u00e9\u4e2d\u0444.pdf", "-n.pdf", "0:README.md.pdf", "1:x.pdf", "new\nline.pdf", ":(glob).pdf", "$(x).pdf"])
def test_strange_names(copy, name):
    if os.name == "nt" and set(name) & set('":\n'):
        pytest.skip("Windows does not allow this file name")
    copy.put(name, "x")
    copy.git("--literal-pathspecs", "add", "-f", "--", name)
    assert "it looks like a statement" in copy.try_commit()


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux allows this file name")
def test_a_name_that_is_not_text(copy):
    (copy.path / os.fsdecode(b"\xff\xfe.pdf")).write_bytes(b"x")
    copy.git("add", "-A", "-f")
    assert "it looks like a statement" in copy.try_commit()


@pytest.mark.parametrize("text", ["{}", "a,{},b", "Card {}.", "card={}\n", "{} 2031-06-14"])
@pytest.mark.parametrize("form", [lambda n: n, lambda n: " ".join(n[i : i + 4] for i in range(0, 16, 4)), lambda n: "-".join(n[i : i + 4] for i in range(0, 16, 4))])
def test_card_numbers(text, form):
    assert guard.check("notes.md", text.format(form(card_number())).encode()) == "it contains a card number"


def test_other_card_numbers_and_numbers_that_are_no_cards():
    short = card_number("3714", 15)
    assert guard.check("notes.md", f"{short[:4]} {short[4:10]} {short[10:]}".encode()) and guard.check("notes.md", short.encode())
    number = card_number()
    wrong = number[:-1] + str((int(number[-1]) + 1) % 10)
    for text in (wrong, f"0.{number}", f"{number}.5", f"9{number}777777", f"12,{number}", "4000000000000000", "M42 10 50 20 60 30 70 40 42 10 50 20", "2031-07-20 2031-07-21"):
        assert guard.check("notes.md", text.encode()) is None, text


def test_card_number_in_a_commit(copy):
    copy.put("notes.md", f"Demo card {card_number()}")
    assert "card number" in copy.commit()


def test_secrets_of_this_computer(copy):
    grouped = "-".join(CODE[i : i + 6] for i in range(0, 24, 6))
    copy.put("../config/abc.json", json.dumps({"passcode": PASSCODE, "setup_code": grouped, "before": {"passcode": "3141592654", "setup_code": CODE}}))
    copy.put("../config/list.json", "[1]")
    copy.put("../config/damaged.json", "{")
    for text in (PASSCODE, CODE, grouped, grouped.upper(), "3141592654"):
        copy.put("notes.md", f"text {text} text")
        said = copy.commit()
        assert "your passcode or your setup code" in said and text not in said


def test_sealed_files_and_the_locked_page(copy, secret, demo_once):
    from sidon import publish
    from sidon.home import Home

    copy.use()
    home = Home(demo_once)
    vault.save(home, copy.path)
    (demo_once / vault.MARKER).unlink()
    page = publish.lock(home.dashboard.read_text(encoding="utf-8"), *secret)
    copy.put("docs/index.html", page)
    assert copy.commit("vault", "docs") is None
    # A page that only looks locked: the data is not sealed.
    start, end = page.index('">', page.index('id="sealed"')) + 2, page.index("</script>")
    fake = page[:start] + base64.b64encode(b"Demo Noodle Bar 41.50 " * 100).decode() + page[end:]
    copy.put("docs/index.html", fake)
    assert "not locked" in copy.commit("docs")
    copy.put("docs/index.html", page.replace("</body>", "Demo Noodle Bar 41.50 " * 2000 + "</body>"))
    assert "not locked" in copy.commit("docs")


def test_a_copy_in_use_takes_only_the_files_of_sidon(copy):
    copy.put("notes.md", "harmless")
    assert copy.commit() is None  # Nobody uses this copy yet.
    copy.use()
    copy.put("more.md", "harmless")
    assert "more.md: it is not a part of Sidon" in copy.commit()
    (copy.path / "more.md").unlink()
    copy.put("README.md", "My rent is 1,234.00")
    assert "README.md: it is a file of Sidon that changed" in copy.commit()
    copy.env["SIDON_DEVELOP"] = "1"
    assert copy.commit() is None


def test_a_cloud_session_is_a_copy_in_use(copy):
    copy.put("vault/key.sidon", vault.MAGIC + os.urandom(76))
    assert copy.commit() is None
    copy.put("notes.md", "x")
    assert "not a part of Sidon" in copy.commit()


def test_a_rename(copy):
    copy.put("notes.md", "harmless text that is long enough for git to see the same file again")
    copy.commit()
    copy.git("mv", "notes.md", "notes.csv")
    assert "notes.csv" in copy.try_commit()


def test_the_check_reads_what_git_has(copy):
    path = copy.put("notes.md", PLAIN)
    copy.git("add", "notes.md")
    path.write_text("harmless")
    assert "readable dashboard" in copy.try_commit()
    copy.git("add", "notes.md")
    path.write_text(PLAIN)
    copy.git("commit", "-q", "-m", "x")
    path.unlink()
    # The check of all files also reads git, not the disk.
    copy.put("other.md", PLAIN)
    copy.git("add", "other.md")
    (copy.path / "other.md").unlink()
    done = subprocess.run([sys.executable, "src/sidon/guard.py", "--all"], cwd=copy.path, env=copy.env, capture_output=True, text=True)
    assert done.returncode == 1 and "other.md" in done.stderr and "notes.md" not in done.stderr


@not_windows
def test_links(copy):
    outside = copy.put("../outside.txt", "private")
    (copy.path / "notes.md").symlink_to(outside)
    assert "link to another file" in copy.commit()
    (copy.path / "notes.md").unlink()
    (copy.path / "my").symlink_to(outside.parent)
    assert "link to another file" in copy.commit("my")
    (copy.path / "my").unlink()
    inner = copy.path / "inner"
    subprocess.run(["git", "clone", "-q", ".", str(inner)], cwd=copy.path, env=copy.env, check=True)
    assert "link to another repository" in copy.commit("inner")


def test_commit_all_and_commit_one_file(copy):
    copy.put("README.md", PLAIN)
    for args in (("-a",), ("README.md",), ("--amend", "-a")):
        done = copy.git("commit", "-q", "-m", "x", *args, check=False)
        assert done.returncode and "README.md" in done.stderr


def test_a_file_can_go_away(copy):
    copy.put("notes.md", "x")
    copy.commit()
    copy.use()
    (copy.path / "notes.md").unlink()
    assert copy.commit() is None


@pytest.mark.parametrize("text", ["{", "[]", "{}", '{"files": 1}'])
def test_a_damaged_list_stops_the_commit(copy, text):
    copy.put(guard.LIST, text)
    assert "Sidon cannot check these files" in copy.commit()


@not_windows
def test_without_python_nothing_gets_in(copy):
    Path(copy.env["PATH"], "python3").unlink()
    copy.put("notes.md", "x")
    assert "Python is missing" in copy.commit()


@not_windows
def test_a_python_that_does_not_run_is_skipped(copy):
    tools = Path(copy.env["PATH"])
    (tools / "python3").rename(tools / "python")
    (tools / "python3").write_text("#!/bin/sh\necho 'get Python from the store' >&2\nexit 9\n")
    (tools / "python3").chmod(0o755)
    copy.put("notes.pdf", "x")
    assert "it looks like a statement" in copy.commit("notes.pdf")
    copy.put("notes.md", "x")
    assert copy.commit("notes.md") is None


def test_every_file_of_sidon_passes(tmp_path):
    """The files of this copy, as if they were on the list."""
    names = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    files = {n: (ROOT / n).read_bytes() for n in names.split("\0") if n and n.split("/")[0] not in ("docs", "vault") and (ROOT / n).is_file()}
    own = {n: guard.fingerprint(data) for n, data in files.items()}
    assert [(n, why) for n, data in files.items() if (why := guard.check(n, data, (), own, True))] == []


def test_the_guard_runs_on_python_3_9():
    done = subprocess.run([oldest_python(), "-I", str(ROOT / "src/sidon/guard.py"), "--staged"], cwd=ROOT, capture_output=True, text=True)
    assert "SyntaxError" not in done.stderr and "Traceback" not in done.stderr
