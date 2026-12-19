"""The position guard of the danger zones (dangerzones.ZONES).

The map model (atlaslib.MapModel) closes those zones, so the bot plans no step in them; but the
game can still put the character inside one: a run started there, a teleport, a monster's pull, a
step by hand while paused, a respawn on the spot. Then it leaves at once, walking on the model with
that zone open, and says so; with the hearthstone when walking doesn't get it out. A player's Stop
moves nothing: the character is theirs again, and is only told where it stands. Nothing walks into a
zone either: no follow attack through one, no monster in one chased from too far, no teleport and no
walk to a player standing in one.

A big hit no monster cast, close to a zone whose edge isn't known to the cell (one the table grows
by a margin), moves us further off too - a precaution: no hearthstone, never the end of a run.

A character that couldn't be walked out is the player's: the run ends, says so, and never walks it
again; what guards it then only drinks and heals.

A zone the map model could not close (it would cut the map apart) is only said, never walked out of.

Every function answers a neutral value on a bot without the state (small stand-ins in tests), and
reads nothing more on a map without zones.
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Generator, Iterable
from typing import TYPE_CHECKING, Any

import numpy as np

from .. import atlas, atlaslib, dangerzones
from ..i18n import _
from ..link import AgentError
from .botparts.base import NoWay, Respawned, Stopped, snap_map

if TYPE_CHECKING:
    from .bot import Bot

EXIT_TIMEOUT = 40.0       # seconds of walking out of a zone (a pause apart) before the hearthstone
EXIT_TRIES = 3            # exit cells tried...
RETRY_APART = 5           # ...each at least this far from the ones that failed
GIVE_UP_FOR = 60.0        # couldn't get out: not tried again for this long
SAY_AGAIN = 60.0          # "leaving it" is spoken at most this often
NEAR = 2                  # a big unexplained hit this close to a zone with a margin...
CLEAR = 4                 # ...moves us at least this far from it
SURPRISE = 0.30           # such a hit: this share of max HP gone...
SURPRISE_WITHIN = 4.0     # ...in one reading or in several within this many seconds
ALARM_FOR = 5.0           # how long it counts
SPOT_SEARCH = 60          # cells searched for the open ground beside someone standing in a zone


class ZoneState:
    """What one bot knows about the zones of the map it is on (Bot.zone)."""

    def __init__(self) -> None:
        self.leaving: str | None = None           # the kind of zone we are walking out of
        self.through = False                      # ... from inside it: it is walkable meanwhile
        self.told: set[tuple[int, str]] = set()   # "the bot stays out of it", once a run and zone
        self.told_out = False
        self.said_leaving = -math.inf
        self.said_moving_off = -math.inf          # the precaution's own line, throttled on its own
        self.gave_up_until = -math.inf            # couldn't get out: not tried again for a while
        self.handed_over = False                  # the run ended for it: the player's, never walked again
        self.handed_zone = ""                     # ... and the zone it was left in
        self.hp: float | None = None              # the last reading, for the surprise hits
        self.drops: list[tuple[float, float]] = []   # (when, share of max HP) of the last falls
        self.alarm = -math.inf                    # when a big hit nobody cast was last seen
        self.told_stopped = False
        self.beside: str | None = None            # following: the zone the followed player stands in
        self.beside_said: dict[str, float] = {}   # ... and when each was last said aloud

    def reset(self) -> None:
        """After a death: nothing read before holds (a hand-over stands: the run has ended)."""
        self.hp, self.drops, self.alarm = None, [], -math.inf
        self.gave_up_until, self.told_stopped = -math.inf, False


def _state(bot: object) -> ZoneState | None:
    st = getattr(bot, "zone", None)
    return st if isinstance(st, ZoneState) else None


def leaving(bot: object) -> bool:
    """Walking out of a zone right now: no fighting back, no walk broken off."""
    st = _state(bot)
    return st is not None and st.leaving is not None


def stone_past_windows(bot: Bot) -> bool:
    """A hearthstone that takes us out past an open window: used by its id (agent 40 on), which a
    window doesn't stop."""
    item = (bot.p.get("hearthstone_item") or "Hearthstone").lower()
    return bool(getattr(bot, "agent_act", False)) and any(
        (r.get("name") or "").lower() == item and r.get("count", 0) > 0 for r in bot.bag_rows())


