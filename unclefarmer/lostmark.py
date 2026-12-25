"""The mark left on what named a plan, a script or a keyboard profile that was deleted.

Deleting one of those that a schedule, a character chain row, an Autopilot day or a step of a
Before/After farming list still names turns that thing off instead of leaving it to fail in the night
(engine/lost.py). Nothing is removed from it: it only gets this one extra key, whose value says what it
named when that was deleted, written as everything else names them: "plan:Night", "script:Chores" or
"keyboard:Mounts". The key is new and optional, so a file without it is read and written as it always
was, and an older version simply doesn't know it.
"""

from __future__ import annotations

from typing import TypeGuard

KEY = "lost_item"                # in a schedule, a chain row and a step of a Triggers list
DAY_KEY = "autopilot_lost_item"  # in a character's profile: its Autopilot day lost its plan

PLAN, SCRIPT, KEYBOARD = "plan", "script", "keyboard"
KINDS = (PLAN, SCRIPT, KEYBOARD)


def valid(value: object) -> TypeGuard[str]:
    """A mark the program wrote: "<kind>:<name>" with a known kind and a name. Anything else a
    hand-edited file may hold there (a number, an empty text, no colon) is read as no mark at all."""
    if not isinstance(value, str):
        return False
    kind, sep, name = value.partition(":")
    return bool(sep) and kind in KINDS and bool(name.strip())


def split(value: str) -> tuple[str, str]:
    """("plan", "Night") for "plan:Night"."""
    kind, _sep, name = value.partition(":")
    return kind, name


def same(first: str, second: str) -> bool:
    """Whether two "kind:name" texts name the same thing, in any case (Windows doesn't tell a file
    called Night from one called night)."""
    return first.strip().casefold() == second.strip().casefold()
