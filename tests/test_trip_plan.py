"""The one calculation of a trip's route (engine/tripplan.py), for the walk and for the preview of it:
what a reading of the game holds, the way found, what it counted and what the settings left out, and
that "Show the route" gives the route the trip takes - over a grid of settings, bags and goals."""

from __future__ import annotations

import copy
from collections.abc import Sequence
from typing import Any

import pytest

from conftest import as_bot, as_kind, returning
from test_route_by_profile import (CENTRAL, FAR, HOME, LOKI, MARIO, MOON, SQUARE, STONE, Traveller, lines_of,
                                   press_route, quiet_window, window)
from unclefarmer import atlas, dungeons, errors, jsonio, settings, travel
from unclefarmer.engine import beasts, combat, teleskill, tripplan
from unclefarmer.engine.botparts.base import NoWay, Stopped
from unclefarmer.engine.botparts.travel import TravelMixin, reading_of
from unclefarmer.gui import walk
from unclefarmer.link import AgentError

CITY_STONE = "Giant rock City Teleportation stone"
BLACK_GOLD = "Black Gold Teleportation stone"
TULIP = 1081


@pytest.fixture(autouse=True)
def fresh_plans(monkeypatch: pytest.MonkeyPatch) -> None:
    travel._plan_cache.clear()          # pyright: ignore[reportPrivateUsage]
    quiet_window(monkeypatch)           # (the windows these tests press say nothing aloud and open no box)


def row(name: str, count: object = 1) -> dict[str, Any]:
    return {"name": name, "count": count}


# ================================================================ the pieces of travel the calculation reads
def test_a_bag_is_held_by_name_with_its_rows_added_up() -> None:
    bag = [row("Stone", 2), row(" STONE ", 3), row("Arnebia", 340), row("Zero", 0)]
    assert travel.held(bag) == {"stone": 5, "arnebia": 340, "zero": 0}


@pytest.mark.parametrize("count", [None, "x", "², ", 1.5, float("nan"), float("inf"), True, -4, [], {}])
def test_a_broken_count_holds_none(count: object) -> None:
    assert travel.held([row("Stone", count)]) == {"stone": 0}


def test_a_row_that_is_no_object_is_no_row() -> None:
    odd: Any = [None, "Stone", 5, ["Stone"], row("Real", 2)]
    assert travel.held(odd) == {"real": 2}
    assert travel.held(None) == {} and travel.held([]) == {}


def test_two_rows_of_one_stone_are_one_stone_for_the_planner() -> None:
    """One stack restricted from trading and one not (the game keeps two rows): the planner counts both.
    It used to take the last row's count, so a stone with a row at 0 after it was no stone."""
    for bag in ([row(CITY_STONE, 2), row(CITY_STONE, 0)], [row(CITY_STONE, 0), row(CITY_STONE, 2)],
                [row(CITY_STONE, 1), row(CITY_STONE, 1)]):
        assert travel.items_usable(bag) == [(CITY_STONE, travel.held(bag)[CITY_STONE.lower()])]
        assert travel.item_options(bag)


def test_items_usable_is_what_item_options_plans_with() -> None:
    bag = [row(CITY_STONE, 2), row(BLACK_GOLD, 1), row("Hearthstone", 1), row("Garth Empire Teleportation stone", 3),
           row("Sunset City Teleportation stone", 0)]
    got = travel.items_usable(bag, HOME, False)
    assert [item for item, _n in got] == [i for i in dict.fromkeys(o[0] for o in travel.item_options(bag, HOME, False))]
    assert dict(got) == {CITY_STONE: 2, BLACK_GOLD: 1, "Garth Empire Teleportation stone": 3, "Hearthstone": 1}


def test_a_hearthstone_is_usable_only_with_its_home_known() -> None:
    bag = [row("Hearthstone", 1)]
    assert travel.items_usable(bag, None, False) == []
    assert travel.items_usable(bag, "nowhere square", False) == []
    assert travel.items_usable(bag, HOME, False) == [("Hearthstone", 1)]
    assert travel.items_usable([], HOME, True) == [("Hearthstone", 0)]          # on a key: no row needed
    assert travel.items_usable([], HOME, False) == []


def test_the_stones_box_reads_one_key_and_defaults_off() -> None:
    assert travel.stones_allowed(None) is False
    assert travel.stones_allowed({}) is False
    assert travel.stones_allowed({"use_travel_items": None}) is False
    assert travel.stones_allowed({"use_travel_items": True}) is True
    assert settings.PROFILE_DEFAULTS["use_travel_items"] is False


def test_walking_first_is_the_start_of_the_profile_plan() -> None:
    walk_first = {"prefer_walking": True}
    walked: Any = travel.walking_first(walk_first, CENTRAL, SQUARE, MARIO)
    assert walked and not any(leg["do"] == "npc" for leg in walked)
    assert travel.plan_for_profile(walk_first, CENTRAL, SQUARE, MARIO) == walked
    assert travel.walking_first({}, CENTRAL, SQUARE, MARIO) is None
    assert travel.walking_first({"prefer_walking": False}, CENTRAL, SQUARE, MARIO) is None
    costed: Any = travel.walking_first(walk_first, CENTRAL, SQUARE, MARIO, with_cost=True)
    assert costed is not None and costed[0] == walked and costed[1] is not None
    assert travel.plan_for_profile(walk_first, CENTRAL, SQUARE, MARIO, with_cost=True) == costed


