# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""An update from a fake project with 2 versions, into a copy like "Use this template" makes it: with its own history."""

import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
from conftest import PASSCODE
from test_guard import WINDOWS, few_programs, not_windows

from sidon import guard, migrate, passcode, update, vault
from sidon.home import DATA_VERSION, Home, SidonError

ROOT = Path(guard.__file__).resolve().parents[2]
ENV = {"GIT_CONFIG_NOSYSTEM": "1", **{f"GIT_{who}_{what}": "fake@example.org" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}}
CHANGES = "# Changes\n\n## 0.3.0\n\nThird words.\n\n### Detail\n\n## 0.2.0\n\nSecond words.\n\n## 0.1.0\n\nFirst words.\n"


def git(folder, *args):
    return subprocess.run(["git", *args], cwd=folder, env=os.environ | ENV, capture_output=True, text=True, check=True).stdout


def remove(folder):
    """Git makes its files read-only, and Windows does not delete such a file."""

    def again(action, name, _):
        os.chmod(name, 0o700)
        action(name)

    shutil.rmtree(folder, onerror=again)


def put(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def release(root, version, break_it=None):
    code = (ROOT / "src/sidon/__init__.py").read_text(encoding="utf-8")
    put(root, "src/sidon/__init__.py", code.replace(f'__version__ = "{update.__version__}"', f'__version__ = "{version}"'))
    git(root, "add", "-A", "-f")
    found = update.make_list(root, str(root)) | {"version": version}
    if break_it:
        break_it(found)
    put(root, guard.LIST, json.dumps(found))
    git(root, "add", "-A", "-f")
    git(root, "commit", "-q", "-m", version)
    git(root, "tag", f"v{version}")


@pytest.fixture(scope="session")
def project(tmp_path_factory):
    """The real code of Sidon as version 0.1.0, and a version 0.2.0 with changes."""
    root = tmp_path_factory.mktemp("upstream") / "project"
    for name in ("src", "hooks", "sidon", "sidon.cmd", "pyproject.toml", ".gitignore", ".gitattributes"):
        source, target = ROOT / name, root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", ".tmp-*"))
        else:
            shutil.copy2(source, target)
    git(root, "init", "-q", "-b", "main")
    put(root, "CHANGELOG.md", CHANGES.partition("## 0.3.0")[0] + "## 0.1.0" + CHANGES.partition("## 0.1.0")[2])
    put(root, "README.md", "The first text\n")
    put(root, "guide/old name.md", "This file goes away\n")
    put(root, "guide/kept.md", "The same in both versions\n")
    release(root, "0.1.0")
    git(root, "rm", "-q", "guide/old name.md")
    put(root, "CHANGELOG.md", CHANGES.replace("## 0.3.0\n\nThird words.\n\n### Detail\n\n", ""))
    put(root, "README.md", "The second text\n")
    put(root, "guide/new.md", "This file is new\n")
    release(root, "0.2.0")
    return root


def next_version(project, tmp_path, break_it=None):
    """A copy of the project with one more version."""
    root = tmp_path / "project"
    shutil.copytree(project, root)
    for old in ("0.1.0", "0.2.0"):
        git(root, "tag", "-d", f"v{old}")
    put(root, "CHANGELOG.md", CHANGES)
    release(root, "0.3.0", break_it)
    return root


@pytest.fixture
def mine(project, tmp_path):
    """The copy of a user, made from version 0.1.0, with data, a saved copy and a published page."""
    root = tmp_path / "my copy"
    git(tmp_path, "clone", "-q", "--branch", "v0.1.0", str(project), str(root))
    remove(root / ".git")
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "core.hooksPath", "hooks")
    git(root, "add", "-A", "-f")
    git(root, "commit", "-q", "-m", "Start")
    Home(root / "my").create()
    put(root, "my/inbox/a.csv", "Demo Noodle Bar")
    put(root, "my/data/tracker.json", "{}")
    put(root, "my/decisions.md", "# Decisions")
    put(root, "vault/key.sidon", "sealed")
    put(root, "docs/index.html", "locked")
    return root


