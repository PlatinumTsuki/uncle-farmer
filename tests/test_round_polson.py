# pyright: reportPrivateUsage=false
# White-box tests of the travel part's own leg-taking, as test_poison_wetland's.
"""A way that only goes past Polson Wetland, for a character that can't cross it (no Poison Immunity,
no fusion beast that would go on), goes round it: planned so from the start, or at its door when the
beast is refused there. It used to take the shorter way in, pay an airship's fare on it and stop."""

from __future__ import annotations

import copy
import types
from typing import Any

import pytest

from conftest import as_bot
from test_poison_wetland import CANT_CROSS, FERTILE_WILDS, POLSON, WATER_CAVE, INACTIVE, exit_to, riding, traveller
from test_travel_part import quiet  # quiet: the travel tests' autouse fixture, used here too
from unclefarmer import travel as travel_mod
from unclefarmer.clock import CLOCK
from unclefarmer.engine import beasts, town, tripplan
from unclefarmer.engine.botparts import travel as travel_part
from unclefarmer.engine.botparts.base import Stopped

__all__ = ["quiet"]

ROCK_CITY, UNDERWATER, CRYSTAL_PALACE = 1041, 5361, 5362
ROUND = 1066          # a made-up way round, for the travel part's tests
GOING_ROUND = "going round Polson Wetland"


def square(mid: int) -> dict[str, Any]:
    x, y = next(((s[1], s[2]) for s in travel_mod.SQUARES.values() if s[0] == mid), (100, 100))
    return {"x": x, "y": y, "level": 90}


def plan_to(here: int, goal: int, can_cross: Any) -> list[dict[str, Any]]:
    """The way the bot and the walking window plan (tripplan.trip), over the game's real maps."""
    reading = tripplan.Reading(can_cross=can_cross)
    legs = tripplan.trip({}, here, square(here), goal, None, set(), lambda: reading).legs
    assert legs
    return legs


@pytest.mark.parametrize("here, goal", [(ROCK_CITY, UNDERWATER), (UNDERWATER, ROCK_CITY), (ROCK_CITY, CRYSTAL_PALACE)])
def test_a_way_past_polson_wetland_goes_round_it_when_it_cant_be_crossed(here: int, goal: int) -> None:
    assert tripplan.into_poison(plan_to(here, goal, None))            # the shortest way goes through it
    assert tripplan.into_poison(plan_to(here, goal, lambda: True))    # ... and is kept with a beast or the talent
    assert not tripplan.into_poison(plan_to(here, goal, lambda: False))


def test_a_way_that_never_meets_it_asks_nothing() -> None:
    def never() -> bool:
        raise AssertionError("asked")
    assert not tripplan.into_poison(plan_to(ROCK_CITY, 1081, never))


def test_a_trip_that_ends_there_is_planned_as_before() -> None:
    def never() -> bool:
        raise AssertionError("asked")
    assert tripplan.into_poison(plan_to(ROCK_CITY, POLSON, never))


def two_ways(monkeypatch: pytest.MonkeyPatch, around: bool = True) -> None:
    """Fertile Wilds to the water cave: through Polson Wetland, or (around) by another map."""
    def plan(here_map: int, *a: Any, **k: Any) -> list[dict[str, Any]] | None:
        avoid: set[object] = k.get("avoid", a[4] if len(a) > 4 else set[object]())
        shut = any(isinstance(x, tuple) for x in avoid)       # (the doors into Polson Wetland)
        if here_map == POLSON:
            return [exit_to(POLSON, WATER_CAVE)]
        if here_map == ROUND:
            return [exit_to(ROUND, WATER_CAVE)]
        if shut:
            return [exit_to(here_map, ROUND), exit_to(ROUND, WATER_CAVE)] if around else None
        return [exit_to(here_map, POLSON), exit_to(POLSON, WATER_CAVE)]
    monkeypatch.setattr(travel_mod, "plan", plan)


def test_with_no_beast_at_all_the_trip_goes_round_from_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    b, _asked, crossed = traveller(INACTIVE)
    riding(monkeypatch, b, takes=False)
    two_ways(monkeypatch)
    b.travel(WATER_CAVE)
    assert [leg["dest"] for leg in crossed] == [ROUND, WATER_CAVE]
    assert not any(CANT_CROSS in line for line in b.lines)


def test_a_beast_refused_at_the_door_sends_the_trip_round(monkeypatch: pytest.MonkeyPatch) -> None:
    b, _asked, crossed = traveller(INACTIVE)
    riding(monkeypatch, b, takes=False)
    two_ways(monkeypatch)
    def thought_fine(*_a: object) -> bool:
        return False
    monkeypatch.setattr(tripplan, "round_wanted", thought_fine)      # (the plan thought a beast would do)
    b.travel(WATER_CAVE)
    assert [leg["dest"] for leg in crossed] == [ROUND, WATER_CAVE]
    assert len([line for line in b.lines if line.startswith(GOING_ROUND)]) == 1
    assert not any(CANT_CROSS in line for line in b.lines)