def test_walking_first_finds_nothing_when_the_maps_do_not_connect_on_foot() -> None:
    assert travel.walking_first({"prefer_walking": True}, CENTRAL, SQUARE, LOKI) is None
    assert travel.walking_first({"prefer_walking": True}, CENTRAL, SQUARE, LOKI, with_cost=True) is None


# ================================================================ small shared pieces
def test_the_rides_a_trip_starts_without_are_the_profile_s_switches() -> None:
    assert tripplan.start_avoid({}) == set()
    assert tripplan.start_avoid({"use_airships": False}) == {t["id"] for t in travel.transports()
                                                             if t.get("kind") == "airship"}
    assert tripplan.start_avoid({"use_transport": False}) == {t["id"] for t in travel.transports()
                                                              if t.get("kind") != "airship"}
    assert tripplan.start_avoid({"use_transport": False, "use_airships": False}) == {t["id"] for t in travel.transports()}


def test_the_rides_above_the_level_are_told_by_their_ids() -> None:
    needs = {t["id"]: travel.ride_level(t) for t in travel.transports()}
    high = next(i for i, level in needs.items() if level > 1)
    legs: list[dict[str, Any]] = [{"do": "walk", "map": 1, "cell": [1, 1]}, {"do": "npc", "id": high}]
    assert tripplan.above_level(legs, 0) == [] and tripplan.above_level(legs, -3) == []      # level unknown
    assert tripplan.above_level(legs, 1) == [legs[1]]
    assert tripplan.above_level(legs, 999) == []
    assert tripplan.above_level([{"do": "npc", "id": -1}], 1) == []                          # an unknown ride


def test_a_go_plans_to_its_cell_only_when_it_goes_up_to_no_npc() -> None:
    assert tripplan.go_goal((3.0, 4.0), None) == (3.0, 4.0)
    assert tripplan.go_goal((3.0, 4.0), "Guard") is None
    assert tripplan.go_goal(None, None) is None and tripplan.go_goal(None, "Guard") is None


def test_the_entrance_goal_is_the_map_alone() -> None:
    assert tripplan.entrance_goal({"map": 1081, "at": [10, 20], "npc": "Guard"}) == (1081, None)
    assert tripplan.entrance_goal({"map": 1081, "spots": [[1, 2, "x"]]}) == (1081, None)
    assert tripplan.entrance_goal({"map": 1081}) == (1081, None)
    assert tripplan.entrance_goal({"map": 1081, "at": [10, 20]}) == (1081, (10, 20))          # no NPC to go up to


def test_a_plan_that_leaves_a_map_blind_is_told() -> None:
    assert tripplan.leaves_blind([{"do": "leave", "map": 1}])
    assert tripplan.leaves_blind([{"do": "exit", "map": 1, "exit": 0, "dest": None}])
    assert not tripplan.leaves_blind([{"do": "exit", "map": 1, "exit": 0, "dest": 2}])
    assert not tripplan.leaves_blind([]) and not tripplan.leaves_blind(["nothing"])


# ================================================================ the way, as a trip plans it
def reading(rows: Sequence[dict[str, Any]] | None = None, **kw: Any) -> tripplan.Reading:
    return tripplan.Reading(rows=rows, **kw)


def trip_from(profile: dict[str, Any], goal: int, rd: tripplan.Reading, here: int = CENTRAL,
              at: tuple[float, float] = SQUARE, **kw: Any) -> tripplan.Trip:
    return tripplan.trip(profile, here, {"x": at[0], "y": at[1]}, goal, None, tripplan.start_avoid(profile), lambda: rd, **kw)


def test_where_a_leg_puts_us() -> None:
    assert travel.arrival_of({"do": "item", "item": "Stone", "dest": CENTRAL, "lands": [5, 6]}) == (CENTRAL, (5, 6))
    assert travel.arrival_of({"do": "skill", "skill": "Teleportation", "dest": TULIP, "lands": [7, 8]}) == (TULIP, (7, 8))
    ways = travel.atlas.maps()[CENTRAL]["exits"]
    known = next((i, e) for i, e in enumerate(ways) if e.get("dest") is not None
                 and travel.arrival_of({"do": "exit", "map": CENTRAL, "exit": i, "dest": e["dest"]}) is not None)
    got = travel.arrival_of({"do": "exit", "map": CENTRAL, "exit": known[0], "dest": known[1]["dest"]})
    assert got is not None and got[0] == known[1]["dest"]
    for leg in ({"do": "leave", "map": 4001}, {"do": "walk", "map": CENTRAL, "cell": [1, 2]},
                {"do": "exit", "map": 4001, "exit": 0, "dest": None}):
        assert travel.arrival_of(leg) is None


def test_the_way_is_the_profile_plan_over_the_reading() -> None:
    rd = reading([row("Arnebia", 5000)])
    got = trip_from({}, MOON, rd)
    assert got.how == "planned"
    assert got.legs == travel.plan_for_profile({}, CENTRAL, SQUARE, MOON, bag=rd.rows, arnebia=5000, spells=(), vip=False)


def test_walking_first_is_told_when_it_found_the_way() -> None:
    assert trip_from({"prefer_walking": True}, MARIO, reading([])).how == "walked"
    assert trip_from({"prefer_walking": True}, LOKI, reading([])).how == "planned"            # no way on foot: the rides
    assert trip_from({"prefer_walking": False}, MARIO, reading([])).how == "planned"


