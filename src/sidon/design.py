# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The design values for the screens and for the workbook. All of them are in `assets/design.css`, and DESIGN.md explains them."""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

ASSETS = Path(__file__).parent / "assets"


@cache
def css() -> str:
    """The values as 1 short text for a page."""
    text = re.sub(r"/\*.*?\*/", "", (ASSETS / "design.css").read_text(encoding="utf-8"), flags=re.S)
    return re.sub(r"\n+", "", text)


@cache
def values(mode: str = "light") -> dict[str, str]:
    """Each value with its name, such as "--bg". Dark names only what is different from light."""
    light, dark = css().split("@media", 1)
    found = [dict(re.findall(r"(--[\w-]+):([^;}]+)", part)) for part in (light, dark.split("{", 1)[1])]
    return found[0] | (found[1] if mode == "dark" else {})


def theme() -> str:
    """The color that a browser shows around the page."""
    return "".join(f'<meta name="theme-color" content="{values(m)["--bg"]}" media="(prefers-color-scheme:{m})">\n' for m in ("light", "dark"))


def excel(name: str) -> str:
    """The same color for the workbook, which has only the light design."""
    digits = values()[name].lstrip("#").upper()
    return digits if len(digits) == 6 else "".join(c * 2 for c in digits)
