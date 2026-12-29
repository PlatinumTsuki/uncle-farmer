"""A Mage's or an Elf's teleport among monsters.

The cast is a 10-second channel that a hit breaks, and while the class's shield holds, damage doesn't
interrupt it. So where monsters are (near us, or where they spawn) the shield goes up first; where
there are none, the skill is cast at once. With no shield to raise, or a channel broken all the same,
the trip goes on without the skill to a map without monsters and is planned again there, where the
planner takes the skill only if the way is still shorter with it. When nothing but the skill gets
there, it is cast without its shield rather than not at all.

What a trip has learned about this is kept in its `avoid` set, which every plan of the trip reads.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Hashable
from typing import TYPE_CHECKING, Any, cast

from .. import atlas
from ..i18n import _
from . import combat, keyslots, teleskill

if TYPE_CHECKING:
    from .bot import Bot

NEAR = 15.0        # a monster this near (cells) may reach us before the channel ends
MARGIN = 10        # ... and so may one from a spawn area this near
SEEN = 2.5         # seconds the game is given to say the shield went up
GCD = 1.2          # the game's global cooldown, waited out between the shield and the teleport

WALK = "walk"      # cast_teleport's answer: go on without the skill for now
ON_FOOT = "on foot"                # in a trip's avoid, with the map: no skill until a map without monsters
NO_OTHER_WAY = "cast anyway"       # in a trip's avoid: nothing but the skill gets there


def monsters_about(b: Bot) -> bool:
    """A living monster near us, or an area where monsters spawn."""
    snap = b.snap()
    x, y = float(snap["self"]["x"]), float(snap["self"]["y"])
    entities: list[dict[str, Any]] = snap.get("entities") or []
    for e in entities:
        if e.get("kind") == "monster" and (e.get("hp") or 0) > 0 and math.hypot(e["x"] - x, e["y"] - y) <= NEAR:
            return True
    return atlas.spawn_near(b.map_id(), x, y, MARGIN)


def mana_needed(b: Bot, skill: str) -> float:
    """The share of max MP to have before the cast: the shield's cost on top among monsters."""
    return teleskill.MANA + (teleskill.SHIELD_MANA if skill in teleskill.SHIELDS and monsters_about(b) else 0.0)


# ---------------------------------------------------------------- what the trip keeps
def go_on_foot(avoid: set[Any], mid: int) -> None:
    """Given up on map mid: the trip goes on without the skill until a map without monsters."""
    avoid.add((ON_FOOT, mid))


def _marks(avoid: set[Any]) -> set[Hashable]:
    return {a for a in avoid if isinstance(a, tuple) and cast("tuple[object, ...]", a)[:1] == (ON_FOOT,)}


def on_foot(b: Bot, mid: int, avoid: set[Any]) -> bool:
    """Is this plan, made on map mid, one without the skill? Not once we are on another map with no
    monsters (none spawns there, or we stand in its town): then the skill is weighed again."""
    marks = _marks(avoid)
    if not marks:
        return False
    if (ON_FOOT, mid) not in marks:
        me = b.me()
        if not atlas.zones(mid) or atlas.in_town(mid, me["x"], me["y"]):
            avoid.difference_update(marks)
            return False
    return True


def no_way_on_foot(b: Bot, avoid: set[Any]) -> bool:
    """A plan without the skill found no way: True when that was ours, and the skill is to be cast
    from now on, with its shield or without."""
    marks = _marks(avoid)
    if not marks:
        return False
    avoid.difference_update(marks)
    avoid.add(NO_OTHER_WAY)
    b.log(_("no way there on foot - the teleport is cast even without its shield"), speak=True)
    return True


# ---------------------------------------------------------------- the shield
def before_cast(b: Bot, skill: str, select: Callable[[str], bool | None], or_walk: bool) -> str:
    """Before the teleport's key: "shielded" (monsters about, the shield is up), "" (no monsters, or
    none to be had and nothing but the skill gets there), or WALK. select: puts the skills panel's
    cursor on a skill (TravelMixin._select_in_panel)."""
    name = teleskill.SHIELDS.get(skill)
    if name is None or not monsters_about(b):
        return ""
    if raise_shield(b, name, select):
        b.log(_("{shield} up first, so a hit doesn't break {skill}", shield=name, skill=skill))
        return "shielded"
    if not or_walk:
        return ""
    b.log(_("monsters about and {shield} can't be cast - walking on to a map without monsters before {skill}",
            shield=name, skill=skill), speak=True)
    return WALK


