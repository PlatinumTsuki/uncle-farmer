"""What still names a plan, a script or a keyboard profile: asked before one is deleted.

Schedules, the character chain, the Triggers lists, the Autopilot day and the scripts name plans,
scripts and keyboard profiles by their names, and nothing follows a deletion: the schedule fails in
the night ("no longer exists"), the chain leaves its row out, a list stops on "was not found". Here
the places that name one are found, so that the question before deleting can say who has it. Only
what can be told from the files is said (a warning, never a block: the player decides), and a file
that can't be read is passed by, never a reason to stop the question.
"""

from __future__ import annotations

import os
import shlex
from collections.abc import Callable
from typing import Any

from .. import jsonio, paths, schedule, settings
from ..errors import carry_on
from ..i18n import _
from . import autopilot, chain, keyboard, script as scripts

PLAN, SCRIPT, KEYBOARD = "plan", "script", "keyboard"
MOST = 8        # lines listed; the rest are counted


def of(kind: str, name: str, *, character: str = "", scope: str = "", cls: str = "") -> list[str]:
    """What names the plan, script or keyboard profile (kind: PLAN, SCRIPT or KEYBOARD), one line for
    each, at most MOST and then a line counting the rest. A keyboard profile is asked about with the
    scope it is being deleted from (character, class, all), the character it belongs to and the class,
    since what another scope still holds under that name is still found."""
    found = _collect(kind, name, character, scope, cls)
    if len(found) > MOST:
        found = found[:MOST] + [_("and {n} more", n=len(found) - MOST)]
    return found


def _collect(kind: str, name: str, character: str, scope: str, cls: str) -> list[str]:
    """Every place that names it. Each kind of place is looked at on its own: one that can't be read
    leaves the others in the warning (and is no reason to refuse the question)."""
    places: list[Callable[[], list[str]]] = []
    if kind in (PLAN, SCRIPT):
        places.append(lambda: _schedules(kind, name))
    if kind == PLAN:
        places += [lambda: _chain(name), lambda: _autopilot_days(name)]
    if kind == SCRIPT:
        places.append(lambda: _lists(lambda action: action.casefold() == ("script:" + name).casefold()))
    if kind == KEYBOARD:
        places += [lambda: _lists(lambda action: action == keyboard.ACTION_PREFIX + name, character, scope, cls, name),
                   lambda: _scripts(name)]
    found: list[str] = []
    for place in places:
        try:
            found += place()
        except Exception as e:
            carry_on(e, "looking for what names " + name)
    return found


def question(first: str, found: list[str]) -> str:
    """The question to ask: `first`, then who still has it."""
    return first + "\n\n" + _("It is still named by:\n{uses}", uses="\n".join(found))


def renamed(kind: str, old: str, new: str) -> str | None:
    """What to tell after a plan or a script was saved under a new name and the old file removed: who
    still names the old one (the rename itself is done and never asked about), or None when nobody does."""
    found = of(kind, old)
    if not found:
        return None
    uses = "\n".join(found)
    if kind == PLAN:
        return _("The plan {old} is now called {new}. The old name is still used by:\n{uses}\n\nChange those to "
                 "{new}, or they won't find the plan.", old=old, new=new, uses=uses)
    return _("The script {old} is now called {new}. The old name is still used by:\n{uses}\n\nChange those to "
             "{new}, or they won't find the script.", old=old, new=new, uses=uses)


def _schedules(kind: str, name: str) -> list[str]:
    try:
        rows = schedule.read(schedule.SCHEDULES)
    except (OSError, ValueError):
        return []
    return [_("the schedule of {character}, {when}", character=settings.profile_display(str(s["character"])),
              when=schedule.describe_when(s))
            for s in rows if schedule.item_of(s)[0] == kind and schedule.item_of(s)[1].casefold() == name.casefold()]


def _chain(name: str) -> list[str]:
    rows, _end = chain.load()
    return [_("the character chain, the row of {character}", character=settings.profile_display(r.profile))
            for r in rows if r.do == "plan" and r.plan.casefold() == name.casefold()]


def _profiles_by_key() -> list[tuple[str, dict[str, Any]]]:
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


def _step_actions(p: dict[str, Any]) -> list[tuple[str, str]]:
    """(stage, action) of every step of a character's Before and After farming lists, as they are
    saved (a list that can't be read has none to name)."""
    raw = p.get("trigger_sequences")
    if not jsonio.is_object(raw):
        return []
    out: list[tuple[str, str]] = []
    for stage in ("before", "after"):
        cfg = raw.get(stage)
        rows = cfg.get("steps") if jsonio.is_object(cfg) else None
        for row in rows if jsonio.is_array(rows) else []:
            if jsonio.is_object(row) and isinstance(row.get("action"), str):
                out.append((stage, row["action"]))
    return out


def _stage_name(stage: str) -> str:
    return _("Before farming") if stage == "before" else _("After farming")


def _lists(wanted: Callable[[str], bool], character: str = "", scope: str = "", cls: str = "",
           keyboard_name: str = "") -> list[str]:
    """The Triggers lists of every character that have a step `wanted` accepts. For a keyboard
    profile (keyboard_name) only the characters that stop finding it (_loses)."""
    out: list[str] = []
    for key, p in _profiles_by_key():
        if keyboard_name and not _loses(key, p, keyboard_name, character, scope, cls):
            continue
        for stage in dict.fromkeys(s for s, a in _step_actions(p) if wanted(a)):
            out.append(_("the {stage} list of {character}", stage=_stage_name(stage), character=settings.profile_display(key)))
    return out


def _autopilot_days(name: str) -> list[str]:
    """The characters whose Autopilot day farms with the plan."""
    out: list[str] = []
    for key, p in _profiles_by_key():
        c = autopilot.choices(p)
        if c["farm"] == "plan" and c["plan"].casefold() == (PLAN + ":" + name).casefold():
            out.append(_("the Autopilot day of {character}", character=settings.profile_display(key)))
    return out


def _loses(key: str, p: dict[str, Any], name: str, character: str, scope: str, cls: str) -> bool:
    """Whether this character stops finding the keyboard profile when it is deleted from that scope
    (for a character's own, the character it belongs to; for a class's, those of the class)."""
    if scope == "character" and key != character:
        return False
    if scope == "class" and (not cls or keyboard.class_of(p) != cls):
        return False
    return not keyboard.held(p, name, without=scope)


def _scripts(name: str) -> list[str]:
    """The saved scripts with a `keyboard_profile` line for the name."""
    try:
        files = sorted(f for f in os.listdir(paths.SCRIPTS) if f.endswith(".mwf"))
    except OSError:
        return []
    out: list[str] = []
    for file in files:
        try:
            text = jsonio.read_text(os.path.join(paths.SCRIPTS, file), "utf-8-sig")
        except (OSError, ValueError):
            continue
        if any(_names_it(line, name) for line in text.splitlines()):
            out.append(_("the script {name}", name=file[:-4]))
    return out


def _names_it(line: str, name: str) -> bool:
    """Whether a script line is `keyboard_profile <name>`, read as the script itself reads it: a comment
    after it, a tab or several spaces between the words and capitals in the command don't matter."""
    parts = scripts._strip_comment(line).split(None, 1)      # pyright: ignore[reportPrivateUsage]
    if len(parts) != 2 or parts[0].lower() != keyboard.COMMAND:
        return False
    try:
        args = shlex.split(parts[1], posix=True)
    except ValueError:
        return False
    return len(args) == 1 and args[0].strip() == name
