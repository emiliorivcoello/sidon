# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Get a newer version of Sidon. Only Sidon's own files change.

`core-files.json` lists every file of Sidon with its fingerprint. The update replaces exactly the
files on that list. The user's data (`my/`), the saved copy (`vault/`) and the published page
(`docs/`) are not on the list, and the update refuses a list that names them.

The update checks everything before it changes the first file, and it replaces the list last. So a
stop in the middle leaves the old list, and the next `sidon update` does the rest."""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

from . import __version__, guard
from .home import SidonError, read_json, repo_root

LIST = guard.LIST
PRIVATE = ("my", "vault", "docs", ".git", ".venv")
#: Without these files, there is no next update. A list that misses one is damaged.
NEEDED = {"sidon", "sidon.cmd", "pyproject.toml", "hooks/pre-commit", *(f"src/sidon/{n}.py" for n in ("__init__", "__main__", "cli", "guard", "home", "update"))}


def fingerprint(path: Path) -> str:
    return guard.fingerprint(path.read_bytes())


def read_list(root: Path) -> dict[str, Any]:
    """The list of files, if it is complete and names only files of Sidon."""
    try:
        found = json.loads((root / LIST).read_text(encoding="utf-8"))
        files = found["files"]
        number(found["version"])
        good = isinstance(found["source"], str) and all(isinstance(mark, str) for mark in files.values())
    except (OSError, ValueError, LookupError, TypeError, AttributeError) as exc:
        raise SidonError(f"The list of the files of Sidon ({LIST}) is missing or damaged. Nothing changed.") from exc
    if bad := [n for n in files if private(n)]:
        raise SidonError(f"The list of the files of Sidon names a file that is not a part of Sidon ({bad[0]}). Nothing changed.")
    if not good or NEEDED - files.keys():
        raise SidonError(f"The list of the files of Sidon ({LIST}) is not complete. Nothing changed.")
    return found


def private(name: str) -> bool:
    """True if an update must not touch this path: the user's folders, or any path in an unusual form."""
    parts = name.split("/")
    odd = not re.fullmatch(r"[A-Za-z0-9._ /-]+", name) or any(p in ("", ".", "..") or p[-1] in ". " or p[0] == " " for p in parts)
    return odd or parts[0].lower() in PRIVATE or parts[0].lower().startswith("my-") or name == LIST


def make_list(root: Path, address: str) -> dict[str, Any]:
    """For a release: the list of all files that belong to Sidon."""
    names = subprocess.run(["git", "ls-files", "-z"], cwd=root, check=True, capture_output=True).stdout.decode().split("\0")
    files = {n: fingerprint(root / n) for n in sorted(names)
             if n and n != LIST and n.split("/")[0] not in PRIVATE and (root / n).exists()}  # fmt: skip
    if bad := [n for n in files if private(n)]:
        raise SidonError(f"An update refuses this file name: {bad[0]}. Use only plain letters, digits and . _ - in the names of the files of Sidon.")
    return {"source": address, "version": __version__, "files": files}


def repository(address: str) -> str:
    """OWNER/NAME of a GitHub address in any of its forms, or an empty text."""
    found = re.search(r"github\.com[/:]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", address)
    return f"{found[1]}/{found[2]}".lower() if found else ""


def _web(address: str) -> bytes:
    """Read from GitHub without git. Many computers have no git."""
    request = urllib.request.Request(address, headers={"User-Agent": "sidon-update"})
    if not address.startswith("https://"):
        raise OSError("Sidon reads only from https addresses.")
    with urllib.request.urlopen(request, timeout=60) as answer:  # nosec B310
        return answer.read()


def _unpack(raw: bytes, folder: Path) -> None:
    """Take only plain files out of the package, and only into the folder."""
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as box:
        for item in box:
            parts = item.name.split("/")[1:]  # The first part is the name and the version.
            if not item.isfile() or not parts or any(p in ("", ".", "..") or "\\" in p or ":" in p for p in parts):
                continue
            target = folder.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(box.extractfile(item).read())  # type: ignore[union-attr]
            target.chmod(0o755 if item.mode & 0o100 else 0o644)


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    """Git without questions: a wrong address must not wait for a password."""
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                              timeout=300, env=os.environ | {"GIT_TERMINAL_PROMPT": "0"})  # fmt: skip
    except FileNotFoundError:
        return subprocess.CompletedProcess(args, 127, "", "There is no git on this computer.")
    except subprocess.TimeoutExpired as exc:
        raise SidonError("The network is too slow. Nothing changed. Try again later.") from exc


def versions(address: str) -> list[str]:
    done = _git("ls-remote", "--tags", "--refs", "--", address)
    if done.returncode and (name := repository(address)):
        try:
            rows = json.loads(_web(f"https://api.github.com/repos/{name}/git/matching-refs/tags/v"))
            return _versions("\n".join(str(r["ref"]) for r in rows))
        except (OSError, ValueError, LookupError, TypeError):
            pass  # The message below is right for this case too.
    if done.returncode:
        raise SidonError(f"Sidon cannot reach {address}. Nothing changed. Check the internet connection. "
                         "In a cloud session, check the network access of the environment too.")  # fmt: skip
    return _versions(done.stdout)


