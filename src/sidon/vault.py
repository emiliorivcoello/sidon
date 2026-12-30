# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The saved copy of the user's folder, encrypted, inside the user's own private repository.

A cloud session is temporary. Without this copy, all data is lost when the session ends. The
repository only gets sealed files: no names, no amounts, no dates. Each file is sealed once, so
a new save adds only what changed.

A stop in the middle of a save must leave a copy that opens. So a save writes the new sealed files
first, then the index that names them, and deletes the old files last.

`key.sidon` holds the key of the data, sealed with the passcode and the setup code. A new passcode
gets a new key of the data too. Otherwise the old `key.sidon` in the history of the repository and
the old passcode would open everything that is saved later."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import tempfile
from contextlib import suppress
from pathlib import Path

from . import crypt, migrate, passcode
from .home import BLANK, Home, SidonError, read_json, repo_root, write_json

MAGIC = b"SIDON-VAULT-1\n"
MARKER = ".vault.json"
#: Files that are not the user's data: our own marker, half-written files, and files that a computer adds by itself.
SKIP = (MARKER, ".tmp-", ".DS_Store", "Thumbs.db", "desktop.ini")
#: Files that Sidon makes by itself in a blank folder.
MADE = {"settings.json", "workbook.xlsx", "dashboard.html", *(f"{name}.json" for name in BLANK)}


def folder(root: Path | None = None) -> Path:
    return (root or repo_root()) / "vault"


def exists(root: Path | None = None) -> bool:
    return (folder(root) / "key.sidon").exists()


def _put(path: Path, data: bytes) -> None:
    """Write the full file or nothing."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def _read(path: Path) -> bytes:
    what = f"The saved copy is not complete ({path.name})"
    if not path.is_file():
        raise SidonError(f"{what}: this file is missing. Nothing changed. Bring the vault folder back from the history of your repository.")
    raw = path.read_bytes()
    if not raw.startswith(MAGIC):
        raise SidonError(f"{what}: this is not a sealed file. Nothing changed. Bring the vault folder back from the history of your repository.")
    return raw[len(MAGIC) :]


def _unseal(key: bytes, path: Path, label: bytes) -> bytes:
    try:
        return crypt.unseal(key, _read(path), label)
    except crypt.WrongSecret as exc:
        raise SidonError(f"The saved copy is damaged ({path.name}). Nothing changed. Bring the vault folder back from the history of your repository.") from exc


def _keys(root: Path, digits: str, code: str) -> list[bytes]:
    """The key of the data. In the middle of a change of the passcode there are 2, the new one first."""
    raw = _read(folder(root) / "key.sidon")
    try:
        both = crypt.unseal(crypt.derive(digits, code, raw[:16]), raw[16:], b"key")
    except crypt.WrongSecret as exc:
        raise SidonError(
            "The passcode or the setup code does not open the saved data. If you changed them on another computer, run "
            "`sidon passcode window --restore` here. If you changed them in the cloud environment, run `sidon passcode change`."
        ) from exc
    return [both[i : i + 32] for i in range(0, len(both), 32)]


def _in_use(root: Path, keys: list[bytes]) -> bytes:
    """The key that opens the index now."""
    for key in keys[:-1]:
        with suppress(SidonError):
            _index(root, key)
            return key
    return keys[-1]


def _set_key(root: Path, key: bytes, digits: str, code: str) -> None:
    salt = os.urandom(16)
    _put(folder(root) / "key.sidon", MAGIC + salt + crypt.seal(crypt.derive(digits, code, salt), key, b"key"))


def check(home: Home, root: Path | None = None) -> bytes:
    """The key of the saved copy. It is an error if the passcode of this computer does not open it."""
    root = root or repo_root()
    now, before = passcode.get(home, to_open=True), passcode.before(home)
    try:
        keys = _keys(root, *now)
    except SidonError:
        keys = []
        if before:
            with suppress(SidonError):
                keys = _keys(root, *before)
        if not keys:
            raise
    else:
        if len(keys) == 1:
            return keys[0]
    # The last change of the passcode stopped in the middle. Finish it.
    return _new_key(home, root, _in_use(root, keys), now)


def _new_key(home: Home, root: Path, old: bytes, secret: tuple[str, str]) -> bytes:
    """Seal the saved copy again with a new key, which only `secret` opens.

    A stop at any point leaves a copy that opens completely, with the old secret or with the new one."""
    index, key = _index(root, old), os.urandom(32)
    names = {}
    for name, mark in index["files"].items():
        data = _content(home, root, old, name, mark)
        names[name] = crypt.tag(key, name.encode(), data)
        _put(folder(root) / "files" / f"{names[name]}.sidon", MAGIC + crypt.seal(key, data, name.encode()))
    # From this write on, only the new secret opens the copy. The index still needs the old key for a moment.
    _set_key(root, key + old, *secret)
    _put_index(root, key, index["revision"], names)
    _set_key(root, key, *secret)
    _tidy(root, names)
    return key


def _content(home: Home, root: Path, key: bytes, name: str, mark: str) -> bytes:
    """One file of the saved copy. If the sealed file is damaged, the same file in the user's folder replaces it."""
    try:
        return _unseal(key, folder(root) / "files" / f"{mark}.sidon", name.encode())
    except SidonError:
        path = home.path / name
        if path.is_file() and crypt.tag(key, name.encode(), data := path.read_bytes()) == mark:
            return data
        raise