def files(root, *folders):
    return {p.relative_to(root).as_posix(): p.read_bytes() for f in folders or (".",) for p in (root / f).rglob("*") if p.is_file() and ".git" not in p.relative_to(root).parts[:1]}


def core(root):
    return {n: data for n, data in files(root).items() if n.split("/")[0] not in update.PRIVATE and not n.endswith(".pyc")}


def point_to(root, address, **changes):
    found = json.loads((root / guard.LIST).read_text())
    put(root, guard.LIST, json.dumps(found | {"source": str(address)} | changes))


def test_an_update(mine, project):
    private = files(mine, "my", "vault", "docs")
    put(mine, "src/sidon/__pycache__/old.pyc", "old code")
    done = update.run(root=mine)
    assert done["new"] and (done["before"], done["version"]) == ("0.1.0", "v0.2.0")
    assert files(mine, "my", "vault", "docs") == private
    assert core(mine) == core(project) and not list((mine / "src").rglob("__pycache__"))
    assert "guide/new.md" in done["changed"] and done["removed"] == ["guide/old name.md"] and done["your_edits"] == []
    assert "Second words" in done["notes"] and "First words" not in done["notes"]
    assert os.access(mine / "sidon", os.X_OK) and os.access(mine / "hooks/pre-commit", os.X_OK)
    assert update.run(root=mine) == {"version": "0.2.0", "new": False}


def test_changed_files_are_kept(mine):
    put(mine, "README.md", "My own words")
    put(mine, "guide/old name.md", "My own notes")
    put(mine, "guide/new.md", "My own file with the name of a new one")
    done = update.run(root=mine)
    assert done["your_edits"] == ["README.md", "guide/new.md", "guide/old name.md"]
    kept = mine / "my/before-update/0.1.0"
    assert (kept / "README.md").read_text() == "My own words"
    assert (kept / "guide/old name.md").read_text() == "My own notes"
    assert (kept / "guide/new.md").read_text().startswith("My own file")
    assert (mine / "README.md").read_text() == "The second text\n"
    # Back to the old version, another change, and the update again: no copy replaces another one.
    update.run("v0.1.0", root=mine)
    put(mine, "README.md", "Other words")
    update.run(root=mine)
    assert (kept / "README.md").read_text() == "My own words"
    assert (mine / "my/before-update/0.1.0-2/README.md").read_text() == "Other words"


HOSTILE = {
    "my": lambda x: x["files"].update({"my/settings.json": "0"}),
    "MY": lambda x: x["files"].update({"MY/settings.json": "0"}),
    "copy": lambda x: x["files"].update({"my-before-1/a": "0"}),
    "dot": lambda x: x["files"].update({"./my/settings.json": "0"}),
    "vault": lambda x: x["files"].update({"vault/key.sidon": "0"}),
    "docs": lambda x: x["files"].update({"docs/index.html": "0"}),
    "git": lambda x: x["files"].update({".git/hooks/x": "0"}),
    "GIT": lambda x: x["files"].update({".GIT/config": "0"}),
    "up": lambda x: x["files"].update({"src/../../x": "0"}),
    "full": lambda x: x["files"].update({"/tmp/x": "0"}),
    "windows": lambda x: x["files"].update({"..\\x": "0"}),
    "drive": lambda x: x["files"].update({"C:x": "0"}),
    "space": lambda x: x["files"].update({"my./x": "0"}),
    "empty name": lambda x: x["files"].update({"": "0"}),
    "wrong mark": lambda x: x["files"].update({"README.md": "0"}),
    "missing file": lambda x: x["files"].update({"guide/nothing.md": "0"}),
    "no guard": lambda x: x["files"].pop("src/sidon/guard.py"),
    "no files": lambda x: x["files"].clear(),
    "no list": lambda x: x.pop("files"),
    "a number": lambda x: x["files"].update({"README.md": 1}),
    "wrong kind": lambda x: x.update({"files": []}),
    "other version": lambda x: x.update({"version": "9.9.9"}),
    "no version": lambda x: x.update({"version": None}),
}


