"""Walk to (the walking assistant, Bot.go) to a cell in a danger zone (dangerzones.ZONES).

With "Farm inside poison, lava and fire zones when protected" ticked and the character protected for
that zone when the last stretch begins (its talent, or a fusion beast on - the Swift that Walk to
rides included - with fusion power over the leave line), it walks to the cell itself, the zone open
for this walk only. Otherwise as ever - to the open ground beside it - and it says why.
No beast is put on because of the zone. Only the Walk to window's walk goes in: a script's go and a
message's errand stop at the edge, since they go on and nothing would watch the character inside.

While the zone is open, the protection is read as while one is farmed (zonefarm.watch); lost, the
guard walks us out (engine/hazards) and it goes on to the edge only. Nothing watches once Walk to has
ended, so ending inside says where the character is and, on a beast that costs fusion power, about
how long that lasts.
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Generator, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .. import atlas, dangerzones
from ..clock import clock_for
from ..i18n import _
from ..link import AgentError
from . import beasts, bossrange, hazards, zonefarm
from .botparts.base import GOAL_SEARCH, GameBroken, GameLost, Stopped, WrongCharacter

if TYPE_CHECKING:
    from .bot import Bot


@dataclass
class Aim:
    """Walk to's cell in a zone, while the trip to it runs (ZoneState.aim)."""
    mid: int
    cell: tuple[float, float]
    zone: dangerzones.Zone
    line: str = ""          # said at the end instead of "arrived on {map}"
    lost: bool = False      # the protection was lost inside: not gone back in


@dataclass
class _Guard:
    """What protects us from a zone right now, or why nothing does."""
    how: str = ""                              # "talent" or "beast"; "" for nothing
    what: str = ""                             # the talent's or the beast's name
    beast: tuple[int, str] | None = None
    free: bool = False                         # a beast that costs no fusion power
    power: float | None = None
    why: str = ""                              # why nothing does, as Walk to says it


def zone_at(mid: int, cell: Sequence[float]) -> dangerzones.Zone | None:
    """The danger zone the map model closes this floor cell for (its margin included), or None: a
    cell outside, a wall, or a map whose zone it couldn't close (walked as any ground)."""
    zones = dangerzones.for_map(mid)
    if not zones:
        return None
    m = atlas.model(mid)
    if not m.has_zones or m.zone_cut:
        return None
    x, y = int(cell[0]), int(cell[1])          # (as walk_to takes a cell)
    return next((z for z in zones if z.name not in m.zone_stale and hazards.zone_distance(m, (x, y)) <= z.margin
                 and atlas.open_model(mid, frozenset((z.kind,))).ok(x, y)), None)


def beside(mid: int, cell: Sequence[float]) -> tuple[float, float] | None:
    """The open ground nearest to a cell in a zone, going through the zone: where a route to it is
    planned to (the planner walks the closed map, which has no way to a cell deep inside). None for a
    cell in no zone."""
    zone = zone_at(mid, cell)
    if zone is None:
        return None
    return hazards.exit_cell(atlas.model(mid), atlas.open_model(mid, frozenset((zone.kind,))),
                             (int(cell[0]), int(cell[1])), zone.margin + 1, set())


@contextlib.contextmanager
def aim(bot: Bot, mid: int, cell: Sequence[float] | None) -> Generator[Aim | None]:
    """Around Walk to's trip to a cell: kept while it runs when the cell is in a zone, for the last
    stretch (last_stretch) and the words at the end."""
    st = hazards.state_of(bot)
    zone = zone_at(mid, cell) if st is not None and cell is not None else None
    if st is None or cell is None or zone is None:
        yield None
        return
    way = Aim(mid, (cell[0], cell[1]), zone)
    st.aim = way
    try:
        yield way
    finally:
        st.aim = None


def planned(bot: Bot, dst: int, cell: tuple[float, float] | None) -> tuple[float, float] | None:
    """The cell a route to Walk to's cell is planned to: the open ground beside it when the settings
    let it walk in (whether it is protected is looked at once there), else the cell."""
    st = hazards.state_of(bot)
    way = st.aim if st is not None else None
    if way is None or cell is None or (dst, cell) != (way.mid, way.cell) or not zonefarm.enabled(bot):
        return cell
    return beside(dst, cell) or cell


