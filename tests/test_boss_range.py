# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
""""Keep my distance while fighting a boss" (engine/bossrange): a character that fights from afar
keeps its steps from the boss it fights - a field boss with "Keep away from bosses" off, or a
dungeon boss - moving round it when it comes close, never past it, and never into a no-go circle,
out of the farm area or to a door. Melee characters are left as they are.

The ground is an open field made out of central plains (1041)."""

from __future__ import annotations

import copy
import math
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
from conftest import as_bot, as_kind, stand_in

from test_fighting import ME, Bot, Clock, FakeTracker, Pick, profile
from test_walk_obstacles import cells_walked
from unclefarmer import atlas, settings
from unclefarmer.atlaslib import MapModel
from unclefarmer.clock import CLOCK
from unclefarmer.engine import bosses, bossrange
from unclefarmer.engine.botparts.walking import WalkingMixin
from unclefarmer.engine.combat import SkillBook
from unclefarmer.engine.kills import KillTracker

MID = 1041
SIZE = 100


def field(monkeypatch: pytest.MonkeyPatch, walls: set[tuple[int, int]] | None = None,
          doors: set[tuple[int, int]] | None = None) -> MapModel:
    m = copy.copy(atlas.model(MID))
    walk = np.zeros_like(m.walk)
    walk[1:SIZE + 1, 1:SIZE + 1] = True
    for x, y in walls or ():
        walk[y, x] = False
    portal = np.zeros_like(m.portal)
    for x, y in doors or ():
        portal[y, x] = True
    m.walk, m.portal = walk, portal
    for name in ("directional", "oneway", "barrier", "hazard"):
        setattr(m, name, np.zeros_like(getattr(m, name)))
    m.gate = np.zeros_like(m.gate)
    m.exits, m.jumps = [], []
    m._route_cache, m._route_loose, m._two_way, m._open = {}, {}, [], {}
    m._clear()
    m._components()
    m._cache_flat()
    monkeypatch.setattr(atlas, "model", stand_in(atlas.model, lambda mid: m))
    return m


def boss(x: float, y: float, hp: int = 900000, name: str = "Death Worm", i: int = -1) -> dict[str, Any]:
    return {"id": i, "kind": "monster", "side": -2, "name": name, "x": x, "y": y, "hp": hp, "maxhp": 900000}


def wolf(i: int, x: float, y: float) -> dict[str, Any]:
    return {"id": i, "kind": "monster", "side": -2, "name": "Wolf", "x": x, "y": y, "hp": 100, "maxhp": 100}


class Hunter(Bot):
    """test_fighting's bot on the open field, its walks planned for real and then arrived at."""

    def __init__(self, entities: list[dict[str, Any]], me: tuple[float, float] = (40.0, 50.0), **prof: Any) -> None:
        p = profile(attack_range=19.5, boss_distance=0, boss_fight_keep=True)
        p.update(prof)
        super().__init__(prof=p, entities=entities, map_id=MID,
                         me={"id": ME, "x": me[0], "y": me[1], "hp": 100.0, "maxhp": 100.0})
        self.spot_no_go = []
        self.plans: list[tuple[tuple[int, int], list[tuple[int, int]]]] = []
        self.hitting: set[int] = set()
        self.said: list[str] = []
        self.on_the_way: Callable[[], None] | None = None
        self.near_said: list[bool] = []
        self.count_kills = lambda snap=None: []      # type: ignore[method-assign]
        self.kill_tracker = as_kind(KillTracker, FakeTracker(live=False))

    def attackers(self) -> set[int]:
        return self.hitting

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)
        if speak:
            self.said.append(line)

    def walk_to(self, cell: tuple[float, float], map_change: bool = False,
                near: Callable[[dict[str, Any]], bool] | None = None) -> str:
        goal = (int(cell[0]), int(cell[1]))
        here = (int(self.self_["x"]), int(self.self_["y"]))
        hops = self._walk_plan_off(atlas.model(MID), MID, here, goal, True, False, replan=False)
        self.plans.append((here, hops or []))
        if near is not None:
            if self.on_the_way is not None:
                self.on_the_way()
            self.near_said.append(near(self.self_))
        self.self_["x"], self.self_["y"] = float(goal[0]), float(goal[1])
        self.walked.append(goal)
        return "arrived"


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock()
    monkeypatch.setattr(CLOCK, "time", c.time)
    return c


