# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
"""Walking off from a boss goes round it: the spot is chosen among those that can be reached
without passing near it, and the walk there is planned with a circle round it (engine/keepoff).
The spot used to be the furthest in a straight line, and the walk took the shortest way, which
ran past the boss.

The ground is a real open stretch of central plains (1041), as in test_walk_obstacles, with a wall
drawn across it."""

from __future__ import annotations

import contextlib
import math
from typing import Any

import pytest
from conftest import Clock, as_bot, stand_in

from test_walk_obstacles import cells_walked
from test_walking import MapBot
from unclefarmer import atlas
from unclefarmer.atlaslib import MapModel
from unclefarmer.engine import bosses, keepoff

MID = 1041
X0, Y0 = 68, 20                     # the open patch test_walk_obstacles checks: 24 x 16
WALL_X = X0 + 12
GAP_A, GAP_B = (WALL_X, Y0 + 3), (WALL_X, Y0 + 12)
ME = 1007


def walled(monkeypatch: pytest.MonkeyPatch, *gaps: tuple[int, int]) -> MapModel:
    real = atlas.model(MID)
    assert real.walk[Y0:Y0 + 16, X0:X0 + 24].all(), "the open patch moved: pick another"
    m = real.without({(WALL_X, y) for y in range(0, real.h + 2)} - set(gaps))
    monkeypatch.setattr(atlas, "model", stand_in(atlas.model, lambda mid: m))
    monkeypatch.setattr(atlas, "label", stand_in(atlas.label, lambda mid: "map %s" % mid))
    return m


def open_ground(monkeypatch: pytest.MonkeyPatch) -> MapModel:
    """The map with no wall in it at all."""
    real = atlas.model(MID)
    m = real.without(set())
    m.walk[1:real.h + 1, 1:real.w + 1] = True
    m = m.without(set())                                          # (its walkable cells read anew)
    m._components()                  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(atlas, "model", stand_in(atlas.model, lambda mid: m))
    monkeypatch.setattr(atlas, "label", stand_in(atlas.label, lambda mid: "map %s" % mid))
    return m


def boss(x: float, y: float, name: str = "Death Worm", i: int = -1) -> dict[str, Any]:
    return {"id": i, "kind": "monster", "side": -2, "name": name, "x": x, "y": y, "hp": 900000, "maxhp": 900000}


class Runner(MapBot):
    """MapBot on the real ground, with a boss in sight and refuges drawn in the order given."""

    def __init__(self, m: Any, me: tuple[int, int], entities: list[dict[str, Any]],
                 cells: tuple[tuple[int, int], ...] = ()) -> None:
        super().__init__(m, pos=me, map_id=MID)
        self.p["boss_distance"] = 40
        self.entities = entities
        self.cells = list(cells)

    def snap(self) -> dict[str, Any]:
        return {"map": {"id": MID}, "self": {"id": ME, "x": float(self.pos[0]), "y": float(self.pos[1]), "name": "Hero"},
                "entities": self.entities}

    def random_cell(self, map_id: int, area: Any, me: dict[str, Any], radius: int = 40,
                    **_kw: Any) -> tuple[int, int] | None:
        return self.cells.pop(0) if self.cells else None

    def timed(self, phase: str) -> contextlib.nullcontext[None]:
        return contextlib.nullcontext()


def nearest(walk: set[tuple[int, int]], at: dict[str, Any]) -> float:
    return min(math.hypot(x - at["x"], y - at["y"]) for x, y in walk)


def way(b: Runner, m: MapModel, goal: tuple[int, int]) -> list[tuple[int, int]]:
    with keepoff.around(b, bosses._way_round(as_bot(b))):
        hops = b._walk_plan_off(m, MID, b.pos, goal, True, False, replan=False)
    assert hops is not None
    assert b.__dict__.get("walk_keep_off") is None                # only for that walk
    return hops


def refuge(b: Runner) -> tuple[int, int] | None:
    snap = b.snap()
    return bosses._furthest(as_bot(b), MID, None, snap["self"], bosses.in_sight(snap), 40)


