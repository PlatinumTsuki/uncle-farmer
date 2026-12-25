"""The position guard of the danger zones (dangerzones.ZONES).

The map model (atlaslib.MapModel) closes those zones, so the bot plans no step in them; but the
game can still put the character inside one: a run started there, a teleport, a monster's pull, a
step by hand while paused, a respawn on the spot. Then it leaves at once, walking on the model with
that zone open, and says so; with the hearthstone when walking doesn't get it out, only with the stones
box ticked (travel.stones_allowed). A player's Stop moves nothing: the character is theirs again, and is
only told where it stands. Nothing walks into a
zone either: no follow attack through one, no monster in one chased from too far, no teleport and no
walk to a player standing in one.

A big hit no monster cast, close to a zone whose edge isn't known to the cell (one the table grows
by a margin), moves us further off too - a precaution: no hearthstone, never the end of a run.

A character that couldn't be walked out is the player's: the run ends, says so, and never walks it
again; what guards it then only drinks and heals.

A zone the map model could not close (it would cut the map apart) is only said, never walked out of.

A character that farms inside a zone, protected (engine/zonefarm), is not walked out while there is
no reason to leave: the zone is walkable for it, and its walks, targets and patrols go in.

Every function answers a neutral value on a bot without the state (small stand-ins in tests), and
reads nothing more on a map without zones.
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Generator, Iterable
from typing import TYPE_CHECKING, Any

import numpy as np

from .. import atlas, atlaslib, dangerzones, jsonio, stats, travel
from ..i18n import _, label_name
from ..link import AgentError
from . import beasts
from .botparts.base import NoWay, Respawned, Stopped, snap_map

if TYPE_CHECKING:
    from .bot import Bot
    from .zonewalk import Aim

EXIT_TIMEOUT = 40.0       # seconds of walking out of a zone (a pause apart) before the hearthstone, counted
                          # anew after each fight with what stands in the way...
EXIT_MOST = 120.0         # ...and never longer than this
EXIT_TRIES = 3            # exit cells tried...
RETRY_APART = 5           # ...each at least this far from the ones that failed
GIVE_UP_FOR = 60.0        # couldn't get out: not tried again for this long
SAY_AGAIN = 60.0          # "leaving it" is spoken at most this often
NEAR = 2                  # a big unexplained hit this close to a zone with a margin...
CLEAR = 4                 # ...moves us at least this far from it
SURPRISE = 0.30           # such a hit: this share of max HP gone...
SURPRISE_WITHIN = 4.0     # ...in one reading or in several within this many seconds
ALARM_FOR = 5.0           # how long it counts
PROTECTION_FAIL = 0.20    # farming inside: this share gone without a monster's cast has the protection looked at at once
SPOT_SEARCH = 60          # cells searched for the open ground beside someone standing in a zone
FIGHT_FLOOR = 4.0         # low fusion power: a fight under way is finished first while there is more than this...
FINISH_FIGHT = 45.0       # ...and for this long at most

# the visit of a zone by a farm that goes into it (engine/zonefarm), and of a map poisoned all over
# (engine/poisonmap)
OUT, WANT, IN, LEAVING, RECHARGE = "out", "want", "in", "leaving", "recharge"


class PoisonVisit:
    """What one bot knows about a map poisoned all over (dangerzones.POISONED; engine/poisonmap)."""

    def __init__(self) -> None:
        self.farm: int | None = None          # that map, while a farm of it runs
        self.state = OUT                      # OUT, WANT, IN, LEAVING, RECHARGE
        self.how = ""                         # what the farm goes in with: "talent" or "beast"
        self.beast: tuple[int, str] | None = None     # the fusion beast it goes in with (id, name)
        self.free = False                     # ... which costs no fusion power
        self.mounted = False                  # we put it on: taken off again outside
        self.entering = False                 # going through the door with it: nothing else touches it
        self.waiting = False                  # waiting at a door for fusion power, on the way across
        self.take_off = False                 # still to take off, outside
        self.take_off_at = -math.inf
        self.door: dict[str, Any] | None = None       # the leg into it a farm's trip stopped before
        self.planned: tuple[object, object] | None = None    # a planned door being crossed: (map, dest)
        self.shut: frozenset[tuple[str, int, int]] = frozenset()     # doors a trip under way leaves out
        self.loop: list[tuple[int, int]] | None = None    # the farm's ready patrol loop
        self.due = ""                         # inside: why we must leave now
        self.due_at = 0.0
        self.entered_at = 0.0
        self.entry_until = 0.0                # put on and attacked: checked again without the full power
        self.hold_at: float | None = None     # waiting for the quiet since
        self.block_until = -math.inf          # the beast wouldn't go on, or the door didn't open
        self.block_for = 0.0
        self.power: float | None = None       # fusion power, as last read
        self.power_at = -math.inf
        self.power_read_at = -math.inf
        self.read_at = -math.inf              # inside: when to read again
        self.read_done = -math.inf
        self.talent = False                   # the talent as last read (poisonmap.immune)
        self.talent_at = -math.inf            # the last reading that showed it on
        self.talent_read_at = -math.inf
        self.talent_unread = False            # the last reading failed, and none recent holds
        self.alarm = -math.inf                # when a big hit nobody cast was last seen
        self.costs: dict[int, tuple[float, float]] = {}    # door map -> (walk in, line there) in power
        self.fields: dict[object, tuple[object, Any]] = {}    # (model, steps from the cells) by key
        self.leader_inside: dict[str, float] = {}     # following: who was last known on it, and when
        self.survey_left_out = False          # `survey here` begun on it: left out, said already
        self.went_in = False                  # this farm got onto the map
        self.bare = False                     # no beast seen on the way: no minutes to give
        self.said_waiting_at = -math.inf
        self.told_stopped = False
        self.look_at = -math.inf              # a walk under way: when to look again (poisonmap.walk_check)
        self.riding: tuple[str, float] | None = None    # ... the beast it saw on, and when
        self.stone_at = -math.inf             # ... and when the hearthstone was last used on a walk
        self.homed = 0                        # walks the hearthstone ended (poisonmap.beast_gone)

    def holds(self) -> bool:
        """The beast on is not to be swapped nor taken off: we farm it, walk out, or go in with it."""
        return self.entering or self.state == LEAVING or (self.state == IN and self.how == "beast")

    def blocks(self) -> bool:
        """No beast that costs fusion power goes on: its power is being refilled, or kept, for the way in."""
        if self.waiting:
            return True
        return self.farm is not None and self.state in (WANT, RECHARGE)

    def end_visit(self) -> None:
        """Nothing under way any more (a death, a farm over)."""
        self.state = OUT
        self.due, self.entry_until, self.hold_at, self.alarm = "", 0.0, None, -math.inf
        self.mounted = self.entering = self.waiting = self.take_off = self.bare = False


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
        self.stone_kept = False                   # the stones box kept the hearthstone back on the last way out
        self.handed_kept = False                  # ... and that is how it was left there
        self.hp: float | None = None              # the last reading, for the surprise hits
        self.top: float | None = None             # ... and its max (a beast coming off lowers it: no hit)
        self.drops: list[tuple[float, float]] = []   # (when, share of max HP) of the last falls
        self.alarm = -math.inf                    # when a big hit nobody cast was last seen
        self.told_stopped = False
        self.beside: str | None = None            # following: the zone the followed player stands in
        self.beside_said: dict[str, float] = {}   # ... and when each was last said aloud
        # farming inside a zone (engine/zonefarm), while a farm runs on a map with one
        self.farm: int | None = None              # that farm's map
        self.loop: list[tuple[int, int]] | None = None   # its ready patrol loop as drawn, through the zone
        self.state = OUT                          # the visit: OUT, WANT, IN, LEAVING, RECHARGE
        self.mid: int | None = None               # the map of IN and LEAVING...
        self.kind = ""                            # ... its zone's kind
        self.name = ""                            # ... and name
        self.how = ""                             # what protects us inside: "talent" or "beast"
        self.beast: tuple[int, str] | None = None     # the zone beast (id, name)
        self.mounted = False                      # we put it on for the zone: taken off again outside
        self.mounting = False                     # put on and being checked: nothing else touches it
        self.take_off = False                     # still to take off, outside
        self.take_off_at = -math.inf
        self.off_since: float | None = None       # a beast to take off for a refill since (attacks hold it)
        self.due = ""                             # inside: why we must leave now
        self.due_at = 0.0
        self.entered_at = 0.0
        self.entry_until = 0.0                    # put on and attacked: checked again without the full power
        self.reason_at = -math.inf                # a monster to farm last seen in the zone...
        self.prey_at = -math.inf                  # ... and last looked for
        self.prey = False
        self.hold_at: float | None = None         # waiting for the quiet since
        self.untold = False                       # inside: "in {zone}" still to be said
        self.block_until = -math.inf              # the beast wouldn't go on: not tried before
        self.block_for = 0.0
        self.power: float | None = None           # fusion power, as last read
        self.power_at = -math.inf
        self.power_read_at = -math.inf
        self.read_at = -math.inf                  # inside: when to read again
        self.read_done = -math.inf
        self.talent: bool | None = None
        self.talent_at = -math.inf                # the last reading that showed the talent on
        self.talent_read_at = -math.inf
        self.looked = False                       # the first look of this farm is done
        self.adopt_at = -math.inf
        self.said: set[object] = set()            # said aloud once a run
        self.said_waiting_at = -math.inf
        self.errand: float | None = None          # a chest opened from inside: the visit it began in
        # Walk to to a cell in a zone (engine/zonewalk)
        self.aim: Aim | None = None               # that cell, while the trip to it runs
        self.walking = False                      # the visit is Walk to's own: no beast comes off at its end
        self.reached = False                      # ... it has stood in its zone (a message: no longer on the way)
        self.free = False                        # ... on a beast that costs no fusion power (no power line)
        self.walk_ended = ""                      # ... why it ended, when something ended it
        self.poison = PoisonVisit()               # a map poisoned all over (engine/poisonmap)

    def holds_beast(self) -> bool:
        """The fusion beast is not to be swapped or taken off now: we farm a zone it protects us
        from, walk out of one, are about to go into one with it, or the character is the player's."""
        return (self.leaving is not None or self.handed_over or self.mounting or self.state == LEAVING
                or (self.state == IN and self.how == "beast") or self.poison.holds())

    def blocks_beast(self) -> bool:
        """No beast that costs fusion power goes on: its power is being refilled, or kept, for a zone."""
        return self.state in (WANT, RECHARGE) or self.poison.blocks()

    def keeps_beast_on(self, bot: Bot) -> bool:
        """On a map poisoned all over without its talent: the beast on is never swapped nor taken off."""
        return _poison().exposed(bot)

    def end_visit(self) -> None:
        """Nothing under way any more (a death, a farm over)."""
        self.state = OUT
        self.how, self.due, self.entry_until, self.hold_at = "", "", 0.0, None
        self.mounted = self.mounting = self.take_off = self.walking = self.free = False
        self.off_since = None

    def reset(self) -> None:
        """After a death: nothing read before holds (a hand-over stands: the run has ended)."""
        self.hp, self.top, self.drops, self.alarm = None, None, [], -math.inf
        self.gave_up_until, self.told_stopped = -math.inf, False
        self.end_visit()
        self.poison.end_visit()


