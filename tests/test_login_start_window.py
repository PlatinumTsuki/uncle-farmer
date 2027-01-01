# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
"""The real main window, no game open: F5 and the Start button are there for a script whose `login` line
names its character, which needs none (gui/mainparts/runs.names_login)."""

from __future__ import annotations

from typing import Any

import pytest

wx = pytest.importorskip("wx")

from test_shortcuts_real_window import window as window  # noqa: E402, F401  # pyright: ignore[reportUnusedImport]
from unclefarmer.engine import plan as plans  # noqa: E402


def choose(frame: Any, item: tuple[str, str]) -> None:
    """The Bot tab's Plan list, as the player picks in it."""
    frame.what.SetSelection(frame.items.index(item))
    event = wx.CommandEvent(wx.EVT_CHOICE.typeId, frame.what.GetId())
    event.SetEventObject(frame.what)
    frame.what.GetEventHandler().ProcessEvent(event)


def test_start_and_f5_follow_the_choice_with_no_game(window: Any) -> None:
    for name, text in (("night", 'login "Bob - S1"\nwait 1\n'), ("plain", "wait 1\n")):
        with open(plans.script_path(name), "w", encoding="utf-8") as f:
            f.write(text)
    window.games = []
    window.game_list.DeleteAllItems()
    window.fill_runs()
    f5 = window.action_items["run_start"]
    choose(window, ("script", "plain"))
    window.sync_action_menus()
    assert not window.start_btn.IsEnabled() and not f5.IsEnabled()
    choose(window, ("script", "night"))
    window.sync_action_menus()
    assert window.selected_pid() is None and window.start_btn.IsEnabled() and f5.IsEnabled()
    assert window.what.IsEnabled()
