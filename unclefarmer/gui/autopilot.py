"""Run, Autopilot: a character's whole day in one window (master plan, Phase 4).

The day is what a farming run already does around its farming: the Before farming list (the day's
chores, a cave, restocking...), the farming up to the 00:00 GMT daily stop, and the After farming
list (selling and storing, the Gem Maker...). The lists are the ones the Triggers tab edits (kept
once: the profile's trigger_sequences). Every way of running it the player was asked about stays
a choice (2026-11-19, engine/autopilot.py):

  - farm with the character's plan, or with the best map for its level when the day starts;
  - run the lists around the farming, or as one script of the day that the player can read, change
    and schedule like any other script;
  - start only when Start is pressed, or every day at a time (a daily schedule the window keeps in
    Run, Schedules)."""

from __future__ import annotations

import datetime as dt
from typing import Any

import wx

from .. import lostmark, schedule, settings
from ..engine import autopilot, keyboard, lost, plan as plans, triggers
from ..i18n import N_, _
from .common import CONTROL_GAP, Dialog, Form, MARGIN, error, page, save_file, show_control, tabs, with_code
from .mainparts.base import Item, saved_item
from .triggers import SequenceEditor

STAGE_TITLES = {"before": N_("Before farming"), "after": N_("After farming")}
FARM_NAMES = (N_("The character's plan"), N_("The best map for the character's level"))
HOW_NAMES = (N_("The Triggers lists around the farming"), N_("One script of the day (to read, change or schedule)"))
START_NAMES = (N_("Only when I press Start"), N_("Every day at the time below"))


def plan_choices(items: list[Item]) -> list[Item]:
    """The plans (not scripts) the day can farm with, in the order the Plans tab shows them."""
    return [it for it in items if it[0] == "plan"]


def plan_index(saved: str, plans_: list[Item]) -> int | None:
    """Where the plan a profile names ("plan:Night") is among the plans: exactly, else under the same name in
    another case (Windows doesn't tell a file called Night from one called night); None when it isn't there."""
    want = saved_item(saved)
    if want in plans_:
        return plans_.index(want)
    return next((i for i, (kind, name) in enumerate(plans_)
                 if kind == want[0] and name.casefold() == want[1].casefold()), None)


def default_plan(p: dict[str, Any], plans_: list[Item], last: str | None) -> int:
    """Which plan the window offers first: the one the autopilot used before, else the one the
    character ran last, else the first."""
    for saved in (str(p.get("autopilot_plan") or ""), last or ""):
        found = plan_index(saved, plans_) if saved else None
        if found is not None:
            return found
    return 0


def missing_plan(p: dict[str, Any], plans_: list[Item]) -> str:
    """The plan ("plan:Night") a day that farms with its plan names while none of that name is there, in any
    case: the window never puts another in its place unasked. "" for a day that names none, or farms
    some other way. (A day marked as having lost its plan is the mark's: lost.day_lost.)"""
    c = autopilot.choices(p)
    kind, name = lostmark.split(c["plan"])
    if c["farm"] != "plan" or kind != lostmark.PLAN or not name.strip():
        return ""
    return "" if plan_index(c["plan"], plans_) is not None else c["plan"]


def plan_text(item: Item | None) -> str | None:
    """A plan's script, or None (none chosen, or it can't be read)."""
    if item is None or item[0] != "plan":
        return None
    try:
        return plans.to_script(plans.load(item[1]))
    except (OSError, ValueError):
        return None


def is_schedule_of(s: schedule.Schedule, character: str) -> bool:
    """Whether a schedule is this character's, by the key it was made with, its displayed name or its plain
    name (older schedules and hand-written ones use those). One that names nobody can't be told apart."""
    who = str(s.get("character") or "").strip().casefold()
    return not who or who in (character.casefold(), settings.profile_display(character).casefold(),
                              settings.profile_name(character).casefold())