def test_with_no_way_round_the_trip_stops_saying_why(monkeypatch: pytest.MonkeyPatch) -> None:
    b, _asked, crossed = traveller(INACTIVE)
    riding(monkeypatch, b, takes=False)
    two_ways(monkeypatch, around=False)
    with pytest.raises(Stopped, match=CANT_CROSS):
        b.travel(WATER_CAVE)
    assert crossed == [] and len([line for line in b.lines if CANT_CROSS in line]) == 1
    assert FERTILE_WILDS == b._map


SWIFT = {"id": 1, "name": "Nightmare Beast", "active": False}


@pytest.mark.parametrize("refused, cooldown, crossable",
                         [(0, 0, True), (10, 0, True), (0, 5, True), (60, 0, False), (0, 60, False)])
def test_a_beast_away_only_briefly_still_counts_for_the_crossing(refused: int, cooldown: int,
                                                                 crossable: bool) -> None:
    now = CLOCK.time()
    row = dict(SWIFT, kind="swift", usable_at=int((now + cooldown) * 1000) if cooldown else 0)
    assert beasts.carries([row], {1: now + refused} if refused else {}) is crossable


@pytest.mark.parametrize("reply, crossable",
                         [({"error": "not in a world"}, True), ([], False), ([SWIFT], True)])
def test_beasts_that_cant_be_read_dont_send_a_trip_round(reply: Any, crossable: bool) -> None:
    def answer(_line: str) -> Any:
        return copy.deepcopy(reply)      # (the panel's rows are filled in: a new answer each time)

    def nothing(_seconds: float) -> None:
        pass

    def not_immune() -> bool:
        return False
    b = types.SimpleNamespace(poison_immune=not_immune, a=types.SimpleNamespace(json=answer),
                              beasts_refused={}, clock=CLOCK, sleep=nothing)
    assert travel_part.can_cross_poison(b) is crossable


@pytest.mark.parametrize("cross", [True, False])
def test_an_errand_is_weighed_by_the_way_the_trip_will_take(monkeypatch: pytest.MonkeyPatch, cross: bool) -> None:
    def reading(_b: object) -> tripplan.Reading:
        return tripplan.Reading(can_cross=lambda: cross)

    def further(_map: int, _cell: tuple[float, float]) -> None:
        return None

    def anywhere(_b: object, _spells: object) -> Any:
        return further
    monkeypatch.setattr(town, "reading_of", reading)
    monkeypatch.setattr(town.teleshield, "for_choosing", anywhere)
    bot = types.SimpleNamespace(p={}, me=lambda: square(ROCK_CITY))
    here = square(ROCK_CITY)
    legs, cost = town._planner(as_bot(bot))(ROCK_CITY, (here["x"], here["y"]), UNDERWATER, None)
    assert legs and cost is not None and tripplan.into_poison(legs) is cross


def test_an_errand_without_the_skill_here_goes_round_polson_wetland_too(monkeypatch: pytest.MonkeyPatch) -> None:
    """The skill can't be cast here (no shield among monsters): the way weighed without it is the trip's too,
    round Polson Wetland when it can't be crossed."""
    def reading(_b: object) -> tripplan.Reading:
        return tripplan.Reading(spells=(("Teleportation", "holy blood square"),), can_cross=lambda: False)

    def further(_map: int, _cell: tuple[float, float]) -> frozenset[int]:
        return frozenset({ROUND})

    def anywhere(_b: object, _spells: object) -> Any:
        return further

    def plan(*_a: Any, cast_from: frozenset[int] | None = None, avoid: set[Any] | None = None, **_k: Any) -> Any:
        if cast_from is None:
            return [{"do": "skill", "skill": "Teleportation", "dest": WATER_CAVE}], 10.0
        if avoid:
            return [exit_to(FERTILE_WILDS, ROUND), exit_to(ROUND, WATER_CAVE)], 50.0
        return [exit_to(FERTILE_WILDS, POLSON), exit_to(POLSON, WATER_CAVE)], 20.0
    monkeypatch.setattr(town, "reading_of", reading)
    monkeypatch.setattr(town.teleshield, "for_choosing", anywhere)
    monkeypatch.setattr(town.travel, "plan_for_profile", plan)
    bot = types.SimpleNamespace(p={}, me=lambda: square(ROCK_CITY))
    legs, cost = town._planner(as_bot(bot))(FERTILE_WILDS, (1.0, 1.0), WATER_CAVE, None)
    assert legs and not tripplan.into_poison(legs) and cost == 50.0


@pytest.mark.parametrize("have, crossable", [([], False), ([SWIFT], True), (None, True)])
def test_the_walk_window_s_route_asks_the_beasts_as_the_trip_does(have: list[dict[str, Any]] | None,
                                                                 crossable: bool) -> None:
    reading, _gaps = tripplan.from_game({}, {"bag": []}, who="Hero", skills=None, talents=lambda: set[str](),
                                        rides=lambda: None if have is None else [dict(r) for r in have])
    assert reading.can_cross is not None and reading.can_cross() is crossable


def test_the_walk_window_s_route_takes_the_talent_over_the_beasts() -> None:
    def never() -> list[dict[str, Any]]:
        raise AssertionError("asked")
    reading, _gaps = tripplan.from_game({}, {"bag": []}, who="Hero", skills=None,
                                        talents=lambda: {"Poison Immunity"}, rides=never)
    assert reading.can_cross is not None and reading.can_cross()
