# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Stop private files before they get into git. This file uses only the Python standard library,
so the check also works before Sidon is installed. It must run on Python 3.9, which a Mac brings along.

    python3 src/sidon/guard.py --staged     what the next commit contains (the git hook)
    python3 src/sidon/guard.py --all        every file in git (the automatic check on GitHub)
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

DATA_TYPES = {".pdf", ".csv", ".tsv", ".xls", ".xlsx", ".xlsm", ".xlsb", ".ods", ".numbers", ".ofx", ".qfx", ".qif", ".qbo",
              ".doc", ".docx", ".odt", ".pages", ".rtf", ".eml", ".msg", ".mbox", ".zip", ".7z", ".rar", ".gz", ".tar", ".tgz",
              ".db", ".sqlite", ".sqlite3", ".key", ".pem", ".p12", ".pfx", ".kdbx", ".passcode"}  # fmt: skip
PICTURES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".heif", ".avif", ".bmp", ".tif", ".tiff", ".mov", ".mp4"}
#: The first bytes of a PDF, a ZIP or Office file, an old Office file and pictures: a wrong file name does not help.
STARTS = (b"%PDF", b"PK\x03\x04", b"\xd0\xcf\x11\xe0", b"\x89PNG", b"\xff\xd8\xff", b"GIF8")
#: The list of the files that belong to Sidon. Only those may be a picture or a PDF. They hold fake data.
LIST = "core-files.json"
DEMO_MARK = b"Demo, fake data"
VAULT_MAGIC = b"SIDON-VAULT-1\n"
VAULT_NAMES = re.compile(r"vault/(key|index|files/[0-9a-f]{40})\.sidon")
PLAIN_MARK = b"sidon-plain-" + b"dashboard"
LOCKED_MARK = b'content="sidon-locked-page"'
PUBLISHED = {"docs/index.html", "docs/sw.js", "docs/manifest.json", "docs/robots.txt", "docs/.nojekyll",
             "docs/icon-180.png", "docs/icon-192.png", "docs/icon-512.png"}  # fmt: skip
#: The first digits and the length of the numbers on payment cards.
NUMBER = re.compile(rb"(?<![\d.])(?<!\d[,-])(?:\d{13,19}|\d{4}([ -])\d{4}\1\d{4}\1\d{4}|\d{4}([ -])\d{6}\2\d{4,5})(?!\d|[.,-]\d)")
CARD = re.compile(r"3[47]\d{13}|3[0689]\d{12}|(?:35|4\d|5[0-8]|6\d|2[2-7])\d{14}")
#: Git keeps a symbolic link and a link to another repository with these modes.
LINKS = {"120000": "it is a link to another file", "160000": "it is a link to another repository"}


def check(path: str, data: bytes, secret: tuple[str, ...] = (), own: dict[str, str] | None = None, in_use: bool = False) -> str | None:
    """The reason why this file must not be in git, or None.

    `own` has the files of Sidon and their fingerprints. `in_use` is true in a copy that a person uses:
    there, only the files of Sidon, the sealed copy and the locked page may be in git."""
    own = own or {}
    name, low = Path(path).name, path.lower()
    suffix = Path(low).suffix
    if re.match(r"my(-[^/]*)?/", low):
        return "it is in your data folder"
    if name.lower().startswith(".env") or low.endswith(".env") or "passcode.json" in low:
        return "it can hold a password"
    if low.startswith("vault/"):
        if VAULT_NAMES.fullmatch(path) and data.startswith(VAULT_MAGIC) and _random(data[len(VAULT_MAGIC) :]):
            return None
        return "only sealed files may be in the vault folder"
    if low.startswith("docs/"):
        if path not in PUBLISHED:
            return "the docs folder is published, and this file is not part of the locked page"
        if name == "index.html" and (LOCKED_MARK not in data or not _sealed(data)):
            return "the published page is not locked"
        return _private_text(data, secret)
    if path not in own:
        if suffix in DATA_TYPES:
            return "it looks like a statement or a data file"
        if suffix in PICTURES:
            return "a picture can show private data"
        if data.startswith(STARTS):
            return "it looks like a statement or a picture with another name"
    if PLAIN_MARK in data and not (path in own and DEMO_MARK in data):
        return "it is a readable dashboard"
    if in_use and path != LIST:
        if path not in own:
            return "it is not a part of Sidon. Your own files belong in the my folder"
        if own[path] != fingerprint(data):
            return "it is a file of Sidon that changed. Your own changes belong in the my folder"
    return _private_text(data, secret)


def fingerprint(data: bytes) -> str:
    # Git on Windows can change the line ends, which is not a change by the user.
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()[:24]


def own_files() -> dict[str, str]:
    return json.loads(Path(LIST).read_text(encoding="utf-8"))["files"] if Path(LIST).exists() else {}


def in_use() -> bool:
    """True in a copy that holds the data of a person. SIDON_DEVELOP=1 is for work on Sidon itself."""
    return not os.environ.get("SIDON_DEVELOP") and (Path("my/settings.json").exists() or Path("vault/key.sidon").exists())