def test_the_circles_never_take_the_ground_we_stand_on(monkeypatch: pytest.MonkeyPatch) -> None:
    m = walled(monkeypatch, GAP_A, GAP_B)
    here = (X0 + 2, Y0 + 3)
    at = (float(here[0] + 6), float(here[1]), 40.0)
    assert keepoff.radii(here, [at], math.inf) == [5.0]       # one step short of the boss
    assert keepoff.radii(here, [at], keepoff.NEAR) == [5.0]
    on_us = (float(here[0]), float(here[1]), 40.0)
    assert keepoff.radii(here, [on_us], math.inf) == [0.5]    # a boss on top of us: its cell only
    rings = list(keepoff.rings(m, here, [at]))                # (the far side as wide as each level)
    assert len(rings) == 3
    for ring in rings:
        assert ring.ok(*here) and not ring.ok(here[0] + 1, here[1]) and ring.ok(here[0], here[1] + 1)
    behind = (here[0] + 12, here[1])                          # 6 past the boss: walled at every level
    assert not any(r.ok(*behind) for r in rings)
    behind = (here[0] + 6, here[1] + 10)                      # square to us, 10 off it: far side too
    assert [r.ok(*behind) for r in rings] == [False, False, True]
    assert keepoff.near_side((here[0] + 5, here[1] + 10), at, here)
    [top] = list(keepoff.rings(m, here, [on_us]))             # on top of us: no far side, one map
    assert top.ok(*here) and top.ok(here[0] + 1, here[1])
    assert list(keepoff.rings(m, here, [])) == []
    far = (float(here[0] + 30), float(here[1]), 40.0)
    assert len(list(keepoff.rings(m, here, [far]))) == 3      # never closer, then NEAR, then CLOSE


def test_the_kept_steps_cap_the_circle() -> None:
    assert keepoff.radii((10, 10), [(60.0, 10.0, 5.0)], math.inf) == [5.0]


def test_the_walk_goes_round_the_boss_not_past_it(monkeypatch: pytest.MonkeyPatch) -> None:
    m = walled(monkeypatch, GAP_A, GAP_B)
    b = Runner(m, (X0 + 2, Y0 + 3), [boss(X0 + 8, Y0 + 3)])      # 6 steps ahead, on the straight way
    goal = (X0 + 22, Y0 + 3)                                     # through the first gap, as the crow flies
    straight = cells_walked(m, b.pos, b._walk_hops(m, m, MID, b.pos, goal, True) or [])
    assert (X0 + 8, Y0 + 3) in straight                          # what the walk used to do
    walked = cells_walked(m, b.pos, way(b, m, goal))
    assert walked and goal in walked
    assert nearest(walked, b.entities[0]) > 4.9                  # never closer than we were, less a step


def test_the_boss_where_it_stands_when_the_walk_is_planned(monkeypatch: pytest.MonkeyPatch) -> None:
    m = walled(monkeypatch, GAP_A, GAP_B)
    b = Runner(m, (X0 + 2, Y0 + 3), [boss(X0, Y0 + 3)])          # behind us
    goal = (X0 + 22, Y0 + 3)
    assert way(b, m, goal) == [goal]                             # every step takes us further off
    b.entities[0]["x"] = float(X0 + 7)                           # it has moved onto the way since
    assert way(b, m, goal) != [goal]


def test_no_way_round_takes_the_way_there_is(monkeypatch: pytest.MonkeyPatch) -> None:
    m = walled(monkeypatch, GAP_A)                               # one gap only
    b = Runner(m, (X0 + 6, Y0 + 3), [boss(*GAP_A)])              # ...and the boss in it
    goal = (X0 + 20, Y0 + 3)
    assert GAP_A in cells_walked(m, b.pos, way(b, m, goal))