def test_no_way_is_a_trip_with_no_legs() -> None:
    got = trip_from({"use_airships": False}, LOKI, reading([]))
    assert got.legs is None and got.how == "planned"


def test_the_reading_is_taken_after_the_gang_base_step(monkeypatch: pytest.MonkeyPatch) -> None:
    out = {"do": "exit", "map": 4001, "exit": 0, "dest": None}
    monkeypatch.setattr(travel, "gang_exit", lambda mid: (0, {}))  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    monkeypatch.setattr(travel, "way_out", lambda mid, cell, avoid=(): ([out], 1.0))  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]

    def never() -> tripplan.Reading:
        raise AssertionError("the bag is not read for the way out of a gang base")
    got = tripplan.trip({}, 4001, {"x": 1, "y": 1}, TULIP, None, set(), never)
    assert got == tripplan.Trip([out], "gang_exit")
    # inside the base, on its own map: planned as any other way
    monkeypatch.setattr(travel, "plan_for_profile", lambda *a, **k: [{"do": "walk"}])  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    assert tripplan.trip({}, 4001, {"x": 1, "y": 1}, 4001, (40.0, 40.0), set(), lambda: reading()).legs == [{"do": "walk"}]


def test_a_gang_exit_that_cannot_be_used_leaves_the_normal_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(travel, "gang_exit", lambda mid: (0, {}))  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    monkeypatch.setattr(travel, "way_out", lambda mid, cell, avoid=(): (None, None))  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    monkeypatch.setattr(travel, "plan_for_profile", lambda *a, **k: [{"do": "map"}])  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    assert tripplan.trip({}, 4001, {"x": 1, "y": 1}, TULIP, None, {"gang_exit"}, lambda: reading()) \
        == tripplan.Trip([{"do": "map"}], "planned")


def test_the_rides_above_the_level_are_left_out_and_the_caller_is_asked_about_them() -> None:
    needs = {t["id"]: travel.ride_level(t) for t in travel.transports()}
    free = trip_from({}, MOON, reading([])).legs
    assert free
    first = next(leg for leg in free if leg["do"] == "npc")
    told: list[set[Any]] = []

    def above(legs: list[dict[str, Any]], level: int) -> set[Any]:
        got = {leg["id"] for leg in tripplan.above_level(legs, level)}
        told.append(got)
        return got
    me = {"x": SQUARE[0], "y": SQUARE[1], "sheet": {"level": 1, "age": 0}}
    got = tripplan.trip({}, CENTRAL, me, MOON, None, set(), lambda: reading([]), above=above)
    high = [i for i, level in needs.items() if level > 1]
    assert got.legs is None or not any(leg["do"] == "npc" and leg["id"] in high for leg in got.legs)
    assert any(told) or needs[first["id"]] <= 1                                    # the caller was asked
    assert tripplan.trip({}, CENTRAL, me, MOON, None, set(), lambda: reading([])).legs == got.legs     # silent: the same


# ================================================================ the reading of a game
def snapshot(**kw: Any) -> dict[str, Any]:
    return {"self": {"name": "Hero", "id": 7}, "map": {"id": CENTRAL}, **kw}


def test_the_bag_of_the_snapshot_is_the_reading_s_rows() -> None:
    rows = [row("Arnebia", 340), row(CITY_STONE, 2)]
    rd, gaps = tripplan.from_game({}, snapshot(bag=rows), who="Hero", skills=lambda: [])
    assert rd.rows == rows and rd.purse == 340 and gaps == tripplan.Gaps()


def test_a_bag_that_is_not_there_is_a_gap_and_a_plan_without_it() -> None:
    for snap in (snapshot(), snapshot(bag=None), snapshot(bag="nothing"), snapshot(bag={"name": "x"})):
        rd, gaps = tripplan.from_game({}, snap, who="Hero", skills=lambda: [])
        assert rd.rows is None and rd.purse is None and gaps.bag


def test_a_row_that_is_no_object_is_dropped_from_the_reading() -> None:
    bag: Any = [row("Arnebia", 10), "Stone", None, 4, [1]]
    rd, gaps = tripplan.from_game({}, snapshot(bag=bag), who="Hero", skills=lambda: [])
    assert rd.rows == [row("Arnebia", 10)] and rd.purse == 10 and not gaps.bag


def test_the_snapshot_is_left_as_it_was() -> None:
    snap = snapshot(bag=[row(CITY_STONE, 2)])
    before = copy.deepcopy(snap)
    tripplan.from_game({"vip": True}, snap, who="Hero", skills=lambda: ["Teleportation"])
    assert snap == before


def test_vip_comes_from_the_profile() -> None:
    assert tripplan.from_game({"vip": True}, snapshot(bag=[]), who="Hero", skills=lambda: [])[0].vip is True
    assert tripplan.from_game({}, snapshot(bag=[]), who="Hero", skills=lambda: [])[0].vip is False


def test_the_skills_become_the_places_they_list() -> None:
    rd, gaps = tripplan.from_game({}, snapshot(bag=[]), who="Hero", skills=lambda: ["Teleportation"])
    assert set(rd.spells) == {("Teleportation", p) for p in travel.SPELLS["Teleportation"]} and not gaps.skills


