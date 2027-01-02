"""Getting from map to map: travel, teleports, the hearthstone, rides, the walking assistant.

Part of the Bot class (engine/bot.py), which puts these mixins together; methods call each other
through self whatever part they live in.
"""

from __future__ import annotations

import math
import re
from typing import Any, cast

from ... import atlas, dangerzones, dungeons, jsonio, knowledge, travel
from ...i18n import _
from .. import (beasts, combat, combos, dungeonhold, hazards, keyslots, poisonmap, ridedoor, smith, teleshield,
                teleskill, tripplan, xpcard, zonewalk)
from .base import (CONFIRM, STOPPING, NoWay, Stopped, in_secret_room, note_failure)
from .dialogs import NPC_REACH
from .parts import as_bot, Parts


class _Cab:
    """A cable car being ridden (TravelMixin.wait_ride): its door and the cabin cell short of it
    (ridedoor.door), whether we walked up there yet, and the sound cursor (None: no sound to hear)."""

    def __init__(self, mid: int, found: tuple[tuple[int, int], tuple[int, int] | None] | None) -> None:
        self.mid = mid
        self.door: tuple[int, int] | None = found[0] if found else None
        self.wait_at: tuple[int, int] | None = found[1] if found else None
        self.near = False
        self.cursor: int | None = None


WaysOut = dict[int, tuple[int, tuple[float, float]]]

# Polson Wetland's poisoned ground hurts whoever stands on it, unless the General talent Poison
# Immunity ("Immune to Poisoned Terrain Effect Damage") is activated - or the character is on a
# fusion beast, any kind. So without the talent a trip THROUGH it (the only way to the Underground
# Water Cave and the sailing port) gets on a beast first and stays on it, fighting nothing on the
# way; a trip that ends there goes, with a warning: fights there are on foot. A farm of it is the
# exception: it goes in only protected (engine/poisonmap).
# Talents are read as combos.py reads them: `mem skills`, activated ones flagged b == 1.
POISON_MAP = dangerzones.POLSON.map
POISON_TALENT = dangerzones.POLSON.talent
POISON_MOUNT_WAIT = beasts.POISON_MOUNT_WAIT    # waited at its door before giving up the crossing

# Below a ride's level the NPC opens no menu: it says "Go to Violet City; requires Level 76 or
# above, Go to Violet City when you're stronger." (Tuneful Wetland's airship, 2026-11-14).
LEVEL_REFUSAL = re.compile(r"requires level (\d+) or above", re.I)


def ways_out(b: object) -> WaysOut:
    """{map we can't plan out of: (the map its way out leads to, the cell)}, learned this run."""
    got: object = getattr(b, "ways_out", {})
    return cast(WaysOut, got) if isinstance(got, dict) else {}


def rides_free(b: object) -> bool:
    """Plan this character's rides as a VIP's, free: the profile says VIP, and no ride's free entry
    has been refused this run. The profile itself is never changed - a VIP that ran out is the
    player's to untick (or renew), and the next run says so again."""
    p: object = getattr(b, "p", None)
    told = isinstance(p, dict) and bool(cast("dict[str, Any]", p).get("vip", False))
    return told and not getattr(b, "vip_refused", False)


def rides_too_high(b: object) -> dict[int, int]:
    """{transport id: the level the game said it needs}, for the rides that turned us away this
    run because of the character's level: left out of every plan for the rest of the run."""
    got: object = b.__dict__.get("rides_too_high")    # kept on the bot: what is noted must stay
    if not isinstance(got, dict):
        got = {}
        b.__dict__["rides_too_high"] = got
    return cast("dict[int, int]", got)


def reading_of(b: Any, skills: bool = True, cast_from: frozenset[int] | None = None) -> tripplan.Reading:
    """What a trip's plan reads from the game for this bot: the bag, the teleport skills (and the
    places learned for them), the VIP fares still on and the rides that turned us away. The one reading
    every trip plan of the bot is made from (the walk and the nearest-NPC choice), and the form of the
    window's preview of it (tripplan.from_game). skills False: none is cast from here. cast_from:
    travel.plan's (a skill given up among monsters is cast only further on)."""
    rows = b.bag_rows()
    spells = tuple(teleskill.options(as_bot(b))) if skills else ()
    return tripplan.Reading(rows=rows, spells=spells, vip=rides_free(b), too_high=frozenset(rides_too_high(b)),
                            cast_from=cast_from, can_cross=lambda: can_cross_poison(b))


def can_cross_poison(b: Any) -> bool:
    """Polson Wetland can be crossed: Poison Immunity is activated, or a fusion beast could be on
    (any kind, as _ride_into_poison puts one on). Asked only for a way that would cross it. Beasts
    that can't be read say nothing: the way is taken as planned, and its door decides."""
    if b.poison_immune():
        return True
    try:
        rows = beasts.listed(as_bot(b))
        if not rows:                  # (asked once more a moment later: a busy game)
            b.sleep(0.3)
            rows = beasts.listed(as_bot(b))
    except STOPPING:
        raise
    except Exception as exc:
        note_failure(b, "reading the fusion beasts", exc)
        return True
    return rows is None or beasts.carries(rows, b.beasts_refused, b.clock)


def _noted(failed: dict[Any, int], tag: str) -> list[tuple[Any, ...]]:
    """The keys of a trip's notes of one kind (each starts with its kind)."""
    keys = cast("dict[tuple[Any, ...] | int | str, int]", failed)
    return [key for key in keys if isinstance(key, tuple) and key[0] == tag]


def _at_npc(bot: Any, name: str, found: dict[str, Any], at: tuple[float, float] | None, talk: bool) -> None:
    """The end of a walk up to an NPC (approach gave found): "arrived" only within talk()'s reach of
    it - approach also returns one its walk gave up short of. talk: open its menu."""
    near = True
    if "x" in found and "y" in found:
        me = bot.me()
        near = math.hypot(me["x"] - found["x"], me["y"] - found["y"]) <= NPC_REACH
    if near:
        bot.log(_("arrived next to {npc}", npc=name), speak=True)
    if talk:
        if not bot.talk(name, at):
            raise Stopped(_("couldn't talk to {npc}", npc=name))
        if not near:            # (talk walked up to it after all)
            bot.log(_("arrived next to {npc}", npc=name), speak=True)
    elif not near:
        here = bot.me()
        bot.walk_gave_up(_("couldn't get to {npc} - stuck at {at}", npc=name,
                           at="%d,%d" % (int(here["x"]), int(here["y"]))))


class CantCross(Stopped):
    """At the door of Polson Wetland with no talent and no fusion beast that would go on."""


def rides_above(b: Any, legs: list[dict[str, Any]], level: int) -> set[Any]:
    """The rides on this way that take only a higher level than ours (0: not known), each said once a
    run. They are left out of the plan being made alone: a level gained opens them."""
    above = tripplan.above_level(legs, level)
    if above:
        needs = {t["id"]: travel.ride_level(t) for t in travel.transports()}
        told: set[Any] = b.__dict__.setdefault("told_too_high", set())
        for leg in above:
            if leg["id"] not in told:
                told.add(leg["id"])
                say_too_high(b, leg, needs[leg["id"]])
    return {leg["id"] for leg in above}


def say_too_high(b: Any, leg: dict[str, Any], need: int) -> None:
    b.log(_("the {npc} on {map} takes only level {n} and above - going another way",
            npc=leg["npc"], map=atlas.label(leg["map"]), n=need), speak=True)


def note_way_out(b: object, inside: int, to_map: int, cell: tuple[float, float]) -> None:
    """Remember that leaving map `inside` puts us on to_map at cell (where we came in from)."""
    known = ways_out(b)
    known[int(inside)] = (int(to_map), (float(cell[0]), float(cell[1])))
    b.__dict__["ways_out"] = known


