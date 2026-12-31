# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
import base64
import hashlib
import json
import re
import shutil

import pytest
from conftest import CODE, PASSCODE

from sidon import NOTICE, cli, compare, crypt, dashboard, design, guard, publish, runs
from sidon.home import Home, SidonError, read_json, write_json


@pytest.fixture
def ready(secret, demo_once, monkeypatch, tmp_path):
    """The demo data, and a copy of Sidon in a temporary folder."""
    root = tmp_path / "copy"
    root.mkdir()
    for module in (cli, publish):
        monkeypatch.setattr(module, "repo_root", lambda: root)
    monkeypatch.setenv("SIDON_HOME", str(demo_once))
    return Home(demo_once), root


def words(html):
    """Names and numbers that a person would recognize."""
    text = re.sub(r"<(script|style).*?</\1>|<[^>]+>", " ", html, flags=re.S)
    return {w for w in re.findall(r"[A-Z][a-z]{5,}|\d+,\d{3}\.\d\d|20\d\d", text)}


def test_the_page_shows_nothing_and_opens_again(ready):
    home, root = ready
    html = home.dashboard.read_text(encoding="utf-8")
    page = publish.publish(home).read_text(encoding="utf-8")
    assert publish.unlock(page, PASSCODE, CODE) == html
    assert {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} == guard.PUBLISHED
    shell = re.sub(r'(<script id="sealed"[^>]*>)[^<]+', r"\1", page)
    # A word that is also a part of the code of the lock screen, such as "Property" in "setProperty", says nothing.
    own = (publish.ASSETS / "lock.html").read_text(encoding="utf-8") + design.css()
    private = {w for w in words(html) if w not in own}
    assert len(private) > 20
    everything = shell + "".join((root / n).read_text(encoding="utf-8") for n in guard.PUBLISHED if not n.endswith((".png", ".html")))
    assert not [w for w in private if w in everything]
    assert PASSCODE not in page and CODE not in page and "{{" not in page and dashboard.PLAIN_MARK not in page


def test_only_the_right_secrets_open_the_page(ready):
    page = publish.lock(ready[0].dashboard.read_text(encoding="utf-8"), PASSCODE, CODE)
    for digits, code in (("3141592654", CODE), (PASSCODE, "test" * 6)):
        with pytest.raises(crypt.WrongSecret):
            publish.unlock(page, digits, code)
    assert page != publish.lock(ready[0].dashboard.read_text(encoding="utf-8"), PASSCODE, CODE)


def test_the_page_allows_only_its_own_scripts(ready):
    html = ready[0].dashboard.read_text(encoding="utf-8")
    page = publish.lock(html, PASSCODE, CODE)
    policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page)[1]
    rules = dict(part.split(" ", 1) for part in policy.split(";"))
    assert rules["default-src"] == "'none'" and "unsafe" not in rules["script-src"] and "connect-src" not in rules
    scripts = publish._Scripts(html).found + publish._Scripts(page).found
    assert tuple(scripts[:3]) == dashboard.scripts()
    assert len(scripts) == 5 and len(set(scripts)) == 4 == len(rules["script-src"].split())
    # The policy stops every other kind of script, so the dashboard must not use one.
    assert html.count("<script") == 3 and not re.search(r"<[^>]+ on[a-z]+=", html)
    for script in scripts:
        assert base64.b64encode(hashlib.sha256(script.encode()).digest()).decode() in rules["script-src"]


@pytest.mark.parametrize("form", ["<script>%s</script>", "<SCRIPT>%s</SCRIPT>", "<script >%s</script >", '<script type="module">%s</script>'])
def test_the_page_trusts_no_other_script(ready, form):
    html = ready[0].dashboard.read_text(encoding="utf-8")
    foreign = "window.foreign = 1"
    page = publish.lock(html.replace("</main>", form % foreign + "</main>"), PASSCODE, CODE)
    policy = re.search(r"script-src ([^;]+);", page)[1]
    assert base64.b64encode(hashlib.sha256(foreign.encode()).digest()).decode() not in policy
    assert policy == re.search(r"script-src ([^;]+);", publish.lock(html, PASSCODE, CODE))[1]


def test_a_dashboard_of_another_version_needs_a_refresh(ready):
    home, root = ready
    before = home.dashboard.read_text(encoding="utf-8")
    try:
        home.dashboard.write_text(before.replace(NOTICE, NOTICE.replace("Sidon ", "Sidon 0.0.1 and not ", 1)), encoding="utf-8")
        with pytest.raises(SidonError, match="sidon refresh"):
            publish.publish(home)
    finally:
        home.dashboard.write_text(before, encoding="utf-8")
    assert not (root / "docs").exists()


def test_publish_to_another_folder(ready, tmp_path):
    home, root = ready
    site = tmp_path / "site"
    (site / ".git").mkdir(parents=True)
    (site / "README.md").write_text("My page")
    for _ in range(2):  # The second time, the folder holds the page already.
        publish.publish(home, site)
    assert {p.name for p in site.iterdir()} == {n.split("/")[1] for n in guard.PUBLISHED} | {".git", "README.md"}
    assert not (root / "docs").exists()
    (site / "notes.txt").write_text("x")
    before = (site / "index.html").read_bytes()
    with pytest.raises(SidonError, match="notes.txt"):
        publish.publish(home, site)
    assert (site / "index.html").read_bytes() == before


