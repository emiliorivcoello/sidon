#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Look for personal data before it becomes public. This file uses only the Python standard library.

    python3 tools/scan_private.py                    every file that git has or can take
    python3 tools/scan_private.py --words FILE       also look for your own words: names, places, banks
    python3 tools/scan_private.py --text FILE        also look in this text, such as the text of a pull request
    python3 tools/scan_private.py --history          also every commit: contents, message, author
    python3 tools/scan_private.py --history A..B --contents-only    only the contents of these commits

FILE has one word or phrase in each line and must be outside the repository. The report masks what
it finds, because the report of a public repository is public. Exit code 1 means a finding.
`tools/private_words.py` makes a word list from the data of a user."""

from __future__ import annotations

import argparse
import importlib.util
import io
import ipaddress
import json
import os
import re
import struct
import subprocess
import sys
import unicodedata
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

#: False positives: (path, kind, value, reason). The first three are regular expressions.
#: Keep this list small. Change the text in the file first, if you can.
ALLOW = [
    (r".*", "IP address", r"1\.1\.1\.1|8\.8\.8\.8", "public servers that everybody knows"),
    (r".*", "e-mail address", r"git@(github|gitlab)\.com", "the same address for every user"),
]

#: Sealed data and fingerprints. They hold no readable text, but can look like a number by chance.
CODED = re.compile(r'(?<![A-Za-z0-9+/=])[A-Za-z0-9+/=]{1000,}|"[0-9a-f]{24}"|(?<=@)[0-9a-f]{40}\b')
FILE_ENDS = {"png", "jpg", "jpeg", "gif", "webp", "svg", "js", "css", "json", "py", "html", "md", "txt", "yml"}
NO_NAMES = {"name", "user", "you", "yourname", "your-name", "username", "me", "runner", "shared", "public"}
NO_AUTHORS = {"", "sidon", "the sidon contributors", "anonymous", "unknown", "unspecified"}
PICTURES = {".jpg", ".jpeg", ".gif", ".webp", ".heic", ".tif", ".tiff", ".ico"}

PRIVATE_LINKS = "|".join([
    r"drive\.google\.com/\w", r"docs\.google\.com/\w", r"(?:mail|calendar|keep|contacts)\.google\.com/\w",
    r"photos\.(?:google\.com|app\.goo\.gl)/\w", r"meet\.google\.com/\w{3}-", r"gemini\.google\.com/(?:app|share)/\w",
    # The page claude.ai/code/projects is the same for everybody. A link with an ID belongs to one person.
    r"claude\.ai/(?:chat|share|project|artifact|public)/\w", r"claude\.ai/code/(?:session|artifact/|project/|share/)",
    r"claude\.ai/\S*[0-9a-f]{8}-[0-9a-f]{4}-", r"(?:chatgpt|chat\.openai)\.com/(?:c|g|share|codex/tasks)/\w",
    r"dropbox\.com/(?:s|sh|scl|home|preview)/\w", r"1drv\.ms/\w", r"onedrive\.live\.com/\S", r"[\w-]+\.sharepoint\.com/\w",
    r"icloud\.com/\w+/?#?\w", r"outlook\.(?:live|office|office365)\.com/\w", r"box\.com/(?:s|file|folder)/\w",
    r"notion\.(?:so|site)/\w", r"slack\.com/archives/\w", r"discord(?:\.gg|\.com/channels|\.com/invite)/\w",
    r"(?:wa|t)\.me/\+?\w", r"trello\.com/[bc]/\w", r"airtable\.com/\w", r"figma\.com/(?:file|design|board)/\w",
    r"zoom\.us/j/\d", r"[\w-]+\.atlassian\.net/\w",
])  # fmt: skip

KEYS = "|".join([
    r"sk-[\w-]{20,}", r"gh[opusr]_\w{30,}", r"github_pat_\w{30,}", r"glpat-[\w-]{20,}", r"(?:AKIA|ASIA)[0-9A-Z]{16}\b",
    r"AIza[\w-]{35}", r"ya29\.[\w-]{20,}", r"xox[abeoprs]-[\w-]{10,}", r"[rs]k_live_\w{16,}", r"npm_\w{36}", r"pypi-[\w-]{50,}",
    r"eyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,}", r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY",
    r"[a-z]+://[^/\s:@${}<>]+:[^/\s:@${}<>]{6,}@[\w.-]+",
])  # fmt: skip


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def _luhn(digits: str) -> bool:
    total = 0
    for n, d in enumerate(reversed(digits)):
        value = int(d) * (2 if n % 2 else 1)
        total += value - 9 if value > 9 else value
    return total % 10 == 0


def _email(found: re.Match) -> bool:
    user, domain = found[0].lower().rsplit("@", 1)
    parts = domain.split(".")
    example = parts[-1] in {"example", "test", "invalid", "localhost"} or (parts[-2] == "example" and parts[-1] in {"com", "org", "net"})
    return not (example or parts[-1] in FILE_ENDS or re.match(r"no-?reply\b", user) or domain.endswith("noreply.github.com"))


def _us_phone(found: re.Match) -> bool:
    digits = _digits(found[0])[-10:]
    # 555-0100 to 555-0199 are numbers for films and examples.
    return digits[0] in "23456789" and digits[3] in "23456789" and not digits[3:].startswith("55501")


def _iban(found: re.Match) -> bool:
    value = found[0].replace(" ", "")
    return 15 <= len(value) <= 34 and int("".join(str(int(c, 36)) for c in value[4:] + value[:4])) % 97 == 1


def _card(found: re.Match) -> bool:
    digits = _digits(found[0])
    known = digits[0] in "3456" or (len(digits) == 16 and "2221" <= digits[:4] <= "2720")
    return known and len(set(digits)) > 3 and _luhn(digits)


def _routing(found: re.Match) -> bool:
    d = [int(c) for c in found["value"]]
    return any(d) and (3 * (d[0] + d[3] + d[6]) + 7 * (d[1] + d[4] + d[7]) + d[2] + d[5] + d[8]) % 10 == 0


def _home(found: re.Match) -> bool:
    return found["value"].lower() not in NO_NAMES


def _public_ip(found: re.Match) -> bool:
    try:
        return ipaddress.ip_address(found[0]).is_global
    except ValueError:
        return False


#: (kind, what to look for, a check that removes false positives)
RULES = [
    ("e-mail address", re.compile(r"(?<![\w.+-])[\w.+-]+@(?:[\w-]+\.)+[A-Za-z]{2,}(?![\w-])"), _email),
    ("phone number", re.compile(r"(?<![\w.,/#-])(?:\+?1[ .-]?)?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}(?![\w-]|[.,]\d)"), _us_phone),
    ("phone number", re.compile(r"(?<![\w.,+-])\+[2-9]\d{0,2}(?:[ .-]?\(?\d{1,4}\)?){2,5}(?!\w|[.,]\d)"),
     lambda m: 9 <= len(_digits(m[0])) <= 15),
    ("phone number", re.compile(r"\btel:\+?[\d() .-]{7,}"), None),
    ("IBAN", re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?(?![A-Za-z0-9])"), _iban),
    ("card number", re.compile(r"(?<![\w.,-])(?:\d{13,19}|\d{4}([ -])\d{4}\1\d{4}\1\d{1,4}(?:\1\d{1,3})?|\d{4}([ -])\d{6}\2\d{4,5})(?![\w-]|[.,]\d)"), _card),
    ("bank routing number", re.compile(r"(?i)(?:routing|\baba\b|\brtn\b)[^\n\d]{0,40}(?<!\d)(?P<value>\d{9})(?!\d)"), _routing),
    ("bank routing number", re.compile(r"(?i)(?<!\d)(?P<value>\d{9})(?!\d)[^\n\d]{0,20}(?:routing|\baba\b|\brtn\b)"), _routing),
    ("bank account number", re.compile(r"(?i)\b(?:account|acct\.?)[ _-]?(?:number|no\.?|#)[^\w\n]{0,6}(?P<value>\d{6,17})(?!\d)"), None),
    ("social security number", re.compile(r"(?<![\w-])(?!000|666)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?![\w-])"), None),
    ("social security number", re.compile(r"(?i)\b(?:ssn|social security)[^\n\d]{0,20}(?P<value>\d{3} ?\d{2} ?\d{4})(?!\d)"), None),
    ("home folder", re.compile(r"(?<![\w.~-])/(?:Users|home)/(?P<value>\w[\w.-]*)"), _home),
    ("home folder", re.compile(r"(?i)\b[a-z]:[\\/]{1,2}Users[\\/]{1,2}(?P<value>\w[\w.-]*)"), _home),
    ("private link", re.compile(rf"(?i)(?<![\w.-])(?:https?://)?(?:www\.)?(?:{PRIVATE_LINKS})\S*"), None),
    ("password or key", re.compile(rf"(?<![A-Za-z0-9])(?:{KEYS})"), None),
    ("IP address", re.compile(r"(?<![\w.])(?<![A-Za-z]/)(?:\d{1,3}\.){3}\d{1,3}(?![\w-]|\.\d)"), _public_ip),
    ("IP address", re.compile(r"(?<![\w:.])[23][0-9a-fA-F]{3}(?::[0-9a-fA-F]{0,4}){2,7}(?![\w:])"), _public_ip),
]  # fmt: skip


def fold(text: str) -> str:
    """The same text without accents, so that a word matches with and without them."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


