# pyright: reportPrivateUsage=false
"""The one-way walls of the game's map layer 2 (data/one_way_walls.json): abandoned factory's conveyor
belts and turkey cave's passages are walked by them, every other map as before.

The rule, from the game's collision: a wall's number names its closed sides (1 west, 2 north, 4 east,
8 south), and no step goes into it across one of them."""

from __future__ import annotations

import os
import random
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, cast

import numpy as np
import pytest

import simgame
from conftest import returning
from unclefarmer import atlas, atlaslib, paths, settings, travel
from unclefarmer.atlaslib import MapModel, cell_on, crosses_wall
from unclefarmer.engine import combat, keepoff
from unclefarmer.engine.bot import Bot
from unclefarmer.engine.botparts.dialogs import in_npc_talking_range
from unclefarmer.engine.botparts.fighting import FightingMixin
from unclefarmer.engine.botparts.walking import WalkingMixin
from unclefarmer.link import AgentLink

FACTORY, TURKEY = 5202, 5302
ENTRANCE = (78, 40)          # the factory's north entrance
STEPS = ((1, 0), (-1, 0), (0, 1), (0, -1))
Cell = tuple[int, int]


def _sides(mid: int) -> dict[Cell, int]:
    """The listed walls of a map, cell by cell."""
    walls, _shut = atlaslib.one_way_walls()[mid]
    return {(x, y): side for x1, y1, x2, y2, side in walls
            for x in range(x1, x2 + 1) for y in range(y1, y2 + 1)}


def _refused(sides: dict[Cell, int], a: Cell, b: Cell) -> bool:
    """The game's rule for a step from a into b (the ground aside)."""
    closed, dx, dy = sides.get(b, 0), b[0] - a[0], b[1] - a[1]
    return bool((closed & 1 and dx > 0) or (closed & 2 and dy > 0) or (closed & 4 and dx < 0)
                or (closed & 8 and dy < 0))


def _walkable(m: MapModel) -> set[Cell]:
    ys, xs = np.nonzero(m.walk)
    return {(int(x), int(y)) for x, y in zip(xs, ys)}


def _steps(m: MapModel) -> set[tuple[Cell, Cell]]:
    """Every step between walkable neighbours the model allows."""
    walk = _walkable(m)
    return {(a, (a[0] + dx, a[1] + dy)) for a in walk for dx, dy in STEPS
            if (a[0] + dx, a[1] + dy) in walk and not m.gate_blocks(a, (a[0] + dx, a[1] + dy))}


def _listing(ctx: pytest.MonkeyPatch, maps: dict[int, atlaslib.Walls]) -> None:
    """The walls' data as if the file listed these maps."""
    ctx.setattr(atlaslib, "_one_way", (paths.DATA, maps))


def _unlisted(monkeypatch: pytest.MonkeyPatch, mid: int) -> MapModel:
    """The map's model as it was without the walls' data."""
    with monkeypatch.context() as ctx:
        _listing(ctx, {})
        return MapModel(mid, layer_aware=atlas.maps().get(mid, {}).get("reading") == "layer")


# ------------------------------------------------------------------ the shipped walls

def test_the_listed_maps_are_the_factory_and_turkey_cave() -> None:
    assert sorted(atlaslib.one_way_walls()) == [FACTORY, TURKEY]
    assert atlas.model(FACTORY).one_way and atlas.model(TURKEY).one_way     # (the map table still holds them)


@pytest.mark.parametrize("mid,walls", [(FACTORY, 540), (TURKEY, 65)])
def test_every_step_of_a_listed_map_follows_the_game_s_rule(mid: int, walls: int) -> None:
    """Every walkable cell, every direction: forbidden exactly when it enters a wall across a closed side."""
    m, sides = atlas.model(mid), _sides(mid)
    walk = _walkable(m)
    assert len(sides) == walls and set(sides) <= walk
    refusals: set[tuple[int, int]] = set()
    for a in walk:
        for dx, dy in STEPS:
            b = (a[0] + dx, a[1] + dy)
            if b in walk:
                refused = _refused(sides, a, b)
                assert m.gate_blocks(a, b) == refused, (a, b, sides.get(b))
                if refused:
                    refusals.add((dx, dy))
    # the factory has walls closed on each of the four sides; turkey cave none closed on the north
    assert refusals == set(STEPS) - ({(0, 1)} if mid == TURKEY else set())


