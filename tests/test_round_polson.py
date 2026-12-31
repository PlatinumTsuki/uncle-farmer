# pyright: reportPrivateUsage=false
# White-box tests of the travel part's own leg-taking, as test_poison_wetland's.
"""A way that only goes past Polson Wetland, for a character that can't cross it (no Poison Immunity,
no fusion beast that would go on), goes round it: planned so from the start, or at its door when the
beast is refused there. It used to take the shorter way in, pay an airship's fare on it and stop."""

from __future__ import annotations

from typing import Any

import pytest

from test_poison_wetland import CANT_CROSS, FERTILE_WILDS, POLSON, WATER_CAVE, INACTIVE, exit_to, riding, traveller
from test_travel_part import quiet  # quiet: the travel tests' autouse fixture, used here too
from unclefarmer import travel as travel_mod
from unclefarmer.engine import tripplan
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
