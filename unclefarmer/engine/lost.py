"""What a deleted plan, script or keyboard profile leaves behind: turned off, never removed.

Deleting one that something still names used to leave that pointing at nothing (a schedule that fails
every night, a chain row that logs a character out for nothing, a list that stops on "was not found").
Now what named it is DISABLED and says so:

  - a schedule: switched off, with the mark `lost_item` ("plan:Night") saying what it named;
  - a character chain row (it has no switch of its own): the same mark, which makes the chain leave it out
    before it changes the game's character;
  - an Autopilot day whose Triggers lists run around a plan: the mark `autopilot_lost_item` in the
    character's profile, and its daily schedule switched off. A day written out as a script keeps running
    (that script carries its own copy of the plan), so nothing is turned off for it;
  - a step of a Before or After farming list: its own `enabled` switched off, and the mark. A step that was
    set to stop the run when it fails stops doing so: the run goes on without it, and that is said.

Nothing else in them changes, so making the thing again with the same name (they are enabled again by
themselves, and it is said) or choosing another (Run, Disabled items, or the window where they are set)
repairs them. A mark is only ever put on what was on: what the player had turned off stays theirs, and
making the thing again doesn't turn it on. Scripts that name a keyboard profile are the player's own text:
they are never changed, only said (they stop at that line, as they always did).

A run that is going keeps the profile it read when it started: a step it has in its own list still fails at
the end of that run, whatever was turned off meanwhile.

What has no switch of its own (a chain row, an Autopilot day) can't be "kept disabled": without its mark it would
be on again, and listed as not disabled. What stays as it is after a look (a schedule whose day has passed, a place
that can't be written) is said once (restore(), `said`), because the window looks at every change of the lists and
at every step of a chain.

A keyboard profile is also lost by being moved to another scope, for the characters that don't find it there any
more: the same is done for them (Result.moved says so), after the player was asked.

Everything here reads and writes files only; the windows (gui/mainparts/lostitems.py, gui/disabled.py) say it
aloud and ask. The Scheduler the main window keeps is the only writer of schedules.json: what is done to the
schedules goes through it. chain.json is changed where it stands (chain.edit_rows), so a row or a key a newer
version wrote isn't lost.
"""

from __future__ import annotations

import copy
import datetime as dt
import os
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from typing import Any, Protocol

from .. import jsonio, lostmark, paths, schedule, settings
from ..errors import carry_on
from ..i18n import N_, _
from . import autopilot, chain, keyboard, plan as plans, uses
from .uses import AUTOPILOT, CHAIN, KEYBOARD, LIST, PLAN, SCHEDULE, SCRIPT, SCRIPT_FILE, STAGES, Ref

KEY, DAY_KEY = lostmark.KEY, lostmark.DAY_KEY
# Enable again, by itself and saying so, what a deleted thing had disabled when a thing of the same name is
# there again (False: only the player does, in Run, Disabled items).
AUTOMATIC = True

KIND_WORDS = {PLAN: N_("plan"), SCRIPT: N_("script"), KEYBOARD: N_("keyboard profile")}
WHERE = {SCHEDULE: N_("Run, Schedules"), CHAIN: N_("Run, Character chain"), AUTOPILOT: N_("Run, Autopilot"),
         LIST: N_("Character, Another character (or Settings), Triggers")}
ON, KEEP, REPOINT = "on", "keep", "repoint"      # what is done to a disabled item
NO_SWITCH = (CHAIN, AUTOPILOT)                   # places with no switch of their own: the mark is what turns them off
BLOCKED, FAILED = "blocked:", "failed:"          # notices that stand over several looks (restore(): said once)


def kind_word(kind: str) -> str:
    return _(KIND_WORDS.get(kind, kind))


def thing(item: str) -> str:
    """"plan Night" for "plan:Night"."""
    kind, name = lostmark.split(item)
    return _("{kind} {name}", kind=kind_word(kind), name=name)


def gone(item: str) -> str:
    """"plan Night was deleted"; a keyboard profile also leaves a character by being moved to another scope
    ("keyboard profile Mounts was deleted or moved away")."""
    if lostmark.split(item)[0] == KEYBOARD:
        return _("{what} was deleted or moved away", what=thing(item))
    return _("{what} was deleted", what=thing(item))


# ---------------------------------------------------------------- counts, said the same way everywhere
@dataclass
class Counts:
    schedules: int = 0
    chain: int = 0
    days: int = 0
    steps: int = 0
    lines: list[str] = field(default_factory=lambda: list[str]())     # one per item, for the log
    failed: list[str] = field(default_factory=lambda: list[str]())    # a sentence for each place that couldn't be changed

    def total(self) -> int:
        return self.schedules + self.chain + self.days + self.steps

    def counts(self) -> list[str]:
        out: list[str] = []
        if self.schedules:
            out.append(_("{n} schedule", n=1) if self.schedules == 1 else _("{n} schedules", n=self.schedules))
        if self.chain:
            out.append(_("{n} character chain row", n=1) if self.chain == 1
                       else _("{n} character chain rows", n=self.chain))
        if self.days:
            out.append(_("{n} Autopilot day", n=1) if self.days == 1 else _("{n} Autopilot days", n=self.days))
        if self.steps:
            out.append(_("{n} Before or After list step", n=1) if self.steps == 1
                       else _("{n} Before or After list steps", n=self.steps))
        return out


