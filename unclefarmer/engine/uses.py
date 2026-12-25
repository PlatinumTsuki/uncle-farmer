"""What still names a plan, a script or a keyboard profile: asked before one is deleted.

Schedules, the character chain, the Triggers lists, the Autopilot day and the scripts name plans,
scripts and keyboard profiles by their names. Deleting one used to leave them pointing at nothing: the
schedule failed in the night ("no longer exists"), the chain left its row out, a list stopped on "was
not found". Here the places that name one are found, so that the question before deleting can say who
has it and what will be turned off (engine/lost.py does that, and turns it back on when the thing is
made again). Only what can be told from the files is said (a question, never a block: the player
decides), and a file that can't be read is passed by, never a reason to stop the question.
"""

from __future__ import annotations

import os
import shlex
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any

from .. import jsonio, lostmark, paths, schedule, settings
from ..errors import carry_on
from ..i18n import N_, _
from . import autopilot, chain, keyboard, plan as plans, script as scripts

PLAN, SCRIPT, KEYBOARD = lostmark.PLAN, lostmark.SCRIPT, lostmark.KEYBOARD
MOST = 8        # lines listed; the rest are counted

# where a name was found
SCHEDULE, CHAIN, AUTOPILOT, LIST, SCRIPT_FILE = "schedule", "chain", "autopilot", "list", "script file"
STAGES = ("before", "after")
PLACE_NAMES = {SCHEDULE: N_("the schedules"), CHAIN: N_("the character chain"),
               AUTOPILOT: N_("the Autopilot days"), LIST: N_("the Before and After farming lists"),
               SCRIPT_FILE: N_("the scripts")}


@dataclass(frozen=True)
class Ref:
    """One place that names the thing."""
    where: str                  # SCHEDULE, CHAIN, AUTOPILOT, LIST or SCRIPT_FILE
    line: str                   # "the schedule of Hero, every day at 06:30"
    owner: str = ""             # a schedule's id, a character's key, a script's name
    item: str = ""              # what it names, as it writes it: "plan:Night"
    stage: str = ""             # LIST: "before" or "after"
    off: bool = False           # nothing to turn off: it is off already (the player's doing, or marked before)
    count: int = 0              # LIST: how many of its steps would be turned off
    strict: bool = False        # LIST: one of those steps stops the run when it fails
    sid: str = ""               # AUTOPILOT: its own daily schedule, which goes off with it
    works: bool = False         # AUTOPILOT: its script of the day is written and keeps running without the plan


class Found(list[Ref]):
    """The places that name the thing, and the kinds of place that couldn't be read."""

    def __init__(self, refs: Sequence[Ref] = ()) -> None:
        super().__init__(refs)
        self.unreadable: list[str] = []
        self.moved_to = ""          # a keyboard profile asked about for a move to this scope, not a deletion

    @property
    def worth_asking(self) -> bool:
        """Something names it, or a place couldn't be looked in: the question that warns, never the plain one
        (an empty list is not "nothing names it" when a file couldn't be read)."""
        return bool(self) or bool(self.unreadable)


def found(kind: str, name: str, *, character: str = "", scope: str = "", cls: str = "", moved_to: str = "",
          scheduler: schedule.Scheduler | None = None) -> Found:
    """Every place that names the plan, script or keyboard profile (kind: PLAN, SCRIPT or KEYBOARD). A
    keyboard profile is asked about with the scope it is being deleted from (character, class, all), the
    character it belongs to and the class, since what another scope still holds under that name is still
    found; moved_to: the scope it is moved to instead of being deleted, which still holds it for the
    characters that scope covers. scheduler: the one the window keeps, which is where the schedules are
    (its list can hold what a failed save kept only in memory); without one the file is read."""
    places: list[tuple[str, Callable[[], list[Ref]]]] = []
    if kind in (PLAN, SCRIPT):
        places.append((SCHEDULE, lambda: _schedules(kind, name, scheduler)))
    if kind == PLAN:
        places += [(CHAIN, lambda: _chain(name)), (AUTOPILOT, lambda: _autopilot_days(name))]
    if kind == SCRIPT:
        places.append((LIST, lambda: _lists(lambda action: action.casefold() == ("script:" + name).casefold())))
    if kind == KEYBOARD:
        places += [(LIST, lambda: _lists(lambda action: action == keyboard.ACTION_PREFIX + name, character, scope, cls,
                                         name, moved_to)),
                   (SCRIPT_FILE, lambda: _scripts(name))]
    out = Found()
    out.moved_to = moved_to
    for where, place in places:
        try:
            out += place()
        except (OSError, ValueError):
            out.unreadable.append(where)         # (a file that can't be read right now: said, not an error)
        except Exception as e:
            carry_on(e, "looking for what names " + name)
            out.unreadable.append(where)
    return _merged(out)


