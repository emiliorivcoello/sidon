# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Face ID and hidden amounts, in a real browser with a pretend face. The tests skip on a computer without node or Playwright."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from test_lock_page import _browser, _serve

from sidon import publish
from sidon.home import Home

CODE, DIGITS, NEW = "fake" * 6, "2718281830", "3141592650"

SCRIPT = r"""
const { chromium } = require("playwright");
const [, , base, plain, code, digits, later, shots] = process.argv;
const out = { errors: [] };
(async () => {
  const browser = await chromium.launch();
  const phone = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };
  const fresh = async (prf) => {
    const c = await browser.newContext(phone), p = await c.newPage(); c.setDefaultTimeout(15000);
    p.on("pageerror", (e) => out.errors.push(String(e)));
    const cdp = await c.newCDPSession(p); await cdp.send("WebAuthn.enable");
    const face = prf === null ? null : (await cdp.send("WebAuthn.addVirtualAuthenticator", { options: { protocol: "ctap2", ctap2Version: "ctap2_1", transport: "internal", hasResidentKey: true, hasUserVerification: true, hasPrf: prf, isUserVerified: true, automaticPresenceSimulation: true } })).authenticatorId;
    return [c, p, async (good) => cdp.send("WebAuthn.setUserVerified", { authenticatorId: face, isUserVerified: good })];
  };
  const tap = async (p, text, pad) => { for (const d of text) await p.locator((pad || "#pad") + " button", { hasText: new RegExp("^" + d) }).tap(); };
  const see = (p, s) => p.locator(s).isVisible();
  const opened = (p) => p.waitForSelector("[data-tab=overview]");
  const stored = (p) => p.evaluate(() => Object.fromEntries(Object.entries(localStorage).map(([k, v]) => [k.split(":")[0], v])));
  const amounts = (p) => p.evaluate(() => (document.querySelector("main").innerText.match(/\d[\d,]*\.\d\d|\d%/g) || []).length + [...document.querySelectorAll(".hit")].filter((h) => /\d\.\d\d/.test(h.getAttribute("aria-label"))).length);

  // 1. Say yes to the offer. The next visit opens without the passcode.
  let [c, p, face] = await fresh(true);
  await p.goto(base + "#code=" + code); await tap(p, digits);
  await p.waitForSelector("#offer:not([hidden])");
  out.offer = [await p.textContent("#offername"), await see(p, "#keys"), await see(p, "[data-tab=overview]")];
  await p.screenshot({ path: shots + "/offer.png" });
  await p.tap("#offeryes"); await opened(p);
  out.stored = await stored(p);
  await p.reload(); await opened(p);
  out.second_visit = await p.textContent("h1");
  await p.tap("#eye"); await p.waitForFunction(() => document.documentElement.classList.contains("secret"));
  await p.tap("#eye"); await p.waitForFunction(() => !document.documentElement.classList.contains("secret"));
  out.shown_with_face = (await amounts(p)) > 0;

  // 2. The user changes the passcode. The old one behind the face opens nothing.
  await p.goto(base + "new/#code=" + code); await p.waitForSelector("#keys:not([hidden])");
  await p.evaluate(() => { const old = Object.entries(localStorage).find(([k]) => k.startsWith("sidon-face:")); localStorage.setItem("sidon-face:/new/", old[1]); });
  await p.reload(); await p.waitForFunction(() => document.getElementById("say").textContent.startsWith("Your passcode changed"));
  await tap(p, later); await p.waitForSelector("#offer:not([hidden])"); await p.tap("#offerno"); await opened(p);
  out.after_change = await stored(p);

  // 3. Turn it on and off at the end of the page.
  await p.waitForSelector("#face"); out.footer = [await p.textContent("#face")];
  await p.tap("#face"); await p.waitForFunction(() => document.getElementById("face").textContent.startsWith("Turn off")); out.footer.push(await p.textContent("#face"));
  await p.tap("#face"); out.footer.push(await p.textContent("#face"));

  // 4. The wrong face opens nothing, and the passcode still works.
  await p.goto(base); await opened(p);
  await face(false); await p.reload(); await p.waitForSelector("#keys:not([hidden])");
  await p.waitForFunction(() => !document.getElementById("lock").classList.contains("busy"));
  out.wrong_face = [await see(p, "[data-tab=overview]"), await p.textContent("#say"), await see(p, "#pad .facekey svg")];
  await p.screenshot({ path: shots + "/lock-face.png" });
  await p.tap("#pad .facekey"); await p.waitForFunction(() => document.getElementById("say").textContent);
  out.wrong_face_again = await p.textContent("#say");
  await tap(p, digits); await opened(p);

  // 5. Hide the amounts. They stay hidden after a reload, and the wrong face does not show them.
  out.before = await amounts(p);
  await p.tap("#eye");
  out.hidden = [await amounts(p), await p.getAttribute("#eye", "aria-label")];
  await p.screenshot({ path: shots + "/hidden.png" });
  await p.reload(); await tap(p, digits); await opened(p);
  out.hidden_after_reload = await amounts(p);
  for (const tab of ["cash", "spending", "worth", "portfolio"]) { await p.tap(`[data-pick-tab=${tab}]`); out["hidden_" + tab] = await amounts(p); }
  await p.tap("[data-pick-tab=overview]"); await p.locator("[data-tab=overview] .all:visible").tap(); out.hidden_analysis = await amounts(p);
  await p.tap("#eye"); await p.waitForSelector("#pin");
  await p.screenshot({ path: shots + "/pin.png" });
  await tap(p, "1111111111", "#pin .pad"); await p.waitForFunction(() => document.querySelector("#pin p").textContent);
  out.wrong_pin = [await p.textContent("#pin p"), await amounts(p)];
  await tap(p, digits, "#pin .pad"); await p.waitForSelector("#pin", { state: "detached" });
  out.shown_with_passcode = (await amounts(p)) > 0;
  await c.close();

  // 6. A device whose passkeys give no secret key: Sidon says so, and nothing is stored.
  [c, p] = await fresh(false);
  await p.goto(base + "#code=" + code); await tap(p, digits); await p.waitForSelector("#offer:not([hidden])");
  await p.tap("#offeryes"); await p.waitForFunction(() => document.getElementById("offersay").textContent);
  out.no_key = [await p.textContent("#offersay"), "sidon-face" in await stored(p)];
  await p.tap("#offerno"); await opened(p); await p.reload(); await tap(p, digits); await opened(p);
  out.not_asked_again = await stored(p);
  await c.close();

  // 7. The file on the computer has no lock, so 1 click shows the amounts again.
  [c, p] = await fresh(null);
  await p.goto("file://" + plain); await p.tap("#eye"); out.plain = [await amounts(p)];
  await p.reload(); out.plain.push(await amounts(p)); await p.tap("#eye"); out.plain.push((await amounts(p)) > 0, await p.locator("#face").count());
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(String(e.stack), JSON.stringify(out)); process.exit(1); });
"""


