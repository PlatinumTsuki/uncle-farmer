"""Run, Character chain: the characters that farm one after the other in one game, in order, each with
its plan, Autopilot day or Gathering settings (engine/chain.py)."""

from __future__ import annotations

from collections.abc import Sequence

import wx

from .. import settings
from ..engine import chain, lost
from ..i18n import N_, _
from .common import Dialog, Form, buttons, error, info, labeled, ok_cancel
from .listgestures import Act, ListGestures

END_LABELS = (("stay", N_("Stay logged in on the last character")), ("close", N_("Close the game")))
AUTOPILOT = "autopilot"


def plan_called(plan: str, plans: Sequence[str]) -> str | None:
    """The plan as the plans are called: exactly, else the same name in another case (Windows doesn't tell a
    file called Night from one called night); None when there is none."""
    if plan in plans:
        return plan
    return next((p for p in plans if p.casefold() == plan.casefold()), None)


def row_label(row: chain.Row, done: bool, plans: Sequence[str] | None = None) -> str:
    """The row as the chain's list reads it. plans: the plans there are, so that a row naming one that isn't
    there says so (None: not known, nothing said)."""
    if row.do == "gather":
        what = _("Gathering")
    elif row.do == AUTOPILOT:
        what = _("its Autopilot day")
    else:
        what = _("plan {plan}", plan=row.plan)
    text = _("{name}: {what}", name=settings.profile_display(row.profile), what=what)
    if row.lost:           # its plan was deleted: the chain leaves the row out until it is changed
        text = _("{row} (disabled: {lost} was deleted)", row=text, lost=lost.thing(row.lost))
    elif row.do == "plan" and plans is not None and plan_called(row.plan, plans) is None:
        text = _("{row} (the plan doesn't exist)", row=text)      # (left by an older version, or deleted by hand)
    return _("{row} (done today)", row=text) if done else text


class AddRowDialog(Dialog):
    """One more character for the chain, and what it does. current: a row to change instead (its character
    is the one it has; a row whose plan was deleted, or isn't there, starts on "choose", never on another
    answer: pressing Change must not turn it into something else by itself)."""

    def __init__(self, parent: wx.Window, characters: Sequence[str], plans: Sequence[str],
                 taken: Sequence[str] = (), current: chain.Row | None = None) -> None:
        super().__init__(parent, title=_("Change what a character does") if current else _("Add a character to the chain"))
        # one row per character: its done mark is by character, so a second row would never run
        self.characters = [c for c in characters if not any(settings.same_character(c, t) for t in taken)]
        self.actions = [(AUTOPILOT, ""), ("gather", "")] + [("plan", p) for p in plans]
        names = [_("Its Autopilot day"), _("Gathering")] + [_("Plan {plan}", plan=p) for p in plans]
        self.unset = _("Choose what it does: the plan it had was deleted.")      # (said when "choose" is left as it is)
        now = 0
        if current is not None:
            plan = plan_called(current.plan, plans) if current.do == "plan" else ""
            want = None if plan is None else (current.do, plan)
            if current.lost or want is None or want not in self.actions:
                missing = not current.lost
                self.actions.insert(0, ("", ""))
                names.insert(0, _("(choose: {lost} doesn't exist)", lost=lost.thing("plan:" + current.plan)) if missing
                              else _("(choose: {lost} was deleted)", lost=lost.thing(current.lost)))
                if missing:
                    self.unset = _("Choose what it does: the plan it had doesn't exist.")
            else:
                now = self.actions.index(want)
        self.row: chain.Row | None = None
        root = wx.BoxSizer(wx.VERTICAL)
        f = Form(self)
        mine = next((i for i, c in enumerate(self.characters)
                     if current is not None and settings.same_character(c, current.profile)), 0)
        self.who = f.choice(_("C&haracter:"), [settings.profile_display(c) for c in self.characters], mine)
        self.what = f.choice(_("&What it does:"), names, now)
        root.Add(f.grid, 0, wx.EXPAND | wx.ALL, 12)
        ok_cancel(self, root, _("&Change") if current else _("&Add"))
        self.SetSizerAndFit(root)
        self.Bind(wx.EVT_BUTTON, self.on_ok, id=wx.ID_OK)

    def on_ok(self, _evt: wx.CommandEvent) -> None:
        i, w = self.who.GetSelection(), self.what.GetSelection()
        if not 0 <= i < len(self.characters):
            error(self, _("Choose a character. Only characters whose account the bot knows can be in the chain: "
                          "log in to one once by hand."))
            return
        action, plan = self.actions[max(0, w)]
        if not action:
            error(self, self.unset)
            return
        self.row = chain.Row(self.characters[i], action, plan)
        self.EndModal(wx.ID_OK)


