"""The position guard of the danger zones (dangerzones.ZONES).

The map model (atlaslib.MapModel) closes those zones, so the bot plans no step in them; but the
game can still put the character inside one: a run started there, a teleport, a monster's pull, a
step by hand while paused, a respawn on the spot. Then it leaves at once, walking on the model with
that zone open, and says so; with the hearthstone when walking doesn't get it out. A player's Stop
moves nothing: the character is theirs again, and is only told where it stands.

A big hit no monster cast, close to a zone whose edge isn't known to the cell (one the table grows
by a margin), moves us further off too.

Every function answers a neutral value on a bot without the state (small stand-ins in tests), and
reads nothing more on a map without zones.
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Generator
from typing import TYPE_CHECKING, Any

import numpy as np

from .. import atlas, atlaslib, dangerzones
from ..i18n import _
from .botparts.base import NoWay, Stopped, snap_map

if TYPE_CHECKING:
    from .bot import Bot

EXIT_TIMEOUT = 40.0       # seconds of walking out of a zone before the hearthstone
EXIT_TRIES = 3            # exit cells tried
GIVE_UP_FOR = 60.0        # couldn't get out: not tried again for this long
SAY_AGAIN = 60.0          # "leaving it" is spoken at most this often
NEAR = 2                  # a big unexplained hit this close to a zone with a margin...
CLEAR = 4                 # ...moves us at least this far from it
SURPRISE = 0.30           # such a hit: this share of max HP gone...
SURPRISE_WITHIN = 4.0     # ...in one reading or in several within this many seconds
ALARM_FOR = 5.0           # how long it counts


class ZoneState:
    """What one bot knows about the zones of the map it is on (Bot.zone)."""

    def __init__(self) -> None:
        self.leaving: str | None = None           # the kind of zone we are walking out of (walkable meanwhile)
        self.told: set[tuple[int, str]] = set()   # "the bot stays out of it", once a run and zone
        self.told_out = False
        self.said_leaving = -math.inf
        self.gave_up_until = -math.inf            # couldn't get out: not tried again for a while
        self.hp: float | None = None              # the last reading, for the surprise hits
        self.drops: list[tuple[float, float]] = []   # (when, share of max HP) of the last falls
        self.alarm = -math.inf                    # when a big hit nobody cast was last seen
        self.told_stopped = False

    def reset(self) -> None:
        """After a death: nothing read before holds."""
        self.hp, self.drops, self.alarm = None, [], -math.inf
        self.gave_up_until, self.told_stopped = -math.inf, False


def _state(bot: object) -> ZoneState | None:
    st = getattr(bot, "zone", None)
    return st if isinstance(st, ZoneState) else None


def leaving(bot: object) -> bool:
    """Walking out of a zone right now: no fighting back, no walk broken off."""
    st = _state(bot)
    return st is not None and st.leaving is not None


def open_kinds(bot: object) -> frozenset[str]:
    """The zone kinds walkable for this bot right now (only while it walks out of one)."""
    st = _state(bot)
    return frozenset((st.leaving,)) if st is not None and st.leaving else frozenset()


def _model(mid: int | None) -> atlaslib.MapModel | None:
    """The closed model of a map with danger zones, else None (nothing to read or do there)."""
    if not mid or not dangerzones.for_map(mid):
        return None
    m = atlas.model(mid)
    return m if getattr(m, "has_zones", False) else None


def _cell(me: dict[str, Any]) -> tuple[int, int]:
    """The cell the game puts a position in (it rounds to the nearest, int(v + 0.5))."""
    return int(float(me["x"]) + 0.5), int(float(me["y"]) + 0.5)


def _name(mid: int, kind: str) -> str:
    return next((z.name for z in dangerzones.for_map(mid) if z.kind == kind), kind)


def _margin(mid: int) -> int:
    return max((z.margin for z in dangerzones.for_map(mid)), default=0)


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
    exit (it would take us off the map), not a ledge, not in a pocket the zone closes in."""
    start = here if opened.ok(*here) else opened.nearest_walkable(here[0], here[1], 4)
    if not start:
        return None
    steps = opened.multi_steps([start])
    ground = closed.walk & ~closed.portal & ~closed.directional & ~atlaslib.grown(closed.zone, clear - 1)
    found = np.flatnonzero(ground.ravel() & (steps >= 0))
    for c in found[np.argsort(steps[found], kind="stable")]:
        cell = (int(c) % closed.W, int(c) // closed.W)
        if cell not in tried and _leads_on(closed, *cell):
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
    if bot.clock.time() - st.alarm <= ALARM_FOR and _margin(mid) and _distance(m, *_cell(me)) <= NEAR:
        return dangerzones.for_map(mid)[0].kind, CLEAR
    return None


def _standing_in(bot: Bot, st: ZoneState, snap: dict[str, Any]) -> bool:
    mid = snap_map(snap)
    m = _model(mid)
    return m is not None and _reason(bot, st, m, mid, snap["self"]) is not None


def must_leave(bot: Bot, snap: dict[str, Any]) -> bool:
    """We stand where we must leave (nothing moves here: a fight or a patrol walk ends for it). Not
    for a while after a way out failed: then we fight and drink where we are."""
    st = _state(bot)
    if st is None or st.leaving or bot.clock.time() < st.gave_up_until:
        return False
    return _standing_in(bot, st, snap)


def inside(bot: Bot) -> bool:
    """We stand where we must leave (one position read; nothing moves)."""
    st = _state(bot)
    if st is None or st.leaving or bot.clock.time() < st.gave_up_until:
        return False
    mid = bot.map_id()
    m = _model(mid)
    return m is not None and _reason(bot, st, m, mid, bot.me()) is not None


def leave(bot: Bot) -> bool:
    """Walk out of the zone we stand in (the hearthstone when walking doesn't do it). True when we
    are out, or there was nothing to leave; False when we couldn't get out."""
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
    if bot.clock.time() < st.gave_up_until:
        return False
    kind, clear = found
    name = _name(mid, kind)
    speak = bot.clock.time() - st.said_leaving >= SAY_AGAIN
    if speak:
        st.said_leaving = bot.clock.time()
    if m.in_zone(float(me["x"]), float(me["y"])):
        bot.log(_("in {zone} with nothing to protect us - leaving it", zone=name), speak=speak)
    else:
        bot.log(_("a big hit no monster cast, close to {zone} - moving away from it", zone=name), speak=speak)
    st.leaving = kind
    target = getattr(bot, "walk_target", None)     # (a walk under way keeps its goal: beasts.keep_riding)
    out = False
    try:
        out = _walk_out(bot, m, mid, kind, clear)
        if not out and bot.has_hearthstone():
            bot.log(_("couldn't get out of {zone}: using the hearthstone", zone=name), speak=True)
            out = bot.go_home(tries=1)
    except Stopped:
        stopped(bot)           # (the player's Stop: nothing more moves)
        raise
    finally:
        st.leaving = None
        bot.walk_target = target
        bot.stuck_in_a_row = 0
    if out:
        st.alarm = -math.inf
        bot.log(_("out of {zone}", zone=name), speak=not st.told_out)
        st.told_out = True
    else:
        st.gave_up_until = bot.clock.time() + GIVE_UP_FOR
    return out


def _walk_out(bot: Bot, closed: atlaslib.MapModel, mid: int, kind: str, clear: int) -> bool:
    """On foot, on the model with the zone open, to the nearest safe cell (another one when that
    walk fails), for EXIT_TIMEOUT at most. True once out."""
    opened = atlas.open_model(mid, frozenset((kind,)))
    end = bot.clock.time() + EXIT_TIMEOUT

    def out(me: dict[str, Any]) -> bool:
        return _safe(closed, _cell(me), clear)

    tried: set[tuple[int, int]] = set()
    for _try in range(EXIT_TRIES):
        me = bot.me()
        if bot.map_id() != mid or out(me):
            return True
        cell = exit_cell(closed, opened, _cell(me), clear, tried)
        if cell is None:
            break
        tried.add(cell)
        try:
            bot.walk_to(cell, near=lambda me: out(me) or bot.clock.time() >= end)
        except NoWay:
            continue
        if bot.map_id() != mid or out(bot.me()):
            return True
        if bot.clock.time() >= end:
            break
    return False


def require_out(bot: Bot) -> None:
    """Leave the zone we stand in, or end the run and leave the character to the player."""
    if leave(bot):
        return
    mid = bot.map_id()
    name = _name(mid, dangerzones.for_map(mid)[0].kind) if dangerzones.for_map(mid) else "?"
    stop = Stopped(_("couldn't get out of {zone} - please take over", zone=name), final=True)
    stop.stay = True       # nothing more moves: no end place, no After list, nothing closed
    raise stop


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
    """Around a farm loop: a farm that ends inside a zone walks out of it; a player's Stop moves
    nothing, only says where we stand."""
    try:
        yield
        leave(bot)
    except Stopped:
        stopped(bot)
        raise


def stopped(bot: Bot) -> None:
    """The player pressed Stop. In a zone nothing moves: say so once, the character is theirs."""
    st = _state(bot)
    if st is None or st.told_stopped or not bot.stop_event.is_set():
        return
    where = bot._where()      # pyright: ignore[reportPrivateUsage]  (one read, no waiting)
    if where is None:
        return
    mid, x, y = where
    m = _model(mid)
    kind = m.in_zone(x, y) if m is not None else None
    if kind and mid:
        st.told_stopped = True
        bot.log(_("stopped inside {zone}: leave it yourself", zone=_name(mid, kind)), speak=True)


def announce(bot: Bot, mid: int) -> None:
    """Once a run: the farmed map has a zone the bot keeps out of."""
    st = _state(bot)
    m = _model(mid) if st is not None else None
    if st is None or m is None or m.zone_cut:
        return
    for z in dangerzones.for_map(mid):
        if z.name not in m.zone_stale and (mid, z.name) not in st.told:
            st.told.add((mid, z.name))
            bot.log(_("{zone} on {map} is dangerous: the bot stays out of it", zone=z.name, map=atlas.label(mid)),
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
