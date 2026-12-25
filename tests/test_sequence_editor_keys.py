"""The lists of actions (Before and After farming) answer to the keys every list you edit has (the farming
plan's list of spots was the first): Enter edits the selected action, Delete removes it, Alt+Up and
Alt+Down move it, Ctrl+Space turns it on or off, Ctrl+N adds one. Editing and removing an action were
reachable only by the menu of the Applications key (and a double click)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from gesture_tools import listen, press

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


def test_delete_in_the_list_removes_the_selected_action_and_keeps_the_place(
        frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    e = editor_in(frame, "restock", "clean_bag", "store_items")
    e.list.SetSelection(1)
    event = press(monkeypatch, frame, e.list, wx.WXK_DELETE)
    assert [r["action"] for r in e.rows] == ["restock", "store_items"]
    assert e.list.GetSelection() == 1 and not event.GetSkipped()
    assert nvda.said and nvda.said[0].startswith("Removed: 2. ")


def test_enter_in_the_list_edits_the_selected_action(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    e = editor_in(frame, "restock", "clean_bag")
    asked: list[int | None] = []
    monkeypatch.setattr(e, "edit", spy_on(asked))
    e.list.SetSelection(1)
    event = press(monkeypatch, frame, e.list, wx.WXK_RETURN)
    assert asked == [1] and not event.GetSkipped()


def test_the_other_keys_of_every_list_work_here_too(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    e = editor_in(frame, "restock", "clean_bag", "store_items")
    asked: list[int | None] = []
    monkeypatch.setattr(e, "edit", spy_on(asked))
    e.list.SetSelection(0)
    press(monkeypatch, frame, e.list, wx.WXK_DOWN, alt=True)
    assert [r["action"] for r in e.rows] == ["clean_bag", "restock", "store_items"] and e.list.GetSelection() == 1
    assert nvda.said[-1].startswith("Moved to place 2 of 3: 2. ")
    press(monkeypatch, frame, e.list, wx.WXK_SPACE, ctrl=True)
    assert not e.rows[1]["enabled"] and nvda.said[-1].startswith("Turned off: 2. ") and "Disabled" in nvda.said[-1]
    press(monkeypatch, frame, e.list, ord("N"), ctrl=True)
    assert asked == [None]                                   # Add: a new action


@pytest.mark.parametrize("code", [wx.WXK_RETURN, wx.WXK_DELETE, wx.WXK_F5])
def test_the_keys_are_left_alone_off_the_list_or_for_other_keys(
        frame: Any, monkeypatch: pytest.MonkeyPatch, code: int) -> None:
    e = editor_in(frame, "restock")
    asked: list[int | None] = []
    monkeypatch.setattr(e, "edit", spy_on(asked))
    e.list.SetSelection(0)
    event = press(monkeypatch, frame, None, code)             # the focus is elsewhere in the window
    assert event.GetSkipped() and asked == [] and len(e.rows) == 1
    event = press(monkeypatch, frame, e.list, code)
    assert event.GetSkipped() == (code == wx.WXK_F5)


def test_enter_with_nothing_selected_is_the_windows_own_but_delete_says_it_cannot(
        frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    e = editor_in(frame, "restock")
    asked: list[int | None] = []
    monkeypatch.setattr(e, "edit", spy_on(asked))
    e.list.SetSelection(wx.NOT_FOUND)                 # nothing selected: Enter is the window's own
    assert press(monkeypatch, frame, e.list, wx.WXK_RETURN).GetSkipped() and asked == [] and nvda.said == []
    assert not press(monkeypatch, frame, e.list, wx.WXK_DELETE).GetSkipped()
    assert nvda.said == ["Remove can't be used now."] and len(e.rows) == 1


def test_an_empty_list_takes_the_keys_without_failing(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    nvda = listen(monkeypatch)
    e = editor_in(frame)
    assert press(monkeypatch, frame, e.list, wx.WXK_RETURN).GetSkipped()
    assert not press(monkeypatch, frame, e.list, wx.WXK_DELETE).GetSkipped()
    assert e.rows == [] and nvda.said == ["Remove can't be used now."]


def test_two_lists_in_one_window_each_take_the_keys_of_their_own_list(
        frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    before = editor_in(frame, "restock", "clean_bag")
    after = editor_in(frame, "store_items", "restock")
    for editor in (before, after):
        editor.list.SetSelection(0)
    press(monkeypatch, frame, after.list, wx.WXK_DELETE)       # the other list's rows are not touched
    assert [r["action"] for r in after.rows] == ["restock"] and len(before.rows) == 2
    press(monkeypatch, frame, before.list, wx.WXK_DELETE)
    assert [r["action"] for r in before.rows] == ["clean_bag"] and len(after.rows) == 1
