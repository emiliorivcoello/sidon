#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Get a version of Sidon ready. The work on Sidon needs this file. A user of Sidon does not.

    python tools/release.py                    write core-files.json: the list of all files of Sidon
    python tools/release.py --check            is the list up to date, and do the versions agree?
    python tools/release.py --check --tag v1.2.3    the same, and the tag is ready to become public
    python tools/release.py --notes            print the notes of this version from CHANGELOG.md

Add new files with `git add` first, because the list has the files that git knows. The version is in
src/sidon/__init__.py. The top version in CHANGELOG.md must be the same."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sidon import guard, update  # noqa: E402

VERSION = re.compile(r"\d+\.\d+\.\d+")
#: The address in the project before the owner puts in the real one.
PLACEHOLDER = "OWNER" + "/sidon"


def sections(text: str) -> dict[str, str]:
    """Each version in the change log with its text. Work for the next version is under `## Next`."""
    parts = re.split(r"(?m)^## +(.+?) *$", text)
    return dict(zip(parts[1::2], (p.strip() for p in parts[2::2]), strict=True))


def notes(root: Path) -> str:
    return sections((root / "CHANGELOG.md").read_text(encoding="utf-8"))[code_version(root)]


def code_version(root: Path) -> str:
    return re.search(r'__version__ = "([^"]+)"', (root / "src/sidon/__init__.py").read_text(encoding="utf-8"))[1]


def make(root: Path, address: str) -> dict:
    # The version comes from the file, because an installed older copy can answer the import.
    return update.make_list(root, address) | {"version": code_version(root)}


def saved_list(root: Path) -> dict:
    path = root / guard.LIST
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def write(root: Path, address: str) -> list[str]:
    """Write the list. Returns what a person must look at."""
    old, new = saved_list(root).get("files", {}), make(root, address)
    text = json.dumps(new, indent=1, ensure_ascii=False) + "\n"
    (root / guard.LIST).write_text(text, encoding="utf-8", newline="\n")
    say = [f"Look at {n}: it must show fake data only." for n in new["files"]
           if new["files"][n] != old.get(n) and Path(n).suffix.lower() in guard.PICTURES | guard.DATA_TYPES]  # fmt: skip
    loose = subprocess.run(["git", "ls-files", "-z", "--others", "--exclude-standard"], cwd=root, check=True, capture_output=True)
    return say + [f"{n} is not on the list. Use `git add` first, then start this again."
                  for n in loose.stdout.decode().split("\0") if n and n != guard.LIST]  # fmt: skip


def problems(root: Path, tag: str | None = None) -> list[str]:
    out, version = [], code_version(root)
    log = sections((root / "CHANGELOG.md").read_text(encoding="utf-8"))
    numbered = [v for v in log if VERSION.fullmatch(v)]
    if odd := [v for v in log if v not in numbered and v != "Next"]:
        out.append(f"CHANGELOG.md has a heading that is not a version: {odd[0]}")
    if not numbered or numbered[0] != version:
        out.append(f"src/sidon/__init__.py has version {version}, and the top version in CHANGELOG.md is {numbered[0] if numbered else 'missing'}")
    if numbered != sorted(numbered, key=update.number, reverse=True):
        out.append("The versions in CHANGELOG.md are not in order. The newest is first")
    out += [f"Version {v} in CHANGELOG.md has no line that starts with **Numbers:**"
            for v in numbered if not re.search(r"(?m)^\*\*Numbers:\*\* +\S", log[v])]  # fmt: skip

    old = saved_list(root)
    if not old:
        return [*out, f"{guard.LIST} is missing. Run `python tools/release.py --address ADDRESS`"]
    new = make(root, old["source"])
    if old != new:
        names = sorted(n for n in old["files"].keys() | new["files"].keys() if old["files"].get(n) != new["files"].get(n))
        why = f"changed: {', '.join(names[:8])}{' and more' if len(names) > 8 else ''}" if names else "the version is different"
        out.append(f"{guard.LIST} is old ({why}). Run `python tools/release.py`")

    if tag is not None:
        if tag != f"v{version}":
            out.append(f"The tag is {tag}, but the version is {version}. The tag must be v{version}")
        if "Next" in log:
            out.append("CHANGELOG.md still has the heading Next. Move its text into the new version")
        if used := [n for n in new["files"] if PLACEHOLDER.encode() in (root / n).read_bytes()]:
            out.append(f"{used[0]} still has {PLACEHOLDER} in place of the real address")
        if PLACEHOLDER in old["source"]:
            out.append(f"{guard.LIST} still has {PLACEHOLDER} in place of the real address")
    return out


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    p = argparse.ArgumentParser(description="Get a version of Sidon ready.")
    p.add_argument("--address", help="the address that `sidon update` uses. Without it, the address in the list stays.")
    p.add_argument("--check", action="store_true", help="change nothing. Exit code 1 means that something is not ready.")
    p.add_argument("--tag", help="with --check: the tag of the release, for example v1.2.3")
    p.add_argument("--notes", action="store_true", help="print the notes of this version")
    args = p.parse_args(argv)
    if args.tag and not args.check:
        p.error("--tag needs --check")
    if args.notes:
        print(notes(root))
        return 0
    if args.check:
        found = problems(root, args.tag)
        print("\n".join(f"- {f}." for f in found) or f"Version {code_version(root)} is ready.")
        return 1 if found else 0
    address = args.address or saved_list(root).get("source")
    if not address:
        p.error("there is no list yet, so give the address: --address https://github.com/" + PLACEHOLDER)
    todo = write(root, address)
    print("\n".join([f"Wrote {guard.LIST} for version {code_version(root)}.", *todo]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