@dataclass
class Result(Counts):
    """What deleting something disabled."""
    strict: int = 0                 # of the steps, those that stop the run when they fail
    scripts: list[str] = field(default_factory=lambda: list[str]())     # scripts that name it (not changed)
    moved: bool = False             # a keyboard profile moved to another scope, not deleted

    def spoken(self, kind: str, name: str) -> str:
        """What the player is told (the box after the deletion says it too); "" when nothing named it."""
        said = self.counts()
        if not said and not self.scripts and not self.failed:
            return ""
        parts = [_("Moved {kind} {name}: some characters don't find it any more.", kind=kind_word(kind), name=name)
                 if self.moved else _("Deleted {kind} {name}.", kind=kind_word(kind), name=name)]
        if said:
            parts.append(_("Disabled, not deleted: {what}.", what=", ".join(said)))
        if self.strict == 1:
            parts.append(_("One of those steps was set to stop the run if it failed: the run goes on without it now."))
        elif self.strict:
            parts.append(_("{n} of those steps were set to stop the run if they failed: the run goes on without "
                           "them now.", n=self.strict))
        if self.scripts:
            parts.append(_("Scripts that still name it stop at the line that names it: {names}.",
                           names=", ".join(self.scripts)))
        parts += self.failed
        if said:
            parts.append(_("Run, Disabled items lists them."))
        return " ".join(parts)


@dataclass
class Back(Counts):
    """What was enabled again, or repaired."""
    names: list[str] = field(default_factory=lambda: list[str]())       # "plan Night": what they named
    blocked: int = 0                # schedules that stay off: their day has passed (restore(): those not said before)
    left: int = 0                   # disabled items there still are, counted from a fresh look
    standing: frozenset[str] = frozenset()      # restore(): what stays as it is after it (give it back as `said`)

    def spoken(self) -> str:
        said = self.counts()
        parts: list[str] = []
        if said:
            parts.append(_("Enabled again: {what}. What they named is there again: {names}.", what=", ".join(said),
                           names=", ".join(dict.fromkeys(self.names))))
        if self.blocked:
            parts.append(_("Some schedules stay disabled because their day has passed: Run, Disabled items lists them."))
        parts += self.failed
        return " ".join(parts)


def reminder(n: int) -> str:
    """What is said when the app starts and n items are still disabled."""
    if n == 1:
        return _("One item is disabled: Run, Disabled items lists it.")
    return _("{n} items are disabled: Run, Disabled items lists them.", n=n)


# ---------------------------------------------------------------- what is there
class Known:
    """The plans and scripts there are now, read once."""

    def __init__(self) -> None:
        self.ok = True
        try:
            self.plans = plans.names()
            self.scripts = plans.script_names()
        except OSError:
            self.ok = False         # the folders can't be read: nothing is known to be missing
            self.plans, self.scripts = [], []

    def items(self) -> list[tuple[str, str]]:
        return [(PLAN, n) for n in self.plans] + [(SCRIPT, n) for n in self.scripts]

    def exists(self, item: str, p: dict[str, Any] | None = None) -> bool:
        """The plan or script is there exactly as named (a keyboard profile: held by the character whose
        profile is p)."""
        kind, name = lostmark.split(item)
        if kind == PLAN:
            return name in self.plans
        if kind == SCRIPT:
            return paths.script_name(name) in self.scripts
        if kind == KEYBOARD:
            return p is not None and keyboard.held(p, name)
        return False

    def other(self, item: str) -> str:
        """The name of a plan or script that is there with another case (a Windows file called night is
        the one Night names, but nothing that compares names exactly finds it), or ""."""
        kind, name = lostmark.split(item)
        names = self.plans if kind == PLAN else self.scripts if kind == SCRIPT else []
        return next((n for n in names if n.casefold() == name.casefold() and n != name), "")


# ---------------------------------------------------------------- the profile and its lists
def _edit_profile(key: str, change: Callable[[dict[str, Any]], int]) -> int:
    """Change one character's profile where it is saved (only what change touches is written: a run that
    is going keeps what it saves meanwhile). How many things changed."""
    p = settings.load_profile(key)
    n = change(p)
    if n:
        settings.save_profile(key, p)
    return n


def _each_step(p: dict[str, Any], visit: Callable[[str, dict[str, Any]], bool]) -> int:
    """visit(stage, step) for every step of p's lists, on a copy that replaces them when something changed
    (visit says whether it changed the step). How many steps changed."""
    raw = p.get("trigger_sequences")
    if not jsonio.is_object(raw):
        return 0
    lists = copy.deepcopy(raw)
    holder = {"trigger_sequences": lists}
    n = 0
    for stage in STAGES:
        for row in uses.stage_rows(holder, stage):
            if visit(stage, row):
                n += 1
    if n:
        p["trigger_sequences"] = lists
    return n



