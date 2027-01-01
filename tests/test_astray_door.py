# pyright: reportPrivateUsage=false
# White-box tests of the travel part's own leg-taking, as test_travel_part's.
"""An exit that leads to another map than planned: once may be a step aside through another one, the second
time in one trip it is left out, the log naming the exit and the map it led to. With no other way, the trip
stops saying which exit. It used to be planned again and again, to and fro, until the trip gave up."""

from __future__ import annotations

from typing import Any

import pytest

from test_travel_part import Bot, quiet  # quiet: the travel tests' autouse fixture, used here too
from unclefarmer import travel as travel_mod
from unclefarmer.engine import poisonmap
from unclefarmer.engine.botparts.base import NoWay

__all__ = ["quiet"]

START, GOAL, ELSEWHERE, ROUND = 1001, 1041, 1081, 1066
AHEAD = "I ended up on map%d" % ELSEWHERE
LEFT_OUT = "planning without that exit"


def door(here: int, dest: int, number: int = 0) -> dict[str, Any]:
    return {"do": "exit", "map": here, "exit": number, "stand": [3, 4], "rect": [1, 1, 5, 5], "dest": dest}


class Walker(Bot):
    """A bot whose exits lead where `leads` says ((map, exit number) -> map; else where planned)."""

    def __init__(self, leads: dict[tuple[int, int], int]) -> None:
        super().__init__()
        self.leads = leads
        self.taken: list[tuple[int, int]] = []
        self.spoken: list[str] = []

    def log(self, line: str, speak: bool = False) -> None:
        super().log(line, speak)
        if speak:
            self.spoken.append(line)

    def cross_exit(self, leg: dict[str, Any]) -> None:
        self.taken.append((leg["map"], leg["dest"]))
        self._map = self.leads.get((leg["map"], leg["exit"]), leg["dest"])


def routes(monkeypatch: pytest.MonkeyPatch, another: bool) -> None:
    """START to GOAL by its door; with that one left out, by ROUND (when there is another way). From
    ELSEWHERE the way goes back through START."""
    def plan(here_map: int, *a: Any, **k: Any) -> list[dict[str, Any]] | None:
        avoid: set[object] = k.get("avoid", a[4] if len(a) > 4 else set[object]())
        if here_map == ELSEWHERE:
            return [door(ELSEWHERE, START), door(START, GOAL)]
        if here_map == ROUND:
            return [door(ROUND, GOAL)]
        if ("exit", START, 0) not in avoid:
            return [door(START, GOAL)]
        return [door(START, ROUND, 1), door(ROUND, GOAL)] if another else None
    monkeypatch.setattr(travel_mod, "plan", plan)


def test_an_exit_that_led_elsewhere_once_is_tried_again() -> None:
    b = Walker({(START, 0): ELSEWHERE})
    avoid: set[Any] = set()
    failed: dict[Any, int] = {}
    b._take_exit(door(START, GOAL), avoid, failed)
    assert avoid == set() and not b.spoken
    assert b.lines[-1] == "map%d: heading for the exit to map%d at 3,4, %s instead" % (START, GOAL, AHEAD)


def test_an_exit_that_led_elsewhere_twice_is_left_out_and_named() -> None:
    b = Walker({(START, 0): ELSEWHERE})
    avoid: set[Any] = set()
    failed: dict[Any, int] = {}
    for _try in range(2):
        b._map = START
        b._take_exit(door(START, GOAL), avoid, failed)
    assert avoid == {("exit", START, 0)}
    assert len(b.spoken) == 1 and LEFT_OUT in b.spoken[0]
    assert "map%d" % START in b.spoken[0] and "map%d" % GOAL in b.spoken[0] and AHEAD in b.spoken[0]


def test_it_counts_each_exit_by_itself() -> None:
    b = Walker({(START, 0): ELSEWHERE, (START, 1): ELSEWHERE})
    avoid: set[Any] = set()
    failed: dict[Any, int] = {}
    for number in (0, 1):
        b._map = START
        b._take_exit(door(START, GOAL, number), avoid, failed)
    assert avoid == set()


def test_the_trip_goes_the_other_way_round_an_exit_that_keeps_leading_elsewhere(
        monkeypatch: pytest.MonkeyPatch) -> None:
    # (the way back from ELSEWHERE takes the same door twice: it is not left out as a loop of its own)
    b = Walker({(START, 0): ELSEWHERE})
    routes(monkeypatch, another=True)
    b.travel(GOAL)
    assert b._map == GOAL
    assert b.taken == [(START, GOAL), (ELSEWHERE, START), (START, GOAL), (ELSEWHERE, START),
                       (START, ROUND), (ROUND, GOAL)]
    assert not any("in a loop" in line for line in b.lines)


def test_with_no_other_way_the_trip_stops_naming_the_exit(monkeypatch: pytest.MonkeyPatch) -> None:
    b = Walker({(START, 0): ELSEWHERE})

    def plan(here_map: int, *a: Any, **k: Any) -> list[dict[str, Any]] | None:
        avoid: set[object] = k.get("avoid", a[4] if len(a) > 4 else set[object]())
        if here_map == ELSEWHERE:
            return [door(ELSEWHERE, START), door(START, GOAL)] if ("exit", START, 0) not in avoid else None
        return [door(START, GOAL)] if ("exit", START, 0) not in avoid else None
    monkeypatch.setattr(travel_mod, "plan", plan)
    with pytest.raises(NoWay) as stopped:
        b.travel(GOAL)
    assert str(stopped.value) == ("no way from map%d to map%d without the exit from map%d to map%d, which took me "
                                  "to map%d instead - go there yourself and start again"
                                  % (ELSEWHERE, GOAL, START, GOAL, ELSEWHERE))
    assert len(b.taken) == 3


