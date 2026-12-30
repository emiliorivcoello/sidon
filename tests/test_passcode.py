# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
import json
import os
import re
import shutil
import subprocess

import pytest
from conftest import CODE, PASSCODE

from sidon import cli, passcode, vault
from sidon.home import Home, SidonError

NEW = "3141592654"


@pytest.fixture(autouse=True)
def root(tmp_path, monkeypatch):
    """A copy of Sidon in a temporary folder. The commands use it in place of the real one."""
    folder = tmp_path / "copy"
    (folder / "src").mkdir(parents=True)
    for module in (cli, vault, passcode):
        monkeypatch.setattr(module, "repo_root", lambda: folder)
    monkeypatch.setenv("SIDON_HOME", str(folder / "my"))
    return folder


@pytest.fixture
def mine(root):
    home = Home()
    home.create()
    (home.inbox / "a.csv").write_text("Demo Noodle Bar")
    return home


@pytest.fixture
def types(monkeypatch):
    """The answers that the user types in the window, one after the other."""

    def answers(*given):
        left = list(given)
        monkeypatch.setattr(passcode, "window", lambda text: left.pop(0))

    return answers


def run(capsys, *args):
    code = cli.main(["passcode", *args])
    shown = capsys.readouterr()
    return code, shown.out + shown.err


@pytest.mark.parametrize("digits", ["", "123456789", "12345678901", "27182818a0", "٢٧١٨٢٨١٨٣٠", "2718281830\n", "2718 28183"])
def test_exactly_10_digits(digits):
    assert "exactly 10 digits" in passcode.problem(digits)


@pytest.mark.parametrize("digits", ["1111111111", "1234567890", "0987654321", "1357913579", "1212121212", "1122334455", "1234554321",
                                    "2718227182", "1234567891", "1112223331"])  # fmt: skip
def test_weak_passcodes_are_refused(digits):
    assert "too easy" in passcode.problem(digits)


def test_a_good_passcode_and_a_new_code():
    assert passcode.problem(PASSCODE) is None and passcode.problem(NEW) is None
    codes = {passcode.new_code() for _ in range(50)}
    assert len(codes) == 50 and all(len(passcode.clean_code(c)) == 24 for c in codes)


@pytest.mark.parametrize("code", ["short", "x" * 25, "0" * 24, "x" * 23 + "!"])
def test_a_wrong_code_is_not_in_the_error(code):
    with pytest.raises(SidonError) as error:
        passcode.clean_code(code)
    assert code not in str(error.value)


def test_the_file_is_outside_the_repo_and_private(mine, monkeypatch, root):
    passcode.save(mine, PASSCODE, "FAKE fake-fake  FAKEfakefake ")
    path = passcode.secret_file(mine)
    assert root not in path.parents and (os.name == "nt" or path.stat().st_mode & 0o777 == 0o600)  # On Windows, the home folder is private.
    assert passcode.get(mine) == (PASSCODE, CODE)
    for inside in (root / "x", mine.path / "x"):
        monkeypatch.setenv("SIDON_CONFIG", str(inside))
        with pytest.raises(SidonError, match="must not be inside"):
            passcode.save(mine, PASSCODE)
        assert not inside.exists()


@pytest.mark.parametrize("wrap", ["{}", '"{}"', "'{}'", "  {} ", "\u201c{}\u201d", '" {} "'])
def test_environment_variables_win(mine, monkeypatch, wrap):
    passcode.save(mine, NEW, "test" * 6)
    monkeypatch.setenv("SIDON_PASSCODE", wrap.format(PASSCODE))
    monkeypatch.setenv("SIDON_SETUP_CODE", wrap.format("FAKEFA-KEfake-fakefa-kefake"))
    assert passcode.state(mine) == "ready" and passcode.get(mine) == (PASSCODE, CODE)