def test_every_floor_cell_of_the_factory_is_reached_and_left() -> None:
    m = atlas.model(FACTORY)
    walk = _walkable(m)
    assert len(walk) == 13614                      # the game's own floor cells, walls laid on floor included
    flat = {y * m.W + x for x, y in walk}
    assert set(np.flatnonzero(m.steps_arr(ENTRANCE) >= 0).tolist()) == flat          # reached ...
    assert m.two_way(*ENTRANCE) == flat                                              # ... and left again


@pytest.mark.parametrize("blocked", [(125, 61), (125, 120), (135, 143)])
def test_a_door_laid_on_solid_ground_stays_a_wall(blocked: Cell) -> None:
    assert not atlas.model(FACTORY).ok(*blocked)


def test_the_factory_s_walls_are_no_barriers_and_nothing_opens_them() -> None:
    m = atlas.model(FACTORY)
    assert not m.barrier.any() and m.barriers_open() is None


@pytest.mark.parametrize("a,b", [((42, 19), (29, 31)), ((42, 19), (31, 38)), ((31, 31), (29, 31)),
                                 ((42, 16), (29, 31)), ((29, 31), (42, 16)), (ENTRANCE, (25, 10))])
def test_routes_of_the_factory_never_take_a_step_the_game_refuses(a: Cell, b: Cell) -> None:
    m, sides = atlas.model(FACTORY), _sides(FACTORY)
    path = m.route(a, b)
    assert path is not None and path[0] == a and path[-1] == b
    assert not [s for s in zip(path, path[1:]) if _refused(sides, *s)]
    walked: list[tuple[Cell, Cell]] = []
    at = a
    for hop in m.diag_hops(path):                   # the two-key walk: both ways round every corner
        walked += m.diag_steps(at, hop)
        at = hop
    assert not [s for s in walked if _refused(sides, *s)]


def test_the_passages_seen_in_game() -> None:
    m = atlas.model(FACTORY)
    assert not m.gate_blocks((31, 31), (30, 31))                          # 30,31 westward: open
    assert not m.gate_blocks((33, 31), (33, 30)) and m.gate_blocks((33, 29), (33, 30))   # 33,30: northward only
    assert not m.gate_blocks((39, 29), (39, 30)) and m.gate_blocks((39, 31), (39, 30))   # 39,30: southward only
    assert m.gate_blocks((42, 19), (42, 20))                              # where four walks in a row stuck


def test_turkey_cave_walks_as_it_did(monkeypatch: pytest.MonkeyPatch) -> None:
    """Its walls give exactly the steps the door rule measured in game gave: nothing changes there."""
    before, now = _unlisted(monkeypatch, TURKEY), atlas.model(TURKEY)
    assert not before.one_way and before.gate.any()
    assert np.array_equal(before.walk, now.walk) and _steps(before) == _steps(now)


def test_turkey_cave_is_shot_and_talked_through_as_it_was(monkeypatch: pytest.MonkeyPatch) -> None:
    """Its walls were read open: a shot or a word still goes over them, as before the walls' data."""
    before, now = _unlisted(monkeypatch, TURKEY), atlas.model(TURKEY)
    lines = [(a, b) for x, y in _sides(TURKEY) for a, b in (((x - 1, y), (x + 2, y)), ((x, y - 1), (x, y + 2)),
                                                             ((x + 1, y), (x - 2, y)), ((x, y + 1), (x, y - 2)))]
    seen: list[list[tuple[bool, bool]]] = []
    for m in (before, now):
        monkeypatch.setattr(atlas, "model", returning(m))
        seen.append([(FightingMixin.clear_shot(cast(Any, object()), {"x": a[0], "y": a[1]}, {"x": b[0], "y": b[1]},
                                               TURKEY),
                      in_npc_talking_range({"x": a[0], "y": a[1]}, {"x": b[0], "y": b[1]}, m))
                     for a, b in lines if m.ok(*a)])
    assert seen[0] == seen[1] and any(shot and word for shot, word in seen[0])


