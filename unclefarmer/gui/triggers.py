"""Ordered per-character Before/After actions, edited as part of Character settings."""
from __future__ import annotations

from typing import Any

import wx

from .. import keepkeys, lostmark, speech
from ..engine import keyboard, lost, plan, triggers
from ..i18n import _
from .common import Dialog, Form, MARGIN, buttons, error, labeled, ok_cancel, opens, read_decimal
from .listgestures import Act, ListGestures


class StepEditor(Dialog):
    def __init__(self, parent: wx.Window | None, row: dict[str, Any] | None = None, *,
                 keyboard_names: tuple[str, ...] = ()) -> None:
        super().__init__(parent, title=_("Trigger action"))
        row = row or triggers.step("restock")
        self.kept = keepkeys.unknown(row, triggers.STEP_KEYS)      # what a newer version put on the step: it stays on it
        self.keyboard_actions = [keyboard.ACTION_PREFIX + name for name in keyboard_names]
        self.actions = ([job for job, _label in triggers.TOOLS] + self.keyboard_actions
                        + ["script:" + name for name in plan.script_names()])
        self.missing: str | None = None
        # an action this version doesn't have (a newer version's): shown as it is, and kept while it is the one chosen
        self.foreign: str | None = None if triggers.known(row["action"]) else row["action"]
        if row["action"] not in self.actions:
            self.actions.append(row["action"])  # show a removed script so it can be repaired
            self.missing = row["action"]
        # turned off because the script or keyboard profile it names was deleted: it stays off, with its mark,
        # until it is repaired
        self.lost = str(row.get(lostmark.KEY) or "") if not row["enabled"] else ""
        self.fields: dict[str, Any] = {}
        box = wx.BoxSizer(wx.VERTICAL)
        form = Form(self)
        if self.lost:
            form.readonly(_("Why it is off:"), _("{gone}. Choose another action, or make it again, and "
                                                 "enable it.", gone=lost.gone(self.lost)), lines=2)
        self.action = form.choice(_("&Action:"), [triggers.what(a) for a in self.actions], self.actions.index(row["action"]))
        self.enabled = form.check(_("&Enabled"), row["enabled"])
        if self.lost:
            self.action.Bind(wx.EVT_CHOICE, lambda e: self.on_action())
        self.strict = form.check(_("&Must succeed: stop the sequence if this action fails"), row["deterministic"])
        self.delay = form.decimal(_("Delay after success (&seconds):"), row["delay"], 0, triggers.MAX_DELAY)
        box.Add(form.grid, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, MARGIN)
        note = wx.StaticText(self, label=_("The delay runs before the next enabled action. Zero starts it immediately; the last action has no delay."))
        note.Wrap(480)
        box.Add(note, 0, wx.LEFT | wx.RIGHT | wx.TOP, MARGIN)
        ok_cancel(self, box)
        self.SetSizerAndFit(box)
        self.Bind(wx.EVT_BUTTON, self.on_ok, id=wx.ID_OK)

    def on_action(self) -> None:
        """A step that is off because what it named was deleted, pointed at something that is there: that is the
        repair, so it is enabled with it (said, and the box can be unticked)."""
        i = self.action.GetSelection()
        if self.lost and 0 <= i < len(self.actions) and self.actions[i] != self.missing and not self.enabled.GetValue():
            self.enabled.SetValue(True)
            speech.speak(_("{label} is ticked: it names something that is there.", label=self.enabled.GetLabelText()))

    def read(self) -> dict[str, Any]:
        delay = read_decimal(self.delay)
        action = self.actions[self.action.GetSelection()]
        keeps = self.lost if not self.enabled.GetValue() and lostmark.same(self.lost, action) else ""
        row = triggers.step(action, delay, self.enabled.GetValue(), self.strict.GetValue(), keeps,
                            foreign=action == self.foreign)
        row.update(self.kept)
        if keeps or action == self.foreign:     # off, and still naming what was deleted (its delay changed, say); or a
            return row                          # newer version's action, left as it is
        if row["action"].startswith("script:") and row["action"][7:] not in plan.script_names():
            raise ValueError(_("That script no longer exists. Choose another action."))
        if row["action"].startswith(keyboard.ACTION_PREFIX) and row["action"] not in self.keyboard_actions:
            raise ValueError(_("That keyboard profile no longer exists. Choose another action."))
        return row

    def on_ok(self, _evt: wx.Event) -> None:
        try:
            self.fields = self.read()
        except ValueError as e:
            error(self, str(e))
            return
        self.EndModal(wx.ID_OK)