@pytest.mark.parametrize("kind", HOSTILE)
def test_a_damaged_or_hostile_list(mine, project, tmp_path, kind):
    point_to(mine, next_version(project, tmp_path, HOSTILE[kind]))
    before = files(mine)
    with pytest.raises(SidonError, match="Nothing changed"):
        update.run(root=mine)
    assert files(mine) == before


@not_windows
@pytest.mark.parametrize("whole_folder", [False, True])
def test_a_link_in_the_new_version(mine, project, tmp_path, whole_folder):
    (tmp_path / "outside").mkdir()
    put(tmp_path, "outside/x.md", "private file of this computer")

    root = tmp_path / "project"
    name = "linked/x.md" if whole_folder else "x.md"

    def break_it(found):
        found["files"][name] = guard.fingerprint(b"private file of this computer")
        link = root / name.split("/")[0]
        link.symlink_to(tmp_path / "outside" / ("" if whole_folder else "x.md"))

    point_to(mine, next_version(project, tmp_path, break_it))
    before = files(mine)
    with pytest.raises(SidonError, match="is damaged"):
        update.run(root=mine)
    assert files(mine) == before


def test_a_damaged_list_of_the_user(mine):
    for text in ("{", "[]", None):
        if text is None:
            (mine / guard.LIST).unlink()
        else:
            put(mine, guard.LIST, text)
        with pytest.raises(SidonError, match="missing or damaged"):
            update.run(root=mine)


def test_a_stop_in_the_middle_can_be_repeated(mine, project, tmp_path, monkeypatch):
    put(mine, "README.md", "My own words")
    start = tmp_path / "start"
    shutil.copytree(mine, start, symlinks=True)
    real = os.replace
    for step in range(100):
        remove(mine)
        shutil.copytree(start, mine, symlinks=True)
        left = [step]

        def replace(a, b, left=left):
            left[0] -= 1
            if left[0] < 0:
                raise KeyboardInterrupt
            real(a, b)

        with monkeypatch.context() as patch:
            patch.setattr(os, "replace", replace)
            try:
                update.run(root=mine)
                break
            except KeyboardInterrupt:
                pass
        # Every file is whole, and the list still has the old version. So the update starts again.
        assert update.read_list(mine)["version"] == "0.1.0"
        done = update.run(root=mine)
        assert done["new"] and "Second words" in done["notes"]
        assert core(mine) == core(project)
        kept = files(mine, "my/before-update")
        assert list(kept.values()) == [b"My own words"], step
    assert step > 4


def test_an_older_version_only_by_name(mine, project):
    update.run(root=mine)
    assert update.run(root=mine)["new"] is False
    done = update.run("0.1.0", root=mine)
    assert done["version"] == "v0.1.0" and done["notes"] == ""
    assert (mine / "README.md").read_text() == "The first text\n" and (mine / "guide/old name.md").exists() and not (mine / "guide/new.md").exists()
    with pytest.raises(SidonError, match="v0.1.0, v0.2.0"):
        update.run("v7.0.0", root=mine)


def test_an_older_version_that_cannot_read_the_data(mine):
    put(mine, "my/settings.json", json.dumps({"data_version": DATA_VERSION + 1}))
    before = files(mine)
    with pytest.raises(SidonError, match="too old for your data"):
        update.run("v0.1.0", root=mine)
    assert files(mine) == before


def test_no_network(mine):
    before = files(mine)
    for address in (mine.parent / "nothing", "https://127.0.0.1:9/nobody/sidon", "--upload-pack=touch x"):
        point_to(mine, address)
        with pytest.raises(SidonError, match="cannot reach .* Check the internet connection"):
            update.run(root=mine)
    point_to(mine, "x")
    assert files(mine).keys() == before.keys()