def test_the_places_learned_for_a_character_are_the_ones_its_trips_use() -> None:
    def learned(data: dict[str, Any]) -> bool:
        data["Hero"] = {"Teleportation": ["sunset square"]}
        return True
    jsonio.update_object(teleskill._path(), learned)  # pyright: ignore[reportPrivateUsage]
    mine, _gaps = tripplan.from_game({}, snapshot(bag=[]), who="Hero", skills=lambda: ["Teleportation"])
    other, _gaps = tripplan.from_game({}, snapshot(bag=[]), who="Bob", skills=lambda: ["Teleportation"])
    assert mine.spells == (("Teleportation", "sunset square"),)
    assert len(other.spells) == len(travel.SPELLS["Teleportation"])


def test_the_skills_are_not_read_when_the_profile_switches_them_off() -> None:
    rd, gaps = tripplan.from_game({"use_teleport_skills": False}, snapshot(bag=[]), who="Hero",
                                  skills=lambda: pytest.fail("the skills were read"))
    assert rd.spells == () and not gaps.skills


def classes(teleports: bool) -> list[str]:
    """The classes of the skill data that have a teleport skill (or have none)."""
    return [c for c, rows in combat.knowledge().items() if any(s["name"] in travel.SPELLS for s in rows) == teleports]


@pytest.mark.parametrize("cls", classes(False))
def test_the_skills_are_not_read_for_a_class_that_has_none(cls: str) -> None:
    rd, gaps = tripplan.from_game({"scan": {"class": cls}}, snapshot(bag=[]), who="Hero",
                                  skills=lambda: pytest.fail("the skills were read"))
    assert rd.spells == () and not gaps.skills
    assert not teleskill.could_teleport({"scan": {"class": cls}})
    assert not account_of({"use_teleport_skills": False, "scan": {"class": cls}}, []).skills_off


def test_the_classes_with_a_teleport_skill_are_read() -> None:
    casters = classes(True)
    assert casters and classes(False), "the skill data lists the teleport skills under some classes only"
    for cls in casters:
        assert teleskill.could_teleport({"scan": {"class": cls}})
        assert account_of({"use_teleport_skills": False, "scan": {"class": cls}}, []).skills_off
    assert teleskill.could_teleport({}) and teleskill.could_teleport({"scan": {}})
    assert teleskill.could_teleport({"scan": {"class": "Nonexistent Class"}})            # not known: read
    assert teleskill.could_teleport({"scan": {"class": 5}}) and teleskill.could_teleport({"scan": "odd"})
    assert teleskill.could_teleport(None)


def test_skills_that_cannot_be_read_are_a_gap_and_a_plan_without_them() -> None:
    rd, gaps = tripplan.from_game({}, snapshot(bag=[]), who="Hero", skills=lambda: None)
    assert rd.spells == () and gaps.skills
    rd, gaps = tripplan.from_game({}, snapshot(bag=[]), who="Hero", skills=None)         # no way to read them
    assert rd.spells == () and gaps.skills


def test_the_last_scan_stands_in_when_the_game_cannot_be_asked() -> None:
    scan = {"skills": ["Fireball", "Teleportation"], "class": "Mage"}
    rd, gaps = tripplan.from_game({"scan": scan}, snapshot(bag=[]), who="Hero", skills=lambda: None)
    assert {s for s, _p in rd.spells} == {"Teleportation"} and not gaps.skills
    rd, gaps = tripplan.from_game({"scan": {"skills": ["Fireball"], "class": "Mage"}}, snapshot(bag=[]), who="Hero",
                                  skills=lambda: None)
    assert rd.spells == () and not gaps.skills                                          # a scan that lists none: none
    rd, gaps = tripplan.from_game({"scan": {"skills": "odd"}}, snapshot(bag=[]), who="Hero", skills=lambda: None)
    assert gaps.skills                                                                   # a scan of another shape: no say


@pytest.mark.parametrize("scan", [{"skills": [], "class": None}, {"skills": []}, {"skills": [], "class": ""}],
                         ids=["no class read", "no class key", "empty class"])
def test_a_scan_whose_own_reading_failed_does_not_say_there_is_no_teleport_skill(scan: dict[str, Any]) -> None:
    """scan.scan stores an empty skill list and no class when its `mem skills` read failed: that is no
    knowledge of the character's skills, so the route says they couldn't be read."""
    rd, gaps = tripplan.from_game({"scan": scan}, snapshot(bag=[]), who="Hero", skills=lambda: None)
    assert rd.spells == () and gaps.skills
    rd, gaps = tripplan.from_game({"scan": scan}, snapshot(bag=[]), who="Hero", skills=None)
    assert rd.spells == () and gaps.skills


def test_a_scan_with_skills_but_no_known_class_still_stands_in() -> None:
    """A class the skill data doesn't have: the scan listed skills, so it knows what was learned."""
    scan = {"skills": ["Teleportation"], "class": None}
    rd, gaps = tripplan.from_game({"scan": scan}, snapshot(bag=[]), who="Hero", skills=lambda: None)
    assert {s for s, _p in rd.spells} == {"Teleportation"} and not gaps.skills


def test_the_game_wins_over_the_scan() -> None:
    scan = {"skills": ["Teleportation"]}
    rd, _gaps = tripplan.from_game({"scan": scan}, snapshot(bag=[]), who="Hero", skills=lambda: [])
    assert rd.spells == ()