class SequenceEditor(wx.Panel):
    def __init__(self, parent: wx.Window, cfg: dict[str, Any], *, keyboard_names: tuple[str, ...] = ()) -> None:
        super().__init__(parent)
        self.rows: list[dict[str, Any]] = [dict(row) for row in cfg["steps"]]
        self.kept = keepkeys.unknown(cfg, ("steps",))      # what a newer version put on the list itself: it stays on it
        self.keyboard_names = keyboard_names
        box = wx.BoxSizer(wx.VERTICAL)
        self.list = labeled(self, box, _("Actions in execution &order:"), lambda w: wx.ListBox(w, size=wx.Size(-1, 150)), 1)
        buttons(self, box, (opens(_("&Add")), lambda e: self.edit()))
        buttons(self, box, (_("Move &up"), lambda e: self.move(-1)), (_("Move &down"), lambda e: self.move(1)))
        # the keys and the menu every list has (Enter would press the window's default button, which the
        # common keys take instead): Enter edits, Delete removes, Alt+Up and Down move, Ctrl+Space turns on or off
        self.gestures = ListGestures(self.list, [
            Act("add", _("&Add"), lambda: self.edit(), opens=True),
            Act("edit", _("&Edit"), lambda: self.edit(self.list.GetSelection()), opens=True),
            Act("toggle", _("Enable/&disable"), lambda: self.toggle(), state=self.is_on),
            Act("up", _("Move &up"), lambda: self.move(-1)),
            Act("down", _("Move do&wn"), lambda: self.move(1)),
            Act("remove", _("&Remove"), lambda: self.remove()),
        ], size=lambda: len(self.rows))
        self.SetSizer(box)
        self.fill()

    def is_on(self, index: int) -> bool:
        return bool(self.rows[index]["enabled"])

    def fill(self, select: int = 0) -> None:
        self.list.Set([_("{n}. {action} — {state}; delay {seconds} s; must succeed: {strict}", n=i + 1, action=triggers.what(row["action"]),
                         state=self.state(row), seconds=row["delay"],
                         strict=_("Yes") if row["deterministic"] else _("No"))
                       for i, row in enumerate(self.rows)])
        if self.rows:
            self.list.SetSelection(max(0, min(select, len(self.rows) - 1)))

    @staticmethod
    def state(row: dict[str, Any]) -> str:
        """Enabled, Disabled, or Disabled with why: what it named was deleted. A step of an action this version
        doesn't have says so (it stays in the list and fails when the run reaches it)."""
        if row["enabled"]:
            if not triggers.known(row["action"]):
                return _("Enabled, but this version doesn't have this action")
            return _("Enabled")
        if lostmark.valid(row.get(lostmark.KEY)):
            return _("Disabled: {gone}", gone=lost.gone(row[lostmark.KEY]))
        return _("Disabled")

    def value(self) -> dict[str, Any]:
        return {"steps": [dict(row) for row in self.rows], **self.kept}

    def edit(self, index: int | None = None) -> None:
        if index is not None and not 0 <= index < len(self.rows):
            return
        with StepEditor(self, self.rows[index] if index is not None else None, keyboard_names=self.keyboard_names) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            if index is None:
                self.rows.append(d.fields)
                index = len(self.rows) - 1
            else:
                self.rows[index] = d.fields
            self.fill(index)

    def move(self, direction: int) -> None:
        i = self.list.GetSelection()
        target = i + direction
        if 0 <= i < len(self.rows) and 0 <= target < len(self.rows):
            self.rows[i], self.rows[target] = self.rows[target], self.rows[i]
            self.fill(target)

    def remove(self) -> None:
        i = self.list.GetSelection()
        if 0 <= i < len(self.rows):
            self.rows.pop(i)
            self.fill(i)

    def toggle(self) -> None:
        i = self.list.GetSelection()
        if 0 <= i < len(self.rows):
            self.rows[i]["enabled"] = not self.rows[i]["enabled"]
            if self.rows[i]["enabled"]:
                self.rows[i].pop(lostmark.KEY, None)      # the player turned it on: it is theirs again
            self.fill(i)
