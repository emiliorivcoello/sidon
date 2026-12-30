# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The user's folder: a blank start, damaged files, and writes that never leave half a file."""

from __future__ import annotations

import json
import os

import pytest

from sidon import home as home_module
from sidon.home import BLANK, CATEGORIES, Home, SidonError, read_json, write_json, write_text


def test_a_blank_start_has_every_settings_file_and_folder(home):
    for name in ("settings", *BLANK):
        assert (home.path / f"{name}.json").is_file()
    for folder in ("inbox", "statements", "readers", "data", "tests"):
        assert (home.path / folder).is_dir()
    assert home.load("accounts") == [] and home.load("money") == {"income": [], "bills": []}
    assert home.settings["categories"] == CATEGORIES and home.settings["currency"] is None
    assert home.exists and home.blank


def test_create_again_changes_nothing(home):
    home.save("balances", [{"account": "x", "date": "2031-01-01", "amount": 5}])
    before = {p.name: p.read_text() for p in home.path.glob("*.json")}
    Home(home.path).create()
    assert {p.name: p.read_text() for p in home.path.glob("*.json")} == before


def test_create_brings_back_one_missing_file_and_keeps_the_others(home):
    copy_id = home.settings["copy_id"]
    (home.path / "rules.json").unlink()
    home.create()
    assert home.load("rules") == {"text": [], "lines": {}} and home.settings["copy_id"] == copy_id


def test_two_copies_have_different_ids(home, tmp_path):
    other = Home(tmp_path / "other")
    other.create()
    assert other.settings["copy_id"] != home.settings["copy_id"]


def test_the_blank_values_are_not_shared(home):
    home.load("accounts").append("x")
    (home.path / "accounts.json").unlink()
    home.load("accounts").append("x")
    assert home.load("accounts") == [] == BLANK["accounts"]


@pytest.mark.parametrize("change", [
    lambda h: h.save("accounts", [{"id": "x"}]), lambda h: h.save("setup", {"answers": {"track": "x"}}),
    lambda h: (h.inbox / "a.csv").write_text("x"), lambda h: (h.readers / "a.json").write_text("{}"),
    lambda h: h.save("settings", h.settings | {"currency": "USD"}), lambda h: h.save("rules", {"text": [1], "lines": {}}),
])  # fmt: skip
def test_a_folder_with_anything_of_the_user_is_not_blank(home, change):
    change(home)
    assert not home.blank


def test_hidden_files_of_the_computer_do_not_count(home):
    (home.inbox / ".DS_Store").write_text("x")
    assert home.blank


@pytest.mark.parametrize("text", ["", "{", "null", '{"id": 1}', "\x00\x00", "[1, 2"])
def test_a_damaged_file_is_an_error_and_never_empty_data(home, text):
    path = home.path / "accounts.json"
    path.write_text(text)
    for read in (lambda: home.load("accounts"), lambda: home.account("x"), lambda: home.blank):
        with pytest.raises(SidonError, match=r"accounts\.json is damaged.*Correct this file"):
            read()
    assert path.read_text() == text


def test_a_file_with_a_missing_part_is_damaged(home):
    write_json(home.path / "rules.json", {"text": []})
    with pytest.raises(SidonError, match=r"rules\.json is damaged"):
        home.load("rules")


def test_a_file_in_a_wrong_encoding_is_an_error(home):
    (home.path / "accounts.json").write_bytes('[{"id": "é"}]'.encode("cp1252"))
    with pytest.raises(SidonError, match="damaged"):
        home.load("accounts")


def test_a_file_from_an_editor_that_adds_a_mark_is_fine(home):
    (home.path / "accounts.json").write_bytes(b"\xef\xbb\xbf[]")
    assert home.load("accounts") == []


def test_a_missing_file_gives_the_default(tmp_path):
    assert read_json(tmp_path / "no.json") is None and read_json(tmp_path / "no.json", {}) == {}


def test_a_write_that_stops_leaves_the_old_file(tmp_path, monkeypatch):
    path = tmp_path / "a.json"
    write_text(path, "old")

    def stop(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(home_module.os, "replace", stop)
    with pytest.raises(OSError, match="disk full"):
        write_text(path, "new")
    assert path.read_text() == "old" and os.listdir(tmp_path) == ["a.json"]


def test_a_value_that_json_cannot_hold_leaves_the_old_file(tmp_path):
    path = tmp_path / "a.json"
    write_json(path, {"a": 1})
    with pytest.raises(TypeError):
        write_json(path, {"a": object()})
    assert json.loads(path.read_text()) == {"a": 1} and os.listdir(tmp_path) == ["a.json"]


def test_names_in_every_script_stay_readable(home):
    home.save("accounts", [{"id": "account", "name": "銀行"}])
    assert "銀行" in (home.path / "accounts.json").read_text(encoding="utf-8")


def test_an_unknown_account_lists_the_known_ones(two):
    with pytest.raises(SidonError, match="everyday, card"):
        two.account("nope")
    two.update_account("card", closed=True)
    assert two.account("card")["closed"] and "closed" not in two.account("everyday")


def test_the_day_follows_the_time_zone(home, monkeypatch):
    assert home.today() == "2031-07-20"
    monkeypatch.delenv("SIDON_TODAY")
    home.save("settings", home.settings | {"time_zone": "Pacific/Kiritimati"})
    first = home.now()
    home.save("settings", home.settings | {"time_zone": "Pacific/Pago_Pago"})
    assert (first.replace(tzinfo=None) - home.now().replace(tzinfo=None)).total_seconds() > 24 * 3600


@pytest.mark.parametrize("zone", ["Nowhere/City", "../etc/passwd", "\x00"])
def test_a_wrong_time_zone_in_the_settings_is_a_clear_error(home, zone):
    home.save("settings", home.settings | {"time_zone": zone})
    with pytest.raises(SidonError, match="not a time zone"):
        home.now()