def _versions(text: str) -> list[str]:
    return sorted(re.findall(r"refs/tags/(v\d+\.\d+\.\d+)$", text, re.M), key=number)


def number(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in version.lstrip("v").split("."))


def fetch(address: str, version: str, folder: Path) -> Path:
    done = _git("clone", "--quiet", "--depth", "1", "--branch", version, "--", address, str(folder / "new"))
    if done.returncode and (name := repository(address)):
        shutil.rmtree(folder / "new", ignore_errors=True)
        try:
            _unpack(_web(f"https://codeload.github.com/{name}/tar.gz/refs/tags/{version}"), folder / "new")
            return folder / "new"
        except (OSError, tarfile.TarError):
            pass
    if done.returncode:
        raise SidonError(f"Sidon cannot get version {version}. Nothing changed. Git says: {done.stderr.strip()}")
    return folder / "new"


def _data_version(text: str) -> int:
    found = re.search(r"(?m)^DATA_VERSION = (\d+)$", text)
    return int(found[1]) if found else 1


def install(new: Path, root: Path) -> dict[str, list[str]]:
    """Replace the files of Sidon in `root` with the files in `new`."""
    new = new.resolve()
    old_list, new_list = read_list(root), read_list(new)
    for name, mark in new_list["files"].items():
        # A link could bring in a file from another place, so the path must be the real one.
        if not (new / name).is_file() or (new / name).resolve() != new / name or fingerprint(new / name) != mark:
            raise SidonError(f"The new version is damaged ({name}). Nothing changed.")
    settings = read_json(root / "my" / "settings.json", {})
    if settings.get("data_version", 1) > _data_version((new / "src/sidon/__init__.py").read_text(encoding="utf-8")):
        raise SidonError(f"Version {new_list['version']} is too old for your data. Nothing changed.")
    out: dict[str, list[str]] = {"changed": [], "removed": [], "your_edits": []}
    for name in sorted(old_list["files"].keys() | new_list["files"].keys()):
        path, mark = root / name, new_list["files"].get(name)
        have = fingerprint(path) if path.is_file() else None
        if have and have not in (mark, old_list["files"].get(name)):
            # The user changed this file, or had an own file with this name. Keep a copy.
            _keep(path, root / "my" / "before-update", old_list["version"], name)
            out["your_edits"].append(name)
        if mark is None:
            path.unlink(missing_ok=True)
            out["removed"] += [name] if have else []
        elif have != mark:
            _replace(new / name, path)
            out["changed"].append(name)
        else:
            shutil.copymode(new / name, path)
    # Python can take an old compiled file for the new one if both have the same size and time.
    for cache in list((root / "src").rglob("__pycache__")):
        shutil.rmtree(cache, ignore_errors=True)
    _replace(new / LIST, root / LIST)
    return out


def _keep(path: Path, kept: Path, version: str, name: str) -> None:
    number, target = 1, kept / version / name
    while target.exists() and target.read_bytes() != path.read_bytes():
        number += 1
        target = kept / f"{version}-{number}" / name
    _replace(path, target)


def _replace(source: Path, target: Path) -> None:
    """Copy the full file or nothing. A half-written file of Sidon would stop the next update too."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".tmp-{target.name}")
    try:
        shutil.copy2(source, temp)
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def notes(text: str, after: str) -> str:
    """The part of the change log that is newer than the version of the user."""
    parts = [(re.match(r"## \[?v?(\d+\.\d+\.\d+)", part), part) for part in re.split(r"(?m)^(?=## )", text)]
    return "".join(part for found, part in parts if found and number(found[1]) > number(after)).strip()


def run(version: str | None = None, root: Path | None = None) -> dict[str, Any]:
    root = root or repo_root()
    have = read_list(root)
    # The list tells the version, not the code: after a stop in the middle, the code can be newer.
    before, address = have["version"], have["source"]
    found = versions(address)
    if not found:
        raise SidonError("There is no published version yet.")
    target = f"v{version.lstrip('v')}" if version else found[-1]
    if target not in found:
        raise SidonError(f"There is no version {target}. Versions: {', '.join(found)}.")
    if number(target) <= number(before) and version is None:
        return {"version": before, "new": False}
    with tempfile.TemporaryDirectory() as temp:
        new = fetch(address, target, Path(temp))
        if number(read_list(new)["version"]) != number(target):
            raise SidonError(f"The new version is damaged ({LIST} is from another version). Nothing changed.")
        done = install(new, root)
    log = root / "CHANGELOG.md"
    return {"version": target, "before": before, "new": True, "notes": notes(log.read_text(encoding="utf-8"), before) if log.exists() else "", **done}