def _state(bot: object) -> ZoneState | None:
    st = getattr(bot, "zone", None)
    return st if isinstance(st, ZoneState) else None


def state_of(bot: object) -> ZoneState | None:
    """This bot's zone state; None on a bot without one."""
    return _state(bot)


@contextlib.contextmanager
def aside(bot: Bot) -> Generator[None]:
    """A farm held within a trip (a dungeon we were pulled into): the trip's farm keeps its zones'
    and poisoned map's state, and the farm inside sees none of it. What holds for the whole run (what
    was said, a hand-over) stays shared."""
    st = _state(bot)
    if st is None:
        yield
        return
    inner = ZoneState()
    inner.said, inner.told, inner.beside_said = st.said, st.told, st.beside_said
    bot.zone = inner
    try:
        yield
    finally:
        if inner.handed_over:
            st.handed_over, st.handed_zone, st.handed_kept = True, inner.handed_zone, inner.handed_kept
        st.hp, st.top, st.drops = None, None, []      # (HP read before the dungeon is no HP now)
        bot.zone = st


def _cycle():
    from . import zonefarm      # (the farming inside zones, which imports this module)
    return zonefarm


def _poison():
    from . import poisonmap     # (the maps poisoned all over, which imports this module)
    return poisonmap


def leaving(bot: object) -> bool:
    """Walking out of a zone right now: no fighting back, no walk broken off."""
    st = _state(bot)
    return st is not None and st.leaving is not None