def aim_back(legs: list[dict[str, Any]], plan_cell: tuple[float, float] | None,
             cell: tuple[float, float] | None) -> None:
    """A route planned beside a zone's cell ends with the walk to the cell itself."""
    if cell is None or plan_cell == cell:
        return
    for leg in legs:
        if leg["do"] == "walk" and (leg["cell"][0], leg["cell"][1]) == plan_cell:
            leg["cell"] = list(cell)


def last_stretch(bot: Bot, leg: dict[str, Any]) -> str:
    """A route's walk to its destination cell: walk_to's answer. For Walk to's cell in a zone, into
    the zone when protected, else to its edge."""
    cell = (leg["cell"][0], leg["cell"][1])
    st = hazards.state_of(bot)
    way = st.aim if st is not None else None
    if st is None or way is None or (leg["map"], cell) != (way.mid, way.cell) or bot.map_id() != way.mid:
        stop = bossrange.walk_stop(bot, cell)    # (following: never right up to a boss by the player)
        return bot.walk_to(cell) if stop is None else bot.walk_to(cell, near=stop)
    way.line = ""
    while not way.lost:
        guard = _guard(bot, way.zone)
        if not guard.how:
            return _to_edge(bot, way, guard.why)
        got, ended = _inside(bot, st, way, guard)
        if ended and ended != "trip":
            way.lost = True             # (the guard got us out, or it went before we were in)
        if got == "map" or not ended:
            return got                  # (walked out by a `wait` meanwhile: looked at again)
    return _to_edge(bot, way, _("the protection was lost"))


def _guard(bot: Bot, zone: dangerzones.Zone) -> _Guard:
    """What protects us from zone right now. Nothing is put on."""
    if not zonefarm.enabled(bot):
        return _Guard(why=_("farming inside zones is off in the character's settings"))
    if not getattr(bot, "walk_into_zones", False):     # (a script's go, a message's errand)
        return _Guard(why=_("only the Walk to window walks into zones"))
    talent = zonefarm.talent_active(bot, zone) if zone.talent else False
    if talent:
        return _Guard("talent", zone.talent or "")
    on = next((r for r in beasts.owned_again(bot) if r.get("active")), None)
    if on is None:
        return _Guard(why=_no_beast(zone, talent))
    name = str(on.get("name") or "")
    if not zonefarm.lasts(on, clock_for(bot), zonefarm.EXPIRY_LEAVE):
        return _Guard(why=_("{beast} expires soon", beast=name))
    if on.get("free"):                          # it never comes off for want of power
        return _Guard("beast", name, (on["id"], name), free=True)
    if bot.agent_sheet:
        bot.ask_sheet(force=True)
    power = zonefarm.fresh_power(bot) if bot.agent_sheet else None
    if power is None:
        return _Guard(why=_("fusion power can't be read"))
    leave = zonefarm.lines(bot)[0]
    if power <= leave:
        return _Guard(why=_("fusion power {n} isn't over the leave line {line}", n=int(power), line=int(leave)))
    return _Guard("beast", name, (on["id"], name), power=power)


def _no_beast(zone: dangerzones.Zone, talent: bool | None) -> str:
    if zone.talent is None:
        return _("no fusion beast is on")
    if talent is None:
        return _("{what} can't be read and no fusion beast is on", what=zone.talent)
    return _("{what} isn't activated and no fusion beast is on", what=zone.talent)


def _open(bot: Bot, st: hazards.ZoneState, zone: dangerzones.Zone, guard: _Guard) -> None:
    """The zone open to this walk, watched as a farmed one (zonefarm.watch)."""
    now = bot.clock.time()
    st.state, st.how, st.mid, st.kind, st.name = hazards.IN, guard.how, zone.map, zone.kind, zone.name
    st.beast, st.walking, st.free, st.walk_ended = guard.beast, True, guard.free, ""
    st.mounted, st.untold, st.due, st.off_since, st.reached = False, False, "", None, False
    st.power, st.alarm, st.drops = guard.power, -math.inf, []
    st.entered_at = st.reason_at = st.power_at = st.talent_at = st.read_done = st.read_at = now