# ---------------------------------------------------------------- deleting
class _Disabling:
    """disable() at work: each kind of place, and each character, on its own, so that one that fails leaves
    the others turned off."""

    def __init__(self, kind: str, name: str, refs: Collection[Ref], scheduler: schedule.Scheduler | None,
                 now: dt.datetime) -> None:
        self.kind, self.name, self.scheduler, self.now = kind, name, scheduler, now
        self.item = kind + ":" + name
        self.res = Result(scripts=[r.owner for r in refs if r.where == SCRIPT_FILE],
                          moved=bool(getattr(refs, "moved_to", "")))
        self.todo = [r for r in refs if r.where != SCRIPT_FILE and not r.off and not r.works]

    def run(self) -> Result:
        self.attempt(SCHEDULE, self.schedules)
        self.attempt(CHAIN, self.chain_rows)
        for ref in self.todo:
            if ref.where == AUTOPILOT:
                self.attempt(AUTOPILOT, lambda ref=ref: self.day(ref))
        for key in dict.fromkeys(r.owner for r in self.todo if r.where == LIST):
            self.attempt(LIST, lambda key=key: self.steps(key))
        return self.res

    def attempt(self, where: str, work: Callable[[], None]) -> None:
        try:
            work()
        except Exception as e:                      # (OSError, ValueError, anything: the other places go on)
            if not isinstance(e, (OSError, ValueError)):
                carry_on(e, "turning off what named " + self.name)
            said = _("Couldn't disable {places}: {err}", places=_(uses.PLACE_NAMES[where]), err=e)
            if said not in self.res.failed:
                self.res.failed.append(said)

    def log(self, ref: Ref) -> None:
        self.res.lines.append(_("Disabled: {what} ({gone})", what=ref.line, gone=gone(self.item)))

    def schedules(self) -> None:
        own = {r.owner: r for r in self.todo if r.where == SCHEDULE}
        days = [r.sid for r in self.todo if r.where == AUTOPILOT and r.sid]
        if not own and not days:
            return
        if self.scheduler is None:
            raise OSError(_("the app has no list of schedules open"))
        done = set(self.scheduler.turn_off_lost([*own, *days], self.now))
        for sid, ref in own.items():
            if sid in done:
                self.res.schedules += 1
                self.log(ref)

    def chain_rows(self) -> None:
        owners = {r.owner: r for r in self.todo if r.where == CHAIN}
        if not owners:
            return

        def change(row: dict[str, Any]) -> bool:
            if (row.get("do") == "plan" and row.get("profile") in owners and not lostmark.valid(row.get(KEY))
                    and str(row.get("plan") or "").casefold() == self.name.casefold()):
                row[KEY] = PLAN + ":" + str(row["plan"])
                return True
            return False
        self.res.chain += chain.edit_rows(change)
        for ref in owners.values():
            self.log(ref)

    def day(self, ref: Ref) -> None:
        def mark(p: dict[str, Any]) -> int:
            c = autopilot.choices(p)
            if c["farm"] == "plan" and lostmark.same(c["plan"], self.item) and not lostmark.valid(p.get(DAY_KEY)):
                p[DAY_KEY] = c["plan"]
                return 1
            return 0
        if _edit_profile(ref.owner, mark):
            self.res.days += 1
            self.log(ref)

    def wanted(self, action: str) -> bool:
        if self.kind == KEYBOARD:
            return action == keyboard.ACTION_PREFIX + self.name
        return action.casefold() == (SCRIPT + ":" + self.name).casefold()

    def steps(self, key: str) -> None:
        def visit(_stage: str, row: dict[str, Any]) -> bool:
            if not self.wanted(row["action"]) or row.get("enabled", True) is not True:
                return False
            row["enabled"] = False
            row[KEY] = row["action"]
            self.res.strict += 1 if row.get("deterministic") is True else 0
            return True
        self.res.steps += _edit_profile(key, lambda p: _each_step(p, visit))
        for ref in self.todo:
            if ref.where == LIST and ref.owner == key:
                self.log(ref)


def disable(kind: str, name: str, refs: Collection[Ref], scheduler: schedule.Scheduler | None,
            now: dt.datetime) -> Result:
    """The plan, script or keyboard profile `name` was deleted (refs: uses.found() from before): turn off what
    named it. Each kind of thing, and each character, is done on its own: one that can't be written leaves
    the others turned off, and is said (Result.failed). Nothing that is off already is touched."""
    return _Disabling(kind, name, refs, scheduler, now).run()


# ---------------------------------------------------------------- renaming
class Follower(Protocol):
    """What a window that renames a plan or a script asks of the main window: what names the old name (before
    the old file is deleted), and then to make that follow the new name (the text to tell, or None)."""

    def lost_found(self, kind: str, name: str, **where: str) -> uses.Found: ...

    def lost_after_rename(self, kind: str, old: str, new: str, refs: uses.Found, parent: Any = None) -> str | None: ...