def test_someone_in_the_only_way_round_does_not_stop_the_walk(monkeypatch: pytest.MonkeyPatch) -> None:
    m = walled(monkeypatch, GAP_A, GAP_B)
    guard = {"id": -5, "kind": "npc", "name": "Guard", "x": float(GAP_B[0]), "y": float(GAP_B[1]),
             "maxhp": 20000000, "hp": 20000000}
    b = Runner(m, (X0 + 6, Y0 + 3), [boss(*GAP_A), guard])
    goal = (X0 + 20, Y0 + 3)
    walked = cells_walked(m, b.pos, way(b, m, goal))             # the NPC met shuts the ring's way
    assert goal in walked


def test_a_spot_past_the_boss_loses_to_one_on_our_side(monkeypatch: pytest.MonkeyPatch) -> None:
    m = walled(monkeypatch, GAP_A)
    beyond, ours = (X0 + 24, Y0 + 3), (X0 + 1, Y0 + 3)
    b = Runner(m, (X0 + 4, Y0 + 3), [boss(*GAP_A)], (beyond, ours))
    assert math.dist(beyond, GAP_A) > math.dist(ours, GAP_A)     # further, in a straight line
    assert refuge(b) == ours


def test_a_spot_past_the_boss_is_taken_when_there_is_no_other(monkeypatch: pytest.MonkeyPatch) -> None:
    m = walled(monkeypatch, GAP_A)
    beyond = (X0 + 24, Y0 + 3)
    b = Runner(m, (X0 + 4, Y0 + 3), [boss(*GAP_A)], (beyond,))
    assert refuge(b) == beyond
    b.cells = [(X0 + 6, Y0 + 3)]                                 # nearer the boss than we stand
    assert refuge(b) is None


def test_a_way_round_that_barely_gains_is_not_worth_it(monkeypatch: pytest.MonkeyPatch) -> None:
    m = walled(monkeypatch, GAP_A)
    beyond, little = (X0 + 24, Y0 + 3), (X0 + 3, Y0 + 3)         # one step further only
    b = Runner(m, (X0 + 4, Y0 + 3), [boss(*GAP_A)], (beyond, little))
    assert refuge(b) == beyond


@pytest.mark.parametrize("d", [3, 8])
def test_the_spot_taken_is_on_our_side_of_the_boss_not_past_it(d: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """A boss close by: its circle is small, and the spot furthest in a straight line is often past it, the
    walk there going round it at the few steps we stood from it."""
    m = open_ground(monkeypatch)
    at = (X0 + 12, Y0 + 20)
    past, ours = (at[0] - 45, at[1]), (at[0] + 39, at[1])
    b = Runner(m, (at[0] + d, at[1]), [boss(*at)], (past, ours))
    assert math.dist(past, at) > math.dist(ours, at)
    assert refuge(b) == ours
    walked = cells_walked(m, b.pos, way(b, m, ours))
    assert nearest(walked, b.entities[0]) > d - 1.1
    walked = cells_walked(m, b.pos, way(b, m, past))            # walked past it all the same: well wide
    behind = [c for c in walked if c[0] < at[0]]
    assert behind and min(math.dist(c, at) for c in behind) > keepoff.NEAR - 1


def test_the_walk_away_from_a_boss_is_planned_round_it(monkeypatch: pytest.MonkeyPatch) -> None:
    m = walled(monkeypatch, GAP_A, GAP_B)
    b = Runner(m, (X0 + 2, Y0 + 3), [boss(X0 + 8, Y0 + 3)], ((X0 + 22, Y0 + 3),))
    b.clock = Clock()
    planned: list[list[tuple[int, int]]] = []

    def walk_to(cell: tuple[float, float], map_change: bool = False, near: Any = None) -> str:
        goal = (int(cell[0]), int(cell[1]))
        planned.append(b._walk_plan_off(m, MID, b.pos, goal, True, False, replan=False) or [])
        return "arrived"
    b.walk_to = walk_to      # type: ignore[method-assign]
    assert bosses.keep_away(as_bot(b), b.snap(), MID, None)
    assert nearest(cells_walked(m, b.pos, planned[0]), b.entities[0]) > 4.9
    assert b.__dict__.get("walk_keep_off") is None
