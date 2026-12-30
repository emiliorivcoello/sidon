# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The opening of the page, the logo that stays, and the small tap for the finger, all in a real browser with the demo."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from test_lock_page import _browser, _serve

from sidon import dashboard, publish
from sidon.home import Home

CODE, DIGITS = "fake" * 6, "2718281830"

SCRIPT = r"""
const { chromium } = require("playwright");
const [, , base, plain, code, digits] = process.argv;
const out = {}, errors = [];
(async () => {
  const browser = await chromium.launch();
  const phone = { viewport: { width: 390, height: 760 }, hasTouch: true, isMobile: true };
  const fresh = async (options, before) => {
    const c = await browser.newContext({ ...phone, ...options }); c.setDefaultTimeout(15000);
    if (before) await c.addInitScript(before);
    const p = await c.newPage(); p.on("pageerror", (e) => errors.push(String(e))); return p;
  };
  const tap = async (p, text) => { for (const d of text) await p.locator("#pad button", { hasText: new RegExp("^" + d) }).tap({ force: true }); };
  const classes = (p) => p.evaluate(() => [document.querySelector("#lock") ? document.querySelector("#lock").className : "", document.documentElement.className]);

  // 1. The mark, the keys, the mark that fills, the name, and the logo in its corner. The page writes down each step.
  let p = await fresh({}, () => {
    window.steps = [];
    let last = "";
    const look = () => {
      const lock = document.querySelector("#lock"), box = document.querySelector(".opening");
      let now = "";
      if (box) {
        const clip = /inset\(0(?:px|%)? ([\d.]+)%/.exec(getComputedStyle(box.querySelector(".logo:not(.pale)")).clipPath), hidden = clip ? +clip[1] : 0;
        const x = box.querySelector(".pale").getBoundingClientRect(), main = +getComputedStyle(document.querySelector("main")).opacity;
        now = hidden > 81 ? "fills" : hidden > 0 ? "name" : x.width < 296 ? "goes" : "whole";
        window.end = [x.left, x.top, x.width, x.height];
        if (now === "fills" && main) window.early = true;
      } else if (lock) {
        now = lock.classList.contains("leave") ? "leaves" : lock.classList.contains("hello") ? "hello" : "keys";
      } else if (document.querySelector(".brand")) now = "open";
      if (now && now !== last) window.steps.push(last = now);
      requestAnimationFrame(look);
    };
    requestAnimationFrame(look);
  });
  await p.goto(base + "#code=" + code);
  // The key 5 lies under the mark now. A finger must reach it.
  const five = await p.locator("#pad button", { hasText: /^5/ }).boundingBox(); await p.touchscreen.tap(five.x + 38, five.y + 38);
  out.at_once = await p.evaluate(() => [document.querySelectorAll("#dots i.on").length, document.querySelector("#lock").className]);
  await p.evaluate(() => document.querySelector("#pad button:last-child").click());
  await p.waitForFunction(() => window.steps.at(-1) === "keys");
  await tap(p, digits);
  await p.waitForFunction(() => window.steps.at(-1) === "open");
  out.steps = await p.evaluate(() => window.steps); out.early = await p.evaluate(() => !!window.early);
  const place = () => p.evaluate(() => { const r = document.querySelector(".brand .logo").getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; });
  const real = await place(), end = await p.evaluate(() => window.end);
  out.lands = Math.max(...real.map((v, i) => Math.abs(v - end[i])));
  out.corner = real;
  out.after = [await classes(p), await p.locator(".opening").count(), await p.evaluate(() => getComputedStyle(document.querySelector("main")).opacity)];
  out.first = await p.evaluate(() => [document.querySelector("nav [aria-pressed=true]").textContent, document.querySelector("[data-tab]:not([hidden])").dataset.tab, !!document.querySelector("nav button svg .aleph")]);
  await p.evaluate(() => scrollTo(0, 700)); await p.waitForTimeout(100);
  out.stays = await place();
  out.above = await p.evaluate(() => { const l = document.querySelector(".brand .logo").getBoundingClientRect(), t = document.querySelector("#title").getBoundingClientRect(); return t.top - l.bottom; });
  await p.context().close();

  // 2. A press ends it. Less motion on the device ends it before it starts.
  p = await fresh();
  await p.goto(base + "#code=" + code); await tap(p, digits); await p.waitForSelector(".opening", { state: "attached" });
  await p.touchscreen.tap(200, 730);
  out.skip = await p.evaluate(() => [document.querySelectorAll(".opening").length, document.documentElement.classList.contains("opens"), document.querySelector("nav [aria-pressed=true]").textContent]);
  await p.context().close();
  p = await fresh({ reducedMotion: "reduce" });
  await p.goto(base + "#code=" + code); out.calm = [(await classes(p))[0]];
  await tap(p, digits); await p.waitForSelector(".brand"); out.calm.push(await p.locator(".opening").count(), await p.locator(".brand .logo").isVisible());
  await p.context().close();

  // 3. The file on the computer: 1 time in each tab of the browser.
  p = await fresh({ viewport: { width: 1200, height: 800 }, hasTouch: false, isMobile: false });
  await p.goto("file://" + plain); out.file = [await p.locator(".opening").count()];
  await p.waitForSelector(".opening", { state: "detached" }); await p.reload(); out.file.push(await p.locator(".opening").count());
  await p.context().close();

  // 4. The small tap. `count` says how many there were. Each press must give 1, and do its work 1 time.
  const presses = async (p, count) => {
    const got = {}, press = async (name, act, seen) => { const was = await count(p); await act(); await p.waitForTimeout(30); got[name] = [await count(p) - was, seen ? await seen() : null]; };
    await p.goto(base + "#code=" + code); await p.waitForFunction(() => document.querySelector("#lock").className === "");
    await press("key", () => tap(p, "2"), () => p.locator("#dots i.on").count());
    await tap(p, digits.slice(1)); await p.waitForSelector(".opening", { state: "detached" }); await p.waitForSelector(".brand");
    const month = () => p.textContent("#title");
    await press("tab", () => p.tap("[data-pick-tab=spending]"), () => p.locator("[data-tab=spending]").isVisible());
    const open = () => p.evaluate(() => document.querySelectorAll("details[open]").length);
    await press("category", () => p.locator("[data-tab=spending] [data-month]:not([hidden]) summary").first().tap(), open);
    await press("category again", () => p.locator("[data-tab=spending] [data-month]:not([hidden]) summary").first().tap(), open);
    const now = await month();
    await press("step", () => p.tap("[data-step='-1']"), async () => (await month()) !== now);
    await press("month", () => p.locator("[data-pick-month]").last().tap(), async () => (await p.locator("[data-pick-month]").last().getAttribute("aria-pressed")));
    await press("off", () => p.locator("[data-step='1']").tap({ force: true }), month);
    await press("eye", () => p.tap("#eye"), () => p.getAttribute("#eye", "aria-pressed"));
    await press("chart", async () => { await p.tap("[data-pick-tab=overview]"); await p.locator("[data-tab=overview] [data-month]:not([hidden]) .chart").first().tap(); }, () => p.locator("#tip").isVisible());
    await press("dialog", async () => { await p.tap("#eye"); await p.locator("#pin button", { hasText: "7" }).tap(); }, () => p.locator("#pin .dots i.on").count());
    await p.context().close();
    return got;
  };
  p = await fresh({}, () => { window.taps = window.taps || 0; Object.defineProperty(Navigator.prototype, "vibrate", { value: () => { window.taps += 1; return true; } }); });
  out.android = await presses(p, (p) => p.evaluate(() => window.taps));
  // This browser has no switch, so the test counts how often the hidden switch gets a real press.
  p = await fresh({}, () => {
    delete Navigator.prototype.vibrate; Object.defineProperty(HTMLInputElement.prototype, "switch", { value: true }); window.taps = window.taps || 0;
    const listen = document.addEventListener.bind(document), put = () => listen("click", (e) => { if (e.target.id === "tick" && e.isTrusted) window.taps += 1; }, true);
    const real = document.open.bind(document); document.open = (...a) => { const r = real(...a); put(); return r; }; put();
  });
  out.iphone = await presses(p, (p) => p.evaluate(() => window.taps));
  p = await fresh({}, () => { delete Navigator.prototype.vibrate; });
  out.neither = await presses(p, (p) => p.locator("#tick, .tick").count());
  out.errors = errors;
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(String(e.stack), JSON.stringify(out)); process.exit(1); });
"""