def raise_shield(b: Bot, name: str, select: Callable[[str], bool | None]) -> bool:
    """The shield name up now: cast from its key, or from the skills panel when it is on none. False:
    not learned, kept from the bot (skill use "never" or "emergency"), cooling down, or not cast."""
    sb = b.skillbook or combat.SkillBook(b)
    b.skillbook = sb
    try:
        return _raise(b, sb, name, select)
    finally:
        keyslots.drop_book_unless_smart(b)


def _raise(b: Bot, sb: combat.SkillBook, name: str, select: Callable[[str], bool | None]) -> bool:
    if not sb.allowed({"use": sb.use_of(name)}):
        return False
    keyed = sb.skill(name)
    known = combat.knowledge().get(sb.cls or "", [])
    info: combat.Skill | None = keyed or next((s for s in known if s["name"] == name), None)
    if info is None:
        return False
    me_id: int | None = b.me().get("id")
    sb.read_casts(me_id)
    now = b.clock.time()
    lasts = sb.duration(info) or 0.0
    if now - sb.used.get(name, -math.inf) <= lasts - teleskill.CAST - 1:
        return True                          # still up, and for the whole channel
    if not sb.ready(info, now):
        return False
    b.close_text_box()                       # a chat box or a window would take the key
    if not b.close_dialogs():
        return False
    b.sleep(sb.ready_in(b.clock.time()))     # the global cooldown from our last cast
    if keyed is not None:
        return _from_key(b, sb, keyed, me_id)
    return _from_panel(b, sb, info, select, me_id)


def _from_key(b: Bot, sb: combat.SkillBook, x: combat.Skill, me_id: int | None) -> bool:
    page = (x["slot"] - 1) // 10
    if sb.page() != page and not sb.flip_to(page):
        return False
    since = b.clock.time()
    sb.pressed(x, since)
    b.key(x.get("still") or x["key"])
    try:
        return _went_up(b, sb, x, since, me_id, sb.silent(x["name"]))
    finally:
        sb.flip_to(0)


def _from_panel(b: Bot, sb: combat.SkillBook, info: combat.Skill, select: Callable[[str], bool | None],
                me_id: int | None) -> bool:
    shown = b.ui().get("panel")
    previous = shown if isinstance(shown, int) else 0
    try:
        if select(info["name"]) is not True:
            return False
        since = b.clock.time()
        sb.pressed(info, since)
        b.key("space")
        # (only the skills on keys are listened for: a silent one can't be heard from here)
        return _went_up(b, sb, info, since, me_id, False)
    finally:
        if previous != 4:
            b.goto_panel(previous)


def _went_up(b: Bot, sb: combat.SkillBook, x: combat.Skill, since: float, me_id: int | None, heard: bool) -> bool:
    """The press's outcome, then the global cooldown waited out. heard: a silent skill whose sound
    is listened for - only then does nothing within SEEN mean it wasn't cast. A skill the game may
    cast without saying so (the Mage's shield has not been watched) is taken as cast: a channel it
    didn't protect is broken, and the trip goes on on foot."""
    name = x["name"]
    silent_here = name in sb.class_play.sounds and not heard
    seen = not sb.confirm                    # (an old agent: every press counts as a cast)
    while not seen and not silent_here and b.clock.time() < since + SEEN:
        b.sleep(0.1)
        sb.read_casts(me_id)
        seen = sb.cast_since(name, since - combat.SOUND_EARLY)
    if not seen:
        if heard:
            return False
        sb.pending.pop(name, None)
        sb.used[name] = sb.used[sb.cd_group(x)] = since      # its cooldown runs, as far as we know
    left = since + max(sb.gcd(), GCD) - b.clock.time()
    if left > 0:
        b.sleep(left)
    return True
