# pyright: reportPrivateUsage=false
# White-box tests of the travel part's own leg-taking, as test_astray_door's.
""""Remember exits that took me elsewhere": an exit that twice in a trip ended on another map is written to
profiles/_learned_doors.json, left out of later plans unless there is no other way, and forgotten once it
leads where the map data says, or after DOOR_KEPT. Off by default: nothing is then read or written."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from conftest import returning
from test_astray_door import ELSEWHERE, GOAL, START, Walker, door
from test_travel_part import quiet  # quiet: the travel tests' autouse fixture, used here too
from unclefarmer import atlas, paths, settings, travel

__all__ = ["quiet"]

STAND = [3, 4]
REPORT = "please report it"


@pytest.fixture(autouse=True)
def own_profiles(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(paths, "PROFILES", str(tmp_path))
    return tmp_path


def atlas_doors(monkeypatch: pytest.MonkeyPatch, dest: int = GOAL, stand: list[int] | None = None) -> None:
    """START's map data: exit 0 to dest at stand, exit 1 to GOAL."""
    rows = [{"dest": dest, "stand": stand or STAND}, {"dest": GOAL, "stand": STAND}]
    monkeypatch.setattr(atlas, "maps", returning({START: {"exits": rows}}))


def written(folder: Path) -> dict[str, Any]:
    with open(folder / travel.DOORS_FILE, encoding="utf-8") as f:
        return json.load(f)


def astray_twice(b: Walker, number: int = 0) -> set[Any]:
    avoid: set[Any] = set()
    failed: dict[Any, int] = {}
    for _try in range(2):
        b._map = START
        b._take_exit(door(START, GOAL, number), avoid, failed)
    return avoid


# ---------------------------------------------------------------- the file
def test_a_remembered_exit_counts_for_its_days(monkeypatch: pytest.MonkeyPatch) -> None:
    atlas_doors(monkeypatch)
    row = travel.remember_door(START, 0, ELSEWHERE, now=1000.0)
    assert json.loads(row) == {"map": START, "exit": 0, "dest": GOAL, "got": ELSEWHERE, "stand": STAND}
    assert travel.wrong_doors(now=1000.0 + travel.DOOR_KEPT) == {(START, 0)}
    assert travel.wrong_doors(now=1001.0 + travel.DOOR_KEPT) == set()
    assert travel.wrong_doors(now=999.0 - travel.DOOR_KEPT) == set()      # dated far ahead: not for ever


def test_an_exit_the_map_data_has_changed_since_is_not_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    atlas_doors(monkeypatch)
    assert travel.remember_door(START, 0, ELSEWHERE)
    atlas_doors(monkeypatch, dest=ELSEWHERE)                 # the atlas was corrected
    assert travel.wrong_doors() == set()
    atlas_doors(monkeypatch, stand=[9, 9])                   # another exit has that number now
    assert travel.wrong_doors() == set()
    assert travel.remember_door(START, 7, ELSEWHERE) == ""   # no such exit: nothing written


def test_another_games_entries_and_unknown_ones_are_kept(monkeypatch: pytest.MonkeyPatch,
                                                         own_profiles: Path) -> None:
    atlas_doors(monkeypatch)
    (own_profiles / travel.DOORS_FILE).write_text(json.dumps({"7|1": {"newer": True}, "odd": 5}), encoding="utf-8")
    assert travel.remember_door(START, 0, ELSEWHERE)
    assert travel.remember_door(START, 1, ELSEWHERE)
    assert set(written(own_profiles)) == {"7|1", "odd", "%d|0" % START, "%d|1" % START}
    assert travel.wrong_doors() == {(START, 0), (START, 1)}
    assert travel.forget_door(START, 0) and not travel.forget_door(START, 0)
    assert set(written(own_profiles)) == {"7|1", "odd", "%d|1" % START}


def test_a_broken_file_is_kept_aside_never_written_over(monkeypatch: pytest.MonkeyPatch,
                                                        own_profiles: Path) -> None:
    atlas_doors(monkeypatch)
    where = own_profiles / travel.DOORS_FILE
    where.write_text("{not json", encoding="utf-8")
    assert travel.wrong_doors() == set() and not travel.forget_door(START, 0)
    assert where.read_text(encoding="utf-8") == "{not json" and os.listdir(own_profiles) == [travel.DOORS_FILE]
    assert travel.remember_door(START, 0, ELSEWHERE)
    aside = own_profiles / (travel.DOORS_FILE + ".corrupt")
    assert aside.read_text(encoding="utf-8") == "{not json" and travel.wrong_doors() == {(START, 0)}


def test_a_broken_file_that_cannot_be_copied_is_left(monkeypatch: pytest.MonkeyPatch, own_profiles: Path) -> None:
    atlas_doors(monkeypatch)
    where = own_profiles / travel.DOORS_FILE
    where.write_text("[1, 2]", encoding="utf-8")             # no object: broken too
    monkeypatch.setattr(travel.json, "copy_aside", returning(None))
    assert travel.remember_door(START, 0, ELSEWHERE) == ""
    assert where.read_text(encoding="utf-8") == "[1, 2]"


def test_a_file_that_cannot_be_saved_remembers_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    atlas_doors(monkeypatch)

    def save(*a: Any, **k: Any) -> None:
        raise OSError("disk full")
    monkeypatch.setattr(travel.json, "save", save)
    assert travel.remember_door(START, 0, ELSEWHERE) == ""


