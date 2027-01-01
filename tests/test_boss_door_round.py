"""The map left because of a boss (bosses.leave_for_a_while): the walk to the door goes round the
boss, as the walk-off on the map does, not past it.

The bot is test_boss_range's, on its open field, its walks planned for real."""

from __future__ import annotations

import contextlib
import math
from collections.abc import Callable, Generator
from typing import Any

import pytest
from conftest import as_bot, returning
from test_boss_range import MID, SIZE, Clock, Hunter, boss, field
from test_walk_obstacles import cells_walked

from unclefarmer import atlas
from unclefarmer.clock import CLOCK
from unclefarmer.engine import bosses, poisonmap

DOOR = (10, 50)
OTHER = 1042
KEEP = 12.0


class Leaver(Hunter):
    """It fights nothing on the way: the door walk, then the other map."""

    def __init__(self, entities: list[dict[str, Any]], me: tuple[float, float] = (45.0, 50.0), **prof: Any) -> None:
        super().__init__(entities, me, **dict({"boss_distance": int(KEEP), "boss_away_farm": False,
                                               "boss_fight_keep": False, "smart_skills": False}, **prof))
        self.where = MID
        self.on_map: list[bool] = []        # whether each walk was planned round the boss
        self.travelled: list[int] = []

    def map_id(self) -> int:
        return self.where

    def snap(self) -> dict[str, Any]:
        s = super().snap()
        s["map"] = {"id": self.where}
        return s

    def travel(self, dst: int | str, cell: tuple[float, float] | None = None) -> None:
        self.on_map.append(self.__dict__.get("walk_keep_off") is not None)
        self.travelled.append(int(dst))
        self.where = int(dst)

    @contextlib.contextmanager
    def timed(self, phase: str) -> Generator[None]:
        yield

    def set_modes(self) -> None:
        pass

    def walk_to(self, cell: tuple[float, float], map_change: bool = False,
                near: Callable[[dict[str, Any]], bool] | None = None) -> str:
        self.on_map.append(self.__dict__.get("walk_keep_off") is not None)
        return super().walk_to(cell, map_change, near)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock()
    monkeypatch.setattr(CLOCK, "time", c.time)
    return c


@pytest.fixture(autouse=True)
def door(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bosses, "way_out", returning({"stand": DOOR, "dest": OTHER}))
    monkeypatch.setattr(bosses, "_stand_by", returning(None))
    monkeypatch.setattr(bosses, "_wait_for", returning(60.0))
    monkeypatch.setattr(poisonmap, "away_round", returning(None))


def nearest(cells: set[tuple[int, int]], at: tuple[float, float]) -> float:
    return min(math.hypot(x - at[0], y - at[1]) for x, y in cells)


def test_the_walk_to_the_door_goes_round_the_boss(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    m = field(monkeypatch)
    worm = boss(30, 50)                               # right on the straight way to the door
    b = Leaver([worm])
    assert bosses.leave_for_a_while(as_bot(b), MID, worm, KEEP)
    here, hops = b.plans[0]
    assert nearest(cells_walked(m, here, hops), (30, 50)) >= KEEP - 1
    assert b.walked[0] == DOOR
    assert b.on_map[:2] == [True, True]                # the walk, and the planned way after it
    assert b.__dict__.get("walk_keep_off") is None     # ... and nothing after


def test_out_of_sight_it_is_still_gone_round(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    """The patrol it boxed in: the boss gone from sight is kept round where it was seen."""
    m = field(monkeypatch)
    seen = {"name": "Death Worm", "x": 30.0, "y": 50.0}
    b = Leaver([])
    assert bosses.leave_for_a_while(as_bot(b), MID, seen, KEEP)
    here, hops = b.plans[0]
    assert nearest(cells_walked(m, here, hops), (30, 50)) >= KEEP - 1


def test_with_no_way_round_the_door_is_still_reached(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    corridor = {(x, y) for x in range(1, SIZE + 1) for y in range(1, SIZE + 1) if not 48 <= y <= 52}
    field(monkeypatch, walls=corridor)
    worm = boss(30, 50)
    b = Leaver([worm])
    assert bosses.leave_for_a_while(as_bot(b), MID, worm, KEEP)
    assert b.walked[0] == DOOR and b.plans[0][1]
    assert atlas.model(MID).ok(*DOOR)
