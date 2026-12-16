# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
"""The "Change key" window, more: the keys the bot always presses are never offered as "none", and a
modifier pressed earlier is not saved by another key's release."""

from __future__ import annotations

from typing import Any

import pytest

wx = pytest.importorskip("wx")

from conftest import as_kind  # noqa: E402
from test_key_dialog import Press, event, frame, quiet  # noqa: E402,F401  # pyright: ignore[reportUnusedImport]
from unclefarmer import settings  # noqa: E402
from unclefarmer.gui import common, profile  # noqa: E402


@pytest.mark.parametrize("name", ["discard_key", "enter_key", "esc_key", "action_menu_key", "teleport_key"])
def test_a_key_the_bot_always_presses_cannot_be_emptied(frame: Any, quiet: list[str],  # noqa: F811
                                                        monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    p = settings.load_profile("Hero")
    d = profile.AdvancedDialog(frame, "Hero", p)
    try:
        before = d.keys[name]
        assert before

        def press_ok_on_empty(self: common.KeyDialog) -> int:
            ended: list[int] = []
            self.EndModal = lambda code: ended.append(code)      # type: ignore[method-assign]
            assert not self.optional
            self.typed.ChangeValue("")
            self.on_ok(as_kind(wx.CommandEvent, None))
            return ended[0] if ended else wx.ID_CANCEL
        monkeypatch.setattr(common.KeyDialog, "ShowModal", press_ok_on_empty)
        common.select_row(d.key_list, [k for k, _label in profile.KEYS].index(name))
        d.change_key()
        assert d.keys[name] == before and len(quiet) == 1
    finally:
        d.Destroy()


def test_a_modifier_let_go_after_the_field_was_left_is_not_saved(frame: Any) -> None:  # noqa: F811
    with common.KeyDialog(frame, "Attack", "j") as d:
        d.on_key(event(Press(wx.WXK_ALT)))
        d.on_kill_focus(as_kind(wx.FocusEvent, type("E", (), {"Skip": lambda self: None})()))     # Alt+Tab away
        d.on_key_up(event(Press(wx.WXK_ALT)))
        assert d.typed.GetValue() == "j"


def test_only_the_modifier_that_was_pressed_is_taken_when_let_go(frame: Any) -> None:  # noqa: F811
    with common.KeyDialog(frame, "Attack", "j") as d:
        d.on_key(event(Press(wx.WXK_SHIFT, shift=True)))
        d.on_key_up(event(Press(wx.WXK_CONTROL)))          # a Ctrl held before the window was reached, let go now
        assert d.typed.GetValue() == "j"
        d.on_key_up(event(Press(wx.WXK_SHIFT)))
        assert d.typed.GetValue() == "shift"


def test_two_modifiers_together_are_no_key(frame: Any) -> None:  # noqa: F811
    with common.KeyDialog(frame, "Attack", "j") as d:
        d.on_key(event(Press(wx.WXK_CONTROL, ctrl=True)))
        d.on_key(event(Press(wx.WXK_SHIFT, shift=True, ctrl=True)))
        d.on_key_up(event(Press(wx.WXK_SHIFT, ctrl=True)))
        d.on_key_up(event(Press(wx.WXK_CONTROL)))
        assert d.typed.GetValue() == "j"


def test_a_modifier_held_down_repeating_is_still_taken_when_let_go(frame: Any) -> None:  # noqa: F811
    with common.KeyDialog(frame, "Attack", "j") as d:
        for _i in range(3):
            d.on_key(event(Press(wx.WXK_SHIFT, shift=True)))
        d.on_key_up(event(Press(wx.WXK_SHIFT)))
        assert d.typed.GetValue() == "shift"
