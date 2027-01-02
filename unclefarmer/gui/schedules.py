"""Run, Schedules: plans and scripts started at set times (unclefarmer/schedule.py does the timing).

The list says what runs, for whom, when, when next, and whether it is on; Add, Edit, Turn on or
off, Skip this time (only while one waits to start), Delete and History act on the selected one. Every
change is saved straight away.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Sequence

import wx

from .. import lostmark, schedule, settings, speech
from ..engine import lost
from ..i18n import N_, _
from .common import (Dialog, Form, MARGIN, SECTION_GAP, ask, buttons, error, first_selected, labeled, ok_cancel,
                     opens, page, pick, select_row, show_text, tabs, when_destroyed)
from .listgestures import Act, ListGestures

Item = tuple[str, str]          # ("plan" | "script", name), as the Plans tab lists them
Now = Callable[[], dt.datetime]
CLOCK_MS = 1000              # how often the open window looks whether a time waits to start
# The weekday boxes of a schedule, in the order of schedule.DAY_NAMES. The names themselves also write the
# schedule's sentence ("Monday, Friday"), which must not carry an Alt letter, so each box has its own text.
DAY_BOXES = (N_("&Monday"), N_("T&uesday"), N_("&Wednesday"), N_("T&hursday"), N_("&Friday"), N_("Saturda&y"),
             N_("Su&nday"))


def when_next(s: schedule.Schedule, now: dt.datetime) -> str:
    t = schedule.next_due(s, now)
    if t is None:
        if not s.get("enabled") and lostmark.valid(s.get(schedule.LOST)):
            return _("disabled: {what} was deleted", what=lost.thing(str(s[schedule.LOST])))
        return _("never again") if s.get("enabled") else _("off")
    if t <= now:
        return _("now (waiting to start)")
    return t.strftime("%a %d %b %H:%M")


def history_text(s: schedule.Schedule) -> str:
    rows = list(reversed(s.get("history") or []))
    if not rows:
        return _("Nothing has happened yet.")
    out: list[str] = []
    for h in rows:
        outcome = schedule.OUTCOMES.get(str(h.get("outcome")), str(h.get("outcome")))
        if h.get("outcome") in (schedule.DISABLED, schedule.ENABLED):       # (not an occurrence: nothing was due)
            line = _("{at}: {outcome}", at=h.get("at"), outcome=_(outcome))
        else:
            line = _("{at}: {outcome} (due {due})", at=h.get("at"), outcome=_(outcome), due=h.get("due"))
        if h.get("detail"):
            line += " - " + str(h["detail"])
        out.append(line)
    return "\n".join(out)


def character_index(keys: Sequence[str], current: str) -> int | None:
    """Which of the known characters a schedule names: its key or, for a schedule an older version
    wrote, the label the list shows or the plain name, in any case - when exactly one fits (the way
    the schedule finds its game when it is due, mainparts/scheduling.py)."""
    if current in keys:
        return list(keys).index(current)
    want = current.strip().casefold()
    found = [i for i, key in enumerate(keys) if want in (key.casefold(), settings.profile_display(key).casefold(),
                                                          settings.profile_name(key).casefold())]
    return found[0] if want and len(found) == 1 else None


class EditScheduleDialog(Dialog):
    """One schedule's fields. fields: what to save once OK is pressed. Editing one never swaps its plan
    or its character for another: one that is gone (or named in a way that fits two) stays in the
    lists, as it was saved, until the player chooses another."""

    def __init__(self, parent: wx.Window, items: Sequence[Item], label: Callable[[Item], str],
                 characters: Sequence[str], now: Now, s: schedule.Schedule | None = None) -> None:
        super().__init__(parent, title=_("Edit schedule") if s else _("New schedule"))
        editing = s is not None
        self.items, self.now = list(items), now
        self.fields: schedule.Schedule = {}
        start = now() + dt.timedelta(hours=1)
        s = s or {"item": "", "character": characters[0] if characters else "", "repeat": schedule.DAILY,
                  "time": start.strftime("%H:%M"), "date": start.strftime("%Y-%m-%d"), "days": [], "enabled": True}
        root = wx.BoxSizer(wx.VERTICAL)
        f = Form(self)
        saved = schedule.item_of(s) if s.get("item") else ("", "")
        names = [label(i) for i in self.items]
        self.missing: Item | None = None
        # turned off because what it named was deleted (it stays off, with its mark, until it is repaired)
        self.lost = str(s.get(schedule.LOST) or "") if editing and not s.get("enabled", True) else ""
        if editing and saved not in self.items:
            self.items.append(saved)
            self.missing = saved
            names.append(_("{what} (no longer exists)", what=label(saved)))
        if self.lost:
            f.readonly(_("Why it is off:"), _("{what} was deleted. Choose another action, or make it again, and "
                                              "turn it on.", what=lost.thing(self.lost)), lines=2)
        self.what = f.choice(_("&Action:"), names, pick(self.items, saved))
        if self.lost:
            self.what.Bind(wx.EVT_CHOICE, lambda e: self.on_action())
        current = str(s.get("character") or "")
        self.character_keys = list(characters)
        selected = character_index(self.character_keys, current)
        if selected is None and editing and current:
            self.character_keys.append(current)
            selected = len(self.character_keys) - 1
        labels = [settings.profile_display(character) for character in self.character_keys]
        self.who = f.choice(_("&Character:"), labels, selected or 0)
        self.repeat = f.choice(_("&Repeat:"), [_(schedule.REPEAT_NAMES[r]) for r in schedule.REPEATS],
                               pick(list(schedule.REPEATS), s.get("repeat"), 1))
        self.date = f.text(_("&Date (year-month-day):"), s.get("date") or start.strftime("%Y-%m-%d"))
        self.time = f.text(_("&Time (hours:minutes):"), s.get("time") or "")
        self.days = [f.check(_(name), i in (s.get("days") or [])) for i, name in enumerate(DAY_BOXES)]
        self.enabled = f.check(_("Turned &on"), s.get("enabled", True))
        root.Add(f.grid, 0, wx.EXPAND | wx.ALL, 12)
        ok_cancel(self, root, _("&Save"))
        self.SetSizerAndFit(root)
        self.repeat.Bind(wx.EVT_CHOICE, lambda e: self.sync())
        self.Bind(wx.EVT_BUTTON, self.on_ok, id=wx.ID_OK)
        self.sync()

    def sync(self) -> None:
        repeat = schedule.REPEATS[self.repeat.GetSelection()]
        self.date.Enable(repeat == schedule.ONCE)
        for c in self.days:
            c.Enable(repeat == schedule.WEEKLY)

    def on_action(self) -> None:
        """A schedule that is off because its plan or script was deleted, pointed at one that is there: that
        is the repair, so it is turned on with it (said, and the box can be unticked)."""
        i = self.what.GetSelection()
        if self.lost and 0 <= i < len(self.items) and self.items[i] != self.missing and not self.enabled.GetValue():
            self.enabled.SetValue(True)
            speech.speak(_("{label} is ticked: it names something that is there.", label=self.enabled.GetLabelText()))

    def read(self) -> schedule.Schedule:
        """The fields, checked; ValueError with a message for the player otherwise."""
        i = self.what.GetSelection()
        if not 0 <= i < len(self.items):
            raise ValueError(_("Choose an action to run."))
        keys = getattr(self, "character_keys", ())
        selection = self.who.GetSelection()
        who = keys[selection] if 0 <= selection < len(keys) else ""
        if not who.strip():
            raise ValueError(_("Choose a character."))
        repeat = schedule.REPEATS[self.repeat.GetSelection()]
        hour, minute = schedule.parse_time(self.time.GetValue())
        fields: schedule.Schedule = {"item": "%s:%s" % self.items[i], "character": who, "repeat": repeat,
                                     "time": "%02d:%02d" % (hour, minute), "enabled": self.enabled.GetValue(),
                                     "date": "", "days": []}
        if repeat == schedule.ONCE:
            day = schedule.parse_date(self.date.GetValue())
            if dt.datetime.combine(day, dt.time(hour, minute)) <= self.now():
                raise ValueError(_("That time has already passed: choose a later one."))
            fields["date"] = day.strftime("%Y-%m-%d")
        if repeat == schedule.WEEKLY:
            fields["days"] = [d for d, c in enumerate(self.days) if c.GetValue()]
            if not fields["days"]:
                raise ValueError(_("Tick at least one day."))
        return fields

    def on_ok(self, evt: wx.CommandEvent) -> None:
        try:
            self.fields = self.read()
        except ValueError as e:
            error(self, str(e))
            return
        self.EndModal(wx.ID_OK)


class SchedulesDialog(Dialog):
    def __init__(self, parent: wx.Window, scheduler: schedule.Scheduler, items: Sequence[Item],
                 label: Callable[[Item], str], characters: Sequence[str], now: Now,
                 said: Callable[[str], object] | None = None, own_games: bool = False,
                 keep_own_games: Callable[[bool], object] | None = None) -> None:
        super().__init__(parent, title=_("Schedules"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.said = said or speech.speak
        self.scheduler, self.items, self.label, self.characters, self.now = scheduler, list(items), label, list(characters), now
        root = wx.BoxSizer(wx.VERTICAL)
        box = wx.BoxSizer(wx.VERTICAL)
        self.nb = tabs(self)
        self.lists: list[wx.ListCtrl] = []
        self.gestures: list[ListGestures] = []
        self.views: list[list[schedule.Schedule]] = [[], [], []]
        for title in (_("Plans and scripts"), _("Tools"), _("Triggers")):
            panel, body = page(self.nb, title)
            control = labeled(panel, body, _("&Schedules:"), lambda p: wx.ListCtrl(
                p, style=wx.LC_REPORT | wx.LC_SINGLE_SEL, size=wx.Size(-1, 200)), 1)
            for i, (name, width) in enumerate(((_("Action"), 180), (_("Character"), 120), (_("When"), 200),
                                               (_("Next"), 150), (_("On"), 50))):
                control.InsertColumn(i, name, width=width)
            self.lists.append(control)
            control.Bind(wx.EVT_LIST_ITEM_SELECTED, lambda e: self.sync())
            # the keys and the menu every list has: Enter edits (a double click does too), Delete deletes,
            # Ctrl+Space turns it on or off, Ctrl+N adds one
            tab = len(self.lists) - 1
            self.gestures.append(ListGestures(control, self.actions(tab), size=lambda tab=tab: len(self.views[tab])))
        box.Add(self.nb, 1, wx.EXPAND)
        self.nb.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, lambda e: (self.sync(), e.Skip()))
        self.add_btn, self.skip_btn = buttons(self, box, (opens(_("&Add")), lambda e: self.add()),
                                              (_("S&kip this time"), lambda e: self.skip()))
        # the app's setting (settings.login_own_games), saved as it is ticked, like every change here
        self.own_games = wx.CheckBox(self, label=_("Several games at the login screen: &use Uncle Farmer's own"))
        self.own_games.SetValue(own_games)
        if keep_own_games is not None:
            self.own_games.Bind(wx.EVT_CHECKBOX, lambda e: keep_own_games(self.own_games.GetValue()))
        box.Add(self.own_games, 0, wx.TOP, SECTION_GAP)
        note = wx.StaticText(self, label=_(
            "A scheduled plan starts in the game the character is logged in to, as the Start button would. "
            "A time missed while Uncle Farmer was closed doesn't run later; a game busy with another run "
            "waits up to 15 minutes."))
        note.Wrap(560)
        box.Add(note, 0, wx.TOP, 10)
        root.Add(box, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, MARGIN)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.AddStretchSpacer()
        close = wx.Button(self, wx.ID_CANCEL, _("&Close"))
        row.Add(close)
        root.Add(row, 0, wx.EXPAND | wx.ALL, MARGIN)
        self.SetSizerAndFit(root)
        self.SetMinSize(wx.Size(640, 400))
        self.fill()
        # a time comes round, or waits too long, while the window is open: the button follows
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda e: self.sync(), self.timer)
        self.timer.Start(CLOCK_MS)
        when_destroyed(self, self.timer.Stop)

    def Destroy(self) -> bool:  # noqa: N802 (wx's name)
        # A dialog's own Destroy is carried out later, at idle time: stop the timer now.
        self.timer.Stop()
        return super().Destroy()

    @property
    def list(self) -> wx.ListCtrl:
        return self.lists[max(0, self.nb.GetSelection())]

    def available(self) -> list[Item]:
        kinds = (("plan", "script"), ("tool",), ("trigger",))[max(0, self.nb.GetSelection())]
        return [item for item in self.items if item[0] in kinds]

    def actions(self, tab: int) -> list[Act]:
        """What the list of one tab can do (its keys and its menu)."""
        return [
            Act("add", _("&Add"), lambda: self.add(), opens=True, can=lambda: bool(self.available())),
            Act("edit", _("&Edit"), lambda: self.edit(), opens=True),
            Act("toggle", _("Turn on or o&ff"), lambda: self.toggle(),
                state=lambda i: bool(self.views[tab][i].get("enabled"))),
            Act("", _("S&kip this time"), lambda: self.skip(), can=lambda: self.waiting_selected() is not None),
            Act("", _("&History"), lambda: self.history(), opens=True),
            Act("remove", _("&Delete"), lambda: self.delete()),
        ]

    def selected(self) -> schedule.Schedule | None:
        i = first_selected(self.list)
        visible = self.views[max(0, self.nb.GetSelection())]
        return visible[i] if 0 <= i < len(visible) else None

    def fill(self, select: str | None = None) -> None:
        now = self.now()
        for index, control in enumerate(self.lists):
            control.DeleteAllItems()
            kinds = (("plan", "script"), ("tool",), ("trigger",))[index]
            self.views[index] = [s for s in self.scheduler.items if schedule.item_of(s)[0] in kinds]
            for i, s in enumerate(self.views[index]):
                control.InsertItem(i, self.label(schedule.item_of(s)))
                control.SetItem(i, 1, settings.profile_display(s["character"]))
                control.SetItem(i, 2, schedule.describe_when(s))
                control.SetItem(i, 3, when_next(s, now))
                control.SetItem(i, 4, _("on") if s.get("enabled") else _("off"))
            ids = [s["id"] for s in self.views[index]]
            if ids:
                select_row(control, ids.index(select) if select in ids else 0)
        self.sync()

    def sync(self) -> None:
        if hasattr(self, "add_btn"):
            self.add_btn.Enable(bool(self.available()))
            waits = self.waiting_selected() is not None
            if not waits and self.skip_btn.HasFocus():
                self.list.SetFocus()            # the keys would be left on a greyed button
            self.skip_btn.Enable(waits)

    def waiting_selected(self) -> schedule.Schedule | None:
        """The selected schedule while one of its times waits to start, else None."""
        s = self.selected()
        return s if s is not None and schedule.due_waiting(s, self.now()) is not None else None

    def skip(self) -> bool:
        """"Skip this time": only the time that waits; the schedule goes on as it was. False when a
        box said what went wrong."""
        s = self.selected()
        if s is None:
            return False
        try:
            gone = self.scheduler.skip_waiting(s["id"], self.now(), _("you skipped it this time"))
        except OSError as e:
            error(self, _("Couldn't save: {err}", err=e))
            gone = None
        else:
            self.said(_("It isn't waiting any more.") if gone is None else
                      _("{what} for {who}: {outcome} ({why})", what=schedule.item_of(gone)[1], who=gone["character"],
                        outcome=_(schedule.OUTCOMES["skipped"]), why=_("you skipped it this time")))
        self.fill(s["id"])
        self.list.SetFocus()        # the button is greyed now: the keys stay with the list
        return gone is not None

    def add(self) -> None:
        if not self.available():
            error(self, _("Make a plan or script first, in the Plans tab."))
            return
        with EditScheduleDialog(self, self.available(), self.label, self.characters, self.now) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            try:
                s = self.scheduler.add(d.fields, self.now())
            except (OSError, ValueError) as e:
                error(self, _("Couldn't save: {err}", err=e))
                return
        self.fill(s["id"])

    def edit(self) -> None:
        s = self.selected()
        if s is None:
            return
        with EditScheduleDialog(self, self.items, self.label, self.characters, self.now, s) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            try:
                self.scheduler.update(s["id"], d.fields, self.now())
            except (OSError, ValueError) as e:
                error(self, _("Couldn't save: {err}", err=e))
                return
        self.fill(s["id"])

    def toggle(self) -> bool:
        """Turn the selected schedule on or off; False when that wasn't done (the list's keys say nothing then)."""
        s = self.selected()
        if s is None:
            return False
        done = True
        try:
            self.scheduler.set_enabled(s["id"], not s.get("enabled"), self.now())
        except OSError as e:
            error(self, _("Couldn't save: {err}", err=e))
            done = False
        self.fill(s["id"])
        return done

    def delete(self) -> bool:
        """Delete the selected schedule after asking; False when it wasn't done (a No, or a save that failed)."""
        s = self.selected()
        if s is None or not ask(self, _("Delete the schedule for {what} ({who})?", what=schedule.item_of(s)[1],
                                        who=s["character"])):
            return False
        done = True
        try:
            self.scheduler.remove(s["id"])
        except OSError as e:
            error(self, _("Couldn't save: {err}", err=e))
            done = False
        self.fill()
        return done

    def history(self) -> None:
        s = self.selected()
        if s is not None:
            show_text(self, _("History of {what} for {who}", what=schedule.item_of(s)[1], who=s["character"]),
                      history_text(s))
