"""Teleport skills for travel: a Mage's Teleportation (city squares) and an Elf's Elven Teleportation
(the high-level lands), recorded by hand 2026-11-13 (docs/GAME_GUIDE.md, "Teleport skills").

The game's way: open the skill's menu (its key, or its row in the bag's Combat skills panel when it is
on no key); the server sends the places the skill's level gives and the
client lists them ("Please select a location to teleport"); choosing one starts a 10-second channel
costing 30% mana; when it ends the new map loads on that place's marker. Any hit on the caster
breaks the channel (nothing says so: the map just never changes), and no skill works inside a safe
zone.

What a character can reach is learned from that menu the first time the bot opens it, and kept
per character in profiles/_learned_teleports.json (the player's own, never in a release). Before
that the planner uses the places recorded for the skill (travel.SPELLS); a place the menu turns
out not to have is dropped then, and the trip is planned again.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from .. import applog, jsonio as json, paths, travel
from ..errors import carry_on
from . import combat

if TYPE_CHECKING:
    from .bot import Bot

LEARNED = "_learned_teleports.json"
CAST = 10.0            # seconds the channel takes
LOAD = 3.0             # and the new map coming in after it
MANA = 0.30            # share of max MP the cast costs
# The shield each teleport's class raises before casting among monsters (engine/teleshield.py): while
# it holds, damage doesn't interrupt a cast (data/skills.json). Not the Mage's Ice Barrier: no skill
# can be cast under it.
SHIELDS = {"Teleportation": "Ice Shield", "Elven Teleportation": "Magic Shield"}
SHIELD_MANA = 0.02     # share of max MP the shield costs on top (Ice Shield 2%, Magic Shield 1%)
_lock = threading.Lock()


def _path() -> str:
    return os.path.join(paths.PROFILES, LEARNED)


def _read() -> dict[str, dict[str, list[str]]]:
    return json.read_object_or_empty(_path())


def _who(b: Bot) -> str:
    return str(getattr(b, "profile_key", None) or getattr(b, "character", None) or "")


def listed(reply: object) -> list[str] | None:
    """The teleport skills a `mem skills` reply lists (those of travel.SPELLS, in its order), or None
    when the reply isn't a skills list at all (an error reply, an agent with no such section): a
    character that lists no teleport skill is [], one whose list can't be read is None."""
    rows: object = reply.get("combat") if json.is_object(reply) else None
    if not json.is_array(rows):
        return None
    names = {str(r.get("name")) for r in rows if json.is_object(r)}
    return [s for s in travel.SPELLS if s in names]


def skills(b: Bot) -> list[str]:
    """The teleport skills this character has learned (`mem skills`), read once a run."""
    have: list[str] | None = b.__dict__.get("teleport_skills")
    if have is None:
        link = getattr(b, "a", None)
        if link is None:               # no game link (a stand-in with no agent): nothing to cast
            return []
        have = listed(link.json("mem skills")) or []
        b.__dict__["teleport_skills"] = have
    return have


def places_of(who: str, skill: str) -> list[str]:
    """The places the skill lists for the character kept under the profile key who: learned from its
    menu, else the recorded ones. Reads the learned file only."""
    row: object = _read().get(who)
    mine: object = row.get(skill) if json.is_object(row) else None     # (a row of another shape is no note)
    if mine and json.is_array(mine):
        return [p for p in mine if travel.spell_landing(skill, p)]
    return list(travel.SPELLS.get(skill, {}))


def places(b: Bot, skill: str) -> list[str]:
    """The places this character's skill lists: learned from its menu, else the recorded ones."""
    return places_of(_who(b), skill)


def skills_allowed(p: Mapping[str, Any] | None) -> bool:
    """May travel plan with the class's teleport skill? The player's box (use_teleport_skills, on when
    a profile never had the key). The one place that reads it."""
    return bool((p or {}).get("use_teleport_skills", True))


def could_teleport(p: Mapping[str, Any] | None) -> bool:
    """Can this character's class have a teleport skill? Told by the class its last scan recorded
    (profile["scan"]["class"]); True when that isn't known - no scan yet, a class the skill data
    doesn't have - so only a class known to have none is spared a look at the game."""
    scan: object = (p or {}).get("scan")
    cls: object = scan.get("class") if json.is_object(scan) else None
    know = combat.knowledge().get(cls) if isinstance(cls, str) else None
    if know is None:
        return True
    return any(row["name"] in travel.SPELLS for row in know)


def options_for(p: Mapping[str, Any] | None, who: str, have: Sequence[str]) -> list[travel.Spell]:
    """(skill, place) pairs travel may plan with for a character that has learned the skills `have`, its
    learned places kept under the profile key who: none when the profile switches the skills off."""
    if not skills_allowed(p):
        return []
    return [(s, place) for s in have for place in places_of(who, s)]


def options(b: Bot) -> list[travel.Spell]:
    """(skill, place) pairs travel may plan with, or none when the profile switches them off.
    The walking assistant (walk_only: the way to a dungeon, Walk to) plans with them too: its aim
    is to get there, and the cast gets off the Swift beast first (cast_teleport), the way on gets
    back on it. (Seen: an Elf walked 4 minutes to White Bone Cave, West Sealing Tower lands 40
    cells from its entrance.)"""
    if not skills_allowed(b.p):
        return []
    try:
        return options_for(b.p, _who(b), skills(b))
    except Exception as e:                  # a skill list that can't be read: plan without them
        carry_on(e, "reading the teleport skills")
        return []


def menu_places(top: dict[str, Any] | None) -> list[str]:
    """The place names in the teleport menu, lower case, in its order. The game puts each name in
    the entry's "options" (its text and raw are empty: seen on an Elf, 2026-11-20); text and raw
    are read too, for a menu that has them."""
    out: list[str] = []
    for row in (top or {}).get("rows", []):
        for e in row:
            if not e:
                continue
            names: list[Any] = [*(e.get("options") or []), e.get("text"), e.get("raw")]
            for name in names:
                if name and str(name).strip():
                    out.append(str(name).strip().lower())
                    break
    return out


def learn(b: Bot, skill: str, seen: list[str]) -> None:
    """Keep the places this character's skill listed (those with a known landing)."""
    keep = [p for p in seen if travel.spell_landing(skill, p)]
    who = _who(b)
    if not keep or not who:
        return
    def change(data: dict[str, Any]) -> bool:
        row = data.get(who)
        if json.is_object(row) and row.get(skill) == keep:
            return False
        if not json.is_object(row):          # (a row some other version left as something else)
            row = data[who] = {}
        row[skill] = keep
        return True
    with _lock:
        try:
            json.update_object(_path(), change)
        except OSError as e:
            applog.write("couldn't keep the teleport places (%s): %s" % (LEARNED, e), "WARNING")