def open_kinds(bot: object) -> frozenset[str]:
    """The zone kinds walkable for this bot right now (only while it walks out of one)."""
    st = _state(bot)
    return frozenset((st.leaving,)) if st is not None and st.leaving and st.through else frozenset()


def _model(mid: int | None) -> atlaslib.MapModel | None:
    """The closed model of a map with danger zones the guard walks out of, else None (nothing to
    read or do there)."""
    if not mid or not dangerzones.for_map(mid):
        return None
    m = atlas.model(mid)
    return m if getattr(m, "has_zones", False) and not getattr(m, "zone_cut", False) else None


def _cell(at: dict[str, Any]) -> tuple[int, int]:
    """The cell the game puts a position in (it rounds to the nearest, int(v + 0.5))."""
    return int(float(at["x"]) + 0.5), int(float(at["y"]) + 0.5)


def _name(mid: int, kind: str) -> str:
    return next((z.name for z in dangerzones.for_map(mid) if z.kind == kind), kind)


def _margin(mid: int) -> int:
    return max((z.margin for z in dangerzones.for_map(mid)), default=0)


def _hazard(m: atlaslib.MapModel, x: int, y: int) -> bool:
    """The model closes the cell for a zone (or, on these maps, for lava)."""
    h, w = m.hazard.shape
    return 0 <= y < h and 0 <= x < w and bool(m.hazard[y, x])


def _distance(m: atlaslib.MapModel, x: int, y: int) -> float:
    """Steps (a diagonal is one) from the cell to the nearest cell of a zone."""
    ys, xs = np.nonzero(m.zone)
    if not xs.size:
        return math.inf
    return float(np.maximum(np.abs(xs - x), np.abs(ys - y)).min())


def _leads_on(m: atlaslib.MapModel, x: int, y: int) -> bool:
    """Ground that leads somewhere: not a wall, not a pocket the zone closes in."""
    return m.ok(x, y) and m.comp_sizes[m.comp_of(x, y)] >= atlaslib.HAZARD_PART


def _safe(m: atlaslib.MapModel, cell: tuple[int, int], clear: int) -> bool:
    return _leads_on(m, *cell) and _distance(m, *cell) >= clear