#: An amount as a statement prints it, such as 5,028.54. The marks between the digits differ from country to country.
AMOUNT = re.compile(r"\d{1,3}(?:[., ']\d{2,3})*[.,]\d{2,3}|\d+[.,]\d{2,3}")
#: What can stand between 2 parts of a word, and between 2 groups of digits in an amount.
GAP, POINT = r"(?:[\W_]|%20)*", r"[.,'\u2019 ]?"
#: What must be at the start and at the end of each kind of word.
EDGES = {
    "word": ("", ""),
    "short": (r"(?:(?<![A-Za-z])|(?<=[a-z])(?=[A-Z]))", r"(?:(?![A-Za-z])|(?<=[a-z])(?=[A-Z]))"),
    "number": (r"(?<!\d)", r"(?!\d)"),
    "amount": (r"(?<!\d)(?<!\d[.,'])", r"(?![.,']?\d)"),
}


def words(path: Path) -> re.Pattern:
    """One pattern for all words in the file."""
    if ROOT in path.resolve().parents:
        raise SystemExit("The word list must be outside the repository, because it holds what must stay private.")
    found = pattern([line for line in path.read_text(encoding="utf-8-sig").splitlines() if not line.startswith("#")])
    if not found:
        raise SystemExit(f"There is no word in {path.name}.")
    return found