def test_an_empty_variable_does_not_count(mine, monkeypatch):
    passcode.save(mine, NEW, CODE)
    monkeypatch.setenv("SIDON_PASSCODE", " ")
    assert passcode.get(mine) == (NEW, CODE)


def test_the_window_does_not_change_a_cloud_session(mine, secret, types, capsys):
    types(NEW, NEW)
    code, text = run(capsys, "window")
    assert code == 2 and "environment variables" in text
    assert not passcode.secret_file(mine).exists()


def test_window(mine, types, capsys, root):
    types(f"{PASSCODE[:3]} {PASSCODE[3:]}", PASSCODE)
    code, text = run(capsys, "window")
    assert code == 0 and PASSCODE not in text
    # No window can show the setup code here, and this is not a terminal. So the chat gets no secret.
    assert passcode.get(mine)[1] not in text.replace("-", "") and "sidon passcode code` by yourself in a terminal" in text
    assert not [p for p in root.rglob("*") if p.is_file() and PASSCODE.encode() in p.read_bytes()]


@pytest.mark.parametrize("typed", [("2718281831", PASSCODE), ("1234567890", "1234567890"), ("12", "12")])
def test_a_wrong_answer_is_not_in_the_error(mine, types, capsys, typed):
    types(*typed)
    code, text = run(capsys, "window")
    assert code == 2 and not any(t in text for t in typed) and not passcode.secret_file(mine).exists()


def test_a_new_passcode_changes_the_saved_copy(mine, types, capsys):
    passcode.save(mine, PASSCODE, CODE)
    vault.save(mine)
    types(NEW, NEW)
    code, text = run(capsys, "window")
    assert code == 0 and NEW not in text and PASSCODE not in text
    assert passcode.get(mine) == (NEW, CODE)
    vault.opens((NEW, CODE))
    with pytest.raises(SidonError):
        vault.opens((PASSCODE, CODE))
    assert "before" not in json.loads(passcode.secret_file(mine).read_text())
    assert vault.save(mine)


