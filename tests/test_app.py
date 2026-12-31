# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Sidon recommends the page with an icon on the phone and the computer. The user decides, and a no ends it."""

from __future__ import annotations

from argparse import Namespace

import pytest
from conftest import approve, keep

from sidon import app, cli, dashboard, publish, runs, setup_flow
from sidon.home import Home, SidonError


@pytest.fixture
def user(two: Home, monkeypatch, tmp_path) -> Home:
    """The setup is finished, and the dashboard is there."""
    monkeypatch.setattr(app, "repo_root", lambda: tmp_path / "sidon")
    keep(two, "everyday", "2031-06-01", "2031-06-30", 100_000, [("2031-06-02", "Shop", -1_000)])
    approve(two)
    state = two.load("setup")
    state["answers"]["finished"] = True
    two.save("setup", state)
    dashboard.write(two)
    return two


def on_page(home: Home) -> bool:
    dashboard.write(home)
    return "Open Sidon like an app" in home.dashboard.read_text(encoding="utf-8")


def test_sidon_recommends_the_app_and_says_what_others_see(user):
    found = app.suggestion(user)
    assert found and "I recommend it, and you can say no" in found["ask"] and "sees only a keypad" in found["ask"] and "free way" in found["ask"]
    assert on_page(user)


def test_not_before_the_setup_is_finished(two):
    assert app.suggestion(two) is None and app.card(two) == ""


@pytest.mark.parametrize("word", ["yes", "no", " No "])
def test_a_yes_or_a_no_ends_it(user, word, capsys):
    cli.cmd_setup(user, Namespace(action="app", value=[word]))
    assert app.suggestion(user) is None and not on_page(user)
    runs.run_both(user, "close", "2031-06")
    assert app.suggestion(user) is None


def test_later_comes_back_1_time(user, monkeypatch):
    app.save(user, "later")
    assert app.suggestion(user) is None and on_page(user)
    later = user.now().replace(year=user.now().year + 1)
    monkeypatch.setattr(Home, "now", lambda self: later)
    runs.run_both(user, "close", "2031-06")
    assert app.suggestion(user)
    app.save(user, "later")
    runs.run_both(user, "close", "2031-06")
    assert app.suggestion(user) is None and not on_page(user)


def test_a_wrong_answer(user):
    with pytest.raises(SidonError, match="yes, later, no"):
        app.save(user, "perhaps")


def test_the_published_page_does_not_suggest_itself(user, secret, tmp_path):
    assert on_page(user)
    target = tmp_path / "my-page"
    (target / ".git").mkdir(parents=True)
    page = publish.publish(user, target).read_text(encoding="utf-8")
    opened = publish.unlock(page, *secret)
    assert "Open Sidon like an app" not in opened and "</footer>" in opened and dashboard.PLAIN_MARK in opened
    # A page in a folder of git goes to the web. A page in another folder is only a file to look at.
    cli.cmd_publish(user, Namespace(to=str(tmp_path / "look"), anyway=False))
    assert app.suggestion(user)
    cli.cmd_publish(user, Namespace(to=str(target), anyway=False))
    assert app.said(user)["said"] == "yes" and app.suggestion(user) is None


def test_the_end_of_the_setup_has_the_suggestion(user, monkeypatch):
    monkeypatch.setattr(setup_flow.passcode, "ready", lambda home: True)
    step = setup_flow.question(user)
    assert step["id"] != "done" or step["suggest"]["ask"] == app.ASK