def test_no_way_without_a_left_out_exit_says_what_it_always_did(monkeypatch: pytest.MonkeyPatch) -> None:
    b = Walker({})

    def plan(*a: Any, **k: Any) -> None:
        return None
    monkeypatch.setattr(travel_mod, "plan", plan)
    with pytest.raises(NoWay) as stopped:
        b.travel(GOAL)
    assert str(stopped.value).startswith("no way from map%d to map%d - go there" % (START, GOAL))


def test_the_next_trip_tries_the_exit_again(monkeypatch: pytest.MonkeyPatch) -> None:
    b = Walker({(START, 0): ELSEWHERE})
    routes(monkeypatch, another=True)
    b.travel(GOAL)
    b._map, b.leads = START, {}
    b.taken.clear()
    b.travel(GOAL)
    assert b.taken == [(START, GOAL)]


def test_a_step_back_through_the_door_just_used_leaves_no_door_out(monkeypatch: pytest.MonkeyPatch) -> None:
    # ROUND -> START, then a side step on the way to GOAL's door takes us back to ROUND, once
    b = Walker({})
    b._map = ROUND
    stepped: list[int] = []

    def cross(leg: dict[str, Any]) -> None:
        b.taken.append((leg["map"], leg["dest"]))
        if leg["map"] == START and not stepped:
            stepped.append(1)
            b._map = ROUND
        else:
            b._map = leg["dest"]
    b.cross_exit = cross

    def plan(here_map: int, *a: Any, **k: Any) -> list[dict[str, Any]]:
        return [door(ROUND, START), door(START, GOAL)] if here_map == ROUND else [door(START, GOAL)]
    monkeypatch.setattr(travel_mod, "plan", plan)
    b.travel(GOAL)
    assert b.taken == [(ROUND, START), (START, GOAL), (ROUND, START), (START, GOAL)]
    assert not any("in a loop" in line or LEFT_OUT in line for line in b.lines)


def test_a_map_change_while_it_is_still_being_read_counts_nothing() -> None:
    b = Walker({(START, 0): ELSEWHERE})
    b.settled = GOAL                        # the reads agree on the destination in the end
    failed: dict[Any, int] = {}
    b._take_exit(door(START, GOAL), set(), failed)
    assert failed == {} and not b.lines


def test_getting_unstuck_is_no_doing_of_the_exit() -> None:
    # another exit, or the hearthstone, got us out of a stuck walk to the door: the door led nowhere
    b = Walker({})

    def cross(leg: dict[str, Any]) -> None:
        b.__dict__["unstuck_moves"] = b.__dict__.get("unstuck_moves", 0) + 1
        b._map = ELSEWHERE
    b.cross_exit = cross
    failed: dict[Any, int] = {}
    avoid: set[Any] = set()
    for _try in range(3):
        b._map = START
        b._take_exit(door(START, GOAL), avoid, failed)
    assert failed == {} and avoid == set() and not b.lines


def test_a_walk_the_hearthstone_ended_counts_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    b = Walker({(START, 0): ELSEWHERE})
    homed = [0]

    def walks_homed(bot: object) -> int:
        return homed[0]

    def cross(leg: dict[str, Any]) -> None:
        homed[0] += 1
        b._map = ELSEWHERE
    b.cross_exit = cross
    monkeypatch.setattr(poisonmap, "walks_homed", walks_homed)
    failed: dict[Any, int] = {}
    b._take_exit(door(START, GOAL), set(), failed)
    assert failed == {}


def test_a_move_by_hand_in_a_pause_is_no_doing_of_the_exit() -> None:
    b = Walker({})

    def cross(leg: dict[str, Any]) -> None:
        b.__dict__["pause_moves"] = b.__dict__.get("pause_moves", 0) + 1      # moved by hand in a pause
        b._map = ELSEWHERE
    b.cross_exit = cross
    failed: dict[Any, int] = {}
    avoid: set[Any] = set()
    for _try in range(3):
        b._map = START
        b._take_exit(door(START, GOAL), avoid, failed)
    assert failed == {} and avoid == set() and not b.lines


def test_a_walk_out_of_a_zone_that_ends_at_the_hearthstone_counts_nothing() -> None:
    # engine/hazards takes the stone when the walk out of a zone fails: the exit led nowhere
    b = Walker({})

    def cross(leg: dict[str, Any]) -> None:
        b.map_id = lambda: ELSEWHERE if b.keys else START       # type: ignore[method-assign]
        b.settled = ELSEWHERE
        b.learn_hearth_home = lambda: None                     # type: ignore[method-assign]
        assert b.go_home(tries=1)
    b.p["hearthstone_key"] = "h"
    b.cross_exit = cross
    failed: dict[Any, int] = {}
    b._take_exit(door(START, GOAL), set(), failed)
    assert failed == {} and b.homed_moves == 1


def test_a_way_out_with_no_destination_in_the_data_is_not_judged_here() -> None:
    b = Walker({(START, 0): ELSEWHERE})
    way_out = {**door(START, GOAL), "dest": None}
    b.cross_exit = lambda leg: setattr(b, "_map", ELSEWHERE)
    failed: dict[Any, int] = {}
    b._take_exit(way_out, set(), failed)
    assert failed == {} and not b.lines