def _inside(bot: Bot, st: hazards.ZoneState, way: Aim, guard: _Guard) -> tuple[str, str]:
    """The walk with the zone open: walk_to's answer, and why the zone closed under it ("": it
    didn't)."""
    _open(bot, st, way.zone, guard)
    bot.log(_("walking into {zone}, protected by {what}", zone=way.zone.name, what=guard.what))
    try:
        got = bot.walk_to(way.cell)
        if st.walking and got != "map":
            _last_look(bot, st)
            if st.due:
                hazards.require_out(bot)        # (lost just as it arrived: the guard, now)
            way.line = _where(bot, st, way.zone) if st.walking else ""
    except Stopped as e:
        _say_where_stopped(bot, st, way, e)
        raise
    finally:
        ended = "" if st.walking else st.walk_ended
        if st.walking:
            st.end_visit()                      # closed again for everything else; nothing moves
    return got, ended


def _last_look(bot: Bot, st: hazards.ZoneState) -> None:
    """The protection read once more as the walk ends, before it says where we are: a short walk can
    end between two readings."""
    if st.how == "beast" and not st.free and bot.agent_sheet:
        bot.ask_sheet(force=True)
    st.read_at = -math.inf
    zonefarm.watch(bot, bot.me())


def _where(bot: Bot, st: hazards.ZoneState, zone: dangerzones.Zone) -> str:
    """The words for a walk that ends inside the zone; "" when it ended outside."""
    if bot.map_id() != zone.map:
        return ""
    x, y = hazards.cell_of(bot.me())
    if hazards.zone_distance(atlas.model(zone.map), (x, y)) > zone.margin:
        return ""
    lasts = hazards.beast_left(bot, st)
    if lasts:
        return _("in {zone} at {x},{y} on {beast}: it comes off in about {n} minutes - leave before then, nothing "
                 "watches once Walk to has ended", zone=zone.name, x=x, y=y, beast=lasts[1], n=lasts[2])
    what = st.beast[1] if st.how == "beast" and st.beast else zone.talent
    return _("in {zone} at {x},{y}, protected by {what}: leave it yourself, nothing watches once Walk to has ended",
             zone=zone.name, x=x, y=y, what=what)


def _say_where_stopped(bot: Bot, st: hazards.ZoneState, way: Aim, e: Stopped) -> None:
    """A walk that fails inside (stuck, a stop rule): nothing else says where it left us. Not on the
    player's Stop (hazards.stopped says it), once left to the player (said), nor with the game gone."""
    if (not st.walking or bot.stop_event.is_set() or getattr(e, "stuck_in_zone", False)
            or isinstance(e, (GameLost, GameBroken, WrongCharacter))):
        return
    try:
        line = _where(bot, st, way.zone)
    except (AgentError, OSError, ValueError, Stopped):      # (the failure under way is what ends it)
        return
    if line:
        bot.log(line, speak=True)


def _edge_line(way: Aim, why: str) -> str:
    return _("stopped at the edge of {zone} on {map}: {why}", zone=way.zone.name, map=atlas.label(way.mid), why=why)


def _to_edge(bot: Bot, way: Aim, why: str) -> str:
    """As ever: to the open ground beside the cell, and why it stops there."""
    x, y = int(way.cell[0]), int(way.cell[1])
    m = atlas.model(way.mid)
    goal = way.cell
    if not m.ok(x, y) and m.nearest_walkable(x, y, GOAL_SEARCH) is None:     # (walk_to's "can't be reached")
        if not way.lost:
            raise Stopped(_("{cell} is inside {zone} on {map}, out of reach from outside: {why}",
                            cell="%d,%d" % (x, y), zone=way.zone.name, map=atlas.label(way.mid), why=why))
        goal = beside(way.mid, way.cell) or way.cell         # (on the way already: its nearest edge)
    got = bot.walk_to(goal)
    if got not in ("map", "stuck"):         # (a walk that gave up is nowhere near the edge: travel says so)
        way.line = _edge_line(way, why)
    return got
