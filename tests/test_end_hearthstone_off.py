"""The box "To end on a map without monsters, go home with the hearthstone first" (end_with_hearthstone)
is off unless the player ticks it: for a new character, and switched off once in the profiles saved
before (they held the old default, ticked). A tick made after that stays."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from unclefarmer import paths, settings

MARK = "end_hearthstone_off"
BOX = "end_with_hearthstone"


@pytest.fixture
def saved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(paths, "PROFILES", str(tmp_path))
    return tmp_path


def put(path: Path, data: dict[str, Any]) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def on_file(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def test_a_new_character_has_the_box_off(saved: Path) -> None:
    assert settings.PROFILE_DEFAULTS[BOX] is False and settings.Profile().end_with_hearthstone is False
    p = settings.load_profile("Hero")
    assert p[BOX] is False and p[MARK] is True
    settings.save_profile("Hero", p)
    assert on_file(saved / "Hero.json")[BOX] is False and on_file(saved / "Hero.json")[MARK] is True


@pytest.mark.parametrize("old", [True, False, None])
def test_a_profile_saved_before_is_switched_off_once(saved: Path, old: bool | None) -> None:
    data: dict[str, Any] = {"attack_keys": ["j"], "hp_key": "auto", "sheet_every": 600}
    if old is not None:
        data[BOX] = old
    path = put(saved / "Hero.json", data)
    p = settings.load_profile("Hero")
    assert p[BOX] is False
    settings.save_profile("Hero", p)
    assert on_file(path)[BOX] is False and on_file(path)[MARK] is True
    p = settings.load_profile("Hero")          # the player ticks it afterwards: it stays
    p[BOX] = True
    settings.save_profile("Hero", p)
    assert settings.load_profile("Hero")[BOX] is True
    assert on_file(path)[BOX] is True


def test_a_plain_file_written_by_hand_is_taken_as_written(saved: Path) -> None:
    put(saved / "typed.json", {BOX: True})
    _who, profile, _left = settings.read_profile_import(str(saved / "typed.json"))
    assert profile[BOX] is True


def test_an_export_of_an_older_version_is_switched_off_and_a_new_one_keeps_the_tick(saved: Path) -> None:
    old = {"format": settings.PROFILE_EXPORT_FORMAT, "version": settings.PROFILE_EXPORT_VERSION,
           "character": "Hero", "settings": {BOX: True}}
    put(saved / "old.unclefarmer-profile.json", old)
    _who, profile, _left = settings.read_profile_import(str(saved / "old.unclefarmer-profile.json"))
    assert profile[BOX] is False
    p = settings.load_profile("Hero")
    p[BOX] = True
    settings.save_profile("Hero", p)
    settings.export_profile("Hero", str(saved / "new.unclefarmer-profile.json"))
    _who, profile, _left = settings.read_profile_import(str(saved / "new.unclefarmer-profile.json"))
    assert profile[BOX] is True