@dataclass
class Followed(Counts):
    """What named a plan or script that was renamed, now naming the new name."""

    def spoken(self, kind: str, old: str, new: str) -> str:
        said = self.counts()
        if not said and not self.failed:
            return ""
        parts = [_("The {kind} {old} is now called {new}.", kind=kind_word(kind), old=old, new=new)]
        if said:
            parts.append(_("What named {old} names {new} now: {what}.", old=old, new=new, what=", ".join(said)))
        return " ".join(parts + self.failed)


class _Following:
    """follow() at work: a renamed plan or script keeps what names it - the new name takes the old one's place in
    each, with everything else as it was (what is off stays off; what was disabled for another reason isn't
    touched). Each kind of place, and each character, on its own, like disable()."""

    def __init__(self, kind: str, old: str, new: str, refs: Collection[Ref], scheduler: schedule.Scheduler | None,
                 now: dt.datetime) -> None:
        self.kind, self.old, self.new, self.scheduler, self.now = kind, old, new, scheduler, now
        self.res = Followed()
        self.todo = [r for r in refs if r.where != SCRIPT_FILE]

    def run(self) -> Followed:
        self.attempt(SCHEDULE, self.schedules)
        self.attempt(CHAIN, self.chain_rows)
        for ref in self.todo:
            if ref.where == AUTOPILOT:
                self.attempt(AUTOPILOT, lambda ref=ref: self.day(ref))
        for key in dict.fromkeys(r.owner for r in self.todo if r.where == LIST):
            self.attempt(LIST, lambda key=key: self.steps(key))
        return self.res

    def attempt(self, where: str, work: Callable[[], None]) -> None:
        try:
            work()
        except Exception as e:
            if not isinstance(e, (OSError, ValueError)):
                carry_on(e, "following a renamed " + self.kind)
            said = _("Couldn't change {places}: {err}", places=_(uses.PLACE_NAMES[where]), err=e)
            if said not in self.res.failed:
                self.res.failed.append(said)

    @property
    def item(self) -> str:
        return self.kind + ":" + self.new

    def schedules(self) -> None:
        own = {r.owner: r for r in self.todo if r.where == SCHEDULE}
        days = [r.sid for r in self.todo if r.where == AUTOPILOT and r.sid]
        if not own and not days:
            return
        if self.scheduler is None:
            raise OSError(_("the app has no list of schedules open"))
        ids = [i for i in [*own, *days] if not _is_marked(self.scheduler, i)]       # (never one disabled by a deletion)
        done = set(self.scheduler.retarget({i: self.item for i in ids}, self.now, enable=False))
        for sid, ref in own.items():
            if sid in done:
                self.res.schedules += 1
                self.res.lines.append(_("Follows the new name: {what}", what=ref.line))

    def chain_rows(self) -> None:
        owners = {r.owner: r for r in self.todo if r.where == CHAIN}
        if not owners:
            return

        def change(row: dict[str, Any]) -> bool:
            if (row.get("do") == "plan" and row.get("profile") in owners and not lostmark.valid(row.get(KEY))
                    and str(row.get("plan") or "").casefold() == self.old.casefold()):
                row["plan"] = self.new
                return True
            return False
        self.res.chain += chain.edit_rows(change)
        self.res.lines += [_("Follows the new name: {what}", what=r.line) for r in owners.values()]

    def day(self, ref: Ref) -> None:
        def change(p: dict[str, Any]) -> int:
            if autopilot.choices(p)["farm"] == "plan" and lostmark.same(autopilot.choices(p)["plan"],
                                                                        PLAN + ":" + self.old):
                p["autopilot_plan"] = self.item
                return 1
            return 0
        if _edit_profile(ref.owner, change):
            self.res.days += 1
            self.res.lines.append(_("Follows the new name: {what}", what=ref.line))

    def steps(self, key: str) -> None:
        def visit(_stage: str, row: dict[str, Any]) -> bool:
            if row["action"].casefold() != (SCRIPT + ":" + self.old).casefold() or lostmark.valid(row.get(KEY)):
                return False
            row["action"] = self.item
            return True
        self.res.steps += _edit_profile(key, lambda p: _each_step(p, visit))
        self.res.lines += [_("Follows the new name: {what}", what=r.line) for r in self.todo
                           if r.where == LIST and r.owner == key]


def follow(kind: str, old: str, new: str, refs: Collection[Ref], scheduler: schedule.Scheduler | None,
           now: dt.datetime) -> Followed:
    """The plan or script `old` is now called `new` (refs: uses.found(kind, old) from before the old file went):
    what named the old name names the new one, in place. Only a plan or a script can be renamed."""
    return _Following(kind, old, new, refs, scheduler, now).run()


