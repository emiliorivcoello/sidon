# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The guide, the README and the demo files: links, steps, sizes, and the truth of what they say."""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path

import pytest

from sidon import compare, guard, intake, interview, publish, runs, setup_flow
from sidon.home import read_json, write_json

ROOT = Path(__file__).parents[1]
GUIDE, DEMO = ROOT / "guide", ROOT / "demo"
STEPS = ["Get your own private copy", "Check that the copy is private", "Choose where Sidon lives", "Answer the questions about your money",
         "Drop your statements in 1 place", "Set the passcode", "Publish the dashboard page", "Put the page on your phone and your computer",
         "Run the monthly update", "Get new versions of Sidon"]  # fmt: skip
PAGES = ["setup-guide", "how-sidon-works"]
AGAIN = "Run `.venv/bin/python tools/build_guide.py`."


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def words(page: str) -> str:
    """The text that a person sees."""
    page = re.sub(r"<style>.*?</style>|<[^>]+>", " ", page, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(page).replace("\u2060", ""))


@pytest.mark.parametrize("name", ["README.md", "demo/README.md", "guide/setup-guide.html", "guide/how-sidon-works.html"])
def test_every_link_leads_somewhere(name):
    path, text = ROOT / name, read(ROOT / name)
    links = [a or b for a, b in re.findall(r'(?:href|src|srcset)="([^"]+)"|\]\(([^)\s]+)\)', text)]
    assert len(links) > 4
    for link in links:
        if link.startswith("data:"):
            continue
        if link.startswith("#"):
            assert f'id="{link[1:]}"' in text, f"{name}: {link} has no target"
        elif not link.startswith("https://"):
            assert ":" not in link and (path.parent / link).exists(), f"{name}: {link} does not exist"
        elif own := re.match(r"https://github\.com/[^/]+/sidon/(?:blob|tree)/main/([^#]+)", link):
            assert (ROOT / own[1]).exists(), f"{name}: {link} does not exist"


def test_the_guide_has_all_10_steps_in_order():
    page = read(GUIDE / "setup-guide.html")
    assert re.findall(r'<section class="card step" id="step-(\d+)">\s*<header><b>\d+</b><div><h2>([^<]+)</h2>', page) == [(str(n), t) for n, t in enumerate(STEPS, 1)]
    for part in page.split('id="step-')[1:]:
        assert "It worked when" in part and re.search("<figure|class=\"chat\"", part), "a step has no picture or no result"
    assert page.index('id="step-10"') < page.index('id="problems"')


@pytest.mark.parametrize("name", PAGES)
def test_the_pages_ask_no_other_site_for_anything(name):
    page = read(GUIDE / f"{name}.html")
    assert not re.search(r'<(?:script|iframe|object|embed|base|form)\b|@import|url\((?!#)|\bon\w+="', page)
    assert all(s.startswith("data:") for s in re.findall(r'(?:src|srcset|poster)="([^"]+)"|<link[^>]+href="([^"]+)"', page) for s in s if s)
    assert "prefers-color-scheme:dark" in page and 'name="viewport"' in page


