"""A Mage's or an Elf's teleport among monsters.

The cast is a 10-second channel that a hit breaks, and while the class's shield holds, damage doesn't
interrupt it. So where monsters are (near us, or where they spawn) the shield goes up first; where
there are none, the skill is cast at once. With no shield to raise, or a channel broken all the same,
the skill is not cast from there: going all the way without it is weighed against going to a map
without monsters and casting it there (travel.plan's cast_from), and the shorter is taken. When
neither gets there, it is cast without its shield rather than not at all. An errand's choice of where
to go (town.nearest) weighs the same when the shield can't be raised.

What a trip has learned about this is kept in its `avoid` set, which every plan of the trip reads.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Hashable, Sequence
from typing import TYPE_CHECKING, Any, cast

from .. import atlas, dangerzones, jsonio, travel
from ..i18n import _
from . import combat, teleskill

if TYPE_CHECKING:
    from .bot import Bot

NEAR = 15.0        # a monster this near (cells) may reach us before the channel ends
MARGIN = 10        # ... and so may one from a spawn area this near
SEEN = 2.5         # seconds the game is given to say the shield went up
GCD = 1.2          # the game's global cooldown, waited out between the shield and the teleport

WALK = "walk"      # cast_teleport's answer: go on without casting it from here
ON_FOOT = "on foot"                # in a trip's avoid, with the map: given up there
NO_OTHER_WAY = "cast anyway"       # in a trip's avoid: nothing but the skill gets there

RAISED = "teleshield_raised"       # kept on the bot: {shield: when it last went up}
FREE_AT = "teleshield_free_at"     # kept on the bot: when the global cooldown after it ends
UP, READY, NO = "up", "ready", "no"      # what the shield can do for a cast (_shield)


def _living_near(snap: dict[str, Any], x: float, y: float) -> bool:
    entities: list[dict[str, Any]] = snap.get("entities") or []
    return any(e.get("kind") == "monster" and (e.get("hp") or 0) > 0 and math.hypot(e["x"] - x, e["y"] - y) <= NEAR
               for e in entities)


def monsters_about(b: Bot) -> bool:
    """A living monster near us, or an area where monsters spawn."""
    snap = b.snap()
    x, y = float(snap["self"]["x"]), float(snap["self"]["y"])
    return _living_near(snap, x, y) or atlas.spawn_near(b.map_id(), x, y, MARGIN)


def monsters_at(b: Bot, mid: int, cell: Sequence[float]) -> bool:
    """A skill cast from (mid, cell) - from just outside, in a safe zone - is cast among monsters."""
    spot = travel.cast_spot(mid, cell)
    if spot is None:
        return False                       # no skill is cast there at all
    x, y = spot[1]
    return (mid == b.map_id() and _living_near(b.snap(), x, y)) or atlas.spawn_near(mid, x, y, MARGIN)


def mana_needed(b: Bot, skill: str) -> float:
    """The share of max MP to have before the cast: the shield's cost on top among monsters."""
    return teleskill.MANA + (teleskill.SHIELD_MANA if skill in teleskill.SHIELDS and monsters_about(b) else 0.0)


# ---------------------------------------------------------------- where else it may be cast
def quiet_maps() -> frozenset[int]:
    """The open world's maps with no monsters, where a teleport needs no shield."""
    return frozenset(m for m in travel.open_maps()
                     if not atlas.lasting_zones(m) and not atlas.is_ride(m) and dangerzones.poisoned(m) is None)


def go_on_foot(avoid: set[Any], mid: int) -> None:
    """Given up on map mid: the skill is not cast again before a map without monsters."""
    avoid.add((ON_FOOT, mid))


def _marks(avoid: set[Any]) -> set[Hashable]:
    return {a for a in avoid if isinstance(a, tuple) and cast("tuple[object, ...]", a)[:1] == (ON_FOOT,)}


def on_foot(b: Bot, mid: int, avoid: set[Any]) -> bool:
    """Is the skill not to be cast from map mid, given up among monsters before? Not once we are on
    another map with no monsters (none spawns there, or we stand in its town): then it is cast again."""
    marks = _marks(avoid)
    if not marks:
        return False
    if (ON_FOOT, mid) not in marks:
        me = b.me()
        if not atlas.lasting_zones(mid) or atlas.in_town(mid, me["x"], me["y"]):
            avoid.difference_update(marks)
            return False
    return True


def cast_from(b: Bot, mid: int, avoid: set[Any]) -> frozenset[int] | None:
    """What a trip's plan made on map mid does with the skill (travel.plan's cast_from): None, cast
    from here as ever; else not from here, only further on, from a map without monsters."""
    if not on_foot(b, mid, avoid):
        return None
    given_up = {cast("tuple[str, int]", a)[1] for a in _marks(avoid)}
    return quiet_maps() - given_up - {mid}


def for_choosing(b: Bot, spells: Sequence[travel.Spell]) -> Callable[[int, Sequence[float]], frozenset[int] | None]:
    """The same for an errand's choice of where to go (town.nearest), from each place it weighs a
    start at: not cast from there when monsters are about and the shield can't be raised now."""
    shields = sorted({teleskill.SHIELDS[skill] for skill, _place in spells if skill in teleskill.SHIELDS})
    can: list[bool] = []                   # asked of the game once, when a start first needs it

    def from_there(mid: int, cell: Sequence[float]) -> frozenset[int] | None:
        if not shields or not monsters_at(b, mid, cell):
            return None
        if not can:
            can.append(all(can_shield(b, name) for name in shields))
        return None if can[0] else quiet_maps() - {mid}
    return from_there