class TravelMixin(Parts):
    traveling: bool
    RIDE_TRIES = 3        # a transport NPC that fails this often in one trip is left out of it (as talk())
    BOARD_WAIT = 5.0      # seconds with no menu up and no map change before a ride is taken as failed:
                          # boarding comes 0.10-0.15 s after the menu closes (measured live, cable cars
                          # and airships, 2026-11-29); 15 s at most while a menu stays up
    # Seconds a stone (the hearthstone, a teleport stone) is given to change the map. Stones take us
    # at once - only the Mage's and the Elf's teleport spells channel (said by a player,
    # 2026-11-25) - so this only covers the new map loading. It was 25 s for the hearthstone (30 as
    # a trip's leg) and 15 for the other stones: a stone the game didn't take kept the character
    # standing that long, up to three times.
    STONE_WAIT = 8.0
    SPELL_TRIES = 3       # a teleport skill broken off (a hit, no menu) this often in one trip is left out
    DOOR_ASTRAY = 2       # a walk for an exit that ends on a third map this often in one trip: the exit is left out
    homed_moves = 0       # times the hearthstone took us (go_home): no doing of an exit a walk was heading for
    # Longest wait on a ride map (atlas.is_ride) for the game to move us on: flights took about
    # 25 s and cable cars 37 s in the logs; well past that the ride has gone wrong.
    RIDE_WAIT = 180.0
    NPC_MODE = 3          # TARGET_MODES index: the target keys pick NPCs

    def has_hearthstone(self) -> bool:
        """A hearthstone on a hotkey, or one in the bag."""
        if self.p.get("hearthstone_key") or self.hotkey_of(self.p.get("hearthstone_item") or "Hearthstone"):
            return True
        item = (self.p.get("hearthstone_item") or "Hearthstone").lower()
        try:
            return any((r.get("name") or "").lower() == item and r.get("count", 0) > 0 for r in self.bag_rows())
        except STOPPING:
            raise
        except Exception as exc:
            note_failure(self, "reading the bag", exc)
            return False

    def go_home(self, tries: int = 3) -> bool:
        """Use the hearthstone and make sure it worked: the map changes, or - when home is on the
        map we stand on (a character that respawned there) - the game reloads it and puts us far
        from where we stood."""
        item = self.p.get("hearthstone_item") or "Hearthstone"
        key = self.p.get("hearthstone_key") or self.hotkey_of(item)    # a hotkey beats the bag
        for _attempt in range(tries):
            start = self.map_id()
            was = self.me()
            # (on the way out of a danger zone, a window the player wants left open would take the
            # key: the stone is used by its id then, which the window doesn't stop)
            # stone: funnel - the one place the stone is pressed for a go_home; each caller carries its own note
            if key and not (hazards.leaving(self) and self.dialog().get("open")):
                self.log(_("using the hearthstone key"))
                self.key(key)
            elif not self.use_item(item):
                return False
            # the hearthstone is an item, not a spell: no cast for a hit to break (said by a player,
            # 2026-11-25). Waiting stopped at the first hit, fought back and used it again - and the
            # bot's own fighting back may well be what kept it from taking us home. Hit while it
            # waits, it drinks (and notices a death) but presses no attack
            self.last_hp = self.me().get("hp")
            deadline = self.clock.time() + self.STONE_WAIT
            while self.clock.time() < deadline:
                self.sleep(0.5)
                if self.hit(self.me()) or hazards.leaving(self):    # (in a zone: potions whatever)
                    self.look_after()
                if self.map_id() != start:
                    if self.settled_map() == start:
                        me = self.me()
                        if math.hypot(me["x"] - was["x"], me["y"] - was["y"]) < 15:
                            continue
                    self.homed_moves += 1
                    self.log(_("home: {map}", map=atlas.label(self.map_id())), speak=True)
                    self.learn_hearth_home()
                    return True
            self.fight_back()        # still here after all that time: whatever hits us first
        self.log(_("the hearthstone didn't take me home"), speak=True)
        return False

    @staticmethod
    def spawns_at(mid: int, cell: tuple[float, float]) -> bool:
        """True when monsters spawn on that map, so a run that started there ends elsewhere. A town
        is the exception: the atlas marks a whole city as a spawn zone for the ducks and hens that
        wander its streets, and a run started in the town goes back there."""
        x, y = cell
        if atlas.in_town(mid, x, y):
            return False
        for c in knowledge.cities():
            r = c.get("town_rect")
            if c.get("map") == mid and r and r[0] <= x <= r[2] and r[1] <= y <= r[3]:
                return False
        return bool(atlas.zones(mid))

    def learn_hearth_home(self) -> None:
        """Remember which square the hearthstone lands on, so travel can plan with it."""
        mid = self.map_id()
        me = self.me()
        best = None
        for name, (sm, sx, sy) in travel.SQUARES.items():
            if sm == mid:
                d = math.hypot(sx - me["x"], sy - me["y"])
                if best is None or d < best[0]:
                    best = (d, name)
        if best and best[0] < 40 and self.p.get("hearth_home") != best[1]:
            self.p["hearth_home"] = best[1]
            self.log(_("the hearthstone takes me to {square} - remembered", square=best[1]))
            if self.save_profile:
                self.save_profile(self.p)

    def short_walk_line(self, mid: int, cell: tuple[float, float]) -> str:
        """The words for a walk to cell on map mid that gave up before it got there: where it stopped."""
        me = self.me()
        at = "%d,%d" % (int(me["x"]), int(me["y"]))
        here = self.map_id()
        if here != mid:                 # (a way out of a stuck walk took us off the map)
            at = "%s (%s)" % (at, atlas.label(here))
        return _("couldn't get to {cell} on {map} - stuck at {at}", cell="%d,%d" % (int(cell[0]), int(cell[1])),
                 map=atlas.label(mid), at=at)

    def walk_gave_up(self, line: str) -> None:
        """A walk the player asked for (a script's walk, go or travel, the Walk to window, a message's
        errand, the way to the end place) ended short of its place: said, never "arrived". A run that
        is only such a walk ends with it as its reason (runner._play), and it is said then."""
        self.short_walk = line
        self.log(line, speak=not getattr(self, "player_here", False))

    def travel(self, dst: int | str, cell: tuple[float, float] | None = None) -> str | None:
        """Go to map dst (and cell) from wherever we are: on foot, by cable car, airship, a menu NPC,
        a teleport skill (Mage, Elf) or a travel item from the bag (teleport stones, the hearthstone). The route is planned again
        after every leg, so a wrong guess only costs a re-plan; whatever fails is left out after.
        When the last walk to cell gave up: the line saying so (short_walk_line), else None. A caller
        that says it itself sets trip_said_by_caller first; the walking assistant always does."""
        said_by_caller = self.__dict__.pop("trip_said_by_caller", False)
        dst = int(dst)
        hazards.require_out(as_bot(self))          # no route is planned from inside a danger zone
        if dst == POISON_MAP and self.map_id() != POISON_MAP and not poisonmap.farm_trip(as_bot(self)):
            self._warn_poison_stay()               # before anything moves (see POISON_MAP)
        if dst != self.map_id() and (getattr(self, "on_farm_run", False) or getattr(self, "farmed", False)):
            # a farming run leaving the monsters (town, back after a death, home): no experience
            # to make on the way, so a running experience card is paused (xp_card_pause)
            xpcard.away(as_bot(self), _("going to {map}", map=atlas.label(dst)))
        tally = getattr(self, "tally", None)
        if tally is not None and dst != self.map_id():
            if getattr(tally, "map_on", False):
                tally.settle(self)               # what the farmed map made so far is counted for it
            tally.leave_map(self.map_id())       # the results: no trip is farming time
        # the rides the profile switches off, and the poisoned map's doors while waiting in front of it
        avoid: set[Any] = tripplan.start_avoid(self.p) | poisonmap.shut_doors(as_bot(self))
        was = getattr(self, "traveling", False)   # a chores run or a survey keeps it on round this
        self.traveling = True
        try:
            short = self._travel(dst, cell, avoid) or ""
        finally:
            self.traveling = was
            self.walk_left = self.walk_target = None
        if short and not (said_by_caller or self.walk_only):
            self.log(short)             # (a farm's or a follow's own trip: written down, it goes on as ever)
        return short or None

    def _travel(self, dst: int, cell: tuple[float, float] | list[float] | None, avoid: set[Any]) -> str | None:
        goal_cell = (cell[0], cell[1]) if cell is not None else None
        said = None
        failed: dict[Any, int] = {}       # transport id -> rides that didn't work this trip
        for _leg in range(40):
            mid = self.map_id()
            poisonmap.moved(as_bot(self), mid)       # (off a poisoned map: the visit there is over)
            if atlas.is_ride(mid):
                # An airship's flight hall, a cable car: the game moves us on by itself. No plan,
                # no keys, no stuck checks here - wait for the real map change, then plan again
                # from wherever it put us (the destination is kept: dst, cell).
                self.wait_ride(mid)
                said = None
                continue
            if mid == dst and cell is None:
                return ""
            if mid != dst and dungeonhold.kept(mid) and dungeonhold.applies(as_bot(self)):
                # never out of a dungeon (or a wedding hall) by our own doing: the game moves us out
                dungeonhold.hold(as_bot(self), mid, dst)
                said = None
                continue
            self.restock_on_the_way()
            smith.trip(as_bot(self))  # gear only the blacksmith can mend
            if self.map_id() != mid:
                continue          # a restock or a repair walked us elsewhere: plan from there
            legs = self._next_legs(mid, dst, goal_cell, avoid, failed)
            if not legs:
                return ""
            self.walk_left = self._leg_walk(mid, legs[0])
            if not in_secret_room(self):                  # (a walk to the room's storehouse: none in there)
                beasts.ensure(as_bot(self), beasts.TRAVEL)   # again each leg: mounting waits out combat
            steps = travel.describe(legs)
            if steps != said and len(legs) > 1:
                self.log(_("route to {map}: {steps}", map=atlas.label(dst), steps=" / ".join(steps)))
            said = steps[1:]
            # a poisoned map's door, or the way off one: waited at, walked out of first, or gone on
            gate = poisonmap.gate(as_bot(self), legs, dst, goal_cell)
            if gate == "stop":
                return ""
            if gate == "replan":
                continue
            # a leg into Polson Wetland, or across it, on the way somewhere else: on a beast first
            crossing = dst != POISON_MAP and POISON_MAP in (mid, legs[0].get("dest"))
            try:
                self.crossing_poison = self._ride_into_poison(leaving=mid == POISON_MAP) if crossing else False
            except CantCross as why:
                self._round_poison(mid, dst, goal_cell, avoid, why)
                continue
            try:
                if self._take_leg_noting(legs[0], avoid, failed):
                    return self.__dict__.pop("leg_short", "")     # (the walk to the cell, if it gave up)
            finally:
                self.crossing_poison = False
        raise Stopped(_("travel to {map} didn't arrive", map=atlas.label(dst)))

    def _leg_walk(self, mid: int, leg: dict[str, Any]) -> float | None:
        """Steps to walk on this map for a leg: to its exit, NPC or cell; 0 for a teleport from
        where we stand; None when not known."""
        if leg.get("do") in ("item", "skill"):
            return 0.0
        goal = leg.get("cell") if leg.get("do") == "walk" else leg.get("stand")
        if not goal:
            return None
        return self.walk_dist({"self": self.me(), "map": {"id": mid}}, {"x": goal[0], "y": goal[1]})

    def poison_immune(self) -> bool:
        """The Poison Immunity talent is activated (`mem skills` talents). False when the agent
        can't say: the trip is refused rather than risked."""
        try:
            sk = self.a.json("mem skills")
        except STOPPING:
            raise
        except Exception as exc:
            note_failure(self, "reading the talents", exc)
            return False
        return POISON_TALENT in combos.active_talents(sk if jsonio.is_object(sk) else None)

    def _warn_poison_stay(self) -> None:
        """A trip that ends in Polson Wetland without Poison Immunity: it goes, but say (aloud, once
        a run) that its ground hurts whenever we are off a fusion beast - every fight there."""
        if getattr(self, "warned_poison", False) or self.poison_immune():
            return
        self.warned_poison = True
        self.log(_("Polson Wetland: Poison Immunity isn't activated - its ground poisons us whenever "
                   "we are off a fusion beast, and every fight there is on foot"), speak=True)

    def _round_poison(self, mid: int, dst: int, goal_cell: tuple[float, float] | None, avoid: set[Any],
                      why: CantCross) -> None:
        """No beast would go on at the door: the way round Polson Wetland instead, for the rest of
        the trip (its doors go into avoid). With no way round, the trip stops saying why."""
        shut = tripplan.poisoned_doors()
        try:
            legs = self._plan_legs(mid, dst, goal_cell, avoid | shut)
        except NoWay:
            legs = []
        if not legs or tripplan.into_poison(legs):
            self.log(str(why), speak=True)
            raise why
        self.log(_("going round {zone}: no fusion beast would go on", zone=dangerzones.POLSON.name), speak=True)
        avoid.update(shut)

    def _ride_into_poison(self, leaving: bool = False) -> bool:
        """Crossing Polson Wetland without Poison Immunity: get on a fusion beast (any kind) before
        the step in, waiting out the server's combat time if a fight was just over. CantCross when
        none will go on: walking through on foot would poison us the whole way. Already on it
        (leaving): one try, and out either way - standing still waiting is worse. Returns True only
        when we actually must cross on a beast without fighting back."""
        if self.poison_immune():
            return False
        if leaving:
            on = beasts.ride_any(as_bot(self))
            if not on:
                poisonmap.on_foot(as_bot(self))      # (no minutes of a beast to give a message)
            return on
        start = self.clock.time()
        while not beasts.ride_any(as_bot(self)):
            if self.clock.time() >= max(start, getattr(self, "resumed_at", 0.0)) + POISON_MOUNT_WAIT:
                raise CantCross(_("can't cross Polson Wetland: Poison Immunity isn't activated and no fusion beast "
                                  "would go on (a fused character takes no poison damage there)"))
            self.sleep(2.0)
        return True

    def _take_leg_noting(self, leg: dict[str, Any], avoid: set[Any], failed: dict[Any, int]) -> bool:
        """_take_leg, remembering how each map we can't plan out of (a gang base, a dungeon) was
        got into and where its way out put us: from inside one every place costs the same unknown
        leave, so the nearest NPC is judged from there instead (town.nearest)."""
        was, me = self.map_id(), self.me()
        done = self._take_leg(leg, avoid, failed)
        now = self.map_id()
        if now != was:
            if getattr(self, "gang_base", None) is not None:
                rem_map = self.gang_base[0] if isinstance(self.gang_base, tuple) else None
                if now != rem_map:
                    self.gang_base = None
            if travel.is_instance(now) and not travel.is_instance(was):
                note_way_out(self, now, was, (me.get("x", 0), me.get("y", 0)))
            elif travel.is_instance(was) and not travel.is_instance(now):
                at = self.me()
                note_way_out(self, was, now, (at.get("x", 0), at.get("y", 0)))
        return done

    def _next_legs(self, mid: int, dst: int, goal_cell: tuple[float, float] | None, avoid: set[Any],
                   failed: dict[Any, int]) -> list[dict[str, Any]]:
        """_plan_legs for the trip under way. With no way left and an exit left out of this trip for ending
        elsewhere (_note_astray), the stop names that exit and where it took us."""
        try:
            return self._plan_legs(mid, dst, goal_cell, avoid)
        except NoWay:
            left = _noted(failed, "astray left")
            if not left:
                raise
            _tag, at, to, got = left[0]
            raise NoWay(_("no way from {a} to {b} without the exit from {map} to {dest}, which took me to "
                          "{got} instead - go there yourself and start again", a=atlas.label(mid), b=atlas.label(dst),
                          map=atlas.label(at), dest=atlas.label(to), got=atlas.label(got))) from None

    def _plan_legs(self, mid: int, dst: int, goal_cell: tuple[float, float] | None, avoid: set[Any]) -> list[dict[str, Any]]:
        """The way from here, as the profile wants it planned; a Stopped when there is none. Out of
        a gang base on foot first: its exit has no destination in the map data (the game puts us
        back where we came in), so a plan from inside could only teleport away, however near the
        goal is. The next leg is planned from outside."""
        # one calculation (tripplan.trip), the same that the walking window's "Show the route" asks over
        # what its own reading of the game gives: the gang base's way out first, then the profile's
        # travel settings (travel.plan_for_profile) over the bag, the Arnebia in it, the class's
        # teleport skill and the rides the level or the game turned away
        plan_cell = zonewalk.planned(as_bot(self), dst, goal_cell)     # (Walk to to a cell in a zone)
        # no teleport skill from a poisoned map without its talent (cast off the beast, standing); one
        # that had to be given up among monsters is cast only from a map without them, further on
        legs = tripplan.trip(self.p, mid, self.me(), dst, plan_cell, avoid,
                             lambda: reading_of(self, skills=not poisonmap.no_spells(as_bot(self), mid),
                                                cast_from=teleshield.cast_from(as_bot(self), mid, avoid)),
                             above=lambda legs, level: rides_above(self, legs, level)).legs
        if legs is None and teleshield.no_way_on_foot(as_bot(self), avoid):
            return self._plan_legs(mid, dst, goal_cell, avoid)
        if legs is None:
            if travel.gang_exit(mid) is not None:
                raise Stopped(_("{a}: the gang base's way out is in its outer hall, walled off from here - "
                                "walk out yourself and start again", a=atlas.label(mid)))
            raise NoWay(_("no way from {a} to {b} - go there yourself and start again",
                            a=atlas.label(mid), b=atlas.label(dst)))
        zonewalk.aim_back(legs, plan_cell, goal_cell)
        return legs

    def _take_leg(self, leg: dict[str, Any], avoid: set[Any], failed: dict[Any, int]) -> bool:
        """The route's first leg. What failed is left out of the next plan. True: the trip is done."""
        if leg["do"] == "exit":
            self._take_exit(leg, avoid, failed)
        elif leg["do"] == "npc":
            free = rides_free(self)
            # a second try at the NPC chooses with the keys (choose keys): on one player's
            # computer the direct choice closed the menu and the airship never left. Only with
            # the character's menu_keys_retry ticked (off by default).
            keys = failed.get(leg["id"], 0) > 0 and bool(self.p.get("menu_keys_retry", False))
            if not self.ride(leg, keys=keys):
                if free and not rides_free(self):
                    # the free entry was refused (_vip_refused): no fault of this NPC's, so it is
                    # neither counted against it nor left out - the next plan pays its fare
                    return False
                if leg["id"] in rides_too_high(self):
                    avoid.add(leg["id"])     # our level: another try gets the same answer
                    return False
                failed[leg["id"]] = failed.get(leg["id"], 0) + 1
                if failed[leg["id"]] < self.RIDE_TRIES and self.map_id() == leg["map"]:
                    # again before walking the long way round: a walk across several maps
                    # costs minutes, another try at the NPC seconds (a miss is told in BOARD_WAIT)
                    self.log(_("trying the {npc} once more", npc=leg["npc"]))
                    return False
                avoid.add(leg["id"])
                self.log(_("leaving out the {npc} on {map} and planning again",
                           npc=leg["npc"], map=atlas.label(leg["map"])))
        elif leg["do"] == "item":
            if not self.teleport(leg):
                avoid.add(leg["item"])
        elif leg["do"] == "skill":
            self._take_spell(leg, avoid, failed)
        elif leg["do"] == "leave":
            if not self.leave_instance():
                avoid.add("leave")
        else:
            # "map": something moved us off this map on the last stretch - plan again from there
            got = zonewalk.last_stretch(as_bot(self), leg)
            # a walk that gave up ends the trip as before, and is no arrival (travel returns the line)
            self.__dict__["leg_short"] = (self.short_walk_line(leg["map"], (leg["cell"][0], leg["cell"][1]))
                                          if got == "stuck" else "")
            return got != "map"
        return False

    def _take_exit(self, leg: dict[str, Any], avoid: set[Any], failed: dict[Any, int]) -> None:
        """Cross a map exit. An exit this trip already crossed is a loop: left out of the next
        plan; so is one that twice took us to another map than planned (_note_astray). Where an exit
        the map data names no landing for put us is learned (travel.learn_landing)."""
        door: tuple[str, int, int] = ("exit", int(leg["map"]), int(leg["exit"]))
        if leg.get("dest") is not None and door in failed:
            # this trip already went out through this exit and came back round to it: a loop
            # (a landing the map data doesn't name, guessed wrong) - plan without it
            avoid.add(door)
            self.log(_("{map}: the exit to {dest} brought me round in a loop - planning without it",
                       map=atlas.label(leg["map"]), dest=atlas.label(leg["dest"])))
            return
        if self.p.get("remember_exits", False) and door[1:] in travel.wrong_doors():
            # (a plan takes a remembered exit only when there is no way without it)
            self.log(_("{map}: no other way - taking the exit to {dest} again, though it led elsewhere before",
                       map=atlas.label(leg["map"]), dest=atlas.label(leg["dest"])), speak=True)
        homed = poisonmap.walks_homed(self)
        moved = self._moved_otherwise()
        with poisonmap.planned(self, leg):
            self.cross_exit(leg)
        if poisonmap.walks_homed(self) != homed:
            return          # (the beast lost on the way: the stone took us home - no crossing to note)
        if leg.get("dest") is not None and self.map_id() == leg["dest"]:
            failed[door] = 1          # crossed (a try that didn't cross is no loop)
            if travel.forget_door(door[1], door[2]):
                self.log(_("{map}: the exit to {dest} leads there again - forgotten",
                           map=atlas.label(leg["map"]), dest=atlas.label(leg["dest"])))
            at = self.me()
            cell = (at.get("x", 0), at.get("y", 0))
            row = travel.arrival_row(leg["map"], leg["exit"], cell)
            off = travel.wrong_landing(leg["map"], leg["exit"], leg["dest"], cell)
            if off is not None:
                self.log(_("{map}: the exit to {dest} put me at {x},{y}, not at {ax},{ay} as the atlas says "
                           "- please report it: {row}", map=atlas.label(leg["map"]), dest=atlas.label(leg["dest"]),
                           x=int(cell[0]), y=int(cell[1]), ax=int(off[0][0]), ay=int(off[0][1]), row=off[1]))
            elif travel.learn_landing(leg["map"], leg["exit"], leg["dest"], cell):
                self.log(_("learned where the exit from {map} lands on {dest}: {x},{y} - the atlas doesn't "
                           "have it yet, please report it: {row}",
                           map=atlas.label(leg["map"]), dest=atlas.label(leg["dest"]),
                           x=int(cell[0]), y=int(cell[1]), row=row))
        elif leg.get("dest") is not None and self._moved_otherwise() == moved:
            self._note_astray(leg, avoid, failed)
        if leg.get("dest") is None and self.map_id() == leg["map"]:
            failed["gang_exit"] = failed.get("gang_exit", 0) + 1
            if failed["gang_exit"] >= 2:
                avoid.add("gang_exit")
                self.log(_("{map}: walking out through its exit didn't take me out", map=atlas.label(leg["map"])),
                         speak=True)

    def _moved_otherwise(self) -> tuple[int, int, int]:
        """Counts of the moves that are no exit's doing: by hand in a pause (or after a wait, a server
        back), by getting unstuck, by the hearthstone. A walk across which one changed judges no exit."""
        return getattr(self, "pause_moves", 0), getattr(self, "unstuck_moves", 0), self.homed_moves

    def _note_astray(self, leg: dict[str, Any], avoid: set[Any], failed: dict[Any, int]) -> None:
        """The walk for a planned exit didn't end on its destination. Still on its map: it may be tried
        again. On a third map: planned again from there, the same exit could take us to and fro until the
        trip gave up without saying which. Once may be a step aside through another exit; the second time
        in one trip, this one is left out of it."""
        if self.map_id() == leg["map"]:
            return
        got = self.settled_map()
        if got in (leg["map"], leg["dest"]):
            return                  # (read in the middle of the change)
        at, to = int(leg["map"]), int(leg["dest"])
        door = ("exit", at, int(leg["exit"]))
        # the way back from there goes through exits this trip already crossed: no loop of theirs
        for crossed in _noted(failed, "exit"):
            del failed[crossed]
        times = failed[("astray", *door)] = failed.get(("astray", *door), 0) + 1
        x, y = int(leg["stand"][0]), int(leg["stand"][1])
        if times < self.DOOR_ASTRAY:
            self.log(_("{map}: heading for the exit to {dest} at {x},{y}, I ended up on {got} instead",
                       map=atlas.label(at), dest=atlas.label(to), x=x, y=y, got=atlas.label(got)))
            return
        avoid.add(door)
        failed[("astray left", at, to, got)] = 1
        self.log(_("{map}: heading for the exit to {dest} at {x},{y}, I ended up on {got} instead, a second "
                   "time - planning without that exit", map=atlas.label(at), dest=atlas.label(to), x=x, y=y,
                   got=atlas.label(got)), speak=True)
        row = travel.remember_door(at, door[2], got) if self.p.get("remember_exits", False) else ""
        if row:
            self.log(_("remembering that exit for {n} days, so later trips go another way - please report it: {row}",
                       n=int(travel.DOOR_KEPT // 86400), row=row))

    def wait_ride(self, here: int) -> int:
        """Ride it out: on a map the game carries us off by itself (atlas.is_ride), wait for the
        game's own move to another map - not for a time, which only says the ride is due. Nothing
        is pressed and nothing is planned meanwhile. The map we land on, once its reads agree
        (settled_map); a ride that never moves us on in RIDE_WAIT seconds stops the run as it
        stands, rather than guess that it arrived or walk about in the hall.
        A cable car is left through its door as soon as it arrives (ridedoor): walked up to while
        riding, stepped through at the arrival sound - about 10 s before the game would put us out."""
        self.let_go()                 # no walking key stays held across the ride
        self.log(_("on {map}: riding - waiting to arrive", map=atlas.label(here)))
        start = self.clock.time()
        end = start + self.RIDE_WAIT
        cab = _Cab(here, ridedoor.door(here))
        listened = cab.door is not None
        if listened:
            cab.cursor = ridedoor.listen(as_bot(self))
        try:
            while self.clock.time() < end:
                self.sleep(0.5)
                if self.map_id() == here:
                    self._cab_step(cab, start)
                    continue
                landed = self.settled_map()
                if landed == here:
                    continue              # a read taken mid-change: still riding
                me = self.me()            # fresh: the position before the ride means nothing here
                self.log(_("arrived on {map} at {x},{y} - planning the way on from here", map=atlas.label(landed),
                           x=int(me.get("x", 0)), y=int(me.get("y", 0))))
                return landed
        finally:
            if listened:                  # (the door itself is given up after its one try)
                ridedoor.done(as_bot(self))
        self.log(_("still on {map} after {n} seconds - the ride didn't move us on", map=atlas.label(here),
                   n=int(self.RIDE_WAIT)), speak=True)
        raise Stopped(_("the ride from {map} never arrived", map=atlas.label(here)))

    def _cab_step(self, cab: _Cab, start: float) -> None:
        """Still riding a cable car: walk up to its door once, then through it when the arrival
        sound is heard - or once DOOR_AFTER seconds after boarding when no sound can be heard. A walk
        that fails gives the door up: the game puts us out as before."""
        if cab.door is None:
            return
        try:
            if not cab.near:
                cab.near = True
                if cab.wait_at is not None:
                    self._cab_walk((float(cab.wait_at[0]), float(cab.wait_at[1])), False)
                return
            if cab.cursor is not None:
                arrived, cab.cursor = ridedoor.heard(as_bot(self), cab.cursor)
            else:
                arrived = self.clock.time() - start >= ridedoor.DOOR_AFTER
            if not arrived:
                return
            self.log(_("the cable car has arrived - out through its door"))
            door, cab.door = cab.door, None       # one try: a refusal leaves us to the game
            self._cab_walk((float(door[0]), float(door[1])), True)
        except Stopped as e:
            if self.stop_event.is_set() or getattr(e, "final", False):
                raise
            cab.door = None
            self.log(_("couldn't walk to the cable car's door ({why}) - waiting to be put out", why=e))

    def _cab_walk(self, cell: tuple[float, float], door: bool) -> str:
        """A walk in the cabin: a door that refuses is no place to be stuck at - the stuck count never
        reaches the ways out (get_unstuck: another door back where we came from, and the hearthstone
        when the stones box is ticked), and it starts over after."""
        was = getattr(self, "_unsticking", False)
        self._unsticking = True
        try:
            return self.walk_to(cell, map_change=door)
        finally:
            self._unsticking = was
            self.stuck_in_a_row = 0

    def wait_map_change(self, mid: int, seconds: float, interruptible: bool = False) -> bool:
        """Wait to leave map mid. interruptible: a spell with a cast (the Mage's and the Elf's
        teleports), which a hit breaks - then False at once. Nothing else is: a stone, an NPC's
        or a dungeon's way out is no spell (said by a player, 2026-11-25), and giving up at the
        first hit left out a stone that did take us, or a way out the game was taking us through."""
        self.last_hp = self.me().get("hp")       # only a hit from now on counts as an interruption
        end = self.clock.time() + seconds
        while self.clock.time() < end:
            if self.map_id() != mid:
                self.settled_map()
                self.sleep(1.0)
                if getattr(self, "gang_base", None) is not None:
                    rem_map = self.gang_base[0] if isinstance(self.gang_base, tuple) else None
                    if self.map_id() != rem_map:
                        self.gang_base = None
                return True
            if interruptible and self.hit(self.me()):
                return False      # attacked: the cast was interrupted
            self.sleep(0.3)
        return False

    def teleport(self, leg: dict[str, Any]) -> bool:
        """Use a travel item from the bag; choose the destination if it asks; wait to land."""
        mid = self.map_id()
        # the hearthstone under whatever name the profile gives it (the plan names the leg so)
        hearth = str(leg["item"]).lower() == travel.hearth_name(self.p).lower()
        self.log(_("using {item} to go to {map}", item=leg["item"], map=atlas.label(leg["dest"])))
        # stone: plan - a leg of a plan the profile's travel settings made (travel.plan_for_profile: the stones box)
        if hearth and self.p.get("hearthstone_key"):
            self.key(self.p["hearthstone_key"])
        elif not self.use_item(leg["item"]):
            return False
        try:
            choose: list[str] = leg.get("choose") or []
            for pick in choose:
                if not self.wait_dialog(4.0) or self.choose(pick) is None:
                    return False
            ok = self.wait_map_change(mid, self.STONE_WAIT)
            if ok and hearth:
                self.learn_hearth_home()
            if not ok:
                self.log(_("{item} didn't take me anywhere", item=leg["item"]), speak=True)
            return ok
        finally:
            if self.map_id() == mid:
                self.close_dialogs()

    def _take_spell(self, leg: dict[str, Any], avoid: set[Any], failed: dict[Any, int]) -> None:
        """A teleport skill leg; what can't work is left out of the next plan: a place the skill
        can't reach is left out at once, and the whole skill after SPELL_TRIES broken channels.
        Among monsters with no shield left, or broken off behind one: not cast from there (teleshield)."""
        mid = self.map_id()
        if teleshield.unshielded_here(as_bot(self), mid, leg, avoid):
            return              # given up before a step to its casting spot: the trip plans again
        got = self.cast_teleport(leg, or_walk=teleshield.NO_OTHER_WAY not in avoid)
        if got == teleshield.WALK:
            teleshield.go_on_foot(avoid, mid)
        elif got is False:
            avoid.add((leg["skill"], leg["place"]))
        elif got is None:
            key = ("skill", leg["skill"])
            failed[key] = failed.get(key, 0) + 1
            if failed[key] >= self.SPELL_TRIES:
                avoid.add(leg["skill"])
                self.log(_("leaving {skill} out of this trip and planning again", skill=leg["skill"]), speak=True)

    def spell_slot(self, skill: str, *, bind: bool = True) -> tuple[combat.SkillBook, dict[str, Any]] | None:
        """The skill book and key entry, optionally putting the skill on an empty key first.
        None: it can't be cast from a key."""
        sb = self.skillbook or combat.SkillBook(as_bot(self))
        self.skillbook = sb
        try:
            for _try in range(2):
                for page in sorted(sb.slots):
                    for x in sb.slots[page]:
                        if x["name"] == skill:
                            return sb, x
                if not bind or not keyslots.put_skill(as_bot(self), skill):
                    return None
                sb = self.skillbook or combat.SkillBook(as_bot(self))
            return None
        finally:
            keyslots.drop_book_unless_smart(as_bot(self))     # (the caller keeps the one it was given)

    def cast_teleport(self, leg: dict[str, Any], or_walk: bool = True) -> bool | str | None:
        """A teleport skill leg (travel "skill"): out of the safe zone, nothing attacking, off the
        beast, the class's shield up where monsters are (teleshield), open the skill's menu, choose
        the place, and wait for the new map. An unbound teleport opens with Space on its combat
        skills row.
        True: arrived. False: this place or skill can't be used (no MP, not in the menu, not in the
        skills panel) - left out of the trip. None: broken off (a hit during the channel, no menu,
        a window or the panel that wouldn't let the cursor reach the skill): another try after the
        fight. teleshield.WALK (only with or_walk): no shield among monsters, or broken off behind
        it: not cast from here. A teleport is done only when the map changes: nothing says a
        channel broke."""
        skill, place, mid = leg["skill"], leg["place"], self.map_id()
        slot = self.spell_slot(skill, bind=False)
        ready = self._prepare_teleport(skill, mid)
        if ready is not True:
            return ready
        previous_panel = None
        try:
            if slot is None:
                panel = self.ui().get("panel")
                previous_panel = panel if isinstance(panel, int) else 0     # unreadable: the items
                selected = self._select_in_panel(skill)     # before the shield, whose seconds run
                if selected is not True:
                    return selected
            guard = teleshield.before_cast(as_bot(self), skill, self._select_in_panel, or_walk)
            if guard == teleshield.WALK:
                return guard
            key = self._teleport_key(skill, slot, guard)
            if not isinstance(key, str):
                return key
            self.log(_("casting {skill} to {place}", skill=skill, place=place))
            d = self._teleport_menu(key, guard, skill if slot is None else "")
            if d is None:
                if slot is None:
                    self.log(_("{skill} opened no menu from the skills panel (cooling down, or the game ignored "
                               "the key?)", skill=skill), speak=True)
                else:
                    self.log(_("{skill} opened no menu (cooling down, or not enough MP?)", skill=skill))
                return None
            seen = teleskill.menu_places(d.get("top"))
            teleskill.learn(as_bot(self), skill, seen)
            if not any(travel.matches(leg["choose"][0], t) for t in seen):
                self.log(_("{skill} doesn't list {place} for this character", skill=skill, place=place))
                return False
            if self.choose(leg["choose"][0]) is None:
                return False
            if self.wait_map_change(mid, teleskill.CAST + teleskill.LOAD, interruptible=True):
                me = self.me()
                self.log(_("arrived on {map} at {x},{y}", map=atlas.label(self.map_id()),
                           x=int(me.get("x", 0)), y=int(me.get("y", 0))))
                return True
            self.log(_("{skill} was broken off before it ended (something hit us) - fighting first",
                       skill=skill))
            self.fight_back()
            if not (guard and or_walk):
                return None
            self.log(_("{skill} is cast again only from a map without monsters, if that is still shorter",
                       skill=skill), speak=True)
            return teleshield.WALK
        finally:
            if slot is not None:
                slot[0].flip_to(0)
            if self.map_id() == mid:
                self.close_dialogs()
            if isinstance(previous_panel, int) and previous_panel != 4:
                as_bot(self).goto_panel(previous_panel)

    def _teleport_key(self, skill: str, slot: tuple[combat.SkillBook, dict[str, Any]] | None,
                      guard: str) -> str | bool | None:
        """The key that opens the teleport's menu, its skill page turned to or its row under the
        cursor again (the shield may have moved it). Behind a shield, the global cooldown after it is
        waited out and any window closed first, so that the cursor is checked right before the key.
        Not a str: cast_teleport's answer."""
        if guard:
            teleshield.wait_free(as_bot(self))
            self.close_text_box()
            if not self.close_dialogs():
                return None
        if slot is None:
            selected = self._select_in_panel(skill)
            if selected is None and guard:
                selected = self._select_in_panel(skill)     # the shield's seconds run: once more now
            if selected is not True:
                return selected
            return "space"
        sb, x = slot
        if not sb.bring((x["slot"] - 1) // 10):
            return False
        return str(x.get("still") or x["key"])

    def _teleport_menu(self, key: str, guard: str, panel_skill: str) -> dict[str, Any] | None:
        """The teleport's key, and its menu (None: none came). Behind a shield, which wears off
        meanwhile, the key is pressed once more at once rather than the try given up - from the skills
        panel (panel_skill) only with the cursor put and checked on its row again: Space on another
        row would cast that skill."""
        for again, seconds in enumerate((2.0, 4.0) if guard else (4.0,)):
            if again and not (self.close_dialogs()
                              and (not panel_skill or self._select_in_panel(panel_skill) is True)):
                break
            self.key(key)
            d = self.wait_dialog(seconds)
            if d is not None and d.get("top"):
                return d
        return None

    def _select_in_panel(self, skill: str) -> bool | None:
        """The cursor of the combat skills panel (4) onto the skill's row, nothing in the way, and
        checked once more before the key. True: ready. False: the skill isn't in the panel's list.
        None: the list unreadable, a window that won't close, or a cursor that won't stay on the
        row - another try, the place is no worse for it."""
        skills = self.a.json("mem skills")
        if not jsonio.is_object(skills) or not isinstance(skills.get("combat"), list):
            return None                       # an error reply, or no list at all
        rows: list[dict[str, Any]] = skills["combat"]
        row = next((i for i, entry in enumerate(rows) if entry.get("name") == skill), None)
        if row is None:
            return False
        self.close_text_box()                 # the arrow keys and Space would go into it, or into a menu
        if not self.close_dialogs():
            return None
        shown = self.ui()
        if (shown.get("panel") != 4 or shown.get("cursor") != row) and not as_bot(self).panel_cursor(4, row, len(rows)):
            return None
        shown = self.ui()
        if shown.get("panel") != 4 or shown.get("cursor") != row:
            self.log(_("couldn't reach {skill} in the skills panel", skill=skill), speak=True)
            return None
        return True

    def _prepare_teleport(self, skill: str, mid: int) -> bool | None:
        """Reach a castable position, check MP and attackers, and dismount."""
        me = self.me()
        if atlas.in_safe_zone(mid, me["x"], me["y"]):
            spot = travel.cast_spot(mid, (me["x"], me["y"]))
            if spot is None:
                self.log(_("no way out of the safe zone on {map} to cast {skill}", map=atlas.label(mid), skill=skill))
                return False
            self.log(_("walking out of the safe zone to cast {skill}", skill=skill))
            self.walk_to((float(spot[1][0]), float(spot[1][1])))
            me = self.me()
            if self.map_id() != mid or atlas.in_safe_zone(mid, me["x"], me["y"]):
                return None
        mp = self.mp_now(me, self.clock.time())
        need = teleshield.mana_needed(as_bot(self), skill)
        if mp is not None and mp[0] < need * mp[1] and not self.mp_up_to(need):
            self.log(_("not enough MP for {skill} ({mp} of {top}) - going another way",
                       skill=skill, mp=int(mp[0]), top=int(mp[1])))
            return False
        if self.attackers():
            self.fight_back()         # a hit would only break the channel
            if self.attackers():
                return None
        beasts.off(as_bot(self))      # a Swift beast's skills are off
        return True

    def leave_instance(self) -> bool:
        """Leave a dungeon, secret room or event map: the Action menu (W_LOCAL_OPTION) has a
        'leave ...' entry there."""
        mid = self.map_id()
        if travel.gang_exit(mid) is not None:
            return self.leave_here()
        if mid in travel.GANG_AREAS:
            return self._leave_gang_area(mid)
        if mid == travel.HIGHLAND_MAP and self._leave_gang_area(mid):
            return True                     # (a highland's circle; else the Action menu, below)
        if self._open_own_chest(mid):
            return True
        self.log(_("{map}: leaving through the Action menu", map=atlas.label(mid)))
        self.close_dialogs()
        self.key(self.p.get("action_menu_key", "lctrl+enter"))
        if not self.wait_dialog(3.0):
            return False
        if self.choose(r"^\s*leave\s|return to|open the treasure chest and return") is None:
            return False
        self._answer_sure(mid)
        ok = self.wait_map_change(mid, 15)
        if not ok:
            self.close_dialogs()
        return ok

    GANG_AREA_ASKS = 3          # the circle asked this many times (an NPC's menu sometimes doesn't come)

    def _leave_gang_area(self, mid: int) -> bool:
        """Out of a gang's production area (travel.GANG_AREAS) or highland through its Teleportation
        circle: its menu's "Return to Main mansion", then Confirm. True once the map changed (an
        area's half hour ending meanwhile counts too)."""
        self.log(_("{map}: leaving through the {npc}", map=atlas.label(mid), npc=travel.GANG_AREA_EXIT))
        try:
            for attempt in range(self.GANG_AREA_ASKS):
                self.close_dialogs()
                if self.map_id() != mid:
                    return True
                if not self.talk(travel.GANG_AREA_EXIT, travel.GANG_AREA_CIRCLES.get(mid)):
                    if getattr(self, "talk_problem", None) == "not found":
                        break               # nowhere to be found: asking again finds nothing more
                    continue
                self.wait_dialog(3.0)
                if self.choose(travel.GANG_AREA_RETURN) is not None:
                    self._answer_sure(mid)  # "Are you sure you want to Return to Main mansion?"
                    if self.wait_map_change(mid, 10):
                        return True
                if attempt + 1 < self.GANG_AREA_ASKS:
                    self.log(_("the {npc} didn't take us out - asking once more", npc=travel.GANG_AREA_EXIT))
            self.close_dialogs()
            return self.map_id() != mid
        finally:
            self.set_modes()                # talk() left the target key on NPCs

    SURE_WAIT = 2.0             # seconds an "are you sure?" is given to come after the way out was chosen

    def _answer_sure(self, mid: int) -> None:
        """Answer the game's "are you sure?" after a way out was chosen, twice at most. It can come a
        moment after the choice, the menu that asked staying up until then: it is waited for (up to
        SURE_WAIT seconds), not judged on the first menu seen; a second one only when it is there at
        once. Nothing to answer once the map changed."""
        for round_ in range(2):
            end = self.clock.time() + (self.SURE_WAIT if round_ == 0 else 0.0)
            while True:
                if self.map_id() != mid:
                    return
                d = self.dialog()
                if d.get("open") and self.find_entry(d.get("top"), CONFIRM) is not None:
                    break
                if self.clock.time() >= end:
                    return
                self.sleep(0.2)
            self.choose(CONFIRM)

    CHEST_EXIT = r"open the treasure chest and return"

    def _open_own_chest(self, mid: int) -> bool:
        """A cleared team dungeon's way out: our own "Treasure chest belongs to <us>" NPC, whose
        one entry "Open the treasure chest and return" moves us out (the leader's recorded exits
        from silver flying saucer and Nether Cave, 2026-11-18). The Action menu has no such entry
        there: a follower looking for it stopped at the end of Nether Cave and Demon Cave. True
        when the map changed."""
        snap = self.snap()
        me_row: dict[str, Any] = snap.get("self") or {}
        me = " ".join(str(me_row.get("name") or "").split()).lower()
        if not me:
            return False
        want = "treasure chest belongs to " + me
        entities: list[dict[str, Any]] = snap.get("entities") or []
        chest = next((e for e in entities if " ".join(str(e.get("name") or "").split()).lower() == want), None)
        if chest is None:
            return False
        name = str(chest["name"])
        self.log(_("{map}: leaving through our treasure chest", map=atlas.label(mid)))
        if not self.talk(name, (chest["x"], chest["y"])):
            return False
        if self.choose(self.CHEST_EXIT) is None:
            self.close_dialogs()
            return False
        ok = self.wait_map_change(mid, 15)
        if not ok:
            self.close_dialogs()
        return ok

    def leave_here(self) -> bool:
        """Out of the map we can't plan our way out of (a gang base: its exit; a dungeon, secret
        room or event: the Action menu), and no further. True when the map changed."""
        mid = self.map_id()
        me = self.me()
        legs, _cost = travel.way_out(mid, (me.get("x", 0), me.get("y", 0)))
        if not legs:
            if travel.gang_exit(mid) is not None:
                self.log(_("{map}: the gang base's way out is in its outer hall, walled off from here",
                           map=atlas.label(mid)), speak=True)
            return False
        if legs[0]["do"] == "leave":
            return self.leave_instance()
        self._take_leg_noting(legs[0], set(), {})
        return self.map_id() != mid

    def cross_exit(self, leg: dict[str, Any]) -> None:
        """Walk into a map exit, pushing off the edge if walking onto it isn't enough. Never an
        unplanned step into a poisoned map with nothing protecting us there (engine/poisonmap)."""
        mid = leg["map"]
        if poisonmap.barred(as_bot(self), leg):
            self.log(_("not going into {zone}: nothing protects us there", zone=atlas.name(leg["dest"])))
            return
        if leg.get("dest") is None:
            self.log(_("{map}: walking out of the gang base", map=atlas.label(mid)))
        else:
            self.log(_("{map}: heading for the exit to {dest}", map=atlas.label(mid), dest=atlas.label(leg["dest"])))
        if self.walk_to(tuple(leg["stand"]), map_change=True) != "map":
            edge = atlas.edge_direction(mid, leg["rect"])
            if edge:
                k = self.move_key(edge)
                self.hold(k)
                try:
                    for _i in range(75):
                        self.clock.wait(self.stop_event, 0.04)
                        self.check()
                        if self.map_id() != mid:
                            break
                finally:
                    self.let_go(k)
            elif not self._step_on_again(mid, (int(leg["stand"][0]), int(leg["stand"][1]))):
                self.sleep(2.0)
        self.sleep(1.0)

    def _step_on_again(self, mid: int, stand: tuple[int, int]) -> bool:
        """An exit inside the map takes us through only as we step onto it, so standing on it
        does nothing: step off and back on. (Loki Union, where the bot once stood re-planning every
        4 s, is an airship's flight hall: travel now waits there instead, see wait_ride.) True
        when it moved."""
        try:
            m = atlas.model(mid)
        except Exception as e:
            note_failure(self, "stepping onto an exit", e)
            return False
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            cell = (stand[0] + dx, stand[1] + dy)
            if m.ok(*cell):
                if self.walk_to(cell, map_change=True) == "map":
                    return True
                self.walk_to(stand, map_change=True)
                return True
        return False

    def go(self, dst: int, cell: tuple[float, float] | None = None, npc: str | None = None, talk: bool = False) -> None:
        """The walking assistant: to map dst (a cell on it, or up to the NPC named npc, standing
        near cell) the shortest way, riding the fastest Swift fusion beast the whole way - through
        towns and through monster ground alike - and never stopping to fight: a Swift beast can't
        use skills, and it outruns what it passes. Potions still keep HP up. talk: open the NPC's
        menu on arrival (the player chooses from it). A cell in a danger zone is walked into only
        protected (engine/zonewalk)."""
        was = self.walk_only
        self.walk_only = True
        try:
            swift = [r for r in beasts.owned_again(as_bot(self)) if r.get("kind") == "swift"]
            if not swift:
                self.log(_("no Swift fusion beast on this character - walking on foot"), speak=True)
            # the trip plans to the cell only when there is no NPC to go up to: the window's preview
            # plans to the same goal (tripplan.go_goal, entrance_goal)
            if getattr(self, "home_errand", False) and poisonmap.stays_out(as_bot(self), dst):
                poisonmap.home_at_the_door(as_bot(self))    # (never into the poison for a message, as `come`)
            elif npc:
                self.travel(dst, tripplan.go_goal(cell, npc))
                found = self.approach(npc, cell)
                if found is None:
                    raise Stopped(_("couldn't get to {npc}", npc=npc))
                _at_npc(self, npc, found, cell, talk)
            else:
                with zonewalk.aim(as_bot(self), dst, cell) as way:
                    short = self.travel(dst, tripplan.go_goal(cell, npc))
                if getattr(self, "home_errand", False) and poisonmap.stays_out(as_bot(self), dst):
                    poisonmap.home_at_the_door(as_bot(self))     # (the talent went off on the way)
                    return
                said = way.line if way else ""          # (a cell in a zone: where we ended, and why)
                if short:
                    if said:
                        self.log(said, speak=True)      # (inside a zone all the same: said first)
                    self.walk_gave_up(short)
                else:
                    self.log(said or _("arrived on {map}", map=atlas.label(dst)), speak=True)
        finally:
            self.walk_only = was

    def go_dungeon(self, entry: dict[str, Any], talk: bool = False) -> None:
        """The walking assistant to a dungeon's entrance (an entry from dungeons.entrances()). With
        its cell known, that is go() to its NPC. Where the game's files only mark several entrances
        on the map, walk to each marked spot until the game shows this dungeon's circle, remember
        where it stands, and go up to it."""
        if entry.get("at"):
            return self.go(entry["map"], tuple(entry["at"]), entry["npc"], talk)
        was = self.walk_only
        self.walk_only = True
        try:
            if not [r for r in beasts.owned_again(as_bot(self)) if r.get("kind") == "swift"]:
                self.log(_("no Swift fusion beast on this character - walking on foot"), speak=True)
            mid, goal = tripplan.entrance_goal(entry)       # (the map alone: the walk looks for the circle there)
            self.travel(mid, goal)
            m = atlas.model(mid)

            circles: set[str] = set()   # other circles passed, named if none of them is this one

            def seen(_me: Any = None) -> dict[str, Any] | None:
                return self._entrance_in_sight(entry, circles)

            npc = seen()
            todo = [tuple(s[:2]) for s in entry.get("spots", [])]
            if not npc and todo:
                self.log(_("looking for the {name} circle at the {n} entrances marked on {map}",
                           name=entry["name"], n=len(todo), map=atlas.label(mid)))
            unreached = ""              # a marked entrance our walk gave up on: nothing is known of it
            while npc is None and todo:
                me = self.me()
                spot = min(todo, key=lambda c: math.hypot(c[0] - me["x"], c[1] - me["y"]))
                todo.remove(spot)
                cell = spot if m.ok(*spot) else m.nearest_walkable(spot[0], spot[1], 10)
                if not cell:
                    continue
                def near_entrance(_me: Any) -> bool:
                    return seen() is not None
                walked = self.walk_to(cell, near=near_entrance)
                if self.map_id() != mid:
                    raise Stopped(_("left {map} while looking for the {name} circle", map=atlas.label(mid),
                                    name=entry["name"]))
                npc = seen()
                if npc is None and walked == "stuck":
                    unreached = self.short_walk_line(mid, (cell[0], cell[1]))
            if npc is None:
                if circles:
                    self.log(_("circles seen on {map}: {names}", map=atlas.label(mid),
                               names=", ".join(sorted(circles))))
                if unreached:           # "none of them" would be untrue of one never reached
                    raise Stopped(unreached)
                raise Stopped(_("none of the entrances marked on {map} is the {name} circle",
                                map=atlas.label(mid), name=entry["name"]))
            if dungeons.learn(entry, npc["name"], npc["x"], npc["y"]):
                self.log(_("found it: {npc} at {x},{y} - remembered", npc=npc["name"], x=int(npc["x"]),
                           y=int(npc["y"])))
            else:
                self.log(_("found it: {npc} at {x},{y} - but couldn't save it for next time", npc=npc["name"],
                           x=int(npc["x"]), y=int(npc["y"])))
            at = (int(round(npc["x"])), int(round(npc["y"])))
            found = self.approach(npc["name"], at)
            if found is None:
                raise Stopped(_("couldn't get to {npc}", npc=npc["name"]))
            _at_npc(self, npc["name"], found, at, talk)
        finally:
            self.walk_only = was

    def _entrance_in_sight(self, entry: dict[str, Any], circles: set[str]) -> dict[str, Any] | None:
        """The dungeon's circle if the game shows it; every other circle in sight goes into circles."""
        found = None
        for e in self.snap()["entities"]:
            name = e.get("name") or ""
            if e.get("id", 0) >= 0:
                continue
            if dungeons.is_entrance(entry, name):
                found = found or e
            elif "circle" in name.lower():
                circles.add(name)
        return found

    def ride(self, leg: dict[str, Any], keys: bool = False) -> bool:
        """Talk to a transport NPC, choose the destination, confirm, and wait to be moved. keys:
        choose with the keys (choose keys), for a second try."""
        mid = leg["map"]
        self.log(_("{map}: taking the {npc} to {dest}", map=atlas.label(mid), npc=leg["npc"],
                   dest=atlas.label(leg["dest"])))
        # Transport NPCs answer the target keys only in NPC mode: switch before looking for it,
        # and put back whatever mode was on before (not the profile's, which the player may have
        # changed by hand) once the menu is done with - boarded, refused or not found alike.
        was = self.target_mode_now()
        if not self.set_target_mode(self.NPC_MODE):
            self.log(_("couldn't switch the target key to NPCs"), speak=True)
        from .. import chores          # chores uses the town errands, which use the whole Bot
        since = chores.said_mark(as_bot(self))
        try:
            if self._ride(leg, mid, keys):
                return True
            said = chores.said_since(as_bot(self), since)
            self._level_refusal(leg, said)
            if said:
                self.log(_("the game said: {lines}", lines=" / ".join(said[-3:])))
            return False
        finally:
            if self.map_id() == mid:
                self.close_dialogs()
            # V only: on a ride map this presses no walking key and plans nothing
            self.set_target_mode(was if was is not None else self.p.get("target_mode", 2))

    def target_mode_now(self) -> int | None:
        """The game's target mode right now (TARGET_MODES index), or None when it can't be read."""
        m = self.a.json("mem modes")
        mode = m.get("target") if jsonio.is_object(m) else None
        return mode if isinstance(mode, int) else None

    def _menu_has(self, pattern: str) -> bool:
        """The open menu has an entry like pattern."""
        top = self.dialog().get("top")
        return bool(top) and self.find_entry(top, pattern) is not None

    def _ride_row(self, leg: dict[str, Any], i: int, pick: str) -> str:
        """The row to choose at step i of a ride's menu: the leg's own, or an airship's other row
        (travel.ride_other) when the menu hasn't that one and has the other."""
        other: list[str] = leg.get("choose_else") or []
        if i < len(other) and not self._menu_has(pick) and self._menu_has(other[i]):
            return other[i]
        return pick

    def _ride(self, leg: dict[str, Any], mid: int, keys: bool = False) -> bool:
        if not self.talk(leg["npc"], leg.get("at"), leg.get("stand")):
            return False
        choose = leg["choose"]
        steps: list[str] = choose if jsonio.is_array(choose) else [choose]
        for i, pick in enumerate(steps):
            if i and not self.wait_dialog(3.0):
                self.log(_("the {npc}'s next menu didn't open", npc=leg["npc"]), speak=True)
                return False
            row = self._ride_row(leg, i, pick)
            if (self.choose(row, keys=True) if keys else self.choose(row)) is None:
                return False
        # Some menus ask again (pay? sure?): accept that, never anything else.
        for _i in range(3):
            if self.map_id() != mid:
                break
            d = self.dialog()
            if d["open"] == 0:
                break
            if self.find_entry(d["top"], CONFIRM) is None:
                self.note_dialog(d, "after choosing, no confirm entry")
                self.log(_("the {npc} said no - see logs\\dialogs.log", npc=leg["npc"]), speak=True)
                self.close_dialogs()
                if leg.get("vip"):
                    self._vip_missed(leg)
                return False
            self.choose(CONFIRM)
        return self._boarded(leg, mid)

    def _boarded(self, leg: dict[str, Any], mid: int) -> bool:
        """After the ride was chosen: True once the game has moved us (and the vehicle has carried
        us on). A miss is told BOARD_WAIT seconds after the choice when no menu is up any more,
        instead of 15 s every time (15 s at most while a menu stays up)."""
        start = self.clock.time()
        end = start + 15
        while self.clock.time() < end:
            if self.map_id() != mid:
                here = self.settled_map()
                if here == mid:
                    continue
                self.log(_("now on {map}", map=atlas.label(here)))
                if atlas.is_ride(here):
                    # The vehicle carries us itself (a cable car puts us out about 22 s after
                    # boarding - its door lets us out at its arrival sound, 10 s sooner: wait_ride;
                    # an airship's flight hall after about 25 s). No walking plan there.
                    self.wait_ride(here)
                else:
                    self.sleep(1.0)
                return True
            if self.clock.time() - start >= self.BOARD_WAIT and not self.dialog().get("open"):
                break                   # no menu and still here: the game didn't take us
            self.sleep(0.3)
        if leg.get("vip"):
            self._vip_missed(leg)
        else:
            self.log(_("the {npc} didn't take me anywhere", npc=leg["npc"]), speak=True)
        self.close_dialogs()
        return False

    def _level_refusal(self, leg: dict[str, Any], said: list[str]) -> None:
        """A ride that didn't work: when the game said it needs a higher level, it is left out for
        the rest of the run (rides_too_high), and said once."""
        m = next((m for line in said for m in [LEVEL_REFUSAL.search(line)] if m), None)
        if m is None:
            return
        need = int(m.group(1))
        rides_too_high(self)[leg["id"]] = need
        say_too_high(self, leg, need)

    VIP_MISSES = 2        # free rides of one NPC that came to nothing before the VIP is taken as gone

    def _vip_missed(self, leg: dict[str, Any]) -> None:
        """The free entry was chosen and no ride came of it. Once may be the game ignoring the
        choice (on one player's computer menu choices often did nothing): that NPC is tried once
        more, as any failed ride is (with the keys when menu_keys_retry is ticked). VIP_MISSES of
        them and the VIP is taken as gone (_vip_refused) - it used to be at the first, and the run
        then took the fare on every ride and dropped every airship under 1000 arnebia."""
        misses: dict[Any, int] = self.__dict__.setdefault("vip_misses", {})
        misses[leg["id"]] = misses.get(leg["id"], 0) + 1
        if misses[leg["id"]] >= self.VIP_MISSES:
            self._vip_refused(leg)
        else:
            self.log(_("the {npc} didn't take me for free", npc=leg["npc"]))

    def _vip_refused(self, leg: dict[str, Any]) -> None:
        """The menu's free entry for VIPs was chosen and no ride came of it: the profile says VIP
        and the game doesn't (it ran out, or the box was ticked for another character). Say so,
        and for the rest of this run plan every ride at its fare (rides_free) - without this the
        free entry was tried again, the NPC left out, and the trip walked the long way round.
        Told by what happened, not by the game's words: those change with its language."""
        self.vip_refused = True
        self.log(_("the {npc} didn't take me for free - check that your VIP is still active. "
                   "Paying the fares for the rest of this run", npc=leg["npc"]), speak=True)