# ---------------------------------------------------------------- the list of what is disabled
@dataclass(frozen=True)
class Entry:
    """One item for Run, Disabled items. group 1: disabled because what it named was deleted (it can be enabled
    again, or kept off); group 2: still on, and names something that isn't there."""
    group: int
    where: str                  # uses.SCHEDULE, CHAIN, AUTOPILOT, LIST or SCRIPT_FILE
    owner: str                  # a schedule's id, a character's key, a script's name
    lost: str                   # "plan:Night": what it named
    what: str                   # "the schedule of Hero, every day at 06:30"
    line: str                   # the whole sentence the window shows
    stage: str = ""             # LIST
    sid: str = ""               # AUTOPILOT: its daily schedule, which is disabled with it
    back: bool = False          # group 1: what it named is there again, exactly
    blocked: bool = False       # ... but it can't run again (a "once" schedule whose day has passed)
    strict: bool = False        # LIST: the step stops the run when it fails


def can_keep(entry: Entry) -> bool:
    """"Keep disabled" lets go of the mark and leaves the item off, as if the player had turned it off: only for
    what has a switch of its own (a schedule, a step). A chain row or an Autopilot day has none: without its
    mark it would be on again, and have nothing to run (the list would show it as not disabled)."""
    return entry.group == 1 and entry.where not in NO_SWITCH


class Listing(list[Entry]):
    def __init__(self, found: Collection[Entry] = ()) -> None:
        super().__init__(found)
        self.unreadable: list[str] = []      # kinds of place that couldn't be read
        self.stale: list[str] = []           # characters whose profile holds a mark that means nothing now


def _group1(what: str, lost: str, state: str, where: str, extra: str = "") -> str:
    return (_("Disabled: {what} - {gone}.", what=what, gone=gone(lost)) + state + " "
            + _("Repair it in {where}.", where=_(WHERE[where])) + extra)


def _state(known: Known, lost: str, p: dict[str, Any] | None) -> str:
    """The end of a sentence about what a disabled item named: if it is there again, or with another case."""
    if known.exists(lost, p):
        return " " + _("It exists again.")
    other = known.other(lost)
    if other:
        return " " + _("A {kind} called {other} exists.", kind=kind_word(lostmark.split(lost)[0]), other=other)
    return ""


def day_alive(p: dict[str, Any]) -> bool:
    """The mark on the day still means something: the day farms with the plan the mark names."""
    c = autopilot.choices(p)
    return lostmark.valid(p.get(DAY_KEY)) and c["farm"] == "plan" and lostmark.same(str(p.get(DAY_KEY)), c["plan"])


def day_lost(p: dict[str, Any], items: Collection[tuple[str, str]]) -> str:
    """The plan this character's Autopilot day lost (its mark, "plan:Night"), while the day still farms with
    it and it is still not in items; "" otherwise (a mark that has stopped meaning anything doesn't count)."""
    if not day_alive(p):
        return ""
    mark = str(p[DAY_KEY])
    return "" if lostmark.split(mark) in items else mark


def day_dead(p: dict[str, Any], key: str, items: Collection[tuple[str, str]], *, named: bool = True) -> bool:
    """The Autopilot day farms with a plan that isn't there, and has no script of the day to run instead.
    named: only a plan the day names counts (the list of what names something missing); without it a day
    that has no plan chosen at all is dead too (nothing to run, as the chain finds out)."""
    c = autopilot.choices(p)
    if c["farm"] != "plan" or (c["how"] == "script" and uses.day_script_exists(key)):
        return False
    kind, name = lostmark.split(c["plan"])
    if not (kind == PLAN and name):
        return not named
    return (kind, name) not in items


def entries(scheduler: schedule.Scheduler | None, now: dt.datetime) -> Listing:
    """Everything disabled by a deletion (group 1), then what is still on and names something that isn't there
    (group 2)."""
    out = Listing()
    known = Known()
    profiles = uses.profiles_by_key()
    rows: list[schedule.Schedule] = []
    if scheduler is not None:
        try:
            rows = scheduler.current()
        except OSError:
            out.unreadable.append(SCHEDULE)
    try:
        chain_rows, _end = chain.load()
    except Exception as e:                       # (chain.load answers for a file it can't read; this is anything else)
        carry_on(e, "reading the chain for the disabled items")
        chain_rows = []
        out.unreadable.append(CHAIN)
    day_sids = {str(p.get("autopilot_schedule") or "") for _key, p in profiles if day_alive(p)} - {""}
    out += _schedule_entries(rows, day_sids, known, now)
    out += _chain_entries(chain_rows, known)
    for key, p in profiles:
        out += _profile_entries(key, p, known, out.stale)
    if known.ok:
        out += _missing(known, rows, chain_rows, profiles)
    return out


