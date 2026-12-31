# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Run both systems at the same time, record the run, and say loudly when something is wrong."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from contextlib import suppress
from pathlib import Path
from typing import Any

from . import __version__, closed, compare, guess, split
from .home import Home, SidonError, read_json
from .months import check, days_apart, last_day, name, of, shift

SYSTEMS = {"tracker": "tracker.json", "books": "books.json"}
NAMES = {"tracker": "The tracker", "books": "The double-entry ledger"}
INPUTS = ("accounts.json", "balances.json", "rules.json", "data/statements.json")
#: The dashboard shows these too.
RESULTS = ("money.json", "analysis.json", "data/tracker.json", "data/books.json", "data/comparison.json", "data/checks.json", "data/plans.json", "data/forecasts.json")
#: What the data was when Sidon made the dashboard.
PAGE = "page.txt"


def fingerprint(home: Home, files: tuple[str, ...] = INPUTS) -> str:
    """Changes when any input of the systems changes. It shows if the last run is out of date."""
    digest = hashlib.sha256(__version__.encode())
    for item in files:
        path = home.path / item
        digest.update(path.read_bytes() if path.exists() else b"-")
    return digest.hexdigest()[:16]


def shown(home: Home) -> str:
    """The data that the dashboard shows."""
    return fingerprint(home, INPUTS + RESULTS)


def old_page(home: Home) -> bool:
    """The data changed after the last run, or after Sidon made the dashboard."""
    seen, rows = home.data / PAGE, log(home)
    return not seen.exists() or seen.read_text(encoding="utf-8").strip() != shown(home) or bool(rows and rows[-1]["inputs"] != fingerprint(home))


def errors(home: Home) -> list[str]:
    """What is wrong with the numbers of the last run. A timing difference and a missing file are not wrong."""
    if not (rows := log(home)):
        return []  # The page has no numbers yet, and it says so.
    last = rows[-1]
    if last["state"] == "started":
        return ["The last run of the 2 systems did not finish."]
    if bad := [NAMES.get(s, "The comparison") for s, state in last["systems"].items() if state == "failed"]:
        return [f"{bad[0]} failed in the last run."]
    texts = {i["id"]: i["text"] for i in read_json(home.data / "comparison.json", {"items": []})["items"]}
    return [texts.get(i, i) for i in last.get("open", [])] + last.get("tests", [])


def log(home: Home) -> list[dict[str, Any]]:
    path = home.data / "runs.jsonl"
    if not path.exists():
        return []
    out = []
    for row in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            out.append(json.loads(row))
        except ValueError:
            continue  # The computer stopped in the middle of this row. Without it, the run shows as not finished.
    return out


def _record(home: Home, row: dict[str, Any]) -> None:
    home.data.mkdir(parents=True, exist_ok=True)
    path = home.data / "runs.jsonl"
    half = path.exists() and not path.read_bytes().endswith(b"\n")
    with path.open("a", encoding="utf-8") as out:
        out.write("\n" * half + json.dumps(row, sort_keys=True) + "\n")


def _hide_old_results(home: Home) -> None:
    """An old result must never look like a new one, also when this run stops in the middle."""
    for result in (*SYSTEMS.values(), "comparison.json"):
        (home.data / result).unlink(missing_ok=True)
    with suppress(OSError):  # On Windows, an open workbook cannot go away.
        home.workbook.unlink(missing_ok=True)
    try:
        if home.dashboard.exists():
            from . import dashboard  # It imports this module.

            dashboard.write(home)  # Until the run ends, the page only says that it did not finish.
    except Exception:
        home.dashboard.unlink(missing_ok=True)


def run_both(home: Home, kind: str, month: str | None = None, changed: bool = False) -> dict[str, Any]:
    """`kind` is "refresh" or "close". The run is recorded before it starts and after it ends.
    `changed`: the user also says yes to each closed month that is not the same any more."""
    if month:
        check(month)
    if not any(a.get("opening") for a in home.load("accounts")):
        raise SidonError("No account has an approved starting balance yet. Finish the setup first.")
    number = 1 + max((r["run"] for r in log(home)), default=0)
    base = {"run": number, "kind": kind, "month": month, "version": __version__,
            "time": home.now().isoformat(timespec="seconds"), "inputs": fingerprint(home)}  # fmt: skip
    _record(home, base | {"state": "started"})
    _hide_old_results(home)
    guess.fill(home)
    env = os.environ | {"PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    jobs = {
        system: subprocess.Popen(
            [sys.executable, "-m", f"sidon.{system}", str(home.path)],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
        )  # fmt: skip
        for system in SYSTEMS
    }
    state: dict[str, str] = {}
    errors: dict[str, str] = {}
    for system, job in jobs.items():
        _, err = job.communicate()
        good = job.returncode == 0 and (home.data / SYSTEMS[system]).exists()
        state[system] = "done" if good else "failed"
        if not good:
            errors[system] = (err.strip().splitlines() or ["no message"])[-1]
    summary: dict[str, Any] = {}
    if all(v == "done" for v in state.values()):
        try:
            result = compare.run(home)
            summary = {"status": result["status"], "open": result["open"], "tests": compare.run_tests(home)}
            state["comparison"] = "done"
        except Exception as exc:  # The record must exist also when the comparison itself breaks.
            state["comparison"], errors["comparison"] = "failed", f"{type(exc).__name__}: {exc}"
    else:
        state["comparison"] = "skipped"
    row = base | {"state": "finished", "systems": state, "errors": errors, **summary}
    _record(home, row)
    if all(v == "done" for v in state.values()):
        # A month that somebody closed with an older version of Sidon has no picture yet. It gets one now.
        again = {month} - {None} | ({c["month"] for c in closed.changes(home)} if changed else set()) | (_closed(log(home)) - set(closed.read(home)))
        closed.remember(home, sorted(again))
        if month:
            from . import forecast  # It reads the page, and the page imports this module.

            forecast.remember(home, month)
    return row


def _closed(rows: list[dict[str, Any]]) -> set[str]:
    return {r["month"] for r in rows if r["kind"] == "close" and r["state"] == "finished" and all(v == "done" for v in r["systems"].values())}


def warnings(home: Home) -> list[str]:
    """Everything that must be on the dashboard in clear words."""
    rows = log(home)
    if not rows:
        return ["The 2 systems have not run yet."]
    out = []
    last = rows[-1]
    if last["state"] == "started":
        out.append(f"Run {last['run']} stopped before it finished. Run it again.")
    else:
        for system, state in last["systems"].items():
            if state != "done":
                label = NAMES.get(system, "The comparison")
                why = last["errors"].get(system)
                out.append(f"{label} {'failed' if state == 'failed' else 'did not run'} in the last run." + (f" {why}" if why else ""))
        out += last.get("tests", [])
        if last["inputs"] != fingerprint(home):
            out.append("Data changed after the last run of the 2 systems. Run a refresh.")
        else:
            out += split.lost(home)
    finished = _closed(rows)
    tried = {r["month"] for r in rows if r["kind"] == "close"}
    out += [f"The close of {name(m)} did not finish." for m in sorted(tried - finished)]
    due, month = [], min(finished | {of(rows[0]["time"])})
    while last_day(month) < home.today():
        if month not in finished | tried:
            due.append(month)
        month = shift(month, 1)
    # A month is due 20 days after it ends: the statements need time to arrive.
    due = [m for m in due if days_apart(last_day(m), home.today()) > 20]
    if len(due) > 3:
        return [*out, f"{len(due)} months are not closed yet, from {name(due[0])} to {name(due[-1])}."]
    return out + [f"{name(m)} is not closed yet." for m in due]