def pattern(lines: list[str]) -> re.Pattern | None:
    """"ann example" also finds AnnExample, ann_example and ann-example.

    A word with 1 to 3 letters must stand alone or be its own part of a name, like joe in joe_bank."""
    sorted_out: dict[str, list[list[str]]] = {kind: [] for kind in EDGES}
    for line in lines:
        text = fold(line).strip()
        parts = [p for p in re.split(r"[\W_]+", text) if p]
        size = len("".join(parts))
        if not size:
            continue
        kind = "amount" if AMOUNT.fullmatch(text) else "number" if "".join(parts).isdigit() else "short" if size <= 3 else "word"
        between = POINT if kind == "amount" else GAP
        sorted_out[kind].append([atom for n, p in enumerate(parts) for atom in ([between] if n else []) + [_letter(c) for c in p]])
    found = [f"{EDGES[kind][0]}{_tree(rows)}{EDGES[kind][1]}" for kind, rows in sorted_out.items() if rows]
    return re.compile("|".join(found)) if found else None


def _letter(c: str) -> str:
    small, large = c.lower(), c.upper()
    return f"[{small}{large}]" if small != large and len(small + large) == 2 else re.escape(c)


def _tree(rows: list[list[str]]) -> str:
    """Words with the same start share it. So a list with thousands of words is as fast as a short one."""
    starts: dict[str, list[list[str]]] = {}
    for row in rows:
        if row:
            starts.setdefault(row[0], []).append(row[1:])
    body = "|".join(first + _tree(rest) for first, rest in starts.items())
    if len(starts) == 1 and all(rows):
        return body
    return f"(?:{body})" + ("" if all(rows) else "?") if body else ""


