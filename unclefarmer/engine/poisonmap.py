"""A map poisoned all over (dangerzones.POISONED: Polson Wetland): standing anywhere on it takes
45 % of max HP at every pulse, in bursts too, so only never being there unprotected helps. The
protections: the Poison Immunity talent (then everything is as ever, the talent watched), or a
fusion beast.

A farm of it needs one of them (start): the talent, or the character's "fight as fusion beast" as a
usable Fierce beast - else the farm is refused (FarmRefused) and the script goes on. With the beast it
is the danger zones' cycle (engine/zonefarm) with "outside" on the other side of its doors: the trip
there stops at the door (gate), waits there for the fusion power and a quiet moment, puts the beast
on, fills HP and goes in (farm_round); inside, the power, the beast and the talent are read every few
seconds (watch); out through the nearest door to Fertile Wilds or the sailing port (leave), never to
the Underground Water Cave, whose only door leads back in. With nothing protecting us on it, the
hearthstone first. A walk that counts on the beast looks for it as it goes (walk_check). The hearthstone
is used here only with the stones box ticked (travel.stones_allowed); unticked, the bot walks, and says
so.

Other trips: a crossing or a Walk to with too little fusion power waits at the door (gate);
following and `come` never go in without the talent; a death there never comes back on the map.
Every function answers a neutral value on a bot without the state (small stand-ins in tests).
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Callable, Generator, Sequence
from typing import TYPE_CHECKING, Any, NoReturn

import numpy as np
import numpy.typing as npt

from .. import atlas, atlaslib, dangerzones, jsonio, stats, travel
from ..clock import clock_for
from ..i18n import _
from ..link import AgentError
from . import beasts, hazards, watchdog, xpcard, zonefarm
from .botparts.base import FarmRefused, NoWay, Respawned, Stopped, snap_map
from .hazards import IN, LEAVING, OUT, RECHARGE, WANT, PoisonVisit, ZoneState

if TYPE_CHECKING:
    from .bot import Bot

PLACE = dangerzones.POLSON     # the one map poisoned all over so far
STEP_POWER = 0.02              # fusion power a step of walking costs, with room (3 a minute, 3-4 steps a second)
STEP_SECONDS = 0.4             # ... and a step's seconds, to tell whether a beast that expires lasts
MOUNT_WAIT = 30.0              # seconds at a door for a beast to go on before a Walk to goes in all the same
SPARE = 3.0                    # ... and this much over it
WALK_ON = 10.0                 # go in only with this much over the walk in and the line to leave at there
FULL = 100.0                   # the fusion gauge
DOOR_NEAR = 1.5                # this near the waiting spot by a door: there
DOOR_CLEAR = 2                 # cells the waiting spot keeps from the exit itself
DOOR_FAR = 60.0                # further than this from it: the way there is a trip (riding)
OUT_TRIES = 4                  # walks to a door out: two to the nearest one, then the other
WAIT_LOOK = 2.0                # seconds between two looks while waiting at a door
TALENT_TRIES = 3               # readings of the talent before it counts as unreadable
LEADER_INSIDE_FOR = 300.0      # seconds without Shift+P after the followed player was seen in there
URGENT = ("beast", "talent", "unprotected")     # nothing protects us: the hearthstone first
LOOK_EVERY = 1.0               # seconds between two looks of a walk under way (walk_check)
SEEN_FOR = 30.0                # a beast seen on this recently and gone now: said
STONE_AGAIN = 60.0             # a hearthstone tried on a walk: not tried on one again for this long
FUSE_LEAST = 10                # under this fusion power the game puts no beast that costs it on
PUSH_REACH = 8                 # cells a push of getting unstuck may carry us, with room

Leg = dict[str, Any]
Cell = tuple[int, int]


# ------------------------------------------------------------------ where we are, what protects us

def _state(bot: object) -> ZoneState | None:
    return hazards.state_of(bot)


def _here(bot: object) -> dangerzones.PoisonedMap | None:
    """The poisoned map we stand on, or None."""
    read: Any = getattr(bot, "map_id", None)
    mid: Any = read() if callable(read) else None
    return dangerzones.poisoned(mid)


def immune(bot: Bot, fresh: bool = False) -> bool:
    """The Poison Immunity talent is activated. Read every few seconds at most (fresh: now) and asked
    again when it can't be read; unreadable for long, it counts as off."""
    st = _state(bot)
    if st is None:
        return False
    v = st.poison
    now = bot.clock.time()
    if not fresh and now < v.talent_read_at:
        return v.talent
    got = zonefarm.talent_active(bot, PLACE)
    for _try in range(TALENT_TRIES - 1):
        if got is not None:
            break
        bot.sleep(0.3)
        got = zonefarm.talent_active(bot, PLACE)
    v.talent_read_at = now + zonefarm.READ_EVERY
    v.talent_unread = False
    if got is None:
        got = v.talent and now - max(v.talent_at, getattr(bot, "resumed_at", 0.0)) <= zonefarm.STALE
        v.talent_unread = not got         # (counted as off, but it may well protect us: said so)
    elif got:
        v.talent_at = now
    v.talent = got
    return got


def _unread_line() -> str:
    return _("the talents can't be read - staying out of {zone}", zone=PLACE.name)


def exposed(bot: Bot) -> bool:
    """On a poisoned map without its talent: only a fusion beast protects us."""
    return _state(bot) is not None and _here(bot) is not None and not immune(bot)


def stays_out(bot: Bot, mid: int | str | None) -> bool:
    """mid is a poisoned map we don't walk into without the talent (following, `come`, a survey, the
    end of a run)."""
    return dangerzones.poisoned(mid) is not None and _state(bot) is not None and not immune(bot)


def stays_put(bot: object) -> bool:
    """A keyboard tool's run on a poisoned map: it never walks the character off it."""
    return bool(getattr(bot, "keyboard_tool", False)) and _here(bot) is not None


def farm_trip(bot: Bot) -> bool:
    """A farm of a poisoned map on a fusion beast is under way: its trip waits at the door."""
    st = _state(bot)
    return st is not None and st.poison.farm is not None and st.poison.how == "beast"


def waiting_to_go_in(bot: Bot) -> bool:
    """The farm's trip stopped at the door: the farm loop takes it in."""
    st = _state(bot)
    return st is not None and st.poison.farm is not None and st.poison.how == "beast" and st.poison.state != IN


def _rows(bot: Bot) -> list[dict[str, Any]]:
    rows = beasts.owned(bot)
    if not rows:
        bot.sleep(0.3)                  # (an unreadable list: asked again a moment later)
        rows = beasts.owned(bot)
    return rows


