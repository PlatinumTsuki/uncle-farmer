# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
"""The "Change key" window: a key that may stay unset can be emptied, and Shift, Ctrl or Alt only
count as a key when they are pressed alone (Shift+Tab leaves the field and must not save "shift")."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from conftest import as_kind, stand_in  # noqa: E402
from unclefarmer import settings  # noqa: E402
from unclefarmer.gui import common, profile  # noqa: E402


@pytest.fixture(scope="module")
def frame() -> Iterator[Any]:
    app = wx.App.Get() or wx.App(False)
    try:
        top = wx.Frame(None)
    except Exception as e:                      # no desktop to make windows on
        pytest.skip("no windows here: %s" % e)
    yield top
    top.Destroy()
    del app


class Press:
    """The part of a wx.KeyEvent the dialog reads."""

    def __init__(self, code: int, uni: int = 0, shift: bool = False, ctrl: bool = False) -> None:
        self.code, self.uni, self.shift, self.ctrl = code, uni, shift, ctrl
        self.skipped = False

    def GetKeyCode(self) -> int:
        return self.code

    def GetUnicodeKey(self) -> int:
        return self.uni

    def ControlDown(self) -> bool:
        return self.ctrl

    def AltDown(self) -> bool:
        return False

    def ShiftDown(self) -> bool:
        return self.shift

    def HasAnyModifiers(self) -> bool:
        return self.ctrl or self.shift

    def Skip(self) -> None:
        self.skipped = True


def event(press: Press) -> Any:
    return as_kind(wx.KeyEvent, press)


@pytest.fixture(autouse=True)
def quiet(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    said: list[str] = []
    monkeypatch.setattr(common, "_held", stand_in(common._held, lambda vk: False))
    monkeypatch.setattr(common.speech, "speak", stand_in(common.speech.speak, lambda text, interrupt=False: True))
    monkeypatch.setattr(common, "error", stand_in(common.error, lambda parent, message, title=None: said.append(message)))
    return said


def ended_with(d: common.KeyDialog, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    codes: list[int] = []
    monkeypatch.setattr(d, "EndModal", lambda code: codes.append(code))
    return codes


def test_shift_pressed_to_tab_out_of_the_field_is_not_saved(frame: Any) -> None:
    with common.KeyDialog(frame, "Attack", "j") as d:
        d.on_key(event(Press(wx.WXK_SHIFT, shift=True)))
        tab = Press(wx.WXK_TAB, shift=True)
        d.on_key(event(tab))
        assert tab.skipped
        assert d.typed.GetValue() == "j" and d.capture.GetValue() == "j"


def test_a_modifier_pressed_alone_is_taken_when_it_is_let_go(frame: Any) -> None:
    with common.KeyDialog(frame, "Attack", "j") as d:
        d.on_key(event(Press(wx.WXK_SHIFT, shift=True)))
        assert d.typed.GetValue() == "j"                       # still held: it may be the start of a combination
        d.on_key_up(event(Press(wx.WXK_SHIFT)))
        assert d.typed.GetValue() == "shift"
        d.on_key(event(Press(wx.WXK_CONTROL, ctrl=True)))
        d.on_key_up(event(Press(wx.WXK_CONTROL)))
        assert d.typed.GetValue() == "lctrl"


def test_a_modifier_held_for_a_combination_is_not_saved_alone(frame: Any) -> None:
    with common.KeyDialog(frame, "Attack", "j") as d:
        d.on_key(event(Press(wx.WXK_CONTROL, ctrl=True)))
        d.on_key(event(Press(ord("K"), ord("k"), ctrl=True)))
        d.on_key_up(event(Press(wx.WXK_CONTROL)))
        assert d.typed.GetValue() == "lctrl+k"


def test_a_key_that_may_stay_unset_can_be_emptied(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    with common.KeyDialog(frame, "Hearthstone hotkey", "h", optional=True) as d:
        codes = ended_with(d, monkeypatch)
        d.typed.ChangeValue("  ")
        d.on_ok(as_kind(wx.CommandEvent, None))
        assert codes == [wx.ID_OK] and d.value == ""


def test_a_required_key_is_never_emptied(frame: Any, quiet: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    with common.KeyDialog(frame, "Walk north", "up") as d:
        codes = ended_with(d, monkeypatch)
        d.typed.ChangeValue("")
        d.on_ok(as_kind(wx.CommandEvent, None))
        assert codes == [] and d.value == "up" and len(quiet) == 1


def test_an_optional_key_still_refuses_a_name_the_bot_cannot_press(frame: Any, quiet: list[str],
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    with common.KeyDialog(frame, "Hearthstone hotkey", "h", optional=True) as d:
        codes = ended_with(d, monkeypatch)
        d.typed.ChangeValue("banana")
        d.on_ok(as_kind(wx.CommandEvent, None))
        assert codes == [] and d.value == "h" and len(quiet) == 1


def test_the_keys_page_lets_an_optional_key_be_removed_and_not_a_required_one(
        frame: Any, quiet: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    """The character window's Keys page, with the real dialog: clearing the Name field and pressing OK."""
    p = settings.load_profile("Hero")
    p["hearthstone_key"] = "h"
    d = profile.AdvancedDialog(frame, "Hero", p)
    try:
        def press_ok_on_empty(self: common.KeyDialog) -> int:
            ended: list[int] = []
            self.EndModal = lambda code: ended.append(code)      # type: ignore[method-assign]
            self.typed.ChangeValue("")
            self.on_ok(as_kind(wx.CommandEvent, None))
            return ended[0] if ended else wx.ID_CANCEL
        monkeypatch.setattr(common.KeyDialog, "ShowModal", press_ok_on_empty)
        names = [k for k, _label in profile.KEYS]
        common.select_row(d.key_list, names.index("hearthstone_key"))
        d.change_key()
        assert d.keys["hearthstone_key"] == "" and d.key_list.GetItemText(names.index("hearthstone_key"), 1) == "none"
        common.select_row(d.key_list, names.index("use_key"))
        before = d.keys["use_key"]
        d.change_key()
        assert d.keys["use_key"] == before and before != ""
    finally:
        d.Destroy()