@pytest.fixture(scope="module")
def seen(tmp_path_factory: pytest.TempPathFactory, demo_once: Path) -> dict:
    if not _browser():
        pytest.skip("node with Playwright is missing")
    folder = tmp_path_factory.mktemp("opening")
    home = Home(folder / "my")
    shutil.copytree(demo_once, home.path)
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SIDON_PASSCODE", DIGITS)
        patch.setenv("SIDON_SETUP_CODE", CODE)
        publish.publish(home, folder / "site")
    server, base = _serve(folder / "site")
    script = folder / "check.js"
    script.write_text(SCRIPT)
    done = subprocess.run(["node", str(script), base, str(home.dashboard), CODE, DIGITS], capture_output=True, text=True, timeout=180)
    server.shutdown()
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_order_of_the_opening(seen):
    assert seen["steps"] == ["hello", "keys", "leaves", "fills", "name", "whole", "goes", "open"]
    assert not seen["early"], "the page behind it must wait"
    assert seen["at_once"] == [1, "hello"], "the keys work from the first moment"
    assert seen["errors"] == []


def test_the_logo_lands_in_the_corner_and_stays(seen):
    left, top, wide, _ = seen["corner"]
    assert left < 30 and top < 30 and wide > 60 and seen["lands"] < 1
    assert seen["after"] == [["", "js"], 0, "1"]
    assert seen["stays"] == seen["corner"] and 0 <= seen["above"] < 40


def test_the_overview_comes_first_with_the_mark(seen):
    assert seen["first"] == ["Overview", "overview", True]
    assert dashboard.MARK.count("<") == 3 and "{{" not in dashboard.MARK


def test_a_press_or_less_motion_ends_the_opening(seen):
    assert seen["skip"] == [0, False, "Overview"], "the press must not reach the page behind"
    assert seen["calm"] == ["", 0, True]


def test_the_file_on_the_computer_opens_1_time(seen):
    assert seen["file"] == [1, 0]


def test_each_press_gives_1_small_tap(seen):
    last = seen["neither"]["off"][1]
    done = {"key": 1, "tab": True, "category": 1, "category again": 0, "step": True, "month": "true", "off": last, "eye": "true", "chart": True, "dialog": 1}
    twice = {"chart", "dialog"}  # These 2 steps press 2 things.
    for phone in ("android", "iphone"):
        assert seen[phone] == {k: [0 if k == "off" else 2 if k in twice else 1, v] for k, v in done.items()}, phone
    assert seen["neither"] == {k: [0, v] for k, v in done.items()}