def far(a: tuple[float, float], e: dict[str, Any]) -> float:
    return math.hypot(a[0] - e["x"], a[1] - e["y"])


def step(b: Hunter, mid: int = -1, keep: float = 19.0) -> bool:
    snap = b.snap()
    got = bossrange.fought(as_bot(b), snap, mid)
    assert got is not None
    return bossrange.step(as_bot(b), snap, mid, got, keep)


def test_the_box_is_off_by_default_and_melee_characters_are_left_alone(clock: Clock) -> None:
    assert settings.PROFILE_DEFAULTS["boss_fight_keep"] is False
    assert settings.PROFILE_DEFAULTS["boss_fight_steps"] == 19
    b = Hunter([])
    assert bossrange.kept(as_bot(b)) == 19.0
    b.p["boss_fight_keep"] = False
    assert bossrange.kept(as_bot(b)) is None
    b.p["boss_fight_keep"] = True
    b.p["attack_range"] = 4.5                                   # it fights from close by
    assert bossrange.kept(as_bot(b)) is None
    b.p["attack_range"] = 19.5
    b.skillbook = as_kind(SkillBook, Pick(cls="Warrior"))      # a melee class, whatever its reach
    assert bossrange.kept(as_bot(b)) is None
    b.skillbook = as_kind(SkillBook, Pick(cls="Mage"))
    assert bossrange.kept(as_bot(b)) == 19.0


def test_steps_beyond_our_reach_are_cut_to_inside_it_and_said_once_a_boss_is_fought(clock: Clock) -> None:
    b = Hunter([wolf(-3, 45, 50)], boss_fight_steps=30)
    assert bossrange.in_fight(as_bot(b), b.snap(), -3) is None and b.said == []    # no boss yet
    b.entities.append(boss(48, 50))
    for _twice in range(2):
        got = bossrange.in_fight(as_bot(b), b.snap(), -1)
        assert got is not None and got[1] == 19.0
    assert b.said == ["30 steps from a boss is beyond our reach of 19.5 - keeping 19 steps from it"]
    for value, steps in ((12, 12.0), (2, 5.0), (99, 19.0), ("far", 19.0), (None, 19.0), (True, 19.0)):
        b.p["boss_fight_steps"] = value
        assert bossrange.kept(as_bot(b)) == steps, value
    assert len(b.said) == 1


def test_which_boss_the_fight_has(clock: Clock) -> None:
    worm, cathy = boss(50, 50), boss(45, 50, name="Princess Cathy", i=-2, hp=900000)
    b = Hunter([worm, cathy, wolf(-3, 41, 50)])
    got = bossrange.fought(as_bot(b), b.snap(), -1)
    assert got is not None and got["id"] == -1                  # a field boss, keep away off
    assert bossrange.fought(as_bot(b), b.snap(), -3) is None    # it leaves us be: not this fight's
    b.hitting = {-1}
    got = bossrange.fought(as_bot(b), b.snap(), -3)
    assert got is not None and got["id"] == -1                  # it strikes us
    b.p["boss_distance"] = 40                                   # kept away from: never fought
    assert bossrange.fought(as_bot(b), b.snap(), -1) is None
    b.in_instance = True                                        # a dungeon: any super monster
    got = bossrange.fought(as_bot(b), b.snap(), -2)
    assert got is not None and got["id"] == -2
    b.hitting = set()
    assert bossrange.fought(as_bot(b), b.snap(), -3) is None    # neither hurt nor striking
    b.entities[1]["hp"] = 5000                                  # the team is on it
    got = bossrange.fought(as_bot(b), b.snap(), -3)
    assert got is not None and got["id"] == -2
    b.entities[1]["hp"] = 0                                     # dead
    assert bossrange.fought(as_bot(b), b.snap(), -2) is None


def test_the_dungeon_bosses_are_the_game_s_other_super_monsters() -> None:
    assert "princess cathy" in bosses.others() and "death worm" not in bosses.others()
    assert not bosses.others() & set(bosses.names())
    assert bosses.is_dungeon_boss(boss(0, 0, name="Grizzly  King"))
    assert bosses.is_dungeon_boss(boss(0, 0, name="Ice Queen Los"))
    assert not bosses.is_dungeon_boss(boss(0, 0, name="Crimson Scorpion"))
    assert not bosses.is_boss(boss(0, 0, name="Grizzly King"))  # outside a dungeon it is no field boss