def _schedule_entries(rows: list[schedule.Schedule], day_sids: set[str], known: Known, now: dt.datetime) -> list[Entry]:
    """The schedules turned off by a deletion (the daily one of an Autopilot day is listed with its day)."""
    out: list[Entry] = []
    for s in rows:
        lost = s.get(schedule.LOST)
        if s.get("enabled") or s["id"] in day_sids or not lostmark.valid(lost):
            continue
        back = known.exists(lost)
        blocked = back and schedule.next_due({**s, "enabled": True, "handled": schedule.stamp(now)}, now) is None
        what = uses.schedule_line(s)
        if blocked:
            line = (_("Disabled: {what} - {gone}.", what=what, gone=gone(lost)) + " "
                    + _("It exists again, but it never runs again: change its day in {where}.", where=_(WHERE[SCHEDULE])))
        else:
            line = _group1(what, lost, _state(known, lost, None), SCHEDULE)
        out.append(Entry(1, SCHEDULE, str(s["id"]), lost, what, line, back=back, blocked=blocked))
    return out


def _chain_entries(rows: list[chain.Row], known: Known) -> list[Entry]:
    out: list[Entry] = []
    for r in rows:
        if r.lost:
            what = uses.chain_line(r)
            out.append(Entry(1, CHAIN, r.profile, r.lost, what,
                             _group1(what, r.lost, _state(known, r.lost, None), CHAIN) + " "
                             + _("To drop the row, remove it there."), back=known.exists(r.lost)))
    return out


def _profile_entries(key: str, p: dict[str, Any], known: Known, stale: list[str]) -> list[Entry]:
    """What one character's profile has turned off: its Autopilot day and the steps of its lists. A mark that
    means nothing any more (stale) adds the character to the list of those to clean."""
    out: list[Entry] = []
    mark = p.get(DAY_KEY)
    if mark is not None:
        if day_alive(p):
            what = uses.day_line(key)
            out.append(Entry(1, AUTOPILOT, key, str(mark), what,
                             _group1(what, str(mark), _state(known, str(mark), None), AUTOPILOT) + " "
                             + _("To drop the day, choose something else to farm with there."),
                             sid=str(p.get("autopilot_schedule") or ""), back=known.exists(str(mark))))
        else:
            stale.append(key)
    seen: set[tuple[str, str]] = set()
    for stage in STAGES:
        for row in uses.stage_rows(p, stage):
            lost = row.get(KEY)
            if lost is None:
                continue
            if row.get("enabled", True) is True or not lostmark.valid(lost) or not lostmark.same(lost, row["action"]):
                if key not in stale:
                    stale.append(key)
                continue
            if (stage, lost) in seen:
                continue
            seen.add((stage, lost))
            what = uses.list_line(stage, key)
            strict = row.get("deterministic") is True
            out.append(Entry(1, LIST, key, lost, what,
                             _group1(what, lost, _state(known, lost, p), LIST,
                                     " " + _("It was set to stop the run if it failed.") if strict else ""),
                             stage=stage, back=known.exists(lost, p), strict=strict))
    return out


def _missing_entry(where: str, owner: str, lost: str, what: str, stage: str = "", strict: bool = False) -> Entry:
    return Entry(2, where, owner, lost, what,
                 _("Not disabled: {what} names {lost}, which doesn't exist.", what=what, lost=thing(lost))
                 + " " + _("Repair it in {where}.", where=_(WHERE[where])), stage=stage, strict=strict)


def _missing(known: Known, rows: list[schedule.Schedule], chain_rows: list[chain.Row],
             profiles: list[tuple[str, dict[str, Any]]]) -> list[Entry]:
    """What is on and names a plan, script or keyboard profile that isn't there: left by an older version, or
    by something deleted by hand. Nothing is changed for them: they are only shown."""
    out: list[Entry] = []
    for s in rows:
        kind, _name = schedule.item_of(s)
        if s.get("enabled") and kind in (PLAN, SCRIPT) and not known.exists(str(s["item"])):
            out.append(_missing_entry(SCHEDULE, str(s["id"]), str(s["item"]), uses.schedule_line(s)))
    for r in chain_rows:
        if r.do == "plan" and not r.lost and not known.exists(PLAN + ":" + r.plan):
            out.append(_missing_entry(CHAIN, r.profile, PLAN + ":" + r.plan, uses.chain_line(r)))
    shared = keyboard.shared_readable()
    for key, p in profiles:
        out += _missing_in_profile(known, key, p, shared)
    if shared and profiles:
        out += _missing_in_scripts(profiles)
    return out


def _missing_in_profile(known: Known, key: str, p: dict[str, Any], shared: bool) -> list[Entry]:
    out: list[Entry] = []
    if not lostmark.valid(p.get(DAY_KEY)) and day_dead(p, key, known.items()):
        out.append(_missing_entry(AUTOPILOT, key, autopilot.choices(p)["plan"], uses.day_line(key)))
    for stage in STAGES:
        for row in uses.stage_rows(p, stage):
            action = str(row["action"])
            if row.get("enabled", True) is not True or lostmark.valid(row.get(KEY)):
                continue
            if (action.startswith("script:") or (action.startswith(keyboard.ACTION_PREFIX) and shared)) \
                    and not known.exists(action, p):
                out.append(_missing_entry(LIST, key, action, uses.list_line(stage, key), stage,
                                          row.get("deterministic") is True))
    return out


