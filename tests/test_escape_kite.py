# pyright: reportPrivateUsage=false
"""Escape as a kite (Phase 1b item 6, the Hunter's part): a monster on top that has struck lately,
HP under 90%: jump the 12 tiles away. The game jumps us straight away from the selected TARGET,
whatever way we face (seen in game 2026-12-09, a slant included): so only when the line away from
the target is walkable, no monster on top stands on that side, and the target stays within reach."""
from __future__ import annotations

import math
from typing import Any

import pytest
from conftest import ME, Clock, as_kind, fight, hunt_of, stand_in
from test_walking import Map

from unclefarmer import atlas
from unclefarmer.atlaslib import MapModel
from unclefarmer.engine import combat, hunter


def swing(t: float, caster: int) -> dict[str, Any]:
    return {"t": int(t * 1000), "caster": caster, "skill": "Bite", "hits": [[ME, 3, 500]], "targets": [[ME, 90000]]}


@pytest.fixture
def grid(monkeypatch: pytest.MonkeyPatch) -> Map:
    m = Map(W=120)

    def model(mid: int | str) -> MapModel:
        return as_kind(MapModel, m)
    monkeypatch.setattr(atlas, "model", stand_in(atlas.model, model))
    return m


def kite(monkeypatch: pytest.MonkeyPatch, clock: Clock, *, compass: int | None = 4, hp: int = 70000,
         wolf_x: float = 51.0, wolf_y: float = 50.0, swung: bool = True, target_x: float = 54.0,
         target_y: float = 50.0) -> str | None:
    _g, b, sb = fight(clock, ["Arcane Shot", "Escape"], [], 0.1)
    monkeypatch.setattr(b, "reach", lambda: 20.0, raising=False)
    monkeypatch.setattr(b, "map_id", lambda: 1, raising=False)
    sb.swings.clear()
    now = clock.now + 30
    me: dict[str, Any] = {"id": ME, "x": 50.0, "y": 50.0, "hp": hp, "maxhp": 100000}
    if compass is not None:
        me["compass"] = compass
    wolf = {"id": -5, "x": wolf_x, "y": wolf_y, "hp": 9000, "maxhp": 9000, "name": "Wolf", "kind": "monster", "side": 1}
    target = {"id": -6, "x": target_x, "y": target_y, "hp": 9000, "maxhp": 9000, "name": "Wolf", "kind": "monster",
              "side": 1}
    snap = {"self": me, "entities": [me, wolf, target]}
    if swung:
        sb._note_swing(swing(now - 0.5, -5), ME)
    up = sb.page()
    got = hunt_of(sb).kite(combat._PickView(sb, snap, target, sb._usable(up, False, now)[0], up, now))
    return got["name"] if got else None


def test_a_monster_on_top_that_strikes_is_jumped_away_from(grid: Map, clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    assert kite(monkeypatch, clock) == "Escape"                    # the target east: the jump goes west


def test_the_facing_no_longer_matters(grid: Map, clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    # The old rule read the facing (agent 77) and jumped "away from where we face": the game jumps away
    # from the target, so any facing, or none from an older agent, gives the same answer.
    for compass in (None, 1, 2, 4, 8):
        assert kite(monkeypatch, clock, compass=compass) == "Escape"


def test_no_kite_at_full_hp_or_without_a_swing(grid: Map, clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    assert kite(monkeypatch, clock, hp=95000) is None
    assert kite(monkeypatch, clock, swung=False) is None


def test_no_kite_into_a_wall_or_out_of_reach(grid: Map, clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    grid.walk[50, 44] = False                          # a wall 6 tiles to the west, on the jump's line
    assert kite(monkeypatch, clock) is None
    grid.walk[50, 44] = True
    assert kite(monkeypatch, clock, target_x=60.0) is None          # 22 from the landing: past our 20


def test_no_kite_toward_a_monster_on_top_on_the_landing_side(grid: Map, clock: Clock,
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    assert kite(monkeypatch, clock, wolf_x=48.5) is None            # the wolf west of us: we would land past it


def test_no_kite_with_the_target_on_our_very_spot(grid: Map, clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    assert kite(monkeypatch, clock, target_x=50.0, wolf_x=51.0) is None   # no way to tell where the jump goes


def test_a_slanted_jump_checks_its_own_line(grid: Map, clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    # the target south-east: the jump goes north-west on a slant, and only that line's cells count
    assert kite(monkeypatch, clock, target_x=54.0, target_y=54.0, wolf_x=51.0, wolf_y=51.0) == "Escape"
    grid.walk[50, 38] = False          # a wall due west: not on the slanted line
    assert kite(monkeypatch, clock, target_x=54.0, target_y=54.0, wolf_x=51.0, wolf_y=51.0) == "Escape"
    grid.walk[46, 46] = False          # on the line north-west
    assert kite(monkeypatch, clock, target_x=54.0, target_y=54.0, wolf_x=51.0, wolf_y=51.0) is None


def test_jump_landing_goes_straight_away_from_the_target(grid: Map) -> None:
    m = atlas.model(1)
    me = {"x": 50.0, "y": 50.0}
    land = hunter.jump_landing(m, me, {"x": 50.0, "y": 48.6})      # seen in game: the target north, we went 12 south
    assert land is not None and land == pytest.approx((50.0, 62.0))
    land = hunter.jump_landing(m, me, {"x": 53.0, "y": 54.0})
    assert land is not None and math.hypot(land[0] - 50.0, land[1] - 50.0) == pytest.approx(12.0)
    assert land[0] < 50.0 and land[1] < 50.0                      # up and to the left, away from it
    assert hunter.jump_landing(m, me, {"x": 50.2, "y": 50.1}) is None             # on our spot
    assert hunter.jump_landing(m, me, {"x": 54.0, "y": 50.0}, solid=frozenset({(45, 50)})) is None   # an NPC there