class Scan:
    def __init__(self, word_list: re.Pattern | None = None) -> None:
        self.words = word_list
        self.found: list[tuple[str, str, str]] = []
        self.not_read: dict[str, str] = {}
        self.count = 0

    def hide(self, text: str) -> str:
        """The report itself must not show a private word, for example in a file name."""
        if self.words and self.words.search(fold(text)):
            return self.words.sub("***", fold(text))
        return text

    def add(self, where: str, kind: str, value: str) -> None:
        item = (self.hide(where), kind, self.hide(value.strip()[:2]) + "***" if value.strip() else "")
        if item not in self.found:
            self.found.append(item)

    def text(self, path: str, text: str, where: str = "", prefix: str = "") -> None:
        """Look in one text. `where` replaces the line number, for text that has no lines."""
        text = CODED.sub("", text)
        place = lambda at: where or f"{prefix}{path}:{text.count(chr(10), 0, at) + 1}"  # noqa: E731
        for kind, pattern, check in RULES:
            for m in pattern.finditer(text):
                value = m.groupdict().get("value") or m[0]
                if (not check or check(m)) and not allowed(path, kind, value):
                    self.add(place(m.start()), kind, value)
        if self.words:
            text = fold(text)
            for m in self.words.finditer(text):
                self.add(place(m.start()), "word from your list", "")

    def file(self, path: str, data: bytes, commit: str = "") -> None:
        self.count += 1
        prefix = f"commit {commit} " if commit else ""
        self.text(path, path, f"{prefix}{path} (file name)")
        if data.startswith(b"SIDON-VAULT-1\n"):
            return
        suffix = Path(path.lower()).suffix
        if suffix == ".pdf":
            self.pdf(path, data, prefix)
        elif suffix == ".png":
            for name, text in png_texts(data):
                self.meta(path, name, text, prefix)
            self.not_read[path] = "this check cannot see what a picture shows. Look at it"
        elif data.startswith((b"\xff\xfe", b"\xfe\xff")):
            self.text(path, data.decode("utf-16", "replace"), prefix=prefix)
        elif suffix in PICTURES or b"\0" in data[:8000]:
            self.not_read[path] = "it is not a text file. Look at it"
        else:
            self.text(path, data.decode("utf-8", "replace"), prefix=prefix)

    def meta(self, path: str, name: str, text: str, prefix: str) -> None:
        where = f"{prefix}{path} (hidden text: {name})"
        self.text(path, text, where)
        if name.strip("/").lower() in {"author", "artist", "dc:creator"} and text.strip().lower() not in NO_AUTHORS:
            self.add(where, "author name", text)

    def pdf(self, path: str, data: bytes, prefix: str) -> None:
        for name, text in pdf_metadata(data):
            self.meta(path, name, text, prefix)
        try:
            import pypdf
        except ImportError:
            self.not_read[path] = "the text in a PDF needs the package pypdf, which is not installed"
            return
        try:
            reader = pypdf.PdfReader(io.BytesIO(data))
            for name, value in (reader.metadata or {}).items():
                self.meta(path, str(name), str(value), prefix)
            for number, page in enumerate(reader.pages, 1):
                where = f"{prefix}{path} (page {number})"
                self.text(path, page.extract_text(), where)
                for note in page.get("/Annots") or []:
                    if action := note.get_object().get("/A"):
                        self.text(path, str(action.get_object().get("/URI", "")), where + ", a link")
        except Exception as exc:  # A damaged PDF can fail in many ways. It is never "clean".
            self.add(f"{prefix}{path}", f"PDF that this check cannot read ({type(exc).__name__})", "")


def allowed(path: str, kind: str, value: str) -> bool:
    return any(re.fullmatch(p, path) and k == kind and re.fullmatch(v, value) for p, k, v, _ in ALLOW)


def png_texts(data: bytes) -> list[tuple[str, str]]:
    """The text that programs hide in a PNG: titles, authors, camera data."""
    out, at = [], 8
    while at + 8 <= len(data):
        size, kind = struct.unpack(">I4s", data[at : at + 8])
        body = data[at + 8 : at + 8 + size]
        at += size + 12
        if kind not in (b"tEXt", b"zTXt", b"iTXt", b"eXIf"):
            continue
        name, _, rest = body.partition(b"\0")
        try:
            if kind == b"eXIf":
                name, rest = b"camera data", b"\n".join(re.findall(rb"[\x20-\x7e]{4,}", body))
            elif kind == b"zTXt":
                rest = zlib.decompress(rest[1:])
            elif kind == b"iTXt":
                packed, rest = rest[:1] == b"\1", rest[2:].split(b"\0", 2)[2]
                rest = zlib.decompress(rest) if packed else rest
        except (zlib.error, IndexError):
            pass
        out.append((name.decode("latin-1"), rest.decode("utf-8", "replace")))
    return out


def pdf_metadata(data: bytes) -> list[tuple[str, str]]:
    """The facts about a PDF that are readable without a PDF package."""
    out = []
    for m in re.finditer(rb"/(Author|Title|Subject|Keywords|Creator|Producer)\s*\(((?:\\.|[^\\()])*)\)", data):
        raw = re.sub(rb"\\(.)", rb"\1", m[2])
        out.append((m[1].decode(), raw.decode("utf-16" if raw.startswith((b"\xfe\xff", b"\xff\xfe")) else "latin-1", "replace")))
    for m in re.finditer(rb"<(dc:creator|dc:title|pdf:Author|xmp:CreatorTool)>(.*?)</\1>", data, re.S):
        out.append((m[1].decode(), re.sub(r"<[^>]+>", " ", m[2].decode("utf-8", "replace")).strip()))
    return out


