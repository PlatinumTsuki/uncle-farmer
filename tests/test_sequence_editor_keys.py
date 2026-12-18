"""The lists of actions (Before and After farming) answer to the keys of the farming plan's list of spots:
Enter edits the selected action and Delete removes it. Editing and removing an action were reachable only
by the menu of the Applications key (and a double click); Enable/disable stays in that menu and in the
action's own window."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from unclefarmer.engine import triggers  # noqa: E402
from unclefarmer.gui.triggers import SequenceEditor  # noqa: E402


@pytest.fixture
def frame() -> Iterator[Any]:
    app = wx.GetApp() or wx.App(False)
    try:
        window = wx.Dialog(None)
    except Exception as e:                      # no desktop to make windows on
        pytest.skip("no windows here: %s" % e)
    yield window
    window.Destroy()
    app.ProcessPendingEvents()


def editor_in(window: Any, *actions: str) -> SequenceEditor:
    cfg = {"steps": [triggers.step(action, 0, True, False) for action in actions]}
    return SequenceEditor(window, cfg)


def spy_on(asked: list[int | None]) -> Any:
    def edit(index: int | None = None) -> None:
        asked.append(index)
    return edit


def key(code: int) -> Any:
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(code)
    return event


def focus_on(monkeypatch: pytest.MonkeyPatch, control: Any) -> None:
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: control))


def test_delete_in_the_list_removes_the_selected_action_and_keeps_the_place(
        frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    e = editor_in(frame, "restock", "clean_bag", "store_items")
    focus_on(monkeypatch, e.list)
    e.list.SetSelection(1)
    event = key(wx.WXK_DELETE)
    e.on_key(event)
    assert [r["action"] for r in e.rows] == ["restock", "store_items"]
    assert e.list.GetSelection() == 1 and not event.GetSkipped()


def test_enter_in_the_list_edits_the_selected_action(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    e = editor_in(frame, "restock", "clean_bag")
    asked: list[int | None] = []
    monkeypatch.setattr(e, "edit", spy_on(asked))
    focus_on(monkeypatch, e.list)
    e.list.SetSelection(1)
    event = key(wx.WXK_RETURN)
    e.on_key(event)
    assert asked == [1] and not event.GetSkipped()


@pytest.mark.parametrize("code", [wx.WXK_RETURN, wx.WXK_DELETE, wx.WXK_F5])
def test_the_keys_are_left_alone_off_the_list_or_with_nothing_selected_or_for_other_keys(
        frame: Any, monkeypatch: pytest.MonkeyPatch, code: int) -> None:
    e = editor_in(frame, "restock")
    asked: list[int | None] = []
    monkeypatch.setattr(e, "edit", spy_on(asked))
    e.list.SetSelection(0)
    focus_on(monkeypatch, None)                       # the focus is elsewhere in the window
    event = key(code)
    e.on_key(event)
    assert event.GetSkipped() and asked == [] and len(e.rows) == 1
    focus_on(monkeypatch, e.list)
    e.list.SetSelection(wx.NOT_FOUND)                 # nothing selected: Enter is the window's own
    event = key(code)
    e.on_key(event)
    assert event.GetSkipped() and asked == [] and len(e.rows) == 1
    e.list.SetSelection(0)
    event = key(code)
    e.on_key(event)
    assert event.GetSkipped() == (code == wx.WXK_F5)


def test_an_empty_list_takes_the_keys_without_failing(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    e = editor_in(frame)
    focus_on(monkeypatch, e.list)
    for code in (wx.WXK_RETURN, wx.WXK_DELETE):
        event = key(code)
        e.on_key(event)
        assert event.GetSkipped()
    assert e.rows == []


def test_two_lists_in_one_window_each_take_the_keys_of_their_own_list(
        frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    before = editor_in(frame, "restock", "clean_bag")
    after = editor_in(frame, "store_items", "restock")
    for editor in (before, after):
        editor.list.SetSelection(0)
    focus_on(monkeypatch, after.list)
    event = key(wx.WXK_DELETE)
    before.on_key(event)                              # the other list's handler lets it by
    assert event.GetSkipped() and len(before.rows) == 2
    after.on_key(event)
    assert [r["action"] for r in after.rows] == ["restock"] and len(before.rows) == 2
