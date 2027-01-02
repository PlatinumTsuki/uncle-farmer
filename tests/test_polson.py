# pyright: reportPrivateUsage=false
"""Polson Wetland (5141), poisoned all over (engine/poisonmap): a farm of it goes in only with the
Poison Immunity talent or a ready Fierce fusion beast, waits at its door for the fusion power, walks
out before it runs out, and nothing else swaps or takes off the beast there. Following, `come`, a
walk, a death, the end of a run and a player's Stop keep their own rules.

The rules run on a small stand-in bot on the real map data; whole runs on the pretend game
(tests/simgame.py), where a character on the poisoned map with nothing protecting it loses 45 % of
its HP a pulse."""

from __future__ import annotations

import gettext
import math
import os
import random
import threading
from collections.abc import Callable
from typing import Any, cast

import pytest

import simgame
from conftest import Clock, as_bot, returning
from unclefarmer import atlas, catalog, dangerzones, messages, paths, settings, stats
from unclefarmer.engine import (beasts, chain, dungeonhold, follow, hazards, keyboard, logout, poisonmap, script, survey,
                                zonefarm)
from unclefarmer.engine.bot import Bot
from unclefarmer.engine.botparts.base import RESPAWN, FarmRefused, Respawned, Stopped
from unclefarmer.engine.botparts.health import HealthMixin
from unclefarmer.engine.botparts.travel import TravelMixin
from unclefarmer.engine.botparts.walking import WalkingMixin
from unclefarmer.engine.runner import Run
from unclefarmer.link import AgentLink

POLSON, WILDS, CAVE, PORT, TOWN = 5141, 1061, 5142, 5143, 1041
Said = list[tuple[str, bool]]


# ------------------------------------------------------------------ a stand-in bot on the real map

def _beast(i: int = 501, name: str = "Shadow Wolf", kind: str = "fierce", **kw: Any) -> dict[str, Any]:
    return dict({"id": i, "name": name, "kind": kind, "active": False, "usable_at": 0, "expires_at": 0}, **kw)


def _on_beast(**kw: Any) -> dict[str, Any]:
    return _beast(active=True, **kw)


