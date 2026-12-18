"""The construction report's reader may be known by a name only (a profile not yet tied to the game's id,
or a window that knows just the name): that is told by the name, while two characters known by their ids
stay two characters."""

from __future__ import annotations

from typing import Any

import pytest

from unclefarmer import settings
from unclefarmer.engine import constructionscan as hr

HERO = settings.character_profile("Hero", 7, "S1")
HERO_S2 = settings.character_profile("Hero", 7, "S2")
OTHER_HERO = settings.character_profile("Hero", 8, "S1")


def test_a_name_only_key_is_the_same_character_once_the_id_is_known() -> None:
    assert hr.written_by({"by": "Hero", "by_key": "Hero"}, HERO)


def test_a_full_key_is_the_same_character_when_only_the_name_is_known() -> None:
    assert hr.written_by({"by": "Hero", "by_key": HERO}, "Hero")


def test_a_name_only_key_is_not_another_name() -> None:
    assert not hr.written_by({"by": "Bob", "by_key": "Bob"}, HERO)
    assert not hr.written_by({"by": "Hero", "by_key": HERO}, "Bob")


def test_two_known_ids_stay_two_characters_whatever_the_name() -> None:
    assert not hr.written_by({"by": "Hero", "by_key": OTHER_HERO}, HERO)
    assert not hr.written_by({"by": "Hero", "by_key": HERO_S2}, HERO)


def wx_or_skip() -> Any:
    return pytest.importorskip("wx")


def test_the_window_note_names_a_reader_even_when_the_report_keeps_none() -> None:
    wx = wx_or_skip()
    from unclefarmer.gui import chores as chores_gui
    app = wx.GetApp() or wx.App(False)
    assert app
    mp = pytest.MonkeyPatch()
    mp.setattr(chores_gui.constructionscan, "load", lambda: {"by": "", "by_key": HERO, "rows": [["x", 1.0]]})
    parent = wx.Frame(None)
    try:
        d = chores_gui.ConstructionScanDialog(parent, True, settings.character_profile("Bob", 9, "S1"))
        notes = [w.GetLabel() for w in d.GetChildren() if isinstance(w, wx.StaticText) and "To publish" in w.GetLabel()]
        assert notes and "read by ?" in notes[0]
        d.Destroy()
    finally:
        parent.Destroy()
        mp.undo()
