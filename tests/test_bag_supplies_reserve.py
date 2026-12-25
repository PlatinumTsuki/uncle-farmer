"""The Supplies page of Bag and supplies holds the arnebia reserve (profile gem_keep_arnebia, the number the
tools read as well): what it shows, what it saves, what it leaves alone, and that copying supplies from
another character does not carry it over."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from typing import Any

import pytest

from unclefarmer import paths, settings

wx = pytest.importorskip("wx")

WHO = "Hero"
DEFAULT = settings.PROFILE_DEFAULTS["gem_keep_arnebia"]
KEY = "gem_keep_arnebia"


@pytest.fixture
def frame() -> Iterator[Any]:
    app = wx.GetApp() or wx.App(False)
    window = wx.Frame(None)
    yield window
    window.Destroy()
    app.ProcessPendingEvents()


def _ignore_code(_code: int) -> None:
    return None


def _open(frame: Any, monkeypatch: pytest.MonkeyPatch, who: str = WHO) -> Any:
    from unclefarmer.gui import bagmanager
    d = bagmanager.BagManagerDialog(frame, who, settings.load_profile(who))
    monkeypatch.setattr(d, "EndModal", _ignore_code)
    return d


def _save(d: Any) -> None:
    d.on_ok(wx.CommandEvent())


def _file(who: str = WHO) -> dict[str, Any]:
    with open(settings.profile_path(who), encoding="utf-8") as f:
        return json.load(f)


def _write_file(raw: dict[str, Any], who: str = WHO) -> None:
    os.makedirs(paths.PROFILES, exist_ok=True)
    with open(settings.profile_path(who), "w", encoding="utf-8") as f:
        json.dump(raw, f, indent=2)


def test_the_page_shows_the_reserve_the_profile_has(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_file({KEY: 35000})
    d = _open(frame, monkeypatch)
    try:
        assert d.keep_arnebia.GetValue() == 35000
    finally:
        d.Destroy()


def test_a_profile_without_the_key_shows_the_default_and_saves_without_changing_it(
        frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """An older profile has no such key. Opening and saving the window changes nothing in what the reserve is
    (the file gains every default, as any save does), nor in what else the file holds."""
    _write_file({"discard_key": "ctrl+x", "a_key_of_a_newer_version": [1, {"b": 2}]})
    d = _open(frame, monkeypatch)
    try:
        assert d.keep_arnebia.GetValue() == DEFAULT
        before = list(settings.load_profile(WHO))
        _save(d)
    finally:
        d.Destroy()
    saved = _file()
    assert saved[KEY] == DEFAULT and saved["discard_key"] == "ctrl+x"
    assert saved["a_key_of_a_newer_version"] == [1, {"b": 2}]
    assert list(settings.load_profile(WHO)) == before                  # nothing removed, renamed or reordered


@pytest.mark.parametrize("typed", [0, 1, 450, 100000, 1_000_000_000])
def test_a_value_typed_is_saved_as_it_is_and_0_is_a_value(frame: Any, monkeypatch: pytest.MonkeyPatch, typed: int) -> None:
    _write_file({KEY: 35000})
    d = _open(frame, monkeypatch)
    try:
        d.keep_arnebia.SetValue(typed)
        _save(d)
    finally:
        d.Destroy()
    assert _file()[KEY] == typed and settings.load_profile(WHO)[KEY] == typed


def test_cancel_changes_nothing(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_file({KEY: 35000})
    d = _open(frame, monkeypatch)
    try:
        d.keep_arnebia.SetValue(1)              # (the window is closed without saving)
    finally:
        d.Destroy()
    assert _file()[KEY] == 35000


@pytest.mark.parametrize(("stored", "kept"), [(3_000_000_000, 3_000_000_000), (-5, -5), ("many", DEFAULT),
                                               (None, DEFAULT), (2.5, DEFAULT)])
def test_a_value_the_field_cannot_show_is_not_rewritten_by_a_save_that_did_not_touch_it(
        frame: Any, monkeypatch: pytest.MonkeyPatch, stored: Any, kept: int) -> None:
    """A hand-edited value outside 0..1 000 000 000: the field shows the nearest it can, and saving the
    window for something else does not write that over the file's own."""
    _write_file({KEY: stored, "bag_full_at": 80})
    d = _open(frame, monkeypatch)
    try:
        assert 0 <= d.keep_arnebia.GetValue() <= 1_000_000_000
        d.full_at.SetValue(70)                  # something else is changed
        _save(d)
    finally:
        d.Destroy()
    saved = _file()
    assert saved["bag_full_at"] == 70
    assert saved[KEY] == kept        # (a value of the wrong type is the default on loading; a number stays as it was)


def test_the_reserve_is_this_characters_own_and_copying_supplies_does_not_copy_it(
        frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_file({KEY: 35000})
    theirs = {"restock": [{"item": "Large Red Potion", "min": 30, "stock": 200, "source": "buy"}], KEY: 1}
    d = _open(frame, monkeypatch)
    try:
        lines = d.copy_parts(theirs, ["supplies"], replace=False)
        assert any(r["item"] == "Large Red Potion" for r in d.supplies)
        assert d.keep_arnebia.GetValue() == 35000
        assert not any("reserve" in line.lower() for line in lines)
        _save(d)
    finally:
        d.Destroy()
    assert _file()[KEY] == 35000


def test_the_reserve_is_labelled_for_a_screen_reader(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The field has its own label, and its group says what the number does and when a change counts."""
    d = _open(frame, monkeypatch)
    try:
        assert d.keep_arnebia.GetName().replace("&", "") == "Never spend arnebia below"
        group = d.keep_arnebia.GetParent()
        title = group.GetLabel() if hasattr(group, "GetLabel") else ""
        assert "next run" in title and "tools" in title and "potions" in title
    finally:
        d.Destroy()