def held_by_window(bot: Bot) -> bool:
    """A window the player keeps open has the walking keys, and the hearthstone goes past it: a way
    out takes the stone at once."""
    p: dict[str, Any] = getattr(bot, "p", {})
    return not p.get("close_popups", True) and bool(bot.dialog().get("open")) and stone_past_windows(bot)


def clearing(bot: Bot) -> bool:
    """Walking out of the zone we farm, still protected (a beast on, or the talent): what stands in
    the way is fought, only that. Never unprotected: a fight there only takes time the zone's hits
    use."""
    st = _state(bot)
    if st is None or st.leaving is None or st.state != LEAVING:
        return False
    if _riding(bot) is not None:
        return True
    zone = next((z for z in dangerzones.for_map(st.mid or 0) if z.kind == st.kind), None)
    return zone is not None and zone.talent is not None and _cycle().talent_active(bot, zone) is True


def stone_past_windows(bot: Bot) -> bool:
    """A hearthstone that takes us out past an open window: used by its id (agent 40 on), which a
    window doesn't stop. Never with the stones box unticked (travel.stones_allowed): the bot uses no
    stone of its own then."""
    if not travel.stones_allowed(bot.p):
        return False
    item = (bot.p.get("hearthstone_item") or "Hearthstone").lower()
    return bool(getattr(bot, "agent_act", False)) and any(
        (r.get("name") or "").lower() == item and r.get("count", 0) > 0 for r in bot.bag_rows())


def say_stone_kept(bot: Bot, zone: str) -> None:
    """The hearthstone was the way out of zone, but the stones box is unticked (travel.STONES_BOX): the
    log says so every time, aloud once a run for each zone."""
    st = _state(bot)
    key = ("stone kept", zone)
    speak = True
    if st is not None:
        st.stone_kept = True
        speak = key not in st.said
        st.said.add(key)
    bot.log(_("the hearthstone was not used to leave {zone} because \"{box}\" is unticked", zone=zone,
              box=label_name(_(travel.STONES_BOX))), speak=speak)


def standing_in(bot: Bot) -> bool:
    """Standing in a zone this bot keeps out of, right now (never the zone it farms protected)."""
    if _state(bot) is None:
        return False
    model = _keep_out(bot, bot.map_id())
    if model is None:
        return False
    at = bot.me()
    return model.in_zone(float(at["x"]), float(at["y"])) is not None


