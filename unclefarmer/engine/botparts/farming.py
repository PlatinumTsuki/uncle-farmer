"""Farming a map, the day's drop time, and ending a run (safe spot, end place, restock).

Part of the Bot class (engine/bot.py), which puts these mixins together; methods call each other
through self whatever part they live in.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field as dc_field
from typing import Any

from ... import atlas, dangerzones, travel
from ...atlaslib import MapModel, cell_on
from ...settings import PK_MODES, TARGET_MODES
from ...i18n import _
from ... import stats
from .. import (beasts, bosses, bosszone, chesthunt, chests, corpses, dungeonday, dungeonhold, freewalk, gearthrow, hazards,
               keyslots, pets, poisonmap, refusals, restarts, secretroom, smith, teamhunt, teamlead, watchdog, xpcard, zonefarm)
from .base import (MOVE_SHOT_REACH, DayOver, DropSpent, GameLost, LosingFight, Respawned, Stopped, WrongCharacter,
                   snap_map)
from .parts import as_bot, EndPlace, Parts


def _tell_stale_zones(b: Any, map_id: int) -> None:
    """The map table no longer matches a danger zone of dangerzones.ZONES (a game update moved it):
    the zone is ignored, which is said once a run for each one."""
    zones = dangerzones.for_map(map_id)
    if not zones:
        return
    try:
        stale = atlas.model(map_id).zone_stale
    except KeyError:
        return
    for name in stale:
        if (map_id, name) not in b.told_stale_zones:
            b.told_stale_zones.add((map_id, name))
            b.log(_("the {zone} data doesn't match {map}: ignoring it", zone=name, map=atlas.name(map_id)),
                  speak=True)


WHOLE_MAP = 1000        # a random cell's reach in steps, wider than any map


def _near(lo: int, hi: int, at: int, radius: int) -> tuple[int, int]:
    """The span [lo, hi] narrowed to radius around `at` - all of it when `at` stands further out
    than that. Standing outside the area (a walk that left it, or an area that is a small corner
    of the map) must not invert the range: random.randint(low, high) raises on that, and a patrol
    is no reason to stop a run."""
    low, high = max(lo, at - radius), min(hi, at + radius)
    return (lo, hi) if low > high else (low, high)


def _square(map_id: int, at: dict[str, Any], half: float) -> tuple[float, float, float, float] | None:
    """The square of the map within half steps of at, cut to the map's edges (x0, y0, x1, y1);
    None (the whole map) when the map data has no size for it."""
    info = atlas.maps().get(int(map_id)) or {}
    w, h = info.get("w"), info.get("h")
    if not isinstance(w, int) or not isinstance(h, int) or w < 1 or h < 1:
        return None
    x, y = float(at["x"]), float(at["y"])
    x0, y0, x1, y1 = max(1.0, x - half), max(1.0, y - half), min(float(w), x + half), min(float(h), y + half)
    return (x0, y0, x1, y1) if x0 <= x1 and y0 <= y1 else None     # (standing off the map's edges)


@dataclass
class _Away:
    """A wait away from a boss, farming (FarmingMixin.farm_away): the map, where we came onto it, the
    farm's only and skip names, the map's boss zones, the most max HP a monster may have, and how
    far from where we came in the wait goes (leash steps; area: the square of the map it patrols)."""
    dest: int
    came_in: dict[str, Any]
    only: str | None
    skip: str | None
    most_hp: float
    leash: float = 40.0
    area: tuple[float, float, float, float] | None = None
    over: Callable[[], bool] = lambda: False     # the wait is up, or the farm over
    avoid: list[tuple[float, float, float, float]] = dc_field(default_factory=lambda: [])
    too_strong: set[str] = dc_field(default_factory=lambda: set[str]())


class FarmingMixin(Parts):
    restocked_once: bool
    farmed: bool
    bag_start: dict[int | str, int] | None
    said_drop: bool
    said_level: bool
    said_level_inside: bool
    in_instance: bool = False     # farm(instance=True) sets these for its own run
    pack_min: int = 3
    drop_free: bool = False       # this farm's map spends no drop time (dungeonhold.spends_no_drop)
    MODE_WAIT = 0.3       # seconds a mode key's press has to show in the game's modes
    MODE_LOOK = 0.05      # ... looked at this often
    # A mode the game didn't take is tried again while farming: just after logging in (a lost game
    # opened again), the PK key changed nothing for 7 presses while the target key worked, and the
    # same key set the mode at once three minutes later (seen live, 2026-11-22).
    MODE_RETRY = 30.0     # seconds before the next try
    MODE_RETRIES = 5      # ... and no more tries than this in a run
    modes_retry_at: float | None = None   # when to try the modes again; None: nothing to try
    modes_retries: int = 0

    def set_modes(self) -> None:
        """Press the mode keys until the game's PK mode and target mode are the profile's. "Leave the PK
        mode as it is" (set_modes off) leaves only the PK mode: the target keys must still pick enemies,
        which talking to an NPC (the bot puts the keys on NPCs itself) would otherwise leave undone."""
        p = self.p
        m = self.a.json("mem modes")
        if "error" in m:
            self.log(_("can't read the game's modes ({why}) - not changing them", why=m["error"]))
            return
        jobs = [("target", p["target_mode_key"], p["target_mode"], TARGET_MODES, len(TARGET_MODES))]
        if p.get("set_modes", True):
            jobs.insert(0, ("pk", p["pk_key"], p["pk_mode"], PK_MODES, len(PK_MODES)))
        missed = False
        for field, key, want, names, size in jobs:
            if field not in m or m[field] == want:
                continue
            if field == "pk" and m.get("pk_locked"):
                self.log(_("the PK mode is locked here - leaving it as {mode}", mode=names[m[field]]))
                continue
            for _press in range(size + 1):
                self.key(key)
                m = self._modes_after(field, m.get(field))
                if m.get(field) == want:
                    self.log(_("mode set: {mode}", mode=names[want]))
                    break
            else:
                missed = True
                if not self.modes_retries:    # said once; the tries again are quiet
                    self.log(_("couldn't set the mode to {mode} with the {key} key", mode=names[want], key=key),
                             speak=True)
        self._mode_retry(missed)

    def _mode_retry(self, missed: bool) -> None:
        """After set_modes: a mode the game didn't take is tried again MODE_RETRY seconds later, up to
        MODE_RETRIES times a run; once every mode is right, nothing more is tried."""
        if not missed:
            self.modes_retry_at = None
            self.modes_retries = 0
            return
        if self.modes_retries >= self.MODE_RETRIES:
            self.modes_retry_at = None
            self.log(_("the game still won't change its mode - farming on in the mode it has"))
            return
        self.modes_retries += 1
        self.modes_retry_at = self.clock.time() + self.MODE_RETRY

    def modes_again(self) -> None:
        """Between fights: the modes tried again once their time has come (_mode_retry)."""
        at = self.modes_retry_at
        if at is not None and self.clock.time() >= at:
            self.modes_retry_at = None
            self.set_modes()

    def _modes_after(self, field: str, was: object) -> dict[str, Any]:
        """The game's modes once a press of a mode key shows in them, looked at every MODE_LOOK
        seconds for MODE_WAIT at most. A fixed 0.3 s after every press made three presses (from
        "NPCs", where talking to a dungeon's entrance leaves the target key, round to "enemies")
        the first second of a cave's 15 minutes."""
        m: dict[str, Any] = {}
        for _look in range(max(1, round(self.MODE_WAIT / self.MODE_LOOK))):
            self.sleep(self.MODE_LOOK)
            m = self.a.json("mem modes")
            if m.get(field) != was:
                break
        return m

    def farm(self, map_id: int, area: Sequence[float] | None = None, minutes: float = 0, kills: int = 0, only: str = "", skip: str = "", patrol: str = "random",
             avoid_elites: bool = False, avoid_bosses: bool = False, until: Callable[[], bool] | None = None,
             instance: bool = False, pack: int | None = None, chase: int | None = None,
             nogo: Sequence[Sequence[float]] = (), points: Sequence[Sequence[int]] = ()) -> None:
        """Farm a map until minutes or kills are reached (0 = no limit) or until() is true.
        nogo: the player's circles (x, y, radius) on this map: no monster in them is looked for
        (one that attacks us is still fought) and the patrol never heads into them. points: with
        patrol "points", the player's own patrol cells, gone round in order.
        instance: a dungeon we are standing in (engine/dungeon.py) - its visit can't be left and
        taken up again, so no trip out (restocking, a full bag, the secret room), no resting
        (potions instead: the timer runs), and being moved off the map ends it. pack: area skills
        from this many monsters close together (else 3). chase: on a patrol loop, chase what is
        within this many walking steps (else the profile's chase_range). avoid_bosses: keep out of
        the map's boss zones all along, not only while a boss is around (engine/bosszone.py)."""
        map_id = int(map_id)
        if not instance and self.map_id() == map_id and dungeonhold.kept(map_id) == "dungeon":
            instance = True       # standing in a dungeon: no trip out for the bag, supplies or drop time
        # a map poisoned all over: protected, or refused (FarmRefused) before anything moves
        poisonmap.start(as_bot(self), map_id, instance)
        if not self.restocked_once and not instance and not restarts.put_off(as_bot(self), fresh=True):
            # Before setting out: only what is down to its min (a full top-up of everything under
            # its stock made a trip to town for 199 potions of 200). (Not with the server restarting
            # within minutes: the farm's own checks restock once it is back.)
            self.restocked_once = True
            self.restock_now()
        if getattr(self, "bag_start", None) is None:
            from .. import town
            town.note_bag_start(as_bot(self))   # what was ours before the run: never sold or stored
        gearthrow.note_start(as_bot(self))       # and its equipment, piece by piece: never thrown
        self._no_farm_without_potions(map_id, instance)
        # What the farm sets for itself before its loop: a death, a stop or a trip that fails on the way
        # (the travel below) must not leave them set for what the run does next (after-farming lists,
        # on_stop blocks, tools: restock_on_the_way, the experience card, the fight-back rules).
        held_run, held_filter = getattr(self, "on_farm_run", False), getattr(self, "farm_filter", None)
        held_no_go, held_on = getattr(self, "spot_no_go", []), getattr(self, "farming_on", None)
        held_inside, held_pack = getattr(self, "in_instance", False), getattr(self, "pack_min", 3)
        held_timing, held_zone = getattr(self, "timing", None), self.boss_zone
        held_free = getattr(self, "drop_free", False)
        try:
            # a confirmed dungeon spends no drop time: this farm is held to neither it nor the daily stop
            self.drop_free = dungeonhold.spends_no_drop(map_id)
            if not instance:
                self.on_farm_run = True       # travel checks the restock rules on the way (restock_on_the_way)
                self.travel(map_id)
            # only a run that got to its map closes the game or the PC when it ends (waiting at a
            # poisoned map's door, not yet)
            self.farmed = self.farmed or not poisonmap.waiting_to_go_in(as_bot(self))
            area = list(area) if area else atlas.monster_area(map_id)
            avoid = self._farm_avoid(map_id, avoid_elites)
            # (it puts the boss zones in avoid, and takes them out, as bosses come and go)
            self.boss_zone = bosszone.BossZone(as_bot(self), map_id, avoid, area=area,
                                               always=bosszone.always_shut(map_id, avoid_bosses, instance))
            loop = atlas.patrol_loop(map_id, patrol) if patrol in ("full", "quick", "short") else None
            drawn = loop          # (as drawn, through a danger zone: the patrol while we farm it)
            if loop and dangerzones.for_map(map_id):
                loop = ground_loop(map_id, loop)
            if patrol == "points" and points:
                loop, drawn = self._point_loops(map_id, points)
            self.spot_no_go = [(float(c[0]), float(c[1]), float(c[2])) for c in nogo]
            # On a patrol loop, only what is within chase_range walking steps is chased: the loop
            # passes near the rest (a short loop keeps nearly the whole map that close). Wandering at
            # random, the nearest is taken however far.
            steps = chase or self.p.get("chase_range", 40)
            chase = steps if loop else None
            self.farm_filter = (area, only, skip, avoid)
            self.farm_top_hp = 0          # what this farm fights, for a wait away from a boss (farm_away)
            if self.timing is None:
                self.timing = {"_since": self.clock.time(), "_kills": self.kills, "_contribution": self.contribution_now()}
            start, start_kills = self.clock.time(), self.kills
            self.log(_("farming {map}", map=atlas.label(map_id)))
            _tell_stale_zones(self, map_id)
            hazards.announce(as_bot(self), map_id)
            if not instance:
                self._say_moving_attack()
            self.set_modes()
            self.modes_done = True
            refusals.start(as_bot(self))     # the game's "out of range" sound: stop pressing, take the nearest

            def done():
                if minutes and (self.clock.time() - start) / 60.0 >= minutes:
                    return True
                if kills and self.kills - start_kills >= kills:
                    return True
                return bool(until and until())

            def sighted(_me: dict[str, Any]) -> bool:
                snap = self.snap()
                return (self._look_at_boss_zone(snap)
                        or hazards.must_leave(as_bot(self), snap) or poisonmap.due_now(as_bot(self))
                        or teamhunt.interrupt_patrol(as_bot(self), snap) or self._boss_stops_walk(snap)
                        or bool(self.targets(snap, area, only, skip, avoid, limit=chase))
                        or self._chest_stops_walk(snap, map_id))

            last_supply_check = self.clock.time()
            was = (self.in_instance, self.pack_min)
            self.in_instance, self.pack_min = instance, int(pack or 3)
            self.farming_on = None if instance else map_id      # where a lost fight may flee from (may_flee)
            watchdog.start(as_bot(self), map_id)
            tally = self._farm_begins(map_id, instance)
        except BaseException:
            self.on_farm_run, self.farm_filter, self.spot_no_go = held_run, held_filter, held_no_go
            self.farming_on, self.in_instance, self.pack_min = held_on, held_inside, held_pack
            self.timing = held_timing      # (a timing it started counts no phase outside a farm)
            self.boss_zone = held_zone
            self.drop_free = held_free
            poisonmap.end(as_bot(self))
            raise
        try:
            farmed_map = None if instance else map_id
            with hazards.around_farm(as_bot(self), farmed_map, drawn), \
                    poisonmap.around_farm(as_bot(self), farmed_map, loop):
                gone = self._farm_loop_or_potions(
                    map_id, area, only, skip, avoid, loop, chase, done, sighted, last_supply_check)
        finally:
            self._farm_ends(tally)
            self.farming_on = None
            self.on_farm_run = False
            self.in_instance, self.pack_min = was
            self.drop_free = held_free       # (before _farm_over: its practice spends drop time)
            self.farm_filter = None
            self.boss_zone = None
            self.spot_no_go = []
            self.timing_report(final=True)
            self.timing = None
        self._farm_over(map_id, gone)

    def _say_moving_attack(self) -> None:
        """Once a farm, with "Attack while moving" ticked: one that fights from close by has no shots
        on the way, and must hear why."""
        if not self.p.get("shoot_while_walking", False):
            return
        if self.reach() >= MOVE_SHOT_REACH:
            self.log(_("shooting monsters in reach on the way to the next one"))
        elif not freewalk.refused(as_bot(self)):      # (just said to be off: not "on" right after)
            self.log(_("attack while moving is on: a character that fights from close by still stops at each monster"))

    def _still_out_of_potions(self, map_id: int, instance: bool) -> None:
        """A run carried on after a cut during potion practice (had_potions): with the bag still
        without them, it practises and ends from where it is, not after walking back to its farm."""
        kinds: list[str] = getattr(self, "practising_without", [])
        if instance or not kinds or self._potions_stopped or not self.p.get("stop_when_out_of_potions", True):
            return
        if restarts.holding(as_bot(self)) is not None:
            return                  # (no restock was made yet: the farm's own checks do once it is back)
        if not self.p.get("mp_use", True):
            kinds = [k for k in kinds if k != "mp"]      # (MP potions turned off since)
        self._potion_cache()                     # read the bag now: stock is what was last read
        kind = next((k for k in kinds if self.potion_stock(k) == 0), None)
        if kind is None:
            return                               # there are some again: farm on
        if kind == "hp" and self._heal_goes_on_again():
            return                               # a healer with blue potions again farms on
        self._potions_stopped = True
        gone = Stopped(_("out of {kind} potions - stopping", kind=_("red") if kind == "hp" else _("blue")),
                       final=True)
        if not self.p.get("practise_when_out_of_potions", False):
            raise gone
        gone.practise = kind
        self._farm_over(map_id, gone)

    def _no_farm_without_potions(self, map_id: int, instance: bool) -> None:
        """_still_out_of_potions, letting go of a poisoned map's farm when it ends the run."""
        try:
            self._still_out_of_potions(map_id, instance)
        except BaseException:
            poisonmap.end(as_bot(self))
            raise

    def _farm_loop_or_potions(
            self, map_id: int, area: Sequence[float] | None, only: str, skip: str,
            avoid: list[tuple[float, float, float, float]], loop: list[tuple[int, int]] | None,
            chase: float | None, done: Callable[[], bool], sighted: Callable[[dict[str, Any]], bool],
            last_supply_check: float) -> Stopped | None:
        """The farm loop. A stop for want of potions with practice in the secret room wanted first
        is given back instead of raised, so that the farm is over before we leave for it."""
        try:
            self._farm_loop(map_id, area, only, skip, avoid, loop, chase, done, sighted, last_supply_check)
        except Stopped as e:
            if not getattr(e, "practise", ""):
                raise
            return e
        return None

    def _farm_over(self, map_id: int, gone: Stopped | None) -> None:
        """The farm is over. gone: out of potions - practise first, then the run ends as for any
        potion stop (on_stop, the end place...)."""
        if gone is None:
            self.log(_("finished farming {map}", map=atlas.label(map_id)))
            return
        self.farm_over_at = self.clock.time()     # (the line's farmed minutes stop here: script.position)
        if not dungeonday.over(as_bot(self)):     # (practising spends drop time)
            # (also after a dungeon's farm, which the daily stop didn't hold)
            with dungeonday.armed(as_bot(self)):
                self._practise_instead(gone.practise)
        raise gone

    def _practise_instead(self, kind: str) -> None:
        """Out of potions: practise in the secret room, which needs none, before the run ends. A
        death on the way or in there is tried again, twice at most; a visit that can't be made is
        told and left, so that nothing ever farms on without potions. A stop of its own (Stop, the
        daily stop, home or come) takes the potion stop's place."""
        from .. import chores          # chores uses the town errands, which use the whole Bot
        self.practising_without = [kind]      # kept in the run's place: a run carried on stops again
        self.log(_("out of potions - practising in the secret room instead"), speak=True)
        with stats.doing(self, "secret_room"):
            for _try in range(3):
                try:
                    as_bot(self).defend()
                    chores.practise_for_potions(as_bot(self))
                    return
                except Respawned:
                    self.log(_("died on the way to the secret room or in it"))
                except Stopped as e:
                    if secretroom.ends_the_run(as_bot(self), e):
                        raise
                    self.log(_("couldn't practise in the secret room: {why}", why=e), speak=True)
                    return

    @staticmethod
    def _farm_avoid(map_id: int, elites: bool) -> list[tuple[float, float, float, float]]:
        """The map's elite zones, when the plan keeps out of them: those its boss shares with elites
        too (one label for both, which counts as a boss zone). The boss zones: engine/bosszone.py."""
        if not elites:
            return []
        shared = [z for z in atlas.zones(map_id, ("boss",)) if bosszone.ELITES in z.get("label", "")]
        return [z["rect"] for z in [*atlas.zones(map_id, ("elite",)), *shared]]

    boss_zone: bosszone.BossZone | None = None    # the farm's, while it lasts

    def _look_at_boss_zone(self, snap: dict[str, Any]) -> bool:
        """True when a boss has just shut the map's boss zone: a walk may be on its way into it."""
        return self.boss_zone is not None and self.boss_zone.look(snap)

    def _farm_begins(self, map_id: int, instance: bool) -> Any:
        """A farm sets out: the results count this map from now (Tally.on_map, returned for the
        end), and outside a dungeon the team we lead hears requests and takes the waiting ones."""
        if not instance:
            teamlead.start_farm(as_bot(self))
        tally = getattr(self, "tally", None)
        if tally is not None:
            tally.settle(self, quiet=True)    # what came before is not this map's
            tally.on_map(map_id)          # the results, map by map (last: nothing after it can fail)
        self.walk_count = freewalk.count(as_bot(self), map_id)
        return tally

    def _farm_ends(self, tally: Any) -> None:
        """The farm is over: its last reading (the kill that ended it) still counts for its map,
        then the map is closed. A reading that fails here (a stop, a lost game) leaves the rest to
        the run's own last reading, which counts for the run only."""
        count, self.walk_count = getattr(self, "walk_count", None), None
        if count is not None:
            count.note(as_bot(self), final=True)
        if tally is None:
            return
        tally.settle(self, quiet=True)       # (a lost game isn't waited for, or logged in to, again)
        tally.on_map(None)

    def _farm_loop(self, map_id: int, area: Sequence[float] | None, only: str, skip: str, avoid: list[tuple[float, float, float, float]], loop: list[tuple[int, int]] | None, chase: float | None, done: Callable[[], bool], sighted: Callable[[dict[str, Any]], bool], last_supply_check: float) -> None:
        loop_i = None
        others = self._picks(area, only, skip, avoid, chase)
        while not done():
            try:
                self.day_gate()
                self.timing_report()
                last_supply_check = self._restock_check(map_id, last_supply_check)
                # a step at a poisoned map's door, or out of it (engine/poisonmap)
                at_door = poisonmap.farm_round(as_bot(self), map_id)
                if not at_door and self.map_id() != map_id:
                    if self._off_map(map_id):
                        break
                    continue          # back: farm_round sees to a poisoned map's protection before a fight
                snap = self.snap()
                self.count_kills(snap)     # what died of our hits since (area skills, damage over time)
                self._look_at_boss_zone(snap)
                if (not self._looked_after(snap) or at_door or hazards.guard(as_bot(self), snap)
                        or zonefarm.tick(as_bot(self), snap)):
                    continue          # out of a danger zone, a step of a visit or moved: the world is read again
                pets.keep_out(as_bot(self))
                pets.look_after(as_bot(self), snap)
                if self._between_fights(map_id) or self._upkeep(map_id, area, only):
                    continue          # we went to town (the loop travels back first), or an upkeep step
                bosses.announce(as_bot(self), snap, map_id)     # a boss seen: the rooms the player ticked
                if bosses.keep_away(as_bot(self), snap, map_id, area, done):
                    continue
                if self._side_jobs(snap, map_id, area):
                    continue          # a chest opened or looked for, or a request to join our team taken
                if corpses.harvest(as_bot(self), snap):
                    continue          # Draw Blood, Skinning or Cut Flesh on a kill of ours
                if self._farm_fight(snap, others(snap), others):
                    continue
                # Nothing to fight: keep moving (and say why, when monsters were in sight).
                self.explain_left_out(map_id)
                seen = self.sight_note()      # before the walk's own looks replace it
                me = snap["self"]
                cell, loop_i, left = self._patrol_cell(snap, map_id, area, avoid, loop, loop_i, done)
                if left:
                    continue          # no cell clear of a boss: we left it behind instead of walking at random
                if cell is None:
                    self.sleep(1.0)
                    continue
                boss = bosses.nearest(snap)
                if boss is not None:
                    seen["boss"] = round(boss[1], 1)   # (the field record: how far the nearest boss stood)
                started = self.clock.time()
                with self.timed("search"):
                    result = self.walk_to(cell, near=sighted)
                self.note_search(map_id, me, cell, started, result, seen)
            except (Respawned, LosingFight) as setback:
                loop_i = None
                if self._set_back(map_id, setback, done):
                    break

    def _picks(self, area: Sequence[float] | None, only: str, skip: str, avoid: list[tuple[float, float, float, float]],
               chase: float | None) -> Callable[[dict[str, Any]], list[dict[str, Any]]]:
        """The monsters this farm would take, nearest first, as a reading of the world has them (avoid is
        the farm's own list, which its boss zones come into and go out of)."""
        return lambda snap: self.targets(snap, area, only, skip, avoid, limit=chase)

    def _farm_fight(self, snap: dict[str, Any], mobs: list[dict[str, Any]],
                    others: Callable[[dict[str, Any]], list[dict[str, Any]]] | None = None) -> bool:
        """The farm loop's next fight. others: whom the loop would take after it, by its own rules: only
        this fight may be carried on walking to one of them, not one on the way to a door or on a map
        waited on (leave_fighting, farm_away), which pick by rules of their own."""
        if teamhunt.tick(as_bot(self), snap, mobs):
            return True
        if not mobs:
            return False
        mob = self.next_target(snap, mobs)
        if not self.in_instance and mob["id"] not in self.attackers() and self.rest_up(snap["self"]):
            return True
        self.note_pick(snap, mob, mobs)
        # for farm_away (AWAY_HP): what the farm chose to take on - an elite that attacked us is no
        # measure of what the wait may pick a fight with
        if (isinstance(mob.get("maxhp"), (int, float)) and mob["id"] not in self.attackers()
                and not bosses.is_demonized_elite(mob)):
            self.farm_top_hp = max(self.farm_top_hp, int(mob["maxhp"]))
        self.walk_on_to = others
        try:
            self.fight(mob)
        finally:
            self.walk_on_to = None
        return True

    # Away from a boss that keeps coming back (bosses.leave_for_a_while, with boss_away_farm): a
    # player saw the bot walk to the door past every monster, then stand by it doing nothing for
    # the whole wait, again and again while the boss stayed. It fights on the way and farms the wait.
    WAY_CHASE = 15          # walking steps: a monster this close to the way to the door is fought
    WAY_FIGHT_FOR = 120.0   # seconds of fights on the way at most...
    WAY_FIGHTS = 10         # ...and this many: then straight to the door, the point is to get away
    AWAY_LEASH = 40         # steps from where we came onto the map waited on: a short wait farms within...
    # ...and a longer one further, AWAY_STEPS_A_SECOND steps for each second of the wait: walking about
    # 3 steps a second in a straight line (caveloops.SPEED), the way back to the door stays short next
    # to the wait - two to three minutes from the far end of a 20-minute wait, which farms 480 steps
    # round, most maps whole.
    AWAY_STEPS_A_SECOND = 0.4
    AWAY_CELL_TRIES = 6     # patrol cells drawn for one within the wait's reach, before taking any
    # The map data gives monster levels for few maps, and the game's texts none ("level {d}"): the
    # wait goes by HP instead - nothing with more max HP than this many times the most of what the
    # farm fought (farm_top_hp), unless it attacks us. Nothing fought yet: only what attacks us.
    AWAY_HP = 1.5
    farm_top_hp: int = 0    # the most max HP among the monsters this farm took on

    def leave_fighting(self, cell: tuple[float, float]) -> str:
        """The walk to the door away from a boss, stopped for each monster within WAY_CHASE walking
        steps - the farm's only and skip names kept, none close to a boss (targets) and none while a
        boss is closer to us than the steps kept from it (bosses.threatened) - and on to the door
        after each fight. Returns the walk's last result, as walk_to (map_change)."""
        _area, only, skip, avoid = self.farm_filter or (None, "", "", [])
        end = self.clock.time() + self.WAY_FIGHT_FOR
        fights = 0

        def on_the_way(snap: dict[str, Any]) -> list[dict[str, Any]]:
            if fights >= self.WAY_FIGHTS or self.clock.time() >= end or bosses.threatened(as_bot(self), snap):
                return []
            return self.targets(snap, None, only, skip, avoid, limit=self.WAY_CHASE)

        def seen(_me: dict[str, Any]) -> bool:
            return bool(on_the_way(self.snap()))
        flight = self.__dict__.get("boss_flight")      # (our own skills on the way, engine/bossflight)
        near = flight.near(seen) if flight is not None else seen
        while True:
            result = self.walk_to(cell, map_change=True, near=near)
            if result != "near":
                return result
            if flight is not None and flight.act():
                continue                  # a hide or a jump done: on to the door
            snap = self.snap()
            mobs = on_the_way(snap)
            if not mobs:
                continue                  # gone already: on to the door
            mob = self.next_target(snap, mobs)
            self.note_pick(snap, mob, mobs)
            fights += 1
            self.fight(mob)

    def farm_away(self, home: int, seconds: float, done: Callable[[], bool] | None = None) -> None:
        """The wait away from a boss, farming the map we came onto (bosses.may_farm said it may):
        within away_leash steps of where we came in, so the way back stays short next to the wait
        (AWAY_LEASH for a short one, the whole map for a long one); the farm's only and
        skip names kept, its boss zones and the bosses in sight kept clear of. As on the farm: kills
        counted, HP, MP and pets looked after, chests opened, the bag and the sheet read (a trip to
        town ends the wait - and comes back to the farm from town). Until seconds are up or done()
        (the farm's own end). In the results, map by map, what it gains counts for this map."""
        here = self.snap()["self"]
        _area, only, skip, _avoid = self.farm_filter or (None, "", "", [])
        away = _Away(dest=self.map_id(), came_in={"x": here["x"], "y": here["y"]}, only=only, skip=skip,
                     most_hp=self.farm_top_hp * self.AWAY_HP,    # (bosses.leave_for_a_while: never 0 here)
                     leash=self.away_leash(seconds))
        away.area = _square(away.dest, away.came_in, away.leash)
        # its boss zones, and its elite zones too: a long wait goes over the whole map, and what
        # attacks us there is fought whatever its HP
        away.avoid = [z["rect"] for z in atlas.zones(away.dest, ("boss",))]
        away.avoid += [z["rect"] for z in atlas.zones(away.dest, ("elite",))]
        hers: list[tuple[float, float, float]] = list(getattr(self, "spot_no_go", ()))
        self.spot_no_go = []          # the farm's own circles are on its own map
        if int(away.leash) > self.AWAY_LEASH:
            self.log(_("farming {map} meanwhile, up to {n} steps from where we came in",
                       map=atlas.label(away.dest), n=int(away.leash)))
        else:
            self.log(_("farming {map} meanwhile, near where we came in", map=atlas.label(away.dest)))
        tally = getattr(self, "tally", None)
        if tally is not None:
            tally.settle(self, quiet=True)    # what happened on the way here is the farm's, not this map's
            tally.on_map(away.dest)
        end = self.clock.time() + seconds
        away.over = lambda: self.clock.time() >= end or (done is not None and done())
        try:
            while not away.over():
                if self.map_id() != away.dest:
                    return                # died, or moved: the farm loop deals with it
                if self.bag_check():
                    self._off_map(home)   # a trip to town: back to the farm from there
                    return
                self._away_step(away)
            self.count_kills()            # the last fight's kill, for this map
        finally:
            self.spot_no_go = hers
            if tally is not None:
                tally.settle(self, quiet=True)    # the kills and loot made here are this map's, not home's
                tally.on_map(home)

    def away_leash(self, seconds: float) -> float:
        """How far from where we came in a wait of this many seconds farms: AWAY_LEASH steps, or
        AWAY_STEPS_A_SECOND for each second when that is further."""
        return max(float(self.AWAY_LEASH), self.AWAY_STEPS_A_SECOND * max(0.0, float(seconds)))

    def _away_step(self, away: _Away) -> None:
        """One look round on the map waited on (farm_away): upkeep, a walk off from a boss of this map
        that comes close (never another trip: this is one), a chest or a corpse, the next monster near
        where we came in, else a walk round there."""
        snap = self.snap()
        self.count_kills(snap)
        if not self._looked_after(snap):
            return
        poisonmap.away_round(as_bot(self))       # (off a poisoned map farmed: the visit there is over)
        if hazards.guard(as_bot(self), snap) or zonefarm.tick(as_bot(self), snap):
            return
        pets.keep_out(as_bot(self))
        pets.look_after(as_bot(self), snap)
        xpcard.on_farm(as_bot(self))   # farming here too: the card the trip here paused runs again
        bosses.announce(as_bot(self), snap, away.dest)
        if bosses.keep_away(as_bot(self), snap, away.dest, None, leave=False):
            return
        if chests.open_nearby(as_bot(self), snap) or corpses.harvest(as_bot(self), snap):
            return
        mobs = self._away_targets(snap, away)
        if mobs:
            mob = self.next_target(snap, mobs)
            if mob["id"] not in self.attackers() and self.rest_up(snap["self"]):
                return
            self.note_pick(snap, mob, mobs)
            self.fight(mob)
            return
        cell = self._away_cell(snap, away)
        if cell is None:
            self.sleep(1.0)
            return
        with self.timed("search"):
            # (the wait's end stops the walk too: one across a big map takes a while)
            self.walk_to(cell, near=lambda _me: away.over() or bool(self._away_targets(self.snap(), away))
                         or chests.stops_walk(as_bot(self), self.snap()))

    def _away_cell(self, snap: dict[str, Any], away: _Away) -> tuple[int, int] | None:
        """The wait's next patrol cell: round where we stand, as the farm's patrol goes, within
        away.leash steps of where we came in. Pulled out further (a chase, a walk off from a boss),
        it is drawn by the nearest edge of that reach, never anywhere across the map. A cell outside
        the reach after AWAY_CELL_TRIES draws is taken all the same: better than standing still."""
        me = snap["self"]
        cx, cy = float(away.came_in["x"]), float(away.came_in["y"])
        area = away.area
        off = math.hypot(me["x"] - cx, me["y"] - cy)
        if off > away.leash:
            ex, ey = cx + (me["x"] - cx) * away.leash / off, cy + (me["y"] - cy) * away.leash / off
            r = float(self.AWAY_LEASH)
            box = (ex - r, ey - r, ex + r, ey + r)
            if area is not None:
                box = (max(box[0], area[0]), max(box[1], area[1]), min(box[2], area[2]), min(box[3], area[3]))
            area = box if box[0] <= box[2] and box[1] <= box[3] else area
        no_go = bosses.no_go(as_bot(self), snap)
        last: tuple[int, int] | None = None
        for _try in range(self.AWAY_CELL_TRIES):
            cell = self.random_cell(away.dest, area, me, radius=self.AWAY_LEASH, clear_of=no_go, keep_out=away.avoid)
            if cell is None:
                break
            if math.hypot(cell[0] - cx, cell[1] - cy) <= away.leash:
                return cell
            last = cell
        return last

    def _away_targets(self, snap: dict[str, Any], away: _Away) -> list[dict[str, Any]]:
        """What the wait may fight: whatever attacks us; else what is within AWAY_LEASH walking steps
        of us and away.leash steps of where we came in, and has no more max HP than away.most_hp
        (each one left alone said once)."""
        hitting = self.attackers()
        out: list[dict[str, Any]] = []
        for m in self.targets(snap, None, away.only, away.skip, away.avoid, limit=self.AWAY_LEASH):
            if m["id"] in hitting:
                out.append(m)
            elif math.hypot(m["x"] - away.came_in["x"], m["y"] - away.came_in["y"]) > away.leash:
                continue
            elif (m.get("maxhp") or 0) > away.most_hp:
                name = str(m.get("name") or "")
                if name not in away.too_strong:
                    away.too_strong.add(name)
                    self.log(_("leaving {name} alone on {map}: more HP than the monsters of the farm",
                               name=name, map=atlas.label(away.dest)))
            else:
                out.append(m)
        return out

    def _looked_after(self, snap: dict[str, Any]) -> bool:
        """look_after for the snapshot just taken. False when we moved meanwhile (a `wait` answered in
        it walks off a poisoned map before logging out, a pause the player moved us in): the snapshot
        is old, the caller reads the world again."""
        moves = getattr(self, "pause_moves", 0)
        self.look_after(snap["self"])
        mid = snap_map(snap)
        return getattr(self, "pause_moves", 0) == moves and (not mid or self.map_id() == mid)

    def _upkeep(self, map_id: int, area: Sequence[float] | None, only: str) -> bool:
        """Between fights: an empty potion key filled, the experience card, the no-kill watchdog.
        True when one of them acted (the farm loop looks again)."""
        if keyslots.refill(as_bot(self)):
            return True
        if gearthrow.between_fights(as_bot(self)):
            return True                # equipment picked up, of the rarities the player throws away
        count = getattr(self, "walk_count", None)
        if count is not None:
            count.note(as_bot(self))   # (the field log's line of our casts on the move, now and then)
        self.modes_again()             # a mode the game didn't take, tried again
        if restarts.look(as_bot(self)):
            return True                # a new announcement of the server's was read (a restart to come?)
        xpcard.on_farm(as_bot(self))   # a paused experience card runs again, or a new one starts
        # no kill for a long while: another part of the map (a farm of only some names never stops for it)
        return watchdog.check(as_bot(self), map_id, area, hunting=bool(only))

    def _chest_stops_walk(self, snap: dict[str, Any], map_id: int) -> bool:
        """A chest came into view, or our map's was just announced."""
        return chests.stops_walk(as_bot(self), snap) or chesthunt.stops_walk(as_bot(self), map_id)

    def _side_jobs(self, snap: dict[str, Any], map_id: int, area: Sequence[float] | None) -> bool:
        """Between fights: a chest in sight, the announced one looked for, then a request to join
        the team we lead."""
        if chests.open_nearby(as_bot(self), snap) or chesthunt.hunt(as_bot(self), snap, map_id, area):
            return True
        return not self.in_instance and teamlead.between_fights(as_bot(self))

    def _restock_check(self, map_id: int, last: float) -> float:
        """Every restock_check_every seconds, top up the restock rules and come back. Never in a
        dungeon: its visit can't be left and taken up again. Returns when it last looked."""
        if self.in_instance or self.clock.time() - last <= self.p.get("restock_check_every", 30):
            return last
        if restarts.put_off(as_bot(self)):
            return self.clock.time()       # the server restarts within minutes: after it
        with self.timed("town"):
            if self.restock_now():
                self.log(_("back to {map}", map=atlas.label(map_id)))
                self.travel(map_id)
                self.set_modes()
        return self.clock.time()

    def _off_map(self, map_id: int) -> bool:
        """We are no longer on the farm's map. A dungeon is over (True: stop); elsewhere go back.
        After a trip of our own (the bag trip: away_reason) the log says so - it used to say "died
        or moved?" after every bag trip - and the restock rules are looked at before the town is
        left: whatever is down to its min is filled here, not on another trip later."""
        if self.in_instance:
            self.log(_("moved out of {map}", map=atlas.label(map_id)))
            return True
        why, self.away_reason = getattr(self, "away_reason", None), None
        with self.timed("town"):
            if why:
                if not restarts.put_off(as_bot(self)):     # (the server restarts within minutes: after it)
                    self.restock_now()
                teamlead.after_trip(as_bot(self))    # members gone offline, when checked in town only
                self.log(_("back to {map} after {why}", map=atlas.label(map_id), why=why))
            else:
                self.log(_("left {map} (died or moved?) - going back", map=atlas.label(map_id)))
            self.travel(map_id)
        self.set_modes()
        return False

    def _between_fights(self, map_id: int) -> bool:
        """The bag, the sheet and the secret room between fights. True when a trip to town was made."""
        if self.in_instance:
            self.instance_reads()
            return False
        with self.timed("town"):
            return self.smith_trip(map_id) or self.bag_check() or self.share_trip(map_id)

    FLEE_WINDOW = 30 * 60   # seconds: this many flees within it and the map is too hard (FLEE_MOST)
    FLEE_MOST = 3
    FLEE_RETRY = 60.0       # a hearthstone that didn't take us home isn't tried again sooner
    FLEE_HEALED = 90        # percent of HP to wait for in town...
    FLEE_HEAL_MOST = 180.0  # ...for at most this many seconds

    def _flee(self, map_id: int, by: str | None = None) -> None:
        """HP stayed low while farming, or a player (by) attacked us and the character leaves for town
        then (players.check): drop the fight, hearthstone to town, heal up
        there (FLEE_HEALED, potions as usual), look at the restock rules, and go back. A hearthstone
        that doesn't take us home leaves us fighting on for a while. The FLEE_MOST-th flee within
        FLEE_WINDOW ends the run in town: the map is too hard for the character, or players won't
        leave it be."""
        now = self.clock.time()
        recent = [t for t in getattr(self, "flees", []) if now - t < self.FLEE_WINDOW]
        self.log(_("{name} is attacking you - leaving: hearthstone to town", name=by) if by else
                 _("HP stayed under {pct}% - leaving the fight: hearthstone to town", pct=self.p["panic_below"]),
                 speak=True)
        self.fleeing = True
        try:
            with self.timed("town"):
                # stone: asked - the player chose "Go to town with the hearthstone" (When HP stays low, or when a
                # player attacks): no stones box
                if not self.go_home():
                    # the hearthstone didn't take us: no flee - counted, two of them and one real
                    # flee ended the night with "fled 3 times"
                    self.flees = recent
                    self.flee_wait_until = self.clock.time() + self.FLEE_RETRY
                    self.log(_("couldn't get away - fighting on"), speak=True)
                    return
                self.flees = recent + [now]
                self._heal_in_town()
                if len(self.flees) >= self.FLEE_MOST:
                    raise self._fled_too_often(by)
                if not restarts.put_off(as_bot(self)):     # (the server restarts within minutes: after it)
                    self.restock_now()
                self.log(_("back to {map}", map=atlas.label(map_id)) if by else
                         _("back to {map} after fleeing a lost fight", map=atlas.label(map_id)))
                self.travel(map_id)
        except Respawned:
            # died on the way: a flee all the same - not counted, a map too hard for the character
            # killed it again and again and "fled too many" never came
            if not getattr(self, "flees", None) or self.flees[-1] != now:
                self.flees = recent + [now]
            return                # the farm loop's next round goes back
        finally:
            self.fleeing = False
        self.set_modes()

    def _fled_too_often(self, by: str | None) -> Stopped:
        """The stop that ends the run in town after FLEE_MOST flees within FLEE_WINDOW."""
        minutes = self.FLEE_WINDOW // 60
        if by:
            self.log(_("left for town {n} times in {m} minutes - stopping here", n=len(self.flees), m=minutes),
                     speak=True)
            stop = Stopped(_("players attacked too often"))
        else:
            self.log(_("fled {n} times in {m} minutes - this map is too hard for now; stopping here",
                       n=len(self.flees), m=minutes), speak=True)
            stop = Stopped(_("fled too many lost fights"))
        stop.stay = True
        return stop

    HEAL_WALK_MOST = 80       # steps a healer walks out of the safe zone to heal with its skill
    HEAL_STALL = 8.0          # seconds without HP coming back outside: no MP, or held back - potions then

    def _heal_in_town(self) -> None:
        """Heal up in town after a flee. A healer (Priest, Sorceress) first walks out of the safe zone,
        as an Elf does to cast a teleport, and heals there with its skill (_heal_outside): the game takes
        no skill in a town or village, and HP doesn't come back by itself there. Else - no heal skill,
        no way out near enough, attacked, or HP not coming back - red potions up to FLEE_HEALED (or as
        high as a potion goes: its mark), never held back for a heal skill. A Priest whose red potions
        waited for 50% (heal_potion_below) drank one in town, sat at 50% for the whole wait, and three of
        those in half an hour ended the run as "too hard"."""
        if self._heal_outside():
            return
        end = self.clock.time() + self.FLEE_HEAL_MOST
        self.skills_blocked = True
        try:
            while self.clock.time() < end:
                me = self.look_after()
                hp, top = self.own_hp(me)
                key, name = self.potion("hp")
                if not (key or name):
                    return              # no red potion and no skill here: nothing to wait for
                if 100.0 * hp / top >= min(float(self.FLEE_HEALED), self.potion_plan("hp", top)[0]):
                    return
                self.sleep(1.0)
        finally:
            self.skills_blocked = False

    def _heal_outside(self) -> bool:
        """A healer out of the safe zone, healing with its skill up to FLEE_HEALED (a rest's mark, so
        heal_now keeps going past heal_below). True when healed; False to fall back on red potions."""
        sb = getattr(self, "skillbook", None)
        if sb is None or sb.own_heal_mark() is None or getattr(self, "walk_only", False):
            return False                  # no skill heals us (a Swift beast's ride turns them off)
        mid = self.map_id()
        me = self.look_after()
        if self.own_hp_share(me) >= self.FLEE_HEALED:
            return True
        if self.no_mp_for_heal(me, self.clock.time()):
            return False                  # no magic for the skill: red potions, here in town
        x, y = me.get("x"), me.get("y")
        if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            return False                  # where we stand isn't known: nowhere to walk out from
        home = (float(x), float(y))
        spot = travel.cast_spot(mid, home)
        if spot is None or spot[0] > self.HEAL_WALK_MOST:
            return False
        cell = (float(spot[1][0]), float(spot[1][1]))
        if spot[0]:
            if self._danger_near(cell):
                return False              # low on HP: not out among monsters - potions in town instead
            healer: dict[str, Any] = sb.healer() or {}
            self.log(_("walking out of the safe zone to heal with {skill}", skill=str(healer.get("name", ""))))
            self.walk_to(cell)
            me = self.me()
            if self.map_id() != mid or atlas.in_safe_zone(mid, me.get("x", 0), me.get("y", 0)):
                return False
        self.heal_up_to = float(self.FLEE_HEALED)   # heal_now heals up to this, past heal_below and rest_until
        healed = False
        try:
            end = self.clock.time() + self.FLEE_HEAL_MOST
            best, best_at = -1.0, self.clock.time()
            while self.clock.time() < end:
                me = self.look_after()
                share = self.own_hp_share(me)
                if share >= self.FLEE_HEALED:
                    healed = True
                    return True
                now = self.clock.time()
                if share > best:
                    best, best_at = share, now
                if self.attackers() or now - best_at >= self.HEAL_STALL:
                    break                 # attacked, or no HP coming back (no MP): potions, in town
                self.sleep(0.5)
            return False
        finally:
            self.heal_up_to = None
            if not healed and spot[0] and not self.stop_event.is_set() and self.map_id() == mid:
                self.walk_to(home)        # back into the safe zone: nothing attacks the potion wait there

    HEAL_CLEAR = 20.0         # tiles round the walk-out spot that must be free of monsters

    def _danger_near(self, cell: tuple[float, float]) -> bool:
        """A living monster within HEAL_CLEAR tiles of cell (a town's NPCs and guards aren't monsters)."""
        snap = self.snap()
        return any(e.get("kind") == "monster" and (e.get("hp") or 0) > 0 and (e.get("maxhp") or 0) > 1
                   and (e.get("maxhp") or 0) < 20_000_000
                   and math.hypot(e.get("x", 0) - cell[0], e.get("y", 0) - cell[1]) <= self.HEAL_CLEAR
                   for e in snap.get("entities", []))

    def _patrol_cell(self, snap: dict[str, Any], map_id: int, area: Sequence[float] | None,
                     avoid: list[tuple[float, float, float, float]], loop: list[tuple[int, int]] | None,
                     loop_i: int | None, done: Callable[[], bool]) -> tuple[tuple[int, int] | None, int | None, bool]:
        """The patrol's next cell (the loop's next one, or one at random), clear of the player's no-go
        circles, of the bosses and elites in sight or just seen, and of the zones kept out of (avoid):
        (cell, the loop's next index, left). With every cell in a boss's circle the walk used to go
        anywhere, next to the boss too: the boss is left behind for a while instead (bosses.boxed_in),
        and left is True. None: no cell turned up."""
        me = snap["self"]
        loop = zonefarm.loop_now(as_bot(self), loop)        # (through a danger zone while we farm it)
        area = zonefarm.patrol_area(as_bot(self), area)     # (...or at random within it, with a beast)
        mine = list(getattr(self, "spot_no_go", ()))   # the player's no-go circles: never walked into
        no_go = bosses.no_go(as_bot(self), snap) + mine   # and the bosses and elites, in sight or just seen
        boxed = len(no_go) > len(mine)                    # (a boss or an elite kept away from)
        if loop:
            if loop_i is None:
                loop_i = min(range(len(loop)), key=lambda i: math.hypot(loop[i][0] - me["x"], loop[i][1] - me["y"]))
            if boxed and not any(bosses.clear_of(c, no_go) for c in loop) and bosses.boxed_in(
                    as_bot(self), snap, map_id, done):
                return None, None, True
            cell, loop_i = _next_clear(loop, loop_i, no_go, avoid)
            return cell, loop_i, False
        cell = self.random_cell(map_id, area, me, clear_of=no_go, keep_out=avoid)
        if cell is None and avoid:
            # standing in a zone wider than a patrol's reach (a boss has just shut it): out of it,
            # however far; on a map that is all zone, at least clear of the boss
            cell = (self.random_cell(map_id, area, me, radius=WHOLE_MAP, clear_of=no_go, keep_out=avoid)
                    or self.random_cell(map_id, area, me, clear_of=no_go))
        if cell is None and boxed and bosses.boxed_in(as_bot(self), snap, map_id, done):
            return None, loop_i, True
        cell = cell or (self.random_cell(map_id, area, me, clear_of=mine) if mine
                        else self.random_cell(map_id, area, me))
        return cell, loop_i, False

    def _boss_stops_walk(self, snap: dict[str, Any]) -> bool:
        """A patrol walk stops when a boss comes within boss_distance (bosses.coming), so the farm
        loop walks off from it (keep_away) instead of walking on for seconds while it closes in."""
        got = bosses.coming(as_bot(self), snap)
        if got is None:
            return False
        bosses.note(as_bot(self), "walk", got[0], got[1])
        return True

    def _set_back(self, map_id: int, setback: Exception, done: Callable[[], bool] | None = None) -> bool:
        """A death (Respawned) or a lost fight (LosingFight) broke into the farm loop. True: stop."""
        if isinstance(setback, LosingFight):
            self._flee(map_id, setback.by)
            return False
        return self._respawned(map_id, done)

    def _respawned(self, map_id: int, done: Callable[[], bool] | None = None) -> bool:
        """After a death: back to the map. In a dungeon there is no going back once outside (True:
        stop); back on its spawn point inside, it goes on."""
        hazards.reset(as_bot(self))
        if self.in_instance:
            if self.map_id() != map_id:
                self.log(_("died and came back outside {map}", map=atlas.label(map_id)), speak=True)
                return True
            return False
        bosses.after_death(as_bot(self), map_id, done)    # a boss killed us there: a wait in town first
        self.log(_("going back to {map}", map=atlas.label(map_id)))
        try:
            with self.timed("town"):
                self.travel(map_id)   # a no-op after a map respawn there
        except Respawned:
            return False          # died again on the way: the next round handles it
        self.set_modes()
        return False

    def instance_reads(self) -> None:
        """What bag_check reads between fights, without what it may do about it: inside a dungeon
        a full bag or the day's drop time can't send us out - the visit would be lost."""
        sheet = self.refresh_sheet()
        if self.tally:
            self.tally.update(self)
        if sheet:
            self.level_check(sheet, inside=True)

    def smith_trip(self, map_id: int) -> bool:
        """To the blacksmith between fights, when the gear needs him (engine/smith.py), and back."""
        bot = as_bot(self)
        if not smith.now(bot):
            return False
        me = self.me()
        spot = (float(me.get("x", 0)), float(me.get("y", 0)))
        if not smith.trip(bot):
            return False
        self.log(_("back to {map}", map=atlas.label(map_id)))
        self.travel(map_id, spot)
        self.set_modes()
        return True

    def share_trip(self, map_id: int) -> bool:
        """Leave the farm for a short secret room visit when one is due (chores.trip_due: just
        before a half hour, so one visit shares arnebia in two of them), then go back. True when
        it went."""
        from .. import chores          # chores uses the town errands, which use the whole Bot
        if not chores.trip_due(as_bot(self)) or restarts.put_off(as_bot(self)):
            return False               # (the server restarting within minutes: the next half hour's)
        if dungeonday.over(as_bot(self)):
            return False               # (the room spends drop time)
        self.log(_("off to the secret room to share arnebia"))
        me = self.me()
        farm = (map_id, (float(me.get("x", 0)), float(me.get("y", 0))))     # where the trip comes back to
        used = chores.shares(chores.who(as_bot(self)))[1]
        try:
            with dungeonday.armed(as_bot(self)):   # (the room spends drop time, also on a trip from a dungeon)
                made, _where = chores.share_visit(as_bot(self), chores.config(self.p), back_to=farm)
            self.log(_("shared arnebia {n} of {all} times today", n=made, all=chores.SHARES_A_DAY))
        except (DayOver, DropSpent) as e:
            if not (dungeonday.on(self) and getattr(self, "drop_free", False)):
                raise                       # (a public farm: cut whole, by the line that farms it)
            dungeonday.cut(as_bot(self), e)         # (the visit ends there; the dungeon's farm goes on)
            chores.out_if_inside(as_bot(self))
        except Stopped as e:
            # the run's own end, not a visit that failed: Stop, gear nothing can mend, a player's home or come
            if (self.stop_event.is_set() or getattr(e, "final", False) or getattr(e, "gear_broken", False)
                    or getattr(e, "asked", False) or getattr(e, "stay", False)):
                raise
            self.log(_("no arnebia shared this time: {why}", why=e))
        chores.trip_over(as_bot(self), used)
        self.log(_("back to {map}", map=atlas.label(map_id)))
        self.travel(map_id)
        self.set_modes()
        return True

    def drop_time_check(self, sheet: dict[str, Any]) -> None:
        """End the run when the day's drop time ("public area drop 6 hours 48 minutes ... remaining"
        in the sheet) is down to what the player wants to keep. It keeps running for a few minutes
        after we leave the monsters (about 4 minutes, measured by the player), so we stop that much
        earlier. Off with stop_on_drop_time - unless the plan or script says how much to keep
        (keep_drop): then this run keeps that much, whatever the character's setting. Never on a
        confirmed dungeon (drop_free): killing there spends none."""
        if getattr(self, "drop_free", False):
            tally = getattr(self, "tally", None)
            if tally is not None:
                tally.drop_stop(None)       # (the results' Time remaining doesn't count down to it)
            return
        got = self.drop_to_farm(sheet)
        if got is None:
            return
        left, spare = got
        if spare > 0:
            if not getattr(self, "said_drop", False):
                self.said_drop = True
                mins = int(spare / 60)
                self.log(_("drop time: {h} h {m} min left; farming stops in about {n} minutes",
                           h=int(left // 3600), m=int(left % 3600 // 60), n=mins))
            return
        if dungeonday.on(self):
            raise DropSpent(_("drop time used up"))     # (the public farm ends there; dungeons are still done)
        self.log(_("drop time is nearly used up ({m} min left) - going somewhere safe and stopping",
                   m=max(0, int(left // 60))), speak=True)
        self.finish()
        stop = Stopped(_("drop time used up"))
        stop.normal_end = True
        raise stop

    def drop_to_farm(self, sheet: dict[str, Any]) -> tuple[float, float] | None:
        """(drop time left, seconds of it still to farm) from the sheet: what is left past the
        time kept (this run's keep_drop, else the character's drop_keep_minutes) and the few
        minutes it keeps running after we leave (drop_tail_seconds). None when there is no such
        stop, or the sheet doesn't say."""
        plan_keep = getattr(self, "drop_keep", None)
        tally = getattr(self, "tally", None)
        if plan_keep is None and not self.p.get("stop_on_drop_time", True):
            if tally is not None:
                tally.drop_stop(None)
            return None
        left = sheet.get("drop_seconds", -1)
        if not isinstance(left, (int, float)) or left < 0:
            return None
        left -= sheet.get("age", 0)
        keep = 60 * (plan_keep if plan_keep is not None else self.p.get("drop_keep_minutes", 0))
        margin = self.p.get("drop_tail_seconds", 300) + keep
        if tally is not None:
            tally.drop_stop(margin)          # the results' Time remaining counts down to it too
        return left, left - margin

    def drop_before_start(self) -> None:
        """Before a farming run sets out (with level_before_start): the drop time is already down
        to what is kept, so the whole way to the farm would be made for the first sheet there to
        send the run back. Say so and stay where we are, as for the level."""
        if getattr(self, "drop_keep", None) is None and not self.p.get("stop_on_drop_time", True):
            return                       # no such stop: no sheet to read
        got = self.drop_to_farm(self.refresh_sheet(force=True) or {})
        if got is None or got[1] > 0:
            return
        self.log(_("the drop time is nearly used up ({m} min left) - not starting to farm",
                   m=max(0, int(got[0] // 60))), speak=True)
        stop = Stopped(_("drop time used up"))
        stop.stay = True
        stop.drop_kept = True              # the day's chores, done all the same, keep out of the secret room
        stop.chain_end = "done"            # nothing more today (Run, Character chain)
        raise stop

    def level_goal(self) -> int | None:
        """The experience the next level must still need for farming to go on: this run's
        (keep_level from a plan or script, 0 = no such stop for this run), else the character's
        "Stop before the next level"; None when there is no such stop."""
        plan_keep = getattr(self, "level_keep", None)
        if plan_keep is not None:
            return int(plan_keep) or None
        if not self.p.get("stop_before_level", False):
            return None
        return int(self.p.get("level_keep_xp", 100000) or 0) or None

    def level_check(self, sheet: dict[str, Any], inside: bool = False) -> None:
        """End the run before the next level: the sheet's "upgrading requires N experience"
        (xp_needed, read after every kill from agent 43) is under the goal. For players who keep a
        character at its level (the XP loser in the After farming list can then put experience
        back). Inside a dungeon it only says so, once: leaving would lose the visit. Nothing at
        the top level (the sheet has no such line: -1)."""
        goal = self.level_goal()
        need = sheet.get("xp_needed")
        if not goal or not isinstance(need, (int, float)) or need < 0:
            return
        need = int(need)
        if need >= goal:
            if not getattr(self, "said_level", False):
                self.said_level = True
                self.log(_("the next level needs {n} experience; farming stops under {goal}", n=need, goal=goal))
            return
        if inside:
            if not getattr(self, "said_level_inside", False):
                self.said_level_inside = True
                self.log(_("the next level needs only {n} experience - the dungeon goes on, leaving would "
                           "lose the visit", n=need), speak=True)
            return
        self.log(_("the next level needs only {n} experience - going somewhere safe and stopping", n=need),
                 speak=True)
        self.finish()
        stop = Stopped(_("stopped before the next level"))
        stop.plan_rule = True           # its own choice, no trouble: a chain may do it again later
        raise stop

    def level_before_start(self) -> None:
        """Before a farming run sets out (before the Before farming list): with the next level
        already closer than the goal, say so and don't start - otherwise the whole way to the farm
        is made for the first sheet there to send it back. Stays where it is: nothing ran, so no
        end place, no After farming list, no closing the game."""
        goal = self.level_goal()
        if not goal:
            return
        sheet = self.refresh_sheet(force=True) or {}
        need = sheet.get("xp_needed")
        if not isinstance(need, (int, float)) or not 0 <= need < goal:
            return
        self.log(_("the next level needs only {n} experience - not starting to farm", n=int(need)), speak=True)
        stop = Stopped(_("stopped before the next level"))
        stop.plan_rule = True
        stop.stay = True
        stop.chain_end = "done"            # nothing more today (Run, Character chain)
        raise stop

    def leave_monsters(self) -> None:
        """End a run somewhere no monster spawns: if this map has monster zones, travel to the
        nearest map that has none (towns, transit maps). A "safe spot" inside a spawn map is not
        safe - monsters spawn and walk there too. Already in a city or village: that is the place
        (the game's table lists "monster" zones for Tulip City's own streets)."""
        here = self.map_id()
        if not atlas.zones(here):
            return
        if self._in_town():
            self.log(_("already in a town - staying here"))
            return
        dist = {}
        todo = [here]
        dist[here] = 0
        goal = None
        while todo and goal is None:
            nxt: list[int] = []
            for mid in todo:
                for e in atlas.maps().get(int(mid), {}).get("exits", []):
                    d = e.get("dest")
                    if d is None or d in dist or poisonmap.stays_out(as_bot(self), d):
                        continue          # (never through a poisoned map to get there)
                    dist[d] = dist[mid] + 1
                    if not atlas.zones(d):
                        goal = d
                        break
                    nxt.append(d)
                if goal is not None:
                    break
            todo = nxt
        if goal is None:
            self.log(_("no map without monsters near {map}", map=atlas.label(here)), speak=True)
            return
        self.log(_("done here - going to {map}, where no monsters spawn", map=atlas.label(goal)))
        self.travel(goal)

    def finish(self) -> None:
        """The end of a run - the plan's time is up, the drop time or the bag ended it, the last
        death, broken gear - goes where the plan (or the script's end_at) says, then off the beast:
          start        back where the run started (if monsters spawn there: the nearest map
                       without monsters instead - a run started inside the cave isn't ended there)
          place        a map and spot the player chose, walking and riding as travel does
          hearthstone  home with the hearthstone (if that fails, the nearest map without monsters)
          safe         the nearest map without monsters (the hearthstone first, if the profile says)
          here         stay
        If the way there fails, the nearest map without monsters. After gathering (and nothing
        killed since), the way is walked without fights, as the walking assistant goes.
        The daily stop doesn't cut the way short: it is there to stop the farming before the drop
        time resets, and the farming is over. (Seen: back from a dungeon, the stop time came on the
        last map but one, and the run ended in the cave nearby instead of where it started.)"""
        was_finishing = getattr(self, "finishing", False)
        self.finishing = True         # (finish can come inside a finish: put back as it was)
        try:
            self._finish_run()
        finally:
            self.finishing = was_finishing

    def _finish_run(self) -> None:
        from .. import gathering      # here: gathering imports the Bot, which this is part of
        if poisonmap.stays_put(as_bot(self)):
            return self._finish_off()     # a keyboard tool on a poisoned map moves nothing
        left_alone = self._left_where_it_was()      # (asked before anything walks)
        held = bool(getattr(self, "daily_done", False))
        self.daily_done = True          # (held off from here: it mustn't cut a walk out short)
        try:
            # out of a danger zone or a poisoned map before anything else: a character that can't get
            # out stays as it is (its beast is what protects it) and the run stops for the player
            hazards.require_out(as_bot(self))
            how = (self.end_place or ("start",))[0]
            if poisonmap.out_for_the_end(as_bot(self), how) and how == "hearthstone":
                return self._finish_off()     # (the hearthstone took us out: the end is reached)
            if left_alone:
                return self._finish_off()
            if gathering.going_home(as_bot(self)):
                with gathering.homeward(as_bot(self)):
                    return self._finish_at()
            if how == "check" or (getattr(self, "check_only", False) and dungeonhold.kept(self.map_id())):
                return self._finish_check()
            return self._finish_at()
        finally:
            stop_at = float(getattr(self, "daily_stop_at", 0.0) or 0.0)
            if not held and not (stop_at and self.clock.time() >= stop_at):
                self.daily_done = False     # not due yet: it still ends what comes after

    def _left_where_it_was(self) -> bool:
        """A Tools job that didn't move the character from where it was started (and farmed nothing):
        its end "where it started" is right here - no way back, no hearthstone, even among monsters
        ("Clean the bag now" throws away where the character stands, and its end then took it away).
        An end place the player named (a map, safe, the hearthstone) is still gone to, and a dungeon
        or a wedding hall keeps its own end."""
        start = getattr(self, "start_place", None)
        if not start or not getattr(self, "tool_run", False) or getattr(self, "farmed", False):
            return False
        here = self.map_id()
        if (self.end_place or ("start",))[0] != "start" or here != start[0] or dungeonhold.kept(here):
            return False
        me = self.me()
        if math.hypot(float(me.get("x", 0)) - start[1], float(me.get("y", 0)) - start[2]) > 3:
            return False
        self.log(_("done - staying here: this job didn't move the character"))
        return True

    def _end_elsewhere(self, how: EndPlace) -> None:
        """A place we can't end at: with no map in it, or on a poisoned map we don't walk into
        without its talent (said). Already somewhere safe there (just out of it), we end here, else on a
        map without monsters."""
        if len(how) != 3:
            return self._finish_safe(fallback=True)
        self.log(_("the end place is in {map}: staying out of it", map=atlas.name(how[1])), speak=True)
        me = self.me()
        if atlas.in_safe_zone(self.map_id(), float(me.get("x", 0)), float(me.get("y", 0))):
            return self._finish_off()
        return self._finish_safe(fallback=True)

    def _mend_before_the_end(self, stay: bool) -> None:
        """The blacksmith before the way to the end place, for what is still warned or broken
        (smith.at_end). stay ("here"): back to where we were afterwards."""
        if not getattr(getattr(self, "gear", None), "smith_wanted", False):
            return
        mid, me = self.map_id(), self.me()
        if smith.at_end(as_bot(self)) and stay:
            self.log(_("back to {map}", map=atlas.label(mid)))
            self.travel(mid, (float(me.get("x", 0)), float(me.get("y", 0))))

    def _go_back(self, mid: int, cell: tuple[float, float] | None) -> None:
        """To the end place, unless we stand there already. A walk to it that gave up is said: the run
        ends where that left us, and a player who sent `home` hears it too (home_asker)."""
        asker: Callable[[str], None] | None = self.__dict__.pop("home_asker", None)
        here = self.me()
        if self.map_id() == mid and cell and math.hypot(here["x"] - cell[0], here["y"] - cell[1]) <= 3:
            return
        self.log(_("going back to {map}{at}", map=atlas.label(mid), at=(" (%d,%d)" % cell) if cell else ""),
                 speak=True)
        self.__dict__["trip_said_by_caller"] = True
        short = self.travel(mid, cell)
        if short:
            self.walk_gave_up(short)
            if asker:
                asker(short)

    def _finish_at(self) -> None:
        how: EndPlace = self.end_place or ("start",)
        kind = how[0]
        self._out_of_the_dungeon_first()
        try:
            self._mend_before_the_end(kind == "here")
            if kind == "here":
                pass
            elif kind == "hearthstone":
                # stone: asked - the end the player named, "Home, with the hearthstone": no stones box
                if not (self.has_hearthstone() and self.go_home(tries=1)):
                    self.leave_monsters()
            elif kind in ("start", "place"):
                if kind == "start":
                    if not self.start_place:
                        self.log(_("where the run started wasn't read - ending on the nearest map without monsters"),
                                 speak=True)
                        return self._finish_safe(fallback=True)
                    mid, cell = self.start_place[0], (self.start_place[1], self.start_place[2])
                    if self._back_in_the_base(mid, (int(cell[0]), int(cell[1]))):
                        return self._finish_off()
                    if self.map_id() != mid and travel.is_instance(mid):
                        # a run started inside a dungeon that has moved us out: no way back in
                        self.log(_("the run started inside {map}, which can't be walked back into - ending "
                                   "on the nearest map without monsters", map=atlas.label(mid)))
                        return self._finish_safe(fallback=True)
                    if self.spawns_at(mid, cell):
                        # (a city in a field, such as central plains: a start outside its walls is
                        # monster ground, and the nearest map without monsters may be underground)
                        self.log(_("the run started where monsters spawn ({map} {x},{y}) - ending on the "
                                   "nearest map without them", map=atlas.label(mid), x=int(cell[0]), y=int(cell[1])))
                        return self._finish_safe(fallback=True)
                else:
                    if len(how) != 3 or poisonmap.stays_out(as_bot(self), how[1]):
                        return self._end_elsewhere(how)
                    spot = how[2]
                    mid, cell = how[1], ((spot[0], spot[1]) if spot else None)
                self._go_back(mid, cell)
            else:
                return self._finish_safe()
        except (Respawned, GameLost, WrongCharacter):
            raise           # the game gone, or another character in it: no way, nothing more to do there
        except Stopped as why:
            if (self.stop_event.is_set() or getattr(why, "stuck_in_zone", False)
                    or getattr(why, "gear_broken", False)):
                raise               # (stuck in a danger zone: the player takes over, nowhere else is walked to;
                                    # gear nothing can mend: the run ends for that, not for a way that failed)
            self._way_failed(why)
        self._finish_off()

    def _finish_check(self) -> None:
        """The end of a "Check only": it stays where it read - no way back, so no hearthstone nor travel
        stone spent - and in a dungeon it neither farms it nor leaves it. Only when its own walk left
        us among monsters: on to the nearest map without them."""
        here, me, start = self.map_id(), self.me(), self.start_place
        x, y = float(me.get("x", 0)), float(me.get("y", 0))
        walked = not start or here != start[0] or math.hypot(x - start[1], y - start[2]) > 3
        if walked and not dungeonhold.kept(here) and self.spawns_at(here, (x, y)):
            self.leave_monsters()
        self._finish_off()

    def _out_of_the_dungeon_first(self) -> None:
        """Never out of a dungeon by our own doing, the end's hearthstone included: farmed till the game
        moves us out, then the end place from there. Its Stopped (a wedding hall, two hours inside) is
        passed on: the run waits inside for its player, it didn't end by itself."""
        here = self.map_id()
        if dungeonhold.kept(here) and dungeonhold.applies(as_bot(self)):
            dungeonhold.hold(as_bot(self), here, None)

    def _way_failed(self, why: Stopped) -> None:
        """The way to the end place failed: why (already in the player's language), then the
        nearest map without monsters."""
        if str(why):
            self.log(str(why))
        self.log(_("couldn't get there - going to the nearest map without monsters"), speak=True)
        self.leave_monsters()

    def _in_town(self) -> bool:
        me = self.me()
        return atlas.in_town(self.map_id(), float(me.get("x", 0)), float(me.get("y", 0)))

    def _back_in_the_base(self, mid: int, cell: tuple[int, int]) -> bool:
        from .. import chores         # (chores needs the Bot this mixin is part of)
        return chores.back_to_gang_base(as_bot(self), mid, cell, getattr(self, "start_name", None))

    def _finish_off(self) -> None:
        beasts.off(as_bot(self))
        if self.p.get("pet_recall_at_end", False):
            pets.recall(as_bot(self))
        if getattr(self, "team_at_end", False):      # (set by the run: runner.TEAM_AT_END_TOOLS)
            teamlead.at_end(as_bot(self))     # the team handed over, when the Team tab says so

    def _finish_safe(self, fallback: bool = False) -> None:
        """The ending on a map where no monster spawns, chosen by the plan or the tool ("safe"), or fallen back
        on (fallback) when the way to the start or the place can't be taken. The hearthstone is the shortest way
        there (the home city counts as safe); if it doesn't work, walk. "End on a map without monsters"
        (Advanced) is only the player's say over a fallback: a "safe" ending they chose is always done.
        The hearthstone here is the player's own box, "To end on a map without monsters, go home with the hearthstone first", and not the stones
        box (travel.stones_allowed): a run that stopped on a stuck walk the stones box kept from the stone
        ends the way this box says, like any other run."""
        if fallback and not self.p.get("end_safe", True):
            self.log(_("staying here: \"End on a map without monsters\" is unticked"), speak=True)
        elif atlas.zones(self.map_id()):
            if self._in_town():
                self.leave_monsters()         # (says so, and stays)
            elif self.p.get("end_with_hearthstone", False) and self.has_hearthstone():
                # stone: end-box - its own box "To end on a map without monsters, go home with the hearthstone first" (unticked unless changed),
                # not the stones box
                self.log(_("going home with the hearthstone"))
                if not self.go_home(tries=1):
                    self.leave_monsters()
            else:
                self.leave_monsters()
        self._finish_off()

    def restock_now(self, start: bool = False) -> bool:
        """Top up the profile's restock rules if they need it (storehouse first, then shops)."""
        rules: list[dict[str, Any]] = self.p.get("restock") or []
        if getattr(self, "restocking", False):
            if start:
                self.log(_("Restock now: a restock is already running."), speak=True)
            return False
        if not rules:
            if start:
                self.log(_("Restock now: no supply rules are configured in Character, Bag and supplies."), speak=True)
            return False
        from .. import town
        self.restocking = True            # its own walks to town must not restock again on the way
        try:
            return town.restock(as_bot(self), rules, start)
        finally:
            self.restocking = False

    def restock_on_the_way(self) -> None:
        """On a farm run's trip between maps, every restock_check_every seconds as the farm loop
        does: an item down to its min sends us to a town now, and the trip goes on from there (the
        travel loop plans again from wherever we are). Not on the walking assistant, not in a
        dungeon, not on a restock's own walk."""
        if not getattr(self, "on_farm_run", False) or self.walk_only or self.in_instance:
            return
        now = self.clock.time()
        if now - getattr(self, "restock_looked", 0.0) <= self.p.get("restock_check_every", 30):
            return
        self.restock_looked = now
        if not restarts.put_off(as_bot(self)):     # (the server restarts within minutes: after it)
            self.restock_now()

    POINT_NEAR = 20       # cells a patrol point may be moved to reach walkable ground

    def _point_loops(self, map_id: int, points: Sequence[Sequence[int]]
                     ) -> tuple[list[tuple[int, int]] | None, list[tuple[int, int]] | None]:
        """The patrol points as walked to, and as walked through a danger zone while we farm it (the
        same without farming inside zones, or on a map without one)."""
        zones = dangerzones.for_map(map_id) if self.p.get("hazard_farm", False) else ()
        if not zones:
            loop = self._patrol_points(map_id, points)
            return loop, loop
        drawn = self._patrol_points(map_id, points, ground=atlas.open_model(map_id, frozenset((zones[0].kind,))))
        if not drawn:
            return None, None
        closed = atlas.model(map_id)
        return [c for c in ground_loop(map_id, drawn) if closed.ok(*c)] or None, drawn

    def _patrol_points(self, map_id: int, points: Sequence[Sequence[int]], *,
                       ground: MapModel | None = None) -> list[tuple[int, int]] | None:
        """The player's patrol points that can be walked to from here: each on walkable ground (or
        the nearest such cell within POINT_NEAR), never on a map exit, in our part of the map. They
        were taken as typed: one in a wall or out of reach stopped the spot ("can't be reached"),
        one on a door walked us off the map once a lap. The others are said once; none left: the
        patrol goes at random. None for no points."""
        good, bad = usable_points(map_id, points, self.me(), ground=ground)
        for p in bad:
            self.log(_("patrol point {x},{y} can't be walked to on {map} - left out",
                       x=p[0], y=p[1], map=atlas.label(map_id)), speak=True)
        if bad and not good:
            self.log(_("no patrol point of this spot can be walked to: patrolling at random"), speak=True)
        return good or None

    def random_cell(self, map_id: int, area: Sequence[float] | None, me: dict[str, Any], radius: int = 40, *,
                    clear_of: Sequence[tuple[float, float, float]] = (),
                    keep_out: Sequence[tuple[float, float, float, float]] = ()) -> tuple[int, int] | None:
        """A walkable cell near us in the area that we can walk to: never on a map exit (stepping on
        one leaves the map mid-farm) and never in a part of the map walled off from ours (walk_to
        would find no way and stop the run). clear_of: circles (x, y, radius) it is never in - the
        bosses and elites the patrol keeps away from (bosses.no_go); keep_out: rectangles likewise
        (the map's boss and elite zones). None when no such cell turned up."""
        m = hazards.ground(self, map_id)      # (a danger zone we farm is open)
        x0, y0, x1, y1 = (int(v) for v in (area or (1, 1, atlas.maps()[map_id]["w"], atlas.maps()[map_id]["h"])))
        mx, my = cell_on(m, me["x"], me["y"])
        ours = m.comp_of(mx, my) if m.ok(mx, my) else None
        # On a map with one-way gates, only ground we can also walk back from: a cell past a gate
        # the wrong way would leave us stuck behind it (turkey cave is a maze of them).
        both = m.two_way(mx, my) if ours is not None and m.gate.any() else None
        for _try in range(60):
            c = (random.randint(*_near(x0, x1, mx, radius)),
                 random.randint(*_near(y0, y1, my, radius)))
            if not m.ok(*c) or m.portal[c[1], c[0]]:
                continue
            if clear_of and not bosses.clear_of(c, clear_of):
                continue
            if any(r[0] <= c[0] <= r[2] and r[1] <= c[1] <= r[3] for r in keep_out):
                continue
            if both is not None and c[1] * m.W + c[0] not in both:
                continue
            if both is None and ours is not None and m.comp_of(*c) != ours:
                continue
            return c
        return None


def usable_points(map_id: int, points: Sequence[Sequence[int]], me: dict[str, Any] | None,
                  near: int = 20, *, ground: MapModel | None = None
                  ) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """(the patrol points as walked to, the ones that can't be): each moved to the nearest walkable
    cell within near when it is a wall, never a map exit, in our part of the map (me). ground: the
    model they are walked on (the map with a danger zone open); else the map's own."""
    m = ground if ground is not None else atlas.model(map_id)
    mx, my = cell_on(m, me["x"], me["y"]) if me else (0, 0)
    ours = m.comp_of(mx, my) if me and m.ok(mx, my) else None
    good: list[tuple[int, int]] = []
    bad: list[tuple[int, int]] = []
    for p in points:
        c = (int(p[0]), int(p[1]))
        at = c if m.ok(*c) else m.nearest_walkable(c[0], c[1], near, comp=ours)
        if at is None or m.portal[at[1], at[0]] or (ours is not None and m.comp_of(*at) != ours):
            bad.append(c)
        else:
            good.append((int(at[0]), int(at[1])))
    return good, bad


def ground_loop(map_id: int, loop: list[tuple[int, int]], near: int = 20) -> list[tuple[int, int]]:
    """A ready patrol loop on a map with danger zones: each waypoint the model keeps off (a zone
    closed after the loop was worked out) moved to the nearest open cell, and a waypoint that then
    repeats the one before it left out. A waypoint with no open cell near is dropped."""
    m = atlas.model(map_id)
    out: list[tuple[int, int]] = []
    for c in loop:
        at = c if m.ok(*c) else m.nearest_walkable(c[0], c[1], near)
        if at is None:
            continue
        at = (int(at[0]), int(at[1]))
        if not out or out[-1] != at:
            out.append(at)
    if len(out) > 1 and out[0] == out[-1]:
        out.pop()
    return out or loop


def _next_clear(loop: list[tuple[int, int]], i: int,
                no_go: Sequence[tuple[float, float, float]],
                keep_out: Sequence[tuple[float, float, float, float]] = ()) -> tuple[tuple[int, int], int]:
    """The next cell of a patrol loop from i that keeps clear of the no-go circles and out of the
    keep_out rectangles, and the index after it. None does: the next one clear of the circles; every
    cell in them: the next one anyway (keep_away deals with what comes close)."""
    for rects in (keep_out, ()) if keep_out else ((),):
        for k in range(len(loop)):
            j = (i + k) % len(loop)
            if bosses.clear_of(loop[j], no_go) and not any(
                    r[0] <= loop[j][0] <= r[2] and r[1] <= loop[j][1] <= r[3] for r in rects):
                return loop[j], (j + 1) % len(loop)
    return loop[i], (i + 1) % len(loop)
