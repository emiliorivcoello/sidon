# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Move the user's files from an older version of Sidon to this one."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

from . import DATA_VERSION, __version__
from .home import Home, SidonError

#: From version n to n + 1. A step changes only the files of the user that must change. It never changes a statement.
STEPS: dict[int, Callable[[Home], None]] = {}
#: The big folders that no step changes, so they need no copy.
UNCHANGED = ("statements", "inbox", "before-update")


def run(home: Home) -> list[int]:
    if not home.exists:
        return []
    have = home.settings.get("data_version", 1)
    if have > DATA_VERSION:
        raise SidonError("Your data comes from a newer version of Sidon. Update Sidon first.")
    done = []
    for old in (home.path / "before-update").glob("data-*-unfinished"):
        if old.name != f"data-{have}-unfinished":
            shutil.rmtree(old)
    for step in range(have, DATA_VERSION):
        ready = home.path / "before-update" / f"data-{step}"
        kept = ready.with_name(f"{ready.name}-unfinished")
        if kept.exists():
            # The last try stopped in the middle, so start again from the copy.
            shutil.copytree(kept, home.path, dirs_exist_ok=True)
        else:
            _copy(home.path, kept)
        try:
            STEPS[step](home)
        except Exception as exc:
            shutil.copytree(kept, home.path, dirs_exist_ok=True)
            shutil.rmtree(kept)
            raise SidonError(f"Sidon could not move your data to the new form ({exc!r}). Your data is as it was before.") from exc
        home.save("settings", home.settings | {"data_version": step + 1})
        shutil.rmtree(ready, ignore_errors=True)
        kept.replace(ready)
        done.append(step + 1)
    if home.settings.get("sidon_version") != __version__:
        home.save("settings", home.settings | {"sidon_version": __version__})
    return done


def _copy(source: Path, target: Path) -> None:
    """Copy the user's files, without the big folders. Half a copy never gets the final name."""
    temp = target.with_name(f".tmp-{target.name}")
    shutil.rmtree(temp, ignore_errors=True)
    shutil.copytree(source, temp, ignore=lambda folder, names: [n for n in names if n.startswith(".") or (Path(folder) == source and n in UNCHANGED)])
    temp.replace(target)