def _index(root: Path, key: bytes) -> dict:
    return json.loads(_unseal(key, folder(root) / "index.sidon", b"index"))


def _put_index(root: Path, key: bytes, revision: str, names: dict[str, str]) -> None:
    _put(folder(root) / "index.sidon", MAGIC + crypt.seal(key, json.dumps({"revision": revision, "files": names}).encode(), b"index"))


def _tidy(root: Path, names: dict[str, str]) -> None:
    """Delete the sealed files that the index does not name, and half-written files."""
    used = {f"{mark}.sidon" for mark in names.values()}
    for path in (folder(root) / "files").glob("*"):
        if path.name not in used:
            path.unlink()
    for path in folder(root).glob(".tmp-*"):
        path.unlink()


def _files(home: Home) -> dict[str, Path]:
    return {
        p.relative_to(home.path).as_posix(): p for p in sorted(home.path.rglob("*"))
        if p.is_file() and not p.name.startswith(SKIP) and "__pycache__" not in p.parts
    }  # fmt: skip


def _tags(home: Home, key: bytes) -> dict[str, str]:
    return {n: crypt.tag(key, n.encode(), p.read_bytes()) for n, p in _files(home).items()}


def _print(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:40]


def _prints(home: Home) -> dict[str, str]:
    """The state of the user's folder. It does not depend on the key, so it stays true after a new passcode."""
    return {n: _print(p.read_bytes()) for n, p in _files(home).items()}


def unsaved(home: Home, root: Path | None = None) -> bool:
    """True if the user's folder has work that the vault folder does not have. It needs no passcode."""
    marker = _marker(home)
    return not exists(root) or bool(marker.get("opening")) or marker.get("files") != _prints(home)


def _marker(home: Home) -> dict:
    return read_json(home.path / MARKER, {})


def _mark(home: Home, **values: object) -> None:
    write_json(home.path / MARKER, values)