def _merged(refs: Found) -> Found:
    """An Autopilot day and the daily schedule it keeps are one thing for the player: the schedule goes
    into its day's line (it is turned off with it) instead of being counted a second time."""
    absorbed = {r.owner for r in refs if r.where == SCHEDULE}
    out = Found()
    out.unreadable, out.moved_to = refs.unreadable, refs.moved_to
    own = {r.sid for r in refs if r.where == AUTOPILOT and not r.works and not r.off and r.sid in absorbed}
    for r in refs:
        if r.where == SCHEDULE and r.owner in own:
            continue
        out.append(r if r.where != AUTOPILOT or r.sid in own else replace(r, sid=""))
    return out


def of(kind: str, name: str, *, character: str = "", scope: str = "", cls: str = "") -> list[str]:
    """What names the plan, script or keyboard profile, one line for each, at most MOST and then a line
    counting the rest."""
    lines = [r.line for r in found(kind, name, character=character, scope=scope, cls=cls)]
    if len(lines) > MOST:
        lines = lines[:MOST] + [_("and {n} more", n=len(lines) - MOST)]
    return lines


def describe(ref: Ref) -> str:
    """The line the question shows: what the player must know of this one before saying yes."""
    if ref.where == LIST and ref.strict and not ref.off:
        return ref.line + " " + _("(a step there stops the run when it fails: the run will go on without it)")
    if ref.where == AUTOPILOT and ref.works:
        return ref.line + " " + _("(its script of the day keeps its own copy of the plan and still runs)")
    return ref.line


def _listed(refs: Sequence[Ref]) -> str:
    lines = [describe(r) for r in refs]
    if len(lines) > MOST:
        lines = lines[:MOST] + [_("and {n} more", n=len(lines) - MOST)]
    return "\n".join(lines)


def question(first: str, refs: Sequence[Ref]) -> str:
    """The question to ask: `first`, then who has it, in three groups: what will be turned off, what stays
    as it is, and the scripts that can't be turned off."""
    off = [r for r in refs if r.where != SCRIPT_FILE and not r.off and not r.works]
    stay = [r for r in refs if r.where != SCRIPT_FILE and (r.off or r.works)]
    files = [r for r in refs if r.where == SCRIPT_FILE]
    parts = [first]
    if off:
        parts.append(_("These will be disabled, not deleted:\n{uses}", uses=_listed(off)))
    if stay:
        parts.append(_("These stay as they are (already disabled, or still working without it):\n{uses}",
                       uses=_listed(stay)))
    if files:
        parts.append(_("These scripts name it and can't be disabled; each one stops at the line that names it:\n{uses}",
                       uses=_listed(files)))
    if off:
        parts.append(_("Make it again with the same name and what was disabled is enabled again by itself, or "
                       "choose another one in each. Run, Disabled items lists them."))
    unreadable = getattr(refs, "unreadable", [])
    if unreadable:
        parts.append(_("Couldn't look in: {places}. What names it there isn't listed.",
                       places=", ".join(_(PLACE_NAMES[w]) for w in unreadable)))
    return "\n\n".join(parts)


def renamed(kind: str, old: str, new: str) -> str | None:
    """What to tell after a plan or a script was saved under a new name and the old file removed, when nothing
    can make what names the old one follow (no main window to do it, engine/lost.follow): who still names the
    old one (the rename itself is done and never asked about), or None when nobody does."""
    found_ = of(kind, old)
    if not found_:
        return None
    uses = "\n".join(found_)
    if kind == PLAN:
        return _("The plan {old} is now called {new}. The old name is still used by:\n{uses}\n\nChange those to "
                 "{new}, or they won't find the plan.", old=old, new=new, uses=uses)
    return _("The script {old} is now called {new}. The old name is still used by:\n{uses}\n\nChange those to "
             "{new}, or they won't find the script.", old=old, new=new, uses=uses)


def schedule_line(s: schedule.Schedule) -> str:
    return _("the schedule of {character}, {when}", character=settings.profile_display(str(s["character"])),
             when=schedule.describe_when(s))


def chain_line(row: chain.Row) -> str:
    return _("the character chain, the row of {character}", character=settings.profile_display(row.profile))


def day_line(key: str) -> str:
    return _("the Autopilot day of {character}", character=settings.profile_display(key))


def list_line(stage: str, key: str) -> str:
    return _("the {stage} list of {character}", stage=_stage_name(stage), character=settings.profile_display(key))


def _schedules(kind: str, name: str, scheduler: schedule.Scheduler | None = None) -> list[Ref]:
    rows = scheduler.current() if scheduler is not None else schedule.read(schedule.SCHEDULES)
    out: list[Ref] = []
    for s in rows:
        what, which = schedule.item_of(s)
        if what == kind and which.casefold() == name.casefold():
            out.append(Ref(SCHEDULE, schedule_line(s), owner=str(s["id"]), item=str(s["item"]),
                           off=not s.get("enabled")))
    return out


def _chain(name: str) -> list[Ref]:
    rows, _end = chain.load()
    return [Ref(CHAIN, chain_line(r), owner=r.profile, item=PLAN + ":" + r.plan, off=bool(r.lost))
            for r in rows if r.do == "plan" and r.plan.casefold() == name.casefold()]