def protected(bot: object, mid: int | None) -> bool:
    """We farm the zone of this map with a protection (engine/zonefarm): it is open to us."""
    st = _state(bot)
    return st is not None and mid is not None and st.state in (IN, LEAVING) and st.mid == mid


def due_now(bot: object, st: ZoneState) -> bool:
    """Inside, with a reason to leave; low fusion power alone lets a fight under way end first."""
    if not st.due:
        return False
    if st.due != "power" or not getattr(bot, "in_fight", False):
        return True
    return (st.power or 0.0) <= FIGHT_FLOOR or bot.clock.time() - st.due_at >= FINISH_FIGHT  # type: ignore[attr-defined]


def farming_inside(bot: object) -> bool:
    """A farm is inside a zone, or walking out of one (engine/zonefarm): nothing that would leave the
    character standing there unwatched should start."""
    st = _state(bot)
    return st is not None and st.state in (IN, LEAVING)


def _visit(st: ZoneState) -> tuple[str, float, str, int | None]:
    """(state, since when, why to leave, map) of the visit under way: a zone's, else a poisoned map's."""
    if st.state in (IN, LEAVING):
        return st.state, st.entered_at, st.due, st.mid
    v = st.poison
    return v.state, v.entered_at, v.due, v.farm


def leave_due(bot: object) -> bool:
    """Inside a zone, or farming a poisoned map, with a reason to leave it (a walk out waiting for a
    fight's end included)."""
    st = _state(bot)
    if st is None:
        return False
    state, _since, due, _mid = _visit(st)
    return state in (IN, LEAVING) and bool(due)


@contextlib.contextmanager
def errand(bot: object) -> Generator[None]:
    """A side errand (opening a chest) begun while we farm a zone or a poisoned map: errand_over tells
    when that visit has to end, and the errand stops for the walk out. Nothing to watch outside one."""
    st = _state(bot)
    if st is None or _visit(st)[0] != IN or st.errand is not None:
        yield
        return
    st.errand = _visit(st)[1]
    try:
        yield
    finally:
        st.errand = None


def errand_over(bot: object) -> bool:
    """An errand begun inside a zone stops here: a reason to leave came, or the visit ended (walked
    out, off the map). Never for what a player's message does meanwhile (Bot.run_requests): that job
    has its own aims."""
    st = _state(bot)
    if st is None or st.errand is None or getattr(bot, "doing_request", False):
        return False
    state, since, due, mid = _visit(st)
    return bool(due) or state != IN or since != st.errand or bot.map_id() != mid      # type: ignore[attr-defined]


def open_kinds(bot: object, mid: int | None = None) -> frozenset[str]:
    """The zone kinds walkable for this bot right now: while it walks out of one, or on the map (mid)
    whose zone it farms protected."""
    st = _state(bot)
    if st is None:
        return frozenset()
    if st.leaving and st.through:
        return frozenset((st.leaving,))
    return frozenset((st.kind,)) if st.kind and protected(bot, mid) else frozenset()


def ground(bot: object, mid: int) -> atlaslib.MapModel:
    """The map model to walk on: atlas.model, except with a zone open (open_kinds)."""
    kinds = open_kinds(bot, mid)
    return atlas.open_model(mid, kinds) if kinds else atlas.model(mid)


def _model(mid: int | None) -> atlaslib.MapModel | None:
    """The closed model of a map with danger zones the guard walks out of, else None (nothing to
    read or do there)."""
    if not mid or not dangerzones.for_map(mid):
        return None
    m = atlas.model(mid)
    return m if getattr(m, "has_zones", False) and not getattr(m, "zone_cut", False) else None


def _keep_out(bot: object, mid: int | None) -> atlaslib.MapModel | None:
    """The closed model of a map whose zone we must keep out of, else None (no zone, or we farm it
    protected)."""
    if _state(bot) is None or protected(bot, mid):
        return None
    return _model(mid)


def _cell(at: dict[str, Any]) -> tuple[int, int]:
    """The cell the game puts a position in (it rounds to the nearest, int(v + 0.5))."""
    return int(float(at["x"]) + 0.5), int(float(at["y"]) + 0.5)


def cell_of(at: dict[str, Any]) -> tuple[int, int]:
    """The cell of a position, as the game rounds it."""
    return _cell(at)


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