def test_no_version_yet(mine, tmp_path):
    git(tmp_path, "init", "-q", "empty")
    point_to(mine, tmp_path / "empty")
    with pytest.raises(SidonError, match="no published version"):
        update.run(root=mine)


def test_the_hook_lets_the_user_commit_the_update(mine, project):
    env = ENV | WINDOWS | {"PATH": few_programs(mine.parent), "HOME": str(mine.parent)}
    remove(mine / "vault")
    remove(mine / "docs")
    update.run(root=mine)
    subprocess.run(["git", "add", "-A"], cwd=mine, env=env, check=True)
    done = subprocess.run(["git", "commit", "-q", "-m", "Update"], cwd=mine, env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert set(git(mine, "ls-files", "-z").split("\0")) - {""} == {*update.read_list(project)["files"], guard.LIST}
    put(mine, "README.md", "My own words")
    subprocess.run(["git", "add", "-A"], cwd=mine, env=env, check=True)
    assert subprocess.run(["git", "commit", "-q", "-m", "Mine"], cwd=mine, env=env, capture_output=True).returncode


def test_the_list_leaves_out_the_data(tmp_path):
    git(tmp_path, "init", "-q")
    for name in ("a.md", "my/x", "vault/x", "docs/x", guard.LIST):
        put(tmp_path, name, "x")
    git(tmp_path, "add", "-f", ".")
    assert list(update.make_list(tmp_path, "x")["files"]) == ["a.md"]
    put(tmp_path, "caf\u00e9.md", "x")
    git(tmp_path, "add", "-f", ".")
    with pytest.raises(SidonError, match="refuses this file name"):
        update.make_list(tmp_path, "x")


# The full command, with the launcher and a new process for the new code.


@pytest.fixture
def app(mine):
    """The copy of the user with the Python packages of this test run, so that nothing is downloaded."""
    remove(mine / "vault")
    remove(mine / "docs")
    if os.name == "nt":
        subprocess.run([sys.executable, "-m", "venv", "--system-site-packages", "--without-pip", str(mine / ".venv")], check=True)
        shutil.copy(mine / "pyproject.toml", mine / ".venv/sidon-installed.txt")
    else:
        python = put(mine, ".venv/bin/python", f'#!/bin/sh\ncase "$*" in *pip*) exit 0;; esac\nexec "{sys.executable}" "$@"\n')
        python.chmod(0o755)
    path = [d for d in os.environ["PATH"].split(os.pathsep) if d and not (Path(d) / "uv").exists()]
    # A person has no such setting. With it, a text can come in another order than here.
    env = {k: v for k, v in os.environ.items() if k not in ("SIDON_HOME", "PYTHONUNBUFFERED")} | {"PATH": os.pathsep.join(path)}

    def run(*args, **more):
        name = "sidon.cmd" if os.name == "nt" else "sidon"
        return subprocess.run([str(mine / name), *args], env=env | more, cwd=mine.parent, capture_output=True, text=True, encoding="utf-8")

    return run


def test_the_command(mine, app):
    put(mine, "my/settings.json", json.dumps({"currency": "USD", "copy_id": "x", "sidon_version": "0.1.0"}))
    done = app("update")
    assert done.returncode == 0, done.stderr
    assert "Second words" in done.stdout
    assert json.loads((mine / "my/settings.json").read_text())["sidon_version"] == "0.2.0"
    assert not (mine / "my/numbers-before-update.json").exists()
    done = app("update")
    assert done.returncode == 0 and '"new": false' in done.stdout


def test_the_command_finishes_an_update_that_stopped(mine, app):
    assert app("update").returncode == 0
    put(mine, "my/settings.json", json.dumps({"copy_id": "x", "sidon_version": "0.1.0"}))
    put(mine, "my/numbers-before-update.json", "{}")
    done = app("update")
    assert done.returncode == 0, done.stderr
    assert json.loads((mine / "my/settings.json").read_text())["sidon_version"] == "0.2.0"
    assert not (mine / "my/numbers-before-update.json").exists()


def test_the_command_compares_the_numbers(mine, app, demo_once):
    shutil.rmtree(mine / "my")
    shutil.copytree(demo_once, mine / "my")
    tracker = json.loads((mine / "my/data/tracker.json").read_text())
    month = sorted(tracker["months"])[0]
    tracker["months"][month]["income"] += 1
    put(mine, "my/data/tracker.json", json.dumps(tracker))
    done = app("update")
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)  # 1 result, also when a second program finishes the update.
    assert result["new"] and result["months_with_changed_numbers"] == [month]
    assert result["systems"]["comparison"] == "done"


