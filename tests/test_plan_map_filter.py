"""The plan editor's Map tab with simulated game and character-sheet snapshots."""

from __future__ import annotations

from contextlib import nullcontext
from typing import Any

import pytest

from unclefarmer import atlas
from unclefarmer.engine import plan

wx = pytest.importorskip("wx")


def test_logged_in_character_can_filter_maps_by_sheet_level(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import plan as gui

    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    errors: list[str] = []
    def error(_window: Any, message: str) -> None:
        errors.append(message)

    monkeypatch.setattr(gui, "error", error)
    level = 71
    snap: dict[str, Any] = {"ok": True, "self": {"id": 1234, "name": "Hero", "sheet": {"level": level, "age": 0}}}
    dialog = gui.StepDialog(frame, plan.new_step(), lambda: snap)
    event = wx.CommandEvent(wx.EVT_CHECKBOX.typeId, dialog.for_level.GetId())
    try:
        dialog.for_level.SetValue(True)
        dialog.for_level.GetEventHandler().ProcessEvent(event)
        assert errors == []
        assert dialog.for_level.GetValue()
        assert dialog.items == atlas.maps_for_level(level)
        lower = dialog.items[-1][0]          # (the game makers' test map, which listed every level, is not offered)
        dialog.fill(select=lower)
        assert dialog.selected() == lower
        dialog.for_level.SetValue(False)
        dialog.for_level.GetEventHandler().ProcessEvent(event)
        assert dialog.items == dialog.all_farming
    finally:
        dialog.Destroy()
        frame.Destroy()
        app.ProcessPendingEvents()


@pytest.mark.parametrize("change_character", [False, True])
def test_missing_or_stale_sheet_is_requested_from_selected_game(
        monkeypatch: pytest.MonkeyPatch, change_character: bool) -> None:
    from unclefarmer.gui import plan as gui

    class Link:
        def json(self, command: str) -> dict[str, Any]:
            assert command == "mem self"
            if requested:
                return {"id": 2345 if change_character else 1234, "sheet": {"level": 71, "age": 0}}
            return {"id": 1234, "sheet": {"level": 20, "age": 200}}

        def send(self, command: str) -> str:
            assert command == "ask sheet"
            requested.append(command)
            return "error: too soon"

    def connect(pid: int, timeout: float) -> nullcontext[Link]:
        assert pid == 42 and timeout > 0
        return nullcontext(Link())

    requested: list[str] = []
    monkeypatch.setattr(gui, "AgentLink", connect)
    assert gui.level_for_game(42) == (None if change_character else 71)
    assert requested == ["ask sheet"]


@pytest.mark.parametrize("level", [1, 2, 120])
def test_a_level_with_no_map_says_so_and_keeps_the_list(monkeypatch: pytest.MonkeyPatch, level: int) -> None:
    from unclefarmer.gui import plan as gui

    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    errors: list[str] = []

    def error(_window: Any, message: str) -> None:
        errors.append(message)

    monkeypatch.setattr(gui, "error", error)
    snap: dict[str, Any] = {"self": {"id": 1234, "name": "Hero", "sheet": {"level": level, "age": 0}}}
    dialog = gui.StepDialog(frame, plan.new_step(), lambda: snap)
    try:
        before = dialog.selected()
        dialog.for_level.SetValue(True)
        event = wx.CommandEvent(wx.EVT_CHECKBOX.typeId, dialog.for_level.GetId())
        dialog.for_level.GetEventHandler().ProcessEvent(event)
        assert not dialog.for_level.GetValue()
        assert len(errors) == 1 and "level %d" % level in errors[0]
        assert dialog.items == dialog.all_farming and dialog.selected() == before
    finally:
        dialog.Destroy()
        frame.Destroy()
        app.ProcessPendingEvents()


def test_unavailable_character_level_has_its_own_message(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import plan as gui

    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    errors: list[str] = []

    def error(_window: Any, message: str) -> None:
        errors.append(message)

    monkeypatch.setattr(gui, "error", error)
    dialog = gui.StepDialog(frame, plan.new_step(), lambda: {"self": {"id": 1234}})
    try:
        dialog.for_level.SetValue(True)
        event = wx.CommandEvent(wx.EVT_CHECKBOX.typeId, dialog.for_level.GetId())
        dialog.for_level.GetEventHandler().ProcessEvent(event)
        assert not dialog.for_level.GetValue()
        assert len(errors) == 1 and "Couldn't read the character's level" in errors[0]
        assert dialog.items == dialog.all_farming
    finally:
        dialog.Destroy()
        frame.Destroy()
        app.ProcessPendingEvents()