def test_the_factory_s_walls_stay_in_the_way_of_a_shot() -> None:
    """The map table held them solid: nothing is seen or said through them now either."""
    walls = atlas.model(FACTORY).walls
    assert walls is not None and int(walls.sum()) == len(_sides(FACTORY))


# ------------------------------------------------------------------ every other map as before

@pytest.mark.parametrize("mid", [1021, 1041, 1102, 5121, 5221, 5281, 5303])
def test_a_map_not_listed_is_read_as_before(monkeypatch: pytest.MonkeyPatch, mid: int) -> None:
    """Corpse cave (5221) has such walls too and is not listed: it stays as it was."""
    now, before = atlas.model(mid), _unlisted(monkeypatch, mid)
    assert not now.one_way and now.walls is None
    for name in ("t", "walk", "solid", "gate", "barrier", "directional", "oneway", "portal", "clear"):
        assert np.array_equal(getattr(now, name), getattr(before, name)), name
    assert cell_on(now, 38.6, 30.7) == (38, 30)


def test_walls_the_map_table_no_longer_holds_are_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    """A game update that moved a wall: the whole map is read as before, not walked half by each."""
    walls, shut = atlaslib.one_way_walls()[FACTORY]
    without = _unlisted(monkeypatch, FACTORY)
    for wrong in ([*walls, [50, 50, 50, 50, 1]], [[*walls[0][:4], walls[0][4] ^ 1], *walls[1:]],
                  [*walls, [1, 1, 999, 1, 4]]):
        with monkeypatch.context() as ctx:
            _listing(ctx, {FACTORY: (wrong, shut)})
            got = MapModel(FACTORY)
        assert not got.one_way and np.array_equal(got.gate, without.gate) and np.array_equal(got.walk, without.walk)


@pytest.mark.parametrize("content", ['{"maps": []}', '{"maps": {"7": {}}}', '{"maps": {"x": {"walls": [], "blocked": []}}}',
                                     '{"maps": {"7": {"walls": [[1]], "blocked": []}}}', '{"maps": {"7": 3}}'])
def test_a_wrong_shape_in_the_file_lists_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                 content: str) -> None:
    (tmp_path / "one_way_walls.json").write_text(content, encoding="utf-8")
    monkeypatch.setattr(paths, "DATA", str(tmp_path))
    monkeypatch.setattr(atlaslib, "_one_way", None)
    assert atlaslib.one_way_walls() == {}


# ------------------------------------------------------------------ small invented maps

HEADER = "map_id,map_name,type_id,type_en,type_zh,blocks,x1,y1,x2,y2,label,z\n"
ROOM = "9001,Tiny,105,land,x,no,1,1,9,9,room,0.0\n"
CORRIDOR = "9001,Tiny,200,rock,x,yes,1,1,9,9,rock,0.0\n9001,Tiny,105,land,x,no,1,5,9,5,way,0.0\n"


def _tiny(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ground: str, side: int) -> MapModel:
    """A map of our own with one wall at 5,5, closed on these sides."""
    body = ground + "9001,Tiny,221,wall,x,yes,5,5,5,5,wall,%d.0\n" % side
    (tmp_path / "map_geometry.csv").write_bytes((HEADER + body).encode("utf-8"))
    monkeypatch.setattr(atlaslib, "GEOMETRY", tmp_path / "map_geometry.csv")
    for attr in ("_index", "_names", "header"):         # (put back as they were when the test ends)
        monkeypatch.setattr(atlaslib._Geometry, attr, getattr(atlaslib._Geometry, attr))
    monkeypatch.setattr(atlaslib._Geometry, "_index", None)
    atlaslib.rows_for.cache_clear()
    _listing(monkeypatch, {9001: ([[5, 5, 5, 5, side]], [])})
    return MapModel(9001)


