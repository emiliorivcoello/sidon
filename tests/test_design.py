# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Sidon has 1 design. Every color, size, corner, space and speed of every screen comes from `assets/design.css`, and DESIGN.md explains it.

The first tests read the style of each screen. The last test opens the real screens in a browser and measures every element. It skips on a
computer without node or Playwright, and the checks of the public project always run it."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import CODE, PASSCODE

from sidon import design, publish
from sidon.home import Home

ROOT = Path(__file__).resolve().parents[1]
ASSETS = design.ASSETS
MODES = ("light", "dark")
Color = tuple[float, float, float]


def parts(color: str) -> tuple[Color, float]:
    if m := re.fullmatch(r"rgba\((\d+),(\d+),(\d+),([\d.]+)\)", color):
        return (int(m[1]), int(m[2]), int(m[3])), float(m[4])
    digits = color.lstrip("#")
    digits = digits if len(digits) == 6 else "".join(c * 2 for c in digits)
    return (int(digits[:2], 16), int(digits[2:4], 16), int(digits[4:], 16)), 1.0


def over(color: str, below: Color) -> Color:
    top, alpha = parts(color)
    return tuple(alpha * a + (1 - alpha) * b for a, b in zip(top, below, strict=True))  # type: ignore[return-value]


def light(color: Color) -> float:
    r, g, b = (v / 255 / 12.92 if v <= 10 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in color)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: Color, b: Color) -> float:
    high, low = sorted((light(a), light(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def grounds(mode: str) -> tuple[list[Color], list[Color]]:
    """Every ground that a text can have: the page with its soft light, and the glass of a card on it, at the strongest and the weakest spot."""
    v = design.values(mode)
    colors = lambda name: re.findall(r"#[0-9a-f]{3,6}|rgba\([^)]*\)", v[name])  # noqa: E731
    plain = parts(v["--bg"])[0]
    page = [plain, *(over(c, plain) for c in colors("--field"))]
    return page, [over(c, p) for c in colors("--glass") for p in page] + [parts(v["--card"])[0]]


@pytest.mark.parametrize("mode", MODES)
def test_every_text_is_easy_to_read(mode):
    """4.5 to 1 is the rule of WCAG AA for small text. It counts at the worst spot of the glass, also on a colored label."""
    v = design.values(mode)
    page, card = grounds(mode)
    color = lambda name: parts(v[name])[0]  # noqa: E731
    found = {(t, "page"): min(contrast(color(t), g) for g in page) for t in ("--text", "--text2", "--text3", "--active")}
    found |= {(t, "card"): min(contrast(color(t), g) for g in card) for t in ("--text", "--text2", "--text3", "--active", "--good", "--bad", "--warn")}
    washes = [("--good", "--good-wash"), ("--bad", "--bad-wash"), ("--warn", "--warn-wash"), ("--active", "--tint"), ("--text", "--warn-wash"), ("--text2", "--warn-wash"), ("--text2", "--bad-wash")]
    washes += [(t, w) for t in ("--text", "--text2", "--text3") for w in ("--wash", "--wash2")]
    found |= {(t, w): min(contrast(color(t), over(v[w], g)) for g in card) for t, w in washes}
    white = parts(v["--on-fill"])[0]
    found |= {("--on-fill", name): min(contrast(white, parts(c)[0]) for c in re.findall(r"#[0-9a-f]{3,6}", v[name])) for name in ("--fill", "--gloss", "--banner")}
    assert {k: round(n, 2) for k, n in found.items() if n < 4.5} == {}


@pytest.mark.parametrize("mode", MODES)
def test_every_mark_in_a_chart_is_easy_to_see(mode):
    v = design.values(mode)
    names = ["--up", "--down", "--put", *(f"--c{n}" for n in range(10))]
    assert {n: round(c, 2) for n in names if (c := min(contrast(parts(v[n])[0], g) for g in grounds(mode)[1])) < 3} == {}


# What the files say. No screen names a value of its own.


def bare(text: str) -> str:
    return re.sub(r"/\*.*?\*/", "", text, flags=re.S)


def styles() -> dict[str, str]:
    """Every place that has a style: the 3 style sheets, and each `style="..."` in a page or in the code that makes a page."""
    lock = (ASSETS / "lock.html").read_text(encoding="utf-8")
    out = {
        "dashboard.css": (ASSETS / "dashboard.css").read_text(encoding="utf-8"), "lock.html": lock.split("<style>")[1].split("</style>")[0].replace("{{DESIGN}}", ""),
        "style.css": (ROOT / "tools/guide/style.css").read_text(encoding="utf-8"),
    }  # fmt: skip
    for path in [*(ROOT / "src/sidon").rglob("*.py"), *ASSETS.glob("*.js"), ASSETS / "lock.html", *(ROOT / "tools/guide").glob("*.html"), ROOT / "tools/guide/render.js"]:
        text = path.read_text(encoding="utf-8")
        found = re.findall(r"""style=\\?["']([^"']*)["']?""", text) + re.findall(r"const style = [`']([^`']*)[`']", text) + re.findall(r'cssText = "([^"]*)"', text)
        out[f"{path.name}, in the page"] = ";".join(found)
    return {k: bare(v) for k, v in out.items() if v}


#: The names of colors that a style can use in place of a number. The words for "no color" are not in the list.
NAMED = r"(?<![\w-])(?:white|black|red|green|blue|yellow|orange|purple|pink|gr[ae]y|silver|gold|brown|teal|navy|violet|crimson|tomato)(?![\w-])"


def test_only_1_file_names_a_color():
    found = {}
    for place, text in styles().items():
        text = re.sub(r"(?:-webkit-)?mask(?:-image)?:[^;}]+", "", text)  # A mask has no color. Black only means "show this part".
        if bad := re.findall(rf"#[0-9a-fA-F]{{3,8}}(?![\w-])|(?:rgb|hsl|lab|lch|oklch|color)a?\([^)]*\)|{NAMED}", text):
            found[place] = bad
    assert found == {}


def each(text: str, names: str) -> list[tuple[str, str]]:
    return re.findall(rf"(?<![\w-])({names}):([^;}}\"]+)", text)


def test_every_size_of_text_comes_from_the_scale():
    for place, text in styles().items():
        for name, value in each(text, "font-size|font"):
            plain = value.strip()
            free = plain in ("inherit", ".92em") or "{size" in plain  # Code inside a text, and the sum in the ring, which follows the space.
            foot = place == "render.js, in the page" and plain.startswith("8px")  # The browser prints the foot of a PDF. It cannot read our values.
            assert free or foot or re.search(r"var\(--[tp]-\w+\)", plain) and not re.search(r"(?<![\w-])\d{2}px", plain), f"{place}: {name}:{value}"


def test_every_corner_and_every_speed_comes_from_the_list():
    for place, text in styles().items():
        for _, value in each(text, r"border(?:-\w+-\w+)?-radius"):
            rest = re.sub(r"var\(--r-\w+\)|\b0\b|inherit", "", value)
            assert not rest.strip() or value == "42px", f"{place}: border-radius:{value}"  # 42px: the drawn phone on the first page.
        for name, value in each(text, "transition|transition-duration|animation|animation-duration|transition-timing-function|animation-timing-function"):
            assert not re.search(r"(?<![\w.-])\d*\.?\d+m?s\b|cubic-bezier", value), f"{place}: {name}:{value}"


def test_every_space_is_a_step():
    steps = {0.0, *(float(s[:-2]) for s in design.values()["--steps"].split())}
    for place, text in styles().items():
        for name, value in each(text, r"(?:padding|margin|gap|row-gap|column-gap)(?:-(?:top|right|bottom|left))?"):
            simple = re.sub(r"(?:calc|max|min|env)\([^;]*\)", "", value)  # A sum follows the size of the screen, such as the room for the bar with the tabs.
            for number in re.findall(r"-?(\d*\.?\d+)px", simple):
                assert float(number) in steps, f"{place}: {name}:{value}"


def test_the_movement_of_the_script_is_the_same():
    v = design.values()
    curves = {re.sub(r"(?<!\d)0\.", ".", v[k]) for k in ("--fluid", "--rise", "--swift")}
    for path in (*ASSETS.glob("*.js"), ASSETS / "lock.html"):
        text = path.read_text(encoding="utf-8")
        assert set(re.findall(r"cubic-bezier\([^)]*\)", text)) <= curves, path.name
        for time in re.findall(r"duration: (\d+)", text):
            assert int(time) in (float(v["--move"][:-1]) * 1000, 1500), path.name  # 1500: the film with the logo.


def test_every_value_exists_and_every_value_is_used():
    known, everything = set(design.values("dark")), "\n".join(styles().values())
    code = "\n".join(p.read_text(encoding="utf-8") for p in [*(ROOT / "src/sidon").rglob("*.py"), *ASSETS.glob("*.js"), ROOT / "tools/build_guide.py"] if p.name != "design.py")
    here = {"--zero", "--long"} | set(re.findall(r"(--[\w-]+)[\"']?:", everything + code)) | set(re.findall(r'setProperty\("(--[\w-]+)"', code + (ASSETS / "lock.html").read_text(encoding="utf-8")))
    # The code puts "zero" and "long" together with the 2 lines.
    used = set(re.findall(r"var\((--[\w-]+)", everything + design.css()))
    assert used - known - here == set()
    also = {n for n in known if re.search(rf"[\"'(]{n}\b", code)} | {f"--c{n}" for n in range(10)} | {"--steps"}
    assert known - used - also == set()
    assert set(design.values()) == known  # Dark has no value that light does not have.


# What the document says.


def test_the_document_explains_every_value_and_every_part():
    text = (ROOT / "DESIGN.md").read_text(encoding="utf-8")
    said = set(re.findall(r"`(--[\w-]+)`", text))
    assert said - set(design.values()) == set(), "DESIGN.md explains a value that does not exist"
    assert set(design.values()) - said == set(), "DESIGN.md does not explain these values"
    css = bare((ASSETS / "dashboard.css").read_text(encoding="utf-8"))
    rules = set(re.findall(r"\.([a-z][\w-]*)(?=[^{}]*\{)", css))
    said = set(re.findall(r"`\.([a-z][\w-]*)`", text))
    assert (sorted(said - rules), sorted(rules - said)) == ([], []), "The list of parts in DESIGN.md is not the list of dashboard.css"
    made = "\n".join(p.read_text(encoding="utf-8") for p in [*(ROOT / "src/sidon").glob("*.py"), *ASSETS.glob("*.js")])
    assert [r for r in sorted(rules) if not re.search(rf"(?<![\w-]){r}(?![\w-])", made)] == [], "No page uses these rules"


# The other things that the user sees.


def test_the_logo_and_the_icon_have_the_color_of_the_brand():
    image = pytest.importorskip("PIL.Image")
    brand = design.values()["--brand"]
    for path in ASSETS.glob("*.svg"):
        assert set(re.findall(r"#[0-9a-f]{3,6}\b", path.read_text(encoding="utf-8").lower())) <= {brand, "#fff", "#ffffff"}, path.name
    for path in ASSETS.glob("*.png"):
        with image.open(path) as picture:
            colors = sorted(picture.convert("RGB").getcolors(1 << 20), reverse=True)
        assert {c for _, c in colors[:2]} == {parts(brand)[0], (255, 255, 255)}, path.name


def test_the_workbook_has_the_color_of_the_brand(demo_once):
    from openpyxl import load_workbook

    book = load_workbook(demo_once / "workbook.xlsx")
    looks = {(c.fill.fgColor.rgb[-6:], c.font.color.rgb[-6:]) for sheet in book for row in sheet.iter_rows() for c in row if c.fill.fill_type}
    assert looks == {(design.excel("--fill"), design.excel("--on-fill"))}


# The real screens. The browser says what each element looks like, and the test reads the real pixels behind each text.

LOOK = r"""
const { chromium } = require('playwright');
const [tokens, ...pages] = process.argv.slice(1).map((x, i) => i ? x : JSON.parse(x));
// In the page: what no value of the design explains, and the place and the color of each text.
const walk = tokens => {
  const bad = new Set(), texts = [], probe = document.body.appendChild(document.createElement('i')), root = getComputedStyle(document.documentElement);
  const seen = n => { probe.style.color = ''; probe.style.color = `var(${n})`; return getComputedStyle(probe).color; };
  const colors = new Set(tokens.colors.map(seen)), px = names => names.map(n => parseFloat(root.getPropertyValue(n)));
  const sizes = px(tokens.sizes), corners = px(tokens.corners), low = Math.min(...sizes), clear = c => c === 'rgba(0, 0, 0, 0)' || c === 'transparent' || c === 'none';
  probe.remove();
  // The bar with the tabs covers a part of the page, and a wide drawing on a phone is partly outside.
  const cover = [...document.querySelectorAll('nav')].filter(n => getComputedStyle(n).position === 'fixed').map(n => n.firstElementChild.getBoundingClientRect());
  const outside = (e, r) => { const box = e.closest('.wide-d, .scroll'), b = box && box.getBoundingClientRect(); return b && (r.left < b.left || r.right > b.right) || !e.closest('nav') && cover.some(c => r.bottom > c.top - 40 && r.top < c.bottom + 40); };
  const alpha = e => { let a = 1; for (; e; e = e.parentElement) a *= +getComputedStyle(e).opacity; return a; };
  for (const e of document.querySelectorAll('body, body *')) {
    if (!e.getClientRects().length || /^(SCRIPT|STYLE|BR|IMG|PICTURE|DEFS|SOURCE)$/i.test(e.tagName) || e.closest('defs, [aria-hidden=true] use')) continue;
    const s = getComputedStyle(e), who = `${e.tagName.toLowerCase()}.${e.getAttribute('class') || ''}`, say = (what, v) => bad.add(`${what} ${v} in ${who}`);
    if (s.visibility === 'hidden') continue;
    const mine = ['color', 'backgroundColor', ...['Top', 'Left', 'Right', 'Bottom'].filter(x => parseFloat(s[`border${x}Width`]) > 0).map(x => `border${x}Color`), ...(e instanceof SVGElement ? ['fill', 'stroke'] : [])];
    for (const p of mine) if (!clear(s[p]) && !colors.has(s[p]) && !/^url/.test(s[p]) && !(e instanceof SVGElement && p === 'fill' && s.fill === 'rgb(0, 0, 0)' && !e.closest('text'))) say(p, s[p]);
    if (!e.closest('svg')) for (const p of ['borderTopLeftRadius', 'borderBottomRightRadius']) if (!/%/.test(s[p]) && parseFloat(s[p]) && !corners.includes(parseFloat(s[p]))) say('corner', s[p]);
    const own = [...e.childNodes].filter(n => n.nodeType === 3 && n.textContent.trim());
    if (!own.length) continue;
    const size = parseFloat(s.fontSize), free = e.closest('.hero, .donut text:not(.lbl), .chart text, code, [data-free]'), zoom = e.ownerSVGElement ? e.getScreenCTM().a : 1;
    if (!free && !sizes.some(x => Math.abs(x - size) < .01)) say('size', s.fontSize);
    if (size * zoom < low * .8) say('small text', (size * zoom).toFixed(1));
    if (e.closest(':disabled, .months, .ph, .scr, .win, [aria-hidden=true]')) continue;
    const range = document.createRange();
    for (const n of own) { range.selectNodeContents(n); for (const r of range.getClientRects()) if (r.width > 2 && r.height > 2 && !outside(e, r))
      texts.push({ who, x: r.x + scrollX, y: r.y + scrollY, w: r.width, h: r.height, color: e instanceof SVGElement ? s.fill : s.color, alpha: alpha(e), text: n.textContent.trim().slice(0, 24) }); }
  }
  // On a phone, a finger needs room.
  if (innerWidth < 500) for (const b of document.querySelectorAll('button, .cat, summary.fall')) { const r = b.getBoundingClientRect(); if (r.width && (r.height < 40 || r.width < 40)) bad.add(`touch ${Math.round(r.width)}x${Math.round(r.height)} in ${b.className || b.textContent.trim().slice(0, 20)}`); }
  return { bad: [...bad], texts };
};
// In an empty page: the lowest contrast between a text and the pixels behind it.
const read = async ([picture, texts]) => {
  const image = new Image(); image.src = 'data:image/png;base64,' + picture; await image.decode();
  const c = Object.assign(document.createElement('canvas'), { width: image.width, height: image.height }).getContext('2d', { willReadFrequently: true }); c.drawImage(image, 0, 0);
  const light = v => { const f = x => (x /= 255) <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4; return .2126 * f(v[0]) + .7152 * f(v[1]) + .0722 * f(v[2]); };
  const out = [];
  for (const t of texts) {
    const x = Math.max(0, Math.round(t.x)), y = Math.max(0, Math.round(t.y)), w = Math.min(Math.round(t.w), image.width - x), h = Math.min(Math.round(t.h), image.height - y);
    if (w < 1 || h < 1) continue;
    const d = c.getImageData(x, y, w, h).data, ink = t.color.match(/[\d.]+/g).map(Number), a = (ink[3] ?? 1) * t.alpha, all = [];
    for (let i = 0; i < d.length; i += 4 * 7) { const g = [d[i], d[i + 1], d[i + 2]], p = light(g), q = light(g.map((v, n) => a * ink[n] + (1 - a) * v)); all.push((Math.max(p, q) + .05) / (Math.min(p, q) + .05)); }
    all.sort((m, n) => m - n);
    const worst = all[Math.floor(all.length * .15)];  // A line between 2 rows can touch the box of a text.
    if (worst < 4.45) out.push(`contrast ${worst.toFixed(2)} in ${t.who} ${t.text}`);
  }
  return out;
};
(async () => {
  const out = [], count = { texts: 0, screens: 0 }, browser = await chromium.launch();
  const jobs = pages.flatMap(page => [390, 1280].flatMap(width => ['light', 'dark'].map(mode => ({ page, width, mode }))));
  const one = async ({ page, width, mode }) => {
    const p = await browser.newPage({ viewport: { width, height: 844 }, colorScheme: mode, reducedMotion: 'reduce' }), lab = await browser.newPage();
    const [file, hash] = page.split('#'), name = file.split('/').pop();
    await p.goto('file://' + file + (hash ? '#' + hash : '')); await p.waitForTimeout(400);
    const look = async place => {
      const found = await p.evaluate(walk, tokens);
      await p.addStyleTag({ content: '.quiet *{color:transparent!important;-webkit-text-fill-color:transparent!important}.quiet text{fill:transparent!important}.quiet #tip{visibility:hidden}' });
      await p.evaluate(() => document.documentElement.classList.add('quiet'));
      const picture = (await p.screenshot({ fullPage: true })).toString('base64');
      await p.evaluate(() => document.documentElement.classList.remove('quiet'));
      const texts = found.texts;
      count.texts += texts.length; count.screens++;
      for (const x of [...found.bad, ...await lab.evaluate(read, [picture, texts])]) out.push(`${name} ${width} ${mode} ${place}: ${x}`);
    };
    const tabs = await p.$$eval('[data-pick-tab]', x => x.map(b => b.dataset.pickTab));
    for (const tab of tabs) {
      // The bar of a phone has no Analysis. The Overview opens it.
      if (await p.isVisible(`[data-pick-tab=${tab}]`)) await p.click(`[data-pick-tab=${tab}]`); else { await p.click('[data-pick-tab=overview]'); await p.locator('[data-tab=overview] .all:visible').click(); }
      await p.evaluate(() => { document.querySelectorAll('[data-month]:not([hidden]) details').forEach(d => { d.open = true; }); scrollTo(0, 0); });
      await p.mouse.move(2, 2); await look(tab);
      if (tab === 'spending') { await p.locator('[data-pick-lens=bills]:visible').click(); await look('bills'); await p.locator('[data-pick-lens=all]:visible').click(); }
    }
    if (!tabs.length) await look('page');
    if (tabs.length) { await p.click('[data-pick-mode=year]'); for (const tab of ['overview', 'cash', 'spending', 'worth']) { await p.click(`[data-pick-tab=${tab}]`); await p.evaluate(() => document.querySelectorAll('[data-month]:not([hidden]) details').forEach(d => { d.open = true; })); await look('year ' + tab); } }
    await p.close(); await lab.close();
  };
  const rest = [...jobs]; await Promise.all([0, 1, 2, 3].map(async () => { while (rest.length) await one(rest.shift()); }));
  await browser.close();
  console.log(JSON.stringify({ out: [...new Set(out)], count }));
})().catch(e => { console.error(e); process.exit(1); });
"""


def test_the_real_screens_follow_the_design(tmp_path, demo_once):
    ready = shutil.which("node") and subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode == 0
    if not ready:
        pytest.skip("this computer has no browser for tests")
    page = Home(demo_once).dashboard
    lock = tmp_path / "lock.html"
    lock.write_text(publish.lock(page.read_text(encoding="utf-8"), PASSCODE, CODE), encoding="utf-8")
    colors = [n for n, v in design.values("dark").items() if re.fullmatch(r"#[0-9a-f]{3,6}|rgba\([^)]*\)", v)]
    tokens = {"colors": colors, "sizes": [n for n in design.values() if n.startswith("--t-")], "corners": [n for n in design.values() if n.startswith("--r-")]}
    screens = [page, lock, f"{lock}#code={CODE}", ROOT / "guide/setup-guide.html", ROOT / "guide/how-sidon-works.html"]
    done = subprocess.run(["node", "-e", LOOK, json.dumps(tokens), *map(str, screens)], capture_output=True, text=True, timeout=240)
    assert done.returncode == 0, done.stderr[-2000:]
    found = json.loads(done.stdout)
    assert found["out"] == []
    assert found["count"]["screens"] >= 40 and found["count"]["texts"] > 2_000