def exit_cell(closed: atlaslib.MapModel, opened: atlaslib.MapModel, here: tuple[int, int], clear: int,
              tried: set[tuple[int, int]]) -> tuple[int, int] | None:
    """The safe cell the fewest steps away through the zone, at least clear steps from it: not an
    exit (it would take us off the map), not a ledge, not in a pocket the zone closes in, and away
    from the cells a walk has failed to reach."""
    start = here if opened.ok(*here) else opened.nearest_walkable(here[0], here[1], 4)
    if not start:
        return None
    steps = opened.multi_steps([start])
    ground = closed.walk & ~closed.portal & ~closed.directional & ~atlaslib.grown(closed.zone, clear - 1)
    found = np.flatnonzero(ground.ravel() & (steps >= 0))
    for c in found[np.argsort(steps[found], kind="stable")]:
        cell = (int(c) % closed.W, int(c) // closed.W)
        if (all(max(abs(cell[0] - x), abs(cell[1] - y)) >= RETRY_APART for x, y in tried)
                and _leads_on(closed, *cell)):
            return cell
    return None


def _reason(bot: Bot, st: ZoneState, m: atlaslib.MapModel, mid: int, me: dict[str, Any]) -> tuple[str, int] | None:
    """(zone kind, how far from it to get) when we stand where we must leave: in a zone, or - just
    after a big hit nobody cast - close to one whose edge isn't known to the cell. None for a dead
    character: its death is handled first."""
    if me.get("hp", 1) <= 0:
        return None
    kind = m.in_zone(float(me["x"]), float(me["y"]))
    if kind:
        return kind, _margin(mid) + 1
    st.gave_up_until = -math.inf           # out of every zone: a way out that failed is forgotten
    if bot.clock.time() - st.alarm <= ALARM_FOR and _margin(mid) and _distance(m, *_cell(me)) <= NEAR:
        return dangerzones.for_map(mid)[0].kind, CLEAR
    return None


def _standing_in(bot: Bot, st: ZoneState, snap: dict[str, Any]) -> bool:
    mid = snap_map(snap)
    m = _model(mid)
    return m is not None and _reason(bot, st, m, mid, snap["self"]) is not None


def must_leave(bot: Bot, snap: dict[str, Any]) -> bool:
    """We stand where we must leave (nothing moves here: a fight or a patrol walk ends for it). Not
    for a while after a way out failed, nor once the character is the player's: then we fight and
    drink where we are."""
    st = _state(bot)
    if st is None or st.leaving or st.handed_over or not _standing_in(bot, st, snap):
        return False
    return bot.clock.time() >= st.gave_up_until


def stuck(bot: Bot, snap: dict[str, Any]) -> bool:
    """We stand in a zone a way out failed from: the player's, or tried again in a moment."""
    st = _state(bot)
    if st is None or st.leaving or not _standing_in(bot, st, snap):
        return False
    return st.handed_over or bot.clock.time() < st.gave_up_until


def handed_over(bot: object) -> bool:
    """A zone we couldn't leave ended the run: the character is the player's."""
    st = _state(bot)
    return st is not None and st.handed_over


def in_danger(bot: Bot) -> bool:
    """We stand where we must leave, whatever a way out or the run did before (one position read;
    nothing moves). A walk checks this: it never goes on from there."""
    st = _state(bot)
    if st is None or st.leaving:
        return False
    mid = bot.map_id()
    m = _model(mid)
    return m is not None and _reason(bot, st, m, mid, bot.me()) is not None


def inside(bot: Bot) -> bool:
    """in_danger, and a way out may be tried now: not just after one failed, nor once the character
    is the player's."""
    st = _state(bot)
    if st is None or st.handed_over or not in_danger(bot):
        return False
    return bot.clock.time() >= st.gave_up_until


def pulled_in(bot: Bot, me: dict[str, Any]) -> bool:
    """A walk under way found itself in a zone (a monster's pull, an Escape fired while shooting):
    it breaks off, and walk_to walks out of the zone before it goes on."""
    st = _state(bot)
    if st is None or st.leaving or st.handed_over or bot.clock.time() < st.gave_up_until:
        return False
    target = getattr(bot, "walk_target", None)
    m = _model(target[0] if target else bot.map_id())
    return m is not None and me.get("hp", 1) > 0 and m.in_zone(float(me["x"]), float(me["y"])) is not None


def leave(bot: Bot, say_failure: bool = True) -> bool:
    """Walk out of the zone we stand in (the hearthstone when walking doesn't do it). True when we
    are out, or there was nothing to leave; False when we couldn't get out. Off a zone's edge after
    a big hit (a precaution) it only walks, and always answers True."""
    st = _state(bot)
    if st is None or st.leaving:
        return True
    mid = bot.map_id()
    m = _model(mid)
    if m is None:
        return True
    me = bot.me()
    found = _reason(bot, st, m, mid, me)
    if found is None:
        return True
    in_it = m.in_zone(float(me["x"]), float(me["y"])) is not None
    if st.handed_over or bot.clock.time() < st.gave_up_until:
        return not in_it
    kind, clear = found
    name = _name(mid, kind)
    now = bot.clock.time()
    speak = now - (st.said_leaving if in_it else st.said_moving_off) >= SAY_AGAIN
    if speak and in_it:
        st.said_leaving = now
    elif speak:
        st.said_moving_off = now
    if in_it:
        bot.log(_("in {zone} - leaving it", zone=name), speak=speak)
    else:
        bot.log(_("a big hit no monster cast, close to {zone} - moving away from it", zone=name), speak=speak)
    st.leaving, st.through = kind, in_it
    target = getattr(bot, "walk_target", None)     # (a walk under way keeps its goal: beasts.keep_riding)
    out = False
    try:
        out = _walk_out(bot, m, mid, kind, clear, through=in_it)
        if not out and in_it and bot.has_hearthstone():
            bot.log(_("couldn't get out of {zone}: using the hearthstone", zone=name), speak=True)
            out = bot.go_home(tries=1)
    except Stopped:
        stopped(bot)           # (the player's Stop: nothing more moves)
        raise
    finally:
        st.leaving, st.through = None, False
        bot.walk_target = target
        bot.stuck_in_a_row = 0
    st.alarm = -math.inf       # answered: the precaution is taken once
    if not in_it:
        return True
    if out:
        bot.log(_("out of {zone}", zone=name), speak=not st.told_out)
        st.told_out = True
    else:
        st.gave_up_until = bot.clock.time() + GIVE_UP_FOR
        if say_failure:
            bot.log(_("couldn't get out of {zone}", zone=name), speak=True)
    return out


def _walk_out(bot: Bot, closed: atlaslib.MapModel, mid: int, kind: str, clear: int, *, through: bool) -> bool:
    """On foot to the nearest safe cell (another one when that walk fails), for EXIT_TIMEOUT at
    most; through the zone, open for this walk, when we stand in it. True once out."""
    opened = atlas.open_model(mid, frozenset((kind,))) if through else closed
    began = bot.clock.time()

    def late() -> bool:       # (a pause is the player's time: counted from where the run went on)
        return bot.clock.time() - max(began, getattr(bot, "resumed_at", began)) >= EXIT_TIMEOUT

    def out(me: dict[str, Any]) -> bool:
        return _safe(closed, _cell(me), clear)

    def held() -> bool:     # a window the player keeps open takes the walking keys: the stone instead
        p: dict[str, Any] = getattr(bot, "p", {})
        return not p.get("close_popups", True) and bool(bot.dialog().get("open")) and stone_past_windows(bot)

    tried: set[tuple[int, int]] = set()
    for _try in range(EXIT_TRIES):
        me = bot.me()
        if bot.map_id() != mid or out(me):
            return True
        cell = exit_cell(closed, opened, _cell(me), clear, tried)
        if cell is None or held():
            break
        tried.add(cell)
        bot.stuck_in_a_row = 0
        try:
            bot.walk_to(cell, near=lambda me: out(me) or late() or held())
        except NoWay:
            continue
        if bot.map_id() != mid or out(bot.me()):
            return True
        if late() or held():
            break
    return False


def _take_over(name: str) -> Stopped:
    """The stop of a character left to the player in a zone."""
    stop = Stopped(_("couldn't get out of {zone} - please take over", zone=name), final=True)
    stop.stay = True              # nothing more moves: no end place, no After list, nothing closed
    stop.stuck_in_zone = True     # (a way there that fails is not tried elsewhere)
    stop.chain_end = "stuck"      # (a character chain stops and says why)
    return stop


def hand_over(bot: Bot, name: str) -> Stopped:
    """The character is the player's from now on, left in the zone name: said at once, and the run
    never walks it again (require_out, handed_over). The stop that ends the run."""
    stop = _take_over(name)
    st = _state(bot)
    if st is not None and not st.handed_over:
        st.handed_over, st.handed_zone = True, name
        bot.log(str(stop), speak=True)
    return stop


def require_out(bot: Bot) -> None:
    """Leave the zone we stand in, or end the run and leave the character to the player. Once it is
    theirs this raises wherever it stands: nothing that asks here walks it again."""
    st = _state(bot)
    if st is not None and st.handed_over:
        raise _take_over(st.handed_zone)
    if leave(bot, say_failure=False):
        return
    zones = dangerzones.for_map(bot.map_id())
    raise hand_over(bot, zones[0].name if zones else "?")


def require_out_at_start(bot: Bot) -> None:
    """A run that starts inside a zone walks out of it first; a death on the way (we are elsewhere
    then) is looked at again."""
    for _try in range(3):
        try:
            require_out(bot)
            return
        except Respawned:
            reset(bot)


def guard(bot: Bot, snap: dict[str, Any]) -> bool:
    """A farm's check each round: out of a zone we stand in. True when we moved (the loop reads the
    world again). A way out that failed just before, in a walk or a fight, ends the run here."""
    st = _state(bot)
    if st is None or st.leaving or not _standing_in(bot, st, snap):
        return False
    require_out(bot)
    return True


@contextlib.contextmanager
def around_farm(bot: Bot) -> Generator[None]:
    """Around a farm loop: a farm that ends inside a zone walks out of it, or leaves the character
    to the player; a player's Stop moves nothing, only says where we stand."""
    try:
        yield
        try:
            require_out(bot)
        except Respawned:
            reset(bot)            # died on the way out: the farm is over all the same
    except Stopped:
        stopped(bot)
        raise


def stopped(bot: Bot) -> None:
    """The player pressed Stop. In a zone nothing moves: say so once, the character is theirs."""
    st = _state(bot)
    if st is None or st.told_stopped or not bot.stop_event.is_set():
        return
    try:
        where = bot._where()      # pyright: ignore[reportPrivateUsage]  (one read, no waiting)
    except (AgentError, OSError, ValueError):
        return                    # the game can't be read: nothing more to say
    if where is None:
        return
    mid, x, y = where
    name = zone_name_at(mid, x, y)
    if name:
        st.told_stopped = True
        bot.log(_("stopped inside {zone}: leave it yourself", zone=name), speak=True)


def announce(bot: Bot, mid: int) -> None:
    """Once a run: the farmed map has a zone the bot keeps out of - or one it couldn't close."""
    st = _state(bot)
    if st is None or not dangerzones.for_map(mid):
        return
    m = atlas.model(mid)
    if not getattr(m, "has_zones", False):
        return
    for z in dangerzones.for_map(mid):
        if z.name in m.zone_stale or (mid, z.name) in st.told:
            continue
        st.told.add((mid, z.name))
        if m.zone_cut:
            bot.log(_("{zone} on {map} couldn't be walled off: the bot can walk into it", zone=z.name,
                      map=atlas.name(mid)), speak=True)
        else:
            bot.log(_("{zone} on {map} is dangerous: the bot stays out of it", zone=z.name, map=atlas.name(mid)),
                    speak=True)


def died_inside(bot: Bot) -> str | None:
    """The zone we died in, or at its edge (where its hits were seen too): then never back on the
    spot."""
    if _state(bot) is None:
        return None
    mid = bot.map_id()
    m = _model(mid)
    if m is None or _distance(m, *_cell(bot.me())) > _margin(mid):
        return None
    return _name(mid, dangerzones.for_map(mid)[0].kind)


def watch_hp(bot: Bot, me: dict[str, Any]) -> None:
    """A big hit that no monster's cast explains, on a map with a zone: the guard moves us off if we
    are near one (must_leave, leave)."""
    st = _state(bot)
    if st is None:
        return
    mid: int | None = getattr(bot, "_snap_map_id", None)
    hp, top = me.get("hp"), me.get("maxhp") or 0
    if not mid or not dangerzones.for_map(mid) or hp is None or top <= 0:
        st.hp = None
        return
    before, st.hp = st.hp, float(hp)
    if before is None or hp <= 0 or hp >= before:
        return
    now = bot.clock.time()
    st.drops = [d for d in st.drops if now - d[0] <= SURPRISE_WITHIN] + [(now, (before - hp) / top)]
    if sum(share for _when, share in st.drops) >= SURPRISE and not bot.attackers():
        st.alarm, st.drops = now, []


def reset(bot: Bot) -> None:
    st = _state(bot)
    if st is not None:
        st.reset()


# ------------------------------------------------------------------ never walking into one

def zone_name_at(mid: int | None, x: float, y: float) -> str | None:
    """The danger zone the point lies in, by name, or None."""
    m = _model(mid)
    kind = m.in_zone(x, y) if m is not None else None
    return _name(mid, kind) if kind and mid else None


def zone_of(bot: object, x: float, y: float, mid: int | None = None) -> str | None:
    """zone_name_at on the map we are on (or mid); nothing is read on a bot without the state."""
    if _state(bot) is None:
        return None
    return zone_name_at(bot.map_id() if mid is None else mid, x, y)      # type: ignore[attr-defined]


def safe_spot(bot: object, x: float, y: float, mid: int | None = None) -> tuple[float, float]:
    """(x, y) on the map we are on (or mid), or - where the map model closes it for a danger zone -
    the open ground nearest to it: a walk to someone standing in a zone ends at its edge."""
    if _state(bot) is None:
        return x, y
    m = _model(bot.map_id() if mid is None else mid)      # type: ignore[attr-defined]
    if m is None:
        return x, y
    cx, cy = int(x + 0.5), int(y + 0.5)
    if not _hazard(m, cx, cy):
        return x, y
    return m.nearest_walkable(cx, cy, SPOT_SEARCH) or (x, y)


def monsters_inside(bot: Bot, snap: dict[str, Any], monsters: Iterable[dict[str, Any]]) -> frozenset[int]:
    """The ids of the monsters standing in a danger zone (targets(): one with no safe ground within
    reach is left alone, even an attacker - its own walk would take us in)."""
    if _state(bot) is None:
        return frozenset()
    m = _model(snap_map(snap))
    if m is None:
        return frozenset()
    out: list[int] = []
    for e in monsters:
        x, y = e.get("x"), e.get("y")
        if (isinstance(x, (int, float)) and isinstance(y, (int, float)) and math.isfinite(x) and math.isfinite(y)
                and m.in_zone(x, y) is not None):
            out.append(e["id"])
    return frozenset(out)


def seen_over(m: atlaslib.MapModel) -> Any:
    """The cells the model closes for a zone that a shot passes over all the same: the swamp and the
    bonfire were open ground before the zones (lava blocked shots already). None on other maps."""
    zones = dangerzones.for_map(getattr(m, "id", 0))
    if not any(z.margin for z in zones) or not getattr(m, "has_zones", False):
        return None
    return m.hazard


def stand_still_to_hit(bot: Bot, snap: dict[str, Any], mob: dict[str, Any], in_reach: bool) -> bool:
    """A follow attack presses its attacks on their stationary keys (no walk to the monster's tile):
    on a map with zones, whenever the monster is within reach, or when a zone lies on the way."""
    if _state(bot) is None:
        return False
    return _model(snap_map(snap)) is not None and (in_reach or blocks_walk(bot, snap, mob))


def lands_by_zone(bot: Bot, at: dict[str, Any]) -> bool:
    """A leap or charge at it could put us in a zone: a cell round it is closed for one."""
    if _state(bot) is None:
        return False
    m = _model(bot.map_id())
    if m is None:
        return False
    x, y = _cell(at)
    return any(_hazard(m, x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))


def jumps_into_zone(bot: Bot, me: dict[str, Any], target: dict[str, Any], length: float) -> bool:
    """A jump straight back from the target (the Hunter's Escape, length tiles) would take us over or
    into a zone."""
    if _state(bot) is None:
        return False
    m = _model(bot.map_id())
    if m is None:
        return False
    x, y = float(me["x"]), float(me["y"])
    dx, dy = x - float(target["x"]), y - float(target["y"])
    d = math.hypot(dx, dy)
    if d < 0.1:
        return True           # which way it would go isn't known
    return any(_hazard(m, int(x + dx / d * k / 2 + 0.5), int(y + dy / d * k / 2 + 0.5))
               for k in range(1, int(length * 2) + 1))


def crosses_zone(bot: Bot, me: dict[str, Any], to: dict[str, Any]) -> bool:
    """blocks_walk on the map we are on, from me."""
    if _state(bot) is None:
        return False
    return blocks_walk(bot, {"self": me, "map": {"id": bot.map_id()}}, to)


def blocks_walk(bot: Bot, snap: dict[str, Any], to: dict[str, Any]) -> bool:
    """The straight way to it - the game's follow attack walks it - runs through a danger zone."""
    if _state(bot) is None:
        return False
    m = _model(snap_map(snap))
    if m is None:
        return False
    line = list(m.line(_cell(snap["self"]), _cell(to)))
    return any(_hazard(m, x, y) for x, y in line[1:])