def save(home: Home, root: Path | None = None) -> int:
    """Seal the user's folder into `vault/`. Returns the number of files."""
    root = root or repo_root()
    place, marker, old = folder(root), _marker(home), None
    if marker.get("opening"):
        raise SidonError("The last `sidon open` did not finish. Run it again before you save.")
    secret, first = passcode.get(home), not exists(root)
    key = os.urandom(32) if first else check(home, root)
    names = _tags(home, key)
    if not first:
        old = _index(root, key)
        # "next" is the revision of a save that stopped before its last step.
        if old["revision"] not in (marker.get("revision"), marker.get("next")) and old["files"] != names:
            raise SidonError(
                "The saved copy changed since this session opened it. Another session saved newer data. "
                "Run `sidon open --keep-both` and compare the two before you save."
            )
    prints = {}
    for name, path in _files(home).items():
        target, data = place / "files" / f"{names[name]}.sidon", path.read_bytes()
        prints[name] = _print(data)
        if crypt.tag(key, name.encode(), data) != names[name]:
            raise SidonError(f"{name} changed during the save. Run `sidon save` again.")
        if not _holds(target, key, name, data):
            _put(target, MAGIC + crypt.seal(key, data, name.encode()))
    revision = old["revision"] if old and old["files"] == names else secrets.token_hex(8)
    if not old or old["revision"] != revision:
        _mark(home, **(marker | {"next": revision}))
        _put_index(root, key, revision, names)
    if first:
        # The key comes last: a first save that stops before this point counts as no save.
        _set_key(root, key, *secret)
    _tidy(root, names)
    _mark(home, revision=revision, files=prints)
    return len(names)


def _holds(path: Path, key: bytes, name: str, data: bytes) -> bool:
    """True if the sealed file is there and opens. A damaged one is written again."""
    try:
        return path.exists() and _unseal(key, path, name.encode()) == data
    except SidonError:
        return False


def open_(home: Home, root: Path | None = None, keep_both: bool = False) -> tuple[int, Path | None]:
    """Bring the saved copy back into the user's folder. Unsaved work is never overwritten.

    Returns the number of files, and the folder with the unsaved work if `keep_both` made one."""
    root = root or repo_root()
    if not exists(root):
        raise SidonError("This copy of Sidon has no saved data yet.")
    secret, secret_file = passcode.get(home, to_open=True), passcode.secret_file(home)
    key = check(home, root)
    index = _index(root, key)
    saved, now, marker, aside = index["files"], _tags(home, key), _marker(home), None
    if now != saved:
        known, prints = marker.get("files", {}), _prints(home)
        mine = [n for n, t in now.items() if t != saved.get(n) and prints[n] != known.get(n)]
        if mine and not (home.blank and MADE.issuperset(now)):
            if not keep_both:
                raise SidonError(f"This session has work that is not saved ({', '.join(mine[:3])}). Run `sidon save`, or `sidon open --keep-both`.")
            aside = home.path.with_name(f"{home.path.name}-before-{secrets.token_hex(3)}")
            shutil.copytree(home.path, aside)
        # First open every sealed file, so that a damaged copy changes nothing.
        incoming = {}
        for name, sealed in saved.items():
            target = (home.path / name).resolve()
            if home.path not in target.parents:
                raise SidonError("The saved copy holds a wrong file name. Nothing changed.")
            if now.get(name) != sealed:
                incoming[target] = _unseal(key, folder(root) / "files" / f"{sealed}.sidon", name.encode())
        # From here on, every file is an old one that we know or a new one. So a stop in the middle can be repeated.
        home.path.mkdir(parents=True, exist_ok=True)
        _mark(home, opening=True, files=prints)
        for target, data in incoming.items():
            _put(target, data)
        # On a Mac and on Windows, 2 spellings can be the same file. Do not delete a file that is in use.
        inuse = {(s.st_dev, s.st_ino) for s in ((home.path / n).stat() for n in saved)}
        for name, path in _files(home).items():
            if name not in saved and (path.stat().st_dev, path.stat().st_ino) not in inuse:
                path.unlink()
    home.create()
    _mark(home, revision=index["revision"], files=_prints(home))
    migrate.run(home)
    _mark(home, revision=index["revision"], files=_prints(home))
    passcode.move(home, secret, secret_file)
    return len(saved), aside


def change_secret(home: Home, old: tuple[str, str], new: tuple[str, str], root: Path | None = None) -> None:
    """After this, only `new` opens the saved copy. `check` finishes the change after a stop in the middle."""
    root = root or repo_root()
    if exists(root):
        _new_key(home, root, _in_use(root, _keys(root, *old)), new)


def opens(secret: tuple[str, str], root: Path | None = None) -> None:
    """Raise an error if this passcode and setup code do not open the saved copy."""
    root = root or repo_root()
    if exists(root):
        _keys(root, *secret)