class Fake:
    """What engine/poisonmap reads and does: walking is instant, a door crosses at once."""

    def __init__(self, mid: int, x: float, y: float, rows: list[dict[str, Any]] | None = None, *,
                 talent: bool = False, power: float = 100.0, **profile: Any) -> None:
        self.mid, self.pos, self.clock = mid, (float(x), float(y)), Clock()
        self.zone = hazards.ZoneState()
        self.rows = rows if rows is not None else [_beast()]
        self.p = dict(settings.PROFILE_DEFAULTS,       # (the stones box ticked: the stone may be used)
                      **dict({"fight_beast": "Shadow Wolf", "use_travel_items": True}, **profile))
        self.talent, self.power = talent, power
        self.agent_sheet, self.walk_only, self.coming = True, False, False
        self.following: str | None = None
        self.agent_version, self.in_fight = 99, False
        self.stop_event = threading.Event()
        self.lines: Said = []
        self.walked: list[tuple[float, float]] = []
        self.crossed: list[dict[str, Any]] = []
        self.stones = 0
        self.stone = True                      # carries a hearthstone, which takes it home
        self.stuck = False                     # walks and doors get nowhere
        self.hit_by: set[int] = set()
        self.beasts_refused: dict[int, float] = {}
        self.last_combat = self.last_attacked = -1e9
        self.last_beast_change = self.resumed_at = 0.0
        self.cursor = 0
        self.crossing_poison = self.farmed = False
        self.kills = 0
        self._snap_map_id = mid
        self.tally: stats.Tally | None = None

    @property
    def a(self) -> Fake:
        return self

    def json(self, line: str) -> Any:
        if line == "mem skills":
            return {"talents": [{"id": 1, "b": 1 if self.talent else 0, "name": "Poison Immunity"}]}
        if line == "mem beasts":
            return [dict(r) for r in self.rows]
        if line == "mem self":
            return self.me()
        return {}

    def send(self, line: str) -> str:
        return "asked"

    def map_id(self) -> int:
        return self.mid

    def me(self) -> dict[str, Any]:
        return {"x": self.pos[0], "y": self.pos[1], "hp": 1000, "maxhp": 1000,
                "sheet": {"fusion": self.power, "age": 0}}

    def snap(self) -> dict[str, Any]:
        return {"self": self.me(), "map": {"id": self.mid}, "entities": []}

    def _where(self) -> tuple[int, float, float]:
        return self.mid, self.pos[0], self.pos[1]

    def attackers(self) -> set[int]:
        return self.hit_by

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append((line, speak))

    def said(self, start: str, spoken: bool = False) -> list[str]:
        return [line for line, speak in self.lines if line.startswith(start) and (speak or not spoken)]

    def walk_to(self, cell: tuple[float, float], map_change: bool = False, near: Any = None) -> str:
        self.walked.append(cell)
        if self.stuck:
            return "stuck"
        self.pos = (float(cell[0]), float(cell[1]))
        return "arrived"

    def cross_exit(self, leg: dict[str, Any]) -> None:
        if poisonmap.barred(as_bot(self), leg) or self.stuck:
            return
        self.crossed.append(leg)
        point = poisonmap._arrival(leg["dest"], leg["map"]) or (10, 10)
        self.mid, self.pos = leg["dest"], (float(point[0]), float(point[1]))
        self._snap_map_id = self.mid

    def has_hearthstone(self) -> bool:
        return self.stone

    def go_home(self, tries: int = 3) -> bool:
        self.stones += 1
        self.mid, self.pos = TOWN, (100.0, 100.0)
        self._snap_map_id = TOWN
        return True

    def ask_sheet(self, force: bool = False) -> None:
        pass

    def panel_cursor(self, panel: int, index: int, size: int) -> bool:
        self.cursor = index
        return True

    def key(self, k: str, ms: int = 60) -> None:
        row = self.rows[self.cursor]
        was = row["active"]
        for r in self.rows:
            r["active"] = False
        row["active"] = not was

    def sleep(self, seconds: float) -> None:
        self.clock.advance(seconds)

    def check(self) -> None:
        pass

    def look_after(self, me: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.me()

    def fight_back(self) -> None:
        self.hit_by = set()

    def bag_check(self) -> bool:
        return False

    def travel(self, mid: int, cell: tuple[float, float] | None = None) -> None:
        self.mid, self.pos = mid, cell or (10.0, 10.0)
        self._snap_map_id = mid

    def on(self) -> bool:
        return any(r["active"] for r in self.rows)


DEEP = (200.0, 25.0)                      # well inside, north of the middle


def test_the_poisoned_map_is_not_a_closed_zone() -> None:
    """Closing it would cut the map in two, and the guard would silently do nothing."""
    assert not dangerzones.for_map(POLSON) and dangerzones.poisoned(POLSON) is not None
    assert not atlas.model(POLSON).has_zones
    assert dangerzones.poisoned(WILDS) is None and dangerzones.poisoned(None) is None


@pytest.mark.parametrize("pick,rows,why", [
    ("none", [_beast()], "choose"),
    ("auto", [_beast(3, "Wind Spirit Guardian", "swift")], "choose"),
    ("Wind Spirit Guardian", [_beast(3, "Wind Spirit Guardian", "swift")], "swift"),
    ("New Beast", [_beast(4, "New Beast", "unknown")], "unknown"),
    ("Shadow Wolf", [_beast(expires_at=1)], "choose"),
    ("Shadow Wolf", [], "choose"),
])
def test_a_farm_without_protection_is_refused(pick: str, rows: list[dict[str, Any]], why: str) -> None:
    b = Fake(WILDS, 312, 297, rows, fight_beast=pick)
    with pytest.raises(FarmRefused) as refused:
        poisonmap.start(as_bot(b), POLSON, False)
    assert str(refused.value).startswith("not farming Polson Wetland") and not refused.value.started
    spoken = [line for line, speak in b.lines if speak]
    assert len(spoken) == 1
    assert {"choose": "not farming", "swift": "Wind Spirit Guardian is a Swift",
            "unknown": "New Beast isn't"}[why] in spoken[0]
    with pytest.raises(FarmRefused):
        poisonmap.start(as_bot(b), POLSON, False)
    assert len([line for line, speak in b.lines if speak]) == 1            # said once a run
    assert not b.walked and not b.crossed


def test_an_old_agent_cannot_read_the_power_and_refuses() -> None:
    b = Fake(WILDS, 312, 297)
    b.agent_sheet, b.agent_version = False, 42
    with pytest.raises(FarmRefused):
        poisonmap.start(as_bot(b), POLSON, False)
    assert b.said("fusion power can't be read (the game's agent is too old", spoken=True)


def test_the_talent_or_a_ready_fierce_beast_lets_the_farm_start() -> None:
    b = Fake(WILDS, 312, 297, [], talent=True, fight_beast="none")
    poisonmap.start(as_bot(b), POLSON, False)
    assert b.zone.poison.farm == POLSON and b.zone.poison.how == "talent" and not b.lines
    b = Fake(WILDS, 312, 297, power=3.0)                   # low power is waited for, not refused
    poisonmap.start(as_bot(b), POLSON, False)
    assert b.zone.poison.farm == POLSON and b.zone.poison.how == "beast"
    b = Fake(WILDS, 312, 297)
    poisonmap.start(as_bot(b), WILDS, False)               # another map, or a dungeon: nothing to do
    assert b.zone.poison.farm is None


def test_a_talent_that_cannot_be_read_is_asked_again() -> None:
    b = Fake(WILDS, 312, 297, talent=True)
    answers = [{"error": "busy"}, {"error": "busy"}]
    real = b.json
    b.json = lambda line: answers.pop() if line == "mem skills" and answers else real(line)  # type: ignore[method-assign]
    assert poisonmap.immune(as_bot(b), fresh=True) and not answers
    b.json = lambda line: {"error": "busy"}                                 # type: ignore[method-assign]
    b.clock.advance(5.0)
    assert poisonmap.immune(as_bot(b))                       # read on a moment ago: not said to be off
    b.clock.advance(60.0)
    assert not poisonmap.immune(as_bot(b))


@pytest.mark.parametrize("talent,swapped", [(False, False), (True, True)])
def test_the_beast_on_is_never_swapped_nor_taken_off_on_the_map(talent: bool, swapped: bool) -> None:
    rows = [_beast(), _on_beast(i=3, name="Wind Spirit Guardian", kind="swift", speed=4.2)]
    b = Fake(POLSON, *DEEP, rows, talent=talent)
    beasts.ensure(as_bot(b), beasts.FIGHT)
    assert (b.rows[0]["active"] is True) is swapped
    b.clock.advance(beasts.GAP)
    beasts.off(as_bot(b))
    assert b.on() is not swapped
    b.rows[0]["active"] = b.rows[1]["active"] = False
    b.clock.advance(beasts.GAP)
    beasts.ensure(as_bot(b), beasts.TRAVEL)                  # one goes on when none is: an emergency
    assert b.on()


def test_off_the_map_the_beasts_work_as_ever() -> None:
    b = Fake(WILDS, 312, 297, [_on_beast()])
    beasts.off(as_bot(b))
    assert not b.on()


# ------------------------------------------------------------------ the way out

def test_out_through_the_nearest_of_the_two_safe_doors_never_the_cave() -> None:
    b = Fake(POLSON, 398, 390, [_on_beast()])                # by the cave's door
    poisonmap.require_out(as_bot(b), "end")
    assert b.mid == PORT and [leg["dest"] for leg in b.crossed] == [PORT]
    b = Fake(POLSON, 10, 30, [_on_beast()])
    poisonmap.require_out(as_bot(b), "end")
    assert b.mid == WILDS and b.said("out of Polson Wetland", spoken=True)


@pytest.mark.parametrize("why,stone", [("beast", True), ("talent", False), ("power", False), ("end", False)])
def test_nothing_protecting_us_the_hearthstone_first(why: str, stone: bool) -> None:
    b = Fake(POLSON, *DEEP, [_on_beast()])
    poisonmap.require_out(as_bot(b), why)
    assert (b.stones == 1) is stone and b.mid == (TOWN if stone else WILDS)


@pytest.mark.parametrize("why, on", [("beast", True), ("end", False), ("short", True)])
def test_with_the_stones_box_unticked_polson_is_left_on_foot_or_on_a_beast_never_by_the_stone(
        why: str, on: bool) -> None:
    b = Fake(POLSON, *DEEP, [_on_beast() if on else _beast()], use_travel_items=False)
    poisonmap.require_out(as_bot(b), why)
    assert b.stones == 0 and b.mid != POLSON and b.crossed
    if why == "beast" or not on:
        assert b.said("the hearthstone was not used to leave Polson Wetland", spoken=True)


def test_with_the_stones_box_unticked_a_way_out_that_fails_leaves_the_character_and_says_why() -> None:
    b = Fake(POLSON, *DEEP, [_on_beast()], use_travel_items=False)
    b.stuck = True
    with pytest.raises(Stopped) as stop:
        poisonmap.require_out(as_bot(b), "end")
    assert b.stones == 0 and stop.value.stuck_in_zone and "the hearthstone was not used because" in str(stop.value)


def test_with_the_stones_box_unticked_a_walk_is_not_broken_off_for_a_stone() -> None:
    b = Fake(POLSON, *DEEP, [_beast()], use_travel_items=False)
    b.crossing_poison = True
    b.zone.poison.stone_at = -math.inf
    b.last_attacked = b.clock.time()                  # (no beast goes on right after an attack)
    b.last_combat = b.clock.time()
    assert poisonmap.walk_check(as_bot(b)) == ""


def test_without_a_beast_or_a_stone_a_beast_goes_on_then_the_walk() -> None:
    b = Fake(POLSON, *DEEP, [_beast(3, "Wind Spirit Guardian", "swift", speed=4.2)])
    b.stone = False
    poisonmap.require_out(as_bot(b))
    assert b.mid == WILDS and b.on()


def test_the_stone_when_the_power_will_not_last_to_a_door() -> None:
    b = Fake(POLSON, 398, 390, [_on_beast()], power=3.0)     # 401 steps from the port
    poisonmap.require_out(as_bot(b), "end")
    assert b.stones == 1 and not b.crossed


def test_a_character_that_cannot_get_out_is_the_players() -> None:
    b = Fake(POLSON, *DEEP, [_on_beast()])
    b.stone, b.stuck = False, True
    with pytest.raises(Stopped) as stop:
        poisonmap.require_out(as_bot(b))
    assert str(stop.value) == "couldn't get out of Polson Wetland - please take over"
    assert stop.value.stuck_in_zone and stop.value.stay and stop.value.chain_end == "stuck"
    assert b.zone.handed_over and b.zone.holds_beast() and len(b.walked) == 0
    assert poisonmap.leave(as_bot(b), "end") is False                  # never walked again


def test_the_guard_before_a_run_ends_leaves_the_map_first() -> None:
    b = Fake(POLSON, 10, 30, [_on_beast()])
    assert poisonmap.get_out_now(as_bot(b), b.snap()) and b.mid == WILDS
    assert not poisonmap.get_out_now(as_bot(b), b.snap())
    b = Fake(POLSON, 10, 30, [_on_beast()], talent=True)
    assert not poisonmap.get_out_now(as_bot(b), b.snap()) and b.mid == POLSON


@pytest.mark.parametrize("rows,power,walk,leaves", [
    ([_beast()], 100.0, False, True),                      # nothing on: out at once
    ([_on_beast()], 100.0, False, False),                  # on a beast with power: it goes on
    ([_on_beast()], 5.0, False, True),                     # ... not with too little
    ([_on_beast(i=4, name="Lord", free=True)], 0.0, False, False),
    ([_beast()], 100.0, True, False),                      # the walking assistant: the player's walk
])
def test_a_run_that_starts_on_the_map(rows: list[dict[str, Any]], power: float, walk: bool, leaves: bool) -> None:
    b = Fake(POLSON, *DEEP, rows, power=power)
    poisonmap.out_at_start(as_bot(b), walk=walk)
    assert (b.mid != POLSON) is leaves


def test_the_leave_line_rises_with_the_distance_to_the_door() -> None:
    b = Fake(POLSON, 398, 390)
    near = poisonmap._line_here(as_bot(b), b.zone)
    assert 10.9 < near < 11.1 + 1.0                             # 401 steps: 401 x 0.02 + 3
    b.pos = (10.0, 10.0)
    assert poisonmap._line_here(as_bot(b), b.zone) == 10.0      # the character's own line near a door


@pytest.mark.parametrize("back,area,need", [
    (100, None, 100.0),
    (20, None, 20.0),
    (20, (300.0, 300.0, 399.0, 399.0), 33.0),        # far from the doors: 612 steps in, 11 there, and 10
])
def test_the_power_to_go_in_leaves_no_back_and_forth(back: int, area: tuple[float, ...] | None,
                                                     need: float) -> None:
    b = Fake(WILDS, 312, 297, hazard_back_power=back)
    b.farm_filter = (list(area) if area else None, "", "", [])                        # type: ignore[attr-defined]
    assert poisonmap._entry_need(as_bot(b), b.zone, WILDS) == pytest.approx(need, abs=1.0)


# ------------------------------------------------------------------ doors, trips

def _leg(here: int, dest: int) -> dict[str, Any]:
    door = poisonmap._door_to(here, dest)
    assert door is not None
    return door


@pytest.mark.parametrize("here,safe", [(WILDS, True), (PORT, False), (CAVE, False)])
def test_the_waiting_spot_keeps_off_the_door(here: int, safe: bool) -> None:
    """A step too many while waiting would take the character into the poison."""
    door = _leg(here, POLSON)
    x, y = (int(v) for v in poisonmap._spot(door))
    x1, y1, x2, y2 = door["rect"]
    assert max(x1 - x, x - x2, y1 - y, y - y2) >= poisonmap.DOOR_CLEAR
    assert atlas.model(here).ok(x, y) and not atlas.model(here).portal[y, x]
    assert atlas.in_safe_zone(here, x, y) is safe


def test_a_farms_trip_stops_at_the_door_and_a_walk_goes_in_as_ever() -> None:
    b = Fake(WILDS, 290, 280)
    b.zone.poison.farm, b.zone.poison.how = POLSON, "beast"
    assert poisonmap.gate(as_bot(b), [_leg(WILDS, POLSON)], POLSON, None) == "stop"
    assert b.walked and b.mid == WILDS and b.zone.poison.door == _leg(WILDS, POLSON)
    b = Fake(WILDS, 290, 280)
    assert poisonmap.gate(as_bot(b), [_leg(WILDS, POLSON)], POLSON, None) == "" and not b.walked


@pytest.mark.parametrize("walk_only,dst", [(False, CAVE), (True, POLSON)])
def test_a_crossing_or_a_walk_with_too_little_power_waits_at_the_door(walk_only: bool, dst: int) -> None:
    b = Fake(WILDS, 312, 297, [_on_beast(i=3, name="Wind Spirit Guardian", kind="swift", speed=4.2)],
             power=8.0)
    b.walk_only = walk_only
    seen: list[float] = []

    def sleep(seconds: float) -> None:
        b.clock.advance(seconds)
        seen.append(b.power)
        b.power = min(100.0, b.power + seconds)           # recovering with no beast on
    b.sleep = sleep                                                                  # type: ignore[method-assign]
    legs = [_leg(WILDS, POLSON), _leg(POLSON, CAVE)] if dst == CAVE else [_leg(WILDS, POLSON)]
    assert poisonmap.gate(as_bot(b), legs, dst, (10, 30) if dst == POLSON else None) == ""
    assert seen and b.power >= 15.0 and b.mid == WILDS
    assert b.on() is walk_only           # (a Walk to goes in on a beast; a crossing puts one on at the step)
    assert b.said("not enough fusion power (8) to cross Polson Wetland - waiting at the entrance", spoken=True)


def test_with_power_enough_or_the_talent_or_a_free_beast_nothing_waits() -> None:
    for b in (Fake(WILDS, 312, 297, power=60.0), Fake(WILDS, 312, 297, power=1.0, talent=True),
              Fake(WILDS, 312, 297, [_beast(i=4, name="Lord", kind="swift", free=True)], power=1.0)):
        assert poisonmap.gate(as_bot(b), [_leg(WILDS, POLSON), _leg(POLSON, CAVE)], CAVE, None) == ""
        assert not b.said("not enough fusion power")


def test_following_or_coming_never_takes_the_door() -> None:
    for attr, value in (("following", "Friend"), ("coming", True)):
        b = Fake(WILDS, 290, 280)
        setattr(b, attr, value)
        assert poisonmap.gate(as_bot(b), [_leg(WILDS, POLSON)], POLSON, None) == "stop"
        assert b.mid == WILDS
        assert poisonmap.gate(as_bot(b), [_leg(WILDS, POLSON), _leg(POLSON, CAVE)], CAVE, None) == ""


def test_an_unplanned_step_in_is_never_taken_without_a_beast_on() -> None:
    b = Fake(WILDS, 312, 297)
    assert poisonmap.barred(as_bot(b), _leg(WILDS, POLSON))
    with poisonmap.planned(b, _leg(WILDS, POLSON)):   # a trip's own leg (a script travel line) goes
        assert not poisonmap.barred(as_bot(b), _leg(WILDS, POLSON))
    b.rows[0]["active"] = True
    assert not poisonmap.barred(as_bot(b), _leg(WILDS, POLSON))
    assert not poisonmap.barred(as_bot(b), _leg(POLSON, WILDS))


def test_cross_exit_keeps_out_of_the_poison(monkeypatch: pytest.MonkeyPatch) -> None:
    walked: list[Any] = []

    class Traveller(TravelMixin):
        def __init__(self) -> None:
            self.zone = hazards.ZoneState()
            self.a = Fake(WILDS, 312, 297).a                                     # type: ignore[assignment]

        def map_id(self) -> int:
            return WILDS

        def log(self, line: str, speak: bool = False) -> None:
            pass

        def walk_to(self, *a: Any, **k: Any) -> str:
            walked.append(a)
            return "map"

        def sleep(self, seconds: float) -> None:
            pass
    t = Traveller()
    t.clock = Clock()
    t.cross_exit(_leg(WILDS, POLSON))
    assert not walked


@pytest.mark.parametrize("here,dest,barred", [(POLSON, CAVE, True), (POLSON, PORT, False), (POLSON, WILDS, False),
                                              (WILDS, POLSON, True), (WILDS, TOWN, False)])
def test_getting_unstuck_never_takes_the_cave_door_nor_steps_into_the_poison(here: int, dest: int,
                                                                           barred: bool) -> None:
    b = Fake(here, 10, 10)
    assert poisonmap.barred_exit(as_bot(b), here, dest) is barred


def test_the_stuck_way_out_skips_the_cave_door() -> None:
    taken: list[dict[str, Any]] = []

    class Stuck(WalkingMixin):
        def __init__(self) -> None:
            self.zone = hazards.ZoneState()
            self.fake = Fake(POLSON, 390, 390, [_on_beast()])
            self.a, self.clock = self.fake.a, self.fake.clock                   # type: ignore[assignment]
            self.stuck_in_a_row = 0

        def map_id(self) -> int:
            return POLSON

        def cross_exit(self, leg: dict[str, Any]) -> None:
            taken.append(leg)

        def log(self, line: str, speak: bool = False) -> None:
            pass
    assert Stuck().leave_by_exit(atlas.model(POLSON), {"x": 390, "y": 390})
    assert [leg["dest"] for leg in taken] == [PORT]


@pytest.mark.parametrize("here,dest,allowed", [(POLSON, WILDS, True), (POLSON, PORT, False), (POLSON, CAVE, False),
                                               (CAVE, POLSON, False), (WILDS, 1062, True)])
def test_a_walk_off_from_a_boss_never_goes_into_the_poison(here: int, dest: int, allowed: bool) -> None:
    b = Fake(here, 10, 10)
    assert poisonmap.boss_door(as_bot(b), here, dest) is allowed
    b.talent = True
    b.clock.advance(10.0)                                   # (the talent is read every few seconds)
    assert poisonmap.boss_door(as_bot(b), here, dest)


# ------------------------------------------------------------------ following, come, the survey, a wait

def test_following_waits_before_the_map_and_never_teleports_there() -> None:
    b = Fake(WILDS, 290, 280)
    b.following = "Friend"
    b.locate = lambda name: (POLSON, 200, 25)                                      # type: ignore[attr-defined]
    for _ in range(2):
        assert follow._follow_where_known(as_bot(b), "Friend", WILDS, b.me()) is True
    assert b.mid == WILDS and not b.crossed and poisonmap.leader_inside(b, "Friend")
    assert b.said("Friend is in Polson Wetland: waiting at its edge", spoken=True) == [
        "Friend is in Polson Wetland: waiting at its edge"]
    assert follow.teleport(as_bot(b), "Friend") is False
    poisonmap.seen_elsewhere(b, "Friend")
    assert not poisonmap.leader_inside(b, "Friend")


def test_following_never_takes_the_exit_they_took_into_the_poison() -> None:
    b = Fake(WILDS, 312, 297)
    b.following = "Friend"
    assert follow._after_them(as_bot(b), "Friend", WILDS, b.me(), (WILDS, 311.0, 298.0)) == "exit"
    assert b.mid == WILDS and not b.crossed


@pytest.mark.parametrize("on,stones", [(True, 0), (False, 1)])
def test_a_teleport_landing_on_the_map_leaves_it_at_once(on: bool, stones: int) -> None:
    """On a beast, walked out to a safe door (the stone is for emergencies); with none, the stone.
    No Shift+P straight back in either way."""
    b = Fake(POLSON, *DEEP, [_on_beast() if on else _beast()])
    b.following = "Friend"
    assert poisonmap.follow_round(as_bot(b), POLSON, "Friend") and b.mid != POLSON
    assert b.stones == stones and poisonmap.leader_inside(b, "Friend")
    assert not on or b.mid in (WILDS, PORT)
    b = Fake(POLSON, *DEEP, talent=True)
    assert not poisonmap.follow_round(as_bot(b), POLSON, "Friend")


@pytest.mark.parametrize("seen_on", ["located", "said", "last seen"])
def test_come_answers_from_the_door(seen_on: str) -> None:
    b = Fake(WILDS, 290, 280)
    if seen_on == "located":
        b.locate = lambda name: (POLSON, 200, 25)                                  # type: ignore[attr-defined]
    elif seen_on == "last seen":
        b.last_seen = lambda name: (POLSON, 200, 25, 5.0)                          # type: ignore[attr-defined]
    answer = follow.come_to(as_bot(b), "Friend", POLSON if seen_on == "said" else None)
    assert answer == "I can't come any closer: you are in Polson Wetland." and b.mid == WILDS


def test_come_to_a_player_beside_us_on_the_map_walks_out_first() -> None:
    """On a beast that protects: walked out to a safe door, the hearthstone kept."""
    b = Fake(POLSON, *DEEP, [_on_beast()])
    friend = {"kind": "player", "id": 2000, "name": "Friend", "x": 205.0, "y": 25.0}
    b.snap = lambda: {"self": b.me(), "map": {"id": b.mid},                        # type: ignore[method-assign]
                      "entities": [friend] if b.mid == POLSON else []}
    assert follow.come_to(as_bot(b), "Friend") == "I can't come any closer: you are in Polson Wetland."
    assert b.mid in (WILDS, PORT) and b.stones == 0 and b.on()


def test_a_message_s_home_from_on_the_map_walks_out_and_waits_at_a_door() -> None:
    b = Fake(POLSON, *DEEP, [_on_beast()])
    told: list[str] = []
    b.tell = told.append                                                           # type: ignore[attr-defined]
    poisonmap.home_at_the_door(as_bot(b))
    assert b.mid in (WILDS, PORT) and b.stones == 0 and b.on()
    assert told == ["stopped outside Polson Wetland: Poison Immunity isn't activated"]


def test_a_message_s_home_says_when_the_talents_cannot_be_read() -> None:
    b = Fake(WILDS, 290, 280)
    told: list[str] = []
    b.tell = told.append                                                           # type: ignore[attr-defined]
    real = b.json
    b.json = lambda line: {"error": "?"} if line == "mem skills" else real(line)    # type: ignore[method-assign]
    assert poisonmap.stays_out(as_bot(b), POLSON)                                  # (as go() asks first)
    poisonmap.home_at_the_door(as_bot(b))
    assert b.mid == WILDS and told == ["the talents can't be read - staying out of Polson Wetland"]


def test_the_survey_skips_the_map() -> None:
    b = Fake(WILDS, 10, 10)
    assert poisonmap.survey_skips(as_bot(b), POLSON)
    assert not poisonmap.survey_skips(as_bot(b), WILDS)
    assert b.said("skipping Polson Wetland (5141): its ground poisons everywhere", spoken=True)


def test_a_survey_of_the_map_it_stands_on_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    surveyed: list[int] = []

    def looked(b: Bot, mid: int, **_k: Any) -> dict[str, Any]:
        surveyed.append(mid)
        return {}
    monkeypatch.setattr(survey, "survey_map", looked)
    b = Fake(POLSON, *DEEP)
    survey._survey(as_bot(b), "here", True, False)
    assert not surveyed


def test_a_wait_by_message_leaves_the_map_first(monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []

    def who(bot: Any) -> tuple[str, int, str]:
        return "a@example.invalid", 1, "s1"

    def gone(bot: Any) -> str:
        order.append("logout")
        return "no"
    monkeypatch.setattr(logout, "account", who)
    monkeypatch.setattr(logout, "log_out", gone)
    b = Fake(POLSON, *DEEP, [_on_beast()])
    b.let_go = lambda: None                                                        # type: ignore[attr-defined]
    logout.wait_out(as_bot(b), 5, "Hero", lambda line: None)
    assert b.mid != POLSON and order == ["logout"] and b.stones == 0      # walked out on the beast


@pytest.mark.parametrize("out", [poisonmap.require_out, poisonmap.out_after_run])
def test_a_way_out_asked_for_as_the_beast_goes_takes_the_stone(out: Callable[[Bot], None]) -> None:
    """A wait, the run's end... in the same look that found the beast gone: the hearthstone."""
    b = Fake(POLSON, *DEEP, [_on_beast()])
    v = b.zone.poison
    v.farm, v.how, v.state, v.beast, v.due = POLSON, "beast", hazards.IN, (501, "Shadow Wolf"), "beast"
    out(as_bot(b))
    assert b.stones == 1 and not b.crossed and b.mid == TOWN


def test_a_wait_sent_to_a_character_left_to_the_player_keeps_it_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """Left to the player on the map: never logged out there (it would come back in the poison)."""
    order: list[str] = []

    def who(bot: Any) -> tuple[str, int, str]:
        return "a@example.invalid", 1, "s1"

    def gone(bot: Any) -> str:
        order.append("logout")
        return "no"
    monkeypatch.setattr(logout, "account", who)
    monkeypatch.setattr(logout, "log_out", gone)
    b = Fake(POLSON, *DEEP, [_on_beast()])
    b.let_go = lambda: None                                                        # type: ignore[attr-defined]
    b.zone.handed_over, b.zone.handed_zone = True, "Polson Wetland"
    with pytest.raises(Stopped) as stop:
        logout.wait_out(as_bot(b), 5, "Hero", lambda line: None)
    assert not order and b.mid == POLSON and not b.stones and stop.value.final
    assert str(stop.value) == "couldn't get out of Polson Wetland - please take over"


# ------------------------------------------------------------------ death, Stop, Pause, messages

class Dead(HealthMixin):
    MENU = ["back to the City", "Map Respawn", "On-Spot with Resurrection Crystal",
            "Map Respawn with Resurrection Crystal"]

    def __init__(self, mid: int, *, talent: bool = False, crystals: bool = True, following: str | None = None,
                 respawn: str | None = None) -> None:
        self.fake = Fake(mid, *DEEP, talent=talent)
        self.zone, self.clock = self.fake.zone, self.fake.clock                 # type: ignore[assignment]
        self.a = self.fake.a                                                    # type: ignore[assignment]
        self.p = dict(settings.PROFILE_DEFAULTS, use_resurrection_crystal=crystals)
        self.deaths, self.mid, self.alive = 0, mid, False
        self.following, self.follow_respawn = following, respawn
        self.chosen: list[str] = []
        self.lines: Said = []

    def map_id(self) -> int:
        return self.mid

    def me(self) -> dict[str, Any]:
        return {"x": DEEP[0], "y": DEEP[1], "hp": 100 if self.alive else 0, "maxhp": 100}

    def attackers(self) -> set[int]:
        return set()

    def let_go(self, k: str | None = None) -> None:
        pass

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append((line, speak))

    def sleep(self, seconds: float) -> None:
        pass

    def dialog(self) -> dict[str, Any]:
        rows = [[{"text": t}] for t in self.MENU]
        return {"open": 0} if self.alive else {"open": 1, "top": {"rows": rows}}

    @staticmethod
    def entry_texts(e: dict[str, Any]) -> list[str]:
        return [e["text"]]

    def find_entry(self, top: dict[str, Any] | None, pattern: str) -> tuple[int, int] | None:
        import re
        rows: list[list[dict[str, Any]]] = (top or {}).get("rows", [])
        return next(((r, 0) for r, row in enumerate(rows) if re.search(pattern, row[0]["text"], re.I)), None)

    def choose(self, pattern: str, row: str | None = None, keys: bool = False) -> dict[str, Any] | None:
        self.chosen.append(pattern)
        self.alive = True
        return {}


@pytest.mark.parametrize("crystals,following,respawn", [(True, None, None), (False, None, None),
                                                       (True, "Friend", "crystal"), (True, "Friend", "map")])
def test_a_death_on_the_map_always_comes_back_in_the_city(crystals: bool, following: str | None,
                                                          respawn: str | None) -> None:
    b = Dead(POLSON, crystals=crystals, following=following, respawn=respawn)
    with pytest.raises(Respawned):
        b.handle_death()
    assert b.chosen == [RESPAWN["city"]]
    assert any(line == "died in Polson Wetland: coming back in the city, the whole map is poisoned"
               for line, _speak in b.lines)


def test_a_death_with_the_talent_or_elsewhere_is_as_chosen() -> None:
    for b in (Dead(POLSON, talent=True), Dead(WILDS)):
        with pytest.raises(Respawned):
            b.handle_death()
        assert b.chosen == [RESPAWN["crystal_spot"]]


def test_a_death_inside_keeps_the_beast_in_play() -> None:
    b = Fake(POLSON, *DEEP, [_on_beast()])
    v = b.zone.poison
    v.farm, v.state, v.how, v.beast = POLSON, hazards.IN, "beast", (501, "Shadow Wolf")
    assert poisonmap.died(as_bot(b))
    hazards.reset(as_bot(b))
    assert v.state == hazards.OUT and not b.zone.blocks_beast() and not b.zone.holds_beast()


@pytest.mark.parametrize("rows,power,line", [
    ([_on_beast()], 99.0,
     "stopped in Polson Wetland: the fusion beast comes off in about 33 minutes - leave the poison yourself"),
    ([_on_beast(i=4, name="Lord", free=True)], 99.0, "stopped in Polson Wetland: leave the poison yourself"),
    ([_beast()], 99.0, "stopped in Polson Wetland with nothing protecting us - get out now"),
])
def test_a_stop_says_how_long_the_beast_lasts(rows: list[dict[str, Any]], power: float, line: str) -> None:
    b = Fake(POLSON, *DEEP, rows, power=power)
    hazards.stopped(as_bot(b))
    assert not b.lines                                             # not a Stop
    b.stop_event.set()
    hazards.stopped(as_bot(b))
    hazards.stopped(as_bot(b))
    assert b.lines == [(line, True)] and not b.walked and not b.crossed


def test_a_pause_says_how_long_the_beast_lasts() -> None:
    b = Fake(POLSON, *DEEP, [_on_beast()], power=60.0)
    poisonmap.paused(as_bot(b))
    assert b.lines == [("paused in Polson Wetland: the fusion beast comes off in about 20 minutes", True)]
    b = Fake(WILDS, 10, 10)
    poisonmap.paused(as_bot(b))
    assert not b.lines


def test_a_message_answers_with_the_minutes_left_while_farming_there() -> None:
    b = Fake(POLSON, *DEEP, [_on_beast()])
    v = b.zone.poison
    assert poisonmap.pm_note(b) == ""
    v.farm, v.power = POLSON, 45.0
    assert poisonmap.pm_note(b) == "in Polson Wetland: the fusion beast comes off in about 15 minutes"
    assert poisonmap.pm_note(object()) == ""


@pytest.mark.parametrize("spoke", [False, True])
def test_the_end_of_a_run_walks_out_first(spoke: bool) -> None:
    b = Fake(POLSON, *DEEP, [_on_beast()])
    assert poisonmap.out_for_the_end(as_bot(b), "hearthstone" if spoke else "start") is spoke
    assert b.mid != POLSON and b.stones == (1 if spoke else 0)
    assert b.said("leaving Polson Wetland before getting off the fusion beast", spoken=True)


# ------------------------------------------------------------------ what the review found

@pytest.mark.parametrize("state", [hazards.WANT, hazards.RECHARGE])
def test_no_beast_that_costs_power_goes_on_while_the_power_refills(state: str) -> None:
    b = Fake(WILDS, 312, 297, [_beast(), _beast(3, "Wind Spirit Guardian", "swift", speed=4.2)],
             fight_beast="auto", speed_beast="auto")
    b.zone.poison.farm, b.zone.poison.state = POLSON, state
    for purpose in (beasts.FIGHT, beasts.TRAVEL):
        beasts.ensure(as_bot(b), purpose)
    assert not b.on()


def test_the_beast_going_in_is_not_swapped_before_the_door() -> None:
    b = Fake(WILDS, 312, 297, [_on_beast(), _beast(3, "Wind Spirit Guardian", "swift", speed=4.2)])
    b.zone.poison.entering = True
    beasts.ensure(as_bot(b), beasts.TRAVEL)
    beasts.off(as_bot(b))
    assert b.rows[0]["active"] and not b.rows[1]["active"]


def test_walking_out_does_not_stop_to_fight_back() -> None:
    fought: list[bool] = []
    b = Fake(POLSON, *DEEP, [_on_beast()])

    def walk(leg: dict[str, Any]) -> None:
        fought.append(hazards.leaving(b) or poisonmap.clearing(b))
        Fake.cross_exit(b, leg)
    b.cross_exit = walk                                                              # type: ignore[method-assign]
    poisonmap.require_out(as_bot(b), "power")
    assert fought == [True] and not hazards.leaving(b) and not poisonmap.clearing(b)


@pytest.mark.parametrize("talent_back", [False, True])
def test_a_talent_lost_with_a_fierce_beast_on_goes_on_on_the_beast(talent_back: bool) -> None:
    b = Fake(POLSON, *DEEP, [_on_beast()])
    v = b.zone.poison
    v.farm, v.how, v.state, v.read_at = POLSON, "talent", hazards.IN, -math.inf
    b.talent = talent_back
    poisonmap.watch(as_bot(b), b.me())
    assert v.how == ("talent" if talent_back else "beast") and not v.due and v.state == hazards.IN


def test_a_beast_list_unreadable_once_at_the_door_is_no_refusal() -> None:
    b = Fake(WILDS, 312, 296)                               # at the waiting spot
    v = b.zone.poison
    v.farm, v.how = POLSON, "beast"
    real = b.json
    reads: list[int] = []

    def once(line: str) -> Any:
        if line == "mem beasts" and not reads:
            reads.append(1)
            return {"error": "busy"}
        return real(line)
    b.json = once                                                                    # type: ignore[method-assign]
    b.farm_filter = (None, "", "", [])                                               # type: ignore[attr-defined]
    b.last_combat = b.clock.time()                                                 # (waits for the quiet)
    assert poisonmap.farm_round(as_bot(b), POLSON) and reads and v.state == hazards.WANT


@pytest.mark.parametrize("power,dest", [(60.0, WILDS), (9.0, PORT)])
def test_a_farms_trip_short_of_power_goes_out_to_fertile_wilds_first(power: float, dest: int) -> None:
    """Out near the port, a leg towards the cave: the trip walks out first - to Fertile Wilds (592
    steps, about 15 power) while the power takes us there, else by the nearest door."""
    b = Fake(POLSON, 30, 390, [_on_beast()], power=power)
    b.stone = False
    v = b.zone.poison
    v.farm, v.how, v.state, v.beast = POLSON, "beast", hazards.IN, (501, "Shadow Wolf")
    assert poisonmap.gate(as_bot(b), [_leg(POLSON, CAVE)], CAVE, None) == ("" if power > 50 else "replan")
    if power < 50:
        assert [leg["dest"] for leg in b.crossed] == [dest] and v.state == hazards.RECHARGE


def test_no_teleport_spell_from_the_poison() -> None:
    b = Fake(POLSON, *DEEP)
    assert poisonmap.no_spells(as_bot(b), POLSON) and not poisonmap.no_spells(as_bot(b), WILDS)
    b = Fake(POLSON, *DEEP, talent=True)
    assert not poisonmap.no_spells(as_bot(b), POLSON)


def test_shift_p_is_tried_again_a_while_after_the_leader_was_seen_in_there() -> None:
    b = Fake(WILDS, 312, 297)
    poisonmap.wait_before(as_bot(b), "Friend")
    assert poisonmap.leader_inside(b, "Friend")
    b.clock.advance(poisonmap.LEADER_INSIDE_FOR + 1)
    assert not poisonmap.leader_inside(b, "Friend")


def test_come_to_the_map_they_said_not_where_they_were_seen_before() -> None:
    b = Fake(TOWN, 100, 100)
    b.last_seen = lambda name: (POLSON, 200, 25, 300.0)                              # type: ignore[attr-defined]
    assert follow._come_poisoned(as_bot(b), "Friend", b.snap(), None, WILDS) is None
    assert follow._come_poisoned(as_bot(b), "Friend", b.snap(), None, None) == (
        "I can't come any closer: you are in Polson Wetland.")


def test_a_swift_on_at_the_start_is_swapped_outside(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, at=(40.0, 40.0), mid=POLSON)
    w = game.world
    w.add_beast("Wind Spirit Guardian", 502)
    w.fuse(w.beasts[1])
    swaps: list[tuple[int, bool]] = []
    _watch(game, 0.5, lambda: swaps.append((w.map_id, any(b["active"] and b["id"] == 501 for b in w.beasts))))
    bot.farm(POLSON, minutes=3)
    assert w.truth["zone_hits"] == 0 and w.truth["deaths"] == 0 and w.map_id != POLSON
    assert w.truth.get("stones", 0) == 0                                 # a planned walk, no stone
    first = next(i for i, (_mid, fierce) in enumerate(swaps) if fierce)
    assert swaps[first][0] != POLSON                                     # the Fierce put on outside
    assert _lines(said, "in Polson Wetland, protected by Shadow Wolf")


# ------------------------------------------------------------------ the chain, the script

def test_a_chain_leaves_a_refused_character_for_the_day() -> None:
    row = chain.Row("Hero", "plan", "Wetland")
    st = chain.State(1, [row])
    st.current = row
    assert chain.after_run(st, stopped=False, ended_by_itself=False, game_lost=False, spare=None,
                           end_kind="refused") == "next"
    assert st.failed == {"Hero": chain.TRIES} and chain.next_row([row], {}, st.failed) is None


# ------------------------------------------------------------------ whole runs in the pretend game

CITY = (WILDS, 290.0, 160.0)          # Tari Village: where the hearthstone and the city take us


def _game(sim_env: Callable[..., simgame.SimGame], at: tuple[float, float] = (312.0, 297.0), *,
          mid: int = WILDS, beast: str | None = "Shadow Wolf", talents: tuple[str, ...] = (), monsters: int = 15,
          **profile: Any) -> tuple[simgame.SimGame, Bot, Said]:
    """The pretend game by the Polson door of Fertile Wilds, the map itself poisoned, monsters in
    its north west (by that door)."""
    random.seed(5)
    game = sim_env(map_id=mid, monsters=0, seed=5, start=1_700_000_000.0)
    w = game.world
    w.x, w.y = at
    w.talents = list(talents)
    if beast:
        w.add_beast(beast)
    w.poison(POLSON)
    w.use_doors(city=CITY)
    w.spawn_in[POLSON] = (8.0, 8.0, 60.0, 60.0)
    w.crowds[POLSON] = monsters
    said: Said = []

    def log(line: str, speak: bool = False) -> None:
        said.append((line, speak))
    p = dict(settings.PROFILE_DEFAULTS, fight_beast=beast or "none", use_travel_items=True)
    p.update(profile)
    bot = Bot(AgentLink(pid=os.getpid(), run_dir=paths.AGENT_RUN), p, log, threading.Event(), clock=game.clock)
    bot.agent_version, bot.agent_act, bot.agent_sheet = 99, True, True
    return game, bot, said


def _lines(said: Said, start: str) -> list[str]:
    return [line for line, _speak in said if line.startswith(start)]


def _watch(game: simgame.SimGame, every: float, call: Callable[[], object], times: int = 1500) -> None:
    for n in range(1, times):
        game.at.append((game.clock.time() + every * n, call))


def _safe_at_the_end(game: simgame.SimGame) -> None:
    w = game.world
    assert w.truth["zone_hits"] == 0 and w.truth["deaths"] == 0, w.truth
    assert w.truth["bare_longest"] == 0, w.truth["bare_longest"]     # never a step on it unprotected
    assert w.map_id != POLSON and not game.held_keys()


def test_whole_cycles_on_the_beast(sim_env: Callable[..., simgame.SimGame]) -> None:
    """Leave at 90 to keep the cycle short: in through the door, out at the line, the beast off
    outside, refilled at the door, and in again - never a pulse, never on the map without it."""
    game, bot, said = _game(sim_env, hazard_exit_power=90)
    bot.farm(POLSON, minutes=16)
    w = game.world
    _safe_at_the_end(game)
    assert w.truth["kills"] > 0 and w.truth["beast_ran_out"] == 0
    assert len(_lines(said, "in Polson Wetland, protected by Shadow Wolf")) >= 2
    assert _lines(said, "fusion power 90: leaving Polson Wetland") or _lines(said, "fusion power 89: leaving")
    assert _lines(said, "fusion power 89: waiting for 100 before going into Polson Wetland")
    assert w.truth["fusion_low"] >= 85 and not any(b["active"] for b in w.beasts)


def test_with_the_talent_it_farms_there_as_anywhere(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, beast=None, talents=("Poison Immunity",))
    bot.farm(POLSON, minutes=3)
    w = game.world
    assert w.map_id == POLSON and w.truth["zone_hits"] == 0 and w.truth["kills"] >= 3 and w.truth["beasts_on"] == 0
    assert _lines(said, "in Polson Wetland, protected by Poison Immunity")


def test_a_talent_lost_on_the_map_leaves_it(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, beast=None, talents=("Poison Immunity",))
    w = game.world
    lost: list[float] = []

    def lose() -> None:
        if not lost and w.map_id == POLSON:
            w.talents.clear()
            lost.append(game.clock.time())
    _watch(game, 1.0, lose)
    with pytest.raises(FarmRefused):
        bot.farm(POLSON, minutes=8)
    assert lost and w.map_id != POLSON and w.truth["deaths"] == 0 and w.truth["zone_hits"] <= 1
    assert _lines(said, "Poison Immunity can't be confirmed: leaving Polson Wetland")
    assert w.truth.get("stones") == 1


def test_a_talent_gone_on_the_walk_back_is_read_before_any_fight(sim_env: Callable[..., simgame.SimGame]) -> None:
    """Moved off the map (a summons, a death) and walked back with the talent switched off on the way:
    the next look leaves at once, before any fight by the door."""
    game, bot, _said = _game(sim_env, at=(CITY[1], CITY[2]), beast=None, talents=("Poison Immunity",))
    w = game.world
    on: list[float] = []
    moved: list[float] = []

    def act() -> None:
        now = game.clock.time()
        if w.map_id == POLSON and not on:
            on.append(now)
        if on and not moved and now - on[0] >= 20:
            w.go_to(CITY[0], (CITY[1], CITY[2]))             # moved off
            moved.append(now)
        if moved and now - moved[0] >= 8:
            w.talents.clear()                                # ...and switched off on the way back
    _watch(game, 0.5, act, times=600)
    with pytest.raises(FarmRefused):                         # (no beast to go back in on)
        bot.farm(POLSON, minutes=4)
    assert moved and not w.talents and w.truth["zone_hits"] == 0 and w.truth["bare_longest"] <= 3, w.truth


def test_a_beast_dropped_inside_uses_the_hearthstone_then_goes_back(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env)
    w = game.world
    dropped: list[float] = []

    def drop() -> None:
        if not dropped and w.map_id == POLSON and any(b["active"] for b in w.beasts):
            w.unfuse(w.beasts[0])
            dropped.append(game.clock.time())
    _watch(game, 0.5, drop)
    bot.farm(POLSON, minutes=4)
    assert dropped and w.truth.get("stones") == 1 and w.truth["deaths"] == 0 and w.truth["zone_hits"] <= 1
    assert w.truth["bare_longest"] <= zonefarm_read() + 1
    assert _lines(said, "Shadow Wolf is off: leaving Polson Wetland")
    assert len(_lines(said, "in Polson Wetland, protected by Shadow Wolf")) == 2
    assert w.map_id != POLSON and not game.held_keys()


def zonefarm_read() -> int:
    from unclefarmer.engine import zonefarm
    return int(zonefarm.READ_EVERY)


def test_a_big_hit_from_something_else_changes_nothing_on_the_beast(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch) -> None:
    game, bot, said = _game(sim_env)
    w = game.world

    def still(m: simgame.Monster, now: float, dt: float) -> None:
        pass                                             # (no monster casts)
    monkeypatch.setattr(w, "_monster", still)
    struck: list[float] = []

    def strike() -> None:
        if not struck and w.map_id == POLSON and bot.zone.poison.state == hazards.IN:
            w.hp = int(w.hp - w.maxhp * 0.3)             # a hit no monster cast, the beast on
            struck.append(game.clock.time())
    _watch(game, 1.0, strike)
    bot.farm(POLSON, minutes=6)
    assert struck and w.truth["deaths"] == 0 and w.truth["zone_hits"] == 0 and w.truth["bare_longest"] == 0
    assert len(_lines(said, "in Polson Wetland, protected by Shadow Wolf")) == 1
    assert not _lines(said, "Shadow Wolf is off")


def test_a_death_inside_comes_back_through_the_door(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env)
    w = game.world
    killed: list[float] = []

    def kill() -> None:
        if not killed and w.map_id == POLSON and any(b["active"] for b in w.beasts):
            killed.append(game.clock.time())
            w.die()
    _watch(game, 1.0, kill)
    bot.farm(POLSON, minutes=14)
    assert killed and w.truth["deaths"] == 1 and w.truth["zone_hits"] == 0 and w.truth["bare_longest"] == 0
    assert _lines(said, "died in Polson Wetland: coming back in the city")
    assert len(_lines(said, "in Polson Wetland, protected by Shadow Wolf")) == 2
    assert w.map_id != POLSON


def test_a_farm_started_on_the_map_unprotected_leaves_and_comes_back_protected(
        sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, at=(40.0, 40.0), mid=POLSON)
    bot.farm(POLSON, minutes=3)
    _safe_at_the_end(game)
    assert _lines(said, "in Polson Wetland - leaving it")
    assert _lines(said, "in Polson Wetland, protected by Shadow Wolf")


def _logs_out_and_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """`wait` by message without the login screens: out, the wait over at once, back in."""
    def who(bot: Any) -> tuple[str, int, str]:
        return "a@example.invalid", 1, "s1"

    def gone(bot: Any) -> str:
        return ""

    def held(bot: Any, minutes: int, log: object, entity_id: int) -> bool:
        return True

    def back(bot: Any, account: object) -> None:
        pass
    monkeypatch.setattr(logout, "account", who)
    monkeypatch.setattr(logout, "log_out", gone)
    monkeypatch.setattr(logout, "hold", held)
    monkeypatch.setattr(logout, "_back_in", back)


def test_a_wait_during_a_farm_there_is_looked_at_again(sim_env: Callable[..., simgame.SimGame],
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    """A `wait` answered between two looks of the farm loop walks us off the map first: the loop reads
    the world again, no patrol walk from outside to a cell of the map."""
    _logs_out_and_back(monkeypatch)
    game, bot, said = _game(sim_env, monsters=0)
    w = game.world
    asked: list[float] = []
    patrols: list[int] = []          # the map each patrol walk of the farm started on
    count, walk = bot.count_kills, bot.walk_to

    def count_kills(snap: dict[str, Any] | None = None) -> list[int]:
        got = count(snap)
        if not asked and patrols and w.map_id == POLSON:      # farming there for a while
            asked.append(game.clock.time())
            bot.requests.put(lambda b: logout.wait_out(b, 1, "Bob", lambda line: None))
        return got

    def walk_to(cell: tuple[float, float], map_change: bool = False,
                near: Callable[[dict[str, Any]], bool] | None = None) -> str:
        if near is not None and not map_change:
            patrols.append(w.map_id)
        return walk(cell, map_change=map_change, near=near)
    monkeypatch.setattr(bot, "count_kills", count_kills)
    monkeypatch.setattr(bot, "walk_to", walk_to)
    bot.farm(POLSON, minutes=4)
    assert asked and set(patrols) == {POLSON}, patrols
    assert len(_lines(said, "in Polson Wetland, protected by Shadow Wolf")) == 2
    _safe_at_the_end(game)


def test_a_wait_as_a_walk_sets_off_ends_that_walk(sim_env: Callable[..., simgame.SimGame],
                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    """Answered before the walk's first key: walked off the map and back in from the login, the walk is
    over ("map") with no key held for the old cell."""
    _logs_out_and_back(monkeypatch)
    game, bot, _said = _game(sim_env, at=DEEP, mid=POLSON, monsters=0)
    w = game.world
    w.fuse(w.beasts[0])
    at: list[tuple[int, float, float]] = []

    def wait(b: Bot) -> None:
        logout.wait_out(b, 1, "Bob", lambda line: None)
        at.append((w.map_id, w.x, w.y))
    bot.requests.put(wait)
    assert bot.walk_to((150.0, 30.0)) == "map"
    assert at and at[0][0] == WILDS and (w.map_id, w.x, w.y) == at[0] and not game.held_keys()


def test_a_stop_inside_moves_nothing_and_says_the_minutes(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env)
    w = game.world

    def stop() -> None:
        if w.map_id == POLSON and bot.zone.poison.state == hazards.IN and not bot.stop_event.is_set():
            bot.stop_event.set()                                               # type: ignore[attr-defined]
    _watch(game, 0.5, stop)
    with pytest.raises(Stopped):
        bot.farm(POLSON, minutes=8)
    assert w.map_id == POLSON and any(b["active"] for b in w.beasts) and not game.held_keys()
    assert [speak for line, speak in said if line.startswith("stopped in Polson Wetland: the fusion beast")] == [True]
    assert bot.zone.poison.farm is None


@pytest.mark.parametrize("beast", [None, "Wind Spirit Guardian"])
def test_refused_the_character_never_goes_in(sim_env: Callable[..., simgame.SimGame], beast: str | None) -> None:
    game, bot, said = _game(sim_env, beast=beast)
    with pytest.raises(FarmRefused):
        bot.farm(POLSON, minutes=3)
    assert game.world.map_id == WILDS and game.world.truth["zone_hits"] == 0
    assert not _lines(said, "in Polson Wetland")


# ------------------------------------------------------------------ whole runs of a script

def _run(sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch, text: str,
         beast: str | None, setup: Callable[[Any], None] | None = None) -> tuple[simgame.SimGame, simgame.Soak]:
    random.seed(5)
    game = sim_env(map_id=WILDS, monsters=0, seed=5, start=1_700_000_000.0)
    w = game.world
    w.x, w.y = 312.0, 297.0
    if beast:
        w.add_beast(beast)
    w.poison(POLSON)
    w.use_doors(city=CITY)
    w.spawn_in[POLSON] = (8.0, 8.0, 60.0, 60.0)
    w.crowds[POLSON] = w.crowds[WILDS] = w.want_monsters = 8
    for _i in range(8):
        w._spawn(near=True)
    if setup is not None:
        setup(w)
    scanned = Run._profile

    def profile(self: Run, link: AgentLink, character: str) -> tuple[dict[str, Any], dict[str, Any]]:
        got, found = scanned(self, link, character)
        got["fight_beast"] = beast or "none"
        return got, found
    monkeypatch.setattr(Run, "_profile", profile)
    return game, simgame.Soak(game, text, watchdog=120).go()


@pytest.mark.slow
def test_a_script_passes_over_a_refused_farm(sim_env: Callable[..., simgame.SimGame],
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    game, s = _run(sim_env, monkeypatch, "end_at here\nfarm map=5141 minutes=2\nfarm map=1061 minutes=2", None)
    w = game.world
    assert s.reason == "finished" and w.map_id == WILDS and w.truth["zone_hits"] == 0, list(s.lines)[-20:]
    assert s.said("not farming Polson Wetland") and w.truth["kills"] > 0
    assert s.run.end_kind == ""


@pytest.mark.slow
@pytest.mark.parametrize("text", [
    "farm map=5141 minutes=2",
    "repeat\n  farm map=5141 minutes=2\nend",                    # never round for ever
    "repeat\n  farm map=5141 minutes=2\n  farm map=5141 minutes=1\nend",
])
def test_a_script_with_nothing_else_to_farm_stops_as_refused(sim_env: Callable[..., simgame.SimGame],
                                                             monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    game, s = _run(sim_env, monkeypatch, "end_at here\n" + text, None)
    w = game.world
    assert not s.timed_out and s.run.end_kind == "refused" and not s.run.ended_by_itself
    assert s.reason.startswith("not farming Polson Wetland") and w.map_id == WILDS
    assert w.truth["zone_hits"] == 0 and len(s.said("not farming Polson Wetland")) <= 4


@pytest.mark.slow
def test_a_run_farms_the_map_and_ends_off_it_and_off_the_beast(sim_env: Callable[..., simgame.SimGame],
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    game, s = _run(sim_env, monkeypatch, "end_at here\nfarm map=5141 minutes=3", "Shadow Wolf")
    w = game.world
    assert s.reason == "finished" and not s.timed_out and not game.errors, list(s.lines)[-20:]
    assert w.truth["zone_hits"] == 0 and w.truth["bare_longest"] == 0 and w.map_id != POLSON
    assert w.truth["kills"] > 0 and not any(b["active"] for b in w.beasts) and s.run.end_kind == ""


@pytest.mark.slow
def test_a_stop_rule_inside_walks_out_before_the_run_ends(sim_env: Callable[..., simgame.SimGame],
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    text = "end_at here\nstop_when kills >= 2 : enough\nfarm map=5141 minutes=30"
    game, s = _run(sim_env, monkeypatch, text, "Shadow Wolf")
    w = game.world
    assert not s.timed_out and w.truth["zone_hits"] == 0 and w.truth["bare_longest"] == 0, list(s.lines)[-20:]
    assert w.map_id != POLSON and not any(b["active"] for b in w.beasts)


# ------------------------------------------------------------------ translations

@pytest.mark.parametrize("code", ["fr", "ur"])
@pytest.mark.parametrize("line", [
    "not farming {map}: its ground poisons everywhere and nothing protects us there - activate Poison "
    "Immunity, or choose a Fierce beast under Fight as fusion beast",
    "fusion power can't be read - staying out of {zone}",
    "stopped in {map}: the fusion beast comes off in about {n} minutes - leave the poison yourself",
    "stopped in {map}: leave the poison yourself",
    "stopped in {map} with nothing protecting us - get out now",
    "paused in {map}: the fusion beast comes off in about {n} minutes",
    "paused in {map} with nothing protecting us - get out now",
    "in {map}: the fusion beast comes off in about {n} minutes",
    "leaving {map} before getting off the fusion beast",
    "died in {map}: coming back in the city, the whole map is poisoned",
    "not enough fusion power ({n}) to cross {map} - waiting at the entrance",
    "the end place is in {map}: staying out of it",
    "not going into {zone}: nothing protects us there",
    "its ground poisons everywhere - only with Poison Immunity",
    "the talents can't be read - staying out of {zone}",
])
def test_the_new_lines_are_translated(code: str, line: str) -> None:
    t = gettext.translation(catalog.DOMAIN, localedir=paths.LANG, languages=[code])
    got = t.gettext(line)
    assert got != line and all(p in got for p in ("{map}", "{zone}", "{n}") if p in line)


def test_just_out_of_the_poison_it_steps_away_from_the_door() -> None:
    door = _leg(WILDS, POLSON)
    b = Fake(WILDS, 312, 297)                               # where we come out: one cell from the exit
    assert not poisonmap._waiting_there(as_bot(b), door)
    poisonmap._walk_to_door(as_bot(b), door)
    assert b.pos[1] <= 296 and poisonmap._waiting_there(as_bot(b), door)


# ------------------------------------------------------------------ a walk that counts on the beast

def test_the_walk_check_breaks_off_only_when_something_can_help() -> None:
    b = Fake(POLSON, *DEEP, [_on_beast()])
    b.crossing_poison = True
    assert poisonmap.walk_check(as_bot(b)) == ""            # the beast is on: walked on
    b.rows = []                                             # the list can't be read: no false alarm
    b.clock.advance(10)
    assert poisonmap.walk_check(as_bot(b)) == ""
    b.rows, b.stone = [_beast()], False                     # gone, with no stone and...
    b.beasts_refused[501] = 1e12                            # ... no beast that would go on
    b.clock.advance(10)
    assert poisonmap.walk_check(as_bot(b)) == "bare"        # said, once
    poisonmap.beast_gone(as_bot(b))
    assert b.said("Shadow Wolf is off: leaving Polson Wetland", spoken=True)
    b.clock.advance(10)
    assert poisonmap.walk_check(as_bot(b)) == ""            # nothing to do: walked on
    del b.beasts_refused[501]
    b.clock.advance(10)
    assert poisonmap.walk_check(as_bot(b)) == "bare"        # one would go on now
    b.talent = True
    b.clock.advance(10)
    assert poisonmap.walk_check(as_bot(b)) == ""


@pytest.mark.parametrize("leaves,traveling,got", [(True, False, "bare"), (False, True, "bare"),
                                                  (False, False, "")])
def test_a_farms_walk_off_the_map_counts_on_the_beast(leaves: bool, traveling: bool, got: str) -> None:
    """A trip to town, a walk-off from a boss. A patrol walk on the map is the watch's: it walks out."""
    b = Fake(POLSON, *DEEP, [_beast()])
    v = b.zone.poison
    v.farm, v.state, v.how = POLSON, hazards.IN, "beast"
    b.walk_leaves, b.traveling = leaves, traveling                   # type: ignore[attr-defined]
    assert poisonmap.walk_check(as_bot(b)) == got


def test_a_beast_dropped_on_the_way_out_sends_us_home_at_once(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, at=DEEP, mid=POLSON, monsters=0)
    w = game.world
    w.fuse(w.beasts[0])
    game.at.append((game.clock.time() + 5.0, lambda: w.unfuse(w.beasts[0])))
    poisonmap.require_out(bot, "power")
    assert w.map_id != POLSON and w.truth["stones"] == 1 and w.truth["zone_hits"] == 0, w.truth
    assert w.truth["bare_longest"] <= 3 and not game.held_keys()
    assert [speak for line, speak in said if line == "Shadow Wolf is off: leaving Polson Wetland"] == [True]


def test_a_beast_dropped_on_a_farms_trip_off_the_map_sends_us_home(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, at=DEEP, mid=POLSON, monsters=0)
    w = game.world
    w.fuse(w.beasts[0])
    v = bot.zone.poison
    v.farm, v.state, v.how, v.beast, v.mounted = POLSON, hazards.IN, "beast", (501, "Shadow Wolf"), True
    game.at.append((game.clock.time() + 5.0, lambda: w.unfuse(w.beasts[0])))
    bot.travel(WILDS, (290.0, 160.0))
    assert w.map_id == WILDS and w.truth["stones"] == 1 and w.truth["zone_hits"] == 0, w.truth
    assert w.truth["bare_longest"] <= 3 and not game.held_keys()
    assert [line for line, speak in said if speak and " is off: " in line] == [
        "Shadow Wolf is off: leaving Polson Wetland"]
    assert not [line for line, _speak in said if "please report it" in line]      # no wrong landing noted


def test_a_walk_out_on_foot_mounts_once_the_fight_delay_is_over(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, _said = _game(sim_env, at=(150.0, 100.0), mid=POLSON, monsters=0)
    w = game.world
    w.bag.pop("Hearthstone")
    bot.last_combat = game.clock.time()                  # just after a fight: no beast for 8 s
    poisonmap.require_out(bot, "unprotected")
    assert w.map_id != POLSON and w.truth["beasts_on"] == 1 and w.truth["bare_longest"] <= 30, w.truth
    assert w.truth["deaths"] == 0 and not game.held_keys()


def test_a_window_kept_open_on_the_way_out_sends_us_home_at_once(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, at=DEEP, mid=POLSON, monsters=0, close_popups=False)
    w = game.world
    w.fuse(w.beasts[0])
    game.at.append((game.clock.time() + 3.0, lambda: w.open_window("notice", ["Bob invites you", "Accept"])))
    began = game.clock.time()
    poisonmap.require_out(bot, "end")
    assert w.map_id != POLSON and w.truth["stones"] == 1 and w.dialog is not None      # left to the player
    assert game.clock.time() - began < 10.0 and w.truth["zone_hits"] == 0 and not game.held_keys()
    assert _lines(said, "couldn't get out of Polson Wetland: using the hearthstone")
    assert len(_lines(said, "Polson Wetland (5141): heading for the exit")) == 1      # not tried again


def test_a_window_kept_open_is_closed_on_the_way_out_with_no_hearthstone(
        sim_env: Callable[..., simgame.SimGame]) -> None:
    """No stone to use past it: the window is closed all the same (said aloud) and the walk goes on."""
    game, bot, said = _game(sim_env, at=DEEP, mid=POLSON, monsters=0, close_popups=False)
    w = game.world
    w.bag.pop("Hearthstone")
    w.fuse(w.beasts[0])
    game.at.append((game.clock.time() + 3.0, lambda: w.open_window("notice", ["Bob invites you", "Accept"])))
    poisonmap.require_out(bot, "end")
    assert w.map_id != POLSON and w.dialog is None and w.truth["windows_closed"] == 1, w.truth
    assert w.truth.get("stones", 0) == 0 and w.truth["zone_hits"] == 0 and not game.held_keys()
    assert [speak for line, speak in said if line.startswith("closed a window the game opened")] == [True]


@pytest.mark.parametrize("beast,power", [("Shadow Wolf", 5.0), ("Shadow Wolf", 100.0),
                                         ("Wind Spirit Guardian", 14.0)])
def test_a_walk_to_ending_on_the_map_goes_in_on_a_beast(sim_env: Callable[..., simgame.SimGame], beast: str,
                                                        power: float) -> None:
    game, bot, _said = _game(sim_env, beast=beast, monsters=0)
    w = game.world
    w.fusion = power
    bot.go(POLSON, DEEP)
    assert w.map_id == POLSON and w.truth["beasts_on"] == 1, w.truth
    assert w.truth["bare_longest"] == 0 and w.truth["zone_hits"] == 0, w.truth


def test_a_beast_that_ran_out_of_power_is_not_pressed_again(sim_env: Callable[..., simgame.SimGame]) -> None:
    """Out of fusion power on the way out, no stone: walked on, with no presses the game refuses."""
    game, bot, said = _game(sim_env, at=DEEP, mid=POLSON, monsters=0)
    w = game.world
    w.bag.pop("Hearthstone")
    w.fuse(w.beasts[0])
    w.fusion = 0.3                                              # gone in 6 s
    poisonmap.require_out(bot, "power")
    assert w.map_id != POLSON and w.truth["beast_ran_out"] == 1 and w.truth["deaths"] == 0, w.truth
    assert _lines(said, "Shadow Wolf is off: leaving Polson Wetland")
    assert not _lines(said, "the game wouldn't take")


def test_a_walk_to_the_map_right_after_a_fight_waits_for_its_beast(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, _said = _game(sim_env, monsters=0)
    bot.last_combat = game.clock.time()
    bot.go(POLSON, DEEP)
    w = game.world
    assert w.map_id == POLSON and w.truth["beasts_on"] == 1 and w.truth["bare_longest"] == 0, w.truth


@pytest.mark.parametrize("at,mid,dst,cell", [((312.0, 297.0), WILDS, POLSON, DEEP),
                                             (DEEP, POLSON, WILDS, (300.0, 290.0))])
def test_a_walk_to_just_after_a_hit_gets_its_beast_once_it_is_quiet(
        sim_env: Callable[..., simgame.SimGame], at: tuple[float, float], mid: int, dst: int,
        cell: tuple[float, float]) -> None:
    """Struck a moment ago, no fight (the walking assistant never fights): no beast goes on for a few
    seconds, and it walks into or out of the poison on foot - one goes on as soon as it can."""
    game, bot, _said = _game(sim_env, at=at, mid=mid, monsters=0)
    w = game.world
    bot.last_attacked = game.clock.time()
    bot.go(dst, cell)
    assert w.map_id == dst and w.truth["beasts_on"] == 1, w.truth
    assert w.truth["bare_longest"] <= 10 and w.truth["zone_hits"] == 0 and w.truth.get("stones", 0) == 0, w.truth


def test_a_beast_lost_on_a_walk_to_the_map_goes_back_on(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, _said = _game(sim_env, monsters=0)
    w = game.world
    dropped: list[float] = []

    def drop() -> None:
        if not dropped and w.map_id == POLSON and w.beasts[0]["active"]:
            w.unfuse(w.beasts[0])
            dropped.append(game.clock.time())
    _watch(game, 0.5, drop)
    bot.go(POLSON, DEEP)
    assert dropped and w.map_id == POLSON and w.truth["beasts_on"] == 2, w.truth
    assert w.truth["bare_longest"] <= 10 and w.truth["zone_hits"] == 0 and w.truth.get("stones", 0) == 0, w.truth


def test_a_walk_to_on_foot_on_the_map_gets_a_beast_when_one_can_never_the_stone() -> None:
    b = Fake(POLSON, *DEEP, [_beast()])
    b.walk_only = True
    b.last_attacked = b.clock.time()                        # struck: none goes on yet
    assert poisonmap.walk_check(as_bot(b)) == ""
    b.clock.advance(10)
    assert poisonmap.walk_check(as_bot(b)) == "bare"
    poisonmap.beast_gone(as_bot(b))
    assert b.on() and b.stones == 0
    b.clock.advance(10)
    assert poisonmap.walk_check(as_bot(b)) == ""            # on: walked on
    b.rows[0]["active"], b.talent = False, True
    b.clock.advance(10)
    assert poisonmap.walk_check(as_bot(b)) == ""            # the talent protects: nothing to see to


# ------------------------------------------------------------------ the beast at the door, and after it

class Potions(Fake):
    """A stand-in with a red potion to fill up with on the way in."""

    def potion(self, kind: str) -> tuple[str | None, str | None]:
        return "1", "Large Red Potion"


def _at_the_door(rows: list[dict[str, Any]]) -> Potions:
    b = Potions(WILDS, 312, 296, rows)                       # at the waiting spot, all quiet
    b.zone.poison.farm, b.zone.poison.how = POLSON, "beast"
    b.farm_filter = (None, "", "", [])                                       # type: ignore[attr-defined]
    return b


def test_a_beast_cooling_down_lets_the_farm_start_and_is_waited_for() -> None:
    rows = [_beast(usable_at=int((Clock().time() + 10) * 1000))]            # after a dungeon, say
    b = _at_the_door(rows)
    poisonmap.start(as_bot(b), POLSON, False)                              # not refused
    b.farm_filter = (None, "", "", [])                                       # type: ignore[attr-defined]
    for _i in range(3):
        assert poisonmap.farm_round(as_bot(b), POLSON)
    assert not b.crossed and not b.on() and not b.said("not farming")
    assert b.said("fusion beast cooling down", spoken=True) == [
        "fusion beast cooling down: waiting before going into Polson Wetland"] == b.said("fusion beast")
    b.clock.advance(12)
    poisonmap.farm_round(as_bot(b), POLSON)
    assert b.crossed and b.on() and b.zone.poison.state == hazards.IN


def test_the_beast_gone_while_hp_fills_at_the_door_takes_no_one_in() -> None:
    b = _at_the_door([_beast()])
    real = b.look_after

    def look_after(me: dict[str, Any] | None = None) -> dict[str, Any]:
        for r in b.rows:                              # (a `wait` meanwhile: logged out and back in)
            r["active"] = False
        return real()
    b.look_after = look_after                                              # type: ignore[method-assign]
    poisonmap.farm_round(as_bot(b), POLSON)
    assert not b.crossed and b.mid == WILDS


def test_after_an_unreadable_power_the_door_reads_it_afresh() -> None:
    b = _at_the_door([_on_beast()])
    v = b.zone.poison
    v.state, v.beast, v.power, v.power_read_at = hazards.IN, (501, "Shadow Wolf"), 99.8, b.clock.time() + 20
    b.mid, b.pos, b.power = WILDS, (312.0, 296.0), 16.0
    poisonmap._left(as_bot(b), b.zone, "unread")
    assert v.state == hazards.RECHARGE and v.power is None
    poisonmap.farm_round(as_bot(b), POLSON)
    assert v.state == hazards.RECHARGE and not b.crossed


# ------------------------------------------------------------------ doors: getting unstuck, following

MARION = 5261                             # Marion Sea: behind the sailing port, the far side of Polson


def _planned_leg(here: int, dest: int) -> dict[str, Any]:
    """The leg as the planner writes it (with its exit's number)."""
    i, e = next((i, e) for i, e in enumerate(atlas.maps()[here]["exits"]) if e.get("dest") == dest)
    return {"do": "exit", "map": here, "exit": i, "stand": e["stand"], "rect": e["rect"], "dest": dest}


@pytest.mark.parametrize("on", [False, True])
def test_getting_unstuck_on_the_way_to_a_planned_door_never_takes_the_polson_one(on: bool) -> None:
    """The trip's own door is planned, not the one getting unstuck picks on the way to it: never into
    the poison that way, a beast on or not."""
    class Stuck(TravelMixin, WalkingMixin):
        def __init__(self) -> None:
            self.zone = hazards.ZoneState()
            self.fake = Fake(WILDS, 312, 297, [_on_beast() if on else _beast()])
            self.a, self.clock = self.fake.a, self.fake.clock                   # type: ignore[assignment]
            self.stuck_in_a_row = 0
            self.p: dict[str, Any] = {}                 # (no travel box ticked)
            self.taken: list[int] = []

        def map_id(self) -> int:
            return WILDS

        def me(self) -> dict[str, Any]:
            return self.fake.me()

        def log(self, line: str, speak: bool = False) -> None:
            pass

        def cross_exit(self, leg: dict[str, Any]) -> None:
            self.taken.append(int(leg["dest"]))
            if len(self.taken) == 1:                  # stuck on the way to the planned door
                self.leave_by_exit(atlas.model(WILDS), self.me())
    s = Stuck()
    s._take_exit(_planned_leg(WILDS, 1062), set(), {})
    assert s.taken[0] == 1062 and len(s.taken) == 2 and POLSON not in s.taken


@pytest.mark.parametrize("talent,skipped", [(False, {"down"}), (True, set[str]())])
def test_getting_unstuck_never_pushes_through_the_polson_door(talent: bool, skipped: set[str]) -> None:
    pushed: list[str] = []

    class Stuck(WalkingMixin):
        def __init__(self) -> None:
            self.zone = hazards.ZoneState()
            self.fake = Fake(WILDS, 312, 297, [_on_beast()], talent=talent)
            self.a, self.clock = self.fake.a, self.fake.clock                   # type: ignore[assignment]

        def map_id(self) -> int:
            return WILDS

        def me(self) -> dict[str, Any]:
            return self.fake.me()

        def move_key(self, direction: str) -> str:
            return direction

        def key(self, k: str, ms: int = 60) -> None:
            pushed.append(k)

        def fight_back(self) -> None:
            pass
    s = Stuck()
    assert not s._push_out(WILDS, s.me())
    assert set(pushed) == {"up", "down", "left", "right"} - skipped


def test_a_planned_leg_opens_its_own_door_only() -> None:
    b = Fake(WILDS, 312, 297)
    with poisonmap.planned(b, _planned_leg(WILDS, 1062)):
        assert poisonmap.barred(as_bot(b), _leg(WILDS, POLSON))
    with poisonmap.planned(b, _planned_leg(WILDS, POLSON)):
        assert not poisonmap.barred(as_bot(b), _leg(WILDS, POLSON))
        assert poisonmap.barred(as_bot(b), _leg(PORT, POLSON))


def test_following_from_marion_sea_waits_at_the_ports_door() -> None:
    """The door waited at is one reached without going into the poison."""
    b = Fake(MARION, 390, 5)
    b.following = "Friend"
    b.locate = lambda name: (POLSON, 200, 25)                                      # type: ignore[attr-defined]
    assert follow._follow_where_known(as_bot(b), "Friend", MARION, b.me()) is True
    assert b.mid == PORT and not b.crossed and poisonmap._waiting_there(as_bot(b), _leg(PORT, POLSON))


@pytest.mark.parametrize("beast", [None, "Shadow Wolf"])
def test_following_from_marion_sea_never_crosses_the_poison(sim_env: Callable[..., simgame.SimGame],
                                                            beast: str | None) -> None:
    game, bot, said = _game(sim_env, at=(390.0, 5.0), mid=MARION, beast=beast)
    seen: list[int] = []
    _watch(game, 0.5, lambda: seen.append(game.world.map_id))
    poisonmap.wait_before(bot, "Friend")
    assert game.world.map_id == PORT and POLSON not in seen and game.world.truth["zone_hits"] == 0
    assert not _lines(said, "can't cross")


HOME_FROM = [(WILDS, (290.0, 160.0), WILDS), (MARION, (390.0, 5.0), PORT)]     # start, door waited at


@pytest.mark.parametrize("mid,at,door", HOME_FROM)
@pytest.mark.parametrize("beast", [None, "Shadow Wolf"])
def test_a_message_s_home_to_the_map_stops_at_its_door(sim_env: Callable[..., simgame.SimGame], beast: str | None,
                                                      mid: int, at: tuple[float, float], door: int) -> None:
    """A farm begun on the map, then `home` without the talent: up to a door reached without crossing
    it and no further, as `come`."""
    game, bot, said = _game(sim_env, at=at, mid=mid, beast=beast)
    bot.home_errand = True
    told: list[str] = []
    bot.tell = told.append
    seen: list[int] = []
    _watch(game, 0.5, lambda: seen.append(game.world.map_id))
    bot.go(POLSON, DEEP)
    w = game.world
    assert w.map_id == door and POLSON not in seen and w.truth["zone_hits"] == 0, (w.map_id, w.truth)
    assert poisonmap._waiting_there(bot, _leg(door, POLSON))
    assert told == ["stopped outside Polson Wetland: Poison Immunity isn't activated"]
    assert _lines(said, "stopped outside Polson Wetland") and not _lines(said, "arrived on")


@pytest.mark.parametrize("mid,at,door", HOME_FROM)
def test_a_talent_off_on_the_way_keeps_a_message_s_home_out(sim_env: Callable[..., simgame.SimGame], mid: int,
                                                           at: tuple[float, float], door: int) -> None:
    """The talent on as `home` starts, off on the way (before the door's leg, or walking to it)."""
    game, bot, said = _game(sim_env, at=at, mid=mid, beast=None, talents=("Poison Immunity",), monsters=0)
    bot.home_errand = True
    told: list[str] = []
    bot.tell = told.append
    w = game.world
    seen: list[int] = []

    def lose() -> None:
        seen.append(w.map_id)
        if w.talents and (w.map_id != mid or math.dist((w.x, w.y), at) > 5):
            w.talents.clear()
    _watch(game, 0.2, lose)
    bot.go(POLSON, DEEP)
    assert not w.talents and POLSON not in seen and w.map_id == door and w.truth["zone_hits"] == 0, w.truth
    assert told == ["stopped outside Polson Wetland: Poison Immunity isn't activated"]
    assert not _lines(said, "arrived on") and not _lines(said, "not going into")


def test_a_message_s_home_only_crossing_the_map_goes_on_the_beast(sim_env: Callable[..., simgame.SimGame]) -> None:
    """A farm begun in the water cave, past the poison: crossed on a beast, as any trip is."""
    game, bot, said = _game(sim_env, monsters=0)
    bot.home_errand = True
    cell = poisonmap._arrival(CAVE, POLSON)
    assert cell is not None
    bot.go(CAVE, (float(cell[0]), float(cell[1])))
    w = game.world
    assert w.map_id == CAVE and w.truth["zone_hits"] == 0 and w.truth["bare_longest"] == 0, (w.map_id, w.truth)
    assert _lines(said, "arrived on") and not _lines(said, "stopped outside")


def test_a_message_s_home_from_the_water_cave_waits_at_its_way_out() -> None:
    b = Fake(CAVE, 30, 30)
    told: list[str] = []
    b.tell = told.append                                                           # type: ignore[attr-defined]
    poisonmap.home_at_the_door(as_bot(b))
    assert b.mid == CAVE and not b.crossed and poisonmap._waiting_there(as_bot(b), _leg(CAVE, POLSON))
    assert told == ["stopped outside Polson Wetland: Poison Immunity isn't activated"]


def test_a_message_s_home_goes_in_with_the_talent(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, beast=None, talents=("Poison Immunity",), monsters=0)
    bot.home_errand = True
    told: list[str] = []
    bot.tell = told.append
    bot.go(POLSON, DEEP)
    w = game.world
    assert w.map_id == POLSON and math.dist((w.x, w.y), DEEP) <= 1.5 and w.truth["zone_hits"] == 0, w.truth
    assert not told and _lines(said, "arrived on")


@pytest.mark.parametrize("who,pressed", [("Friend", []), ("friend ", []), ("Bob", ["shift+p"])])
def test_no_shift_p_only_to_the_player_seen_in_there(who: str, pressed: list[str]) -> None:
    b = Fake(WILDS, 290, 280)
    poisonmap.wait_before(as_bot(b), "Friend")
    keys: list[str] = []
    b.key = lambda k, ms=60: keys.append(k)                                        # type: ignore[method-assign]
    assert follow.teleport(as_bot(b), who) is False and keys == pressed


def test_a_talent_farms_trip_stops_at_the_door_when_the_talent_is_gone() -> None:
    """Gone during the trip itself: the door is waited at, a beast takes us in (or the farm is refused)."""
    b = Fake(WILDS, 312, 297)
    v = b.zone.poison
    v.farm, v.how = POLSON, "talent"
    assert poisonmap.gate(as_bot(b), [_leg(WILDS, POLSON)], POLSON, None) == "stop"
    assert v.how == "beast" and v.state == hazards.OUT and v.door and b.mid == WILDS


def test_a_door_into_the_map_reads_the_talent_anew() -> None:
    """Switched off within the seconds a reading is kept: the door is waited at all the same."""
    b = Fake(WILDS, 312, 297, talent=True)
    assert poisonmap.immune(as_bot(b))
    b.talent = False
    b.zone.poison.farm, b.zone.poison.how = POLSON, "talent"
    assert poisonmap.gate(as_bot(b), [_leg(WILDS, POLSON)], POLSON, None) == "stop" and b.mid == WILDS


# ------------------------------------------------------------------ a farm held within a trip

def test_a_farm_held_in_a_dungeon_leaves_the_trips_farm_as_it_was() -> None:
    """Pulled into a dungeon on the way: the dungeon's farm sees none of the trip's zones or poisoned
    map state, and gives it back as it was."""
    b = Fake(1503, 10, 10)
    b.zone.farm, b.zone.state, b.zone.loop = 5281, hazards.WANT, [(1, 1)]
    v = b.zone.poison
    v.farm, v.how, v.state = POLSON, "beast", hazards.RECHARGE
    seen: list[bool] = []

    def farm(mid: int, until: Any = None, instance: bool = False) -> None:
        poisonmap.start(as_bot(b), mid, instance)
        seen.append(b.zone.blocks_beast())
        zonefarm.end(as_bot(b))
        poisonmap.end(as_bot(b))
    b.farm = farm                                                                   # type: ignore[attr-defined]
    dungeonhold._farm_inside(as_bot(b), 1503, lambda: True)
    assert seen == [False]
    assert (b.zone.farm, b.zone.state, b.zone.loop) == (5281, hazards.WANT, [(1, 1)])
    assert b.zone.poison is v and (v.farm, v.how, v.state) == (POLSON, "beast", hazards.RECHARGE)


def test_a_run_begun_in_a_dungeon_still_farms_the_map_protected(sim_env: Callable[..., simgame.SimGame]) -> None:
    """The dungeon is farmed till the game moves us out; the trip then waits at the door as planned."""
    game, bot, said = _game(sim_env)
    w = game.world
    w.go_to(1503, (100.0, 100.0))                                  # Spider cave: a dungeon the bot stays in
    game.at.append((game.clock.time() + 30.0, lambda: w.go_to(WILDS, (312.0, 297.0))))
    bot.farm(POLSON, minutes=3)
    assert w.truth["zone_hits"] == 0 and w.truth["bare_longest"] == 0, w.truth
    assert _lines(said, "in Polson Wetland, protected by Shadow Wolf")


# ------------------------------------------------------------------ a refusal that ends a run

def _beast_expires_at_the_door(w: Any) -> None:
    w.fusion = 0.0                                                  # waited for at the door...
    w.beasts[0]["expires_at"] = int((w.clock.time() + 260) * 1000)  # ... too short for a visit
    w.monsters.clear()                                              # (nothing on Fertile Wilds to die to)
    w.want_monsters = w.crowds[WILDS] = 0


@pytest.mark.slow
@pytest.mark.parametrize("text", ["repeat\n  farm map=5141 minutes=2\nend", "farm map=5141 minutes=2"])
def test_a_refusal_at_the_door_is_no_farm_run(sim_env: Callable[..., simgame.SimGame],
                                             monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    """Never in: the run ends refused (a chain tries the row no more today), with the reason."""
    game, s = _run(sim_env, monkeypatch, "end_at here\n" + text, "Shadow Wolf", setup=_beast_expires_at_the_door)
    assert not s.timed_out and s.run.end_kind == "refused" and not s.run.ended_by_itself, list(s.lines)[-20:]
    assert s.reason == "Shadow Wolf expires soon - not used in Polson Wetland" and game.world.truth["zone_hits"] == 0


# ------------------------------------------------------------------ the survey, the run's end

@pytest.mark.slow
@pytest.mark.parametrize("before", ["", "say surveying\n", "set n = 1\nwait 1\n"])
def test_a_survey_here_begun_in_the_poison_skips_it_not_the_town(sim_env: Callable[..., simgame.SimGame],
                                                                 monkeypatch: pytest.MonkeyPatch,
                                                                 before: str) -> None:
    surveyed: list[int] = []

    def surveying(b: Bot, mid: int, **kwargs: Any) -> None:
        surveyed.append(mid)
    monkeypatch.setattr(survey, "survey_map", surveying)
    game, s = _run(sim_env, monkeypatch, "end_at here\n" + before + "survey here", None,
                   setup=lambda w: w.go_to(POLSON, DEEP))
    assert not surveyed and s.said("skipping Polson Wetland (5141)"), (surveyed, list(s.lines)[-20:])
    assert game.world.map_id != POLSON and s.reason == "finished"


@pytest.mark.parametrize("line,skips", [
    ("login", True), ("login Hero", True), ("say hi", True), ("wait 5", True), ("set n = 1", True),
    ("chat map hi", True), ("wait_until hp > 1", True), ("stop_when minutes > 5", True), ("heal", True),
    ("sound_watch 1", True), ("travel 1041", False), ("walk 10 10", False), ("hearthstone", False)])
def test_the_lines_before_survey_here_that_move_nobody(line: str, skips: bool,
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    run_of = script.Runner.__new__(script.Runner)
    b = Fake(POLSON, *DEEP)
    b.zone.poison.survey_left_out = True
    run_of.bot = as_bot(b)
    monkeypatch.setattr(script.Runner, "_holds", returning(None))
    for node in script.parse(line)[0]:
        monkeypatch.setattr(script.Runner, "_do_" + node.kind, returning(None), raising=False)
        run_of.step(node)
    assert b.zone.poison.survey_left_out is skips


@pytest.mark.parametrize("at,moved", [((200.0, 100.0), True), ((312.0, 297.0), False)])
def test_an_end_place_in_the_poison_ends_somewhere_safe(sim_env: Callable[..., simgame.SimGame],
                                                        at: tuple[float, float], moved: bool) -> None:
    game, bot, said = _game(sim_env, at=at, monsters=0)
    w = game.world
    bot.p["end_with_hearthstone"] = True                  # (the box, off unless the player ticks it)
    bot.end_place = ("place", POLSON, [30.0, 30.0])
    bot.finish()
    assert w.map_id != POLSON and atlas.in_safe_zone(w.map_id, w.x, w.y), (w.map_id, w.x, w.y)
    assert _lines(said, "the end place is in Polson Wetland: staying out of it")
    assert bool(w.truth.get("stones")) is moved                       # already safe: not moved


def test_with_the_hearthstone_box_off_such_an_end_walks_to_a_map_without_monsters(
        sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, at=(200.0, 100.0), monsters=0)
    w = game.world
    assert bot.p["end_with_hearthstone"] is False
    bot.end_place = ("place", POLSON, [30.0, 30.0])
    bot.finish()
    assert w.map_id != POLSON and not atlas.zones(w.map_id), (w.map_id, w.x, w.y)
    assert not w.truth.get("stones") and _lines(said, "the end place is in Polson Wetland: staying out of it")


def test_the_daily_stop_waits_for_the_walk_out_at_the_end(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, _said = _game(sim_env, at=DEEP, mid=POLSON, monsters=0)
    w = game.world
    w.fuse(w.beasts[0])
    bot.end_place = ("here",)
    bot.daily_stop_at = game.clock.time() + 5.0                       # due while walking out
    bot.finish()
    assert w.map_id != POLSON and w.truth["zone_hits"] == 0


def test_a_keyboard_tool_never_moves_the_character_off_the_poison(sim_env: Callable[..., simgame.SimGame],
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    game, bot, _said = _game(sim_env, at=DEEP, mid=POLSON, monsters=0)
    w = game.world
    w.fuse(w.beasts[0])
    run = Run(keyboard.COMMAND + ' "Hero"', "Keyboard", os.getpid(), lambda line, speak, run: None,
              lambda reason, run: None, clock=game.clock)
    run.kind, run.bot = "errand", bot

    def nothing(self: script.Runner) -> None:
        pass
    monkeypatch.setattr(script.Runner, "run", nothing)
    assert run._play(bot) is None
    run.guard(bot)                                        # (the same when the run stops on its own)
    run._left_in_zone(bot)
    assert w.map_id == POLSON and not w.truth.get("stones") and w.beasts[0]["active"]


# ------------------------------------------------------------------ what is said

@pytest.mark.parametrize("agent,old", [(40, True), (99, False)])
def test_an_unreadable_power_refusal_names_the_power_not_a_beast(agent: int, old: bool) -> None:
    b = Fake(WILDS, 312, 297)
    b.agent_sheet, b.agent_version = False, agent
    with pytest.raises(FarmRefused) as refused:
        poisonmap.start(as_bot(b), POLSON, False)
    assert str(refused.value) == "fusion power can't be read - staying out of Polson Wetland"
    assert bool(b.said("fusion power can't be read (the game's agent is too old")) is old
    assert not b.said("not farming")


@pytest.mark.parametrize("on", [False, True])
def test_no_minutes_in_a_message_once_the_beast_is_gone(on: bool) -> None:
    """Walking out with no beast on (lost on the way, or none from the start)."""
    b = Fake(POLSON, *DEEP, [_on_beast() if on else _beast()], power=30.0)
    b.stone = False
    v = b.zone.poison
    v.farm, v.how, v.state, v.power = POLSON, "beast", hazards.IN, 30.0
    b.last_combat = b.clock.time()                              # (too soon to put one back on)
    notes: list[str] = []

    def walk(leg: dict[str, Any]) -> None:
        for r in b.rows:
            r["active"] = False
        b.clock.advance(2.0)
        poisonmap.walk_check(as_bot(b))
        if on:
            poisonmap.beast_gone(as_bot(b))
        notes.append(poisonmap.pm_note(b))
        Fake.cross_exit(b, leg)
    b.cross_exit = walk                                                              # type: ignore[method-assign]
    poisonmap.require_out(as_bot(b), "power")
    assert notes == [""]


def test_the_messages_note_begins_with_a_capital() -> None:
    b = Fake(POLSON, *DEEP, [_on_beast()])
    b.zone.poison.farm, b.zone.poison.power = POLSON, 45.0

    class Host:
        def run_for(self, pid: int) -> Any:
            return type("Run", (), {"bot": b})()

    class Me:
        host, pid = Host(), 1
    note = messages.Messenger._fusion_note(cast(Any, Me()))
    assert note == " In Polson Wetland: the fusion beast comes off in about 15 minutes"


def test_a_talent_never_read_is_said_unreadable_not_a_beast_to_choose() -> None:
    b = Fake(WILDS, 312, 297, fight_beast="none")
    real = b.json
    b.json = lambda line: {"error": "busy"} if line == "mem skills" else real(line)   # type: ignore[method-assign]
    with pytest.raises(FarmRefused) as refused:
        poisonmap.start(as_bot(b), POLSON, False)
    assert str(refused.value) == "the talents can't be read - staying out of Polson Wetland"
    assert b.said("the talents can't be read", spoken=True) and not b.said("not farming")
    b = Fake(POLSON, *DEEP, fight_beast="none")                  # on it: said, then out
    b.json = lambda line: {"error": "busy"} if line == "mem skills" else Fake.json(b, line)  # type: ignore[method-assign]
    with pytest.raises(FarmRefused):
        poisonmap.start(as_bot(b), POLSON, False)
    assert b.mid != POLSON and len(b.said("the talents can't be read", spoken=True)) == 1


# ------------------------------------------------------------------ a beast that expires, a Walk to's beast

def _expiring(b: Fake, seconds: float) -> list[dict[str, Any]]:
    return [_on_beast(expires_at=int((b.clock.time() + seconds) * 1000))]


@pytest.mark.parametrize("left,due", [(10_000.0, ""), (150.0, "expiring")])
def test_a_beast_about_to_expire_inside_walks_us_out_in_time(left: float, due: str) -> None:
    b = Fake(POLSON, *DEEP)
    b.rows = _expiring(b, left)
    v = b.zone.poison
    v.farm, v.state, v.how, v.beast = POLSON, hazards.IN, "beast", (501, "Shadow Wolf")
    v.power_at = v.entered_at = b.clock.time()
    poisonmap.watch(as_bot(b), b.me())
    assert v.due == due
    assert ("Shadow Wolf expires soon: leaving Polson Wetland" in [line for line, _speak in b.lines]) is bool(due)


def test_a_beast_that_would_expire_before_a_door_takes_the_stone() -> None:
    b = Fake(POLSON, *DEEP)
    b.rows = _expiring(b, 10.0)
    poisonmap.require_out(as_bot(b), "expiring")
    assert b.stones == 1 and not b.walked


def test_a_trip_leaving_the_map_on_foot_fights_as_ever_and_gives_no_minutes() -> None:
    b = Fake(POLSON, *DEEP, [_beast(usable_at=4e9)])              # (none will go on)
    b.poison_immune = lambda: False                               # type: ignore[attr-defined]
    assert TravelMixin._ride_into_poison(as_bot(b), leaving=True) is False
    assert b.zone.poison.bare


def test_a_walk_to_waits_at_the_door_for_a_beast_then_goes_in_saying_so() -> None:
    door = _leg(WILDS, POLSON)
    b = Fake(WILDS, *poisonmap._spot(door), [_beast(usable_at=4e9)])
    b.walk_only = True
    began = b.clock.time()
    assert poisonmap.gate(as_bot(b), [door], POLSON, None) == ""
    assert b.clock.time() - began >= poisonmap.MOUNT_WAIT
    assert b.said("going into Polson Wetland on foot: no fusion beast would go on", spoken=True)


def test_a_walk_to_puts_a_beast_on_at_the_door() -> None:
    door = _leg(WILDS, POLSON)
    b = Fake(WILDS, 312.0, 290.0, [_beast()])
    b.walk_only = True
    assert poisonmap.gate(as_bot(b), [door], POLSON, None) == "" and b.on()
    assert b.walked == [poisonmap._spot(door)] and not b.said("going into")


@pytest.mark.slow
@pytest.mark.parametrize("text", ["repeat 1\n  survey here\nend", "sub look\n  survey here\nend\ncall look",
                                  "say surveying\nrepeat 1\n  wait 1\n  survey here\nend",
                                  "if 1 == 2\n  survey here\nend\nsurvey here"])
def test_survey_here_inside_a_block_begun_in_the_poison_is_left_out(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    surveyed: list[int] = []

    def surveying(b: Bot, mid: int, **kwargs: Any) -> None:
        surveyed.append(mid)
    monkeypatch.setattr(survey, "survey_map", surveying)
    game, s = _run(sim_env, monkeypatch, "end_at here\n" + text, None, setup=lambda w: w.go_to(POLSON, DEEP))
    assert not surveyed and s.said("skipping Polson Wetland (5141)"), (surveyed, list(s.lines)[-20:])
    assert game.world.map_id != POLSON


def test_a_walk_to_stepped_into_the_poison_while_waiting_plans_again() -> None:
    door = _leg(WILDS, POLSON)
    b = Fake(WILDS, *poisonmap._spot(door), [_beast(usable_at=4e9)])
    b.walk_only = True

    def pushed_in(me: dict[str, Any] | None = None) -> dict[str, Any]:
        b.mid, b.pos = POLSON, DEEP
        return b.me()
    b.look_after = pushed_in                                                       # type: ignore[method-assign]
    assert poisonmap.gate(as_bot(b), [door], POLSON, None) == "replan"
    assert not b.said("going into")


def test_a_short_trip_leaves_by_the_nearest_door_when_the_beast_expires_first() -> None:
    b = Fake(POLSON, *DEEP, [_on_beast()])
    v = b.zone.poison
    v.power = 100.0
    nearest = poisonmap._doors_from(as_bot(b), b.zone, wilds_first=False)
    b.rows = [_on_beast(expires_at=int((b.clock.time() + 1) * 1000))]
    assert poisonmap._doors_from(as_bot(b), b.zone, wilds_first=True) == nearest


# ------------------------------------------------------------------ what the results count

def _results(game: simgame.SimGame, bot: Bot) -> stats.Tally:
    """The run's results, kept as the runner keeps them."""
    bot.tally = stats.Tally("Hero", "farm", clock=game.clock)
    return bot.tally


def _counted(tally: stats.Tally) -> tuple[int, int, int]:
    """(entries, left for low fusion power, left for anything else)."""
    r = tally.result()
    return r["zone_entries"], r["zone_leaves_power"], r["zone_leaves_other"]


def test_the_results_count_each_visit_on_the_beast(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, hazard_exit_power=90)
    tally = _results(game, bot)
    inside: list[bool] = []                            # a second apart: is a visit under way?
    _watch(game, 1.0, lambda: inside.append(bot.zone.poison.state in (hazards.IN, hazards.LEAVING)))
    bot.farm(POLSON, minutes=16)
    visits = len(_lines(said, "in Polson Wetland, protected"))
    entries, power, other = _counted(tally)
    assert entries == visits >= 2 and power >= 1 and power + other == entries
    r = tally.result()
    assert r["zone_minutes"] == pytest.approx(sum(inside) / 60, abs=0.6)
    assert 0 < r["zone_minutes"] <= r["farm_minutes"] + 0.1          # (the walk out is farming time too)


def test_the_talent_visit_is_one_entry_ended_with_the_farm(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, _said = _game(sim_env, beast=None, talents=("Poison Immunity",))
    tally = _results(game, bot)
    bot.farm(POLSON, minutes=3)
    assert _counted(tally) == (1, 0, 1)
    assert 1 < tally.result()["zone_minutes"] <= tally.result()["farm_minutes"]


@pytest.mark.parametrize("way", ["hearthstone", "on foot"])
def test_a_town_trip_ends_the_visit_and_the_way_back_begins_another(sim_env: Callable[..., simgame.SimGame],
                                                                    way: str) -> None:
    game, bot, _said = _game(sim_env, beast=None, talents=("Poison Immunity",))
    tally = _results(game, bot)
    w = game.world
    went: list[float] = []

    def trip(b: Bot) -> None:
        if way == "hearthstone":
            b.go_home(tries=1)
        else:
            b.travel(CITY[0], (int(CITY[1]), int(CITY[2])))
        went.append(game.clock.time())

    asked: list[float] = []

    def ask() -> None:
        if not asked and w.map_id == POLSON and bot.zone.poison.state == hazards.IN and bot.requests.empty():
            asked.append(game.clock.time())
            bot.requests.put(trip)
    _watch(game, 1.0, ask)
    bot.farm(POLSON, minutes=6)
    assert went and _counted(tally) == (2, 0, 2), w.truth


@pytest.mark.parametrize("what", ["stop", "death", "beast dropped", "talent lost"])
def test_the_results_count_how_a_visit_ends(sim_env: Callable[..., simgame.SimGame], what: str) -> None:
    talent = what == "talent lost"
    game, bot, said = _game(sim_env, beast=None if talent else "Shadow Wolf",
                            talents=("Poison Immunity",) if talent else ())
    tally = _results(game, bot)
    w = game.world
    since: list[float] = []
    done: list[float] = []

    def act() -> None:
        if done or w.map_id != POLSON or bot.zone.poison.state != hazards.IN:
            return
        since.append(game.clock.time())
        if game.clock.time() - since[0] < 15:
            return
        done.append(game.clock.time())
        if what == "stop":
            bot.stop_event.set()                                               # type: ignore[attr-defined]
        elif what == "death":
            w.die()
        elif what == "talent lost":
            w.talents.clear()
        else:
            w.unfuse(w.beasts[0])
    _watch(game, 0.5, act)
    if what == "stop":
        with pytest.raises(Stopped):
            bot.farm(POLSON, minutes=8)
    elif what == "talent lost":
        with pytest.raises(FarmRefused):                                       # (nothing else to go in on)
            bot.farm(POLSON, minutes=8)
    else:
        bot.farm(POLSON, minutes=14 if what == "death" else 4)
    visits = len(_lines(said, "in Polson Wetland, protected"))
    entries, power, other = _counted(tally)
    assert done and entries == visits and power == 0 and tally.result()["zone_minutes"] >= 0.2
    assert other == (0 if what == "stop" else entries)


@pytest.mark.parametrize("power,counted", [(9.0, (1, 1, 0)), (60.0, (1, 0, 0))])
def test_a_trip_short_of_power_is_a_leave_for_low_power(power: float, counted: tuple[int, int, int]) -> None:
    b = Fake(POLSON, 30, 390, [_on_beast()], power=power)
    b.stone = False
    b.tally = stats.Tally("Hero", "farm", clock=b.clock)
    v = b.zone.poison
    v.farm, v.how, v.state, v.beast = POLSON, "beast", hazards.IN, (501, "Shadow Wolf")
    stats.zone_entered(as_bot(b), POLSON)
    poisonmap.gate(as_bot(b), [_leg(POLSON, CAVE)], CAVE, None)
    assert _counted(b.tally) == counted


def test_a_talent_lost_with_a_beast_that_cannot_take_over_is_no_leave_for_low_power() -> None:
    """The talent off with a Fierce beast on that expires too soon to take over, the power full."""
    b = Fake(POLSON, *DEEP, [], power=80.0)
    b.rows = [_on_beast(expires_at=int((b.clock.time() + 30) * 1000))]
    b.stone = False
    b.tally = stats.Tally("Hero", "farm", clock=b.clock)
    v = b.zone.poison
    v.farm, v.how, v.state, v.power = POLSON, "talent", hazards.IN, 80.0
    stats.zone_entered(as_bot(b), POLSON)
    poisonmap.farm_round(as_bot(b), POLSON)
    assert _counted(b.tally) == (1, 0, 1)


def test_the_farm_s_end_while_a_leave_for_power_is_due_is_one_for_power() -> None:
    b = Fake(POLSON, *DEEP, [_on_beast()], power=9.0)
    b.stone = False
    b.tally = stats.Tally("Hero", "farm", clock=b.clock)
    v = b.zone.poison
    v.farm, v.how, v.state, v.beast = POLSON, "beast", hazards.IN, (501, "Shadow Wolf")
    v.power, v.due = 9.0, "power"
    stats.zone_entered(as_bot(b), POLSON)
    poisonmap.require_out(as_bot(b), "end")
    assert _counted(b.tally) == (1, 1, 0)


@pytest.mark.parametrize("talent", [True, False])
def test_off_the_map_with_the_talent_or_without_the_visit_is_over(talent: bool) -> None:
    b = Fake(WILDS, 100, 100, talent=talent)                  # far from the door: the trip is the farm's
    b.tally = stats.Tally("Hero", "farm", clock=b.clock)
    v = b.zone.poison
    v.farm, v.how, v.state = POLSON, "talent", hazards.IN
    stats.zone_entered(as_bot(b), POLSON)
    poisonmap.farm_round(as_bot(b), POLSON)
    assert v.state != hazards.IN and _counted(b.tally) == (1, 0, 1)