def test_learned_places_that_cannot_be_read_are_a_gap(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(p: object, who: str, have: object) -> list[Any]:
        raise OSError("disk")
    monkeypatch.setattr(teleskill, "options_for", broken)
    monkeypatch.delenv(errors.TESTING_ENV, raising=False)        # as players run it: carried on, not raised
    rd, gaps = tripplan.from_game({}, snapshot(bag=[]), who="Hero", skills=lambda: ["Teleportation"])
    assert rd.spells == () and gaps.skills


# ================================================================ the skills of a game, read on a short link of its own
class Link:
    """A pretend AgentLink: answers by line, or fails."""

    made: list[dict[str, Any]] = []

    def __init__(self, answers: dict[str, Any] | None = None, fail: Exception | None = None, **opened: Any) -> None:
        self.answers, self.fail, self.opened = answers or {}, fail, opened
        self.asked: list[str] = []

    def json(self, line: str) -> Any:
        self.asked.append(line)
        if self.fail:
            raise self.fail
        answer = self.answers.get(line, {"error": "unknown"})
        if isinstance(answer, Exception):
            raise answer
        return answer

    def send(self, line: str) -> str:
        return "ok"

    def __enter__(self) -> Link:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def using(monkeypatch: pytest.MonkeyPatch, link: Link | Exception) -> list[dict[str, Any]]:
    opened: list[dict[str, Any]] = []

    def make(pid: int | None = None, run_dir: str | None = None, timeout: float = 10.0) -> Link:
        opened.append({"pid": pid, "timeout": timeout})
        if isinstance(link, Exception):
            raise link
        return link
    monkeypatch.setattr(tripplan, "AgentLink", make)
    return opened


def test_the_game_s_skills_are_read_on_a_short_link(monkeypatch: pytest.MonkeyPatch) -> None:
    link = Link({"mem skills": {"combat": [{"name": "Fireball"}, {"name": "Elven Teleportation"}]}})
    opened = using(monkeypatch, link)
    assert tripplan.game_skills(42) == ["Elven Teleportation"]
    assert opened == [{"pid": 42, "timeout": 1.5}] and link.asked == ["mem skills"]


def test_a_character_with_no_teleport_skill_reads_as_none_not_as_unread(monkeypatch: pytest.MonkeyPatch) -> None:
    using(monkeypatch, Link({"mem skills": {"combat": [{"name": "Fireball"}]}}))
    assert tripplan.game_skills(42) == []


@pytest.mark.parametrize("failure", [AgentError("no_game"), AgentError("refused"), OSError("refused"),
                                     TimeoutError("timed out"), ValueError("bad")])
def test_game_skills_never_raises(failure: Exception, monkeypatch: pytest.MonkeyPatch) -> None:
    using(monkeypatch, failure)
    assert tripplan.game_skills(42) is None
    using(monkeypatch, Link(fail=failure))
    assert tripplan.game_skills(42) is None


@pytest.mark.parametrize("answer", [{"error": "unknown section"}, "text", None, [], {"combat": "x"}, {"combat": None}])
def test_an_answer_that_is_no_skills_list_is_unread(answer: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    using(monkeypatch, Link({"mem skills": answer}))
    assert tripplan.game_skills(42) is None


def test_the_listed_skills_are_the_teleport_ones_in_the_order_of_the_table() -> None:
    reply = {"combat": [{"name": "Elven Teleportation"}, {"name": "x"}, "odd", {"name": "Teleportation"}]}
    assert teleskill.listed(reply) == ["Teleportation", "Elven Teleportation"]
    assert teleskill.listed({"combat": []}) == []
    assert teleskill.listed({}) is None and teleskill.listed(None) is None and teleskill.listed([1]) is None


def test_the_lean_reading_is_a_game_without_its_bag(monkeypatch: pytest.MonkeyPatch) -> None:
    lean: dict[str, Any] = {"ok": True, "map": {"id": CENTRAL}, "self": {"name": "Hero", "id": 7, "x": 1, "y": 2}, "entities": []}
    link = Link({"mem state": lean, "server": {"chosen_server": 1}})
    opened = using(monkeypatch, link)
    got = tripplan.game_state(42)
    assert got and got["self"]["x"] == 1 and "bag" not in got and got["_server"] == "S1"
    assert opened == [{"pid": 42, "timeout": 1.5}]


@pytest.mark.parametrize("answer", [{"error": "nobag"}, {"ok": False}, {"ok": True, "map": {}}, {"ok": True, "self": {}},
                                    "text", None, []])
def test_a_lean_reading_that_is_not_a_game_is_none(answer: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    using(monkeypatch, Link({"mem state": answer}))
    assert tripplan.game_state(42) is None


@pytest.mark.parametrize("failure", [AgentError("no_game"), OSError("refused"), ValueError("bad")])
def test_game_state_never_raises(failure: Exception, monkeypatch: pytest.MonkeyPatch) -> None:
    using(monkeypatch, failure)
    assert tripplan.game_state(42) is None
    using(monkeypatch, Link(fail=failure))
    assert tripplan.game_state(42) is None


# ================================================================ what a route counted
def account_of(profile: dict[str, Any], rows: Sequence[dict[str, Any]] | None, how: tripplan.How = "planned",
               spells: Sequence[tuple[str, str]] = ()) -> tripplan.Account:
    rd = tripplan.Reading(rows=rows, spells=tuple(spells))
    return tripplan.account(profile, rd, how)


def test_a_ticked_stones_box_counts_the_stones_and_the_hearthstone() -> None:
    bag = [row(CITY_STONE, 2), row("Hearthstone", 1), row("Arnebia", 340)]
    got = account_of({"use_travel_items": True, "hearth_home": HOME}, bag)
    assert got.stones == ((CITY_STONE, 2),) and got.hearthstone == ("Hearthstone", 1) and got.purse == 340
    assert got.left_stones == () and got.left_hearthstone is None and not got.hearth_unknown


def test_an_unticked_stones_box_leaves_them_out_and_says_so() -> None:
    bag = [row(CITY_STONE, 2), row("Hearthstone", 1)]
    got = account_of({"hearth_home": HOME}, bag)
    assert got.stones == () and got.hearthstone is None
    assert got.left_stones == ((CITY_STONE, 2),) and got.left_hearthstone == ("Hearthstone", 1)


def test_a_stone_at_zero_is_neither_counted_nor_left_out() -> None:
    bag = [row(CITY_STONE, 0), row(BLACK_GOLD, None), row("Sunset City Teleportation stone", "x")]
    for p in ({"use_travel_items": True}, {}):
        got = account_of(p, bag)
        assert got.stones == got.left_stones == () and got.hearthstone is None


def test_duplicate_rows_of_a_stone_are_counted_as_the_planner_sees_them() -> None:
    got = account_of({"use_travel_items": True}, [row(CITY_STONE, 2), row(CITY_STONE, 0), row(CITY_STONE, 3)])
    assert got.stones == ((CITY_STONE, 5),)


def test_a_hearthstone_held_but_not_placed_is_said() -> None:
    held_one = account_of({"use_travel_items": True}, [row("Hearthstone", 1)])
    assert held_one.hearth_unknown and held_one.hearthstone is None
    on_key = account_of({"use_travel_items": True, "hearthstone_key": "F5"}, [])
    assert on_key.hearth_unknown
    placed = account_of({"use_travel_items": True, "hearthstone_key": "F5", "hearth_home": HOME}, [])
    assert placed.hearthstone == ("Hearthstone", 0) and not placed.hearth_unknown
    nothing = account_of({"use_travel_items": True}, [])
    assert not nothing.hearth_unknown
    unticked = account_of({}, [row("Hearthstone", 1)])
    assert not unticked.hearth_unknown                                       # the box says no first


def test_the_hearthstone_is_counted_under_the_name_the_profile_gives_it() -> None:
    p = {"use_travel_items": True, "hearth_home": HOME, "hearthstone_item": "Home Stone"}
    got = account_of(p, [row("Home Stone", 1), row("Hearthstone", 1)])
    assert got.hearthstone == ("Home Stone", 1) and got.stones == ()


def test_the_purse_is_the_arnebia_in_the_bag_when_rides_are_allowed() -> None:
    assert account_of({}, [row("Arnebia", 340)]).purse == 340
    assert account_of({}, [row("Arnebia", 0)]).purse == 0                     # a purse that is empty: still told
    assert account_of({}, [row("arnebia", 100), row("Arnebia", 240)]).purse == 340
    assert account_of({}, [row("Stone", 1)]).purse is None                     # no Arnebia row: not known
    assert account_of({}, None).purse is None


def test_the_purse_decides_nothing_when_both_ride_boxes_are_unticked() -> None:
    both = {"use_transport": False, "use_airships": False}
    assert account_of(both, [row("Arnebia", 340)]).purse is None
    assert account_of({"use_transport": False}, [row("Arnebia", 340)]).purse == 340      # the airships still ride
    assert account_of({"use_airships": False}, [row("Arnebia", 340)]).purse == 340


def test_the_ride_boxes_that_are_unticked_are_told() -> None:
    got = account_of({"use_transport": False, "use_airships": False}, [])
    assert got.cable_cars_off and got.airships_off
    assert not account_of({}, []).cable_cars_off and not account_of({}, []).airships_off


def test_the_skills_counted_are_the_distinct_ones_of_the_reading() -> None:
    spells = [("Teleportation", "sunset square"), ("Teleportation", "moon square"), ("Elven Teleportation", "x")]
    assert account_of({}, [], spells=spells).skills == ("Teleportation", "Elven Teleportation")
    assert account_of({}, []).skills == ()


def test_an_unticked_skills_box_is_told_for_a_class_not_known_to_lack_the_skill() -> None:
    assert account_of({"use_teleport_skills": False}, []).skills_off
    assert not account_of({}, []).skills_off


@pytest.mark.parametrize("how", ["walked", "gang_exit"])
def test_a_way_that_weighed_nothing_counts_nothing(how: tripplan.How) -> None:
    bag = [row(CITY_STONE, 2), row("Hearthstone", 1), row("Arnebia", 340)]
    got = account_of({"use_travel_items": True, "hearth_home": HOME, "use_transport": False}, bag, how,
                     spells=[("Teleportation", "sunset square")])
    assert got == tripplan.Account(how)


# ================================================================ the preview is the trip
HOME_SQUARE = "giant rock square"
STONE_PROFILES: list[dict[str, Any]] = [
    {},
    {"use_travel_items": True},
    {"use_travel_items": True, "hearth_home": HOME_SQUARE},
    {"use_travel_items": True, "hearth_home": HOME_SQUARE, "hearthstone_item": STONE},
    {"use_travel_items": True, "hearth_home": HOME_SQUARE, "use_transport": False, "use_airships": False},
    {"use_airships": False},
    {"use_transport": False},
    {"vip": True},
    {"prefer_walking": True},
    {"prefer_walking": True, "use_travel_items": True, "hearth_home": HOME_SQUARE},
]
BAGS: list[list[dict[str, Any]]] = [
    [],
    [row("Hearthstone", 1)],
    [row(STONE, 1)],
    [row(CITY_STONE, 2)],
    [row(BLACK_GOLD, 1)],
    [row("Arnebia", 0)],
    [row("Arnebia", 500)],
    [row("Arnebia", 50000)],
    [row(CITY_STONE, 2), row(CITY_STONE, 0)],
    [row("Hearthstone", 1), row(CITY_STONE, 2), row("Arnebia", 340)],
]
# (where it starts, its goal): a far city by a ride, an airship-only land, a walk, a far place a stone shortens
STARTS: list[tuple[int, int, tuple[float, float]]] = [
    (CENTRAL, MOON, SQUARE), (CENTRAL, MARIO, SQUARE), (CENTRAL, LOKI, SQUARE), (CENTRAL, TULIP, SQUARE),
    (FAR, CENTRAL, (float(travel._ports(FAR)[0]["x"]), float(travel._ports(FAR)[0]["y"]))),  # pyright: ignore[reportPrivateUsage]
]


def bot_route(profile: dict[str, Any], bag: list[dict[str, Any]], here: int, goal: int, at: tuple[float, float],
              skills: Sequence[str] | None = None) -> list[str] | None:
    """The route the bot's trip plans (None: it has no way)."""
    plan_legs: Any = TravelMixin._plan_legs        # pyright: ignore[reportPrivateUsage]
    try:
        return travel.describe(plan_legs(as_bot(Traveller(profile, bag, at, skills)), here, goal, None,
                                         tripplan.start_avoid(profile)))
    except (Stopped, NoWay):
        return None


def window_route(profile: dict[str, Any], bag: list[dict[str, Any]], here: int, goal: int, at: tuple[float, float],
                 skills: Sequence[str] | None = None) -> tuple[list[str] | None, str]:
    """The route "Show the route" gives for the same character (None: it says no way), and its whole text."""
    dlg, box = window(goal, profile, here=here, at=at, bag=copy.deepcopy(bag),
                      skills=(lambda: list(skills)) if skills is not None else (lambda: []))
    press_route(dlg)
    assert box.focused
    lines = lines_of(box.text)
    return (None if lines and lines[0].startswith("No way found") else lines), box.text


@pytest.mark.parametrize("here, goal, at", STARTS)
@pytest.mark.parametrize("bag", BAGS, ids=range(len(BAGS)))
@pytest.mark.parametrize("profile", STONE_PROFILES, ids=range(len(STONE_PROFILES)))
def test_the_preview_is_the_trip(profile: dict[str, Any], bag: list[dict[str, Any]], here: int, goal: int,
                                 at: tuple[float, float]) -> None:
    want = bot_route(profile, bag, here, goal, at)
    got, text = window_route(profile, bag, here, goal, at)
    assert got == want, text


@pytest.mark.parametrize("profile", [{}, {"use_transport": False, "use_airships": False},
                                     {"use_transport": False, "use_airships": False, "use_teleport_skills": False}])
@pytest.mark.parametrize("skills", [["Teleportation"], ["Elven Teleportation"], []])
@pytest.mark.parametrize("goal", [1061, 1121, 1561])
def test_the_preview_of_a_caster_is_the_trip(profile: dict[str, Any], skills: list[str], goal: int) -> None:
    at = (134.0, 200.0)
    assert window_route(profile, [], CENTRAL, goal, at, skills)[0] == bot_route(profile, [], CENTRAL, goal, at, skills)


def test_the_grid_makes_stones_matter() -> None:
    """Sanity of the grid above: a stone really changes the way somewhere in it, so equality means something."""
    p = {"use_travel_items": True, "hearth_home": HOME_SQUARE, "use_transport": False, "use_airships": False}
    port = travel._ports(FAR)[0]                                    # pyright: ignore[reportPrivateUsage]
    at = (float(port["x"]), float(port["y"]))
    with_stone = bot_route(p, [row("Hearthstone", 1)], FAR, CENTRAL, at)
    without = bot_route(p, [], FAR, CENTRAL, at)
    assert with_stone and without and with_stone != without
    assert window_route(p, [row("Hearthstone", 1)], FAR, CENTRAL, at)[0] == with_stone


def test_a_caster_s_route_starts_with_the_skill_in_the_preview_too() -> None:
    p = {"use_transport": False, "use_airships": False}
    got, text = window_route(p, [], CENTRAL, 1121, (134.0, 200.0), ["Teleportation"])
    assert got and "Teleportation to" in got[0], text
    assert "Teleportation" in text.split("Counted from your game: ")[1].split("\n")[0]


def test_the_shopping_planner_reads_the_same_inputs(monkeypatch: pytest.MonkeyPatch) -> None:
    """town._planner and the trip plan from one reading: the same bag, the same Arnebia, the same skills."""
    from unclefarmer.engine import teleshield, town
    # (no monsters where the skill is cast: what a missing shield changes is test_teleshield's)
    monkeypatch.setattr(teleshield, "monsters_at", returning(False))
    bag = [row("Hearthstone", 1), row(CITY_STONE, 1), row("Arnebia", 340)]
    p = {"use_travel_items": True, "hearth_home": HOME_SQUARE, "use_transport": False, "use_airships": False}
    port = travel._ports(FAR)[0]                                    # pyright: ignore[reportPrivateUsage]
    at = (float(port["x"]), float(port["y"]))
    who = Traveller(p, bag, at, ["Teleportation"])
    want = TravelMixin._plan_legs(as_bot(who), FAR, CENTRAL, None, tripplan.start_avoid(p))  # pyright: ignore[reportPrivateUsage]
    legs, _cost = town._planner(as_bot(who))(FAR, at, CENTRAL, None)  # pyright: ignore[reportPrivateUsage]
    assert legs == want
    assert reading_of(who).rows == bag and reading_of(who).purse == 340 and reading_of(who).spells


# ================================================================ the preview and "go" plan to the same place
class GoBot:
    """What go() and go_dungeon() reach for, recording the trip's goal."""

    def __init__(self) -> None:
        self.traveled: list[tuple[int, tuple[float, float] | None]] = []
        self.walk_only = False
        self.approached: list[str] = []
        self.talked: list[str] = []

    def log(self, text: str, speak: bool = False) -> None:
        pass

    def travel(self, dst: int | str, cell: tuple[float, float] | None = None) -> None:
        self.traveled.append((int(dst), cell))

    def approach(self, name: str, at: Any = None) -> dict[str, Any] | None:
        self.approached.append(name)
        return {"name": name}

    def talk(self, name: str, at: Any = None) -> bool:
        self.talked.append(name)
        return True

    def go(self, dst: int, cell: tuple[float, float] | None = None, npc: str | None = None, talk: bool = False) -> None:
        TravelMixin.go(as_kind(TravelMixin, self), dst, cell, npc, talk)

    def go_dungeon(self, entry: dict[str, Any], talk: bool = False) -> None:
        TravelMixin.go_dungeon(as_kind(TravelMixin, self), entry, talk)


def owns_a_swift_beast(b: object) -> list[dict[str, Any]]:
    return [{"kind": "swift"}]


def stop_after_the_trip(mid: int | str) -> object:
    raise RuntimeError("stop after the trip")


@pytest.fixture
def no_beasts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(beasts, "owned", owns_a_swift_beast)


ENTRIES: list[dict[str, Any]] = [
    {"name": "Gate", "map": TULIP, "at": [30, 40], "npc": "Guard"},
    {"name": "Cave", "map": CENTRAL, "spots": [[10, 10, "x"], [20, 20, "y"]]},
]


@pytest.mark.parametrize("entry", ENTRIES[:1])
def test_a_dungeon_with_a_known_entrance_is_planned_to_the_same_goal_as_the_trip(entry: dict[str, Any],
                                                                               no_beasts: None) -> None:
    bot = GoBot()
    bot.go_dungeon(entry)
    assert [bot.traveled[-1]] == [tripplan.entrance_goal(entry)] == [(entry["map"], None)]
    assert bot.approached == [entry["npc"]]


def test_a_dungeon_with_marked_entrances_is_planned_to_the_map_alone(no_beasts: None, monkeypatch: pytest.MonkeyPatch) -> None:
    entry = ENTRIES[1]
    bot = GoBot()
    monkeypatch.setattr(atlas, "model", stop_after_the_trip)
    with pytest.raises(RuntimeError):
        bot.go_dungeon(entry)
    assert bot.traveled == [tripplan.entrance_goal(entry)] == [(CENTRAL, None)]


def test_a_go_to_a_map_cell_is_planned_to_that_cell(no_beasts: None) -> None:
    bot = GoBot()
    bot.go(CENTRAL, (12.0, 13.0))
    assert bot.traveled == [(CENTRAL, tripplan.go_goal((12.0, 13.0), None))] == [(CENTRAL, (12.0, 13.0))]


def test_a_go_up_to_an_npc_is_planned_to_the_map(no_beasts: None) -> None:
    bot = GoBot()
    bot.go(TULIP, (12.0, 13.0), "Guard", talk=True)
    assert bot.traveled == [(TULIP, None)] and bot.approached == ["Guard"] and bot.talked == ["Guard"]


@pytest.mark.parametrize("entry", dungeons.entrances()[:25], ids=lambda e: str(e["name"]))
def test_every_known_entrance_is_planned_like_go_plans_it(entry: dict[str, Any], no_beasts: None,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """The window's goal for an entrance (route_goal) is the map and cell the walk's own trip plans to."""
    dlg, _box = window(entry["map"], {}, entry=entry)
    goal = walk.WalkDialog.route_goal(dlg)
    if not entry.get("at") and not entry.get("spots"):
        assert goal is None
        return
    assert goal is not None
    bot = GoBot()
    monkeypatch.setattr(atlas, "model", stop_after_the_trip)
    try:
        bot.go_dungeon(entry)
    except RuntimeError:
        pass
    assert bot.traveled == [(goal.map, goal.cell)]


# ================================================================ the key a run files its character under
def test_a_run_keeps_a_key_that_names_its_server_and_character_else_the_live_one() -> None:
    key = settings.character_profile
    hero = key("Hero", 7, "S1")
    assert settings.run_key(hero, hero) == hero
    assert settings.run_key(hero, key("Hero", 7)) == hero                      # the live key lost its server: kept
    assert settings.run_key(key("Hero", 7), hero) == hero                      # an id-only key: the live one
    assert settings.run_key("Hero", hero) == hero                              # a legacy name-only key
    assert settings.run_key(None, hero) == hero and settings.run_key("", key("Hero", 7)) == key("Hero", 7)
    assert settings.run_key(hero, key("Hero", 7, "S2")) == key("Hero", 7, "S2")     # another server: the live one
    assert settings.run_key(key("Bob", 8, "S1"), hero) == hero                 # another character