@pytest.mark.parametrize("name", PAGES)
def test_the_pdf_has_the_text_and_working_links(name):
    pypdf = pytest.importorskip("pypdf")
    path = GUIDE / f"{name}.pdf"
    assert 50_000 < path.stat().st_size < 4_000_000
    pdf = pypdf.PdfReader(path)
    text = re.sub(r"\s+", " ", " ".join(p.extract_text() for p in pdf.pages))
    for title in re.findall(r"<h2[^>]*>([^<]+)</h2>", read(GUIDE / f"{name}.html")):
        assert html.unescape(title) in text, f"{title} is not in the PDF. {AGAIN}"
    assert f"Page 1 of {len(pdf.pages)}" in text
    links = [a.get_object().get("/A", {}).get("/URI", "") for p in pdf.pages for a in p.get("/Annots") or []]
    assert any(links) and not [k for k in links if k and not k.startswith("https://")], "a link in the PDF leads to a file of this computer"
    shots = [i.image.convert("L") for p in pdf.pages for i in p.images if i.image and min(i.image.size) > 600]
    assert shots and all(s.getpixel((s.width - 4, s.height // 2)) < 60 for s in shots), "the PDF shows a light picture"


def test_the_pages_are_not_older_than_their_source(monkeypatch):
    monkeypatch.setattr(sys, "path", [str(ROOT / "tools"), *sys.path])
    import build_guide

    assert build_guide.page("setup-guide", {}) == read(GUIDE / "setup-guide.html"), AGAIN


def test_the_pictures_are_small():
    pictures = list((GUIDE / "images").glob("*.png"))
    assert len(pictures) >= 7
    assert not [p.name for p in pictures if p.stat().st_size > (400_000 if p.stem.startswith("poster") else 300_000)]
    assert all(p.stat().st_size < 1_200_000 for p in (GUIDE / "images").glob("*.gif"))
    shown = "".join(read(p) for p in [ROOT / "README.md", DEMO / "README.md", *(ROOT / "tools" / "guide").glob("*.html")])
    assert not [p.name for p in (GUIDE / "images").iterdir() if p.stem.removesuffix("-light") not in shown], "a picture that no page shows"


def test_no_long_dash():
    for path in [ROOT / "README.md", DEMO / "README.md", *GUIDE.glob("*.html"), *(ROOT / "tools").rglob("*.*")]:
        if path.suffix in {".md", ".html", ".css", ".js", ".py"}:
            assert "\u2014" not in read(path), path


def test_the_demo_opens_with_the_codes_in_its_readme():
    text = read(DEMO / "README.md")
    code, digits = re.search(r"setup code of the demo: `(\w{24})`", text)[1], re.search(r"passcode of the demo: `(\d{10})`", text)[1]
    plain = read(DEMO / "dashboard.html")
    assert guard.DEMO_MARK.decode() in plain
    locked = read(DEMO / "locked.html")
    assert guard.PLAIN_MARK.decode() not in locked and guard.LOCKED_MARK.decode() in locked
    assert publish.unlock(locked, digits, code) == plain


def test_the_guide_quotes_what_sidon_really_says(home):
    said = words(read(GUIDE / "setup-guide.html"))
    source = "".join(read(p) for p in (ROOT / "src" / "sidon").glob("*.py"))
    for text in ("The lines do not add up to the printed balances.", "Sidon stopped this because these files can hold private data",
                 "Which accounts do you want to track? Tell me in your own words. We go through the details next.",
                 "Do you own property that you want to count, such as a home or a car?",
                 "These are your starting balances. Are they correct?"):  # fmt: skip
        assert text in said and text in source, text
    lock = read(ROOT / "src/sidon/assets/lock.html")
    assert "Open Sidon with Face ID?" in said and all(t in lock for t in ('"Open Sidon with " + NAME + "?"', '"Use " + NAME', '"Face ID"'))
    accounts = {"Everyday account": ("bank", "institution"), "Juniper card": ("card", "rate")}
    for name, (kind, field) in accounts.items():
        assert interview.text_for({"name": name, "kind": kind}, field) in said
    for text in ("Add these 2 lines to the environment variables", "your-10-digits"):
        assert text in source


def test_the_worked_example_is_correct(two):
    """Both systems get the lines of the example and must find the numbers that the paper prints."""
    for name, account in (("bank", "everyday"), ("card", "card")):
        write_json(two.readers / f"{name}.json", {
            "account": account, "type": "csv", "detect": [f"Date,{name},Change,Balance"], "date_formats": ["%Y-%m-%d"], "decimal": ".",
            "amount_means": "change", "columns": {"date": "Date", "text": name, "amount": "Change", "balance": "Balance"}})  # fmt: skip
    rows = {"bank": ["01,Salary,2500.00,3500.00", "02,Rent,-900.00,2600.00", "05,Payment to the card,-310.25,2289.75"],
            "card": ["05,Payment received,-310.25,0.00", "11,Groceries,182.40,182.40", "20,Dinner,47.35,229.75"]}  # fmt: skip
    for name, lines in rows.items():
        (two.inbox / f"{name}.csv").write_text(f"Date,{name},Change,Balance\n" + "".join(f"2031-06-{x}\n" for x in lines))
    two.save("rules", {"lines": {}, "text": [{"match": a, "category": b} for a, b in (("Salary", "Income"), ("Rent", "Housing"), ("Groceries", "Groceries"), ("Dinner", "Eating out"))]})
    assert {f["status"] for f in intake.read_inbox(two)} == {"added"}
    for start in setup_flow.proposals(two):
        two.update_account(start["account"], opening={"date": start["date"], "amount": start["amount"]})
    assert runs.run_both(two, "refresh")["status"] == compare.SAME
    tracker, books = (read_json(two.data / f"{n}.json") for n in ("tracker", "books"))
    month = tracker["months"]["2031-06"]
    assert month == books["months"]["2031-06"]
    spent, ends = sum(month["spending"].values()), books["balances"]["2031-06"]
    starts = {a["id"]: a["opening"]["amount"] for a in two.load("accounts")}
    before, after = starts["everyday"] - starts["card"], ends["everyday"] - ends["card"]
    assert after - before == month["income"] - spent
    text = words(read(GUIDE / "how-sidon-works.html"))
    for units in (month["income"], spent, month["income"] - spent, before, after, ends["everyday"], ends["card"]):
        assert f"${units / 100:,.2f}" in text, units


PICTURES = sorted(p for p in (GUIDE / "images").iterdir() if not p.stem.endswith("-light"))


@pytest.mark.parametrize("path", PICTURES, ids=lambda p: p.stem)
def test_each_picture_has_1_dark_and_1_light_version(path):
    image = pytest.importorskip("PIL.Image")
    shine = {}
    for end in ("", "-light"):
        with image.open(path.with_stem(path.stem + end)) as found:
            wide, high = found.size
            # The poster has a purple background, so the test looks at the window on it, between the cards.
            places = [(wide // 5, high // 2), (wide * 9 // 20, high - 5)] if path.stem == "poster" else [(3, high // 2), (wide - 4, high // 2)]
            shine[end] = [found.convert("L").getpixel(place) for place in places]
    assert max(shine[""]) < 60 and min(shine["-light"]) > 180, shine


@pytest.mark.parametrize("name", ["README.md", "demo/README.md"])
def test_github_chooses_the_picture_for_the_device(name):
    text = read(ROOT / name)
    for link in re.findall(r'<img [^>]*src="([^"]+/images/[^"]+)"', text):
        start, end = link.rsplit(".", 1)
        assert f'<source media="(prefers-color-scheme: light)" srcset="{start}-light.{end}">' in text, link
    assert "](guide/images" not in text and "](../guide/images" not in text