@pytest.fixture(scope="module")
def seen(tmp_path_factory: pytest.TempPathFactory, demo_once: Path) -> dict:
    if not _browser():
        pytest.skip("node with Playwright is missing")
    folder = tmp_path_factory.mktemp("face")
    home, site = Home(demo_once), folder / "site"
    for digits, target in ((DIGITS, site), (NEW, site / "new")):
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("SIDON_PASSCODE", digits)
            patch.setenv("SIDON_SETUP_CODE", CODE)
            publish.publish(home, folder / target.name)
    shutil.copytree(folder / "new", site / "new", dirs_exist_ok=True)
    server, base = _serve(site)
    script, shots = folder / "check.js", folder / "shots"
    script.write_text(SCRIPT)
    shots.mkdir()
    done = subprocess.run(["node", str(script), base.replace("127.0.0.1", "localhost"), str(home.dashboard), CODE, DIGITS, NEW, str(shots)], capture_output=True, text=True, timeout=180)
    server.shutdown()
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_face_opens_the_page(seen):
    assert seen["offer"] == ["Open Sidon with fingerprint or face?", False, False]
    assert seen["second_visit"] == "June 2031" and seen["errors"] == []


def test_the_passcode_is_never_readable_on_the_device(seen):
    assert set(seen["stored"]) == {"sidon-setup-code", "sidon-face"}
    assert set(json.loads(seen["stored"]["sidon-face"])) == {"id", "salt", "iv", "data"}
    assert DIGITS not in json.dumps(seen["stored"])


def test_the_wrong_face_opens_nothing(seen):
    assert seen["wrong_face"] == [False, "", True]
    assert seen["wrong_face_again"] == "This did not work. Type your passcode."


def test_hidden_amounts(seen):
    assert seen["before"] > 50
    assert seen["hidden"] == [0, "Show amounts"] and seen["hidden_after_reload"] == 0
    assert [seen[f"hidden_{t}"] for t in ("cash", "spending", "worth", "portfolio", "analysis")] == [0] * 5
    assert seen["wrong_pin"] == ["Wrong passcode", 0]
    assert seen["shown_with_passcode"] and seen["shown_with_face"]


def test_a_new_passcode_ends_the_old_face(seen):
    assert "sidon-no-face" in seen["after_change"]


def test_on_and_off(seen):
    assert seen["footer"] == ["Open Sidon with fingerprint or face", "Turn off fingerprint or face", "Open Sidon with fingerprint or face"]


def test_a_device_without_a_secret_key(seen):
    assert seen["no_key"] == ["This did not work. Try again, or press \u201cNot now\u201d.", False]
    assert set(seen["not_asked_again"]) == {"sidon-setup-code", "sidon-no-face"}


def test_the_file_on_the_computer(seen):
    assert seen["plain"] == [0, 0, True, 0]
