# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The list of what the user decided. Every name is invented."""

from __future__ import annotations

import pytest

from sidon import cli, decisions
from sidon.home import SidonError


def test_the_newest_decision_is_first(two, monkeypatch):
    monkeypatch.setenv("SIDON_TODAY", "2031-06-05")
    decisions.add(two, "Demo Gym is for my health", "A rule: Demo Gym is Health")
    monkeypatch.setenv("SIDON_TODAY", "2031-07-05")
    decisions.add(two, "It was  1 dinner\nwith a tip", "1 bill of 48.00")
    text = decisions.read(two)
    assert text.startswith("# Decisions\n") and text.index("## 2031-07-05") < text.index("## 2031-06-05")
    assert "- **The user said:** It was 1 dinner with a tip\n- **Result:** 1 bill of 48.00\n" in text and text.count("\n## ") == 2


def test_the_own_words_in_the_file_stay(two):
    decisions.file(two).write_text("My own list.\n\n## 2030-01-01\n\nOld words.\n", encoding="utf-8")
    decisions.add(two, "Yes", "Done")
    assert decisions.read(two).startswith("My own list.\n\n## ") and decisions.read(two).endswith("\n## 2030-01-01\n\nOld words.\n")


@pytest.mark.parametrize(("words", "result"), [("", "x"), ("x", " "), ("my account 1234567890", "x")])
def test_a_wrong_decision_saves_nothing(two, words, result):
    with pytest.raises(SidonError):
        decisions.add(two, words, result)
    assert decisions.read(two) == ""


def test_the_command(two, monkeypatch, capsys):
    monkeypatch.setenv("SIDON_HOME", str(two.path))
    assert cli.main(["decision", "Count it", "Counted"]) == 0
    capsys.readouterr()
    assert cli.main(["decision"]) == 0 and "Count it" in capsys.readouterr().out
