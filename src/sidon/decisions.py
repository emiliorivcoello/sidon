# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""What the user decided, when, and why: `decisions.md` in the folder of the user. It is plain text, the newest decision first.
The next assistant reads it, so it does not ask again."""

from __future__ import annotations

from pathlib import Path

from .home import Home, SidonError, write_text
from .interview import no_number

START = "# Decisions\n\nThe newest one is first. The words of the user, and what happened after them.\n"


def file(home: Home) -> Path:
    return home.path / "decisions.md"


def read(home: Home) -> str:
    return file(home).read_text(encoding="utf-8-sig") if file(home).exists() else ""


def add(home: Home, words: str, result: str) -> None:
    """Put a decision in front of the others. What the user wrote in the file stays as it is."""
    said, done = (" ".join(no_number(t).split()) for t in (words, result))
    if not said or not done:
        raise SidonError('Give the words of the user and the result: `sidon decision "Count the gym as Health" "New rule for Demo Gym"`.')
    before = read(home) or START
    head, mark, rest = before.partition("\n## ")
    write_text(file(home), f"{head.rstrip()}\n\n## {home.today()}\n\n- **The user said:** {said}\n- **Result:** {done}\n{mark}{rest}")