def unshielded_here(b: Bot, mid: int, leg: travel.Leg, avoid: set[Any]) -> bool:
    """A teleport leg about to be taken from map mid, among monsters where it would be cast, with no shield to
    raise: given up here (on_foot, said) before a step is taken to that spot, which in a town can be far off.
    Not once nothing else gets there (NO_OTHER_WAY)."""
    name = teleskill.SHIELDS.get(str(leg.get("skill")))
    if name is None or NO_OTHER_WAY in avoid:
        return False
    me = b.me()
    if not monsters_at(b, mid, (me["x"], me["y"])) or can_shield(b, name):
        return False
    go_on_foot(avoid, mid)
    b.log(_("monsters about and {shield} can't be cast - {skill} is cast only from a map without monsters, if "
            "that is still shorter", shield=name, skill=leg["skill"]), speak=True)
    return True


def no_way_on_foot(b: Bot, avoid: set[Any]) -> bool:
    """A plan that casts the skill only further on found no way: True when that was ours, and the
    skill is to be cast from now on, with its shield or without."""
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
    b.log(_("monsters about and {shield} can't be cast - {skill} is cast only from a map without monsters, if "
            "that is still shorter", shield=name, skill=skill), speak=True)
    return WALK


def wait_free(b: Bot) -> None:
    """The global cooldown after the shield's cast, waited out before the teleport's key."""
    left = b.__dict__.pop(FREE_AT, -math.inf) - b.clock.time()
    if left > 0:
        b.sleep(left)


def _book(b: Bot) -> combat.SkillBook:
    """The run's skill book; else one read for the shield alone, which says nothing and is not kept:
    the run's own says what it reads, when it reads it."""
    return b.skillbook or combat.SkillBook(b, quiet=True)


def can_shield(b: Bot, name: str) -> bool:
    """The shield name is up for a whole cast, or can be cast now."""
    return _shield(b, _book(b), name)[0] != NO


def _shield(b: Bot, sb: combat.SkillBook, name: str) -> tuple[str, combat.Skill | None]:
    """(UP: up for the whole cast; READY: can be cast now; NO: not learned, kept from the bot (skill
    use "never" or "emergency"), or cooling down), and the skill."""
    if not sb.allowed({"use": sb.use_of(name)}):
        return NO, None
    info = sb.skill(name) or _on_no_key(b, sb, name)
    if info is None:
        return NO, None
    sb.read_casts(b.me().get("id"))
    now = b.clock.time()
    if sb.in_doubt(name, now):
        return READY, info          # taken as cast, never heard of: maybe refused, so pressed again
    raised: float = b.__dict__.get(RAISED, {}).get(name, -math.inf)     # (a book read anew doesn't know)
    if now - max(sb.used.get(name, -math.inf), raised) <= (sb.duration(info) or 0.0) - teleskill.CAST - 1:
        return UP, info
    if now - raised < (info.get("cd") or 0) or not sb.ready(info, now):
        return NO, info
    return READY, info


def _on_no_key(b: Bot, sb: combat.SkillBook, name: str) -> combat.Skill | None:
    """The skill learned but on no key (the combat skills panel lists it); None when not learned."""
    reply: object = b.a.json("mem skills")
    rows: object = reply.get("combat") if jsonio.is_object(reply) else None
    if not jsonio.is_array(rows) or not any(jsonio.is_object(r) and r.get("name") == name for r in rows):
        return None
    return next((s for s in combat.knowledge().get(sb.cls or "", []) if s["name"] == name), None)


def raise_shield(b: Bot, name: str, select: Callable[[str], bool | None]) -> bool:
    """The shield name up now: cast from its key, or from the skills panel when it is on none. False:
    not learned, kept from the bot, cooling down, or not cast. wait_free then waits out the global
    cooldown before the next key."""
    sb = _book(b)
    state, info = _shield(b, sb, name)
    if state != READY or info is None:
        return state == UP
    b.close_text_box()                       # a chat box or a window would take the key
    if not b.close_dialogs():
        return False
    now = b.clock.time()
    b.sleep(max(sb.ready_in(now), sb.early_wait(info, now)))     # the global cooldown from our last cast
    me_id: int | None = b.me().get("id")
    keyed = sb.skill(name)
    if keyed is not None:
        return _from_key(b, sb, keyed, me_id)
    return _from_panel(b, sb, info, select, me_id)


def _from_key(b: Bot, sb: combat.SkillBook, x: combat.Skill, me_id: int | None) -> bool:
    if not sb.bring((x["slot"] - 1) // 10):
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
    """The press's outcome. heard: a silent skill whose sound is listened for - only then does nothing
    within SEEN mean it wasn't cast. A silent one whose sound isn't listened for (pressed from the skills
    panel, or a game whose sounds can't be heard) is taken as cast: a channel it didn't protect is
    broken, and the skill is given up there."""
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
    b.__dict__.setdefault(RAISED, {})[name] = since
    b.__dict__[FREE_AT] = since + max(sb.gcd(), GCD)
    return True
