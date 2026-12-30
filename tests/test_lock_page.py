# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The published page in a real browser. The tests skip on a computer without node or Playwright."""

from __future__ import annotations

import http.server
import json
import shutil
import subprocess
import threading
from functools import partial
from pathlib import Path

import pytest

from sidon import NOTICE, dashboard, publish, runs
from sidon.home import Home, write_text

ASSETS = Path(publish.__file__).parent / "assets"
CODE, DIGITS = "fake" * 6, "2718281830"
OTHER = "test" * 6
#: Text that must never be readable outside the open page.
DEMO_TEXT = "Demo Noodle Bar 41.50"

# A small dashboard with the real script. The 4 lines at the end stand for a text from a statement that tries to run.
PAGE = """<!DOCTYPE html>
<!-- %s -->
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="generator" content="%s">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sidon</title></head>
<body><main><h1 id="title">Dashboard</h1><button data-step="-1">Back</button><button data-step="1">Next</button>
<div class="months"><button data-pick-month="2031-06" data-name="June 2031" aria-pressed="true">June</button></div>
<section data-tab="overview"><div data-month="2031-06" id="one">%s</div></section>
<section data-tab="check"><div data-month="2031-06" id="two">Both systems agree</div></section>
<nav><div><button data-pick-tab="overview">Overview</button><button data-pick-tab="check">Check</button></div></nav></main>
<script>%s</script>
<script >window.hacked = 1</script>
<script>window.hacked = 3</script>
<img src="data:," onerror="window.hacked = 2">
<img src="%s">
</body>
</html>
"""