def sync_schedule(scheduler: schedule.Scheduler, p: dict[str, Any], character: str, item: Item | None,
                  now: dt.datetime) -> str:
    """Keep the window's daily schedule in step with its choices: made or changed for "every day",
    taken away for "only when I press Start" (or nothing to run). The schedule's id ("" for none)."""
    c = autopilot.choices(p)
    sid = str(p.get("autopilot_schedule") or "")
    have = scheduler.get(sid) if sid else None
    if have is not None and not is_schedule_of(have, character):
        have = None             # another character's (a copy of its settings left its id here): never touched
    if c["start"] == "daily" and item is not None:
        fields: dict[str, Any] = {"item": "%s:%s" % item, "character": character, "repeat": schedule.DAILY,
                                  "time": c["time"], "date": "", "days": [], "enabled": True}
        if have is not None:
            return str(scheduler.update(sid, fields, now)["id"])
        return str(scheduler.add(fields, now)["id"])
    if have is not None:
        scheduler.remove(sid)
    return ""


class AutopilotDialog(Dialog):
    """The day for one character. Save keeps the choices; Start the day saves and runs it."""

    def __init__(self, parent: wx.Window, character: str, items: list[Item], last: str | None) -> None:
        super().__init__(parent, title=_("{tool} - {name}", tool=_("Autopilot"), name=settings.profile_display(character)),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.character = character
        self.display = settings.profile_display(character)
        self.p = settings.load_profile(character)
        c = autopilot.choices(self.p)
        self.plans = plan_choices(items)
        self.item: Item | None = None
        # The plan this day farms with was deleted (engine/lost.py), or is simply not there (a day an older
        # version left, or a plan deleted by hand): the window never puts another one in its place unasked -
        # it starts on "choose", and Save needs a plan (or the best map) to repair the day.
        self.lost = lost.day_lost(self.p, items)
        self.missing = "" if self.lost else missing_plan(self.p, self.plans)
        self.unset = bool(self.lost or self.missing)
        root = wx.BoxSizer(wx.VERTICAL)
        f = Form(self)
        if self.lost:
            f.readonly(_("Why it is off:"), _("{what} was deleted, so this day's daily start is off and the chain "
                                              "leaves it out. Choose a plan and save to repair it.",
                                              what=lost.thing(self.lost)), lines=2)
        elif self.missing:
            f.readonly(_("Why choose a plan:"), _("{what} doesn't exist. Choose a plan and save to repair this day.",
                                                  what=lost.thing(self.missing)), lines=2)
        names = [name for _kind, name in self.plans] or [_("(no plan yet)")]
        if self.lost:
            names.insert(0, _("(choose a plan: {lost} was deleted)", lost=lost.thing(self.lost)))
        elif self.missing:
            names.insert(0, _("(choose a plan: {lost} doesn't exist)", lost=lost.thing(self.missing)))
        self.farm = f.choice(_("&Farm with:"), [_(n) for n in FARM_NAMES], autopilot.FARMS.index(c["farm"]))
        self.plan = f.choice(_("&Plan:"), names, 0 if self.unset else default_plan(self.p, self.plans, last))
        self.how = f.choice(_("Ru&n the day as:"), [_(n) for n in HOW_NAMES], autopilot.HOWS.index(c["how"]))
        self.start = f.choice(_("&Start:"), [_(n) for n in START_NAMES], autopilot.STARTS.index(c["start"]))
        self.time = f.text(_("&Time (HH:MM, this computer's clock):"), c["time"])
        f.readonly(_("The day:"), _(
            "1. the Before farming list, top to bottom; 2. the farming, until the plan ends or the daily stop before "
            "the game's day reset; 3. the After farming list, when the farming ended by itself (not after Stop). "
            "These are the same lists as Character settings, Triggers. The script of the day is written from them "
            "once; after that it is yours to change, until you write it again."), lines=4)
        root.Add(f.grid, 0, wx.EXPAND | wx.ALL, 12)
        nb = tabs(self)
        self.editors: dict[str, SequenceEditor] = {}
        for stage in triggers.STAGES:
            panel, box = page(nb, _(STAGE_TITLES[stage]))
            try:
                cfg = triggers.sequence(self.p, stage)
            except ValueError:
                legacy = {k: v for k, v in self.p.items() if k != "trigger_sequences"}
                cfg = triggers.sequence(legacy, stage)
            editor = SequenceEditor(panel, cfg, keyboard_names=tuple(keyboard.names(self.p)))
            box.Add(editor, 1, wx.EXPAND)
            self.editors[stage] = editor
        root.Add(nb, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)
        row = wx.BoxSizer(wx.HORIZONTAL)
        write = wx.Button(self, label=_("&Write the script of the day now"))
        write.Bind(wx.EVT_BUTTON, lambda e: self.write_script())
        row.Add(write, 0, wx.RIGHT, CONTROL_GAP)
        row.AddStretchSpacer()
        for label, code in ((_("Sa&ve"), wx.ID_OK), (_("Sta&rt the day"), wx.ID_YES)):
            btn = wx.Button(self, label=label)
            btn.Bind(wx.EVT_BUTTON, with_code(self.done, code))
            row.Add(btn, 0, wx.RIGHT, CONTROL_GAP)
        row.Add(wx.Button(self, wx.ID_CANCEL, _("Cancel")), 0)
        root.Add(row, 0, wx.EXPAND | wx.ALL, MARGIN)
        for ctrl in (self.farm, self.start):
            ctrl.Bind(wx.EVT_CHOICE, lambda e: self.sync())
        self.SetSizerAndFit(root)
        self.SetMinSize(wx.Size(660, 600))
        self.sync()

    def sync(self) -> None:
        self.plan.Enable(autopilot.FARMS[self.farm.GetSelection()] == "plan")
        self.time.Enable(autopilot.STARTS[self.start.GetSelection()] == "daily")

    def chosen(self) -> Item | None:
        i = self.plan.GetSelection() - (1 if self.unset else 0)      # (the first entry is "choose")
        return self.plans[i] if self.plans and 0 <= i < len(self.plans) else None

    def gather(self) -> dict[str, Any] | None:
        """The profile with the window's choices in it, or None (said) when one can't be used."""
        farm = autopilot.FARMS[self.farm.GetSelection()]
        start = autopilot.STARTS[self.start.GetSelection()]
        item = self.chosen()
        if farm == "plan" and item is None:
            show_control(self.plan)
            error(self, _("Choose a plan: the one this day farmed with was deleted.") if self.lost
                  else _("Choose a plan: the one this day farmed with doesn't exist.") if self.missing
                  else _("Make a plan first (the Plans tab), or farm on the best map for the level."))
            return None
        time = self.time.GetValue().strip()
        if start == "daily":
            try:
                h, m = schedule.parse_time(time)
            except ValueError:
                show_control(self.time)
                error(self, _("Write the time as HH:MM, for example 06:30."))
                return None
            time = "%02d:%02d" % (h, m)
        p = settings.working_copy(self.p)       # saved as what it changes, not as all it was read with
        p["trigger_sequences"] = triggers.lists(self.p, {stage: editor.value() for stage, editor in self.editors.items()})
        p.update(autopilot_farm=farm, autopilot_how=autopilot.HOWS[self.how.GetSelection()], autopilot_start=start,
                 autopilot_time=time or "06:00", autopilot_plan="%s:%s" % item if item else "")
        p.pop(lostmark.DAY_KEY, None)            # saved with a plan (or the best map) chosen: the day is repaired
        return p

    def write_script(self) -> None:
        p = self.gather()
        if p is None:
            return
        try:
            name = autopilot.write_day(p, self.display, plan_text(self.chosen()))
        except OSError as e:
            error(self, _("Couldn't write it: {err}", err=e))
            return
        wx.MessageBox(_("The day is written as the script \"{name}\". Open it from the Plans tab to read or change "
                        "it; \"Write the script of the day now\" writes it again from this window.", name=name),
                      _("Autopilot"), wx.OK | wx.ICON_INFORMATION, self)

    def done(self, code: int) -> None:
        p = self.gather()
        if p is None:
            return
        try:
            item = autopilot.item_for(p, self.display, plan_text(self.chosen()))
        except OSError as e:
            error(self, _("Couldn't write it: {err}", err=e))
            return
        if code == wx.ID_YES and item is None:
            show_control(self.plan)
            error(self, _("Make a plan first (the Plans tab), or farm on the best map for the level."))
            return
        if save_file(self, settings.save_profile, self.character, p):
            self.p = p
            self.item = item
            self.EndModal(code)