def git(*args: str) -> bytes:
    done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True)
    if done.returncode:
        raise SystemExit(f"git {args[0]} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout


def files(scan: Scan) -> None:
    for name in sorted(set(git("ls-files", "-z", "--cached", "--others", "--exclude-standard").decode().split("\0"))):
        path = ROOT / name
        if name and path.is_symlink():
            scan.file(name, os.readlink(path).encode())
        elif name and path.is_file():
            scan.file(name, path.read_bytes())


def _guard():
    spec = importlib.util.spec_from_file_location("sidon_guard", Path(__file__).resolve().parents[1] / "src" / "sidon" / "guard.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _own(guard, commit: str) -> dict:
    done = subprocess.run(["git", "show", f"{commit}:{guard.LIST}"], cwd=ROOT, capture_output=True)
    return json.loads(done.stdout)["files"] if done.returncode == 0 else {}


def history(scan: Scan, commits: str = "", contents_only: bool = False) -> int:
    """Look in each commit. A file that a later commit removes is still public in the history."""
    if not commits and git("rev-parse", "--is-shallow-repository").strip() == b"true":
        raise SystemExit("This copy does not have the full history. Run `git fetch --unshallow` first.")
    guard, seen = _guard(), set()
    now = json.loads((ROOT / guard.LIST).read_text(encoding="utf-8"))["files"] if (ROOT / guard.LIST).exists() else {}
    names = git("rev-list", *([commits] if commits else ["--all"]), "--").decode().split()
    for commit in names:
        short = commit[:10]
        if not contents_only:
            facts = git("show", "-s", "--format=%an%x00%ae%x00%cn%x00%ce%x00%B", commit).decode("utf-8", "replace").split("\0")
            for label, text in zip(("author", "author e-mail", "committer", "committer e-mail", "message"), facts):  # noqa: B905
                scan.text("", text, f"commit {short} ({label})")
        own = {**now, **_own(guard, commit)}
        rows = git("diff-tree", "-r", "-m", "--root", "--no-commit-id", "--no-renames", "-z", commit).decode("utf-8", "replace").split("\0")
        for facts, path in zip(rows[::2], rows[1::2]):  # noqa: B905
            mode, blob = facts.split()[1], facts.split()[3]
            if set(blob) == {"0"} or mode == "160000" or (blob, path) in seen:
                continue
            seen.add((blob, path))
            data = git("cat-file", "blob", blob)
            scan.file(path, data, short)
            if why := guard.check(path, data, (), own):
                scan.add(f"commit {short} {path}", f"file that must not be in git ({why})", "")
    if not commits:
        for row in git("for-each-ref", "--format=%(refname)%00%(taggername) %(taggeremail)%00%(contents)%01").decode("utf-8", "replace").split("\1"):
            name, _, rest = row.strip("\n").partition("\0")
            scan.text("", name, f"the name of the branch or tag {name}")
            if name.startswith("refs/tags/") and not contents_only:
                scan.text("", rest, f"the text of the tag {name}")
    return len(names)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Look for personal data before it becomes public.")
    p.add_argument("--words", type=Path, metavar="FILE", help="your own words, one in each line, outside the repository")
    p.add_argument("--text", type=Path, metavar="FILE", action="append", default=[], help="also look in this text file, which can be outside the repository")
    p.add_argument("--history", nargs="?", const="", metavar="A..B", help="look in all commits, or in the commits from A to B")
    p.add_argument("--contents-only", action="store_true", help="in the commits, skip messages and authors")
    args = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    scan = Scan(words(args.words) if args.words else None)
    files(scan)
    for path in args.text:
        scan.file(path.name, path.read_bytes())
    done = f"{scan.count} files"
    if args.history is not None:
        done += f" and {history(scan, args.history, args.contents_only)} commits"
    for path, why in sorted(scan.not_read.items()):
        print(f"Not checked: {scan.hide(path)}. {why[0].upper()}{why[1:]}.")
    if not scan.found:
        print(f"Checked {done}. Nothing looks like personal data.")
        return 0
    print(f"\nChecked {done}. Places that look like personal data: {len(scan.found)}")
    for where, kind, value in scan.found:
        print(f"  {where}  {kind}{': ' + value if value else ''}")
    print("\nTake the data out before you share these files. If a finding is wrong, add it to ALLOW in tools/scan_private.py with a reason.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