@pytest.fixture(autouse=True)
def _forget_tiny_maps() -> Iterator[None]:
    yield
    atlaslib.rows_for.cache_clear()


@pytest.mark.parametrize("side,neighbour", [(1, (4, 5)), (2, (5, 4)), (4, (6, 5)), (8, (5, 6))])
def test_each_closed_side(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, side: int, neighbour: Cell) -> None:
    """West, north, east, south: no step in from that side, every other way in, every way out."""
    m = _tiny(tmp_path, monkeypatch, ROOM, side)
    assert m.one_way and m.ok(5, 5)
    for n in ((4, 5), (6, 5), (5, 4), (5, 6)):
        assert m.gate_blocks(n, (5, 5)) == (n == neighbour), n
        assert not m.gate_blocks((5, 5), n)                      # out the same side: never refused
    path = m.route(neighbour, (5, 5))
    assert path is not None and len(path) > 2                    # round to another side


@pytest.mark.parametrize("side", [3, 6, 12, 9, 15])
def test_several_closed_sides(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, side: int) -> None:
    m = _tiny(tmp_path, monkeypatch, ROOM, side)
    for bit, n in ((1, (4, 5)), (2, (5, 4)), (4, (6, 5)), (8, (5, 6))):
        assert m.gate_blocks(n, (5, 5)) == bool(side & bit), n
    assert (m.route((1, 1), (5, 5)) is None) == (side == 15)


