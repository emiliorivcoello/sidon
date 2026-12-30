# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The scan for personal data. Every value is invented and put together here from parts, so that
this file does not contain anything that the scan itself must find."""

from __future__ import annotations

import importlib.util
import json
import struct
import subprocess
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def tool(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


scan = tool("scan_private")
AT, DOT = "@", "."


def iban(country: str, body: str) -> str:
    number = int("".join(str(int(c, 36)) for c in body + country + "00"))
    return f"{country}{98 - number % 97:02d}{body}"


def card(start: str, length: int = 16) -> str:
    """A number with a correct last digit."""
    body = (start + "1357902468013579")[: length - 1]
    return next(body + str(n) for n in range(10) if scan._luhn(body + str(n)))


def routing() -> str:
    return next(f"0110{n:05d}" for n in range(120, 999) if (3 * (0 + 0 + int(f"{n:05d}"[2])) + 7 * (1 + int(f"{n:05d}"[0]) + int(f"{n:05d}"[3])) + 1 + int(f"{n:05d}"[1]) + int(f"{n:05d}"[4])) % 10 == 0)


def spaced(value: str, size: int = 4, mark: str = " ") -> str:
    return mark.join(value[i : i + size] for i in range(0, len(value), size))


def kinds(text: str, word_list=None) -> set[str]:
    s = scan.Scan(word_list)
    s.text("notes.txt", text)
    return {kind for _, kind, _ in s.found}


BAD = {
    "e-mail address": [
        "write to ann" + AT + "mailbox-demo.net please",
        "ann.sample+money" + AT + "mail.demo-post.co.uk",
        "<a href='mailto:ann" + AT + "demo-post.org'>",
        "ann" + AT + "notnoreply.github.com", "ann" + AT + "users.notnoreply.github.com",
    ],
    "phone number": [
        "call 212-" + "867-" + "1234", "(212) " + "867-1234", "+1 212 " + "867 1234", "212." + "867.1234",
        "+44 20 " + "7946 1234", "+49" + "3012345678", "+52 55 " + "1234 5678",
    ],
    "IBAN": [iban("DE", "123456780012345678"), spaced(iban("GB", "DEMO12345612345678")), "to " + iban("ES", "12345678061234567890") + "."],
    "card number": [
        card("4"), spaced(card("52")), spaced(card("60"), mark="-"), card("37", 15),
        f"{card('37', 15)[:4]} {card('37', 15)[4:10]} {card('37', 15)[10:]}", card("2221"), "card:" + card("4", 13),
    ],
    "bank routing number": ["routing number: " + routing(), "ABA " + routing(), routing() + " (routing)"],
    "bank account number": ["Account number: " + "00123" + "45678", "account no. " + "98765" + "4321"],
    "social security number": ["123-" + "45-" + "6789", "SSN " + "12345" + "6789"],
    "home folder": ["/Users/" + "annsample/Documents", "/home/" + "ann/sidon", "C:\\Users\\" + "Ann\\Desktop", "c:\\\\Users\\\\" + "ann"],
    "private link": [
        "https://drive.google" + ".com/file/d/abc", "https://docs.google" + ".com/spreadsheets/d/abc",
        "mail.google" + ".com/mail/u/0", "https://claude.ai" + "/code/session_abc", "https://claude.ai" + "/chat/123",
        "https://claude.ai" + "/code/projects/0a1b2c3d-0000-4000-8000-000000000000",
        "https://www.dropbox" + ".com/scl/fi/abc", "https://chatgpt" + ".com/share/abc", "https://demo.sharepoint" + ".com/x",
    ],
    "password or key": [
        "sk-" + "ant-api03-" + "a1B2" * 8, "ghp" + "_" + "a1B2" * 9, "github_pat" + "_" + "a1B2" * 9, "AKIA" + "ABCD1234" * 2,
        "-----BEGIN " + "RSA PRIVATE KEY-----", "https://ann:" + "secret99" + AT + "demo.net/x.git",
    ],
    "IP address": ["server 52." + "14.33.7", "http://81." + "2.69.142/x", "2a00:" + "1450:4001::200e"],
}  # fmt: skip


@pytest.mark.parametrize(("kind", "text"), [(k, t) for k, texts in BAD.items() for t in texts])
def test_finds(kind, text):
    assert kind in kinds(text)


@pytest.mark.parametrize("text", [
    "noreply" + AT + "anthropic.com", "123+ann" + AT + "users.noreply.github.com", "you" + AT + "example.com",
    "git" + AT + "github.com:demo-owner/sidon.git", "icon" + AT + "2x.png", "uses: actions/checkout" + AT + "v7",
    "2031-07-20 12:30:00 +00:00", "20310720123000", "1,234,567.89 +12 345.60", "+1 555 0100", "(212) 555-0123",
    "1.2.3", "127.0.0.1 192.168.1.20 10.0.0.1 0.0.0.0 ::1", "Chrome/120" + ".0.0.0", "1.1" + ".1.1",
    "4111 1111 1111 1112", "4444444444444448", "/home/user/sidon", "/Users/NAME/sidon", "https://site.demo/home/ann",
    "https://claude.ai/code", "https://claude.ai/settings", "https://claude.ai/code/projects/browse", "https://github.com/demo-owner/sidon", "2718281830",
    '"src/a.py": "' + "123456789012345678901234" + '"', "actions/x" + AT + "1234567890" * 4,
    "tests 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8", "https://x-access-token:${TOKEN}" + AT + "github.com",
    "A" * 500 + card("4") + "B" * 900,
])  # fmt: skip
def test_leaves_normal_text_alone(text):
    assert kinds(text) == set()


@pytest.fixture
def word_list(tmp_path):
    path = tmp_path / "private-words.txt"
    path.write_text("# my list\nAnn Example\nPlaceholdérville\nzoe\n9081\n", encoding="utf-8")
    return scan.words(path)


@pytest.mark.parametrize("text", [
    "Ann Example", "ANN  EXAMPLE", "ann_example", "annExampleTotal", "my-ann-example-file", "Ann\nExample", "ann%20example",
    "placeholderville", "PLACEHOLDÉRVILLE2", "zoe", "zoe_bank", "zoeBank", "Zoe's", "card9081", "...9081",
])  # fmt: skip
def test_words_match_inside_names_and_identifiers(text, word_list):
    assert kinds(text, word_list) == {"word from your list"}


@pytest.mark.parametrize("text", ["Ann has an Example", "zoetic", "190812", "example"])
def test_words_do_not_match_other_words(text, word_list):
    assert kinds(text, word_list) == set()


def test_a_word_list_that_cannot_work_is_an_error(tmp_path, monkeypatch):
    empty = tmp_path / "empty.txt"
    empty.write_text("# nothing\n\n")
    with pytest.raises(SystemExit, match="no word"):
        scan.words(empty)
    monkeypatch.setattr(scan, "ROOT", tmp_path)
    with pytest.raises(SystemExit, match="outside the repository"):
        scan.words(empty)


def git(root: Path, *args: str, name: str = "Sample Person", mail: str = "1+x" + AT + "users.noreply.github.com") -> str:
    command = ["git", "-c", f"user.name={name}", "-c", f"user.email={mail}", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args]
    return subprocess.run(command, cwd=root, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    (root / "a.txt").write_text("Nothing here\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "Start")
    monkeypatch.setattr(scan, "ROOT", root)
    return root


def test_report_names_the_place_and_masks_the_value(repo, tmp_path, capsys):
    address, private = "ann" + AT + "mailbox-demo.net", tmp_path / "words.txt"
    private.write_text("placeholderville\n")
    (repo / "placeholderville.txt").write_text(f"one\ntwo {address}\nin Placeholderville\n")
    assert scan.main([]) == 1
    assert "placeholderville.txt:2  e-mail address: an***" in capsys.readouterr().out
    assert scan.main(["--words", str(private)]) == 1
    shown = capsys.readouterr().out
    assert "***.txt:3  word from your list" in shown and "(file name)" in shown
    assert address not in shown and "placeholderville" not in shown.lower()


def test_clean_files_pass_and_ignored_files_are_not_read(repo, capsys):
    (repo / ".gitignore").write_text("my/\n")
    (repo / "my").mkdir()
    (repo / "my" / "real.txt").write_text("123-" + "45-6789")
    assert scan.main(["--history"]) == 0
    assert "Nothing looks like personal data" in capsys.readouterr().out


def test_history_finds_what_a_later_commit_removed(repo, capsys):
    start = git(repo, "rev-parse", "HEAD")
    (repo / "b.txt").write_text("123-" + "45-6789\n")
    (repo / "bank.csv").write_text("date,amount\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Add")
    git(repo, "rm", "-q", "b.txt", "bank.csv")
    git(repo, "commit", "-q", "-m", "Remove")
    assert scan.main([]) == 0
    capsys.readouterr()
    assert scan.main(["--history", f"{start}..HEAD", "--contents-only"]) == 1
    shown = capsys.readouterr().out
    assert "b.txt:1  social security number" in shown
    assert "bank.csv  file that must not be in git" in shown
    assert scan.main(["--history", "HEAD..HEAD"]) == 0


def test_history_reads_messages_authors_and_tags_unless_only_contents(repo, tmp_path, capsys):
    (repo / "c.txt").write_text("fine\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Work\n\nhttps://claude.ai" + "/code/session_x", name="Zoe Placeholder", mail="zoe" + AT + "demo-post.org")
    git(repo, "tag", "-a", "v0.0.1", "-m", "Thanks to Zoe Placeholder")
    private = tmp_path / "words.txt"
    private.write_text("Zoe Placeholder\n")
    assert scan.main(["--history", "--contents-only", "--words", str(private)]) == 0
    capsys.readouterr()
    assert scan.main(["--history", "--words", str(private)]) == 1
    shown = capsys.readouterr().out
    for part in ("(author)  word from", "(author e-mail)  e-mail address", "(message)  private link", "text of the tag refs/tags/v0.0.1  word from"):
        assert part in shown
    assert "Zoe" not in shown


def test_a_wrong_range_is_an_error_and_never_clean(repo):
    with pytest.raises(SystemExit, match="failed"):
        scan.main(["--history", "nothing..HEAD"])


def test_history_accepts_a_picture_that_the_list_of_that_commit_names(repo):
    (repo / "logo.jpg").write_bytes(b"\xff\xd8\0")
    (repo / "core-files.json").write_text(json.dumps({"files": {"logo.jpg": "x"}}))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Logo")
    assert scan.main(["--history"]) == 0


def png(*chunks: tuple[bytes, bytes]) -> bytes:
    out = b"\x89PNG\r\n\x1a\n"
    for kind, body in chunks:
        out += struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    return out


def test_png_hidden_text():
    s, path = scan.Scan(), "/Users/" + "annsample/x"
    s.file("a.png", png((b"tEXt", b"Author\0Ann Sample"), (b"zTXt", b"Note\0\0" + zlib.compress(path.encode()))))
    s.file("b.png", png((b"iTXt", b"XML\0\0\0\0\0" + path.encode()), (b"eXIf", b"MM\0*\0\0" + path.encode())))
    s.file("c.png", png((b"tEXt", b"Author\0The Sidon contributors"), (b"IDAT", b"xx")))
    assert [(w, k) for w, k, _ in s.found] == [
        ("a.png (hidden text: Author)", "author name"), ("a.png (hidden text: Note)", "home folder"),
        ("b.png (hidden text: XML)", "home folder"), ("b.png (hidden text: camera data)", "home folder"),
    ]  # fmt: skip
    assert set(s.not_read) == {"a.png", "b.png", "c.png"}


def test_pdf_text_links_and_author(tmp_path, monkeypatch):
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    path = tmp_path / "a.pdf"
    page = canvas.Canvas(str(path))
    page.setAuthor("Ann Sample")
    page.drawString(50, 700, "Number 123-" + "45-6789")
    page.linkRect("", "nowhere", (1, 1, 2, 2))
    page.bookmarkPage("nowhere")
    page.linkURL("https://claude.ai" + "/chat/123", (50, 600, 90, 620))
    page.save()
    s = scan.Scan()
    s.file("a.pdf", path.read_bytes())
    assert {k for _, k, _ in s.found} == {"author name", "social security number", "private link"}
    # Without the PDF package the author is still found, and the report says what nobody read.
    monkeypatch.setitem(__import__("sys").modules, "pypdf", None)
    s = scan.Scan()
    s.file("a.pdf", path.read_bytes())
    assert "author name" in {k for _, k, _ in s.found} and "pypdf" in s.not_read["a.pdf"]


def test_a_damaged_pdf_is_never_clean():
    pytest.importorskip("pypdf")
    s = scan.Scan()
    s.file("a.pdf", b"%PDF-1.4 broken")
    assert "cannot read" in s.found[0][1]


def test_sealed_files_are_not_a_finding():
    s = scan.Scan()
    s.file("vault/files/x.sidon", b"SIDON-VAULT-1\n" + b"123-" + b"45-6789")
    assert s.found == []


def test_text_from_windows_programs_is_read():
    s = scan.Scan()
    s.file("notes.txt", ("x 123-" + "45-6789").encode("utf-16"))
    assert [k for _, k, _ in s.found] == ["social security number"]


def test_the_files_of_sidon_are_clean():
    """The same check as on GitHub, so that a problem shows before the push."""
    if not (ROOT / ".git").exists():
        pytest.skip("this copy has no git")
    s = scan.Scan()
    scan.files(s)
    assert s.found == []