def profiles_by_key() -> list[tuple[str, dict[str, Any]]]:
    """Every character's profile as saved (one that can't be read is left out)."""
    out: list[tuple[str, dict[str, Any]]] = []
    try:
        keys = settings.profiles()
    except OSError:
        return out
    for key in keys:
        try:
            out.append((key, dict(settings.load_profile(key))))
        except (OSError, ValueError):
            continue
    return out


def stage_rows(p: dict[str, Any], stage: str) -> list[dict[str, Any]]:
    """The steps of a character's Before or After farming list, as they are saved: the objects with an
    action (a list that can't be read has none to name)."""
    raw = p.get("trigger_sequences")
    cfg = raw.get(stage) if jsonio.is_object(raw) else None
    rows = cfg.get("steps") if jsonio.is_object(cfg) else None
    return [row for row in rows if jsonio.is_object(row) and isinstance(row.get("action"), str)] \
        if jsonio.is_array(rows) else []


def _stage_name(stage: str) -> str:
    return _("Before farming") if stage == "before" else _("After farming")


def _lists(wanted: Callable[[str], bool], character: str = "", scope: str = "", cls: str = "",
           keyboard_name: str = "", moved_to: str = "") -> list[Ref]:
    """The Triggers lists of every character that have a step `wanted` accepts. For a keyboard
    profile (keyboard_name) only the characters that stop finding it (_loses)."""
    out: list[Ref] = []
    for key, p in profiles_by_key():
        if keyboard_name and not _loses(key, p, keyboard_name, character, scope, cls, moved_to):
            continue
        for stage in STAGES:
            hits = [row for row in stage_rows(p, stage) if wanted(row["action"])]
            if not hits:
                continue
            on = [row for row in hits if row.get("enabled", True) is True]
            out.append(Ref(LIST, list_line(stage, key), owner=key, item=str(hits[0]["action"]), stage=stage,
                           off=not on, count=len(on), strict=any(row.get("deterministic") is True for row in on)))
    return out


def day_script_exists(key: str) -> bool:
    """The script of the day the Autopilot window writes for this character is there."""
    name = autopilot.script_name(autopilot.DAY_SCRIPT, settings.profile_display(key))
    return os.path.exists(plans.script_path(name))


def _autopilot_days(name: str) -> list[Ref]:
    """The characters whose Autopilot day farms with the plan."""
    out: list[Ref] = []
    for key, p in profiles_by_key():
        c = autopilot.choices(p)
        if c["farm"] == "plan" and c["plan"].casefold() == (PLAN + ":" + name).casefold():
            out.append(Ref(AUTOPILOT, day_line(key), owner=key, item=c["plan"],
                           off=lostmark.valid(p.get(lostmark.DAY_KEY)),
                           sid=str(p.get("autopilot_schedule") or ""),
                           works=c["how"] == "script" and day_script_exists(key)))
    return out


def _loses(key: str, p: dict[str, Any], name: str, character: str, scope: str, cls: str, moved_to: str = "") -> bool:
    """Whether this character stops finding the keyboard profile when it is deleted from that scope
    (for a character's own, the character it belongs to; for a class's, those of the class), or moved
    from it to moved_to (which still holds it for the characters that scope covers)."""
    if scope == "character" and key != character:
        return False
    if scope == "class" and (not cls or keyboard.class_of(p) != cls):
        return False
    if (moved_to == "all" or (moved_to == "character" and key == character)
            or (moved_to == "class" and cls and keyboard.class_of(p) == cls)):
        return False
    return not keyboard.held(p, name, without=scope)


def _scripts(name: str) -> list[Ref]:
    """The saved scripts with a `keyboard_profile` line for the name."""
    try:
        files = sorted(f for f in os.listdir(paths.SCRIPTS) if f.endswith(".mwf"))
    except OSError:
        return []
    out: list[Ref] = []
    for file in files:
        try:
            text = jsonio.read_text(os.path.join(paths.SCRIPTS, file), "utf-8-sig")
        except (OSError, ValueError):
            continue
        if any(names_it(line, name) for line in text.splitlines()):
            out.append(Ref(SCRIPT_FILE, _("the script {name}", name=file[:-4]), owner=file[:-4],
                           item=keyboard.ACTION_PREFIX + name))
    return out


def keyboard_profile_of(line: str) -> str | None:
    """The keyboard profile a script line applies, or None when it isn't a `keyboard_profile <name>` line,
    read as the script itself reads it: a comment after it, a tab or several spaces between the words and
    capitals in the command don't matter."""
    parts = scripts._strip_comment(line).split(None, 1)      # pyright: ignore[reportPrivateUsage]
    if len(parts) != 2 or parts[0].lower() != keyboard.COMMAND:
        return None
    try:
        args = shlex.split(parts[1], posix=True)
    except ValueError:
        return None
    return args[0].strip() if len(args) == 1 else None


def names_it(line: str, name: str) -> bool:
    """Whether a script line is `keyboard_profile <name>`."""
    return keyboard_profile_of(line) == name