def _missing_in_scripts(profiles: list[tuple[str, dict[str, Any]]]) -> list[Entry]:
    """The scripts with a `keyboard_profile` line that no character has (stopping at it is what they do)."""
    out: list[Entry] = []
    try:
        files = sorted(f for f in os.listdir(paths.SCRIPTS) if f.endswith(".mwf"))
    except OSError:
        return out
    for file in files:
        try:
            text = jsonio.read_text(os.path.join(paths.SCRIPTS, file), "utf-8-sig")
        except (OSError, ValueError):
            continue
        for profile in dict.fromkeys(n for n in (uses.keyboard_profile_of(ln) for ln in text.splitlines()) if n):
            if not any(keyboard.held(p, profile) for _key, p in profiles):
                out.append(Entry(2, SCRIPT_FILE, file[:-4], keyboard.ACTION_PREFIX + profile,
                                 _("the script {name}", name=file[:-4]),
                                 _("Not disabled: the script {name} names keyboard profile {profile}, which no "
                                   "character has.", name=file[:-4], profile=profile)))
    return out


# ---------------------------------------------------------------- repairing
class _Repair:
    """Enable these items again (ON), let go of their mark so they stay off (KEEP), or point them at `new`
    ("plan:Other") and enable them (REPOINT, which group 2 can have too). Each kind of thing on its own, like
    disable()."""

    def __init__(self, chosen: Collection[Entry], scheduler: schedule.Scheduler | None, now: dt.datetime, how: str,
                 new: str = "") -> None:
        self.scheduler, self.now, self.how, self.new = scheduler, now, how, new
        self.chosen = [e for e in chosen if e.where != SCRIPT_FILE and (e.group == 1 or how == REPOINT)]
        self.back = Back(names=[thing(new or e.lost) for e in self.chosen])

    def run(self) -> Back:
        self.attempt(SCHEDULE, self.schedules)
        self.attempt(CHAIN, self.chain_rows)
        for e in self.chosen:
            if e.where == AUTOPILOT:
                self.attempt(AUTOPILOT, lambda e=e: self.day(e))
        for key in dict.fromkeys(e.owner for e in self.chosen if e.where == LIST):
            self.attempt(LIST, lambda key=key: self.steps(key))
        return self.back

    def attempt(self, where: str, work: Callable[[], None]) -> None:
        try:
            work()
        except Exception as e:
            if not isinstance(e, (OSError, ValueError)):
                carry_on(e, "repairing the disabled items")
            said = _("Couldn't change {places}: {err}", places=_(uses.PLACE_NAMES[where]), err=e)
            if said not in self.back.failed:
                self.back.failed.append(said)

    def schedules(self) -> None:
        own = {e.owner: e for e in self.chosen if e.where == SCHEDULE}
        days = {e.sid: e for e in self.chosen if e.where == AUTOPILOT and e.sid}
        if not own and not days:
            return
        if self.scheduler is None:
            raise OSError(_("the app has no list of schedules open"))
        if self.how == KEEP:
            self.scheduler.keep_off([*own, *days])
            return
        if self.how == ON:
            done, left = self.scheduler.turn_on_found([*own, *days], self.now)
            self.back.blocked += len([i for i in left if i in own])
        else:
            wanted = {**{i: self.new for i in own}, **{i: self.new for i in days if _is_marked(self.scheduler, i)}}
            done = self.scheduler.retarget(wanted, self.now, enable=True)
        for sid in done:
            if sid in own:
                self.back.schedules += 1
                self.back.lines.append(_("Enabled again: {what}", what=own[sid].what))

    def row_matches(self, row: dict[str, Any], mine: list[Entry]) -> bool:
        return row.get("do") == "plan" and any(
            row.get("profile") == e.owner and lostmark.same(PLAN + ":" + str(row.get("plan") or ""), e.lost)
            for e in mine)

    def chain_rows(self) -> None:
        mine = [e for e in self.chosen if e.where == CHAIN]
        if not mine:
            return

        def change(row: dict[str, Any]) -> bool:
            if not self.row_matches(row, mine):
                return False
            if self.how == REPOINT:
                row["plan"] = lostmark.split(self.new)[1]
            elif not lostmark.valid(row.get(KEY)):
                return False
            row.pop(KEY, None)
            return True
        n = chain.edit_rows(change)
        if self.how != KEEP:
            self.back.chain += n
            self.back.lines += [_("Enabled again: {what}", what=e.what) for e in mine]

    def day(self, e: Entry) -> None:
        def change(p: dict[str, Any]) -> int:
            if self.how != REPOINT and not lostmark.valid(p.get(DAY_KEY)):
                return 0
            if self.how == REPOINT:
                p["autopilot_plan"] = self.new
            p.pop(DAY_KEY, None)
            return 1
        if _edit_profile(e.owner, change) and self.how != KEEP:
            self.back.days += 1
            self.back.lines.append(_("Enabled again: {what}", what=e.what))

    def steps(self, key: str) -> None:
        mine = [e for e in self.chosen if e.where == LIST and e.owner == key]

        def visit(stage: str, row: dict[str, Any]) -> bool:
            if not any(e.stage == stage and lostmark.same(str(row["action"]), e.lost) for e in mine):
                return False
            if self.how != REPOINT and not (lostmark.valid(row.get(KEY)) and row.get("enabled", True) is not True):
                return False
            row.pop(KEY, None)
            if self.how == REPOINT:
                row["action"] = self.new
            if self.how != KEEP:
                row["enabled"] = True
            return True
        n = _edit_profile(key, lambda p: _each_step(p, visit))
        if self.how != KEEP:
            self.back.steps += n
            self.back.lines += [_("Enabled again: {what}", what=e.what) for e in mine]


