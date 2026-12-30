# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The suggestion to open Sidon like an app: a locked page with an icon on the phone and on the computer.

It makes Sidon much better to use, but it needs a web address. So the user decides. A "no" ends it. After "later", Sidon asks
1 more time, when the next month is closed."""

from __future__ import annotations

from typing import Any

from .home import Home, SidonError, repo_root

ASK = ("Do you want to open Sidon like an app? I recommend it, and you can say no. You get an icon in the Dock of your computer and on the home screen of your phone. "
       "Sidon then opens on the full screen, with Face ID or a fingerprint if your device has it, and also without a connection. Each monthly update brings the new numbers. "
       "There is a free way, and I lead you through it. The page has a web address. Who opens it sees only a keypad, because your numbers need your setup code and your passcode.")  # fmt: skip
HOW = ('This is only a suggestion. Ask it 1 time, after the rest of your work. For "yes", go on with the skill `publish`. Save each answer: `sidon setup app yes`, `sidon setup app later` or '
       '`sidon setup app no`. If `my/notes.md` already has the address of the page, do not ask, and run `sidon setup app yes`.')  # fmt: skip
WORDS = ("yes", "later", "no")
#: The card is only for the file on the computer. The published page is the app already.
START, END = "<!--app-->", "<!--/app-->"


def said(home: Home) -> dict[str, Any]:
    return home.load("setup")["answers"].get("app") or {}


def save(home: Home, word: str) -> None:
    word = word.strip().casefold()
    if word not in WORDS:
        raise SidonError(f"The answer must be one of these: {', '.join(WORDS)}.")
    state = home.load("setup")
    state["answers"]["app"] = {"said": word, "on": home.now().isoformat(timespec="seconds"), "times": said(home).get("times", 0) + 1}
    home.save("setup", state)


def open_question(home: Home) -> bool:
    """The user did not decide yet."""
    before = said(home)
    decided = before.get("said") in ("yes", "no") or before.get("times", 0) > 1
    return bool(home.load("setup")["answers"].get("finished")) and not decided and not (repo_root() / "docs" / "sw.js").exists()


def suggestion(home: Home) -> dict[str, str] | None:
    """What the assistant asks now, or nothing."""
    from . import runs  # It imports modules that import this one.

    if not open_question(home):
        return None
    if (since := said(home).get("on", "")) and not any(r["kind"] == "close" and r["state"] == "finished" and r["time"] > since for r in runs.log(home)):
        return None
    return {"ask": ASK, "how": HOW}


def card(home: Home) -> str:
    """The same suggestion at the end of the dashboard, for the file on the computer."""
    if not open_question(home):
        return ""
    return (f'{START}<div class="note app"><b>Open Sidon like an app</b>Put it in the Dock of your computer and on the home screen of your phone. It is the best way to use Sidon, and there is a free way. '
            "The page has a web address, but it shows only a keypad until you type your passcode.<p>Say to your assistant: \u201cPut Sidon on my phone and in my Dock\u201d. "
            f"If you do not want it, say: \u201cDo not suggest the app again\u201d.</p></div>{END}")  # fmt: skip


def without_card(html: str) -> str:
    before, _, rest = html.partition(START)
    return before + rest.partition(END)[2] if rest else html