def test_a_stop_between_the_2_writes_loses_nothing(mine, types, capsys, monkeypatch):
    passcode.save(mine, PASSCODE, CODE)
    vault.save(mine)
    types(NEW, NEW)
    with monkeypatch.context() as patch:
        patch.setattr(vault, "change_secret", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            cli.main(["passcode", "window"])
    # The file has the new passcode, and the saved copy still has the old one.
    vault.opens((PASSCODE, CODE))
    assert vault.save(mine)
    vault.opens((NEW, CODE))


def test_a_second_change_after_a_stop(mine, types, capsys):
    passcode.save(mine, PASSCODE, CODE)
    vault.save(mine)
    passcode.save(mine, NEW)
    passcode.save(mine, NEW)
    assert passcode.before(mine) == (PASSCODE, CODE)
    types("1618033988", "1618033988")
    assert run(capsys, "window")[0] == 0
    vault.opens(("1618033988", CODE))


def test_the_window_does_not_replace_a_passcode_that_no_longer_fits(mine, types, capsys):
    passcode.save(mine, PASSCODE, CODE)
    vault.save(mine)
    vault.change_secret(mine, (PASSCODE, CODE), (NEW, CODE))  # On another computer.
    types("1618033988", "1618033988")
    code, text = run(capsys, "window")
    assert code == 2 and "--restore" in text
    assert passcode.get(mine) == (PASSCODE, CODE)
    types(NEW, CODE)
    assert run(capsys, "window", "--restore")[0] == 0
    assert vault.save(mine)


def test_a_new_computer(mine, types, capsys, monkeypatch, tmp_path):
    passcode.save(mine, PASSCODE, CODE)
    vault.save(mine)
    copy_id = mine.settings["copy_id"]
    monkeypatch.setenv("SIDON_CONFIG", str(tmp_path / "new-computer"))
    shutil.rmtree(mine.path)
    # Every way that would make a second, different secret is closed.
    types(NEW, NEW)
    code, text = run(capsys, "window")
    assert code == 2 and "--restore" in text
    code, text = run(capsys, "cloud")
    assert code == 2 and "that you have" in text
    assert run(capsys)[0] == 0
    assert not mine.exists
    # A wrong code is not saved.
    types(PASSCODE, "test" * 6)
    assert run(capsys, "window", "--restore")[0] == 2
    assert not list((tmp_path / "new-computer").glob("*"))
    types(PASSCODE, " Fakefa-Kefake FAKEFA-kefake\n")
    code, text = run(capsys, "window", "--restore")
    assert code == 0 and "sidon open" in text
    assert cli.main(["open"]) == 0
    assert (mine.inbox / "a.csv").read_text() == "Demo Noodle Bar"
    assert [p.name for p in (tmp_path / "new-computer").iterdir()] == [f"{copy_id}.json"]
    assert vault.save(mine)


def test_cloud_never_prints_a_code_in_use(mine, capsys, monkeypatch):
    code, text = run(capsys, "cloud")
    assert code == 0 and "SIDON_PASSCODE=your-10-digits" in text
    passcode.save(mine, PASSCODE, CODE)
    code, text = run(capsys, "cloud")
    assert code == 0 and "sidon passcode code" in text
    assert CODE not in text.replace("-", "") and PASSCODE not in text
    monkeypatch.setenv("SIDON_SETUP_CODE", CODE)
    code, text = run(capsys, "cloud")
    assert code == 0 and "Leave it there" in text and CODE not in text.replace("-", "")


def test_change_in_the_cloud(mine, secret, capsys, monkeypatch):
    vault.save(mine)
    monkeypatch.setenv("SIDON_PASSCODE", NEW)
    code, text = run(capsys, "change")
    assert code == 2 and "SIDON_OLD_PASSCODE" in text
    monkeypatch.setenv("SIDON_OLD_PASSCODE", "1618033988")
    assert run(capsys, "change")[0] == 2
    vault.opens((PASSCODE, CODE))
    monkeypatch.setenv("SIDON_OLD_PASSCODE", f'"{PASSCODE}"')
    for _ in range(2):  # The second time, there is nothing left to do.
        code, text = run(capsys, "change")
        assert code == 0 and NEW not in text and PASSCODE not in text
    vault.opens((NEW, CODE))


def test_change_of_both_secrets_in_the_cloud(mine, secret, capsys, monkeypatch):
    vault.save(mine)
    for name, value in (("SIDON_PASSCODE", NEW), ("SIDON_SETUP_CODE", "test" * 6), ("SIDON_OLD_PASSCODE", PASSCODE), ("SIDON_OLD_SETUP_CODE", CODE)):
        monkeypatch.setenv(name, value)
    assert run(capsys, "change")[0] == 0
    vault.opens((NEW, "test" * 6))


def test_change_without_a_saved_copy(mine, secret, capsys):
    code, text = run(capsys, "change")
    assert code == 2 and "no saved copy" in text


@pytest.fixture
def shown(monkeypatch):
    """What the windows of the computer show."""
    out = []
    monkeypatch.setattr(passcode, "reveal", lambda title, secret: out.append(secret) or True)
    return out


def test_the_link_is_in_a_window_and_not_in_the_chat(mine, shown, capsys):
    passcode.save(mine, PASSCODE, CODE)
    code, text = run(capsys, "link", "https://example.org/page/#x")
    assert code == 0 and shown == [f"https://example.org/page/#code={CODE}"] and CODE not in text and "clipboard" in text
    assert run(capsys, "link", "http://example.org")[0] == 2


def test_a_cloud_session_gives_the_steps_and_not_the_link(mine, secret, shown, capsys):
    code, text = run(capsys, "link", "https://example.org/page/")
    assert code == 0 and not shown and CODE not in text and "Open https://example.org/page/" in text and "Paste your setup code" in text
    assert CODE not in run(capsys, "code")[1]


def test_the_setup_code_in_a_window(mine, types, shown, capsys):
    types(PASSCODE, PASSCODE)
    code, text = run(capsys, "window")
    known = passcode.get(mine)[1]
    assert code == 0 and [passcode.clean_code(s) for s in shown] == [known] and known not in text.replace("-", "")
    assert run(capsys, "code")[0] == 0 and [passcode.clean_code(s) for s in shown] == [known] * 2


def test_a_terminal_of_the_user_shows_the_code(mine, types, capsys, monkeypatch):
    passcode.save(mine, PASSCODE, CODE)
    monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: True, raising=False)
    assert CODE in run(capsys, "code")[1].replace("-", "")