def test_wrong_folders(ready, tmp_path):
    home, _ = ready
    file = tmp_path / "file"
    file.write_text("x")
    for target in (home.path, home.data, home.path / "new", file):
        with pytest.raises(SidonError):
            publish.publish(home, target)
    assert file.read_text() == "x" and not (home.path / "new").exists()


def test_publish_needs_a_dashboard_and_a_passcode(ready, monkeypatch, tmp_path, capsys):
    assert cli.main(["publish"]) == 0
    monkeypatch.delenv("SIDON_PASSCODE")
    (tmp_path / "copy" / "docs" / "index.html").unlink()
    assert cli.main(["publish"]) == 2
    monkeypatch.setenv("SIDON_PASSCODE", "1234567890")
    assert cli.main(["publish"]) == 2
    assert "too easy" in capsys.readouterr().err
    assert not (tmp_path / "copy" / "docs" / "index.html").exists()
    blank = Home(tmp_path / "blank")
    blank.create()
    with pytest.raises(SidonError, match="no dashboard"):
        publish.publish(blank)


def test_a_file_that_is_no_dashboard(ready):
    with pytest.raises(SidonError):
        publish.lock("<html></html>", PASSCODE, CODE)
    with pytest.raises(SidonError, match="not locked"):
        publish.unlock("<html></html>", PASSCODE, CODE)


def test_the_guard_stops_a_readable_page(ready, monkeypatch):
    home, root = ready
    monkeypatch.setattr(publish, "lock", lambda html, *secret: html)
    monkeypatch.setattr(publish, "unlock", lambda page, *secret: page)
    with pytest.raises(SidonError, match="not locked"):
        publish.publish(home)
    assert not (root / "docs").exists()


def test_a_new_page_brings_a_new_offline_copy(ready):
    home, root = ready
    names = []
    for _ in range(2):
        publish.publish(home)
        names.append(re.search(r'MINE \+ "([0-9a-f]{16})"', (root / "docs/sw.js").read_text())[1])
    assert names[0] != names[1]


def test_the_page_installs_on_a_home_screen(ready):
    home, root = ready
    page, docs = publish.publish(home).read_text(encoding="utf-8"), root / "docs"
    app = json.loads((docs / "manifest.json").read_text())
    assert (app["name"], app["display"], app["id"], app["start_url"], app["scope"]) == ("Sidon", "standalone", "./", "./", "./")
    assert {(i["sizes"], i["purpose"]) for i in app["icons"]} == {(s, p) for s in ("192x192", "512x512") for p in ("any", "maskable")}
    for icon in [*app["icons"], {"src": "icon-180.png", "sizes": "180x180"}]:
        data = (docs / icon["src"]).read_bytes()
        assert data.startswith(b"\x89PNG") and "x".join(str(int.from_bytes(data[n : n + 4])) for n in (16, 20)) == icon["sizes"]
        assert icon["src"] in (docs / "sw.js").read_text()
    assert 'rel="apple-touch-icon" href="icon-180.png"' in page and page.count('name="theme-color"') == 2


@pytest.fixture
def own(ready, tmp_path, monkeypatch):
    """A copy of the demo that a test can change."""
    shutil.copytree(ready[0].path, tmp_path / "own")
    monkeypatch.setenv("SIDON_HOME", str(tmp_path / "own"))
    return Home(tmp_path / "own"), ready[1]


def test_an_open_error_needs_a_yes(own, capsys):
    home, root = own
    page = root / "docs" / "index.html"
    write_json(home.data / "comparison.json", {**read_json(home.data / "comparison.json"), "items": [compare._item("line-1", "2031-06", compare.ERROR, 900, "Demo Noodle Bar: only the ledger counts this line.")]})
    rows = runs.log(home)
    runs._record(home, rows[-1] | {"open": ["line-1", "line-2"]})
    dashboard.write(home)
    assert cli.main(["publish"]) == 2
    said = capsys.readouterr().err
    assert "Demo Noodle Bar: only the ledger counts this line. There is 1 more." in said and "publish it anyway" in said and not page.exists()
    assert cli.main(["publish", "--anyway"]) == 0 and page.exists()


@pytest.mark.parametrize(("row", "text"), [({"state": "started"}, "did not finish"), ({"systems": {"tracker": "failed", "books": "done", "comparison": "skipped"}}, "The tracker failed")])
def test_a_system_that_failed_stops_the_page(own, row, text):
    home, _ = own
    runs._record(home, runs.log(home)[-1] | row)
    dashboard.write(home)
    with pytest.raises(SidonError, match=text):
        publish.publish(home)


@pytest.mark.parametrize("name", ["rules", "money", "balances"])
def test_newer_data_needs_a_refresh(own, name):
    home, _ = own
    publish.publish(home)
    home.save(name, {**home.load(name), "new": []} if name != "balances" else [*home.load(name), {"account": "x", "date": "2031-01-01", "amount": 1}])
    for anyway in (False, True):
        with pytest.raises(SidonError, match="newer than the page"):
            publish.publish(home, anyway=anyway)


def test_a_timing_difference_and_a_missing_file_do_not_stop_it(own):
    home, _ = own
    items = [compare._item("a", "2031-06", compare.TIMING, 900, "A payment is on its way."), compare._item("b", "2031-06", compare.MISSING, 900, "A statement is not there.")]
    write_json(home.data / "comparison.json", {**read_json(home.data / "comparison.json"), "items": items})
    dashboard.write(home)
    assert publish.publish(home).exists()
