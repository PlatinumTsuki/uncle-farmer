"""Run, Disabled items: what was disabled because the plan, script or keyboard profile it named was deleted
(engine/lost.py), as a list a screen reader reads one full sentence at a time, to repair.

Each sentence says what it is, what it named, whether that is there again and where it is set. Enable again
puts it back on (only when what it named is there), Choose another points it at a plan, script or keyboard
profile that is there, Open where it is set opens the window it is edited in, Keep disabled lets go of the
mark and leaves it off (not for a chain row or an Autopilot day: they have no switch of their own, so the button
is greyed out). A second group lists what is still on and names something that isn't there (left by
an older version, or deleted by hand): nothing was turned off for those, they can only be chosen another."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from typing import Any

import wx

from .. import lostmark, schedule, settings, speech
from ..engine import lost, uses
from ..i18n import _
from .common import CONTROL_GAP, Dialog, MARGIN, ask_warning, buttons, error, labeled, modal
from .listgestures import Act, ListGestures


SPEAK_LATER_MS = 500        # what was done is said after the list has moved to the next item


class DisabledDialog(Dialog):
    """The list. go: the entry the player asked to open the place of (the window that opened this one does it)."""

    def __init__(self, parent: wx.Window, scheduler: schedule.Scheduler | None, now: Callable[[], dt.datetime]) -> None:
        super().__init__(parent, title=_("Disabled items"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.scheduler, self.now = scheduler, now
        self.go: lost.Entry | None = None
        self.entries: list[lost.Entry] = []
        self.remaining = 0
        root = wx.BoxSizer(wx.VERTICAL)
        panel = wx.Panel(self)
        box = wx.BoxSizer(wx.VERTICAL)
        note = wx.StaticText(panel, label=_(
            "These were disabled because the plan, script or keyboard profile they name was deleted. Nothing was "
            "deleted from them. Make that thing again with the same name and they are enabled again by themselves, "
            "or choose another one here or where they are set."))
        note.Wrap(560)
        box.Add(note, 0, wx.BOTTOM, CONTROL_GAP)
        self.list = labeled(panel, box, _("&Items:"), lambda w: wx.ListBox(w, size=wx.Size(-1, 220)), 1)
        self.enable_btn, self.choose_btn, self.open_btn, self.keep_btn = buttons(
            panel, box, (_("&Enable again"), lambda e: self.enable()), (_("Choose &another..."), lambda e: self.choose()),
            (_("&Open where it is set"), lambda e: self.open_place()), (_("&Keep disabled"), lambda e: self.keep()))
        panel.SetSizer(box)
        root.Add(panel, 1, wx.EXPAND | wx.ALL, MARGIN)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.AddStretchSpacer()
        row.Add(wx.Button(self, wx.ID_CANCEL, _("&Close")))
        root.Add(row, 0, wx.EXPAND | wx.ALL, MARGIN)
        self.SetSizerAndFit(root)
        self.SetMinSize(wx.Size(600, 420))
        self.SetEscapeId(wx.ID_CANCEL)
        self.list.Bind(wx.EVT_LISTBOX, lambda e: self.sync())
        # the keys and the menu every list has: Enter enables the item again, Delete keeps it disabled (as the
        # buttons do), and the menu holds the four buttons. What was done is said by `done`, a moment after the list
        # has moved on (so the keys add nothing). A key that can't be used on the chosen item says so, and Enter
        # with nothing to enable does too (it doesn't go to the window)
        self.gestures = ListGestures(self.list, [
            Act("edit", _("&Enable again"), lambda: self.enable(), can=self.can_enable, silent=True),
            Act("", _("Choose &another..."), lambda: self.choose(), can=self.can_choose),
            Act("", _("&Open where it is set"), lambda: self.open_place()),
            Act("remove", _("&Keep disabled"), lambda: self.keep(), can=self.can_keep, silent=True),
        ], size=lambda: len(self.entries), hold_enter=True)
        self.fill()

    # ------------------------------------------------------------ the list
    def fill(self, select: int = 0) -> None:
        listing = lost.entries(self.scheduler, self.now())
        self.entries = list(listing)
        self.remaining = len([e for e in self.entries if e.group == 1])
        lines = [e.line for e in self.entries]
        if listing.unreadable:
            lines.append(_("Couldn't read: {places}. What is there may be missing from this list.",
                           places=", ".join(_(uses.PLACE_NAMES[w]) for w in listing.unreadable)))
        self.list.Set(lines or [_("Nothing is disabled, and nothing names something that is missing.")])
        if self.entries:
            self.list.SetSelection(max(0, min(select, len(self.entries) - 1)))
        self.sync()

    def selected(self) -> lost.Entry | None:
        i = self.list.GetSelection()
        return self.entries[i] if 0 <= i < len(self.entries) else None

    def sync(self) -> None:
        """Only what can be done to the selected item can be pressed."""
        e = self.selected()
        self.enable_btn.Enable(e is not None and e.group == 1 and not e.blocked)
        self.choose_btn.Enable(self.can_choose())
        self.open_btn.Enable(e is not None)
        self.keep_btn.Enable(self.can_keep())

    def can_enable(self) -> bool:
        """Enable again can be tried on what was disabled (a day that has passed is explained by it, not refused)."""
        e = self.selected()
        return e is not None and e.group == 1

    def can_choose(self) -> bool:
        e = self.selected()
        return e is not None and e.where != uses.SCRIPT_FILE

    def can_keep(self) -> bool:
        e = self.selected()
        return e is not None and lost.can_keep(e)

    # ------------------------------------------------------------ what can be done
    def done(self, back: lost.Back, select: int) -> None:
        """What was done is said once the list has changed and the screen reader has said the item it moved to
        (a line spoken before that is cut by it); what couldn't be done is a box, read when it opens."""
        if back.failed:
            error(self, "\n".join(back.failed))
        self.fill(select)
        self.list.SetFocus()
        text = back.spoken() if not back.failed else ""
        if text and SPEAK_LATER_MS > 0:
            wx.CallLater(SPEAK_LATER_MS, speech.speak, text)
        elif text:
            speech.speak(text)

    def enable(self) -> None:
        e = self.selected()
        if e is None or e.group != 1:
            speech.speak(_("{action} can't be used now.", action=self.enable_btn.GetLabelText()))
            return
        if e.blocked:
            error(self, _("It never runs again: its day has passed. Change its day in {where}.",
                          where=_(lost.WHERE[uses.SCHEDULE])))
            return
        if not lost.Known().exists(e.lost, _profile(e) if e.where == uses.LIST else None):
            error(self, _("{what} doesn't exist yet: make it again with the same name, or choose another one.",
                          what=lost.thing(e.lost)))
            return
        self.done(lost.turn_on([e], self.scheduler, self.now()), self.list.GetSelection())

    def keep(self) -> None:
        e = self.selected()
        if e is None or not lost.can_keep(e):
            speech.speak(_("{action} can't be used now.", action=self.keep_btn.GetLabelText()))
            return
        if not ask_warning(self, _("Keep it disabled? It stays off, and this list stops showing it, so nothing "
                                   "reminds you of what was deleted.")):
            return
        self.done(lost.keep_off([e], self.scheduler, self.now()), self.list.GetSelection())

    def choose(self) -> None:
        e = self.selected()
        if e is None or e.where == uses.SCRIPT_FILE:
            return
        options = lost.choices(e)
        if not options:
            error(self, _("There is no {kind} to choose yet.", kind=lost.kind_word(lostmark.split(e.lost)[0])))
            return
        with modal(wx.SingleChoiceDialog(self, _("Choose what it uses instead:"), _("Choose another"),
                                         [lostmark.split(o)[1] for o in options])) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            new = options[d.GetSelection()]
        self.done(lost.repoint([e], new, self.scheduler, self.now()), self.list.GetSelection())

    def open_place(self) -> None:
        e = self.selected()
        if e is not None:
            self.go = e
            self.EndModal(wx.ID_OK)


def _profile(e: lost.Entry) -> dict[str, Any]:
    """The profile of the character a list step belongs to (a keyboard profile is the character's to hold)."""
    return dict(settings.load_profile(e.owner))