def test_the_command_without_a_network(mine, app):
    point_to(mine, mine.parent / "nothing")
    before = files(mine, "my")
    done = app("update")
    assert done.returncode == 2 and "Check the internet connection" in done.stderr and "Traceback" not in done.stderr
    assert files(mine, "my") == before


def test_saved_data_must_be_open_first(mine, app):
    shutil.rmtree(mine / "my")
    put(mine, "vault/key.sidon", "sealed")
    done = app("update")
    assert done.returncode == 2 and "sidon open" in done.stderr
    assert update.read_list(mine)["version"] == "0.1.0"


# The user's data moves to a new form.


def test_migration(home, monkeypatch):
    seen = []
    monkeypatch.setattr(migrate, "DATA_VERSION", 3)
    monkeypatch.setattr(migrate, "STEPS", {1: lambda h: seen.append(1), 2: lambda h: h.save("rules", {"text": ["new"], "lines": {}})})
    home.save("settings", home.settings | {"data_version": 1})
    assert migrate.run(home) == [2, 3] and seen == [1]
    assert home.settings["data_version"] == 3 and home.load("rules")["text"] == ["new"]
    assert migrate.run(home) == []


def test_a_step_that_fails_changes_nothing(home, monkeypatch):
    def step(h):
        h.save("rules", {"half": "done"})
        (h.data / "extra.json").write_text("x")
        raise RuntimeError("bad data")

    monkeypatch.setattr(migrate, "DATA_VERSION", 2)
    monkeypatch.setattr(migrate, "STEPS", {1: step})
    home.save("settings", home.settings | {"data_version": 1})
    before = files(home.path)
    with pytest.raises(SidonError, match="Your data is as it was before"):
        migrate.run(home)
    assert {n: d for n, d in files(home.path).items() if "before-update" not in n and "extra" not in n} == before


def test_a_stop_in_the_middle_of_a_step(home, monkeypatch):
    calls = []

    def step(h):
        rules = h.load("rules")
        assert "moved" not in rules
        h.save("rules", rules | {"moved": True})
        calls.append(1)
        if len(calls) == 1:
            raise KeyboardInterrupt

    monkeypatch.setattr(migrate, "DATA_VERSION", 2)
    monkeypatch.setattr(migrate, "STEPS", {1: step})
    home.save("settings", home.settings | {"data_version": 1})
    with pytest.raises(KeyboardInterrupt):
        migrate.run(home)
    assert migrate.run(home) == [2]
    assert home.load("rules")["moved"] and home.settings["data_version"] == 2
    # The same step for other data does not bring the old copy back.
    home.save("settings", home.settings | {"data_version": 1})
    home.save("rules", {"text": ["later"], "lines": {}})
    assert migrate.run(home) == [2] and home.load("rules") == {"text": ["later"], "lines": {}, "moved": True}
    assert [p.name for p in (home.path / "before-update").iterdir()] == ["data-1"]