class ChainDialog(Dialog):
    """The chain's rows and its end. Save keeps them; Start the chain saves and starts it (ID_YES)."""

    def __init__(self, parent: wx.Window, characters: Sequence[str], plans: Sequence[str]) -> None:
        super().__init__(parent, title=_("Character chain"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.characters, self.plans = list(characters), list(plans)
        self.rows, end = chain.load()
        root = wx.BoxSizer(wx.VERTICAL)
        panel = wx.Panel(self)
        box = wx.BoxSizer(wx.VERTICAL)
        note = wx.StaticText(panel, label=_(
            "The characters run one after the other in the selected game. Each one logs in using its saved "
            "account and runs its plan, Autopilot day, or Gathering. It is done for the "
            "game's day when its run ends by itself; then the next one comes. Stop ends the whole chain. A "
            "farming character with more than 10 minutes of drop time left may run again once the others are done. "
            "Gathering uses the character's Tools, Gathering settings."))
        note.Wrap(560)
        box.Add(note, 0, wx.BOTTOM, 8)
        self.list = labeled(panel, box, _("Characters, in &order:"), lambda w: wx.ListBox(w, size=wx.Size(-1, 160)), 1)
        buttons(panel, box, (_("A&dd..."), self.on_add), (_("Chan&ge..."), self.on_change), (_("&Remove"), self.on_remove),
                (_("Move &up"), lambda e: self.move(-1)), (_("Move do&wn"), lambda e: self.move(1)))
        # the keys and the menu every list has: Enter changes the chosen character (with none chosen it is the
        # window's Save button's, as it was), Ctrl+N adds, Delete removes, Alt+Up and Down move
        self.gestures = ListGestures(self.list, [
            Act("add", _("A&dd..."), lambda: self.on_add()),
            Act("edit", _("Chan&ge..."), lambda: self.on_change()),
            Act("up", _("Move &up"), lambda: self.move(-1)),
            Act("down", _("Move do&wn"), lambda: self.move(1)),
            Act("remove", _("&Remove"), lambda: self.on_remove()),
        ], size=lambda: len(self.rows))
        f = Form(panel)
        self.end = f.choice(_("At the &end of the chain:"), [_(label) for _key, label in END_LABELS],
                            [k for k, _label in END_LABELS].index(end))
        box.Add(f.grid, 0, wx.TOP, 8)
        buttons(panel, box, (_("&Let every character run again today"), self.on_again))
        panel.SetSizer(box)
        root.Add(panel, 1, wx.EXPAND | wx.ALL, 12)
        ok_cancel(self, root, _("&Save"), extra=[(_("Start the c&hain"), self.on_start)])
        self.SetSizerAndFit(root)
        self.SetMinSize(wx.Size(560, 420))
        self.Bind(wx.EVT_BUTTON, self.on_ok, id=wx.ID_OK)
        self.show()

    def show(self, select: int = 0) -> None:
        done = chain.done_today()
        self.list.Set([row_label(r, r.profile in done, self.plans) for r in self.rows])
        if self.rows:
            self.list.SetSelection(max(0, min(select, len(self.rows) - 1)))

    def on_add(self, _evt: object = None) -> None:
        if not self.characters:
            error(self, _("No character can be logged in by the bot yet: log in to each one once by hand, so its "
                          "account is known."))
            return
        if all(any(settings.same_character(c, r.profile) for r in self.rows) for c in self.characters):
            error(self, _("Every character the bot can log in is in the chain already."))
            return
        with AddRowDialog(self, self.characters, self.plans, [r.profile for r in self.rows]) as d:
            if d.ShowModal() == wx.ID_OK and d.row is not None:
                self.rows.append(d.row)
                self.show(len(self.rows) - 1)
                self.list.SetFocus()

    def on_change(self, _evt: object = None) -> None:
        """Change what the selected character does, keeping its place in the chain (the way to repair a row
        whose plan was deleted)."""
        i = self.list.GetSelection()
        if not 0 <= i < len(self.rows):
            return
        others = [r.profile for j, r in enumerate(self.rows) if j != i]
        mine = self.rows[i].profile
        known = self.characters if any(settings.same_character(c, mine) for c in self.characters) \
            else [*self.characters, mine]            # (its own character stays, whether the bot can log it in or not)
        with AddRowDialog(self, known, self.plans, others, self.rows[i]) as d:
            if d.ShowModal() == wx.ID_OK and d.row is not None:
                self.rows[i] = d.row
                self.show(i)
                self.list.SetFocus()

    def on_remove(self, _evt: object = None) -> None:
        i = self.list.GetSelection()
        if 0 <= i < len(self.rows):
            del self.rows[i]
            self.show(i)
            self.list.SetFocus()

    def move(self, step: int) -> None:
        i = self.list.GetSelection()
        j = i + step
        if i < 0 or not 0 <= j < len(self.rows):
            return
        self.rows[i], self.rows[j] = self.rows[j], self.rows[i]
        self.show(j)
        self.list.SetFocus()

    def on_again(self, _evt: object = None) -> None:
        chain.clear()
        self.show(max(0, self.list.GetSelection()))
        info(self, _("Every character of the chain can run again today."))

    def save(self) -> bool:
        if not self.rows:
            error(self, _("Add at least one character to the chain."))
            return False
        try:
            chain.save(self.rows, END_LABELS[max(0, self.end.GetSelection())][0])
        except OSError as e:
            error(self, _("The chain couldn't be saved: {err}", err=e))
            return False
        return True

    def on_ok(self, _evt: wx.CommandEvent) -> None:
        if self.save():
            self.EndModal(wx.ID_OK)

    def on_start(self, _evt: object = None) -> None:
        if self.save():
            self.EndModal(wx.ID_YES)