SCRIPT = r"""
const { chromium } = require("playwright");
const [, , base, code, other, digits, shots, secret] = process.argv;
const out = {};
(async () => {
  const browser = await chromium.launch();
  const phone = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };
  const fresh = async (options) => { const c = await browser.newContext(options || phone); c.setDefaultTimeout(15000); return [c, await c.newPage()]; };
  const see = (p, s) => p.locator(s).isVisible();
  const tap = async (p, text) => { for (const d of text) await p.locator("#pad button", { hasText: new RegExp("^" + d) }).tap(); };
  const opened = (p) => p.waitForSelector("#one");
  const said = (p, text) => p.waitForFunction((t) => document.getElementById("say").textContent.startsWith(t), text);
  const stored = (p) => p.evaluate(() => Object.values(localStorage));
  const hide = (p, now) => p.evaluate((h) => {
    Object.defineProperty(document, "hidden", { configurable: true, get: () => h });
    document.dispatchEvent(new Event("visibilitychange"));
  }, now);

  // 1. A new device, a phone.
  let [c, p] = await fresh();
  const errors = [];
  p.on("pageerror", (e) => errors.push(String(e)));
  await p.goto(base);
  out.new_device = [await see(p, "#code"), await see(p, "#keys"), await see(p, "#codeback")];
  await p.screenshot({ path: shots + "/1-new-device.png" });
  out.wrong_codes = [];
  for (const wrong of ["short", code + "x", "0".repeat(24), ""]) {
    await p.fill("#codebox", wrong); await p.tap("#codego");
    out.wrong_codes.push([await p.textContent("#codesay"), await see(p, "#keys"), (await stored(p)).length]);
  }
  await p.fill("#codebox", " " + code.toUpperCase().match(/.{6}/g).join(" - ") + "\n"); await p.tap("#codego");
  out.after_code = [await see(p, "#code"), await see(p, "#keys")];
  out.empty_delete = await see(p, "#pad button:last-child");
  await tap(p, "123");
  out.dots = await p.locator("#dots i.on").count();
  await p.screenshot({ path: shots + "/2-lock.png" });
  await p.locator("#pad button", { hasText: "Delete" }).tap();
  out.dots_after_delete = await p.locator("#dots i.on").count();
  await tap(p, "45678901"); await said(p, "Wrong passcode");
  out.after_wrong = [await p.locator("#dots i.on").count(), await see(p, "#one")];
  await tap(p, digits); await opened(p);
  out.after_right = await p.textContent("#one");
  await p.locator("[data-pick-tab=check]").tap();
  out.tabs = [await see(p, "#one"), await see(p, "#two")];
  await p.waitForTimeout(200);
  out.hacked = await p.evaluate(() => window.hacked || 0);
  out.fetch_blocked = await p.evaluate((u) => fetch(u).then(() => false, () => true), base + "manifest.json");
  out.head = await p.evaluate(() => ["link[rel=manifest]", "meta[http-equiv]", "link[rel=apple-touch-icon]", "meta[name=apple-mobile-web-app-capable]"].map((s) => !!document.querySelector(s)));
  out.stored = await stored(p);
  out.other_storage = await p.evaluate(async () => [sessionStorage.length, (await indexedDB.databases()).length, document.cookie, name, history.state]);
  await p.screenshot({ path: shots + "/3-open.png" });

  // 2. Locks again: after a reload, after the page was hidden, and after the back button.
  await p.reload(); await p.waitForSelector("#keys:not([hidden])");
  out.after_reload = (await p.content()).includes(secret);
  await tap(p, digits); await opened(p);
  await hide(p, true);
  out.while_hidden = await p.evaluate((t) => document.documentElement.outerHTML.includes(t), secret);
  await Promise.all([p.waitForNavigation(), hide(p, false)]); await p.waitForSelector("#keys:not([hidden])");
  out.after_hidden = (await p.content()).includes(secret);
  await tap(p, digits); await opened(p);
  await p.goto(base + "robots.txt"); await p.goBack(); await p.waitForSelector("#keys:not([hidden])");
  out.after_back = (await p.content()).includes(secret);

  // 3. Without a connection. The saved files hold no readable data.
  await p.evaluate(() => navigator.serviceWorker.ready);
  await p.waitForFunction(async () => { const k = await caches.keys(); return k.length === 1 && (await (await caches.open(k[0])).keys()).length >= 6; });
  out.cached = await p.evaluate(async (t) => {
    let found = [];
    for (const k of await caches.keys()) for (const r of await (await caches.open(k)).keys())
      found.push([new URL(r.url).pathname, (await (await caches.match(r)).text()).includes(t)]);
    return found;
  }, secret);
  await c.setOffline(true); await p.reload(); await p.waitForSelector("#keys:not([hidden])");
  await tap(p, digits); await opened(p);
  out.offline = await p.textContent("#one");
  out.errors = errors;
  await c.close();

  // 4. The private link, and the keyboard of a computer.
  [c, p] = await fresh({ viewport: { width: 1280, height: 800 } });
  await p.goto(base + "#code=" + code);
  out.link = [p.url(), await see(p, "#keys"), await p.evaluate(() => history.length)];
  await p.keyboard.press("Control+5"); await p.keyboard.type("27x"); await p.keyboard.press("Backspace");
  out.keyboard_dots = await p.locator("#dots i.on").count();
  await p.screenshot({ path: shots + "/4-computer.png" });
  await p.keyboard.type(digits.slice(1)); await opened(p);
  out.keyboard = await p.textContent("#one");
  // A link in a tab that is open already.
  await Promise.all([p.waitForNavigation({ waitUntil: "load" }), p.evaluate((h) => { location.hash = h; }, "#code=" + other)]);
  await p.waitForSelector("#keys:not([hidden])");
  out.wrong_link = [p.url(), await stored(p)];
  await p.keyboard.type(digits); await said(p, "Wrong passcode");
  await p.reload(); await p.keyboard.type(digits); await opened(p);
  out.after_wrong_link = await stored(p);
  // "New code" has a way back.
  await p.reload(); await p.locator("#pad button", { hasText: "New code" }).click();
  out.back_button = await see(p, "#codeback");
  await p.click("#codeback");
  out.after_back_button = await see(p, "#keys");
  await c.close();

  // 5. Every key is on the screen, whole and big enough, on small and wide phones.
  out.sizes = {};
  for (const [w, h] of [[320, 568], [320, 480], [390, 844], [568, 320], [667, 331], [844, 390], [568, 232]]) {
    [c, p] = await fresh({ ...phone, viewport: { width: w, height: h } });
    await p.goto(base + "#code=" + code); await p.waitForFunction(() => document.querySelector("#lock").className === "");  // The mark moves first.
    out.sizes[w + "x" + h] = await p.evaluate(() => {
      const box = [...document.querySelectorAll(".mark, #pad button, #keys h1, #dots, #say")].map((b) => b.getBoundingClientRect());
      const keys = [...document.querySelectorAll("#pad button")].map((b) => b.getBoundingClientRect());
      return { inside: box.every((b) => b.left >= 0 && b.top >= 0 && b.right <= innerWidth && b.bottom <= innerHeight),
        apart: keys.every((a, i) => keys.every((b, j) => i === j || a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top)),
        size: Math.min(...keys.map((b) => Math.min(b.width, b.height))), scroll: document.documentElement.scrollHeight > innerHeight + 1 };
    });
    await p.screenshot({ path: shots + "/size-" + w + "x" + h + ".png" });
    await c.close();
  }
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(String(e.stack), JSON.stringify(out)); process.exit(1); });
"""


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        self.server.__dict__.setdefault("asked", []).append(self.path)