def _is_marked(scheduler: schedule.Scheduler, sid: str) -> bool:
    """The schedule is there and carries a mark."""
    s = scheduler.get(sid)
    return s is not None and schedule.LOST in s


def restore(scheduler: schedule.Scheduler | None, now: dt.datetime,
            said: Collection[str] = ()) -> tuple[Back, Listing]:
    """Enable again what a deleted thing had disabled, for every one that is there again exactly as named
    (AUTOMATIC), and drop the marks that mean nothing any more. Also what was found (before it was repaired).

    The window looks again at every change of the lists and at every step of a chain, so what stays as it is
    (a schedule that is off because its day has passed, a place that can't be written) must be said when it
    comes up and not at each look: said is Back.standing of the look before ("" at the first one); Back.blocked
    and Back.failed hold only what is new, and Back.standing what stands now (what goes away and comes back is
    new again). Back.left is counted from a fresh look at the files, not from what was repaired: a step and its
    entry in the list are not the same count."""
    listing = entries(scheduler, now)
    ready = [e for e in listing if e.group == 1 and e.back and not e.blocked] if AUTOMATIC else []
    back = _Repair(ready, scheduler, now, ON).run() if ready else Back()
    for key in listing.stale:
        try:
            _edit_profile(key, _drop_stale)
        except Exception as e:
            carry_on(e, "dropping a mark that means nothing now")
    after = entries(scheduler, now) if ready or listing.stale else listing
    back.left = len([e for e in after if e.group == 1])
    stuck = {BLOCKED + e.owner for e in after if e.group == 1 and e.blocked}
    back.standing = frozenset(stuck | {FAILED + text for text in back.failed})
    told = set(said)
    back.blocked = len(stuck - told)
    back.failed = [text for text in back.failed if FAILED + text not in told]
    return back, listing


def _drop_stale(p: dict[str, Any]) -> int:
    """A mark nothing needs: an Autopilot day that no longer farms with the plan it names, a step that is on
    again or no longer names what its mark says."""
    n = 0
    if p.get(DAY_KEY) is not None and not day_alive(p):
        p.pop(DAY_KEY, None)
        n += 1

    def visit(_stage: str, row: dict[str, Any]) -> bool:
        lost = row.get(KEY)
        if lost is not None and (row.get("enabled", True) is True or not lostmark.valid(lost)
                                 or not lostmark.same(lost, row["action"])):
            del row[KEY]
            return True
        return False
    return n + _each_step(p, visit)


def turn_on(chosen: Collection[Entry], scheduler: schedule.Scheduler | None, now: dt.datetime) -> Back:
    """Run, Disabled items, "Enable again"."""
    return _Repair(chosen, scheduler, now, ON).run()


def keep_off(chosen: Collection[Entry], scheduler: schedule.Scheduler | None, now: dt.datetime) -> Back:
    """"Keep disabled": the mark goes and the item stays off, as if the player had turned it off. Not for what has
    no switch of its own (can_keep): a chain row or an Autopilot day without its mark would be on again, and
    have nothing to run."""
    return _Repair([e for e in chosen if can_keep(e)], scheduler, now, KEEP).run()


def repoint(chosen: Collection[Entry], new: str, scheduler: schedule.Scheduler | None, now: dt.datetime) -> Back:
    """"Choose another": these items name `new` ("plan:Other") from now on, and are on."""
    return _Repair(chosen, scheduler, now, REPOINT, new).run()


def choices(entry: Entry, known: Known | None = None) -> list[str]:
    """The "kind:name" texts an item that named `entry.lost` can be pointed at instead: the plans, scripts or
    keyboard profiles that are there now."""
    known = known or Known()
    kind = lostmark.split(entry.lost)[0]
    if kind == PLAN:
        return [PLAN + ":" + n for n in known.plans]
    if kind == SCRIPT:
        return [SCRIPT + ":" + n for n in known.scripts]
    if kind == KEYBOARD and entry.owner:
        return [keyboard.ACTION_PREFIX + n for n in keyboard.names(dict(settings.load_profile(entry.owner)))]
    return []