def test_open_moves_old_data_forward(home, monkeypatch, secret, tmp_path):
    vault.save(home, tmp_path)
    monkeypatch.setattr(migrate, "DATA_VERSION", 2)
    monkeypatch.setattr(migrate, "STEPS", {1: lambda h: h.save("rules", {"text": ["new"], "lines": {}})})
    new = Home(tmp_path / "new")
    vault.open_(new, tmp_path)
    assert new.load("rules")["text"] == ["new"]
    # The move is not unsaved work of the user, and a save brings it into the vault.
    vault.open_(new, tmp_path)
    vault.save(new, tmp_path)
    assert passcode.get(new)[0] == PASSCODE


# A computer without git, or with a git that does not work


@pytest.fixture
def web(project, monkeypatch):
    """GitHub without git: the list of the versions and the package of 1 version, from the fake project."""
    address, asked = "https://github.com/Example/Sidon.git", []

    def answer(url):
        asked.append(url)
        if url == "https://api.github.com/repos/example/sidon/git/matching-refs/tags/v":
            return json.dumps([{"ref": f"refs/tags/{t}"} for t in ("v0.1.0", "v0.2.0", "v1-old", "vault")]).encode()
        if url == "https://codeload.github.com/example/sidon/tar.gz/refs/tags/v0.2.0":
            return subprocess.run(["git", "archive", "--format=tar.gz", "--prefix=sidon-0.2.0/", "v0.2.0"], cwd=project, capture_output=True, check=True).stdout
        raise OSError(404)

    monkeypatch.setattr(update, "_web", answer)
    monkeypatch.setattr(update, "_git", lambda *a: subprocess.CompletedProcess(a, 127, "", "no git"))
    return address, asked


def test_an_update_without_git(mine, web):
    address, asked = web
    point_to(mine, address)
    before = files(mine, "my", "vault", "docs")
    done = update.run(root=mine)
    assert done["version"] == "v0.2.0" and "Second words" in done["notes"] and len(asked) == 2
    assert (mine / "README.md").read_text() == "The second text\n" and not (mine / "guide/old name.md").exists()
    assert os.access(mine / "sidon", os.X_OK) and files(mine, "my", "vault", "docs") == before


def test_without_git_and_without_a_connection(mine, web, monkeypatch):
    point_to(mine, web[0])
    monkeypatch.setattr(update, "_web", lambda url: (_ for _ in ()).throw(OSError("no network")))
    before = files(mine)
    with pytest.raises(SidonError, match="cannot reach"):
        update.run(root=mine)
    assert files(mine) == before
    monkeypatch.setattr(update, "versions", lambda address: ["v0.2.0"])
    with pytest.raises(SidonError, match="cannot get version"):
        update.run(root=mine)
    assert files(mine) == before


def test_a_package_writes_only_into_its_folder(tmp_path):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as box:
        for name, kind in (("s/good.txt", tarfile.REGTYPE), ("s/../../bad.txt", tarfile.REGTYPE), ("s//tmp/sidon-bad.txt", tarfile.REGTYPE), ("s/link", tarfile.SYMTYPE), ("s/a\\b", tarfile.REGTYPE), ("alone", tarfile.REGTYPE)):
            item = tarfile.TarInfo(name)
            item.type, item.size, item.linkname = kind, 1 if kind == tarfile.REGTYPE else 0, "/etc/passwd"
            box.addfile(item, io.BytesIO(b"x"))
    update._unpack(raw.getvalue(), tmp_path / "in" / "new")
    assert [p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if not p.is_dir()] == ["in/new/good.txt"]


@pytest.mark.parametrize("address, name", [
    ("https://github.com/Example/Sidon", "example/sidon"), ("https://github.com/example/sidon.git", "example/sidon"), ("git@github.com:example/sidon.git", "example/sidon"),
    ("https://" + "token" + "@github.com/example/my.sidon/", "example/my.sidon"), ("/srv/project", ""), ("https://example.org/a/b", ""),
])  # fmt: skip
def test_the_name_of_a_repository(address, name):
    assert update.repository(address) == name
