# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Lock the dashboard and put it in `docs/`, the folder that GitHub Pages can publish."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
from html.parser import HTMLParser
from pathlib import Path

from . import NOTICE, SOURCE, app, crypt, dashboard, design, guard, passcode, runs
from .home import Home, SidonError, repo_root, write_text

ASSETS = Path(__file__).parent / "assets"


class _Scripts(HTMLParser):
    """The text of each script in a page. The data block has an `id`, so it is not a script that runs."""

    def __init__(self, page: str) -> None:
        super().__init__()
        self.found: list[str] = []
        self.inside = False
        self.feed(page)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.inside = tag == "script" and not attrs
        if self.inside:
            self.found.append("")

    def handle_endtag(self, tag: str) -> None:
        self.inside = False

    def handle_data(self, data: str) -> None:
        if self.inside:
            self.found[-1] += data


def lock(html: str, digits: str, code: str) -> str:
    if dashboard.PLAIN_MARK not in html:
        raise SidonError("This file is not a Sidon dashboard.")
    salt = os.urandom(16)
    data = crypt.seal(crypt.derive(digits, code, salt), html.encode(), b"page")
    page = (ASSETS / "lock.html").read_text(encoding="utf-8")
    for key, value in {
        "SALT": base64.b64encode(salt).decode(), "ROUNDS": str(crypt.ITERATIONS),
        "DATA": base64.b64encode(data).decode(), "DIGITS": str(passcode.DIGITS),
        "CODE_LENGTH": str(passcode.CODE_LENGTH), "CODE_LETTERS": passcode.CODE_LETTERS,
        "MARK": dashboard.MARK, "DESIGN": design.css(), "THEME": design.theme().strip(), "NOTICE": NOTICE, "SOURCE": SOURCE, "TOUCH": (ASSETS / "touch.js").read_text(encoding="utf-8"),
    }.items():  # fmt: skip
        page = page.replace("{{" + key + "}}", value)
    # The browser runs only the scripts of Sidon: those of the lock screen and those of the dashboard. They come from
    # the files of Sidon, never from the finished dashboard. So a script that hides in the text of a statement does not run.
    scripts = sorted({*_Scripts(page).found, *dashboard.scripts()})
    marks = (base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() for s in scripts)
    return page.replace("{{SCRIPTS}}", " ".join(f"'sha256-{m}'" for m in marks))


def unlock(page: str, digits: str, code: str) -> str:
    found = re.search(r'<script id="sealed"[^>]*data-salt="([^"]+)" data-rounds="(\d+)">([^<]+)</script>', page)
    if not found:
        raise SidonError("This page is not locked.")
    key = crypt.derive(digits, code, base64.b64decode(found[1]), int(found[2]))
    return crypt.unseal(key, base64.b64decode(found[3]), b"page").decode()


def ready(home: Home, anyway: bool = False) -> None:
    """Stop when the page is old, or when its numbers have an open error. `anyway`: the user wants the page with the error on it."""
    if runs.old_page(home):
        raise SidonError("Nothing was published: your data is newer than the page. Run `sidon refresh` first.")
    if (wrong := runs.errors(home)) and not anyway:
        more = f" There {'is' if len(wrong) == 2 else 'are'} {len(wrong) - 1} more." if len(wrong) > 1 else ""
        raise SidonError(f"Nothing was published, because an error is open: {wrong[0]}{more} Tell the user, and correct it with the skill `reconcile`. "
                         "If the user says \"publish it anyway\", run the same command with `--anyway`. The page then shows the error.")  # fmt: skip


def publish(home: Home, target: Path | None = None, anyway: bool = False) -> Path:
    """Write the locked page into `docs/`, or into `target`: another repository for the page only."""
    if not home.dashboard.exists():
        raise SidonError("There is no dashboard yet. Run `sidon refresh`.")
    digits, code = passcode.get(home)
    html = app.without_card(home.dashboard.read_text(encoding="utf-8"))
    if NOTICE not in html:  # The locked page would stop the scripts of another version.
        raise SidonError("Another version of Sidon made this dashboard. Run `sidon refresh` first.")
    ready(home, anyway)
    page = lock(html, digits, code)
    if unlock(page, digits, code) != html:
        raise SidonError("The locked page does not open again. Nothing was published.")
    if why := guard.check("docs/index.html", page.encode(), (digits, code)):
        raise SidonError(f"Nothing was published: {why}.")
    docs = target.expanduser().resolve() if target else repo_root() / "docs"
    if target:
        known = {Path(n).name for n in guard.PUBLISHED} | {".git", "README.md", "CNAME", ".DS_Store"}
        extra = sorted(p.name for p in docs.iterdir() if p.name not in known) if docs.is_dir() else []
        if extra or docs == home.path or home.path in docs.parents or (docs.exists() and not docs.is_dir()):
            raise SidonError("That folder must hold the locked page and nothing else." + (f" It also has: {', '.join(extra)}." if extra else ""))
    version = hashlib.sha256(page.encode()).hexdigest()[:16]
    write_text(docs / "index.html", page)
    write_text(docs / "sw.js", (ASSETS / "sw.js").read_text(encoding="utf-8").replace("{{VERSION}}", version))
    write_text(docs / "robots.txt", "User-agent: *\nDisallow: /\n")
    write_text(docs / ".nojekyll", "")
    write_text(docs / "manifest.json", json.dumps({
        "id": "./", "name": "Sidon", "short_name": "Sidon", "start_url": "./", "scope": "./", "display": "standalone",
        "background_color": design.values()["--bg"], "theme_color": design.values()["--bg"],
        "icons": [{"src": f"icon-{n}.png", "sizes": f"{n}x{n}", "type": "image/png", "purpose": use} for use in ("any", "maskable") for n in (192, 512)],
    }, indent=1) + "\n")  # fmt: skip
    for icon in ("icon-180.png", "icon-192.png", "icon-512.png"):
        shutil.copyfile(ASSETS / icon, docs / icon)
    return docs / "index.html"