def test_the_profile_decides(monkeypatch: pytest.MonkeyPatch) -> None:
    atlas_doors(monkeypatch)
    assert settings.PROFILE_DEFAULTS["remember_exits"] is False
    travel.remember_door(START, 0, ELSEWHERE)
    assert travel.shunned_exits({}) == set()
    assert travel.shunned_exits({"remember_exits": True}) == {("exit", START, 0)}


# ---------------------------------------------------------------- the trip
def test_off_writes_nothing(monkeypatch: pytest.MonkeyPatch, own_profiles: Path) -> None:
    atlas_doors(monkeypatch)
    b = Walker({(START, 0): ELSEWHERE})
    assert astray_twice(b) == {("exit", START, 0)}
    assert os.listdir(own_profiles) == [] and not any(REPORT in line for line in b.lines)


def test_once_is_not_remembered_and_twice_is(monkeypatch: pytest.MonkeyPatch, own_profiles: Path) -> None:
    atlas_doors(monkeypatch)
    b = Walker({(START, 0): ELSEWHERE})
    b.p["remember_exits"] = True
    b._take_exit(door(START, GOAL), set(), {})
    assert os.listdir(own_profiles) == []
    astray_twice(b)
    assert travel.wrong_doors() == {(START, 0)}
    assert written(own_profiles)["%d|0" % START]["got"] == ELSEWHERE
    told = [line for line in b.lines if REPORT in line]
    assert len(told) == 1 and json.loads(told[0][told[0].index("{", 1):])["got"] == ELSEWHERE


def test_a_remembered_exit_taken_for_want_of_another_is_said_and_forgotten_when_it_works(
        monkeypatch: pytest.MonkeyPatch) -> None:
    atlas_doors(monkeypatch)
    travel.remember_door(START, 0, ELSEWHERE)
    b = Walker({})
    b.p["remember_exits"] = True
    b._map = START
    b._take_exit(door(START, GOAL), set(), {})
    assert len(b.spoken) == 1 and "no other way" in b.spoken[0]
    assert any("forgotten" in line for line in b.lines) and travel.wrong_doors() == set()


def test_an_exit_that_works_is_forgotten_with_the_box_off_too(monkeypatch: pytest.MonkeyPatch) -> None:
    atlas_doors(monkeypatch)
    travel.remember_door(START, 0, ELSEWHERE)
    b = Walker({})
    b._map = START
    b._take_exit(door(START, GOAL), set(), {})
    assert not b.spoken and travel.wrong_doors() == set()


# ---------------------------------------------------------------- the plan, on the real map data
def first_exit_walked() -> tuple[int, tuple[float, float], int, list[dict[str, Any]]]:
    """A walk from central plains to Tulip City, and the plan of it."""
    legs = travel.plan_for_profile({}, 1041, (200, 205), 1081)
    assert legs and legs[0]["do"] in ("exit", "npc")
    return 1041, (200, 205), 1081, legs


def remember_all(legs: list[dict[str, Any]]) -> set[Any]:
    doors: set[Any] = set()
    for leg in legs:
        if leg["do"] == "exit":
            assert travel.remember_door(leg["map"], leg["exit"], 1021)
            doors.add(("exit", leg["map"], leg["exit"]))
    assert doors
    return doors


def test_a_plan_goes_round_a_remembered_exit() -> None:
    start, cell, goal, legs = first_exit_walked()
    doors = remember_all(legs)
    on = {"remember_exits": True}
    other, cost = travel.plan_for_profile(on, start, cell, goal, with_cost=True)
    assert other and cost is not None and not travel.goes_through(other, doors)
    assert travel.plan_for_profile({}, start, cell, goal) == legs                  # off: as before
    assert travel.plan_for_profile(on, start, cell, goal) == other


def test_with_no_other_way_a_remembered_exit_is_taken_all_the_same() -> None:
    # every exit of the start map remembered, and no ride: nothing else leads off it
    on = {"remember_exits": True, "use_transport": False, "use_airships": False}
    off = {"use_transport": False, "use_airships": False}
    legs, cost = travel.plan_for_profile(off, 1041, (200, 205), 1081, with_cost=True)
    for i, e in enumerate(atlas.maps()[1041]["exits"]):
        if e.get("dest") is not None and e.get("stand"):
            assert travel.remember_door(1041, i, 1021)
    assert travel.plan_for_profile(on, 1041, (200, 205), 1081, with_cost=True) == (legs, cost)


def test_the_window_shows_the_route_the_trip_takes() -> None:
    from unclefarmer.engine import tripplan
    start, cell, goal, legs = first_exit_walked()
    doors = remember_all(legs)
    p = {"remember_exits": True, "prefer_walking": True}
    got = tripplan.trip(p, start, {"x": cell[0], "y": cell[1]}, goal, None, set(), tripplan.Reading)
    assert got.legs == travel.plan_for_profile(p, start, cell, goal)
    assert got.legs and not travel.goes_through(got.legs, doors)
    walk = travel.plan_for_profile(p, start, cell, goal, avoid=doors)
    assert got.how == ("walked" if walk is not None and all(leg["do"] != "npc" for leg in walk) else "planned")
