# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The 10-digit passcode and the setup code. Both stay outside the repository.

The passcode is what the user types on the lock screen. 10 digits alone are not enough for a page
that anybody can download, because a computer can try all of them. So the key of the page also
needs the setup code: 24 random characters that each device gets once."""

from __future__ import annotations

import getpass
import os
import platform
import re
import secrets
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

from .home import Home, SidonError, read_json, repo_root, write_json

DIGITS = 10
CODE_LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"
CODE_LENGTH = 24
ENV_PASSCODE, ENV_CODE = "SIDON_PASSCODE", "SIDON_SETUP_CODE"


def wrong_form(passcode: str) -> str | None:
    if not re.fullmatch(rf"[0-9]{{{DIGITS}}}", passcode):
        return f"The passcode must have exactly {DIGITS} digits and nothing else."
    return None


def plain(typed: str) -> str:
    return re.sub(r"[\s-]", "", typed)


def problem(passcode: str) -> str | None:
    if text := wrong_form(passcode):
        return text
    # The steps between the digits: 1234567890 has 1 kind of step, 1122334455 has 2, 1234554321 has 3.
    steps = {(int(b) - int(a)) % 10 for a, b in zip(passcode, passcode[1:], strict=False)}
    if len(steps) <= 3 or len(set(passcode)) < 4 or passcode[:5] == passcode[5:]:
        return "This passcode is too easy to guess. Use digits without a pattern."
    return None


def new_code() -> str:
    raw = "".join(secrets.choice(CODE_LETTERS) for _ in range(CODE_LENGTH))
    return "-".join(raw[i : i + 6] for i in range(0, CODE_LENGTH, 6))


def clean_code(code: str) -> str:
    out = re.sub(r"[^a-z0-9]", "", code.lower())
    if len(out) != CODE_LENGTH or set(out) - set(CODE_LETTERS):
        raise SidonError(f"The setup code must have {CODE_LENGTH} letters and digits.")
    return out


def secret_file(home: Home) -> Path:
    base = os.environ.get("SIDON_CONFIG") or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "sidon"
    return Path(base) / f"{home.settings.get('copy_id', 'none')}.json"


def from_environment(name: str) -> str:
    """People paste a value with quotes or spaces around it. Those are not a part of it."""
    return os.environ.get(name, "").strip(" \t\r\n\"'\u201c\u201d\u2018\u2019")


def in_environment() -> bool:
    return bool(from_environment(ENV_PASSCODE) or from_environment(ENV_CODE))


def _load(home: Home) -> tuple[str, str]:
    saved = read_json(secret_file(home), {})
    return (plain(from_environment(ENV_PASSCODE)) or saved.get("passcode", ""),
            from_environment(ENV_CODE) or saved.get("setup_code", ""))  # fmt: skip


def known_code(home: Home) -> str:
    """The setup code that this copy uses already, or an empty text."""
    return _load(home)[1]


def before(home: Home) -> tuple[str, str] | None:
    """The secret that this computer used before the last change. It helps after a stop in the middle."""
    saved = read_json(secret_file(home), {}).get("before")
    if not saved or not saved.get("setup_code") or in_environment():
        return None
    return saved["passcode"], clean_code(saved["setup_code"])


def state(home: Home) -> str:
    digits, code = _load(home)
    if not digits:
        return "There is no passcode yet."
    if text := problem(digits):
        return text
    if not code:
        return "There is no setup code yet."
    try:
        clean_code(code)
    except SidonError as exc:
        return str(exc)
    return "ready"


def ready(home: Home) -> bool:
    return state(home) == "ready"


def get(home: Home, to_open: bool = False) -> tuple[str, str]:
    """The passcode and the setup code. `to_open` accepts a weak passcode, so that nobody loses old data."""
    digits, code = _load(home)
    if not ready(home) and not (to_open and code and not wrong_form(digits)):
        raise SidonError(f"{state(home)} Run `sidon passcode` to see how to set it.")
    return digits, clean_code(code)


def check_place(home: Home) -> None:
    """Refuse a place where the passcode cannot be saved, or where nothing would use it."""
    if in_environment():
        raise SidonError("This session takes the passcode from its environment variables. Change it there, not here.")
    path = secret_file(home).resolve()
    if home.path in path.parents or repo_root() in path.parents:
        raise SidonError("The passcode must not be inside the Sidon folder or the data folder.")


def save(home: Home, digits: str, code: str = "") -> str:
    """Save the passcode on this computer, outside the repository. Returns the setup code.

    The file keeps the secret from before, until `forget_before`. So no old data gets lost."""
    if text := (wrong_form if code else problem)(digits):
        raise SidonError(text)
    check_place(home)
    path = secret_file(home)
    old = read_json(path, {})
    code = clean_code(code or old.get("setup_code", "") or new_code())
    code = "-".join(code[i : i + 6] for i in range(0, CODE_LENGTH, 6))
    value = {"passcode": digits, "setup_code": code}
    last = {k: old.get(k) for k in value}
    if keep := old.get("before") if last == value else last if old.get("passcode") else None:
        value["before"] = keep
    write_json(path, value)
    path.chmod(0o600)
    return code


def move(home: Home, secret: tuple[str, str], old_file: Path) -> None:
    """A new computer: the secret was saved before the data folder was there. Keep it for this folder."""
    if not in_environment() and secret_file(home) != old_file:
        save(home, *secret)
        old_file.unlink(missing_ok=True)


def forget_before(home: Home) -> None:
    path = secret_file(home)
    saved = read_json(path, {})
    if saved.pop("before", None):
        write_json(path, saved)
        path.chmod(0o600)


def ask(show: Callable[[str], str], restore: bool = False) -> tuple[str, str]:
    """Ask for the passcode outside the chat. With `restore`, also ask for the setup code."""
    first = plain(show(f"{'Type your' if restore else 'Create a'} {DIGITS}-digit passcode for Sidon"))
    if text := (wrong_form if restore else problem)(first):
        raise SidonError(text)
    if restore:
        return first, clean_code(show("Paste your setup code"))
    if plain(show("Type the passcode again")) != first:
        raise SidonError("The 2 passcodes are different. Start again.")
    return first, ""


def terminal(text: str) -> str:
    try:
        return getpass.getpass(f"{text}: ")
    except EOFError as exc:
        raise SidonError("Run this command by yourself in a terminal. Do not type the passcode in the chat.") from exc


def reveal(title: str, secret: str) -> bool:
    """Show a secret in a window of the computer and put it in the clipboard, so that it never passes
    through the chat. The secret goes in through a pipe, because every program can see the words of a command."""
    system = platform.system()
    if system == "Darwin":
        script = (f'set the clipboard to "{secret}"\ndisplay dialog "{title}" default answer "{secret}" '
                  'buttons {"Done"} default button "Done" with title "Sidon"')  # fmt: skip
        command, given = ["osascript", "-"], script
    elif system == "Windows":
        script = (f"$t = [Console]::In.ReadToEnd().Trim(); Set-Clipboard $t; Add-Type -AssemblyName System.Windows.Forms; "
                  f"[void][System.Windows.Forms.MessageBox]::Show('{title}' + [Environment]::NewLine + $t, 'Sidon')")  # fmt: skip
        command, given = ["powershell", "-NoProfile", "-Command", script], secret
    elif shutil.which("zenity"):
        command, given = ["zenity", "--text-info", f"--title={title}", "--width=640", "--height=160"], secret
    else:
        return False
    try:
        return subprocess.run(command, input=given, capture_output=True, text=True).returncode == 0
    except OSError:
        return False


def window(text: str) -> str:
    """Ask in a window of the computer, so that the answer never passes through the chat."""
    system = platform.system()
    if system == "Darwin":
        script = f'text returned of (display dialog "{text}" default answer "" with hidden answer with title "Sidon")'
        command = ["osascript", "-e", script]
    elif system == "Windows":
        script = (f"$c = Get-Credential -UserName 'Sidon' -Message '{text}'; "
                  "if ($c) { $c.GetNetworkCredential().Password }")  # fmt: skip
        command = ["powershell", "-NoProfile", "-Command", script]
    elif shutil.which("zenity"):
        command = ["zenity", "--password", f"--title={text}"]
    else:
        raise SidonError("Sidon cannot show a window here. In a cloud session, run `sidon passcode cloud`. "
                         "On your own computer, run `sidon passcode set` in a terminal.")
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode:
        raise SidonError("The window was closed without a passcode.")
    return done.stdout.strip()
