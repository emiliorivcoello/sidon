# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
import json
import os
import re
import shutil

import pytest
from conftest import CODE, PASSCODE

from sidon import cli, crypt, decisions, vault
from sidon.home import DATA_VERSION, Home, SidonError

NAME, TEXT = "statement 2031-06 Example Harbor Bank.pdf", b"%PDF Demo Noodle Bar 41.50 2031-06-14"


class Stop(BaseException):
    """The machine stops here."""


@pytest.fixture(autouse=True)
def cheap(monkeypatch, secret):
    monkeypatch.setattr(crypt, "ITERATIONS", 10)
    monkeypatch.setattr(crypt.derive, "__defaults__", (10,))


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / "copy"
    folder.mkdir()
    return folder


@pytest.fixture
def mine(home):
    (home.inbox / NAME).write_bytes(TEXT)
    (home.files / "bank").mkdir()
    (home.files / "bank" / "b \u00e9\u4e2d.bin").write_bytes(bytes(range(256)) * 50)
    (home.data / "empty.json").write_bytes(b"")
    return home


def content(home):
    return {p.relative_to(home.path).as_posix(): p.read_bytes() for p in home.path.rglob("*") if p.is_file() and not p.name.startswith((vault.MARKER, ".tmp-"))}


def sealed(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def marks(home, root):
    """The name of the sealed file for each file of the user."""
    return vault._index(root, vault.check(home, root))["files"]


def other(tmp_path, name="other"):
    """A new cloud session or a new computer: only the repo and the secrets."""
    return Home(tmp_path / name)


def test_round_trip(mine, root, tmp_path):
    count = vault.save(mine, root)
    new = other(tmp_path)
    assert vault.open_(new, root) == (count, None)
    assert content(new) == content(mine)
    assert not (tmp_path / "config").exists()  # A cloud session writes no secret to the disk.


def test_the_decisions_of_the_user_come_back(mine, root, tmp_path):
    decisions.add(mine, "Count the gym as Health", "A rule for Demo Gym")
    before = decisions.read(mine)
    vault.save(mine, root)
    vault.open_(new := other(tmp_path), root)
    assert "Demo Gym" in before and decisions.read(new) == before


def test_the_vault_shows_nothing(mine, root):
    mine.save("money", {"income": [{"name": "Sample pay", "amount": 512345}], "bills": []})
    vault.save(mine, root)
    names = " ".join(sealed(root))
    assert re.fullmatch(r"(vault/(key|index|files/[0-9a-f]{40})\.sidon ?)+", names)
    everything = b"".join(sealed(root).values())
    for word in (b"Harbor", b"Noodle", b"41.50", b"2031", b"512345", b"settings", b"currency", b".pdf", PASSCODE.encode(), CODE.encode()):
        assert word not in everything
        # The name of a file is a random number with the signs 0-9 and a-f. So it can have "2031" in it by chance.
        assert re.fullmatch(rb"[0-9a-f]+", word) or word.decode() not in names


def test_a_save_without_changes_writes_nothing(mine, root):
    vault.save(mine, root)
    before = {p: (p.stat().st_mtime_ns, p.stat().st_ino) for p in root.rglob("*")}
    vault.save(mine, root)
    assert {p: (p.stat().st_mtime_ns, p.stat().st_ino) for p in root.rglob("*")} == before


def test_a_save_adds_only_what_changed(mine, root):
    vault.save(mine, root)
    before = sealed(root)
    (mine.inbox / NAME).unlink()
    (mine.inbox / "new.csv").write_text("x")
    vault.save(mine, root)
    after = sealed(root)
    assert len(before.keys() - after.keys()) == len(after.keys() - before.keys()) == 1
    assert [n for n in before.keys() & after.keys() if before[n] != after[n]] == ["vault/index.sidon"]


@pytest.mark.parametrize("name", ["SIDON_PASSCODE", "SIDON_SETUP_CODE"])
def test_wrong_secret(mine, root, tmp_path, monkeypatch, name):
    vault.save(mine, root)
    monkeypatch.setenv(name, "3141592654" if name == "SIDON_PASSCODE" else "test" * 6)
    before = content(mine), sealed(root)
    for action in (lambda: vault.save(mine, root), lambda: vault.open_(mine, root), lambda: vault.open_(other(tmp_path), root)):
        with pytest.raises(SidonError, match="does not open the saved data") as error:
            action()
        assert PASSCODE not in str(error.value) and "3141592654" not in str(error.value)
    assert (content(mine), sealed(root)) == before


@pytest.mark.parametrize("name", ["key.sidon", "index.sidon", "files"])
@pytest.mark.parametrize("damage", [lambda raw: raw[:-5], lambda raw: raw[:-1] + bytes([raw[-1] ^ 1]), lambda raw: b"", lambda raw: raw[:14], None])
def test_a_damaged_or_missing_file(mine, root, tmp_path, name, damage):
    vault.save(mine, root)
    path = root / "vault" / name
    if name == "files":
        path = path / f"{marks(mine, root)[f'inbox/{NAME}']}.sidon"
    if damage:
        path.write_bytes(damage(path.read_bytes()))
    else:
        path.unlink()
    new = other(tmp_path)
    new.create()
    before = content(new)
    with pytest.raises(SidonError):
        vault.open_(new, root)
    assert content(new) == before
    if name == "files":
        # The computer that has the data repairs the copy with the next save.
        vault.save(mine, root)
        vault.open_(new, root)
        assert content(new) == content(mine)
    elif name == "index.sidon":
        with pytest.raises(SidonError, match="index.sidon"):
            vault.save(mine, root)


def test_a_second_session_with_newer_data(mine, root, tmp_path):
    vault.save(mine, root)
    second = other(tmp_path)
    vault.open_(second, root)
    (second.inbox / "second.csv").write_text("second")
    vault.save(second, root)
    (mine.inbox / "first.csv").write_text("first")
    before, copy = content(mine), sealed(root)
    with pytest.raises(SidonError, match="newer data"):
        vault.save(mine, root)
    with pytest.raises(SidonError, match="first.csv"):
        vault.open_(mine, root)
    assert (content(mine), sealed(root)) == (before, copy)
    _, aside = vault.open_(mine, root, keep_both=True)
    assert aside.name.startswith("my-before-") and content(Home(aside)) == before
    assert content(mine) == content(second)
    vault.save(mine, root)


def test_open_takes_newer_data_when_nothing_is_unsaved(mine, root, tmp_path):
    vault.save(mine, root)
    second = other(tmp_path)
    vault.open_(second, root)
    (second.inbox / NAME).unlink()
    (second.files / "bank" / "b \u00e9\u4e2d.bin").write_bytes(b"changed")
    vault.save(second, root)
    assert vault.open_(mine, root)[1] is None
    assert content(mine) == content(second)


def test_open_brings_a_deleted_file_back(mine, root):
    vault.save(mine, root)
    before = content(mine)
    shutil.rmtree(mine.files)
    vault.open_(mine, root)
    assert content(mine) == before


def test_a_file_in_a_blank_folder_is_not_lost(mine, root, tmp_path):
    vault.save(mine, root)
    new = other(tmp_path)
    new.create()
    (new.path / "statement.csv").write_text("in the wrong place")
    with pytest.raises(SidonError, match="statement.csv"):
        vault.open_(new, root)
    assert (new.path / "statement.csv").exists()


def test_files_of_the_computer_do_not_count(mine, root):
    vault.save(mine, root)
    copy = sealed(root)
    for name in (".DS_Store", "Thumbs.db", ".tmp-half"):
        (mine.inbox / name).write_bytes(b"x")
    vault.save(mine, root)
    assert sealed(root) == copy
    vault.open_(mine, root)
    assert (mine.inbox / ".DS_Store").exists()


def stops(monkeypatch, action, after):
    """Run the action, and stop the machine before write or delete number `after`. True if it stopped."""
    left = [after]

    def count(real):
        def wrapped(*args, **kwargs):
            if left[0] == 0:
                raise Stop
            left[0] -= 1
            return real(*args, **kwargs)

        return wrapped

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", count(os.replace))
        patch.setattr(type(vault.folder()), "unlink", count(type(vault.folder()).unlink))
        try:
            action()
        except Stop:
            return True
    return False


def test_a_stop_in_the_middle_of_a_save(mine, root, tmp_path, monkeypatch):
    vault.save(mine, root)
    old, start = content(mine), tmp_path / "start"
    (mine.inbox / NAME).unlink()
    (mine.inbox / "new.csv").write_text("new")
    new = content(mine)
    shutil.copytree(root, start)
    marker = (mine.path / vault.MARKER).read_bytes()
    seen = set()
    for step in range(50):
        shutil.rmtree(root)
        shutil.copytree(start, root)
        (mine.path / vault.MARKER).write_bytes(marker)
        stopped = stops(monkeypatch, lambda: vault.save(mine, root), step)
        session = other(tmp_path, f"after-{step}")
        vault.open_(session, root)
        assert content(session) in (old, new)
        seen.add("new" if content(session) == new else "old")
        # The work is not lost, and the next save finishes the job, also after more work.
        (mine.inbox / "more.csv").write_text("more")
        vault.save(mine, root)
        last = other(tmp_path, f"last-{step}")
        vault.open_(last, root)
        assert content(last) == content(mine)
        assert not [n for n in sealed(root) if ".tmp" in n]
        (mine.inbox / "more.csv").unlink()
        if not stopped:
            break
    assert not stopped and step > 3 and seen == {"old", "new"}


def test_a_stop_in_the_middle_of_the_first_save(mine, root, tmp_path, monkeypatch):
    for step in range(50):
        shutil.rmtree(root)
        root.mkdir()
        (mine.path / vault.MARKER).unlink(missing_ok=True)
        stopped = stops(monkeypatch, lambda: vault.save(mine, root), step)
        vault.save(mine, root)
        session = other(tmp_path, f"after-{step}")
        vault.open_(session, root)
        assert content(session) == content(mine)
        assert len(sealed(root)) == len(set(marks(mine, root).values())) + 2
        if not stopped:
            break
    assert not stopped and step > 3


@pytest.mark.parametrize("start", ["none", "blank", "older"])
def test_a_stop_in_the_middle_of_open(mine, root, tmp_path, monkeypatch, start):
    vault.save(mine, root)
    older = other(tmp_path, "older")
    vault.open_(older, root)
    (mine.inbox / NAME).unlink()
    (mine.inbox / "new.csv").write_text("new")
    mine.save("rules", {"text": [], "lines": {"a": "Other"}})
    vault.save(mine, root)
    for step in range(60):
        session = other(tmp_path, f"session-{step}")
        if start == "older":
            shutil.copytree(older.path, session.path)
        elif start == "blank":
            session.create()
        stopped = stops(monkeypatch, lambda session=session: vault.open_(session, root), step)
        if stopped and (session.path / vault.MARKER).exists() and vault._marker(session).get("opening"):
            with pytest.raises(SidonError, match="did not finish"):
                vault.save(session, root)
        vault.open_(session, root)
        assert content(session) == content(mine)
        if not stopped:
            break
    assert not stopped and step > 2


@pytest.mark.parametrize("name", ["../outside.txt", "/tmp/sidon-outside.txt", "inbox/../../outside.txt", ""])
def test_an_index_cannot_write_outside(mine, root, tmp_path, name):
    vault.save(mine, root)
    key = vault.check(mine, root)
    index = vault._index(root, key)
    mark = crypt.tag(key, name.encode(), b"bad")
    vault._put(root / "vault" / "files" / f"{mark}.sidon", vault.MAGIC + crypt.seal(key, b"bad", name.encode()))
    index["files"][name] = mark
    vault._put(root / "vault" / "index.sidon", vault.MAGIC + crypt.seal(key, json.dumps(index).encode(), b"index"))
    new = other(tmp_path)
    with pytest.raises(SidonError, match="wrong file name"):
        vault.open_(new, root)
    assert not new.path.exists() and not (tmp_path / "outside.txt").exists()


def test_two_sealed_files_cannot_change_places(mine, root, tmp_path):
    vault.save(mine, root)
    a, b = sorted((root / "vault" / "files").iterdir())[:2]
    one, two = a.read_bytes(), b.read_bytes()
    a.write_bytes(two)
    b.write_bytes(one)
    with pytest.raises(SidonError, match="damaged"):
        vault.open_(other(tmp_path), root)


def test_data_from_a_newer_version(mine, root, tmp_path):
    mine.save("settings", mine.settings | {"data_version": DATA_VERSION + 1})
    vault.save(mine, root)
    new = other(tmp_path)
    with pytest.raises(SidonError, match="newer version"):
        vault.open_(new, root)
    assert content(new) == content(mine)


NEW = ("3141592654", "test" * 6)


def use(monkeypatch, secret):
    monkeypatch.setenv("SIDON_PASSCODE", secret[0])
    monkeypatch.setenv("SIDON_SETUP_CODE", secret[1])


def test_the_old_passcode_and_the_old_key_open_nothing_new(mine, root, tmp_path, monkeypatch):
    vault.save(mine, root)
    old_key, old_file = vault.check(mine, root), (root / "vault" / "key.sidon").read_bytes()
    before = sealed(root)
    vault.change_secret(mine, (PASSCODE, CODE), NEW, root)
    assert not {n: d for n, d in sealed(root).items() if before.get(n) == d}
    with pytest.raises(SidonError, match="does not open"):
        vault.opens((PASSCODE, CODE), root)
    # Somebody has the old passcode and the old files from the history of the repository.
    for path in (root / "vault" / "files").iterdir():
        with pytest.raises(crypt.WrongSecret):
            crypt.unseal(old_key, path.read_bytes()[len(vault.MAGIC):], f"inbox/{NAME}".encode())
    (root / "vault" / "key.sidon").write_bytes(old_file)
    with pytest.raises(SidonError):
        vault.open_(other(tmp_path), root)


def test_a_new_passcode_makes_no_work_unsaved(mine, root, monkeypatch):
    vault.save(mine, root)
    assert not vault.unsaved(mine, root)
    vault.change_secret(mine, (PASSCODE, CODE), NEW, root)
    use(monkeypatch, NEW)
    assert not vault.unsaved(mine, root) and vault.open_(mine, root)[1] is None
    (mine.inbox / "new.csv").write_text("new")
    assert vault.unsaved(mine, root)
    vault.save(mine, root)
    assert not vault.unsaved(mine, root)


def test_a_stop_in_the_middle_of_a_new_passcode(mine, root, tmp_path, monkeypatch):
    vault.save(mine, root)
    start, before, worked = tmp_path / "start", content(mine), set()
    shutil.copytree(root, start)
    for step in range(80):
        shutil.rmtree(root)
        shutil.copytree(start, root)
        use(monkeypatch, (PASSCODE, CODE))
        stopped = stops(monkeypatch, lambda: vault.change_secret(mine, (PASSCODE, CODE), NEW, root), step)
        # Exactly one of the 2 secrets opens the copy, and it opens all of it.
        good = []
        for secret in ((PASSCODE, CODE), NEW):
            use(monkeypatch, secret)
            session = other(tmp_path, f"{step}-{secret[0]}")
            try:
                vault.open_(session, root)
            except SidonError:
                continue
            assert content(session) == before
            good.append(secret[0])
        assert len(good) == 1
        worked.add(good[0])
        if good[0] == PASSCODE:
            use(monkeypatch, (PASSCODE, CODE))
            vault.change_secret(mine, (PASSCODE, CODE), NEW, root)
        use(monkeypatch, NEW)
        vault.save(mine, root)
        assert not [n for n in sealed(root) if ".tmp" in n] and len(sealed(root)) == len(set(marks(mine, root).values())) + 2
        if not stopped:
            break
    assert not stopped and worked == {PASSCODE, NEW[0]}


def test_a_new_passcode_keeps_a_damaged_file_out(mine, root, monkeypatch, tmp_path):
    vault.save(mine, root)
    path = root / "vault" / "files" / f"{marks(mine, root)[f'inbox/{NAME}']}.sidon"
    path.write_bytes(path.read_bytes()[:-1])
    # The same file is still on this computer, so nothing is lost.
    vault.change_secret(mine, (PASSCODE, CODE), NEW, root)
    use(monkeypatch, NEW)
    session = other(tmp_path)
    vault.open_(session, root)
    assert content(session) == content(mine)


def test_the_commands(mine, root, monkeypatch, capsys):
    monkeypatch.setattr(vault, "repo_root", lambda: root)
    monkeypatch.setattr(cli, "repo_root", lambda: root)
    assert cli.main(["open"]) == 2
    assert "no saved data" in capsys.readouterr().err
    assert cli.main(["save"]) == 0
    (mine.inbox / "late.csv").write_text("late")
    assert cli.main(["open"]) == 2
    assert cli.main(["open", "--keep-both"]) == 0
    aside = next(mine.path.parent.glob("my-before-*"))
    assert str(aside) in capsys.readouterr().out and (aside / "inbox" / "late.csv").exists()
    shutil.rmtree(mine.path)
    assert cli.main(["status"]) == 0
    assert '"next": "sidon open"' in capsys.readouterr().out
    assert cli.main(["save"]) == 2
    assert cli.main(["open"]) == 0
    assert (mine.inbox / NAME).read_bytes() == TEXT