def _on(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    return next((r for r in rows if r.get("active")), None)


# ------------------------------------------------------------------ the map and its doors

def _door_to(here: int, into: int) -> Leg | None:
    """The leg through a door of map `here` into map `into`, as the planner writes it."""
    for e in atlas.maps().get(here, {}).get("exits", []):
        if e.get("dest") == into and e.get("stand") and e.get("rect"):
            return {"do": "exit", "map": here, "stand": e["stand"], "rect": e["rect"], "dest": into}
    return None


def _arrival(mid: int, from_map: int) -> Cell | None:
    """Where the game puts us on mid coming from from_map."""
    for a in atlas.maps().get(mid, {}).get("arrivals", []):
        if from_map in a.get("sources", []) and a.get("point"):
            return int(a["point"][0]), int(a["point"][1])
    return None


def _spot(door: Leg) -> tuple[float, float]:
    """Where to wait by a door: near where we come out of it, but DOOR_CLEAR cells from the exit at
    least (a step too many while waiting would take us through), in a safe zone when one is there."""
    here, into = int(door["map"]), int(door["dest"])
    start = _arrival(here, into) or (int(door["stand"][0]), int(door["stand"][1]))
    m = atlas.model(here)
    x1, y1, x2, y2 = door["rect"]
    best: tuple[bool, int, Cell] | None = None
    for x in range(start[0] - 4, start[0] + 5):
        for y in range(start[1] - 4, start[1] + 5):
            if not m.ok(x, y) or m.portal[y, x] or max(x1 - x, x - x2, y1 - y, y - y2) < DOOR_CLEAR:
                continue
            key = (not atlas.in_safe_zone(here, x, y), abs(x - start[0]) + abs(y - start[1]), (x, y))
            if best is None or key < best:
                best = key
    cell = best[2] if best is not None else start
    return float(cell[0]), float(cell[1])


def _away_from(bot: Bot, cell: tuple[float, float]) -> float:
    me = bot.me()
    return math.hypot(float(me["x"]) - cell[0], float(me["y"]) - cell[1])


def _waiting_there(bot: Bot, door: Leg) -> bool:
    """By the door's waiting spot, and clear of the exit itself (we come out of it one cell away)."""
    x, y = hazards.cell_of(bot.me())
    x1, y1, x2, y2 = door["rect"]
    return max(x1 - x, x - x2, y1 - y, y - y2) >= DOOR_CLEAR and _away_from(bot, _spot(door)) <= DOOR_NEAR


def _walk_to_door(bot: Bot, door: Leg) -> str:
    """walk_to's answer, "" when we wait there already."""
    return "" if _waiting_there(bot, door) else bot.walk_to(_spot(door))


def _field(st: ZoneState, key: object, cells: Sequence[Cell]) -> npt.NDArray[np.int32]:
    """Steps from the cells to every cell of the poisoned map, kept while its model is."""
    m = atlas.model(PLACE.map)
    got = st.poison.fields.get(key)
    if got is None or got[0] is not m:
        got = st.poison.fields[key] = (m, m.multi_steps(cells))
    return got[1]


def _step(m: atlaslib.MapModel, field: npt.NDArray[np.int32], cell: Cell) -> float:
    x, y = cell
    if not m.ok(x, y):
        near = m.nearest_walkable(x, y, 4)
        if near is None:
            return math.inf
        x, y = near
    d = int(field[y * m.W + x])
    return math.inf if d < 0 else float(d)


def _doors_out() -> list[Leg]:
    return [d for d in (_door_to(PLACE.map, out) for out in PLACE.doors_out) if d is not None]


def steps_out(st: ZoneState, cell: Cell) -> float:
    """Steps from a cell of the poisoned map to its nearest safe door (the straight way, and half as
    much again, for a cell the walk can't reach)."""
    stands = [(int(d["stand"][0]), int(d["stand"][1])) for d in _doors_out()]
    d = _step(atlas.model(PLACE.map), _field(st, "out", stands), cell)
    return d if d < math.inf else 1.5 * min(math.hypot(cell[0] - x, cell[1] - y) for x, y in stands)


def _walk_power(bot: Bot, st: ZoneState) -> float:
    """The fusion power the walk from here to the nearest safe door needs."""
    return steps_out(st, hazards.cell_of(bot.me())) * STEP_POWER + SPARE


def _line_here(bot: Bot, st: ZoneState) -> float:
    """Leave at this power: the character's line, or more where the door is far."""
    return max(zonefarm.lines(bot)[0], _walk_power(bot, st))


def _farm_spot(bot: Bot, st: ZoneState, m: atlaslib.MapModel, field: npt.NDArray[np.int32]) -> Cell | None:
    """The farm's nearest ground from a door: a cell of its ready loop, else of its area."""
    if st.poison.loop:
        cells = [c for c in st.poison.loop if m.ok(*c)]
        return min(cells, key=lambda c: _step(m, field, c)) if cells else None
    farm_filter: Any = getattr(bot, "farm_filter", None)
    area = farm_filter[0] if farm_filter else None
    if not area:
        return None
    x1, y1, x2, y2 = (int(n) for n in area)
    x1, y1 = max(0, x1), max(0, y1)
    sub = field.reshape(-1, m.W)[y1:y2 + 1, x1:x2 + 1]
    if not sub.size or not (sub >= 0).any():
        return None
    iy, ix = np.unravel_index(int(np.argmin(np.where(sub >= 0, sub, np.iinfo(np.int32).max))), sub.shape)
    return x1 + int(ix), y1 + int(iy)


def _in_costs(bot: Bot, st: ZoneState, here: int) -> tuple[float, float]:
    """(power the walk in from the door on map `here` takes, the line to leave at where the farm is)."""
    got = st.poison.costs.get(here)
    if got is None:
        m = atlas.model(PLACE.map)
        arrive = _arrival(PLACE.map, here) or (int(_doors_out()[0]["stand"][0]), int(_doors_out()[0]["stand"][1]))
        field = _field(st, ("from", here), [arrive])
        spot = _farm_spot(bot, st, m, field) or arrive
        walk = _step(m, field, spot)
        got = st.poison.costs[here] = (walk if walk < math.inf else 0.0, steps_out(st, spot))
    walk, out = got
    return walk * STEP_POWER, max(zonefarm.lines(bot)[0], out * STEP_POWER + SPARE)


def _entry_need(bot: Bot, st: ZoneState, here: int) -> float:
    """Power to go in with: the go back line, or the walk in and the line there with room - so a low
    go back line doesn't send us in and out for ever."""
    walk_in, line = _in_costs(bot, st, here)
    return min(FULL, max(zonefarm.lines(bot)[1], walk_in + line + WALK_ON))


def _confirm_need(bot: Bot, st: ZoneState, here: int) -> float:
    walk_in, line = _in_costs(bot, st, here)
    return min(FULL, walk_in + line + zonefarm.ENTER_OVER_EXIT)


def _visit_seconds(bot: Bot, st: ZoneState, here: int) -> float:
    """The walk in from the door on map `here` and back out, in seconds."""
    _in_costs(bot, st, here)          # (kept in costs)
    walk, out = st.poison.costs[here]
    return (walk + out) * STEP_SECONDS


def _walk_seconds(bot: Bot, st: ZoneState) -> float:
    """The walk from where we stand to the nearest safe door, in seconds."""
    return steps_out(st, hazards.cell_of(bot.me())) * STEP_SECONDS


def _power(bot: Bot, st: ZoneState, every: float) -> float | None:
    """Fusion power, asked for again after `every` seconds (0: now)."""
    v = st.poison
    now = bot.clock.time()
    if every <= 0 or now >= v.power_read_at:
        v.power_read_at = now + every
        bot.ask_sheet(force=True)
        v.power = zonefarm.fresh_power(bot)
        if v.power is not None:
            v.power_at = now
    return v.power


# ------------------------------------------------------------------ a farm of it

def start(bot: Bot, mid: int, instance: bool) -> None:
    """At the head of a farm: a farm of a poisoned map needs the talent or a ready fusion beast, else
    it is refused (FarmRefused) - after walking out, if we stand on it."""
    st = _state(bot)
    if st is None:
        return
    st.poison.farm, st.poison.went_in = None, False
    if instance or dangerzones.poisoned(mid) is None:
        return
    talent = immune(bot, fresh=True)
    why = "" if talent else _why_not(bot, st)
    if why:
        if exposed(bot):
            leave(bot, "unprotected" if _on(_rows(bot)) is None else "swap")
        _refuse(bot, st, why, started=False)
    v = st.poison
    v.end_visit()
    v.farm, v.how = int(mid), "talent" if talent else "beast"
    v.door, v.loop, v.beast, v.costs = None, None, None, {}
    v.power_read_at = v.read_at = -math.inf


def _why_not(bot: Bot, st: ZoneState) -> str:
    """"" when a fusion beast can take us in - now, or once its cooldown is over - else why not
    (zonefarm.zone_beast's words)."""
    if not bot.agent_sheet:
        return "agent"            # its power couldn't be read without a key
    beast, why = zonefarm.zone_beast(bot, _rows(bot), zonefarm.EXPIRY_ENTRY)
    return "" if beast is not None or why == "cooldown" else why


def _refuse(bot: Bot, st: ZoneState, why: str, *, started: bool) -> NoReturn:
    v = st.poison
    key = ("refused", PLACE.name)
    main = _("not farming {map}: its ground poisons everywhere and nothing protects us there - activate "
             "Poison Immunity, or choose a Fierce beast under Fight as fusion beast", map=atlas.name(PLACE.map))
    if v.talent_unread:           # it may protect us: not a refusal to choose a beast
        key, main = ("unread", PLACE.name), _unread_line()
    if why.startswith("expiring:"):
        main = _("{beast} expires soon - not used in {zone}", beast=why[9:], zone=PLACE.name)
        zonefarm.say_once(bot, st, key, main)
    elif why == "agent":
        main = _("fusion power can't be read - staying out of {zone}", zone=PLACE.name)
        zonefarm.say_why(bot, st, PLACE, why)     # (spoken once: an agent too old is named)
        bot.log(main)
    elif why.startswith(("swift:", "unknown:")) and not v.talent_unread:
        zonefarm.say_why(bot, st, PLACE, why)     # (spoken once: which beast)
        bot.log(main)
    else:
        zonefarm.say_once(bot, st, key, main)
    raise FarmRefused(main, started=started, went_in=v.went_in)


@contextlib.contextmanager
def around_farm(bot: Bot, farm_map: int | None,
                loop: list[tuple[int, int]] | None = None) -> Generator[None]:
    """Around a farm loop (loop: its ready patrol loop): a farm that ends on a poisoned map walks out
    of it; a player's Stop moves nothing, only says where we stand."""
    st = _state(bot)
    wet = st is not None and farm_map is not None and st.poison.farm == farm_map
    if st is not None and wet:
        st.poison.loop = loop
    try:
        yield
        if st is not None and wet:
            try:
                require_out(bot, "end")
            except Respawned:
                hazards.reset(bot)        # died on the way out: the farm is over all the same
            if st.poison.mounted:
                st.poison.take_off = True
            _take_off_later(bot, st)
    except Stopped:
        stopped(bot)
        raise
    finally:
        end(bot)


def end(bot: Bot) -> None:
    """The farm is over: nothing more is farmed on a poisoned map."""
    st = _state(bot)
    if st is None:
        return
    if st.poison.state in (IN, LEAVING):
        stats.zone_farm_over(bot)          # (still on it: the results' visit ends with the farm)
    st.poison.end_visit()
    st.poison.farm, st.poison.door, st.poison.loop = None, None, None


def farm_round(bot: Bot, mid: int) -> bool:
    """A farm's round, on its poisoned map or on the way to it. True when it acted (the loop reads the
    world again)."""
    st = _state(bot)
    if st is None or st.poison.farm != mid:
        return False
    v = st.poison
    if v.take_off:
        _take_off_later(bot, st)
    here = bot.map_id()
    if immune(bot):
        _by_talent(bot, st, here)
        return False
    if v.how == "talent":              # the talent is off now: only a beast protects from here on
        v.how = "beast"
        if here != mid:
            stats.zone_left(bot, gone=True)     # (off the map already: that visit is over)
            v.state = OUT
        else:
            v.due = "talent"
    if here == mid:
        return _on_it(bot, st)
    return _off_it(bot, st, here)


def _by_talent(bot: Bot, st: ZoneState, here: int) -> None:
    """With the talent everything is as ever; the beast is free again."""
    v = st.poison
    if v.how != "talent":
        v.how, v.entry_until = "talent", 0.0
    v.due = ""
    if here != v.farm:
        stats.zone_left(bot, gone=True)     # (off the map: a visit under way is over)
        v.state = OUT
    elif v.state != IN:
        v.state, v.mounted = IN, False
        v.entered_at = v.read_done = bot.clock.time()
        v.read_at = v.entered_at + zonefarm.READ_EVERY
        bot.farmed = True
        stats.zone_entered(bot, PLACE.map)
        _say_in(bot, st, PLACE.talent)


def _on_it(bot: Bot, st: ZoneState) -> bool:
    v = st.poison
    if v.state != IN or v.due == "talent":
        return _arrived(bot, st)
    if due_now(bot):
        leave(bot, v.due)
        return True
    return False


def _arrived(bot: Bot, st: ZoneState) -> bool:
    """On it outside the beast's cycle (the run started here, a death, the talent gone): farmed from
    here when the zone beast is on with power enough, else walked out first."""
    v = st.poison
    if _take_over(bot, st):
        return False
    active = _on(_rows(bot))
    if active is not None and active.get("kind") == "fierce":
        power = None if active.get("free") else _power(bot, st, 0.0)
        if active.get("free") or (power is not None and power > _line_here(bot, st)):
            why = "swap"                  # (it can't take over for another reason: not low power)
        else:
            why = "unread" if power is None else "power"
    else:
        why = "talent" if v.due == "talent" else "swap" if active is not None else "unprotected"
    v.due = ""
    leave(bot, why)
    return True


def _go_in(bot: Bot, st: ZoneState, beast: dict[str, Any]) -> None:
    """In, protected by this beast, from here on."""
    v = st.poison
    now = bot.clock.time()
    v.state, v.how = IN, "beast"
    v.beast, v.free = (beast["id"], str(beast["name"])), bool(beast.get("free"))
    v.due, v.entry_until, v.hold_at, v.block_for, v.alarm, v.bare = "", 0.0, None, 0.0, -math.inf, False
    v.entered_at = v.power_at = v.read_done = now
    v.read_at = now                      # (read at once, not in a few seconds)
    st.drops = []
    bot.farmed = True
    stats.zone_entered(bot, PLACE.map)
    if v.farm is not None:
        watchdog.start(bot, v.farm)      # (the wait outside is no time without a kill)
    _say_in(bot, st, v.beast[1])


def _say_in(bot: Bot, st: ZoneState, what: str) -> None:
    key = ("in", PLACE.name)
    st.poison.went_in = True
    bot.log(_("in {zone}, protected by {what}", zone=PLACE.name, what=what), speak=key not in st.said)
    st.said.add(key)


# ------------------------------------------------------------------ outside, by a door

def _off_it(bot: Bot, st: ZoneState, here: int) -> bool:
    v = st.poison
    if v.state in (IN, LEAVING):
        _left(bot, st, v.due or "trip")     # out by a stone, a door, a death...
    farm = v.farm
    door = v.door if v.door and v.door.get("map") == here and v.door.get("dest") == farm else None
    door = door or (_door_to(here, farm) if farm is not None else None)
    if door is None or _away_from(bot, _spot(door)) > DOOR_FAR:
        return False                        # the farm loop travels there: the trip stops at the door
    return _at_the_door(bot, st, here, door)


def _at_the_door(bot: Bot, st: ZoneState, here: int, door: Leg) -> bool:
    """The beast off until the power is back, then, once it is quiet, on; HP up and in. A fight, a
    trip to town for a full bag and the run's stop rules go on meanwhile."""
    v = st.poison
    if v.state == OUT:
        v.state = WANT                      # (no beast that costs power goes on from here)
    bot.look_after()
    if bot.attackers():
        bot.fight_back()
        bot.sleep(0.5)                      # (one it won't fight still strikes: no busy loop)
        return True
    if bot.bag_check():
        return True
    if not _waiting_there(bot, door):
        bot.walk_to(_spot(door))
        return True
    rows = _rows(bot)
    beast, why = zonefarm.zone_beast(bot, rows, zonefarm.EXPIRY_ENTRY + _visit_seconds(bot, st, here))
    if beast is None and why != "cooldown":
        _refuse(bot, st, why, started=True)      # (the only beast expired, expiring, no longer chosen...)
    if beast is None:                            # (a beast cooling down is waited for)
        zonefarm.say_once(bot, st, ("cooldown", PLACE.name),
                          _("fusion beast cooling down: waiting before going into {zone}", zone=PLACE.name))
        bot.sleep(WAIT_LOOK)
        return True
    active = _on(rows)
    if active is not None and not active.get("free") and active["id"] != beast["id"]:
        _take_off(bot, st)                   # (another beast costing power: off)
        return True
    entry = bot.clock.time() < v.entry_until and active is not None and active["id"] == beast["id"]
    if not entry and not _ready(bot, st, here, beast, active):
        return True
    if bot.clock.time() < v.block_until:
        bot.sleep(WAIT_LOOK)
    elif not zonefarm.calm(bot):
        zonefarm.say_once(bot, st, "quiet", _("waiting for a quiet moment"))
        bot.sleep(0.5)
    else:
        _enter(bot, st, here, door, beast)
    return True


def _ready(bot: Bot, st: ZoneState, here: int, beast: dict[str, Any], active: dict[str, Any] | None) -> bool:
    """The power to go in with is there; else wait for it, the beast off."""
    v = st.poison
    if beast.get("free"):
        return True
    power = _power(bot, st, zonefarm.RECHARGE_READ if v.state == RECHARGE else zonefarm.READ_EVERY)
    if power is None:
        zonefarm.say_once(bot, st, ("power", PLACE.name),
                          _("fusion power can't be read - staying out of {zone}", zone=PLACE.name))
        bot.sleep(WAIT_LOOK)
        return False
    need = _entry_need(bot, st, here)
    if power >= need - zonefarm.POWER_TOL:
        v.state = WANT
        return True
    if active is not None and not active.get("free"):
        _take_off(bot, st)                   # it comes back with none on
    zonefarm.say_waiting(bot, st, PLACE, power, need)
    bot.sleep(WAIT_LOOK)
    return False


def _enter(bot: Bot, st: ZoneState, here: int, door: Leg, beast: dict[str, Any]) -> None:
    """The beast on (outside), checked, HP up, and through the door."""
    v = st.poison
    rows = _rows(bot)
    me = bot.me()
    hp, top = me.get("hp", 0), me.get("maxhp", 0) or 1
    if zonefarm.riding_it(rows, beast["id"]):
        full: float | None = top - float(beast.get("hp") or 0)    # on already: the max without it
    else:
        full = top if hp >= top else None
    if not zonefarm.has_red(bot) and (full is None or hp < full):
        zonefarm.say_once(bot, st, ("hp", PLACE.name), _("not enough HP to go into {zone} yet", zone=PLACE.name))
        bot.sleep(WAIT_LOOK)
        return
    st.mounting = v.entering = True          # nothing else touches the beast from here on
    try:
        if not beasts.wear(bot, beast["id"]):
            if beasts.attacked_since(bot) >= beasts.QUIET:       # not an attack: the game refused it
                _refused(bot, st, str(beast["name"]))
            return
        v.mounted = True
        v.beast, v.free = (beast["id"], str(beast["name"])), bool(beast.get("free"))
        _checked_in(bot, st, here, door, beast, full)
    finally:
        st.mounting = v.entering = False


def _checked_in(bot: Bot, st: ZoneState, here: int, door: Leg, beast: dict[str, Any], full: float | None) -> None:
    """The beast is on: in only when the game shows it, the power is enough and HP is up."""
    v = st.poison
    bot.ask_sheet(force=True)
    power = zonefarm.fresh_power(bot)
    if not zonefarm.riding_it(_rows(bot), beast["id"]):
        _refused(bot, st, str(beast["name"]))
        return
    if not v.free and (power is None or power < _confirm_need(bot, st, here) - zonefarm.POWER_TOL):
        _abort(bot, st)
        return
    got = zonefarm.fill_hp(bot, full)
    if got == "attacked":
        v.entry_until = bot.clock.time() + zonefarm.ENTRY_KEEP     # fought off first, then looked at again
    elif got == "low":
        bot.log(_("not enough HP to go into {zone} yet", zone=PLACE.name))
        _abort(bot, st)
    elif zonefarm.riding_it(_rows(bot), beast["id"]):   # (still on: filling HP ran our other jobs too)
        _cross(bot, st, door, beast)
    else:
        _abort(bot, st)


def _cross(bot: Bot, st: ZoneState, door: Leg, beast: dict[str, Any]) -> None:
    bot.crossing_poison = True           # through the door without stopping to fight
    try:
        with planned(bot, door):
            bot.cross_exit(door)
    finally:
        bot.crossing_poison = False
    if bot.map_id() == st.poison.farm:
        _go_in(bot, st, beast)
    else:
        _block(bot, st)


def _refused(bot: Bot, st: ZoneState, name: str) -> None:
    _block(bot, st, beasts.REFUSED_FOR)
    bot.log(_("{beast} wouldn't go on - staying out of {zone}", beast=name, zone=PLACE.name), speak=True)


def _abort(bot: Bot, st: ZoneState) -> None:
    """Not going in after all: the beast off again, and a while before the next try."""
    st.poison.entry_until = 0.0
    _take_off(bot, st)
    _block(bot, st)


def _block(bot: Bot, st: ZoneState, at_least: float = zonefarm.ENTER_BLOCK) -> None:
    v = st.poison
    v.block_for = min(zonefarm.ENTER_BLOCK_MOST, max(v.block_for * 2, at_least))
    v.block_until = bot.clock.time() + v.block_for


def _take_off(bot: Bot, st: ZoneState) -> None:
    """The beast on, off (outside), so its fusion power comes back."""
    v = st.poison
    now = bot.clock.time()
    if now < v.take_off_at or bot.me().get("hp", 1) <= 0:
        bot.sleep(0.5)
        return
    v.take_off_at = now + zonefarm.TAKE_OFF_AGAIN
    if beasts.take_off(bot):
        v.mounted = False
        zonefarm.forget_hp(bot, st)


def _take_off_later(bot: Bot, st: ZoneState, urgent: bool = False) -> None:
    """The beast we went in with, off once outside: at once when urgent, else once nothing attacks us."""
    v = st.poison
    now = bot.clock.time()
    if not v.take_off or now < v.take_off_at or (not urgent and bot.attackers()):
        return
    if bot.me().get("hp", 1) <= 0 or exposed(bot):
        return                                 # never on the poisoned map without the talent
    if v.beast is None or not zonefarm.riding_it(_rows(bot), v.beast[0]):
        v.take_off = False
        return
    v.take_off_at = now + zonefarm.TAKE_OFF_AGAIN
    if beasts.take_off(bot):
        v.take_off = False
        zonefarm.forget_hp(bot, st)


def _left(bot: Bot, st: ZoneState, why: str, *, walked: bool = False) -> None:
    """Off the map: the visit is over. Low power starts a recharge at the door; the beast we went in
    with comes off. walked: we just took ourselves off it (else found elsewhere: when isn't known)."""
    v = st.poison
    if v.state not in (IN, LEAVING):
        return
    how, mounted, due, now = v.how, v.mounted, v.due, bot.clock.time()
    v.state, v.due, v.mounted = OUT, "", False
    # (low fusion power: at the line, or too little of it left for where a trip takes us)
    low_power = how == "beast" and (why in ("power", "short") or due == "power")
    stats.zone_left(bot, low_power=low_power, gone=not walked)
    if why in ("power", "unread", "short") and how == "beast":
        v.state, v.power_read_at = RECHARGE, now + zonefarm.RECHARGE_READ
        if why == "unread":          # (what was read before tells nothing now: read afresh)
            v.power, v.power_read_at = None, -math.inf
    if how == "beast" and v.beast and (mounted or why != "trip"):     # (a trip keeps a beast we didn't put on)
        v.take_off = True
        _take_off_later(bot, st, urgent=True)
    if v.farm is not None:
        xpcard.away(bot, _("out of {zone}", zone=PLACE.name))     # (no monsters till we are back in)


def moved(bot: Bot, mid: int) -> None:
    """A trip went on from the map: a visit inside is over."""
    st = _state(bot)
    if st is not None and st.poison.state in (IN, LEAVING) and st.poison.farm not in (None, mid):
        _left(bot, st, st.poison.due or "trip")


def away_round(bot: Bot) -> None:
    """A wait away from a boss, off the map: a visit inside is over."""
    st = _state(bot)
    if st is None or st.poison.farm is None:
        return
    moved(bot, bot.map_id())
    if st.poison.take_off:
        _take_off_later(bot, st)


# ------------------------------------------------------------------ inside

def watch(bot: Bot, me: dict[str, Any]) -> None:
    """Every look_after inside, during a farm: the protection, and a reason to leave. Read every few
    seconds, and at once after a pause or a reconnect."""
    st = _state(bot)
    if st is None:
        return
    v = st.poison
    if v.farm is None or v.state != IN or me.get("hp", 1) <= 0:
        return
    mid = getattr(bot, "_snap_map_id", None)
    if mid and mid != v.farm:
        return                                # (moved off: the next round ends the visit)
    if v.how == "beast" and v.alarm >= v.entered_at:
        _surprise(bot, st)
    now = bot.clock.time()
    if now < v.read_at and getattr(bot, "resumed_at", 0.0) <= v.read_done:
        return
    v.read_at, v.read_done = now + zonefarm.READ_EVERY, now
    talent = immune(bot)
    if v.how == "talent":
        if not talent and not _take_over(bot, st):
            _due(bot, st, "talent")
    elif talent:
        v.how, v.due = "talent", ""           # (the talent protects now: the beast is free again)
    else:
        _read_beast(bot, st, me)


def _take_over(bot: Bot, st: ZoneState) -> bool:
    """A Fierce beast on already, with power enough and lasting to a door, when a beast may protect at
    all: it protects from here on."""
    rows = _rows(bot)
    active = _on(rows)
    if (active is None or active.get("kind") != "fierce"
            or not zonefarm.lasts(active, clock_for(bot), zonefarm.EXPIRY_LEAVE + _walk_seconds(bot, st))
            or zonefarm.zone_beast(bot, rows)[0] is None):
        return False
    if not active.get("free"):
        power = _power(bot, st, 0.0)
        if power is None or power <= _line_here(bot, st):
            return False
    _go_in(bot, st, active)
    return True


def _read_beast(bot: Bot, st: ZoneState, me: dict[str, Any]) -> None:
    v = st.poison
    now = bot.clock.time()
    if not v.free:
        power = zonefarm.fresh_power(bot, me)
        bot.ask_sheet()                       # (its answer is read at the next look)
        if power is not None:
            v.power, v.power_at = power, now
            if power <= _line_here(bot, st):
                _due(bot, st, "power")
        elif now - max(v.power_at, getattr(bot, "resumed_at", 0.0)) > zonefarm.STALE:
            _due(bot, st, "unread")
    rows = _rows(bot)
    on = next((r for r in rows if v.beast is not None and r.get("active") and r.get("id") == v.beast[0]), None)
    if on is None:
        _due(bot, st, "beast")
    elif not zonefarm.lasts(on, clock_for(bot), zonefarm.EXPIRY_LEAVE + _walk_seconds(bot, st)):
        _due(bot, st, "expiring")


def _surprise(bot: Bot, st: ZoneState) -> None:
    """A big hit nobody cast: the beast looked at at once, and gone, we leave. Still on, the hit came
    from something else: a fusion beast never fails."""
    v = st.poison
    v.alarm = -math.inf
    if v.beast is None or not zonefarm.riding_it(_rows(bot), v.beast[0]):
        _due(bot, st, "beast")


def _due(bot: Bot, st: ZoneState, why: str) -> None:
    v = st.poison
    if v.due in URGENT or (v.due and why not in URGENT):
        return
    v.due, v.due_at = why, bot.clock.time()
    beast = v.beast[1] if v.beast else ""
    bot.log(_(zonefarm.DUE_LINES[why], n=int(v.power or 0), zone=PLACE.name,
              what=PLACE.talent if v.how == "talent" else beast, beast=beast))


def due_now(bot: Bot) -> bool:
    """Inside with a reason to leave; low power alone lets a fight under way end first, while the
    power still covers the way out."""
    st = _state(bot)
    if st is None:
        return False
    v = st.poison
    if v.farm is None or v.state != IN or not v.due:
        return False
    if v.due != "power" or not getattr(bot, "in_fight", False):
        return True
    return ((v.power or 0.0) <= max(hazards.FIGHT_FLOOR, _walk_power(bot, st))
            or bot.clock.time() - v.due_at >= hazards.FINISH_FIGHT)


def walk_due(bot: Bot) -> bool:
    """A walk on the map that must break off to leave it (not one that already heads out of it)."""
    return not getattr(bot, "walk_leaves", False) and due_now(bot)


def died(bot: Bot) -> bool:
    """We died on it without the talent: never back on it."""
    return _state(bot) is not None and _here(bot) is not None and not immune(bot)


# ------------------------------------------------------------------ out of it

def clearing(bot: object) -> bool:
    """Walking out of a poisoned map: a monster in the way is fought, only that one."""
    st = _state(bot)
    # (the swamp's zone kind is "poison" too: on a poisoned map only)
    return st is not None and st.leaving == dangerzones.POISON and _here(bot) is not None


def require_out(bot: Bot, why: str = "end") -> None:
    """Off the map when we stand on it without the talent (a farm's end, a `wait`, a teleport into
    it...): on a beast that protects, walked to a safe door; with none, the hearthstone first (leave).
    A character left to the player is never walked: the stop that says so."""
    st = _state(bot)
    if st is not None and st.handed_over:
        raise hazards.hand_over(bot, st.handed_zone)      # (as hazards.require_out: nothing goes on)
    if exposed(bot):
        leave(bot, why)


def out_after_run(bot: Bot) -> None:
    """The run is over (guarded, or its After farming list done): off the map if we still stand on it
    without the talent - its stop rules must not stop the way out. (A keyboard tool moves nothing.)"""
    if exposed(bot) and not stays_put(bot):
        bot.watches = []
        leave(bot, "stop")


def leave(bot: Bot, why: str) -> bool:
    """Out of the poisoned map we stand on without the talent. Nothing protecting us ("beast",
    "talent", "unprotected", or no beast on): the hearthstone first. Else the walk, beast on and
    without fighting back, to the nearest safe door, the hearthstone when the power won't last or the
    walk fails. A reason of those found on a visit and not acted on yet (a wait, a farm's end in the
    same look) takes over why. True once out; a character that can't get out is the player's
    (Stopped)."""
    st = _state(bot)
    if st is None or st.leaving or not exposed(bot):
        return True
    if st.handed_over:
        return False
    v = st.poison
    if v.state in (IN, LEAVING) and v.due in URGENT:
        why = v.due             # (the protection found gone: the stone first)
    active = _on(_rows(bot))
    urgent = active is None or (why in URGENT and why != "talent")     # (a beast on protects: any beast)
    v.riding = None if active is None else (str(active["name"]), bot.clock.time())
    v.bare = active is None
    if urgent and v.talent_unread:        # (it may well be on: said, not taken for off in silence)
        zonefarm.say_once(bot, st, ("unread", PLACE.name), _unread_line())
    _say_leaving(bot, st, urgent)
    if v.state == IN:
        v.state = LEAVING
    st.leaving, st.through = dangerzones.POISON, False
    target = getattr(bot, "walk_target", None)     # (a walk under way keeps its goal: beasts.keep_riding)
    try:
        out = _get_out(bot, st, urgent, wilds_first=why == "short")
    except Stopped:
        stopped(bot)           # (the player's Stop: nothing more moves)
        raise
    finally:
        st.leaving = None
        if v.state == LEAVING:
            v.state = IN                          # (_left ends the visit below, once out)
        bot.walk_target = target
        bot.stuck_in_a_row = 0
    if not out:
        _hand_over(bot)
    key = ("out", PLACE.name)
    bot.log(_("out of {zone}", zone=PLACE.name), speak=key not in st.said)
    st.said.add(key)
    _left(bot, st, why, walked=True)
    return True


def _say_leaving(bot: Bot, st: ZoneState, urgent: bool) -> None:
    now = bot.clock.time()
    if urgent:
        speak = now - st.said_leaving >= hazards.SAY_AGAIN
        if speak:
            st.said_leaving = now
    else:
        key = ("leaving", PLACE.name)
        speak = key not in st.said
        st.said.add(key)
    bot.log(_("in {zone} - leaving it", zone=PLACE.name), speak=speak)


def _stone(bot: Bot, v: PoisonVisit) -> bool:
    """The hearthstone off the poison, with the stones box ticked; else it is kept, and that is said."""
    if not travel.stones_allowed(bot.p):
        hazards.say_stone_kept(bot, PLACE.name)
        return False
    v.stone_at = bot.clock.time()
    # stone: box - the stones box (travel.stones_allowed), asked just above
    return bot.go_home(tries=1)


def _get_out(bot: Bot, st: ZoneState, urgent: bool, *, wilds_first: bool) -> bool:
    st.stone_kept = False
    # the stone first: nothing protects us, or the power or the beast won't last to a door
    if bot.has_hearthstone() and (urgent or _wont_last(bot, st)) and _stone(bot, st.poison):
        return True
    if _walk_out(bot, st, wilds_first=wilds_first):
        return True
    if bot.has_hearthstone():
        if travel.stones_allowed(bot.p):
            bot.log(_("couldn't get out of {zone}: using the hearthstone", zone=PLACE.name), speak=True)
            # stone: box - the stones box (travel.stones_allowed), asked just above
            return bot.go_home(tries=1)
        hazards.say_stone_kept(bot, PLACE.name)
    return False


def _wont_last(bot: Bot, st: ZoneState) -> bool:
    """A beast that expires, or the fusion power of one that costs it, won't take us to a door."""
    on = _on(_rows(bot))
    if on is not None and not zonefarm.lasts(on, clock_for(bot), _walk_seconds(bot, st)):
        return True
    if st.poison.free:
        return False
    power = _power(bot, st, 0.0)
    return power is not None and power < _walk_power(bot, st) - SPARE


def _doors_from(bot: Bot, st: ZoneState, *, wilds_first: bool) -> list[Leg]:
    """The safe doors, the nearest walk first - or, for a farm's trip, Fertile Wilds first while the
    fusion power takes us that far."""
    v = st.poison
    here = hazards.cell_of(bot.me())
    m = atlas.model(PLACE.map)
    steps = {d["dest"]: _step(m, _field(st, ("to", d["dest"]), [(int(d["stand"][0]), int(d["stand"][1]))]), here)
             for d in _doors_out()}
    wilds = PLACE.doors_out[0]
    on = _on(_rows(bot))
    lasting = on is None or zonefarm.lasts(on, clock_for(bot), steps.get(wilds, math.inf) * STEP_SECONDS)
    first = (wilds_first and lasting
             and (v.free or (v.power or 0.0) >= steps.get(wilds, math.inf) * STEP_POWER + SPARE))
    return sorted(_doors_out(), key=lambda d: (not (first and d["dest"] == wilds), steps[d["dest"]]))


def _walk_out(bot: Bot, st: ZoneState, *, wilds_first: bool) -> bool:
    """On a beast when any will go on, to the nearest safe door (then the other)."""
    for attempt in range(OUT_TRIES):
        if _here(bot) is None:
            return True
        if hazards.held_by_window(bot):
            return False          # (a window the player keeps open has the keys: the stone, at once)
        if _on(_rows(bot)) is None:
            beasts.ride_any(bot)              # (on foot is the worst way across it)
        doors = _doors_from(bot, st, wilds_first=wilds_first)
        if not doors:
            return False
        bot.stuck_in_a_row = 0
        try:
            bot.cross_exit(doors[min(attempt // 2, len(doors) - 1)])
        except NoWay:
            continue
        if _here(bot) is None:
            return True
    return False


def _hand_over(bot: Bot) -> NoReturn:
    raise hazards.hand_over(bot, PLACE.name)      # (the player's from now on, as from a zone)


# ------------------------------------------------------------------ a walk that counts on the beast

class KeysHeld(NoWay):
    """A window the player keeps open took the walking keys on the way out: the stone instead."""


def _counts_on_beast(bot: Bot, st: ZoneState) -> bool:
    """The walk under way is one the fusion beast protects (or must, as soon as one will go on): out
    of the map, across it, or a farm's walk off it (a town, a walk-off from a boss). A farm's patrol
    walk isn't: the watch reads the beast there and walks out (walk_due)."""
    if st.leaving is not None:
        return st.leaving == dangerzones.POISON
    v = st.poison
    return bool(getattr(bot, "crossing_poison", False)) or (
        v.farm is not None and v.state == IN and v.how == "beast"
        and bool(getattr(bot, "walk_leaves", False) or getattr(bot, "traveling", False)))


def _stone_due(bot: Bot, v: PoisonVisit) -> bool:
    return (travel.stones_allowed(bot.p) and bot.clock.time() - v.stone_at >= STONE_AGAIN
            and bot.has_hearthstone())


def _can_ride(bot: Bot, rows: list[dict[str, Any]]) -> bool:
    """beasts.ride_any would press now: no fight just before, no attack, and a beast to put on."""
    clock = clock_for(bot)
    if (clock.time() - getattr(bot, "last_combat", 0.0) < beasts.AFTER_FIGHT
            or beasts.attacked_since(bot) < beasts.QUIET):
        return False
    power = zonefarm.fresh_power(bot)
    if power is not None and power < FUSE_LEAST:
        rows = [r for r in rows if r.get("free")]
    return any(beasts.choose(rows, what, bot.beasts_refused, clock) for what in (beasts.TRAVEL, beasts.FIGHT))


def _walking_assistant(bot: Bot, st: ZoneState) -> bool:
    """The walking assistant's walk under way, not one out of a zone or the map: a beast goes back on
    as soon as one can, never the hearthstone (it is the player's own walk)."""
    return st.leaving is None and bool(getattr(bot, "walk_only", False))


def walk_check(bot: Bot) -> str:
    """Asked as a walk goes (WalkingMixin._walk_broken): "held" when a window the player keeps open
    took the walking keys on the way out and the hearthstone goes past it; "bare" when a walk that
    counts on a fusion beast finds none on and something can be done (the stone, a beast that will
    go on) or it has just gone - or the walking assistant's walk has none on and one will go on;
    else ""."""
    st = _state(bot)
    if st is None:
        return ""
    counted = _counts_on_beast(bot, st)
    if not counted and not _walking_assistant(bot, st):
        return ""
    v = st.poison
    now = bot.clock.time()
    if now < v.look_at:
        return ""
    v.look_at = now + LOOK_EVERY
    if _here(bot) is None or immune(bot):
        return ""
    if st.leaving is not None and hazards.held_by_window(bot):
        return "held"
    rows = beasts.owned(bot)              # (an unreadable list: looked at again in a moment)
    active = _on(rows)
    if not counted:
        return "bare" if active is None and _can_ride(bot, rows) else ""
    if active is not None:
        v.riding, v.bare = (str(active["name"]), now), False
    elif rows and (v.riding is not None or _stone_due(bot, v) or _can_ride(bot, rows)):
        return "bare"
    return ""


def walk_stopped(bot: Bot, why: str) -> None:
    """A walk walk_check broke off: "held" ends it (_walk_out takes the stone), "bare" sees to a beast
    and it is planned again from wherever we are."""
    if why == "held":
        raise KeysHeld(why)
    beast_gone(bot)


def _ride_again(bot: Bot) -> None:
    """A beast back on, when one will go."""
    bot.ask_sheet(force=True)         # (run out of power, a press is refused slowly: not tried then)
    if _can_ride(bot, beasts.owned(bot)):
        beasts.ride_any(bot)


def beast_gone(bot: Bot) -> None:
    """A walk that counted on a fusion beast finds none on: said, then the hearthstone first, else a
    beast back on when one will go (asked again at a later look if it won't yet). The walking
    assistant's walk on the map: only a beast back on."""
    st = _state(bot)
    if st is None:
        return
    if not _counts_on_beast(bot, st):
        _ride_again(bot)
        return
    v = st.poison
    now = bot.clock.time()
    if v.riding is not None and now - v.riding[1] <= SEEN_FOR:
        bot.log(_(zonefarm.DUE_LINES["beast"], beast=v.riding[0], zone=PLACE.name), speak=True)
        if v.state == IN:
            v.due, v.due_at = "beast", now     # (a farm's walk off it: the visit ends as for a lost beast)
    v.riding, v.bare = None, True
    if not travel.stones_allowed(bot.p) and bot.has_hearthstone():
        hazards.say_stone_kept(bot, PLACE.name)
    if _stone_due(bot, v):
        was, st.leaving = st.leaving, dangerzones.POISON    # (as on the way out: past a kept window)
        try:
            if _stone(bot, v):
                v.homed += 1
                return
        finally:
            st.leaving = was
    _ride_again(bot)


def on_foot(bot: Bot) -> None:
    """A trip sets off on the poisoned map on foot: no minutes of a beast to give a message."""
    st = _state(bot)
    if st is not None:
        st.poison.bare = True


def walks_homed(bot: object) -> int:
    """How many walks the hearthstone has ended (beast_gone): a door walk it ended crossed no door."""
    st = _state(bot)
    return 0 if st is None else st.poison.homed


def get_out_now(bot: Bot, snap: dict[str, Any]) -> bool:
    """A run guarding before it ends: off a poisoned map first, whether it then ends there or goes on.
    True when it walked (the guard looks again)."""
    st = _state(bot)
    if (st is None or st.leaving or st.handed_over or dangerzones.poisoned(snap_map(snap)) is None
            or immune(bot) or stays_put(bot)):
        return False
    leave(bot, "stop")
    return True


def out_at_start(bot: Bot, *, walk: bool) -> None:
    """A run that starts on a poisoned map (walk: the walking assistant's, the player's own walk)
    walks out when nothing protects it, or its fusion power won't last (on a beast with power it goes
    on - a farm of the map checks it again)."""
    st = _state(bot)
    if st is None or walk or not exposed(bot):
        return
    active = _on(_rows(bot))
    if active is not None:
        if active.get("free"):
            return
        power = _power(bot, st, 0.0) if bot.agent_sheet else None
        if power is None or power > _line_here(bot, st):
            return
    for _try in range(3):
        try:
            require_out(bot, "unprotected" if active is None else "power")
            return
        except Respawned:
            hazards.reset(bot)


def out_for_the_end(bot: Bot, how: str) -> bool:
    """The end of a run (how: its end place's kind) on a poisoned map without the talent: off it
    first - with the hearthstone when the end uses it - before getting off the beast. True when the
    hearthstone was used (its end is reached)."""
    st = _state(bot)
    if st is None or not exposed(bot):
        return False
    bot.log(_("leaving {map} before getting off the fusion beast", map=atlas.name(PLACE.map)), speak=True)
    # stone: end-box - the end "Home, with the hearthstone", or the box "To end on a map without monsters,
    # go home with the hearthstone first": the player's own choice of an end, not the stones box
    if (how == "hearthstone" or (how == "safe" and bot.p.get("end_with_hearthstone", False))) \
            and bot.has_hearthstone() and bot.go_home(tries=1):
        return True
    leave(bot, "end")
    return False


# ------------------------------------------------------------------ trips, doors

def gate(bot: Bot, legs: list[Leg], dst: int, cell: tuple[float, float] | None) -> str:
    """A trip about to take its next leg, on a poisoned map or stepping into one without the talent. A
    farm of it waits at the door ("stop": farm_round takes it in), following and `come` don't go in
    ("stop"), a crossing or a Walk to with too little fusion power waits for it there, a farm's trip
    off the map with too little walks out first. "replan": we moved; "": take the leg."""
    st = _state(bot)
    if st is None or not legs:
        return ""
    leg = legs[0]
    here = int(leg.get("map") or 0) or bot.map_id()
    if dangerzones.poisoned(here) is not None:
        return "replan" if _out_first(bot, st, leg) else ""
    if leg.get("do") != "exit" or dangerzones.poisoned(leg.get("dest")) is None:
        return ""
    if getattr(bot, "home_errand", False):      # (a message's home: the talent read at the door itself,
        _walk_to_door(bot, leg)                 # not before the walk to it)
        if bot.map_id() != here:
            return "replan"
    if immune(bot, fresh=True):
        return ""       # (read anew: a door in opens on the talent)
    into = int(leg["dest"])
    v = st.poison
    if dst == into and (getattr(bot, "following", None) or getattr(bot, "coming", False)
                        or getattr(bot, "home_errand", False)):
        _walk_to_door(bot, leg)
        bot.sleep(WAIT_LOOK)
        return "stop"
    if v.farm == into == dst:
        if v.how == "talent":             # it went off on the way: a beast takes us in, or a refusal
            v.how, v.state = "beast", OUT
        v.door = dict(leg)
        _walk_to_door(bot, leg)
        return "stop"
    if dst != into or getattr(bot, "walk_only", False):
        waited = _wait_to_cross(bot, st, legs, dst, cell)
        return waited or (_mount_at_door(bot, leg) if dst == into else "")
    return ""


def _mount_at_door(bot: Bot, door: Leg) -> str:
    """The walking assistant's walk ending on a poisoned map: nothing puts a beast on in there, so one
    goes on at the door - waited for a while off the poison (a hit just taken, a cooldown). With none
    that goes on it walks in all the same, as ever, and says so."""
    rows = _rows(bot)
    if _on(rows) is not None or not rows:
        return ""
    _walk_to_door(bot, door)
    if bot.map_id() != int(door["map"]):
        return "replan"
    start = bot.clock.time()
    while not beasts.ride_any(bot):
        if bot.map_id() != int(door["map"]):
            return "replan"               # (stepped or pushed through meanwhile: planned from there)
        if bot.clock.time() >= max(start, getattr(bot, "resumed_at", 0.0)) + MOUNT_WAIT:    # (no pause)
            bot.log(_("going into {zone} on foot: no fusion beast would go on", zone=PLACE.name), speak=True)
            break
        bot.look_after()
        bot.sleep(WAIT_LOOK)
    return "" if bot.map_id() == int(door["map"]) else "replan"


def _out_first(bot: Bot, st: ZoneState, leg: Leg) -> bool:
    """A farm's trip off the map (a town, a door on it): walks out by the nearest safe door first when
    the fusion power won't take it as far as the leg goes."""
    v = st.poison
    target = leg.get("stand") or leg.get("cell")
    if (v.farm is None or v.how != "beast" or v.free or leg.get("do") in ("item", "skill") or not target
            or not exposed(bot)):
        return False
    power = _power(bot, st, zonefarm.READ_EVERY)
    if power is None:
        return False
    m = atlas.model(PLACE.map)
    goal = (int(target[0]), int(target[1]))
    steps = _step(m, _field(st, ("leg", goal), [goal]), hazards.cell_of(bot.me()))
    if steps == math.inf or power >= steps * STEP_POWER + SPARE:
        return False
    leave(bot, "short")          # out first, by Fertile Wilds while the power takes us there
    return True


def _crossing_need(bot: Bot, st: ZoneState, legs: list[Leg], dst: int, cell: tuple[float, float] | None) -> float:
    """The fusion power the way across takes (0: none - a free beast, or none to ride)."""
    rows = _rows(bot)
    riding = _on(rows)
    if riding is None:
        clock = clock_for(bot)
        best = (beasts.choose(rows, beasts.TRAVEL, bot.beasts_refused, clock)
                or beasts.choose(rows, beasts.FIGHT, bot.beasts_refused, clock))
        if best is None or best.get("free"):
            return 0.0            # (none to ride: the crossing says why it can't go)
    elif riding.get("free"):
        return 0.0
    into, here = int(legs[0]["dest"]), int(legs[0]["map"])
    arrive = _arrival(into, here)
    if arrive is None:
        return 0.0
    target: Any = None
    if len(legs) > 1 and int(legs[1].get("map") or 0) == into and legs[1].get("stand"):
        target = legs[1]["stand"]
    elif dst == into and cell is not None:
        target = cell
    steps = math.inf
    if target is not None:
        steps = _step(atlas.model(into), _field(st, ("from", here), [arrive]), (int(target[0]), int(target[1])))
    if steps == math.inf:
        steps = steps_out(st, arrive)
    return min(FULL - SPARE, max(float(beasts.MIN_POWER), math.ceil(steps * STEP_POWER + SPARE)))


def _wait_to_cross(bot: Bot, st: ZoneState, legs: list[Leg], dst: int, cell: tuple[float, float] | None) -> str:
    """Too little fusion power for the way across: wait at the door, off the beast, until there is."""
    if not bot.agent_sheet:
        return ""
    here = int(legs[0]["map"])
    need = _crossing_need(bot, st, legs, dst, cell)
    if need <= 0:
        return ""
    power = _power(bot, st, 0.0)
    if power is None or power >= need:
        return ""
    v = st.poison
    v.waiting = True
    try:
        _walk_to_door(bot, legs[0])
        if bot.map_id() != here:
            return "replan"
        bot.log(_("not enough fusion power ({n}) to cross {map} - waiting at the entrance", n=int(power),
                  map=atlas.name(int(legs[0]["dest"]))), speak=True)
        while True:
            bot.look_after()
            if bot.attackers():
                bot.fight_back()
            if bot.map_id() != here:
                return "replan"
            active = _on(_rows(bot))
            if active is not None and not active.get("free"):
                _take_off(bot, st)
            power = _power(bot, st, zonefarm.READ_EVERY)
            if power is None or power >= need:
                return ""
            bot.sleep(WAIT_LOOK)
    finally:
        v.waiting = False


@contextlib.contextmanager
def planned(bot: object, leg: Leg) -> Generator[None]:
    """A door the trip planned, while it crosses it (cross_exit: not stopped at a poisoned map's
    door). That door only: getting unstuck on the way there takes no other one into the poison."""
    st = _state(bot)
    if st is None:
        yield
        return
    was, st.poison.planned = st.poison.planned, (leg.get("map"), leg.get("dest"))
    try:
        yield
    finally:
        st.poison.planned = was


def barred(bot: Bot, leg: Leg) -> bool:
    """An unplanned step through a door into a poisoned map (getting unstuck, following, walking off
    from a boss) with nothing protecting us there: not taken."""
    st = _state(bot)
    dest = leg.get("dest")
    if (st is None or st.poison.planned == (leg.get("map"), dest) or dangerzones.poisoned(dest) is None
            or leg.get("map") == dest or immune(bot)):
        return False
    return _on(_rows(bot)) is None


def barred_exit(bot: Bot, here: int, dest: int) -> bool:
    """A way out of here to dest that getting unstuck never takes: from a poisoned map, a door whose
    only way on leads back into it (the water cave); into one without the talent, a beast on or not."""
    info = dangerzones.poisoned(here)
    if info is None and dangerzones.poisoned(dest) is None:
        return False
    if _state(bot) is None or immune(bot):
        return False
    return info is None or dest not in info.doors_out


def push_leads_in(bot: Bot, mid: int, me: dict[str, Any], way: str) -> bool:
    """Getting unstuck: a push that way would take a door barred_exit keeps it from."""
    x, y = float(me.get("x", 0)), float(me.get("y", 0))
    for e in atlas.maps().get(mid, {}).get("exits", []):
        if e.get("dest") is None or not e.get("rect") or atlas.edge_direction(mid, e["rect"]) != way:
            continue
        x1, y1, x2, y2 = e["rect"]
        if max(x1 - x, x - x2, y1 - y, y - y2) <= PUSH_REACH and barred_exit(bot, mid, e["dest"]):
            return True
    return False


def no_spells(bot: Bot, mid: int) -> bool:
    """No teleport skill from a poisoned map without the talent (it casts off the beast, standing)."""
    return stays_out(bot, mid)


def boss_door(bot: Bot, here: int, dest: int) -> bool:
    """A door a walk-off from a boss may take: without the talent, never into a poisoned map, and out
    of one only to Fertile Wilds."""
    info = dangerzones.poisoned(here)
    if info is None:
        return not stays_out(bot, dest)
    return dest == info.doors_out[0] or _state(bot) is None or immune(bot)


# ------------------------------------------------------------------ following, come, the survey

def _who(name: str) -> str:
    return name.strip().lower()


def follow_round(bot: Bot, mid: int, name: str) -> bool:
    """Following or a `come` for name, on a poisoned map without the talent (a teleport or a summons
    landed there): out - on a beast to a safe door and wait there, with none the stone first - and no
    Shift+P straight back to them. True when it walked."""
    if not stays_out(bot, mid):
        return False
    require_out(bot)
    st = _state(bot)
    if st is not None:
        st.poison.leader_inside[_who(name)] = bot.clock.time()
    return True


def _doors_in() -> frozenset[tuple[str, int, int]]:
    """Every door into a poisoned map, as a trip's plan names them (to be left out)."""
    return frozenset(("exit", mid, i) for mid, info in atlas.maps().items()
                     for i, e in enumerate(info.get("exits", [])) if dangerzones.poisoned(e.get("dest")))


def shut_doors(bot: object) -> frozenset[tuple[str, int, int]]:
    """The doors the trip under way leaves out of its plans (travel)."""
    st = _state(bot)
    return frozenset() if st is None else st.poison.shut


@contextlib.contextmanager
def _keeping_out(bot: Bot) -> Generator[None]:
    """A trip that never takes a door into a poisoned map (the way to wait in front of it)."""
    st = _state(bot)
    if st is None:
        yield
        return
    was, st.poison.shut = st.poison.shut, _doors_in()
    try:
        yield
    finally:
        st.poison.shut = was


def _front_door(bot: Bot, here: int) -> Leg | None:
    """Of the poisoned map's safe doors, the one reached first without going through it (from Marion
    Sea, the sailing port's: never across the map to wait at its far side)."""
    me = bot.me()
    best: tuple[float, Leg] | None = None
    for mid in PLACE.doors_out:
        door = _door_to(mid, PLACE.map)
        if door is None:
            continue
        legs, cost = travel.plan_for_profile(bot.p, here, (me.get("x", 0), me.get("y", 0)), mid, _spot(door),
                                             avoid=_doors_in(), with_cost=True)
        if legs is not None and cost is not None and (best is None or cost < best[0]):
            best = (cost, door)
    return None if best is None else best[1]


def home_at_the_door(bot: Bot) -> None:
    """A message's `home` to a spot on a poisoned map, without its talent: never into it, as `come`.
    Out first if we are on it, then up to a door reached without going through it, and the player who
    asked is told why."""
    require_out(bot)
    here = bot.map_id()
    door = _door_to(here, PLACE.map) or _front_door(bot, here)
    short = ""                  # the walk up to the door gave up: said too
    if door is not None:        # (from the water cave: its own way out, waited at inside)
        if bot.map_id() != int(door["map"]):
            with _keeping_out(bot):
                short = bot.travel(int(door["map"]), _spot(door)) or ""
        if bot.map_id() == int(door["map"]):    # (the walk up to the door says where we are, not the trip's)
            stuck = _walk_to_door(bot, door) == "stuck"
            short = bot.short_walk_line(int(door["map"]), _spot(door)) if stuck else ""
    st = _state(bot)
    if st is not None and st.poison.talent_unread:       # (it may well protect us: said so)
        line = _unread_line()
    else:
        line = _("stopped outside {zone}: Poison Immunity isn't activated", zone=PLACE.name)
    bot.log(line, speak=True)
    tell: Callable[[str], None] | None = getattr(bot, "tell", None)
    if tell:
        tell(line)
    if short:
        bot.walk_gave_up(short)     # (the run's end says it, and tells the player)


def wait_before(bot: Bot, name: str) -> None:
    """The followed (or coming) player is on a poisoned map: walk up to its door and wait there."""
    st = _state(bot)
    if st is None:
        return
    st.poison.leader_inside[_who(name)] = bot.clock.time()
    if st.beside != PLACE.name:
        st.beside = PLACE.name
        now = bot.clock.time()
        speak = now - st.beside_said.get(PLACE.name, -math.inf) >= hazards.SAY_AGAIN
        if speak:
            st.beside_said[PLACE.name] = now
        bot.log(_("{name} is in {zone}: waiting at its edge", name=name, zone=PLACE.name), speak=speak)
    here = bot.map_id()
    door = _door_to(here, PLACE.map)
    if door is None and here != PLACE.map:
        door = _front_door(bot, here)
        if door is not None:
            with _keeping_out(bot):
                bot.travel(door["map"], _spot(door))
    if door is not None and bot.map_id() == door["map"]:
        _walk_to_door(bot, door)
    bot.sleep(WAIT_LOOK)


def seen_elsewhere(bot: object, name: str) -> None:
    """The followed player is in view, or known elsewhere: Shift+P to them as ever."""
    st = _state(bot)
    if st is not None:
        st.poison.leader_inside.pop(_who(name), None)


def leader_inside(bot: object, name: str) -> bool:
    """name was seen in a poisoned map lately: no Shift+P to them for a while. (It only reaches the
    same map, so after a while it is tried again: they may have left by another way.)"""
    st = _state(bot)
    seen = None if st is None else st.poison.leader_inside.get(_who(name))
    return seen is not None and clock_for(bot).time() - seen < LEADER_INSIDE_FOR


def come_answer() -> str:
    return _("I can't come any closer: you are in {zone}.", zone=PLACE.name)


def survey_start(bot: Bot) -> None:
    """A run begins: a `survey here` before it goes anywhere of its own means the poisoned map it began
    on, even once walked off it."""
    st = _state(bot)
    if st is not None:
        st.poison.survey_left_out = stays_out(bot, bot.map_id())


def left_the_start(bot: Bot) -> None:
    """A script command that moves the character: `survey here` means where it stands again."""
    st = _state(bot)
    if st is not None:
        st.poison.survey_left_out = False


def survey_here_skips(bot: Bot) -> bool:
    """`survey here`: left out (and said) on a poisoned map, or when the run began on one."""
    st = _state(bot)
    if st is not None and st.poison.survey_left_out:
        st.poison.survey_left_out = False
        _say_survey_skipped(bot, PLACE.map)
        return True
    return survey_skips(bot, bot.map_id())


def survey_skips(bot: Bot, mid: int) -> bool:
    """The survey leaves a poisoned map out without the talent."""
    if not stays_out(bot, mid):
        return False
    _say_survey_skipped(bot, mid)
    return True


def _say_survey_skipped(bot: Bot, mid: int) -> None:
    bot.log(_("skipping {map}: {why}", map=atlas.label(mid),
              why=_("its ground poisons everywhere - only with Poison Immunity")), speak=True)


# ------------------------------------------------------------------ Stop, Pause

def _on_it_now(bot: Bot, st: ZoneState) -> tuple[dict[str, Any] | None, int | None] | None:
    """On a poisoned map without the talent: (the beast on, minutes of it left). One reading, no
    waiting (a Stop, a pause)."""
    try:
        where = bot._where()                    # pyright: ignore[reportPrivateUsage]
        if where is None or dangerzones.poisoned(where[0]) is None or zonefarm.talent_active(bot, PLACE):
            return None
        active = _on(beasts.owned(bot))
        minutes = None
        if active is not None and not active.get("free"):
            me = bot.a.json("mem self")
            power = zonefarm.fresh_power(bot, me) if jsonio.is_object(me) else None
            power = st.poison.power if power is None else power
            minutes = None if power is None else int(power // 3)
    except (AgentError, OSError, ValueError, KeyError):
        return None                             # the game can't be read: nothing more to say
    return active, minutes


def stopped(bot: Bot) -> None:
    """The player pressed Stop on a poisoned map without the talent: nothing moves, say once how long
    the beast lasts."""
    st = _state(bot)
    if st is None or st.poison.told_stopped or not bot.stop_event.is_set():
        return
    got = _on_it_now(bot, st)
    if got is None:
        return
    st.poison.told_stopped = True
    active, minutes = got
    name = atlas.name(PLACE.map)
    if active is None:
        line = _("stopped in {map} with nothing protecting us - get out now", map=name)
    elif minutes is None:
        line = _("stopped in {map}: leave the poison yourself", map=name)
    else:
        line = _("stopped in {map}: the fusion beast comes off in about {n} minutes - leave the poison yourself",
                 map=name, n=minutes)
    bot.log(line, speak=True)


def paused(bot: Bot) -> None:
    """Paused on a poisoned map without the talent: how long the beast lasts."""
    st = _state(bot)
    if st is None:
        return
    got = _on_it_now(bot, st)
    if got is None:
        return
    active, minutes = got
    name = atlas.name(PLACE.map)
    if active is None:
        bot.log(_("paused in {map} with nothing protecting us - get out now", map=name), speak=True)
    elif minutes is not None:
        bot.log(_("paused in {map}: the fusion beast comes off in about {n} minutes", map=name, n=minutes),
                speak=True)


def pm_note(bot: object) -> str:
    """For a player's pause, stop or come while we farm or cross a poisoned map on a beast: how long
    it lasts, from what was read last (no reading here: the messages have their own thread)."""
    st = _state(bot)
    if st is None or dangerzones.poisoned(getattr(bot, "_snap_map_id", None)) is None:
        return ""
    v = st.poison
    if (v.talent or v.free or v.bare or v.due in URGENT or v.power is None        # (no beast: no minutes)
            or (v.farm is None and not getattr(bot, "crossing_poison", False))):
        return ""
    return _("in {map}: the fusion beast comes off in about {n} minutes", map=atlas.name(PLACE.map),
             n=int(v.power // 3))
