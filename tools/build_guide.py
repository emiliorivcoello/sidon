# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Build the guide again: the demo pages, the pictures, the web pages and the PDFs.

    .venv/bin/python tools/build_guide.py

It needs node with Playwright and Chromium on this computer. A user of Sidon never needs it.
The text is in `tools/guide/`. Everything in `guide/` and `demo/` comes from here, except the README files."""

from __future__ import annotations

import base64
import html
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image, ImageDraw  # noqa: E402

from sidon import demo, publish, runs  # noqa: E402
from sidon.home import Home, read_json, write_json  # noqa: E402

SOURCE, GUIDE, DEMO = ROOT / "tools" / "guide", ROOT / "guide", ROOT / "demo"
ASSETS = ROOT / "src" / "sidon" / "assets"
PASSCODE, CODE = "2718281830", "fake" * 6
PHONE = (390, 760)  # The size of the pictures of a phone. render.js uses it too.
SIZES = {"icon": (180, 180), "desk-lock": (1000, 660)}
PAGES = {"setup-guide": "Set up Sidon: step by step", "how-sidon-works": "How Sidon works"}
SEALED = re.compile(r'data-salt="[^"]+"|(?<=">)[A-Za-z0-9+/=]{1000,}(?=</script>)')


def render(**job: object) -> None:
    subprocess.run(["node", str(SOURCE / "render.js")], input=json.dumps(job, default=str), text=True, check=True)


def examples(home: Home) -> dict[str, str]:
    """What Sidon really says about the 3 kinds of difference. `home` is a demo that nobody needs after this."""
    def ask(why: str, place: int) -> str:
        runs.run_both(home, "refresh")
        items = read_json(home.data / "comparison.json")["items"]
        return [i["text"] for i in items if i["why"] == why and "cause" not in i][place]

    path = home.data / "statements.json"
    records = read_json(path)
    cards = sorted((k for k, r in records.items() if r["account"] == "juniper-card"), key=lambda k: records[k]["end"])
    out = {"timing": ask("timing", -1)}
    write_json(path, {k: r for k, r in records.items() if k != cards[-3]})
    out["missing"] = ask("missing data", 0)
    wrong = records[cards[-2]]  # Its balances are 70.00 too high now, as if a reader made a mistake.
    wrong |= {"opening": wrong["opening"] + 7000, "closing": wrong["closing"] + 7000, "printed": {d: v + 7000 for d, v in wrong["printed"].items()}}
    write_json(path, records)
    out["error"] = ask("error", 0)
    return out


def make_demo() -> dict[str, str]:
    """The readable page and the locked page. The locked page changes only when its content changes."""
    with tempfile.TemporaryDirectory() as temp:
        plain = demo.build(Path(temp) / "demo").read_text(encoding="utf-8")
        said = examples(Home(Path(temp) / "demo"))
    (DEMO / "dashboard.html").write_text(plain, encoding="utf-8")
    locked, target = publish.lock(plain, PASSCODE, CODE), DEMO / "locked.html"
    if target.exists():
        old = target.read_text(encoding="utf-8")
        if SEALED.sub("", old) == SEALED.sub("", locked) and publish.unlock(old, PASSCODE, CODE) == plain:
            return said
    target.write_text(locked, encoding="utf-8")
    return said


def both(folder: Path) -> None:
    """1 picture for the 2 designs: the light one on the left, the dark one on the right. Both have everything in the same place."""
    for path in sorted((folder / "light").glob("*.png")):
        with Image.open(path) as light, Image.open(folder / "dark" / path.name) as dark:
            wide, high = light.size
            cut = Image.new("L", (wide * 2, high * 2))  # Two times as large, so that the line between them is smooth.
            ImageDraw.Draw(cut).polygon([(wide * 1.16, 0), (wide * 2, 0), (wide * 2, high * 2), (wide * 0.84, high * 2)], fill=255)
            Image.composite(dark.convert("RGB"), light.convert("RGB"), cut.resize((wide, high), Image.Resampling.BOX)).save(folder / path.name)


def few(found: Image.Image, count: int) -> Image.Image:
    """A list of `count` colors for this picture. The green, red and orange of the numbers are rare, and this way keeps them."""
    return found.convert("RGB").quantize(count, method=Image.Quantize.MAXCOVERAGE, kmeans=4, dither=Image.Dither.NONE)


def small(folder: Path) -> None:
    """Fewer colors make a small file. The pictures have flat colors, so nobody sees the difference."""
    for path in sorted(folder.glob("*.png")):
        if path.stem == "phone-worth" or path.stem.startswith("film-"):  # Only the moving picture shows it.
            continue
        with Image.open(path) as picture:
            less = picture.convert("RGB").quantize(palette=few(picture, 256), dither=Image.Dither.FLOYDSTEINBERG)
        less.save(GUIDE / "images" / path.name, optimize=True)


def tour(folder: Path) -> None:
    """A short moving picture for the README: the opening, and then each part of the page."""
    film = sorted(folder.glob("film-*.png"))
    parts = [(path, 50) for path in film[:-1]] + [(film[-1], 1800)]
    parts += [(folder / f"phone-{name}.png", 2000) for name in ("spending", "worth", "portfolio", "analysis", "hidden")]
    # The film has 1 list of colors for all its pictures. Most of a picture is soft light, so the logo gets extra room in the list.
    colors = Image.new("RGB", (PHONE[0] * 4, PHONE[1] * 2))
    for n, path in enumerate([film[len(film) * n // 4] for n in range(4)] + film[-1:]):
        with Image.open(path) as found:
            colors.paste(found.convert("RGB"), (n % 4 * PHONE[0], n // 4 * PHONE[1]))
    for n in range(24):
        colors.paste(tuple(round(240 + (brand - 240) * (n + 1) / 24) for brand in (93, 26, 139)), (PHONE[0] + n * 40, PHONE[1], PHONE[0] + n * 40 + 40, PHONE[1] * 2))
    shared_colors = few(colors, 200)
    frames = []
    for path, _ in parts:
        with Image.open(path) as found:
            whole = found.convert("RGB").resize(PHONE, Image.Resampling.LANCZOS)
        frames.append(whole.quantize(palette=shared_colors, dither=Image.Dither.NONE) if path in film else few(whole, 128))
    frames[0].save(GUIDE / "images" / "tour.gif", save_all=True, append_images=frames[1:], duration=[time for _, time in parts], loop=0, optimize=True)


def picture(name: str, text: str) -> str:
    path = GUIDE / "images" / f"{name}.png"
    with Image.open(path) as found:
        wide, high = found.size
    data = base64.b64encode(path.read_bytes()).decode()
    return f'<img src="data:image/png;base64,{data}" width="{wide}" height="{high}" alt="{html.escape(text)}">'


def shared(names: list[str]) -> str:
    """The pictures that a page shows more than 1 time. The page holds each one only once."""
    out = []
    for name in sorted(set(names)):
        path = ASSETS / "icon-180.png" if name == "icon" else GUIDE / "images" / f"{name}.png"
        wide, high = SIZES.get(name, PHONE)
        out.append(f'<image id="pic-{name}" width="{wide}" height="{high}" href="data:image/png;base64,{base64.b64encode(path.read_bytes()).decode()}"/>')
    return "\n".join(out)


def screen(name: str, label: str = "") -> str:
    """A real picture of the page. Without a label, it is a part of a drawing that has its own label."""
    role = f'role="img" aria-label="{html.escape(label)}"' if label else 'aria-hidden="true"'
    wide, high = SIZES.get(name, PHONE)
    return f'<svg class="shot" viewBox="0 0 {wide} {high}" {role}><use href="#pic-{name}"/></svg>'


def page(name: str, said: dict[str, str]) -> str:
    """One file with everything inside, so that it also works after a download."""
    text = (SOURCE / f"{name}.html").read_text(encoding="utf-8")
    logo = (ASSETS / "logo-white.svg").read_text(encoding="utf-8").replace("<svg ", '<svg class="logo" ').strip()
    icon = base64.b64encode((ASSETS / "mark.svg").read_bytes()).decode()
    text = text.replace("{{css}}", (SOURCE / "style.css").read_text(encoding="utf-8").strip()).replace("{{logo}}", logo).replace("{{icon}}", icon)
    text = re.sub(r"\{\{picture ([\w-]+)\|([^}]+)\}\}", lambda m: picture(m[1], m[2]), text)
    names = re.findall(r"\{\{(?:phone|screen) ([\w-]+)", text) + ["icon"] * ("{{app}}" in text)
    text = re.sub(r"\{\{phone ([\w-]+)\|([^}]+)\}\}", lambda m: screen(m[1], m[2]), text)
    text = re.sub(r"\{\{screen ([\w-]+)\}\}", lambda m: screen(m[1]), text)
    text = text.replace("{{app}}", '<svg class="appicon" viewBox="0 0 180 180" aria-hidden="true"><use href="#pic-icon"/></svg>').replace("{{shared}}", shared(names))
    text = re.sub(r"\{\{say (\w+)\}\}", lambda m: html.escape(said[m[1]]).replace("\u2212$", "\u2212\u2060$"), text)
    if left := re.search(r"\{\{[^}]*\}\}", text):
        raise SystemExit(f"{name}.html: nothing fills {left[0]}")
    return text


def main() -> None:
    (GUIDE / "images").mkdir(parents=True, exist_ok=True)
    said = make_demo()
    with tempfile.TemporaryDirectory() as temp:
        for design in ("light", "dark"):
            (Path(temp) / design).mkdir()
        render(pictures=temp, dashboard=DEMO / "dashboard.html", locked=DEMO / "locked.html", passcode=PASSCODE, code=CODE, phone=PHONE)
        both(Path(temp))
        render(poster=temp)
        small(Path(temp))
        tour(Path(temp))
    for name in PAGES:
        (GUIDE / f"{name}.html").write_text(page(name, said), encoding="utf-8")
    render(papers=[{"html": GUIDE / f"{n}.html", "pdf": GUIDE / f"{n}.pdf", "title": t} for n, t in PAGES.items()])
    for path in sorted([*GUIDE.rglob("*.*"), *DEMO.glob("*.*")]):
        if path.is_file():
            print(f"{path.stat().st_size / 1000:8.0f} KB  {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
