"""Walking on a map: key walks, getting unstuck, exits, monsters in the way, walking distances.

Part of the Bot class (engine/bot.py), which puts these mixins together; methods call each other
through self whatever part they live in.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from typing import Any

from ... import atlas, jsonio, travel
from ...atlaslib import MapModel, cell_on
from ...i18n import _, label_name
from .. import beasts, combat, fieldnotes, followopts, hazards, keepoff, poisonmap
from ...nearby import OWNER
from .base import (DIRECTIONS, GOAL_SEARCH, NPC_HP, STOPPING, GameLost, NoWay, Respawned, Stopped, WrongCharacter,
                   in_secret_room, note_failure, snap_map)
from .parts import as_bot, Parts


class WalkingMixin(Parts):
    NEAR_EVERY = 0.25     # seconds between "stop here?" checks while walking

    BLOCKING = 2.5        # a monster this close stands in our way, whichever side it is on

    AHEAD = 6.0           # ...and one this close in the direction we are walking

    ATTACK_LIMIT = 20     # times one walk may be broken off by a hit before it gives up as stuck

    JUMP_WAIT = 3.0       # seconds on a teleport pad before it counts as shut (the server moved
    JUMP_NEAR = 4.0       # us 0.4 s after the step); within this of the landing = moved
    JUMP_LIMIT = 6        # pads one walk may take: a loop of pads must not walk forever
    NPC_REPLANS = 10      # NPC cells newly seen that one walk plans round (a wandering one is always on a new one)

    DIST_LIMIT = 150      # steps the walking-distance search looks out to; further counts as out of reach
    # One round of a walk's readings taking this long means the game hung (a map loading, a pause
    # of its own), not that a wall is in the way: that time doesn't count towards a stuck. The
    # long-run simulator caught a hang of a few seconds mid-walk reading as a stuck and a step aside.
    GAME_STALL = 1.0
    # A walk's own time limit, from how far it goes: on foot at about WALK_RATE tiles a second,
    # with room for slow ground and the odd pause (a 400-tile hop takes about 100 s; the old fixed
    # 60 s called it stuck while it was still walking). Getting nowhere is caught on its own by
    # _no_progress, in 1.5 s, whatever the limit.
    WALK_RATE = 4.0
    WALK_SLACK = 1.5
    WALK_MIN = 60.0
    WALK_MAX = 600.0
    ATTACK_EVERY = 0.5    # seconds between "is anything casting at us?" looks while travelling
    _dists: tuple[int, tuple[int, int], Any, Any, bool] | None
    _unsticking: bool
    unstuck_moves = 0       # times get_unstuck took us to another map: no doing of the exit a trip was walking to
    _stone_withheld = ""    # the last get_unstuck kept the hearthstone back (the stones box is unticked): what it said
    _attack_look_at: float
    _attacks_ignored_until: float

    def walk_timeout(self, tiles: float) -> float:
        """The time limit for a walk of this many tiles (see WALK_RATE)."""
        return min(self.WALK_MAX, max(self.WALK_MIN, self.WALK_SLACK * tiles / self.WALK_RATE + 10.0))

    @staticmethod
    def _player_cells(snap: dict[str, Any]) -> set[tuple[int, int]]:
        """Other players block their current tile only outside towns and safe zones."""
        mid = snap_map(snap)
        if not mid:
            return set()
        me: dict[str, Any] = snap.get("self") or {}
        own_id = me.get("id")
        cells: set[tuple[int, int]] = set()
        for entity in snap.get("entities") or ():
            pid = entity.get("id")
            if (entity.get("kind") != "player" or not isinstance(pid, int) or pid <= 1000
                    or pid == own_id or OWNER in str(entity.get("name") or "")):
                continue
            x, y = entity.get("x"), entity.get("y")
            if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
                continue
            if not atlas.in_safe_zone(mid, x, y):
                cells.add((int(x + 0.5), int(y + 0.5)))
        return cells

    def _walk_snapshot(self) -> dict[str, Any]:
        try:
            return self.snap()
        except STOPPING:
            raise                   # a stop, a death or a lost agent must not look like "no NPCs"
        except Exception as e:
            note_failure(self, "reading NPC positions", e)
            return {}

    def _walk_obstacle_cells(self, dest: tuple[float, float], snap: dict[str, Any] | None = None, *,
                             include_players: bool = True) -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
        """Return occupied tiles and NPC clearance from one snapshot."""
        if snap is None:
            snap = self._walk_snapshot()
        solid: set[tuple[int, int]] = self._player_cells(snap) if include_players else set()
        clearance: set[tuple[int, int]] = set()
        ents: list[dict[str, Any]] = snap.get("entities") or []
        for e in ents:
            kind = e.get("kind")
            # an NPC's 20,000,000 HP makes it one whatever its kind: town guards come as kind "other",
            # a treasure chest as a "monster" (chests.py); walked round, as dev always did
            npc = kind == "npc" or (e.get("id", 0) < 0 and (e.get("maxhp") or 0) >= NPC_HP)
            if not npc or not isinstance(e.get("x"), (int, float)) or not isinstance(e.get("y"), (int, float)):
                continue
            # The client rounds positive map coordinates up at a half tile.
            x, y = int(e["x"] + 0.5), int(e["y"] + 0.5)
            solid.add((x, y))
            if math.hypot(x - dest[0], y - dest[1]) <= 2.5:
                continue
            clearance.update((x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
        return solid, clearance - solid

    def _walk_broken(self, me: dict[str, Any], moves: int) -> str | None:
        """Why a walk round breaks the walk off: "moved" (the player moved us while paused, or a
        `wait` was answered, since the walk began, or we were pulled into a danger zone: plan again
        from here), "near" (we must leave the poisoned map we farm: the caller does,
        engine/poisonmap), "bare" or "held" (on such a map, the fusion beast gone or the walking keys
        taken: poisonmap.walk_check), "attacked" (_broken_off), or None."""
        if getattr(self, "pause_moves", 0) != moves or hazards.pulled_in(as_bot(self), me):
            return "moved"      # (planned again from here; walk_to leaves a danger zone first)
        if poisonmap.walk_due(as_bot(self)):
            return "near"
        check = poisonmap.walk_check(as_bot(self))
        if check:
            return check
        return "attacked" if self._broken_off(me) else None

    def _broken_off(self, me: dict[str, Any]) -> bool:
        """A walk stops for an attack: our HP dropped (hit), or on a trip something casts at us.
        Never for a follower that only heals (followopts): it doesn't fight back, and a walk broken
        off at every hit would end as stuck."""
        broken = self.hit(me) or self.attacked_on_the_way()
        return broken and not followopts.heal_only(as_bot(self))

    def attacked_on_the_way(self) -> bool:
        """While travelling: a monster has cast at us (or our pet) lately - the walk stops for the
        fight, though our HP may not have dropped yet (a dodge, a shield, a pet hit). Only on a
        trip between maps: the farm loop's own walks pick their fights themselves. Looked at
        every ATTACK_EVERY seconds; never on the walking assistant (it never fights) or with
        fighting back off."""
        if (not getattr(self, "traveling", False) or self.in_fight or self.walk_only
                or getattr(self, "crossing_poison", False) or hazards.leaving(self)
                or not self.p.get("fight_back", True)):
            return False
        now = self.clock.time()
        if now < getattr(self, "_attacks_ignored_until", 0.0) or now < getattr(self, "_attack_look_at", 0.0):
            return False
        self._attack_look_at = now + self.ATTACK_EVERY
        if in_secret_room(self):
            return False      # nothing there can be fought: the walk goes on
        return bool(self.attackers())

    def ground(self, mid: int) -> MapModel:
        """The map model to walk on: atlas.model, except while walking out of a danger zone, when
        that zone is walkable so the way out can be planned, or farming inside one (engine/hazards)."""
        return hazards.ground(self, mid)

    def _keys_toward(self, me: dict[str, Any], target: tuple[float, float], tol: float) -> dict[int, tuple[int, str]]:
        """The arrow keys that walk from me to target, by axis (0 east-west, 1 north-south): (the way
        that coordinate goes, the key); none for an axis already there."""
        keys: dict[int, tuple[int, str]] = {}
        for axis in (0, 1):
            delta = target[axis] - (me["x"], me["y"])[axis]
            if abs(delta) > tol:
                sign = 1 if delta > 0 else -1
                keys[axis] = (sign, self.move_key(DIRECTIONS[(sign, 0) if axis == 0 else (0, sign)]))
        return keys

    def walk_diag(self, target: tuple[float, float], map_before: int | None = None, tol: float = 0.5, timeout: float | None = None, near: Callable[[dict[str, Any]], bool] | None = None) -> str:
        """Hold the east-west and the north-south key together, letting go of each once its
        coordinate is reached: on the slant while both are held, straight on after (the walk
        atlas diag_ok checked). If the game only follows one key at a time this is the old
        one-axis walk, so it never does worse. Returns what walk_axis returns. timeout: None
        works it out from the distance (walk_timeout)."""
        moves = getattr(self, "pause_moves", 0)
        me = self.look_after()
        if getattr(self, "pause_moves", 0) != moves:
            return "moved"      # (a pause, or a `wait` answered in it: planned again from here)
        held = self._keys_toward(me, target, tol)
        if not held:
            return "arrived"
        self.last_hp = me.get("hp")
        for _sign, k in held.values():
            self.hold(k)
        try:
            start = began = self.clock.time()
            left = sum(abs(target[a] - (me["x"], me["y"])[a]) for a in held)
            limit = self.walk_timeout(left) if timeout is None else timeout
            best, best_at = left, start
            near_at = 0.0
            while self.clock.time() - max(start, self.resumed_at) < limit:
                self.clock.wait(self.stop_event, 0.04)
                tick = self.clock.time()
                if map_before is not None and self.map_id() != map_before:
                    return "map"
                me = self.look_after()
                broken = self._walk_broken(me, moves)
                if broken:
                    return broken
                if self.clear_popups():
                    best_at = self.clock.time()
                held_up = self._stun_pause(me, tick, began)
                if held_up:
                    start += held_up          # (stunned: this time is neither the walk's nor a stuck's)
                    best_at = self.clock.time()
                    stop, near_at = self._stunned_look(near, me, near_at)
                    if stop:
                        return "near"
                    continue
                stop, near_at = self._near_due(near, me, near_at)
                if stop:
                    return "near"
                pos = (me["x"], me["y"])
                self._let_go_reached(held, target, pos, tol)
                if not held:
                    return "arrived"
                left = sum(abs(target[a] - pos[a]) for a in held)
                if left < best - 0.1:
                    best, best_at = left, self.clock.time()
                else:
                    best_at, stuck = self._no_progress(tick, best_at)
                    if stuck:
                        return "stuck"
            return "stuck"
        finally:
            for _sign, k in held.values():
                self.let_go(k)

    def _near_due(self, near: Callable[[dict[str, Any]], bool] | None, me: dict[str, Any],
                  near_at: float) -> tuple[bool, float]:
        """near() (a monster in sight? it reads the whole world) a few times a second, not every step:
        (stop the walk, when to ask next)."""
        if near is None or not self._look_now(near_at):
            return False, near_at
        return near(me), self.clock.time() + self.NEAR_EVERY

    def _stunned_look(self, near: Callable[[dict[str, Any]], bool] | None, me: dict[str, Any],
                      near_at: float) -> tuple[bool, float]:
        """A walk round spent stunned takes no step, but a fight carried on while walking (look_early
        set) goes on looking and pressing: a stun blocks moving only, skills are still cast. An
        ordinary walk's near() waits for the stun to end."""
        if getattr(self, "look_early", None) is None:
            return False, near_at
        return self._near_due(near, me, near_at)

    def _look_now(self, near_at: float) -> bool:
        """near() is due: its time has come, or look_early wants it sooner (a fight carried on while
        walking, whose next cast is due)."""
        early: Callable[[], bool] | None = getattr(self, "look_early", None)
        return self.clock.time() >= near_at or (early is not None and early())

    STUN_MOST = 7.0       # seconds in a row at speed 0 still taken for a stun (two in a row: 5.9 s at most, measured)
    STUN_GAP = 1.0        # seconds between two readings at speed 0 past which the second is a new stun
    STUN_LONG_GAP = 15.0  # ... unless the last one was past STUN_MOST this long ago: the same block still
                          # (a step aside, a fight between two walks), counted as a stuck, not paused again

    def _stun_pause(self, me: dict[str, Any], tick: float, began: float | None = None) -> float:
        """Seconds of this walk round spent stunned, else 0. The game gives the character a walking speed
        of 0 while a monster's stun holds it (agent 85 `speed`; measured 2026-12-09: 115 times out of 115
        right after Scare, Sigh of Death or Pester landed, ~3 s each): no walking happens then, and the
        walk took it for a stuck and stepped aside at random (45 times in 45 minutes). Past STUN_MOST in
        a row it is no stun any more (a real block, a long root): the walk counts it as before, and the
        next walk too while the speed stays 0. began: when this walk began (an earlier walk's reading counts
        nothing of this one). An agent without `speed` never pauses."""
        speed = me.get("speed")
        last: float | None = self.__dict__.get("_stun_tick")
        if speed != 0:            # (None: an agent before 85)
            self.__dict__["_stun_since"] = self.__dict__["_stun_tick"] = self.__dict__["_stun_long"] = None
            return 0.0
        since: float | None = self.__dict__.get("_stun_since")
        long_at: float | None = self.__dict__.get("_stun_long")
        if since is not None and long_at is not None and tick - long_at <= self.STUN_LONG_GAP:
            self.__dict__["_stun_tick"] = self.__dict__["_stun_long"] = tick
            return 0.0            # at 0 since a "stun" past STUN_MOST, never moving in between: no stun
        if since is None or last is None or tick - last > self.STUN_GAP:
            # a new stun: none under way, or the last reading at 0 is old (a walk that ended during a stun
            # left its start behind: the next one, minutes later, would have looked 7 s long at once)
            self.__dict__["_stun_since"] = since = tick
            self.__dict__["_stun_long"] = None
            last = None
            self._note_stun(me)
        self.__dict__["_stun_tick"] = tick
        if tick - since > self.STUN_MOST:
            self.__dict__["_stun_long"] = tick
            return 0.0
        if last is None:
            return 0.0
        return max(0.0, tick - max(last, began if began is not None else last))

    def _stunned_now(self) -> bool:
        """A stun under way (its last reading at 0 under STUN_GAP ago, under STUN_MOST long): no stuck."""
        since: float | None = self.__dict__.get("_stun_since")
        last: float | None = self.__dict__.get("_stun_tick")
        if since is None or last is None or self.__dict__.get("_stun_long") is not None:
            return False
        now = self.clock.time()
        return now - last <= self.STUN_GAP and now - since <= self.STUN_MOST

    def _note_stun(self, me: dict[str, Any]) -> None:
        """One field line a stun (kind "stun"): where, and the last monster cast that struck us (whose stun)."""
        notes: fieldnotes.Struck | None = getattr(self, "struck_notes", None)
        last = notes.last if notes is not None else None
        from ... import applog
        applog.field({"kind": "stun", "who": getattr(self, "character", None), "map": getattr(self, "_snap_map_id", None),
                      "ms": int(self.clock.time() * 1000), "at": [me.get("x"), me.get("y")],
                      "fight": bool(getattr(self, "in_fight", False)),
                      "struck_ago": None if last is None else round(self.clock.time() - last[0], 1),
                      "struck_skill": None if last is None else last[1], "struck_by": None if last is None else last[2]})

    def _no_progress(self, tick: float, best_at: float) -> tuple[float, bool]:
        """A walk round that got no closer: (when the walk last counted as moving, stuck?). A round
        whose readings took longer than GAME_STALL sat out a hung game - it starts the count again
        instead of adding to it; otherwise 1.5 s without getting closer is a stuck."""
        now = self.clock.time()
        if now - tick > self.GAME_STALL:
            return now, False
        return best_at, now - max(best_at, self.resumed_at) > 1.5

    def _let_go_reached(self, held: dict[int, tuple[int, str]], target: tuple[float, float],
                        pos: tuple[float, float], tol: float) -> None:
        """Let go of each held key whose coordinate is reached (it stays out of held)."""
        for axis in list(held):
            sign, k = held[axis]
            if (target[axis] - pos[axis]) * sign <= tol:
                self.let_go(k)
                del held[axis]

    def walk_axis(self, axis: int, target: float, map_before: int | None = None, tol: float = 0.5, timeout: float | None = None, near: Callable[[dict[str, Any]], bool] | None = None) -> str:
        """Hold one direction until that coordinate is reached.
        Returns 'arrived', 'stuck', 'map' (we changed map), 'near' (near() said stop) or 'moved'
        (the player moved us while paused: the caller plans again from here).
        timeout: None works it out from the distance (walk_timeout)."""
        moves = getattr(self, "pause_moves", 0)
        me = self.look_after()
        if getattr(self, "pause_moves", 0) != moves:
            return "moved"      # (as in walk_diag)
        pos = me["x"] if axis == 0 else me["y"]
        delta = target - pos
        if abs(delta) <= tol:
            return "arrived"
        if timeout is None:
            timeout = self.walk_timeout(abs(delta))
        sign = 1 if delta > 0 else -1
        k = self.move_key(DIRECTIONS[(sign, 0) if axis == 0 else (0, sign)])
        self.last_hp = me.get("hp")
        self.hold(k)
        try:
            start = began = self.clock.time()
            best, best_at = pos, start
            near_at = 0.0
            while self.clock.time() - max(start, self.resumed_at) < timeout:
                self.clock.wait(self.stop_event, 0.04)
                tick = self.clock.time()
                if map_before is not None and self.map_id() != map_before:
                    return "map"
                me = self.look_after()
                broken = self._walk_broken(me, moves)
                if broken:
                    return broken
                if self.clear_popups():
                    best_at = self.clock.time()      # the time the window held us doesn't count as stuck
                held_up = self._stun_pause(me, tick, began)
                if held_up:
                    start += held_up          # (stunned: this time is neither the walk's nor a stuck's)
                    best_at = self.clock.time()
                    stop, near_at = self._stunned_look(near, me, near_at)
                    if stop:
                        return "near"
                    continue
                # near() reads the whole world (is a monster in sight?): a few times a second is
                # plenty, where the position is read every step to stop on the right tile
                if near and self._look_now(near_at):
                    near_at = self.clock.time() + self.NEAR_EVERY
                    if near(me):
                        return "near"
                pos = me["x"] if axis == 0 else me["y"]
                if (target - pos) * sign <= tol:
                    return "arrived"
                if (pos - best) * sign > 0.1:
                    best, best_at = pos, self.clock.time()
                else:
                    best_at, stuck = self._no_progress(tick, best_at)
                    if stuck:
                        return "stuck"
            return "stuck"
        finally:
            self.let_go(k)

    def walk_to(self, cell: tuple[float, float], map_change: bool = False, near: Callable[[dict[str, Any]], bool] | None = None) -> str:
        """Walk to a cell on this map, around walls. Returns 'arrived', 'map', 'near' or 'stuck'."""
        mid = self.map_id()
        opened = hazards.open_kinds(self, mid)      # (a danger zone open: farming it, or walking out)
        m = self.ground(mid)
        cell = self._walk_goal(m, mid, cell, map_change)
        self.walk_target = (mid, cell)
        self.walk_leaves = map_change      # (a walk out of the map isn't broken off to leave it)
        attempt = 0
        attacks = 0           # hits that broke this walk off (see ATTACK_LIMIT)
        # Both direction keys at once, across open ground on the slant (walk_diag) - unless the
        # profile turns it off, or this walk already got stuck once: then one axis at a time.
        diagonal = self.p.get("walk_diagonal", True)
        replanned = False     # planned again once from a start cell the map calls a wall
        seen: set[tuple[int, int]] = set()   # NPC cells that came into view on the way
        self._walk_jumps = 0  # teleport pads taken on this walk (JUMP_LIMIT)
        while attempt < 4:
            over = self._walk_over(mid, opened)
            if over:
                self.stuck_in_a_row = 0
                return over
            me = self.me()
            here = cell_on(m, me["x"], me["y"])
            if not m.ok(*here):
                # standing on a cell the map calls a wall (pushed against an edge, a fractional
                # position): plan from the nearest walkable one, or there is "no way" from here
                here = m.nearest_walkable(here[0], here[1], 4) or here
            # NPCs and other players can't be walked through and the map doesn't know where they
            # stand: plan round them, read afresh each time the walk is planned again (the survey
            # once stood stuck behind a smithy's three NPCs).
            self._npcs_seen = seen      # (again each round: a walk made on the way had its own)
            hops = self._walk_plan_off(m, mid, here, cell, diagonal, map_change, replan=not replanned)
            if hops is None:
                # Re-read the position after a jump or when there is no way out of a wall cell.
                # A wall cell can mean a map change: the position was most likely read on the map we just
                # came to (a false "no way" after an exit crossing). Wait for the map change to
                # finish, then plan once more from a fresh reading.
                replanned = True
                if self.settled_map() != mid:
                    self.stuck_in_a_row = 0
                    return "map"
                continue
            if attempt == 0 and not replanned:
                self._speed_up(here, hops)
            stuck = self._walk_hops_go(hops, diagonal, mid if map_change else None, near)
            if stuck in ("map", "near"):
                self.stuck_in_a_row = 0
                return stuck
            if stuck in ("attacked", "moved", "bare", "held"):
                attacks = self._walk_interrupted(stuck, cell, attacks)
                if attacks < self.ATTACK_LIMIT:
                    continue      # re-plan from where the fight ended; not a stuck walk
                # Hit again and again with the fight never clearing the way: this used to re-plan
                # forever, so walk_to never returned. Give up the walk and let the caller plan.
                self.log(_("hit {n} times on the way - giving up this walk", n=attacks))
                return "stuck"
            stuck = self._pad_outcome(m, hops, here, cell, stuck)
            if stuck in ("jumped", "short", "player", "npc"):
                attempt += stuck not in ("jumped", "npc")     # (NPCs are bounded by NPC_REPLANS)
                continue          # a pad or a new blocker changed the route
            if stuck == "stuck":
                diagonal = False
            if not stuck:
                self.stuck_in_a_row = 0
                return "arrived"
            if self.clear_popups(force=True) or self.close_text_box():
                attempt += 1
                continue          # a window or a chat line held the keys, not a wall; walk again
            if self._walk_stuck(cell):
                return "stuck"
            attempt += not self._stunned_now()     # (a stun costs no attempt: it ends within STUN_MOST, or is a stuck)
        return "stuck"

    @staticmethod
    def hops_length(here: tuple[int, int], hops: list[tuple[int, int]]) -> int:
        """Steps along the planned hops (diagonal steps count one, as the game walks them)."""
        steps, at = 0, here
        for hop in hops:
            steps += max(abs(hop[0] - at[0]), abs(hop[1] - at[1]))
            at = hop
        return steps

    def _speed_up(self, here: tuple[int, int], hops: list[tuple[int, int]]) -> None:
        """A long walk on foot starts with a speed skill when one is up (Phase 1b item 4). Not on a
        beast (a Swift beast casts nothing and is faster anyway), not while a fight holds us, nor
        while the skills are held (skills_blocked: a walk to a corpse in a secret room)."""
        sb = getattr(self, "skillbook", None)
        if sb is None or not sb.ok or self.in_fight or self.walk_only or getattr(self, "skills_blocked", False):
            return
        if self.hops_length(here, hops) < combat.SPEED_WALK_MIN:
            return
        now = self.clock.time()
        if not any(sb.speed_skill(x) and sb.ready(x, now) for row in sb.slots.values() for x in row):
            return                # nothing ready: no need to ask the game about beasts
        if any(r.get("active") for r in beasts.owned(as_bot(self))):
            return
        press = sb.speed_now(now)
        if press and not self.dialog().get("open"):
            self.log(_("{skill} for a long walk", skill=press[1]))
            self.key(press[0])
            sb.hear_press(press[1])     # (a silent one: Shadow Steps - its sound is read now, not at the next fight)

    JUMP_GAIN = 10.0      # the landing must be this far along the planned way, ...
    JUMP_OFF_WAY = 1.5    # ... and within this of it
    JUMP_SEEN = 0.5       # seconds a jump has to move us half its length; else the game didn't take it...
    JUMP_REFUSED = 5.0    # ... and no other jump is tried on a walk for this long

    def _jump_ahead(self, hops: list[tuple[int, int]], solid: frozenset[tuple[int, int]] = frozenset()) -> bool:
        """On a long walk on foot, outside fights: jump backward (the Hunter's Escape: 12 tiles, free
        of the global cooldown, every 20 s) instead of walking those tiles (Phase 1b item 6; about
        0.9 s for 12 tiles against 2.9 s on foot). The game takes the jump only with a target
        selected, and jumps us straight away from it whatever way we face (seen in game
        2026-12-09): so only with a living monster selected that stands so that the landing,
        12 tiles away from it, lies on the planned way at least JUMP_GAIN steps on, the line there
        walkable. Turning to face away did nothing: 5,654 presses of a week's walks gave 424
        jumps. Not while the skills are held (skills_blocked), nor on a walk off from a boss, where
        the Escape jumps only back from the boss (engine/bossflight). True when we jumped."""
        sb = getattr(self, "skillbook", None)
        if (sb is None or not sb.ok or self.in_fight or self.walk_only or not hops
                or getattr(self, "skills_blocked", False) or self.__dict__.get("boss_flight") is not None):
            return False
        now = self.clock.time()
        if now < self.__dict__.get("jump_refused_until", 0.0):
            return False
        jump = sb.jump_back_for(now)
        if jump is None:
            return False
        at = self.me()           # (the cheap look first: most hops are too short for a jump)
        if self.hops_length((int(at["x"]), int(at["y"])), hops) < combat.JUMP_BACK + 3:
            return False
        snap = self.snap()
        me = snap["self"]
        here = (float(me["x"]), float(me["y"]))
        target = self._selected(snap)
        if target is None:
            return False          # nothing selected: the game wouldn't jump
        npcs, _clearance = self._walk_obstacle_cells(hops[0], snap, include_players=False)
        landing = combat.jump_landing(atlas.model(self.map_id()), me, target, solid=solid | npcs)
        if landing is None or self._along_way(here, hops, landing) is None:
            return False          # a wall on the line, or the jump would go off the way
        if any(r.get("active") for r in beasts.owned(as_bot(self))) or self.dialog().get("open"):
            return False
        landing_cell = (int(landing[0] + 0.5), int(landing[1] + 0.5))
        if landing_cell in self._player_cells(self._walk_snapshot()):
            return False
        press = sb.press_support(jump, now)
        if press is None:
            return False
        self.log(_("{skill} to jump ahead", skill=press[1]))
        self.key(press[0])
        end = self.clock.time() + self.JUMP_SEEN
        while self.clock.time() < end:
            self.sleep(0.1)
            at = self.me()
            if math.hypot(float(at["x"]) - here[0], float(at["y"]) - here[1]) >= combat.JUMP_BACK / 2:
                return True
        self.__dict__["jump_refused_until"] = self.clock.time() + self.JUMP_REFUSED
        return True               # pressed: whatever happened, the walk plans again from here

    def _selected(self, snap: dict[str, Any]) -> dict[str, Any] | None:
        """The living monster the game has selected (agent `mem ui` target), in this snapshot; None
        with nothing selected, a dead or unseen one, a player or an NPC."""
        try:
            ui: object = self.a.json("mem ui")
        except (OSError, ValueError):     # (a lost agent goes on up: the walk stops for it)
            return None
        tid: object = ui.get("target") if jsonio.is_object(ui) else None
        if not isinstance(tid, int) or tid >= 0:
            return None
        entities: list[dict[str, Any]] = snap.get("entities") or []
        e = next((x for x in entities if x.get("id") == tid), None)
        if e is None or e.get("kind") != "monster" or (e.get("hp") or 0) <= 0:
            return None
        return e

    def _along_way(self, here: tuple[float, float], hops: list[tuple[int, int]],
                   point: tuple[float, float]) -> float | None:
        """How far along the planned way (from here through the hops) the point lies, when it is
        within JUMP_OFF_WAY of it and at least JUMP_GAIN on; else None."""
        walked, at = 0.0, here
        best: float | None = None
        for hop in hops:
            seg = math.hypot(hop[0] - at[0], hop[1] - at[1])
            k = 0.0
            while k <= seg:
                t = k / seg if seg else 0.0
                x, y = at[0] + (hop[0] - at[0]) * t, at[1] + (hop[1] - at[1]) * t
                if math.hypot(point[0] - x, point[1] - y) <= self.JUMP_OFF_WAY and walked + k >= self.JUMP_GAIN:
                    best = walked + k if best is None else max(best, walked + k)
                k += 0.5
            walked += seg
            at = (float(hop[0]), float(hop[1]))
            if walked > combat.JUMP_BACK * 2:
                break
        return best

    def _walk_over(self, mid: int, opened: frozenset[str]) -> str | None:
        """Is a walk under way over before its next plan? "map": we moved on. "near": a danger zone
        opened or closed under it (a farm of one, engine/zonefarm), and the caller looks again with
        the ground as it is now. None: it goes on."""
        if self._left_map(mid):
            return "map"
        return "near" if hazards.open_kinds(self, mid) != opened else None

    def _left_map(self, mid: int) -> bool:
        """Moved on to another map (an exit crossed, a teleport, the game's own move): this map's
        walls say nothing about where we stand now, so the caller plans from there. On a trip the
        mount is taken again first, once a fight is behind us (mounting can take a moment). Standing
        in a danger zone (a fight's pull, a pause, a respawn), it walks out of it first."""
        if hazards.in_danger(as_bot(self)):      # (a way out that just failed included)
            hazards.require_out(as_bot(self))    # (engine/hazards; no walk goes on from a zone we can't leave)
        if self.map_id() != mid:
            return True
        if getattr(self, "traveling", False) and not self.in_fight and not in_secret_room(self):
            self._note_walk_left()
            beasts.ensure(as_bot(self), beasts.TRAVEL)
            return self.map_id() != mid
        return False

    def _note_walk_left(self) -> None:
        """On a trip or for the walking assistant: how far the walk under way still goes, which
        decides whether a beast is worth putting on (beasts.RIDE_MIN)."""
        target = getattr(self, "walk_target", None)
        if target is None or not (getattr(self, "traveling", False) or self.walk_only):
            return
        mid, cell = target
        self.walk_left = self.walk_dist({"self": self.me(), "map": {"id": mid}}, {"x": cell[0], "y": cell[1]})

    def _walk_interrupted(self, why: str, cell: tuple[int, int], attacks: int) -> int:
        """A walk broken off before it got anywhere: attacked (fight, and one more attack on this
        walk), moved by the player while paused (nothing to do: the walk plans again from
        where we now stand, and that is no stuck), or a poisoned map's "bare" or "held"
        (poisonmap.walk_stopped). Returns the walk's attack count."""
        if why in ("bare", "held"):
            poisonmap.walk_stopped(as_bot(self), why)     # (the stone or a beast back on)
        if why != "attacked":
            return attacks
        self._fight_on_the_way(cell)
        return attacks + 1

    def _obstacle_map(self, m: Any, cell: tuple[int, int], here: tuple[int, int], snap: dict[str, Any] | None = None,
                      passed: frozenset[tuple[int, int]] = frozenset()) -> tuple[Any, frozenset[tuple[int, int]]]:
        """Prefer clearance around NPC stalls, keeping the solid cells for a fallback."""
        solid, clearance = self._walk_obstacle_cells(cell, snap)
        solid -= passed
        clearance -= passed
        solid.discard(here)
        clearance.discard(here)
        clearance.discard(cell)
        blocked = solid | clearance
        return (m.without(blocked) if blocked else m), frozenset(solid)

    def _walk_plan_off(self, m: Any, mid: int, here: tuple[int, int], cell: tuple[int, int], diagonal: bool,
                       map_change: bool, *, replan: bool
                       ) -> list[tuple[int, int]] | None:
        """_walk_plan, on the map with walls round what this walk goes round rather than past, when
        it is made so (keepoff.around); with no way on that one - someone stands in the only way
        round - on the map as it is, unless the walk may go no other way."""
        round_them: tuple[keepoff.Planner, bool] | None = self.__dict__.get("walk_keep_off")
        if round_them is not None:
            plan, only = round_them
            off = plan(m, here, cell)
            if off is not m:
                try:
                    return self._walk_plan(off, mid, here, cell, diagonal, map_change, replan=replan)
                except NoWay:
                    if only:
                        raise
        return self._walk_plan(m, mid, here, cell, diagonal, map_change, replan=replan)

    def _walk_plan(self, m: Any, mid: int, here: tuple[int, int], cell: tuple[int, int], diagonal: bool,
                   map_change: bool, *, replan: bool
                   ) -> list[tuple[int, int]] | None:
        retries = 2
        passed: frozenset[tuple[int, int]] = frozenset()    # NPCs seen on the way, not planned round
        while True:
            snap = self._walk_snapshot()
            plan, solid = self._obstacle_map(m, cell, here, snap, passed)
            # what this plan has taken into account: any other NPC is new (ours too - we can stand on
            # the cell an NPC beside us rounds down to)
            self._planned_round = solid | passed | {here}
            goal = cell
            if not map_change and cell in solid:
                goal = plan.nearest_floor(*cell, 1) or cell
            try:
                return self._walk_hops(m, plan, mid, here, goal, diagonal, replan=replan, solid=solid)
            except NoWay:
                seen: set[tuple[int, int]] = getattr(self, "_npcs_seen", set())
                if not seen <= passed:
                    # an NPC met on the way shuts the only passage: walk on as if unseen - it may
                    # have moved by the time we are there, else the stuck handling deals with it
                    passed = frozenset(seen)
                    continue
                if not retries or not solid or not self._player_cells(snap):
                    raise
                if retries == 2 and replan and self._jump_ahead([cell]):
                    return None  # Escape was pressed. Start a new plan from the actual landing.
                retries -= 1
                self.sleep(self.NEAR_EVERY)

    def _fight_on_the_way(self, cell: tuple[int, int]) -> None:
        """A walk broken off by an attack: the walk is paused (no key held, nothing planned) while
        fight_back handles whoever attacks us, then it is planned again from wherever the fight
        ended, to the same goal. On a trip the pause and the way on are logged. An attack that
        leaves nothing to fight (a critter, a monster left alone on purpose) is not looked at again
        for a few seconds, so the walk doesn't stop and start at every step."""
        travelling = getattr(self, "traveling", False) and not self.walk_only
        if not travelling:
            self.fight_back()
            return
        self.log(_("attacked on the way - stopping to fight"))
        kills = self.kills
        self.fight_back()
        if self.kills == kills and self.attackers():
            self._attacks_ignored_until = self.clock.time() + 5.0
        self.log(_("walking on to {cell}", cell="%d,%d" % (int(cell[0]), int(cell[1]))))

    @staticmethod
    def _walk_goal(m: Any, mid: int, cell: tuple[float, float], map_change: bool) -> tuple[int, int]:
        """The cell to walk to: a walkable one, and never a ledge unless the walk leaves the map."""
        goal: tuple[int, int] = cell_on(m, cell[0], cell[1])
        if not m.ok(*goal):
            alt = m.nearest_walkable(goal[0], goal[1], GOAL_SEARCH)
            if not alt:
                raise Stopped(_("{cell} can't be reached on {map}", cell="%d,%d" % goal, map=atlas.label(mid)))
            goal = alt
        if m.directional[goal[1], goal[0]] and not map_change:
            # never end a walk on a ledge (a cliff edge, a raised table's rim): on one only the
            # step across it moves us, so a stop there is a stuck
            goal = m.nearest_floor(goal[0], goal[1], 3) or goal
        return goal

    @staticmethod
    def _walk_hops(m: Any, plan: Any, mid: int, here: tuple[int, int], cell: tuple[int, int],
                   diagonal: bool, replan: bool = False, *,
                   solid: frozenset[tuple[int, int]] = frozenset()) -> list[tuple[int, int]] | None:
        """The cells to walk through: straight there when the way is open, else round the walls.
        None (only when replan) when there is no way from a start cell this map calls a wall: the
        map has likely changed under us, so the caller reads again and plans once more."""
        corner = (cell[0], here[1])   # walk_axis goes east-west first, then north-south
        if diagonal and plan.diag_ok(here, cell):
            return [cell]
        if not diagonal and plan.line_ok(here, corner) and plan.line_ok(corner, cell):
            return [cell]
        # round the ledges if there is a way round, over them only when there isn't
        # every way that obeys the one-way gates first (round the ledges, then over them), and
        # only then a way through a gate: on rolling mountain the ledge-free way north runs
        # through a one-way Stone Gate the game won't let us through, while the way round over a
        # slope is open - asking for "no ledges" alone took the gate and stood stuck before it
        path = (plan.route(here, cell, avoid_directional=True, gates_fallback=False)
                or plan.route(here, cell))
        if not path and plan is not m:
            plan = m.without(solid) if solid else m
            # A gate-free BFS is a cheap rejection for disconnected NPC overlays. An exit can
            # route to any cell in its area, so leave those targets to the usual search.
            if not solid or plan.exit_at(cell) is not None or (
                plan.ok(*cell) and plan.multi_steps([here])[cell[1] * plan.W + cell[0]] >= 0
            ):
                path = (plan.route(here, cell, avoid_directional=True, gates_fallback=False)
                        or plan.route(here, cell))
        if not path:
            plan, path = WalkingMixin._walk_detour(plan, here, cell)
        if not path:
            if replan and not m.ok(*here):
                return None
            raise NoWay(_("no way from {a} to {b} on {map}", a="%d,%d" % here,
                            b="%d,%d" % cell, map=atlas.label(mid)))
        return plan.diag_hops(path) if diagonal else plan.waypoints(path)

    @staticmethod
    def _walk_detour(plan: Any, here: tuple[int, int], cell: tuple[int, int]) -> tuple[Any, list[tuple[int, int]] | None]:
        """No way over the map as drawn: through a stage barrier (Demon's Prison's gate 9), else
        to the teleport pad that leads on (fully mountain's mountain gate) - the walk then ends on
        the pad and walk_to plans again from where it lands. (model the path is on, path), path
        None when neither helps."""
        opened = plan.barriers_open() if hasattr(plan, "barriers_open") else None
        for model in (plan, opened) if opened is not None else (plan,):
            if model is not plan:
                path = model.route(here, cell)
                if path:
                    return model, path
            pad = model.jump_leg(here, cell) if hasattr(model, "jump_leg") else None
            if pad is not None:
                path = model.route(here, pad)
                if path:
                    return model, path
        return plan, None

    def _pad_outcome(self, m: Any, hops: list[tuple[int, int]], here: tuple[int, int],
                     cell: tuple[int, int], stuck: str | bool) -> str | bool:
        """What a walk round that went to a teleport pad (_walk_detour) comes to: "jumped" (the
        game moved us on: plan again from the landing), "stuck" (the pad is still shut, or this
        walk has taken JUMP_LIMIT pads), "short" (it ended before the pad). Any other round's
        result comes back as it was; a jump ahead of our own (_jump_ahead) is "jumped" too."""
        if stuck in ("player", "npc"):
            return stuck
        if stuck == "leapt":
            return "jumped"
        jump_at = getattr(m, "jump_at", None)
        last = hops[-1] if hops else here      # no hops: we already stand on the pad
        if jump_at is None or last == cell or jump_at(last) is None:
            return stuck
        took = self._took_jump(m, last)
        if took:
            self._walk_jumps = getattr(self, "_walk_jumps", 0) + 1
            if self._walk_jumps > self.JUMP_LIMIT:
                return "stuck"
            self.stuck_in_a_row = 0
            self.log(_("through the teleport at {cell}", cell="%d,%d" % last))
            return "jumped"
        if took is False:
            self.log(_("the way on at {cell} is still shut - its stage isn't cleared yet", cell="%d,%d" % last))
            return "stuck"
        return stuck or "short"

    def _took_jump(self, m: Any, pad: tuple[int, int]) -> bool | None:
        """After a walk to a teleport pad: True once the game has moved us to its landing, False
        when we still stand on the pad (shut until its stage is cleared), None when the walk
        ended somewhere else (planned again as usual). Waits a moment: the move comes from the
        server."""
        j = m.jump_at(pad)
        if j is None:
            return None
        deadline = self.clock.time() + self.JUMP_WAIT
        while True:
            me = self.me()
            if math.hypot(me["x"] - j["to"][0], me["y"] - j["to"][1]) <= self.JUMP_NEAR:
                return True
            on_pad = j["x1"] - 1 <= me["x"] <= j["x2"] + 1 and j["y1"] - 1 <= me["y"] <= j["y2"] + 1
            if not on_pad or self.clock.time() >= deadline:
                return False if on_pad else None
            self.clock.wait(self.stop_event, 0.1)

    def _walk_hops_go(self, hops: list[tuple[int, int]], diagonal: bool, leave: int | None,
                      near: Callable[[dict[str, Any]], bool] | None) -> str | bool:
        """Walk the hops: "map" or "near" (done early), "stuck", "attacked", "moved", "bare" or
        "held" (broken off: _walk_broken; "moved": the player moved us while paused), "leapt" (a
        jump ahead: plan again from where it landed), "player" or "npc" (one now stands on the leg:
        plan again), or False (all walked). leave: the map id when the walk is meant to leave it."""
        # Reuse the walk loop's periodic check so it releases held keys before replanning.
        blocked = ""
        # The game shows an NPC only from some way off: one the way wasn't planned round is walked
        # into (seen: Instructor Kay, three walks stuck on the same cell). Not without end: an NPC
        # that wanders is new on every step.
        seen: set[tuple[int, int]] = getattr(self, "_npcs_seen", set())
        known: set[tuple[int, int]] = set(getattr(self, "_planned_round", ())) | seen
        watch_npcs = len(seen) < self.NPC_REPLANS

        def stop_for_player(me: dict[str, Any]) -> bool:
            nonlocal blocked
            if near and near(me):
                return True
            snap = self._walk_snapshot()
            players = self._player_cells(snap)
            npcs: set[tuple[int, int]] = set()
            if watch_npcs:
                npcs = self._walk_obstacle_cells(hop, snap, include_players=False)[0] - known
            if not players and not npcs:
                return False
            here = (int(me["x"] + 0.5), int(me["y"] + 0.5))
            model = self.ground(snap_map(snap))
            if diagonal:
                steps = model.diag_steps(here, hop)
            else:
                corner = (hop[0], here[1])
                steps = model.diag_steps(here, corner) + model.diag_steps(corner, hop)
            ahead = {cell for _, cell in steps} - {here}
            seen.update(ahead & npcs)
            blocked = "npc" if ahead & npcs else "player" if ahead & players else ""
            return bool(blocked)

        for i, hop in enumerate(hops):
            self._note_walk_left()
            if self._jump_ahead(hops[i:]):
                return "leapt"
            if self.walk_only:
                beasts.keep_riding(as_bot(self))   # thrown off or refused earlier: back on between hops
            elif getattr(self, "traveling", False) and not self.in_fight:
                # the leg's start may have been too soon after a fight to mount: try again on the way
                beasts.keep_riding(as_bot(self), read_power=False)
            if diagonal:
                results: Any = [self.walk_diag(hop, leave, near=stop_for_player)]
            else:
                results = (self.walk_axis(axis, hop[axis], leave, near=stop_for_player) for axis in (0, 1))
            for r in results:
                if r == "near" and blocked:
                    return blocked
                if r in ("map", "near", "stuck", "attacked", "moved", "bare", "held"):
                    return r
        return False

    def _walk_stuck(self, cell: tuple[int, int]) -> bool:
        """A stuck walk: fight first, at every stuck (a monster in the way blocks us, and may be
        hitting us: turkey cave, two Orc Commanders stood on the character while the bot gave
        up), then step aside - or, after stuck_limit stucks in a row, the escape ladder. True when
        the walk ends here (the caller plans again from wherever we are)."""
        me = self.me()        # where the walk stopped, not where it began (the log misled us)
        if me.get("speed") == 0:
            self._stun_pause(me, self.clock.time())    # (its field line, once a stun)
            if self._stunned_now():
                return False      # stunned (speed 0): no stuck, no step aside - the walk goes on once it ends
        round_them: tuple[keepoff.Planner, bool] | None = self.__dict__.get("walk_keep_off")
        if round_them is not None and round_them[1]:
            return True       # a walk round a boss we fight, by that way only: no step aside (into it, maybe)
        self.stuck_in_a_row += 1
        # a game that ran out of memory freezes the character where it stands: that is no stuck
        self.check_game(force=True)
        at = "%d,%d" % (me["x"], me["y"])
        notes: fieldnotes.Struck | None = getattr(self, "struck_notes", None)
        if notes is not None:   # with the last monster cast on us: a stun the game shows nowhere looks like this
            read: Callable[[], object] | None = getattr(self, "attackers", None)
            if read is not None:
                read()          # the casts of the last seconds noted first (at most every 0.5 s)
            notes.stuck(self.clock.time(), getattr(self, "character", None), getattr(self, "_snap_map_id", None),
                        me, cell, self.stuck_in_a_row, bool(self.in_fight))
        if in_secret_room(self):
            return self._stuck_in_a_room(at)
        if not self.in_fight:
            self.fight_back()
            # (on the way out of a poisoned map, or of a zone still protected: only what blocks us)
            if self.walk_only or poisonmap.clearing(self) or hazards.clearing(as_bot(self)):
                self.clear_way(cell)
        if self.stuck_in_a_row >= self.p["stuck_limit"]:
            if getattr(self, "_unsticking", False) or self.in_fight or hazards.leaving(self):
                return True          # get_unstuck tries its next way out / the fight skips this monster /
                                     # the way out of a zone takes another cell
            if self.get_unstuck(at):
                return True          # moved away: the caller plans again from here
            if self.world_frozen():
                # nothing moves in the game at all: the game froze, not the character stuck
                # (the window closes it, opens it again and the run carries on)
                raise GameLost(_("the game seems frozen: nothing in it has moved - it is opened again"))
            if self._stone_withheld:
                # one way out was kept from us on purpose: the stop says so (its reason is what the run, the
                # results and the player who asked for it are told)
                held = Stopped(self._stone_withheld)
                held.told = True        # (_stone_out said it aloud already: the run's end writes it down only)
                raise held
            raise Stopped(_("stuck near {cell} and every way out failed - stopping", cell=at))
        self._step_aside(at)
        return False

    def _step_aside(self, at: str) -> None:
        self.log(_("stuck near {cell}, stepping aside", cell=at))
        self.key(self.move_key(random.choice(list(DIRECTIONS.values()))), 400)

    def _stuck_in_a_room(self, at: str) -> bool:
        """A stuck walk in a secret room (a corpse, the Manager, the storehouse): a step aside, and after
        stuck_limit stucks in a row the walk is left - nothing is fought, and no exit or hearthstone
        takes us out. True when the walk ends here."""
        if self.stuck_in_a_row < self.p["stuck_limit"]:
            self._step_aside(at)
            return False
        if self.world_frozen():
            raise GameLost(_("the game seems frozen: nothing in it has moved - it is opened again"))
        self.stuck_in_a_row = 0
        self.log(_("stuck near {cell} in the secret room - leaving that walk", cell=at))
        return True

    def get_unstuck(self, at: str) -> bool:
        """Stuck again and again in one place: fight what is near, then try every way out before
        giving up - push each way, walk to another spot on the map, leave the map by its nearest
        exit, and last the hearthstone, only when the stones box is ticked (_stone_out; neither where
        we must stay: _must_stay; no stone in a town). True once we are away from here (or on another
        map); False when every way out failed - _walk_stuck then stops the run."""
        self._unsticking = True
        self._stone_withheld = ""
        try:
            self.log(_("stuck {n} times near {cell} - fighting, then trying to get out", n=self.stuck_in_a_row,
                       cell=at), speak=True)
            mid, start = self.map_id(), self.me()
            m = self.ground(mid)
            # Never the hearthstone for a follower that only heals: it fights nothing, so a monster in
            # the way stays there, and the stone would take it out of its player's dungeon.
            home = not followopts.heal_only(as_bot(self))
            # Never off the map in a dungeon or a wedding hall (the day's visit is lost: the bot never
            # leaves one by itself); never the hearthstone in a town, where it only lands us in a town
            # again for its cooldown (the exit stays: a trip that crosses the town plans again from it).
            stay = self._must_stay(mid)
            in_town = atlas.in_town(mid, float(start.get("x", 0.0)), float(start.get("y", 0.0)))
            ways: list[Callable[[], bool]] = [lambda: self._push_out(mid, start), lambda: self._walk_out(m, mid, start)]
            if not stay:
                ways.append(lambda: self.leave_by_exit(m, start) and self._away(mid, start))
            if not stay and not in_town:
                ways.append(lambda: home and self._stone_out(at))
            steps = tuple(ways)
            for step in steps:
                self.fight_back()
                try:
                    if step():
                        self.unstuck_moves += self.map_id() != mid
                        return True
                except (Respawned, GameLost, WrongCharacter):
                    raise           # the game gone or another character in it: not a way out that failed
                except Stopped as e:
                    if self.stop_event.is_set() or e.final:
                        raise           # Stop, or a rule that ends the run (it may not come again)
                    # this way out failed (no route, a key refused...): try the next one
            return False
        finally:
            self._unsticking = False
            self.stuck_in_a_row = 0

    def _stone_out(self, at: str) -> bool:
        """The hearthstone, the very last way out of a stuck walk - and only when the player lets the bot
        use stones on its own (travel.stones_allowed: the stones box, travel.STONES_BOX). Unticked it stays
        where it is, however stuck the character is: said aloud at once (the guard that ends the run may be
        minutes at its work), and kept in _stone_withheld, which _walk_stuck turns into the reason of the
        stop. With no hearthstone at hand there is nothing held back, and nothing to say (a hotkey set for
        it counts as one at hand: has_hearthstone). True once the stone took us away."""
        if not self.has_hearthstone():
            return False
        if not travel.stones_allowed(self.p):
            said = _("stuck near {cell}; the hearthstone was not used because \"{box}\" is unticked", cell=at,
                     box=label_name(_(travel.STONES_BOX)))
            self._stone_withheld = said
            self.log(said, speak=True)
            return False
        # stone: box - the stones box (travel.stones_allowed), asked just above
        return self.go_home(tries=1)

    def _must_stay(self, mid: int) -> bool:
        """Stuck here, must the way out stay on this map (no exit, no hearthstone)? In a dungeon, a
        wedding hall or a secret room, or inside an instance (a follower in its player's dungeon too)."""
        from .. import dungeonhold
        return bool(dungeonhold.kept(mid) or getattr(self, "in_instance", False)
                    or atlas.kind(mid) == "secret_room")

    def _away(self, mid: int, start: dict[str, Any]) -> bool:
        """On another map, or 6 tiles or more from where the stuck was."""
        if self.map_id() != mid:
            return True
        me = self.me()
        return math.hypot(me["x"] - start["x"], me["y"] - start["y"]) >= 6

    def _push_out(self, mid: int, start: dict[str, Any]) -> bool:
        for d in random.sample(list(DIRECTIONS.values()), 4):
            if poisonmap.push_leads_in(as_bot(self), mid, self.me(), d):
                continue          # (never a push through a door into the poison)
            self.key(self.move_key(d), 1000)
            self.fight_back()
            if self._away(mid, start):
                self.log(_("got out by pushing {way}", way=d))
                return True
        return False

    def _walk_out(self, m: Any, mid: int, start: dict[str, Any]) -> bool:
        for _try in range(3):
            cell = self.escape_cell(m, start)
            if cell is None:
                return False
            self.stuck_in_a_row = 0
            self.walk_to(cell)
            if self._away(mid, start):
                self.log(_("got out: walked to {cell}", cell="%d,%d" % cell))
                return True
        return False

    def escape_cell(self, m: Any, me: dict[str, Any], near: int = 10, far: int = 30) -> tuple[int, int] | None:
        """A walkable cell 10-30 tiles away that we can reach and come back from, off every exit."""
        x0, y0 = cell_on(m, me["x"], me["y"])
        both = m.two_way(x0, y0) if m.ok(x0, y0) else None
        for _try in range(80):
            c = (x0 + random.randint(-far, far), y0 + random.randint(-far, far))
            if not m.ok(*c) or m.portal[c[1], c[0]] or math.hypot(c[0] - x0, c[1] - y0) < near:
                continue
            if both is not None and c[1] * m.W + c[0] not in both:
                continue
            return c
        return None

    def leave_by_exit(self, m: Any, me: dict[str, Any], why: str | None = None) -> bool:
        """Walk off this map through whichever exit is the shortest walk from here."""
        here = cell_on(m, me["x"], me["y"])
        best = None
        for e in atlas.maps().get(m.id, {}).get("exits", []):
            if e.get("dest") is None or not e.get("stand") or poisonmap.barred_exit(as_bot(self), m.id, e["dest"]):
                continue
            path = m.route(here, tuple(e["stand"]))
            if path and (best is None or len(path) < best[0]):
                best = (len(path), e)
        if best is None:
            return False
        e = best[1]
        self.log(why or _("leaving {map} for {dest} to get unstuck", map=atlas.label(m.id),
                          dest=atlas.label(e["dest"])))
        self.stuck_in_a_row = 0
        self.cross_exit({"map": m.id, "stand": e["stand"], "rect": e["rect"], "dest": e["dest"]})
        return True

    def blocking(self, me: dict[str, Any], e: dict[str, Any], toward: tuple[float, float] | None = None) -> bool:
        """Standing in our way: right against us, or a few steps ahead on the way to toward (a
        little zombie 3.3 steps ahead held the survey in corpse cave, 2026-10-11)."""
        dx, dy = e["x"] - me["x"], e["y"] - me["y"]
        d = math.hypot(dx, dy)
        if d <= self.BLOCKING:
            return True
        if toward is None or d > self.AHEAD:
            return False
        tx, ty = toward[0] - me["x"], toward[1] - me["y"]
        t = math.hypot(tx, ty)
        return t > 0.5 and (dx * tx + dy * ty) / (d * t) >= 0.5       # within 60 degrees of our way

    def clear_way(self, toward: tuple[float, float] | None = None) -> None:
        """Walking without fights (the walking assistant, the survey) and stuck: monsters standing
        right against us block the way as walls do, and riding past them doesn't work (corpse
        cave 2026-10-11: two zombies and two ghouls held the survey there for half an hour while
        fight_back, off for these walks, did nothing). Fight those - only those - and walk on.
        Walking out of a poisoned map or a danger zone, only while it still may fight there: asked
        again between the fights (a protection lost in one ends them)."""
        if in_secret_room(self):
            return              # nothing there can be fought
        def may_clear() -> bool:
            return poisonmap.clearing(self) or hazards.clearing(as_bot(self))
        on_the_way_out = may_clear()
        was = self.walk_only
        self.walk_only = False
        try:
            for fought in range(6):
                if on_the_way_out and fought and not may_clear():
                    return
                snap = self.snap()
                me = snap["self"]
                close = [e for e in self.targets(snap) if self.blocking(me, e, toward)]
                if not close:
                    return
                if not self.modes_done:
                    self.modes_done = True
                    self.set_modes()
                self.log(_("{name} is in the way - fighting it", name=close[0]["name"]))
                self.fight(close[0])
        finally:
            self.walk_only = was

    def walk_dist(self, snap: dict[str, Any], e: dict[str, Any], limit: float | None = None) -> float:
        """Steps from us to the monster, around walls and one-way doors. In a maze the nearest one
        in a straight line can be a long walk round a wall (turkey cave), so targets are chosen by
        this. A straight walkable line needs no search; otherwise one search per cell we stand
        on, reused while we have moved less than two steps. math.inf when it is further than
        limit, or out of reach. Real steps (atlaslib steps), not the route search's cost: that adds
        up to 4 a step beside walls, and on patrol loops it left a third of the monsters within
        chase_range - most of them in caves - alone until they attacked."""
        me = snap["self"]
        straight = math.hypot(e["x"] - me["x"], e["y"] - me["y"])
        if limit is not None and straight > limit:
            return math.inf
        try:
            mid = snap_map(snap)
            m = self.ground(mid)
        except STOPPING:
            raise
        except Exception as exc:
            note_failure(self, "the map data", exc)
            return straight
        here = cell_on(m, me["x"], me["y"])
        cell = (int(round(e["x"])), int(round(e["y"])))
        if not m.ok(*cell):
            hazard = getattr(m, "hazard", None)
            if hazard is not None and hazard[cell[1], cell[0]]:
                # out in the lava, where we don't walk: fought from the nearest safe ground within
                # our reach, or left alone when no safe ground is that close
                rng = max(3.0, self.reach())
                near = m.nearest_walkable(cell[0], cell[1], int(rng))     # (a square search: corners further)
                if not near or math.hypot(near[0] - cell[0], near[1] - cell[1]) > rng:
                    return math.inf
                cell = near
            else:
                cell = m.nearest_walkable(cell[0], cell[1], 3)
                if not cell:
                    return straight     # standing where the map says wall: the map is wrong, not the monster
        if m.ok(*here) and m.line_ok(here, cell):
            return straight
        c = self._dists
        if not c or c[0] != mid or c[2] is not m or abs(c[1][0] - here[0]) + abs(c[1][1] - here[1]) > 2:
            src = here if m.ok(*here) else m.nearest_walkable(here[0], here[1], 4)
            if not src:
                return straight
            steps_arr = getattr(m, "steps_arr", None)
            field = steps_arr(src, limit=self.DIST_LIMIT) if steps_arr else m.steps(src, limit=self.DIST_LIMIT)
            c = self._dists = (int(mid), here, m, field, steps_arr is None)
        d = c[3].get(cell[1] * m.W + cell[0], -1) if c[4] else int(c[3][cell[1] * m.W + cell[0]])
        if d < 0:
            return math.inf
        return d if limit is None or d <= limit else math.inf