def zone_distance(m: atlaslib.MapModel, cell: tuple[int, int]) -> float:
    """Steps (a diagonal is one) from the cell to the nearest cell of a zone."""
    return _distance(m, *cell)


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
    ground_ = closed.walk & ~closed.portal & ~closed.directional & ~atlaslib.grown(closed.zone, clear - 1)
    found = np.flatnonzero(ground_.ravel() & (steps >= 0))
    for c in found[np.argsort(steps[found], kind="stable")]:
        cell = (int(c) % closed.W, int(c) // closed.W)
        if (all(max(abs(cell[0] - x), abs(cell[1] - y)) >= RETRY_APART for x, y in tried)
                and _leads_on(closed, *cell)):
            return cell
    return None


def _reason(bot: Bot, st: ZoneState, m: atlaslib.MapModel, mid: int, me: dict[str, Any]) -> tuple[str, int] | None:
    """(zone kind, how far from it to get) when we stand where we must leave: in a zone, or - just
    after a big hit nobody cast - close to one whose edge isn't known to the cell. None for a dead
    character (its death is handled first), and while we farm the zone protected with no reason to
    go."""
    if me.get("hp", 1) <= 0:
        return None
    kind = m.in_zone(float(me["x"]), float(me["y"]))
    if st.state == IN and st.mid == mid:
        return (kind, _margin(mid) + 1) if kind and due_now(bot, st) else None
    if kind:
        return kind, _margin(mid) + 1
    st.gave_up_until = -math.inf           # out of every zone: a way out that failed is forgotten
    if bot.clock.time() - st.alarm <= ALARM_FOR and _margin(mid) and _distance(m, *_cell(me)) <= NEAR:
        return dangerzones.for_map(mid)[0].kind, CLEAR
    return None


def _adopt(bot: Bot, st: ZoneState, m: atlaslib.MapModel, mid: int, me: dict[str, Any]) -> bool:
    """Found in the zone of the farmed map already protected: farmed there instead of walked out
    (never a character left to the player)."""
    if st.handed_over or st.state in (IN, LEAVING) or m.in_zone(float(me["x"]), float(me["y"])) is None:
        return False
    return _cycle().adopt(bot, mid)


def _standing_in(bot: Bot, st: ZoneState, snap: dict[str, Any]) -> bool:
    mid = snap_map(snap)
    m = _model(mid)
    me = snap["self"]
    return m is not None and _reason(bot, st, m, mid, me) is not None and not _adopt(bot, st, m, mid, me)


def must_leave(bot: Bot, snap: dict[str, Any]) -> bool:
    """We stand where we must leave (nothing moves here: a fight or a patrol walk ends for it). Not
    for a while after a way out failed, nor once the character is the player's: then we fight and
    drink where we are."""
    st = _state(bot)
    if st is None or st.leaving or st.handed_over or not _standing_in(bot, st, snap):
        return False
    return bot.clock.time() >= st.gave_up_until


def stuck(bot: Bot, snap: dict[str, Any]) -> bool:
    """We stand in a zone a way out failed from (or on a map poisoned all over, left to the player):
    the player's, or tried again in a moment."""
    st = _state(bot)
    if st is None or st.leaving:
        return False
    if st.handed_over and _poison().exposed(bot):
        return True
    if not _standing_in(bot, st, snap):
        return False
    return st.handed_over or bot.clock.time() < st.gave_up_until


def handed_over(bot: object) -> bool:
    """A zone we couldn't leave ended the run: the character is the player's."""
    st = _state(bot)
    return st is not None and st.handed_over


def in_danger(bot: Bot) -> bool:
    """We stand where we must leave - or must leave the zone we farm - whatever a way out or the run
    did before (one position read; nothing moves). A walk checks this: it never goes on from there."""
    st = _state(bot)
    if st is None or st.leaving:
        return False
    mid = bot.map_id()
    m = _model(mid)
    if m is None:
        return False
    if st.state == IN and st.mid == mid:
        return due_now(bot, st)                   # (outside the zone too: the visit ends first)
    me = bot.me()
    return _reason(bot, st, m, mid, me) is not None and not _adopt(bot, st, m, mid, me)


def inside(bot: Bot) -> bool:
    """in_danger, and a way out may be tried now: not just after one failed, nor once the character
    is the player's."""
    st = _state(bot)
    if st is None or st.handed_over or not in_danger(bot):
        return False
    return bot.clock.time() >= st.gave_up_until


def pulled_in(bot: Bot, me: dict[str, Any]) -> bool:
    """A walk under way found itself in a zone (a monster's pull, an Escape fired while shooting), or
    must leave the one it farms: it breaks off, and walk_to sorts it out before it goes on."""
    st = _state(bot)
    if st is None or st.leaving or st.handed_over or bot.clock.time() < st.gave_up_until:
        return False
    target = getattr(bot, "walk_target", None)
    mid = target[0] if target else bot.map_id()
    m = _model(mid)
    if m is None or me.get("hp", 1) <= 0:
        return False
    if st.state == IN and st.mid == mid:
        return due_now(bot, st)
    return m.in_zone(float(me["x"]), float(me["y"])) is not None and not _adopt(bot, st, m, mid, me)


def leave(bot: Bot, say_failure: bool = True, must: bool = False) -> bool:
    """Walk out of the zone we stand in (the hearthstone when walking doesn't do it). True when we
    are out, or there was nothing to leave; False when we couldn't get out. Off a zone's edge after
    a big hit (a precaution) it only walks, and always answers True. A character farming a zone
    protected (engine/zonefarm) stays unless there is a reason to go, or unless it must be out (a
    trip, the end of the farm): then this visit of the zone ends."""
    st = _state(bot)
    if st is None or st.leaving:
        return True
    mid = bot.map_id()
    if st.state == IN and st.mid != mid:
        _cycle().moved_off(bot)                   # (on another map: that visit is over)
    m = _model(mid)
    if m is None:
        return True
    me = bot.me()
    if st.state == IN:
        if not must and not due_now(bot, st):
            return True
        if not st.due:
            st.due, st.due_at = "trip", bot.clock.time()
        kind = m.in_zone(float(me["x"]), float(me["y"]))
        if kind is None or me.get("hp", 1) <= 0:
            if me.get("hp", 1) <= 0:
                stats.zone_left(bot, gone=True)   # (a death is no leave for low power, whatever the walk was for)
            _cycle().left(bot)
            return True
        found: tuple[str, int] | None = (kind, _margin(mid) + 1)
    else:
        found = _reason(bot, st, m, mid, me)
        if found is None or (not must and _adopt(bot, st, m, mid, me)):
            return True
    return _get_out(bot, st, m, mid, me, found, say_failure)


def _get_out(bot: Bot, st: ZoneState, m: atlaslib.MapModel, mid: int, me: dict[str, Any],
             found: tuple[str, int], say_failure: bool) -> bool:
    """leave()'s walk out, and its words."""
    in_it = m.in_zone(float(me["x"]), float(me["y"])) is not None
    if st.handed_over or bot.clock.time() < st.gave_up_until:
        return not in_it
    kind, clear = found
    name = _name(mid, kind)
    farming = st.state == IN                      # (protected until we are out: the beast stays on)
    _say_leaving(bot, st, name, in_it, farming)
    if farming:
        st.state = LEAVING
    st.leaving, st.through, st.stone_kept = kind, in_it, False
    target = getattr(bot, "walk_target", None)     # (a walk under way keeps its goal: beasts.keep_riding)
    out = False
    try:
        out = _walk_out(bot, m, mid, kind, clear, through=in_it)
        if not out and in_it and bot.has_hearthstone():
            if travel.stones_allowed(bot.p):
                bot.log(_("couldn't get out of {zone}: using the hearthstone", zone=name), speak=True)
                # stone: box - the stones box (travel.stones_allowed), asked just above
                out = bot.go_home(tries=1)
            else:
                say_stone_kept(bot, name)
    except Stopped:
        stopped(bot)           # (the player's Stop: nothing more moves)
        raise
    finally:
        st.leaving, st.through = None, False
        if st.state == LEAVING:
            st.state = IN                          # (left() ends the visit below, once out)
        bot.walk_target = target
        bot.stuck_in_a_row = 0
    st.alarm = -math.inf       # answered: the precaution is taken once
    if not in_it:
        return True
    if out:
        bot.log(_("out of {zone}", zone=name), speak=not st.told_out)
        st.told_out = True
        if farming:
            _cycle().left(bot)
    else:
        st.gave_up_until = bot.clock.time() + GIVE_UP_FOR
        if say_failure:
            bot.log(_("couldn't get out of {zone}", zone=name), speak=True)
    return out


def _say_leaving(bot: Bot, st: ZoneState, name: str, in_it: bool, farming: bool) -> None:
    """The word of a walk out. A planned one while farming a zone was said already (zonefarm); a
    protection lost there is an emergency like any other."""
    if farming and st.due not in ("beast", "talent"):
        return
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


def _walk_out(bot: Bot, closed: atlaslib.MapModel, mid: int, kind: str, clear: int, *, through: bool) -> bool:
    """On foot to the nearest safe cell (another one when that walk fails), for EXIT_TIMEOUT at
    most - counted anew after a fight on the way, EXIT_MOST in all; through the zone, open for this
    walk, when we stand in it. True once out."""
    opened = atlas.open_model(mid, frozenset((kind,))) if through else closed
    began = bot.clock.time()

    def late() -> bool:       # (a pause is the player's time: counted from where the run went on)
        since = max(began, getattr(bot, "resumed_at", began))
        now = bot.clock.time()
        return now - max(since, getattr(bot, "last_combat", since)) >= EXIT_TIMEOUT or now - since >= EXIT_MOST

    def out(me: dict[str, Any]) -> bool:
        return _safe(closed, _cell(me), clear)

    tried: set[tuple[int, int]] = set()
    for _try in range(EXIT_TRIES):
        me = bot.me()
        if bot.map_id() != mid or out(me):
            return True
        cell = exit_cell(closed, opened, _cell(me), clear, tried)
        if cell is None or held_by_window(bot):
            break
        tried.add(cell)
        bot.stuck_in_a_row = 0
        try:
            bot.walk_to(cell, near=lambda me: out(me) or late() or held_by_window(bot))
        except NoWay:
            continue
        if bot.map_id() != mid or out(bot.me()):
            return True
        if late() or held_by_window(bot):
            break
    return False


def _take_over(name: str, kept: bool = False) -> Stopped:
    """The stop of a character left to the player in a zone (kept: the stones box kept the hearthstone,
    said in its reason)."""
    if kept:
        why = _("couldn't get out of {zone} - please take over (the hearthstone was not used because "
                "\"{box}\" is unticked)", zone=name, box=label_name(_(travel.STONES_BOX)))
    else:
        why = _("couldn't get out of {zone} - please take over", zone=name)
    stop = Stopped(why, final=True)
    stop.stay = True              # nothing more moves: no end place, no After list, nothing closed
    stop.stuck_in_zone = True     # (a way there that fails is not tried elsewhere)
    stop.chain_end = "stuck"      # (a character chain stops and says why)
    return stop


def hand_over(bot: Bot, name: str) -> Stopped:
    """The character is the player's from now on, left in the zone name: said at once, and the run
    never walks it again (require_out, handed_over). The stop that ends the run."""
    st = _state(bot)
    if st is None:
        return _take_over(name)
    first = not st.handed_over
    if first:
        st.handed_over, st.handed_zone, st.handed_kept = True, name, st.stone_kept
    stop = _take_over(name, st.handed_kept)
    if first:
        bot.log(str(stop), speak=True)
    stop.told = True          # said once, at the hand-over: the run's end writes it down only
    return stop


def require_out(bot: Bot) -> None:
    """Leave the zone we stand in, or end the run and leave the character to the player. Once it is
    theirs this raises wherever it stands: nothing that asks here walks it again."""
    st = _state(bot)
    if st is not None and st.handed_over:
        raise hand_over(bot, st.handed_zone)
    if leave(bot, say_failure=False, must=True):
        if st is not None and st.state == WANT:
            _cycle().interrupted(bot)      # (on its way elsewhere: the wait to go in starts over)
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
def around_farm(bot: Bot, farm_map: int | None = None,
                loop: list[tuple[int, int]] | None = None) -> Generator[None]:
    """Around a farm loop: a farm of farm_map may farm inside its zone (engine/zonefarm; loop: its
    ready patrol loop as drawn). A farm that ends inside a zone walks out of it, or leaves the
    character to the player; a player's Stop moves nothing, only says where we stand."""
    if farm_map is not None and _state(bot) is not None:
        _cycle().start(bot, farm_map, loop)
    try:
        yield
        try:
            require_out(bot)
        except Respawned:
            reset(bot)            # died on the way out: the farm is over all the same
    except Stopped:
        stopped(bot)
        raise
    finally:
        if _state(bot) is not None:
            _cycle().end(bot)


def stopped(bot: Bot) -> None:
    """The player pressed Stop. In a zone (or on a map poisoned all over) nothing moves: say so once,
    the character is theirs."""
    st = _state(bot)
    if st is None or not bot.stop_event.is_set():
        return
    _poison().stopped(bot)
    if st.told_stopped:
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
        lasts = beast_left(bot, st)
        beast = None if lasts else _riding(bot)
        if lasts:
            bot.log(_("stopped inside {zone}: leave it yourself ({beast} comes off in about {n} minutes)",
                      zone=name, beast=lasts[1], n=lasts[2]), speak=True)
        elif beast:
            bot.log(_("stopped inside {zone}: leave it yourself ({beast} is still on)", zone=name, beast=beast),
                    speak=True)
        else:
            bot.log(_("stopped inside {zone}: leave it yourself", zone=name), speak=True)


def beast_left(bot: Bot, st: ZoneState) -> tuple[str, str, int] | None:
    """(zone, beast, minutes it lasts) when a fusion beast that costs power is what protects us: we
    stand in a zone, or are inside one on that beast. One reading, no waiting (a Stop, a pause); None
    also when the talent protects, or nothing can be read."""
    if getattr(bot, "a", None) is None:
        return None
    try:
        where = bot._where()      # pyright: ignore[reportPrivateUsage]
        if where is None:
            return None
        mid, x, y = where
        if mid is None:
            return None
        name = zone_name_at(mid, x, y)
        if name is None:
            if st.state not in (IN, LEAVING) or st.how != "beast" or st.mid != mid:
                return None
            name = st.name
        talented = next((z for z in dangerzones.for_map(mid) if z.name == name and z.talent), None)
        if talented is not None and _cycle().talent_active(bot, talented) is True:
            return None
        active = next((r for r in beasts.owned(bot) if r.get("active")), None)
        if active is None or active.get("free"):
            return None
        me = bot.a.json("mem self")
        power = _cycle().fresh_power(bot, me) if jsonio.is_object(me) else None
        power = st.power if power is None else power
    except (AgentError, OSError, ValueError, KeyError):
        return None
    return None if power is None else (name, str(active.get("name") or ""), int(power // 3))


def paused(bot: Bot) -> None:
    """Paused in a zone on a fusion beast that costs power: how long it lasts. A Walk to still short of
    its zone says it is on the way, not that it stands in it."""
    st = _state(bot)
    got = beast_left(bot, st) if st is not None else None
    if st is None or got is None:
        return
    if st.walking and not st.reached and _short_of(bot, st):
        bot.log(_on_the_way(got[0], got[2]), speak=True)
    else:
        bot.log(_("paused in {map}: the fusion beast comes off in about {n} minutes", map=got[0], n=got[2]),
                speak=True)


def pm_note(bot: object) -> str:
    """For a player's pause, stop or come while we farm a zone on a fusion beast (or Walk to goes into
    one): how long it lasts, from what was read last (no reading here: the messages have their own
    thread)."""
    st = _state(bot)
    if (st is None or st.state not in (IN, LEAVING) or st.how != "beast" or st.power is None
            or st.due in ("beast", "talent")                 # (nothing protects us: no minutes to give)
            or getattr(bot, "_snap_map_id", None) != st.mid):
        return ""
    if st.walking and not st.reached:            # (not in the zone yet, as the walk's readings saw)
        return _on_the_way(st.name, int(st.power // 3))
    return _("in {map}: the fusion beast comes off in about {n} minutes", map=st.name, n=int(st.power // 3))


def _on_the_way(zone: str, minutes: int) -> str:
    return _("on the way into {zone}: the fusion beast comes off in about {n} minutes", zone=zone, n=minutes)


def _short_of(bot: Bot, st: ZoneState) -> bool:
    """The character is not in Walk to's zone (nor its margin) yet."""
    try:
        where = bot._where()      # pyright: ignore[reportPrivateUsage]  (one read, no waiting)
    except (AgentError, OSError, ValueError):
        return False
    if where is None or st.mid is None:
        return False
    mid, x, y = where
    return mid != st.mid or zone_distance(atlas.model(st.mid), cell_of({"x": x, "y": y})) > _margin(st.mid)


def _riding(bot: Bot) -> str | None:
    """The fusion beast on now, by name; None without one, or when it can't be read."""
    if getattr(bot, "a", None) is None:
        return None
    try:
        return next((str(r.get("name") or "") for r in beasts.owned(bot) if r.get("active")), None)
    except (AgentError, OSError, ValueError, KeyError):
        return None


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
        elif not _farms_inside(bot):
            bot.log(_("{zone} on {map} is dangerous: the bot stays out of it", zone=z.name, map=atlas.name(mid)),
                    speak=True)


def _farms_inside(bot: object) -> bool:
    """The character's settings say to farm inside zones (engine/zonefarm then says what it does)."""
    p: object = getattr(bot, "p", None)
    return jsonio.is_object(p) and bool(p.get("hazard_farm", False))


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
    are near one (must_leave, leave); farming inside, a smaller one has the protection looked at
    at once (engine/zonefarm)."""
    st = _state(bot)
    if st is None:
        return
    mid: int | None = getattr(bot, "_snap_map_id", None)
    hp, top = me.get("hp"), me.get("maxhp") or 0
    v = st.poison                              # (a map poisoned all over, farmed on a fusion beast)
    wet = v.state == IN and v.how == "beast" and mid == v.farm and v.farm is not None
    if not mid or not (wet or dangerzones.for_map(mid)) or hp is None or top <= 0:
        st.hp = st.top = None
        return
    before, st.hp = st.hp, float(hp)
    top_before, st.top = st.top, float(top)
    if before is not None and top_before is not None and top < top_before:
        before = min(before, float(top))     # max HP went down (a beast came off): HP capped to it is no hit
    if before is None or hp <= 0 or hp >= before:
        return
    now = bot.clock.time()
    st.drops = [d for d in st.drops if now - d[0] <= SURPRISE_WITHIN] + [(now, (before - hp) / top)]
    limit = PROTECTION_FAIL if st.state == IN or wet else SURPRISE
    if sum(share for _when, share in st.drops) >= limit and not bot.attackers():
        st.drops = []
        if wet:
            v.alarm = now
        else:
            st.alarm = now


def reset(bot: Bot) -> None:
    """After a death."""
    st = _state(bot)
    if st is None:
        return
    if st.state in (IN, LEAVING) or st.poison.state in (IN, LEAVING):
        stats.zone_left(bot, gone=True)      # (the results' visit ends with it)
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
    reach is left alone, even an attacker - its own walk would take us in). None while we farm it."""
    if _state(bot) is None:
        return frozenset()
    m = _keep_out(bot, snap_map(snap))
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
    on a map with zones we keep out of, whenever the monster is within reach, or when a zone lies on
    the way."""
    if _state(bot) is None:
        return False
    return _keep_out(bot, snap_map(snap)) is not None and (in_reach or blocks_walk(bot, snap, mob))


def lands_by_zone(bot: Bot, at: dict[str, Any]) -> bool:
    """A leap or charge at it could put us in a zone: a cell round it is closed for one."""
    if _state(bot) is None:
        return False
    m = _keep_out(bot, bot.map_id())
    if m is None:
        return False
    x, y = _cell(at)
    return any(_hazard(m, x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))


def jumps_into_zone(bot: Bot, me: dict[str, Any], target: dict[str, Any], length: float) -> bool:
    """A jump straight back from the target (the Hunter's Escape, length tiles) would take us over or
    into a zone."""
    if _state(bot) is None:
        return False
    m = _keep_out(bot, bot.map_id())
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
    """The straight way to it - the game's follow attack walks it - runs through a danger zone we
    keep out of."""
    if _state(bot) is None:
        return False
    m = _keep_out(bot, snap_map(snap))
    if m is None:
        return False
    line = list(m.line(_cell(snap["self"]), _cell(to)))
    return any(_hazard(m, x, y) for x, y in line[1:])
