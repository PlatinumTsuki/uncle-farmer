"""What the tests of the common list keys share: a pretend NVDA that remembers what it was told, key
events, and a way to press a key in a list as the window's focus would take it. Real windows and real
list controls are used; only the desktop's focus and the speech are stood in for."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

import pytest

import wx

from unclefarmer import speech
from unclefarmer.gui import listgestures


class FakeNvda:
    """The entry points of nvdaControllerClient64.dll that speech.py calls."""

    def __init__(self) -> None:
        self.said: list[str] = []

    def nvdaController_testIfRunning(self) -> int:
        return 0

    def nvdaController_cancelSpeech(self) -> int:
        return 0

    def nvdaController_speakText(self, text: Any) -> int:
        self.said.append(text.value)
        return 0


def listen(monkeypatch: pytest.MonkeyPatch) -> FakeNvda:
    """NVDA is running: whatever the app says is kept in `said`."""
    nvda = FakeNvda()
    monkeypatch.setattr(speech, "_tried", True)
    monkeypatch.setattr(speech, "_dll", nvda)
    return nvda


class Key:
    """A key event with only what the list keys read, for the keys a real event can't be made for
    (a held key)."""

    def __init__(self, code: int, *, ctrl: bool = False, alt: bool = False, shift: bool = False,
                 meta: bool = False, repeat: bool = False) -> None:
        self.code, self.ctrl, self.alt, self.shift, self.meta, self.repeat = code, ctrl, alt, shift, meta, repeat
        self.skipped = False

    def GetKeyCode(self) -> int:  # noqa: N802 (wx's names)
        return self.code

    def ControlDown(self) -> bool:  # noqa: N802
        return self.ctrl

    def AltDown(self) -> bool:  # noqa: N802
        return self.alt

    def ShiftDown(self) -> bool:  # noqa: N802
        return self.shift

    def MetaDown(self) -> bool:  # noqa: N802
        return self.meta

    def IsAutoRepeat(self) -> bool:  # noqa: N802
        return self.repeat

    def Skip(self, skip: bool = True) -> None:  # noqa: N802
        self.skipped = skip

    def GetSkipped(self) -> bool:  # noqa: N802
        return self.skipped


def held(code: int, *, ctrl: bool = False, alt: bool = False, shift: bool = False, meta: bool = False,
         repeat: bool = False) -> wx.KeyEvent:
    """A Key standing in for a wx.KeyEvent (only the questions the list keys ask are answered): the
    typed event the lists' on_key takes, whose GetSkipped() tells whether it was left alone."""
    return cast("wx.KeyEvent", Key(code, ctrl=ctrl, alt=alt, shift=shift, meta=meta, repeat=repeat))


def key_event(code: int, *, ctrl: bool = False, alt: bool = False, shift: bool = False) -> wx.KeyEvent:
    event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    event.SetKeyCode(code)
    event.SetControlDown(ctrl)
    event.SetAltDown(alt)
    event.SetShiftDown(shift)
    return event


def focus_on(monkeypatch: pytest.MonkeyPatch, control: wx.Window | None) -> None:
    """The desktop's focus is on this control (None: on nothing the app knows)."""
    monkeypatch.setattr(listgestures, "focused", lambda: control)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: control))


def press(monkeypatch: pytest.MonkeyPatch, window: wx.Window, control: wx.Window | None, code: int, *,
          ctrl: bool = False, alt: bool = False, shift: bool = False) -> wx.KeyEvent:
    """Send the key to the window as a real key press would while `control` has the focus; the event is
    returned, GetSkipped() telling whether the window left it to the control (or the default button)."""
    focus_on(monkeypatch, control)
    event = key_event(code, ctrl=ctrl, alt=alt, shift=shift)
    window.ProcessEvent(event)
    return event


def texts(control: Any) -> list[str]:
    """What a list shows, row by row (a report list: its first column)."""
    if isinstance(control, wx.ListCtrl):
        return [control.GetItemText(i) for i in range(control.GetItemCount())]
    return [control.GetString(i) for i in range(control.GetCount())]


def menu_of(monkeypatch: pytest.MonkeyPatch) -> list[list[tuple[str, Callable[..., object], bool]]]:
    """Catch the menus the lists would open instead of opening them: each call adds the entries
    (label with its key, handler, enabled) to the returned list."""
    shown: list[list[tuple[str, Callable[..., object], bool]]] = []

    def popup(control: Any, entries: Any, *, restore_focus: bool = True) -> None:
        shown.append(list(entries))
    monkeypatch.setattr(listgestures, "popup_actions", popup)
    return shown


def choose_in_menu(control: Any, monkeypatch: pytest.MonkeyPatch, label: str) -> None:
    """The menu opens on this control and the entry with this label is chosen, as the real menu does it: the
    entry's handler runs inside PopupMenu, and when the menu closes the list takes the focus back unless
    the entry put it elsewhere on purpose. (The desktop's menu itself is the one thing stood in for.)"""
    def popup(menu: wx.Menu) -> bool:
        item = next(i for i in menu.GetMenuItems() if i.GetItemLabelText().split("\t")[0] == label)
        menu.ProcessEvent(wx.CommandEvent(wx.wxEVT_MENU, item.GetId()))
        return True
    monkeypatch.setattr(control, "PopupMenu", popup)
    control.GetEventHandler().ProcessEvent(wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU, control.GetId(), wx.DefaultPosition))


def where_focus_goes(monkeypatch: pytest.MonkeyPatch, **controls: Any) -> list[str]:
    """The controls that are given the focus from now on, by their names in this call, in order."""
    given: list[str] = []
    for name, control in controls.items():
        monkeypatch.setattr(control, "SetFocus", lambda name=name: given.append(name))
    return given
