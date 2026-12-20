"""Gathering destination selection with the built-in map catalog and a simulated character sheet."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from conftest import as_bot, returning, stand_in
from test_gathering import Game
from unclefarmer import travel as routes
from unclefarmer.engine import gathering
from unclefarmer.engine.bot import Bot, Stopped
from unclefarmer.engine.botparts.health import HealthMixin


@pytest.mark.parametrize("cached, pending", [(1, False), (None, False), (1, True)],
                         ids=["stale-level", "no-sheet-yet", "sheet-already-in-flight"])
def test_level_71_fishing_waits_for_the_character_sheet(
        monkeypatch: pytest.MonkeyPatch, cached: int | None, pending: bool) -> None:
    g = Game(map_id=1041, vitality=1)
    arrived_at = g.clock.time() + 0.49 if pending else float("inf")
    monkeypatch.setattr(g, "last_sheet", 0.0, raising=False)

    def send(_command: str) -> str:
        nonlocal arrived_at
        if pending:
            return "error: too soon"
        arrived_at = min(arrived_at, g.clock.time() + 0.49)
        return "asked"

    def me() -> dict[str, Any]:
        fresh = g.clock.time() >= arrived_at
        level = 71 if fresh else cached
        return {"id": 1234, "x": g.x, "y": g.y, "hp": g.hp, "sheet": (
            {"level": level, "age": 0 if fresh else 42, "vitality": g.vitality}
            if level is not None else None
        )}

    monkeypatch.setattr(g.a, "send", send)
    monkeypatch.setattr(g, "me", me)
    monkeypatch.setattr(g, "refresh_sheet", lambda force=False: HealthMixin.ask_sheet(as_bot(g), force))
    cfg = dict(gathering.DEFAULTS, gang=False, sell=False)
    gathering.run(as_bot(g), cfg)

    assert [mid for mid, _cell in g.travelled] == [1531]
    assert g.bag["Milkfish"] == 2


def test_an_unreachable_explicit_destination_does_not_fall_back(
        monkeypatch: pytest.MonkeyPatch) -> None:
    g = Game(map_id=1041, vitality=1)
    chosen = next(p for p in gathering.places(gathering.DEFAULTS, "Fishing") if p["map"] == 1531)
    travel_to = g.travel

    def travel(mid: int, cell: tuple[float, float] | None = None) -> None:
        if mid == chosen["map"]:
            g.travelled.append((mid, cell))
            raise Stopped("the selected spot is unreachable")
        travel_to(mid, cell)

    monkeypatch.setattr(g, "travel", travel)
    gathering.run(as_bot(g), dict(gathering.DEFAULTS, gang=False, sell=False, place=chosen["label"]))
    # the named place is tried twice (gathering.WAY_TRIES), then the run stops: no other place is used
    assert g.travelled == [(chosen["map"], (chosen["x"], chosen["y"]))] * gathering.WAY_TRIES
    assert g.starts == 0


@pytest.mark.parametrize("cached", [None, {"level": 1, "age": 42}, {"level": None, "age": 0}, {"age": 0}])
def test_unreadable_level_does_not_send_automatic_gathering_to_another_map(
        monkeypatch: pytest.MonkeyPatch, cached: dict[str, int | None] | None) -> None:
    g = Game(map_id=1041)
    me = g.me
    monkeypatch.setattr(g, "me", lambda: dict(me(), sheet=cached))
    monkeypatch.setattr(g, "refresh_sheet", lambda force=False: cached)
    gathering.run(as_bot(g), dict(gathering.DEFAULTS, gang=False, sell=False))
    assert not g.travelled
    assert g.starts == 0
    assert any("couldn't read the character level" in line for line in g.lines)
    assert not any("stand on one and add it" in line for line in g.lines), g.lines


@pytest.mark.parametrize("sheet", [{"level": None, "age": 0}, {"age": 0}, {"level": "71", "age": 0},
                                   {"level": 0, "age": 0}, {"level": -3, "age": 0}])
def test_a_sheet_without_a_usable_level_is_no_level(monkeypatch: pytest.MonkeyPatch, sheet: dict[str, Any]) -> None:
    g = Game(map_id=1041)
    monkeypatch.setattr(g, "me", lambda: {"id": 1234, "sheet": sheet})
    monkeypatch.setattr(g, "refresh_sheet", lambda force=False: sheet)
    assert gathering.read_level(as_bot(g)) is None
    assert any("couldn't read the character level" in line for line in g.lines)


def test_a_fresh_sheet_gives_the_level(monkeypatch: pytest.MonkeyPatch) -> None:
    g = Game(map_id=1041)
    sheet: dict[str, Any] = {"level": 71, "age": 0}
    monkeypatch.setattr(g, "refresh_sheet", lambda force=False: sheet)
    assert gathering.read_level(as_bot(g)) == 71


@pytest.mark.parametrize("skill", gathering.SKILL_NAMES)
def test_profession_destinations_across_levels_and_every_recorded_spot(
        skill: str, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = dict(gathering.DEFAULTS, gang=False, sell=False)
    places = gathering.places(cfg, skill)
    trip_costs: dict[str, float] = {}
    for place in places:
        mid, cell = int(place["map"]), (int(place["x"]), int(place["y"]))
        legs, cost = routes.plan(1041, (245, 211), mid, cell, with_cost=True)
        assert legs and cost is not None, (skill, mid, cell)
        trip_costs[gathering.place_key(place)] = cost
    def trip_cost(_bot: Bot) -> Callable[[dict[str, Any]], float]:
        return lambda p: trip_costs[gathering.place_key(p)]

    monkeypatch.setattr(gathering, "trip_cost", trip_cost)
    monkeypatch.setattr(gathering, "gather_here", stand_in(gathering.gather_here, returning("time")))

    def run(level: int, name: str = "") -> list[Any]:
        g = Game(map_id=1041)
        g.skills = {"profession": [{"id": 13, "name": skill}], "profession_ranks": {"13": 3}}
        with monkeypatch.context() as sample:
            sample.setattr(g, "refresh_sheet", lambda force=False: {"level": level, "vitality": 20})
            gathering.run(as_bot(g), dict(cfg, place=name))
        return g.travelled

    def destination(p: dict[str, Any]) -> tuple[int, tuple[int, int]]:
        return p["map"], (p["x"], p["y"])

    # every threshold, up to well above the highest area (the simulator's own level cap has no say here)
    top = max((p["level"] or 0) for p in places) + cfg["above"] + 5
    for level in range(1, top + 1):
        eligible = [p for p in places if (p["level"] or 0) <= level + cfg["above"]]
        expected = sorted(eligible, key=lambda p: (-(p["level"] or 0), trip_costs[gathering.place_key(p)]))
        assert run(level) == [destination(p) for p in expected[:1]], (skill, level)
    for place in places:
        first_level = max(1, (place["level"] or 0) - cfg["above"])
        assert run(first_level, place["label"]) == [destination(place)]
        if first_level > 1:
            assert run(first_level - 1, place["label"]) == []