def test_a_boss_come_close_sends_us_the_steps_round_it_and_not_past_it(
        monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    m = field(monkeypatch)
    worm = boss(48, 50)
    b = Hunter([worm])
    assert step(b)
    [(here, hops)] = b.plans
    spot = b.walked[0]
    assert 18.0 <= far(spot, worm) <= 19.5 and b.clear_shot({"x": spot[0], "y": spot[1]}, worm, MID)
    assert min(far(c, worm) for c in cells_walked(m, here, hops)) > 6.9      # never closer than we were
    assert b.said == ["Death Worm (a boss) is 8 steps away - moving to keep 19 steps from it while we fight"]


def test_a_boss_at_about_the_steps_kept_moves_nothing(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    field(monkeypatch)
    b = Hunter([boss(57, 50)])                                   # 17: not closer than 19 - 2
    assert not step(b) and b.walked == []


def test_a_move_is_fought_from_before_another(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    field(monkeypatch)
    b = Hunter([boss(48, 50)])
    assert step(b)
    b.entities[0]["x"], b.entities[0]["y"] = b.self_["x"] + 5, b.self_["y"]
    assert not step(b)                                           # no jitter
    clock.advance(bossrange.GAP + 0.1)
    assert step(b) and len(b.walked) == 2


def test_the_spot_is_away_from_other_monsters(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    field(monkeypatch)
    pack = [wolf(-10 - i, 29 + i, 50) for i in range(3)] + [wolf(-20, 30, 44), wolf(-21, 30, 56)]
    b = Hunter([boss(48, 50), *pack])
    assert step(b)
    assert all(far(b.walked[0], w) > bossrange.CROWD for w in pack)


def test_the_spot_is_the_steps_away_from_every_boss_of_the_fight(
        monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    field(monkeypatch)
    other = boss(28, 50, name="Lich King", i=-2)                  # behind us, 12 steps off
    b = Hunter([boss(48, 50), other])
    assert step(b)
    assert far(b.walked[0], other) >= 17 and far(b.walked[0], b.entities[0]) >= 18


def test_the_spot_keeps_the_monster_we_fight_in_reach(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    field(monkeypatch)
    ours = wolf(-3, 48, 75)
    b = Hunter([boss(48, 50), ours])
    b.hitting = {-1}
    assert step(b, mid=-3)
    assert far(b.walked[0], ours) <= 19.5


def test_never_into_a_no_go_circle_an_elite_zone_out_of_the_area_or_to_a_door(
        monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    field(monkeypatch, doors={(29, y) for y in range(1, 101)})
    worm = boss(48, 50)
    b = Hunter([worm])
    b.spot_no_go = [(30.0, 40.0, 8.0)]
    elite = (20.0, 52.0, 44.0, 70.0)
    b.farm_filter = ([30, 30, 90, 70], "", "", [elite])
    assert step(b)
    x, y = b.walked[0]
    assert math.hypot(x - 30, y - 40) > 8 and not (20 <= x <= 44 and 52 <= y <= 70)
    assert 27 <= x <= 93 and 27 <= y <= 73 and abs(x - 29) > 1
    [(here, hops)] = b.plans
    walked = cells_walked(atlas.model(MID), here, hops)
    assert all(math.hypot(c[0] - 30, c[1] - 40) > 8 and c[0] != 29 and not (20 <= c[0] <= 44 and 52 <= c[1] <= 70)
               for c in walked)


def test_the_boss_zone_we_fight_in_is_no_forbidden_ground(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    field(monkeypatch)
    zone = (1.0, 1.0, 100.0, 100.0)
    b = Hunter([boss(48, 50)])
    b.farm_filter = (None, "", "", [zone])
    b.boss_zone = as_kind(type(None), type("Zone", (), {"rects": [zone]})())    # type: ignore[assignment]
    assert step(b) and b.walked


def test_cornered_we_take_the_furthest_spot_or_fight_where_we_stand(
        monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    room = {(x, y) for x in range(1, 101) for y in range(1, 101) if not (40 <= x <= 52 and 48 <= y <= 52)}
    field(monkeypatch, walls=room)
    worm = boss(48, 50)
    b = Hunter([worm], me=(44.0, 50.0))
    assert step(b)
    assert far(b.walked[0], worm) >= 6 and b.walked[0][0] <= 42        # the far end of the room
    b.walked.clear()
    b.self_["x"], b.self_["y"] = 40.0, 50.0                           # already in the corner
    clock.advance(bossrange.GAP + 0.1)
    assert not step(b) and b.walked == []
    assert b.__dict__["boss_range_next"] == clock.now + bossrange.STAY


class Book(Pick):
    """The picker on the way: a shield when our HP is low, else nothing."""

    def __init__(self, **kw: Any) -> None:
        super().__init__(**kw)
        self.on_the_move = False
        self.moving: list[bool] = []

    def emergency(self, me: dict[str, Any], now: float, fighting: bool = False) -> tuple[str, str] | None:
        self.moving.append(self.on_the_move)
        return ("7", "Shield") if me["hp"] < 50 else None

    def heal_now(self, me: dict[str, Any], now: float) -> tuple[str, str] | None:
        return None

    def free_press(self, me: dict[str, Any], now: float) -> tuple[str, str] | None:
        return None

    def gcd_wait(self, now: float) -> bool:
        return False


def test_we_look_after_ourselves_on_the_way_and_stop_when_the_boss_dies(
        monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    field(monkeypatch)
    b = Hunter([boss(48, 50)])
    book = Book(cls="Priest")
    b.skillbook = as_kind(SkillBook, book)
    b.self_["hp"] = 30.0
    assert step(b)
    assert b.keys_pressed == ["7"] and book.moving == [True] and not book.on_the_move
    assert b.near_said == [False]
    b.self_["x"], b.self_["y"] = 40.0, 50.0
    b.on_the_way = lambda: b.entities[0].update(hp=0)
    clock.advance(bossrange.GAP + 0.1)
    assert step(b) and b.near_said == [False, True]


def test_with_shoot_while_walking_the_boss_is_shot_on_the_way(
        monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    field(monkeypatch)
    b = Hunter([boss(48, 50)], shoot_while_walking=True)
    book = Book(cls="Priest", pick=("1", "Smite"))
    b.skillbook = as_kind(SkillBook, book)
    b.ui = lambda: {"target": -1}      # type: ignore[method-assign]
    assert step(b)
    assert b.keys_pressed == ["1"]


def test_players_in_the_only_way_never_send_us_through_a_no_go_circle(
        monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    field(monkeypatch)
    monkeypatch.setattr(atlas, "in_safe_zone", stand_in(atlas.in_safe_zone, lambda mid, x, y: False))
    b = Hunter([boss(48, 50)])
    b.sleep = clock.advance          # type: ignore[method-assign]
    ring =[(40 + dx, 50 + dy) for dx in range(-2, 3) for dy in range(-2, 3) if max(abs(dx), abs(dy)) == 2]
    b.entities += [{"id": 2000 + i, "kind": "player", "name": "Bob", "x": float(x), "y": float(y), "hp": 100,
                    "maxhp": 100} for i, (x, y) in enumerate(ring)]
    b.walk_to = lambda cell, map_change=False, near=None: WalkingMixin.walk_to(b, cell, map_change, near)   # type: ignore[method-assign]
    assert step(b)
    assert b.keys_pressed == [] and b.__dict__.get("walk_keep_off") is None
    assert b.__dict__["boss_range_next"] == clock.now + bossrange.STAY


def fight(b: Hunter, clock: Clock, mob: dict[str, Any]) -> None:
    """The real fight loop, time going by as it sleeps, until the fight's own rules end it."""
    b.skillbook = as_kind(SkillBook, Book(want_follow=False, cls="Mage"))
    b.sleep = clock.advance          # type: ignore[method-assign]
    b._hit_until_down(dict(mob))


def test_the_fight_goes_on_from_the_new_spot(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    field(monkeypatch)
    worm = boss(48, 50)
    b = Hunter([worm], no_damage_timeout=5.0, no_damage_casts=99, fight_timeout=20.0)
    fight(b, clock, worm)
    assert len(b.walked) == 1                                 # once, then fought from there
    assert any("takes no damage" in line for line in b.lines)  # the fight's own rules end it


def test_unticked_the_fight_never_moves(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    field(monkeypatch)
    worm = boss(48, 50)
    b = Hunter([worm], boss_fight_keep=False, no_damage_timeout=5.0, no_damage_casts=99)
    fight(b, clock, worm)
    assert b.walked == [] and b.plans == []