def _random(data: bytes) -> bool:
    """Sealed data looks random: about half of the bytes are above 127. Text has almost none."""
    high = len(data.translate(None, bytes(range(128))))
    return len(data) >= 28 and abs(high - len(data) / 2) < 3 * len(data) ** 0.5


def _sealed(data: bytes) -> bool:
    """The page must hold sealed data only. The rest is the lock screen, which is short."""
    found = re.search(rb'<script id="sealed"[^>]*>([A-Za-z0-9+/=]+)</script>', data)
    if not found or len(found[1]) <= 1000 or len(data) - len(found[1]) > 40_000 or PLAIN_MARK in data:
        return False
    try:
        return _random(base64.b64decode(found[1], validate=True))
    except ValueError:
        return False


def _private_text(data: bytes, secret: tuple[str, ...]) -> str | None:
    low = data.lower()
    if any(form.encode() in low for s in secret for form in _forms(s)):
        return "it contains your passcode or your setup code"
    if b"\0" in data[:8000]:
        return None
    for found in NUMBER.finditer(data):
        digits = re.sub(rb"\D", b"", found[0]).decode()
        if CARD.fullmatch(digits) and _luhn(digits) and len(set(digits)) > 3:
            return "it contains a card number"
    return None


def _luhn(digits: str) -> bool:
    total = 0
    for n, d in enumerate(reversed(digits)):
        value = int(d) * (2 if n % 2 else 1)
        total += value - 9 if value > 9 else value
    return total % 10 == 0


def _git(*args: str, given: bytes | None = None) -> bytes:
    return subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE, input=given).stdout


def secrets() -> tuple[str, ...]:
    """The passcode of this computer, so that the check can look for it."""
    found = [os.environ.get("SIDON_PASSCODE", ""), os.environ.get("SIDON_SETUP_CODE", "")]
    base = os.environ.get("SIDON_CONFIG") or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "sidon"
    for path in Path(base).glob("*.json"):
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            found += [str(v[k]) for v in (saved, saved.get("before") or {}) for k in ("passcode", "setup_code") if k in v]
        except (OSError, ValueError, AttributeError, TypeError):
            continue
    return tuple(found)


def _forms(secret: str) -> set[str]:
    """The setup code with and without the lines between its 4 parts."""
    short = re.sub(r"[^a-z0-9]", "", secret.lower())
    return {short, "-".join(short[i : i + 6] for i in range(0, len(short), 6))} if len(short) >= 10 else set()


def _read(rows: list[tuple[str, str, str]]) -> list[tuple[str, str, bytes]]:
    """Read the files as git has them, not as they are on the disk. Each row is (path, mode, object)."""
    real = [oid for _, mode, oid in rows if mode != "160000"]
    raw = _git("cat-file", "--batch", given="".join(f"{oid}\n" for oid in real).encode()) if real else b""
    blobs, at = {}, 0
    for oid in real:
        start = raw.index(b"\n", at) + 1
        at = start + int(raw[at:start].split()[2])
        blobs[oid] = raw[start:at]
        at += 1
    return [(path, mode, blobs.get(oid, b"")) for path, mode, oid in rows]


def staged() -> list[tuple[str, str, bytes]]:
    parts = _git("diff", "--cached", "--raw", "--no-renames", "--no-abbrev", "--no-ext-diff", "--ignore-submodules=none", "--diff-filter=ACMT", "-z")
    fields = [os.fsdecode(p) for p in parts.split(b"\0")]
    return _read([(path, head.split()[1], head.split()[3]) for head, path in zip(fields[::2], fields[1::2])])  # noqa: B905


def tracked() -> list[tuple[str, str, bytes]]:
    rows = [os.fsdecode(p).partition("\t") for p in _git("ls-files", "--stage", "--full-name", "-z").split(b"\0") if p]
    return _read([(path, head.split()[0], head.split()[1]) for head, _, path in rows])


def problems(files: list[tuple[str, str, bytes]]) -> list[str]:
    known, own, used = secrets(), own_files(), in_use()
    return [f"{path}: {why}" for path, mode, data in files if (why := LINKS.get(mode) or check(path, data, known, own, used))]


def main(args: list[str]) -> int:
    try:
        os.chdir(os.fsdecode(_git("rev-parse", "--show-toplevel")).strip("\r\n"))
        found = problems(tracked() if "--all" in args else staged())
    except (OSError, ValueError, LookupError, TypeError, subprocess.CalledProcessError) as exc:
        print(f"Sidon cannot check these files, so nothing was saved to git: {exc!r}", file=sys.stderr)
        return 1
    if not found:
        return 0
    print("Sidon stopped this because these files can hold private data:", file=sys.stderr)
    print("\n".join(f"  - {f}" for f in found), file=sys.stderr)
    print("Nothing was saved to git. Ask your assistant to take these files out of the commit.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