def test_restore_shows_no_secret(mine, types, shown, capsys):
    passcode.save(mine, PASSCODE, CODE)
    vault.save(mine)
    types(PASSCODE, CODE)
    code, text = run(capsys, "window", "--restore")
    assert code == 0 and not shown and CODE not in text.replace("-", "") and PASSCODE not in text


def test_a_new_setup_code(mine, types, shown, capsys):
    passcode.save(mine, PASSCODE, CODE)
    vault.save(mine)
    types(NEW, NEW)
    assert run(capsys, "window", "--new-code")[0] == 0
    digits, code = passcode.get(mine)
    assert digits == NEW and code != CODE and [passcode.clean_code(s) for s in shown] == [code]
    vault.opens((NEW, code))
    for old in ((PASSCODE, CODE), (NEW, CODE), (PASSCODE, code)):
        with pytest.raises(SidonError):
            vault.opens(old)
    assert vault.save(mine)
    assert run(capsys, "status", "--new-code")[0] == 2


def test_a_new_setup_code_for_the_cloud(mine, secret, capsys):
    vault.save(mine)
    assert CODE not in run(capsys, "cloud")[1].replace("-", "")
    code, text = run(capsys, "cloud", "--new-code")
    new = re.search(r"SIDON_SETUP_CODE=(\S+)", text)[1]
    assert code == 0 and passcode.clean_code(new) != CODE


@pytest.mark.parametrize("system", ["Darwin", "Windows", "Linux"])
def test_no_secret_in_the_words_of_a_command(monkeypatch, system):
    seen = []
    monkeypatch.undo()
    monkeypatch.setattr(passcode.platform, "system", lambda: system)
    monkeypatch.setattr(passcode.shutil, "which", lambda name: "/usr/bin/zenity")
    monkeypatch.setattr(passcode.subprocess, "run", lambda command, **k: seen.append((command, k["input"])) or subprocess.CompletedProcess(command, 0))
    assert passcode.reveal("Your setup code", CODE)
    [(command, given)] = seen
    assert CODE in given and not any(CODE in word for word in command)


def test_an_old_weak_passcode_still_opens_the_data(mine, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(passcode, "problem", lambda text: None)
        passcode.save(mine, "1122334455", CODE)
        vault.save(mine)
    assert vault.open_(mine)[0]
    with pytest.raises(SidonError, match="too easy"):
        vault.save(mine)


def test_the_window_shows_no_passcode_after_a_failure(monkeypatch):
    failed = subprocess.CompletedProcess([], 1, stdout=PASSCODE, stderr=PASSCODE)
    monkeypatch.setattr(passcode.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(passcode.subprocess, "run", lambda *a, **k: failed)
    with pytest.raises(SidonError) as error:
        passcode.window("Create a passcode")
    assert PASSCODE not in str(error.value)


def test_no_window_and_no_terminal(monkeypatch):
    monkeypatch.setattr(passcode.platform, "system", lambda: "Linux")
    monkeypatch.setattr(passcode.shutil, "which", lambda name: None)
    with pytest.raises(SidonError, match="passcode cloud"):
        passcode.window("text")
    monkeypatch.setattr(passcode.getpass, "getpass", lambda text: (_ for _ in ()).throw(EOFError))
    with pytest.raises(SidonError, match="terminal"):
        passcode.terminal("text")
