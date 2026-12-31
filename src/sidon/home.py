# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The user's own folder: data, settings and bank readers. Sidon updates never write here
except through a command that the user starts."""

from __future__ import annotations

import copy
import json
import os
import secrets
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import DATA_VERSION, __version__

ASSET_KINDS = ("bank", "investment", "retirement", "property", "crypto", "other-asset")
LIABILITY_KINDS = ("card", "loan", "mortgage", "other-debt")
#: The value of these can change without a line on a statement.
MARKET_KINDS = ("investment", "retirement", "property", "crypto", "other-asset")

#: The Portfolio tab shows these. Money that goes in is not growth.
PORTFOLIO_KINDS = ("investment", "retirement", "crypto")

#: The settings files of a blank start.
BLANK: dict[str, Any] = {
    "accounts": [], "money": {"income": [], "bills": []}, "rules": {"text": [], "lines": {}},
    "balances": [], "setup": {"answers": {}}, "analysis": {},
}  # fmt: skip

CATEGORIES = [
    "Housing", "Utilities", "Groceries", "Eating out", "Transport", "Health", "Shopping",
    "Leisure", "Travel", "Education", "Family", "Fees and interest", "Other",
]  # fmt: skip

#: Money that a person gives and that does not come again. It is income in its month, and the forecast does not expect it.
GIFT = "Gift or support"


class SidonError(Exception):
    """A problem that the user can fix. The text says how."""


def write_text(path: Path, text: str) -> None:
    """Write the full file or nothing, so a stop in the middle never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def read_json(path: Path, default: Any = None) -> Any:
    """Read a file. A missing file gives `default`. A damaged file is an error, never empty."""
    if not path.exists():
        return default
    try:
        # Some editors put a mark (BOM) at the start of the file.
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise _damaged(path, str(exc)) from exc


def _damaged(path: Path, why: str) -> SidonError:
    return SidonError(f"{path.name} is damaged and cannot be read: {why}. Nothing changed. "
                      f"Correct this file, or take it from a saved copy: {path}")  # fmt: skip


def write_json(path: Path, value: Any) -> None:
    write_text(path, json.dumps(value, indent=1, ensure_ascii=False, sort_keys=True) + "\n")


#: A session on a temporary computer of an AI service or of GitHub. Some services say it with a variable of their own.
CLOUD_MARKS = ("CLAUDE_CODE_REMOTE", "CODESPACES")


def in_cloud() -> bool:
    """`SIDON_PLACE` is the answer for every service. Without it, the marks of the services count."""
    said = os.environ.get("SIDON_PLACE", "").strip().lower()
    return said == "cloud" if said in ("cloud", "computer") else any(os.environ.get(mark, "").lower() == "true" for mark in CLOUD_MARKS)


def repo_root() -> Path:
    """The folder of this copy of Sidon, or the current folder for an installed package."""
    root = Path(__file__).resolve().parents[2]
    return root if (root / "pyproject.toml").exists() else Path.cwd()


class Home:
    """Paths and input files in the user's folder."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path or os.environ.get("SIDON_HOME") or repo_root() / "my").resolve()
        self.inbox = self.path / "inbox"
        self.files = self.path / "statements"
        self.readers = self.path / "readers"
        self.data = self.path / "data"
        self.tests = self.path / "tests"
        self.dashboard = self.path / "dashboard.html"
        self.workbook = self.path / "workbook.xlsx"

    @property
    def exists(self) -> bool:
        return (self.path / "settings.json").exists()

    def create(self) -> None:
        for folder in (self.inbox, self.files, self.readers, self.data, self.tests):
            folder.mkdir(parents=True, exist_ok=True)
        if not self.exists:
            self.save("settings", {
                "data_version": DATA_VERSION, "sidon_version": __version__,
                "copy_id": secrets.token_hex(6), "currency": None, "time_zone": None,
                "categories": CATEGORIES,
            })  # fmt: skip
        # Every settings file exists from the first day, blank, so no step finds a missing file.
        for name in BLANK:
            if not (self.path / f"{name}.json").exists():
                self.save(name, copy.deepcopy(BLANK[name]))

    @property
    def blank(self) -> bool:
        """No answer and no data yet, so nothing gets lost when the saved copy replaces it."""
        folders = [f for f in (self.inbox, self.files, self.readers, self.data, self.tests) if f.exists()]
        used = any(not p.name.startswith(".") for f in folders for p in f.iterdir())
        chosen = self.settings.get("currency") or self.settings.get("time_zone")
        return not used and not chosen and all(self.load(name) == BLANK[name] for name in BLANK)

    def load(self, name: str) -> Any:
        """A settings file. A file with the wrong form is damaged too, so it never looks empty."""
        path = self.path / f"{name}.json"
        blank = copy.deepcopy(BLANK.get(name, {}))
        out = read_json(path, blank)
        if type(out) is not type(blank) or (isinstance(out, dict) and set(blank) - set(out)):
            raise _damaged(path, "a part of it is missing")
        return out

    def save(self, name: str, value: Any) -> None:
        write_json(self.path / f"{name}.json", value)

    @property
    def settings(self) -> dict[str, Any]:
        return self.load("settings")

    @property
    def currency(self) -> str:
        return self.settings.get("currency") or "USD"

    def account(self, account_id: str) -> dict[str, Any]:
        for account in self.load("accounts"):
            if account["id"] == account_id:
                return account
        known = ", ".join(a["id"] for a in self.load("accounts")) or "none yet"
        raise SidonError(f"There is no account {account_id!r}. Accounts: {known}.")

    def update_account(self, account_id: str, **changes: Any) -> None:
        accounts = self.load("accounts")
        for account in accounts:
            if account["id"] == account_id:
                account.update(changes)
        self.save("accounts", accounts)

    def now(self) -> datetime:
        """The time in the user's time zone. SIDON_TODAY sets a fixed day for tests and the demo."""
        name = self.settings.get("time_zone") or "UTC"
        try:
            zone = ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
            raise SidonError(f"{name!r} in settings.json is not a time zone. An example is Asia/Tokyo.") from exc
        fixed = os.environ.get("SIDON_TODAY")
        if fixed:
            return datetime.fromisoformat(fixed + "T12:00:00").replace(tzinfo=zone)
        return datetime.now(zone)

    def today(self) -> str:
        return self.now().date().isoformat()


def is_liability(account: dict[str, Any]) -> bool:
    return account["kind"] in LIABILITY_KINDS