def test_no_last_resort_goes_through_a_wall(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = _tiny(tmp_path, monkeypatch, CORRIDOR, 1)                # no step eastward into 5,5
    assert m.route((2, 5), (8, 5)) is None and m.route((2, 5), (8, 5), gates_fallback=False) is None
    with m.no_gates():
        assert m.gate_blocks((4, 5), (5, 5)) and m.gated_route((2, 5), (8, 5)) is None
    assert m.route((8, 5), (2, 5)) == [(x, 5) for x in range(8, 1, -1)]
    assert m.without({(1, 5)}).route((2, 5), (8, 5)) is None     # a walk round someone: the same walls


def test_a_jump_keeps_to_the_way_the_walls_allow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = _tiny(tmp_path, monkeypatch, CORRIDOR, 1)
    east = combat.jump_landing(m, {"x": 2.0, "y": 5.0}, {"x": 1.0, "y": 5.0}, 5.0)    # into the closed side
    west = combat.jump_landing(m, {"x": 8.0, "y": 5.0}, {"x": 9.0, "y": 5.0}, 5.0)    # the open one
    assert east is None and west == (3.0, 5.0)


def test_a_shot_or_a_word_does_not_cross_a_wall(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """As before, when the model held it solid; from the opening we stand in, it goes."""
    plains = atlas.model(1041)
    m = _tiny(tmp_path, monkeypatch, ROOM, 1)
    assert crosses_wall(m, [(4, 5), (5, 5), (6, 5)]) and not crosses_wall(m, [(5, 5), (6, 5)])
    assert not in_npc_talking_range({"x": 4.0, "y": 5.0}, {"x": 7.0, "y": 5.0}, m)
    assert in_npc_talking_range({"x": 5.0, "y": 5.0}, {"x": 7.0, "y": 5.0}, m)
    assert not crosses_wall(plains, [(1, 1), (2, 1)])


def test_the_position_is_rounded_as_the_game_does_there() -> None:
    factory, plains = atlas.model(FACTORY), atlas.model(1041)
    assert cell_on(factory, 30.0, 38.6) == (30, 39) and cell_on(plains, 30.0, 38.6) == (30, 38)
    assert WalkingMixin._walk_goal(factory, FACTORY, (31.0, 38.6), False) == (31, 39)
    assert WalkingMixin._walk_goal(plains, 1041, (100.7, 100.7), False) == (100, 100)
    assert keepoff.here_cell(factory, {"x": 30.6, "y": 39.0}) == (31, 39)
    assert travel._steps_from(FACTORY, (29.0, 38.6), [(31, 39)]) == travel._steps_from(FACTORY, (29, 39), [(31, 39)])


def test_the_way_round_a_boss_keeps_to_the_walls() -> None:
    m, sides = atlas.model(FACTORY), _sides(FACTORY)
    here, boss = (42, 19), (29.0, 31.0, 20.0)
    rings = list(keepoff.rings(m, here, [boss]))
    assert rings
    for ring in rings:
        assert ring.one_way and ring.gate is m.gate
        field = ring.steps_arr(here)
        far = int(np.argmax(field))
        goal = (far % ring.W, far // ring.W)                 # the furthest cell this way round reaches
        path = ring.route(here, goal)
        assert field[far] > 20 and path is not None
        assert not [s for s in zip(path, path[1:]) if _refused(sides, *s)]


# ------------------------------------------------------------------ the walk, against the game's rule

def _game(sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch,
          at: tuple[float, float], sides: dict[Cell, int], floor: MapModel
          ) -> tuple[Bot, Any, list[tuple[Cell, Cell]]]:
    """A real bot on a pretend game that walks the game's floor (floor) and refuses a step into a wall
    as the game does, by its own rule (sides) - whatever the bot reads the map as."""
    random.seed(2)
    game = sim_env(map_id=FACTORY, monsters=0, seed=2)
    world = game.world
    world.model = floor
    world.x, world.y = at
    refused: list[tuple[Cell, Cell]] = []
    move = world._walk

    def walk(dt: float) -> None:
        x, y = world.x, world.y
        move(dt)
        a, b = (simgame.tile(x), simgame.tile(y)), (simgame.tile(world.x), simgame.tile(world.y))
        if a == b or not _refused(sides, a, b):
            return
        if a[0] != b[0] and a[1] != b[1] and not _refused(sides, a, (b[0], a[1])):
            world.y = y                                   # a blocked diagonal slides along one axis
        elif a[0] != b[0] and a[1] != b[1] and not _refused(sides, a, (a[0], b[1])):
            world.x = x
        else:
            refused.append((a, b))
            world.x, world.y = x, y
    monkeypatch.setattr(world, "_walk", walk)
    bot = Bot(AgentLink(pid=os.getpid(), run_dir=paths.AGENT_RUN), dict(settings.PROFILE_DEFAULTS),
              lambda line, speak=False: None, threading.Event(), clock=game.clock)
    bot.agent_version, bot.agent_act = 99, True
    return bot, world, refused


@pytest.mark.parametrize("start,goal", [((42.0, 19.0), (29, 31)), ((29.0, 31.0), (42, 16)),
                                        ((29.0, 38.6), (31, 39)), ((78.0, 40.0), (25, 10)),
                                        ((25.0, 10.0), (140, 140))])
def test_a_walk_of_the_factory_gets_there(sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch,
                                          start: tuple[float, float], goal: Cell) -> None:
    bot, world, refused = _game(sim_env, monkeypatch, start, _sides(FACTORY), atlas.model(FACTORY))
    assert bot.walk_to(goal) == "arrived"
    assert abs(world.x - goal[0]) <= 1.0 and abs(world.y - goal[1]) <= 1.0, (world.x, world.y)
    assert refused == [], refused[:5]


def test_that_walk_failed_without_the_walls(sim_env: Callable[..., simgame.SimGame],
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """The same game, the map read as before: the walk sticks against the closed side."""
    sides, floor = _sides(FACTORY), atlas.model(FACTORY)
    _listing(monkeypatch, {})
    monkeypatch.setattr(atlas, "_models", {})
    bot, _world, refused = _game(sim_env, monkeypatch, (42.0, 19.0), sides, floor)
    assert bot.walk_to((29, 31)) == "stuck" and refused