def _serve(folder: Path) -> tuple[http.server.ThreadingHTTPServer, str]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}/"


def _browser() -> bool:
    ask = "require('fs').accessSync(require('playwright').chromium.executablePath())"
    return bool(shutil.which("node")) and subprocess.run(["node", "-e", ask], capture_output=True).returncode == 0


@pytest.fixture(scope="module")
def seen(tmp_path_factory: pytest.TempPathFactory) -> dict:
    if not _browser():
        pytest.skip("node with Playwright is missing")
    folder = tmp_path_factory.mktemp("lock")
    home, site = Home(folder / "my"), folder / "site"
    home.path.mkdir()
    (folder / "outside").mkdir()
    outside, outside_url = _serve(folder / "outside")
    html = PAGE % (NOTICE, dashboard.PLAIN_MARK, DEMO_TEXT, (ASSETS / "dashboard.js").read_text(encoding="utf-8"), outside_url)
    home.dashboard.write_text(html, encoding="utf-8")
    write_text(home.data / runs.PAGE, runs.shown(home))
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SIDON_PASSCODE", DIGITS)
        patch.setenv("SIDON_SETUP_CODE", CODE)
        publish.publish(home, site)
    server, base = _serve(site)
    script, shots = folder / "check.js", folder / "shots"
    script.write_text(SCRIPT)
    shots.mkdir()
    done = subprocess.run(["node", str(script), base, CODE, OTHER, DIGITS, str(shots), DEMO_TEXT], capture_output=True, text=True, timeout=180)
    server.shutdown()
    outside.shutdown()
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout) | {"base": base, "outside": vars(outside).get("asked", [])}


def test_new_device_asks_for_the_setup_code(seen):
    assert seen["new_device"] == [True, False, False]
    assert all(text.startswith("The setup code has 24") and not keys and not kept for text, keys, kept in seen["wrong_codes"])
    assert seen["after_code"] == [False, True]


def test_keypad(seen):
    assert not seen["empty_delete"]
    assert (seen["dots"], seen["dots_after_delete"]) == (3, 2)
    assert seen["after_wrong"] == [0, False]
    assert seen["after_right"] == DEMO_TEXT
    # Control+5 and the letter do nothing, and Backspace takes the last digit away.
    assert seen["keyboard_dots"] == 1 and seen["keyboard"] == DEMO_TEXT


def test_open_page_works_and_runs_only_its_own_script(seen):
    assert seen["tabs"] == [False, True]
    assert seen["hacked"] == 0 and seen["outside"] == [] and seen["fetch_blocked"]
    assert seen["head"] == [True] * 4
    assert seen["errors"] == []


def test_locks_again(seen):
    assert not any(seen[k] for k in ("after_reload", "while_hidden", "after_hidden", "after_back"))


def test_no_readable_copy_stays_in_the_browser(seen):
    assert seen["stored"] == [CODE]
    assert seen["other_storage"] == [0, 0, "", "", None]
    assert len(seen["cached"]) >= 6 and not any(readable for _, readable in seen["cached"])


def test_offline_after_the_first_visit(seen):
    assert seen["offline"] == DEMO_TEXT


def test_private_link(seen):
    assert seen["link"][:2] == [seen["base"], True]
    # A wrong link does not replace the code that works.
    assert seen["wrong_link"] == [seen["base"], [CODE]]
    assert seen["after_wrong_link"] == [CODE]
    assert seen["back_button"] and seen["after_back_button"]


def test_every_key_is_on_the_screen(seen):
    for size, found in seen["sizes"].items():
        assert found["inside"] and found["apart"] and not found["scroll"], (size, found)
        assert found["size"] >= 44, (size, found)
