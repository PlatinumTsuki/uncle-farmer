# pyright: reportPrivateUsage=false
"""Gathering after the review of 2026-12-11 (engine/gathering.py): Vitality looked at before paying
or setting out, a start the bot itself missed never held against the place, a gang's area never
given up for a start that brings nothing nor left before the bag is really full, everything that
says no to a gang's area read before a sale, what the gangs' areas are kept from day to day (their
level, an area a gang hasn't), the highest-level area first when asked, the visit of a run started
inside an area, and the area's own way out: its Teleportation circle."""

from __future__ import annotations

import math
import threading
from typing import Any

import pytest

from unclefarmer import travel
from unclefarmer.engine import chores, gathering
from unclefarmer.engine.bot import Stopped
from unclefarmer.engine.botparts.base import CONFIRM
from unclefarmer.engine.botparts.travel import TravelMixin
from conftest import Clock, as_bot, stand_in
from test_gathering import Entry, Game, gang_pages, own


@pytest.fixture
def day(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The chores' day list, in memory."""
    today: dict[str, Any] = {}
    monkeypatch.setattr(chores, "who", stand_in(chores.who, lambda b: "Hero"))
    monkeypatch.setattr(chores, "done_today", stand_in(chores.done_today, lambda name, day=None: dict(today)))

    def put(name: str | None, key: str, value: object, day: str | None = None) -> None:
        today[key] = value
    monkeypatch.setattr(chores, "put", stand_in(chores.put, put))
    return today


@pytest.fixture
def inner_hall(monkeypatch: pytest.MonkeyPatch) -> None:
    def into(b: Any) -> None:
        b.x, b.y = 41, 43
    monkeypatch.setattr(chores, "inner_hall", stand_in(chores.inner_hall, into))
    monkeypatch.setattr(gathering.crafting, "reachable_cell",
                        stand_in(gathering.crafting.reachable_cell, lambda b, cell: True))
    monkeypatch.setattr(gathering.crafting, "own_gang", stand_in(gathering.crafting.own_gang, lambda b: None))


def _cfg(**over: Any) -> dict[str, Any]:
    """Settings as a profile with these saved gives them (areas: what runs learnt, kept apart)."""
    profile: dict[str, Any] = {"gathering": {k: v for k, v in over.items() if k != "areas"}}
    if "areas" in over:
        profile[gathering.AREAS_KEY] = over["areas"]
    return gathering.config(profile)


# ---------------------------------------------------------------------------------------- the defaults
def test_a_new_profile_skips_areas_under_80_but_a_saved_setting_is_kept() -> None:
    assert gathering.config({})["gang_min_saturation"] == 80
    assert gathering.config({"gathering": {"gang_min_saturation": 0}})["gang_min_saturation"] == 0
    assert gathering.config({})["gang_prefer_level"] is False
    assert gathering.config({})["areas"] == {} and "areas" not in gathering.DEFAULTS
    # settings saved before the minimum existed (2026-11-18): they had 0, and keep it
    assert gathering.config({"gathering": {"gang": True, "minutes": 30}})["gang_min_saturation"] == 0
    assert gathering.config({"gathering": "broken"})["gang_min_saturation"] == 80


def test_what_runs_learn_is_kept_apart_from_the_players_settings() -> None:
    p: dict[str, Any] = {"gathering": {"gang_min_saturation": 50, "refused": {"old": 1}},
                         gathering.AREAS_KEY: {"|Fishing": {"level": 3, "seen": "2026-12-11"}},
                         gathering.REFUSED_KEY: {"new": 2}}
    cfg = gathering.config(p)
    assert cfg["refused"] == {"old": 1, "new": 2} and cfg["areas"] == p[gathering.AREAS_KEY]
    assert "areas" not in gathering.saved_settings(cfg)      # the window never writes them in "gathering"
    g = Game()
    g.p.update(p)
    gathering.refuse(as_bot(g), cfg, own(), 3)
    saved = g.saved[-1]
    assert saved["gathering"] == p["gathering"]               # the player's settings untouched
    assert saved[gathering.REFUSED_KEY] == {"old": 1, "new": 2, gathering.place_key(own()): 3}   # the old ones moved


def test_an_export_leaves_what_runs_learnt_behind() -> None:
    from unclefarmer import settings
    assert {gathering.AREAS_KEY, gathering.REFUSED_KEY} <= settings.CHARACTER_SPECIFIC_PROFILE_KEYS


# ---------------------------------------------------------------------------------------- starting
def test_a_start_the_bot_itself_missed_is_never_the_place_refusing() -> None:
    g = Game(vitality=20)
    g.panel_cursor = lambda panel, index, size: False      # type: ignore[method-assign]  # the panel never reached
    p = dict(own(), source="mine", label="north bank")
    g.x, g.y = 186.0, 205.0
    assert gathering.gather_here(as_bot(g), _cfg(), "Fishing", p, None) == "unstarted"
    assert g.starts == 0


def test_outside_an_unstarted_skill_stops_without_noting_the_place(monkeypatch: pytest.MonkeyPatch,
                                                                    day: dict[str, Any]) -> None:
    g = Game(map_id=1041, vitality=20)
    g.panel_cursor = lambda panel, index, size: False      # type: ignore[method-assign]
    cfg = _cfg(gang=False, known_places=False, places=[own(name="north bank")])
    notes = gathering.run(as_bot(g), cfg)
    assert cfg["refused"] == {} and not g.saved             # nothing held against the place
    assert any("Profession skills panel" in n for n in notes)
    assert g.travelled == [(1561, (186, 205))]              # one place tried, not every place in turn


def test_outside_a_place_that_never_casts_is_still_refused() -> None:
    g = Game(catches_on=False)
    p = dict(own(), source="mine", label="north bank")
    g.x, g.y = 186.0, 205.0
    assert gathering.gather_here(as_bot(g), _cfg(), "Fishing", p, None) == "refused"
    assert g.starts == gathering.STARTS


def test_in_a_gangs_area_a_start_that_brings_nothing_is_tried_again_until_its_end() -> None:
    g = Game(map_id=4222, catches_on=False)
    why = gathering.gather_here(as_bot(g), _cfg(), "Fishing", None, None)
    assert why == "stuck"                                    # never "refused": the half hour bought isn't left
    assert g.starts > 3 * gathering.STARTS
    gaps = [b - a for a, b in zip(g.started_at[gathering.STARTS:], g.started_at[gathering.STARTS + 1:])]
    assert gaps and min(gaps) >= gathering.RETRY_INSIDE      # slowly, not every few seconds
    assert sum("trying again every 30 seconds" in line for line in g.lines) == 1


def test_in_a_gangs_area_the_end_of_its_half_hour_is_still_seen() -> None:
    g = Game(map_id=4222, catches_on=False)
    real_sleep = g.sleep

    def sleep(s: float) -> None:
        real_sleep(s)
        if g.clock.now - g.started_at[0] > 100:
            g.mid = 1041                                     # the game put us out
    g.sleep = sleep                                          # type: ignore[method-assign]
    assert gathering.gather_here(as_bot(g), _cfg(), "Fishing", None, None) == "left"


# ---------------------------------------------------------------------------------------- the bag
def test_in_a_gangs_area_only_a_bag_at_its_whole_load_ends_it() -> None:
    g = Game(map_id=4222, vitality=30)
    g.p["bag_full_at"] = 90
    g.load = 9500                                            # past the farm's 90%, short of the game's limit
    assert gathering.gather_here(as_bot(g), _cfg(), "Fishing", None, None) == "vitality"
    g = Game(map_id=4222, vitality=30)
    g.load = 10000
    assert gathering.gather_here(as_bot(g), _cfg(), "Fishing", None, None) == "full"
    g = Game(vitality=30)                                    # outside: the farm's mark, as before
    g.p["bag_full_at"] = 90
    g.load = 9500
    p = dict(own(), source="mine", label="north bank")
    g.x, g.y = 186.0, 205.0
    assert gathering.gather_here(as_bot(g), _cfg(), "Fishing", p, None) == "full"


def test_the_game_saying_overweight_ends_it_inside_too() -> None:
    g = Game(map_id=4222, vitality=30)
    g.said.append((g.ms() + 5, "overweight"))
    assert gathering.gather_here(as_bot(g), _cfg(), "Fishing", None, None) == "full"


# ---------------------------------------------------------------------------------------- Vitality
def _no_area(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    walked: list[str] = []
    monkeypatch.setattr(gathering, "gang_area", stand_in(
        gathering.gang_area, lambda b, cfg, skill, check_only=False, gang="": walked.append(gang) or (False, "read", False)))
    return walked


def _sales(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    sold: list[str] = []
    monkeypatch.setattr(gathering, "_sell", stand_in(gathering._sell, lambda b, cfg, skill: sold.append(skill) or 0))
    monkeypatch.setattr(gathering, "_holding", stand_in(gathering._holding, lambda b, skill: True))
    return sold


def test_no_gangs_area_is_bought_with_no_vitality_left(monkeypatch: pytest.MonkeyPatch, day: dict[str, Any]) -> None:
    walked, sold = _no_area(monkeypatch), _sales(monkeypatch)
    g = Game(map_id=1041, vitality=0)
    notes: list[str] = []
    assert gathering._gang_round(as_bot(g), _cfg(), "Fishing", None, notes) == "vitality"
    assert walked == [] and sold == []                       # no walk, no sale first
    assert gathering.gang_done_today(as_bot(g)) is None      # the day's entry is kept for tomorrow's... today's reset


def test_too_little_vitality_for_a_half_hour_is_said_but_the_area_is_still_used(
        monkeypatch: pytest.MonkeyPatch, day: dict[str, Any]) -> None:
    walked = _no_area(monkeypatch)
    _sales(monkeypatch)
    g = Game(map_id=1041, vitality=40)
    gathering._gang_round(as_bot(g), _cfg(), "Fishing", None, [])
    assert walked == [""]
    assert any("not enough for the whole half hour" in line for line in g.lines)


def test_a_sheet_without_vitality_is_no_reason_to_stay_home(monkeypatch: pytest.MonkeyPatch, day: dict[str, Any]) -> None:
    walked = _no_area(monkeypatch)
    _sales(monkeypatch)
    g = Game(map_id=1041, vitality=0)
    g.refresh_sheet = lambda force=False: {"load": 100, "maxload": 10000}    # type: ignore[method-assign]
    gathering._gang_round(as_bot(g), _cfg(), "Fishing", None, [])
    assert walked == [""]


def test_nobody_sets_out_to_gather_outside_with_no_vitality(day: dict[str, Any]) -> None:
    g = Game(map_id=1041, vitality=0)
    notes = gathering.run(as_bot(g), _cfg(gang=False, known_places=False, places=[own(name="north bank")]))
    assert g.travelled == [] and "Vitality is used up for today" in notes
    assert not g.saved                                       # the place isn't held against anything


# ---------------------------------------------------------------------------------------- read before a sale
@pytest.mark.parametrize("note", ["dear", "thin", "missing", "no area"])
def test_what_already_says_no_is_read_before_any_sale(note: str, monkeypatch: pytest.MonkeyPatch,
                                                      day: dict[str, Any]) -> None:
    walked, sold = _no_area(monkeypatch), _sales(monkeypatch)
    cfg = _cfg(gang_fee_max=20000, gang_min_saturation=80)
    if note == "dear":
        day[gathering._dear_key("Friends", "Fishing")] = {"fee": 70000, "limit": 20000}
    elif note == "thin":
        day[gathering._thin_key("Friends", "Fishing")] = {"saturation": 4.7, "least": 80.0, "at": Game().clock.now}
    elif note == "missing":
        day[gathering._missing_key("Friends")] = gathering.MISSES
    else:
        cfg["areas"] = {gathering._area_key("Friends", "Fishing"): {"none": 2, "seen": gathering.daily.game_day()}}
    g = Game(map_id=1041)
    notes: list[str] = []
    assert gathering._gang_round(as_bot(g), cfg, "Fishing", None, notes, "Friends") == ""
    assert walked == [] and sold == [] and notes and notes[0].startswith("Friends: ")


def test_a_saturation_under_the_minimum_is_kept_for_the_day_until_the_minimum_changes(
        inner_hall: None, day: dict[str, Any]) -> None:
    g = Game(map_id=4004)
    gang_pages(g)                                            # saturation 99.9%
    cfg = _cfg(gang_min_saturation=100)
    entered, _about, over = gathering.gang_area(as_bot(g), cfg, "Fishing")
    assert not entered and not over
    said = gathering.too_thin_today(as_bot(g), cfg, "", "Fishing")
    assert said and "99.9" in said
    assert gathering.too_thin_today(as_bot(g), _cfg(gang_min_saturation=90), "", "Fishing") is None
    assert gathering.too_thin_today(as_bot(g), cfg, "Friends", "Fishing") is None


def test_a_gang_no_list_has_twice_is_left_for_the_day(monkeypatch: pytest.MonkeyPatch, day: dict[str, Any]) -> None:
    g = Game(map_id=1041)
    g.pages["Gang Entrance"] = [("Enter the Outer hall of the gang", None), ("Allied gangs", None), ("all gangs", None)]

    def visit(b: Game, role: str | None, name: str | None = None, candidates: object = None) -> None:
        b.page = "Gang Entrance"
    monkeypatch.setattr(gathering.town, "visit", visit)
    monkeypatch.setattr(gathering.crafting, "pick_at_entrance",
                        stand_in(gathering.crafting.pick_at_entrance, lambda b, gang: False))
    with pytest.raises(Stopped, match="no gang called Nobody"):
        gathering._into_gang(as_bot(g), "Nobody")
    with pytest.raises(Stopped):
        gathering._into_gang(as_bot(g), "Nobody")            # the same run again: counted once a run
    assert gathering.missing_today(as_bot(g), "Nobody") is None
    g2 = Game(map_id=1041)                                    # the next run
    g2.pages = g.pages
    with pytest.raises(Stopped):
        gathering._into_gang(as_bot(g2), "Nobody")
    said = gathering.missing_today(as_bot(g2), "nobody  ")               # (names: case and spaces aside)
    assert said and "no gang called nobody" in said
    assert gathering.missing_today(as_bot(g), "") is None


def test_a_gang_entrance_menu_that_never_came_is_no_missing_gang(monkeypatch: pytest.MonkeyPatch,
                                                                 day: dict[str, Any]) -> None:
    g = Game(map_id=1041)
    def visit(b: Game, role: str | None, name: str | None = None, candidates: object = None) -> None:
        return None                                          # the Gang Entrance's menu never came
    monkeypatch.setattr(gathering.town, "visit", visit)
    monkeypatch.setattr(gathering.crafting, "pick_at_entrance",
                        stand_in(gathering.crafting.pick_at_entrance, lambda b, gang: False))
    for _i in range(3):
        with pytest.raises(Stopped):
            gathering._into_gang(as_bot(g), "Friends")
    assert gathering.missing_today(as_bot(g), "Friends") is None and day == {}


# ---------------------------------------------------------------------------------------- kept from day to day
def test_an_areas_level_is_kept_in_the_profile(inner_hall: None, day: dict[str, Any]) -> None:
    g = Game(map_id=4004)
    gang_pages(g)
    cfg = _cfg(gang_min_saturation=0)
    gathering.gang_area(as_bot(g), cfg, "Fishing", check_only=True)
    row = gathering.known_area(cfg, "", "Fishing")
    assert row is not None and row["level"] == 3
    assert g.saved and g.saved[-1][gathering.AREAS_KEY] == cfg["areas"]
    assert "gathering" not in g.saved[-1]                     # the player's settings aren't written
    saves = len(g.saved)
    gathering.gang_area(as_bot(g), cfg, "Fishing", check_only=True)
    assert len(g.saved) == saves                             # read the same: not saved again


def test_a_gang_seen_without_the_area_on_two_days_is_left_for_a_few_days(inner_hall: None, day: dict[str, Any],
                                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    import datetime as dt
    first = dt.date(2026, 12, 11)
    today = {"day": first.isoformat()}

    def game_day(now: object = None) -> str:
        return today["day"]
    monkeypatch.setattr(gathering.daily, "game_day", game_day)
    cfg = _cfg()

    def look() -> None:
        g = Game(map_id=4004)
        g.x, g.y = 40, 40
        entered, _about, over = gathering.gang_area(as_bot(g), cfg, "Mining", check_only=True)
        assert not entered and over
    look()
    look()                                       # a Check only and a run the same day: one day's sighting
    assert gathering.no_area(cfg, "", "Mining") is None                  # once is no proof
    today["day"] = (first + dt.timedelta(days=1)).isoformat()
    look()
    said = gathering.no_area(cfg, "", "Mining")
    assert said and "Mining Area Entrance" in said
    assert gathering.no_area(cfg, "", "Fishing") is None
    today["day"] = (first + dt.timedelta(days=1 + gathering.RECHECK_DAYS)).isoformat()
    assert gathering.no_area(cfg, "", "Mining") is None                  # looked at again after a while


def test_a_broken_areas_entry_reads_as_nothing_known() -> None:
    cases: list[object] = ["x", [], {"|Fishing": "x"}, {"|Fishing": {"level": 3, "seen": "never"}}]
    for broken in cases:
        assert gathering.known_area(_cfg(areas=broken), "", "Fishing") is None


# ---------------------------------------------------------------------------------------- the highest level first
def test_the_highest_level_area_comes_first_when_asked(monkeypatch: pytest.MonkeyPatch, day: dict[str, Any]) -> None:
    today = gathering.daily.game_day()
    cfg = _cfg(gang_prefer_level=True, gangs=["", "Friends", "Allies", "Others"], outside=False, areas={
        "friends|Fishing": {"level": 2, "seen": today}, "allies|Fishing": {"level": 5, "seen": today},
        "others|Fishing": {"level": 2, "seen": today}})
    read: list[str] = []

    def check(b: Any, cfg: dict[str, Any], skill: str, check_only: bool = False, gang: str = "",
              note: bool | None = None) -> tuple[bool, str, bool]:
        assert check_only and note                           # read for the order: a low saturation is kept
        read.append(gang)
        gathering._learn_area(b, cfg, gang, skill, {"level": 4})
        return False, "read", False
    monkeypatch.setattr(gathering, "gang_area", stand_in(gathering.gang_area, check))
    g = Game(map_id=1041)
    order = gathering._by_level(as_bot(g), cfg, "Fishing", gathering.gangs(cfg))
    assert read == [""]                                      # only the gang whose level wasn't known
    assert order == ["Allies", "", "Friends", "Others"]      # a tie keeps the list's order
    assert any("highest level first" in line for line in g.lines)


def test_the_lists_order_is_kept_unless_asked(monkeypatch: pytest.MonkeyPatch, day: dict[str, Any]) -> None:
    rounds: list[str] = []
    monkeypatch.setattr(gathering, "_gang_round", stand_in(
        gathering._gang_round, lambda b, cfg, skill, end_at, notes, gang="": rounds.append(gang) or ""))
    monkeypatch.setattr(gathering, "_by_level", stand_in(gathering._by_level, lambda b, cfg, skill, planned: planned[::-1]))
    monkeypatch.setattr(gathering.crafting, "is_gangless", stand_in(gathering.crafting.is_gangless, lambda b: False))
    g = Game(map_id=1041)
    gathering.run(as_bot(g), _cfg(gangs=["", "Friends"], outside=False))
    assert rounds == ["", "Friends"]
    rounds.clear()
    gathering.run(as_bot(g), _cfg(gangs=["", "Friends"], outside=False, gang_prefer_level=True))
    assert rounds == ["Friends", ""]


def test_no_levels_are_read_with_no_vitality_or_a_single_gang(monkeypatch: pytest.MonkeyPatch,
                                                                day: dict[str, Any]) -> None:
    ordered: list[list[str]] = []
    monkeypatch.setattr(gathering, "_by_level", stand_in(
        gathering._by_level, lambda b, cfg, skill, planned: ordered.append(planned) or planned))
    monkeypatch.setattr(gathering, "_gang_round", stand_in(
        gathering._gang_round, lambda b, cfg, skill, end_at, notes, gang="": ""))
    monkeypatch.setattr(gathering.crafting, "is_gangless", stand_in(gathering.crafting.is_gangless, lambda b: False))
    gathering.run(as_bot(Game(map_id=1041, vitality=0)), _cfg(gangs=["", "Friends"], outside=False, gang_prefer_level=True))
    gathering.run(as_bot(Game(map_id=1041)), _cfg(gangs=["Friends"], outside=False, gang_prefer_level=True))
    assert ordered == []


# ---------------------------------------------------------------------------------------- a run started inside
def _in_area(g: Game, name: str) -> None:
    snap = g.snap
    g.snap = lambda: dict(snap(), map={"id": g.mid, "name": name})      # type: ignore[method-assign]


def test_the_area_a_run_starts_in_names_its_gang(monkeypatch: pytest.MonkeyPatch, day: dict[str, Any]) -> None:
    g = Game(map_id=4201)
    _in_area(g, "Riverband industrial mine valley")
    assert gathering._area_gang(as_bot(g)) == "Riverband"
    monkeypatch.setattr(gathering.crafting, "own_gang", stand_in(gathering.crafting.own_gang, lambda b: "Riverband"))
    gathering._mark_area_we_are_in(as_bot(g), _cfg(gangs=["", "riverband", "Friends"]))
    assert gathering.gang_done_today(as_bot(g), "") and gathering.gang_done_today(as_bot(g), "riverband")
    assert gathering.gang_done_today(as_bot(g), "Friends") is None


@pytest.mark.parametrize("name", ["industrial mine valley", "", "Somewhere else"])
def test_an_areas_name_without_a_gang_marks_nothing(name: str, monkeypatch: pytest.MonkeyPatch,
                                                    day: dict[str, Any]) -> None:
    g = Game(map_id=4201)
    _in_area(g, name)
    monkeypatch.setattr(gathering.crafting, "own_gang", stand_in(gathering.crafting.own_gang, lambda b: "Riverband"))
    assert gathering._area_gang(as_bot(g)) is None
    gathering._mark_area_we_are_in(as_bot(g), _cfg())
    assert day == {}


def test_another_gangs_area_we_started_in_is_not_taken_for_ours(monkeypatch: pytest.MonkeyPatch,
                                                                day: dict[str, Any]) -> None:
    g = Game(map_id=4201)
    _in_area(g, "Northwind industrial mine valley")
    monkeypatch.setattr(gathering.crafting, "own_gang", stand_in(gathering.crafting.own_gang, lambda b: "Riverband"))
    gathering._mark_area_we_are_in(as_bot(g), _cfg(gangs=["", "Northwind"]))
    assert gathering.gang_done_today(as_bot(g), "") is None
    assert gathering.gang_done_today(as_bot(g), "Northwind")


# ---------------------------------------------------------------------------------------- our own outer hall
def test_in_our_own_outer_hall_the_areas_entrance_there_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    went: list[str] = []
    monkeypatch.setattr(chores, "inner_hall", stand_in(chores.inner_hall, lambda b: went.append("inner")))
    monkeypatch.setattr(gathering.crafting, "base_gang", stand_in(gathering.crafting.base_gang, lambda b: "Riverband"))
    monkeypatch.setattr(gathering.crafting, "own_gang", stand_in(gathering.crafting.own_gang, lambda b: "riverband"))
    g = Game(map_id=4001)
    gathering._into_gang(as_bot(g), "")
    assert went == []
    monkeypatch.setattr(gathering.crafting, "own_gang", stand_in(gathering.crafting.own_gang, lambda b: None))
    gathering._into_gang(as_bot(g), "")                     # not known to be ours: the inner hall, as ever
    assert went == ["inner"]
    monkeypatch.setattr(gathering.crafting, "own_gang", stand_in(gathering.crafting.own_gang, lambda b: "Brightfall"))
    gathering._into_gang(as_bot(g), "")                     # an ally's base: ours is elsewhere
    assert went == ["inner", "inner"]


# ---------------------------------------------------------------------------------------- after the review
def test_a_walk_that_didnt_reach_the_spots_is_no_missing_area(inner_hall: None, day: dict[str, Any]) -> None:
    g = Game(map_id=4004)
    g.x, g.y = 40, 40
    g.walk_to = lambda cell, map_change=False, near=None: "stuck"     # type: ignore[method-assign]  # never moves
    cfg = _cfg()
    entered, about, over = gathering.gang_area(as_bot(g), cfg, "Mining")
    assert not entered and not over and "all over the hall" in about
    assert cfg["areas"] == {} and not g.saved                # nothing counted against the gang


def test_a_spot_that_cant_be_walked_to_is_no_missing_area(monkeypatch: pytest.MonkeyPatch, day: dict[str, Any]) -> None:
    monkeypatch.setattr(chores, "inner_hall", stand_in(chores.inner_hall, lambda b: None))
    monkeypatch.setattr(gathering.crafting, "reachable_cell",
                        stand_in(gathering.crafting.reachable_cell, lambda b, cell: tuple(cell) == (2, 40)))
    monkeypatch.setattr(gathering.crafting, "own_gang", stand_in(gathering.crafting.own_gang, lambda b: None))
    g = Game(map_id=4004)
    g.x, g.y = 40, 41
    cfg = _cfg()
    _entered, _about, over = gathering.gang_area(as_bot(g), cfg, "Mining")
    assert not over and cfg["areas"] == {}


def test_a_low_saturation_is_left_two_hours_and_a_check_notes_nothing(inner_hall: None, day: dict[str, Any]) -> None:
    g = Game(map_id=4004)
    gang_pages(g)                                            # 99.9%
    cfg = _cfg(gang_min_saturation=100)
    gathering.gang_area(as_bot(g), cfg, "Fishing", check_only=True)
    assert day == {}                                         # a Check only changes nothing a run does
    gathering.gang_area(as_bot(g), cfg, "Fishing")
    assert gathering.too_thin_today(as_bot(g), cfg, "", "Fishing")
    g.clock.now += gathering.THIN_FOR
    assert gathering.too_thin_today(as_bot(g), cfg, "", "Fishing") is None     # it fills up again: read anew


def test_no_fee_is_spent_for_a_few_minutes_of_vitality(inner_hall: None, day: dict[str, Any]) -> None:
    g = Game(map_id=4004, vitality=5)
    gang_pages(g, fee=9000)
    entered, about, over = gathering.gang_area(as_bot(g), _cfg(gang_min_saturation=0), "Fishing")
    assert not entered and not over and g.mid == 4004 and "5 Vitality" in about
    g = Game(map_id=4004, vitality=5)
    gang_pages(g)                                            # free (our own gang): in, whatever is left
    entered, _about, _over = gathering.gang_area(as_bot(g), _cfg(gang_min_saturation=0), "Fishing")
    assert entered


def test_an_area_never_left_ends_the_run_with_its_notes(monkeypatch: pytest.MonkeyPatch, day: dict[str, Any]) -> None:
    g = Game(map_id=4222, vitality=30)
    g.load = 10000                                           # full: out, but the way out never takes us
    monkeypatch.setattr(g, "leave_instance", lambda: False)
    sold = _sales(monkeypatch)
    notes = gathering.run(as_bot(g), _cfg(gang=False, outside=False))
    assert any("45 minutes" in n for n in notes) and sold == []
    assert any(line.startswith("gathering finished") for line in g.lines)


def test_an_export_carries_no_refusals_even_old_ones(tmp_path: Any) -> None:
    from unclefarmer import settings
    profile: dict[str, Any] = {"gathering": {"gang": True, "refused": {"Fishing:1561:186,205": 3}},
                               gathering.REFUSED_KEY: {"x": 1}, gathering.AREAS_KEY: {"|Fishing": {"level": 3}}}
    settings._drop_character_specific(profile)
    assert profile == {"gathering": {"gang": True}}


def test_the_window_moves_old_refusals_to_their_own_key(monkeypatch: pytest.MonkeyPatch) -> None:
    import wx
    from unclefarmer import settings
    from unclefarmer.gui.gathering import GatheringDialog

    p = settings.load_profile("Hero")
    p["gathering"] = {"gang": True, "refused": {"Fishing:1561:186,205": 3}}
    settings.save_profile("Hero", p)
    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    dlg = GatheringDialog(frame, "Hero", lambda: None)
    try:
        def end(code: int) -> None:
            return None
        monkeypatch.setattr(dlg, "EndModal", end)
        dlg.done(wx.ID_OK)
        saved = settings.load_profile("Hero")
        assert "refused" not in saved["gathering"] and "areas" not in saved["gathering"]
        assert saved[gathering.REFUSED_KEY] == {"Fishing:1561:186,205": 3}
        assert saved["gathering"]["gang_min_saturation"] == 0             # (saved before the minimum existed)
    finally:
        dlg.Destroy()
        frame.Destroy()
        app.Yield()


def test_settings_that_arent_numbers_fall_back_to_the_defaults() -> None:
    cfg = gathering.config({"gathering": {"gang_min_saturation": "lots", "gang_fee_max": None, "above": "7",
                                          "free_load": float("nan")},
                            gathering.REFUSED_KEY: {"a": "x", "b": "2"}})
    assert cfg["gang_min_saturation"] == 80 and cfg["gang_fee_max"] == 20000
    assert cfg["above"] == 7 and cfg["free_load"] == 1000
    assert cfg["refused"] == {"a": -1, "b": 2}


def test_a_hall_that_cant_be_looked_at_whole_is_left_for_the_day_after_two_tries(
        inner_hall: None, day: dict[str, Any]) -> None:
    for n in range(1, gathering.MISSES + 1):
        g = Game(map_id=4004)
        g.x, g.y = 40, 40
        g.walk_to = lambda cell, map_change=False, near=None: "stuck"   # type: ignore[method-assign]
        _entered, _about, over = gathering.gang_area(as_bot(g), _cfg(), "Mining")
        assert over is (n >= gathering.MISSES)
    assert gathering.no_area(_cfg(), "", "Mining") is None              # never taken for a missing area


def test_a_fee_left_for_too_little_vitality_isnt_walked_to_again(inner_hall: None, day: dict[str, Any]) -> None:
    g = Game(map_id=4004, vitality=5)
    gang_pages(g, fee=9000)
    gathering.gang_area(as_bot(g), _cfg(gang_min_saturation=0), "Fishing")
    said = gathering.skip_today(as_bot(g), _cfg(), "", "Fishing")
    assert said and "9000" in said
    g.vitality = 60                                          # (a diamond refill)
    assert gathering.skip_today(as_bot(g), _cfg(), "", "Fishing") is None


def test_each_gather_of_a_script_counts_a_missing_gang_once(monkeypatch: pytest.MonkeyPatch,
                                                            day: dict[str, Any]) -> None:
    g = Game(map_id=1041)
    g.pages["Gang Entrance"] = [("all gangs", None)]

    def visit(b: Game, role: str | None, name: str | None = None, candidates: object = None) -> None:
        b.page = "Gang Entrance"
    monkeypatch.setattr(gathering.town, "visit", visit)
    monkeypatch.setattr(gathering.crafting, "pick_at_entrance",
                        stand_in(gathering.crafting.pick_at_entrance, lambda b, gang: False))
    monkeypatch.setattr(gathering.crafting, "is_gangless", stand_in(gathering.crafting.is_gangless, lambda b: False))
    cfg = _cfg(gangs=["Nobody"], outside=False)
    gathering.run(as_bot(g), cfg)
    gathering.run(as_bot(g), cfg)                            # the same bot: a script's second gather
    assert gathering.missing_today(as_bot(g), "Nobody")


def test_names_with_doubled_spaces_are_one_gang(day: dict[str, Any]) -> None:
    assert gathering.gangs(_cfg(gangs=["Red  Dragon", "red dragon", ""])) == ["Red Dragon", ""]
    assert gathering._gang_key("Red  Dragon") == gathering._gang_key("red dragon")
    assert gathering._dear_key("Red  Dragon", "Fishing") == gathering._dear_key("red dragon", "Fishing")


def test_herb_places_shown_by_a_player_go_by_their_level() -> None:
    found = gathering.places(_cfg(), "Collect Herbs")
    levels = {p["map"]: p["level"] for p in found}
    assert levels == {1601: 30, 1631: 60, 1661: 90}             # 60 and 90 as the player said (no map data there)
    assert (gathering.choose(found, 32, 3, _cfg()) or {}).get("map") == 1601
    assert (gathering.choose(found, 58, 3, _cfg()) or {}).get("map") == 1631
    assert (gathering.choose(found, 88, 3, _cfg()) or {}).get("map") == 1661
    fishing = {(p["map"], p["x"], p["y"]): p["level"] for p in gathering.places(_cfg(), "Fishing") if p["map"] == 1501}
    assert fishing == {(1501, 594, 30): 30, (1501, 9, 31): 30}  # the level-30 lake, by Giant rock and by Tulip


def test_among_places_alike_the_nearest_from_where_we_stand_is_taken() -> None:
    alike = [dict(own(map=1701, x=21, y=34), source="known", level=30, label="by No. 2"),
             dict(own(map=1701, x=379, y=34), source="known", level=30, label="by No. 3"),
             dict(own(map=1701, x=34, y=236), source="known", level=30, label="by No. 1"),
             dict(own(map=1561), source="known", level=20, label="lower")]
    costs = {"by No. 2": 900.0, "by No. 3": 120.0, "by No. 1": 400.0, "lower": 1.0}

    def trip(p: dict[str, Any]) -> float:
        return costs[p["label"]]
    assert (gathering.choose(alike, 30, 3, _cfg(), trip) or {}).get("label") == "by No. 3"
    assert (gathering.choose(alike, 30, 3, _cfg()) or {}).get("label") == "by No. 2"      # no trip: the list's order
    costs["by No. 3"] = math.inf                                                          # no way there: the next
    assert (gathering.choose(alike, 30, 3, _cfg(), trip) or {}).get("label") == "by No. 1"


def test_the_trip_cost_is_the_travel_plans_from_where_we_stand() -> None:
    g = Game(map_id=1041)
    g.x, g.y = 252.0, 187.0                                   # Giant rock City's square
    cost = gathering.trip_cost(as_bot(g))
    by_grc = cost(dict(own(map=1501, x=594, y=30)))
    by_tulip = cost(dict(own(map=1501, x=9, y=31)))
    assert by_grc < by_tulip < math.inf
    assert cost(dict(own(map=999999, x=1, y=1))) == math.inf  # a map with no way to it


# ---------------------------------------------------------------------------------------- the way out
def test_a_way_out_that_fails_is_waited_for_no_longer_than_the_longest_stay(monkeypatch: pytest.MonkeyPatch) -> None:
    g = Game(map_id=4222, vitality=30)
    g.load = 10000                                           # full: out
    monkeypatch.setattr(g, "leave_instance", lambda: False)
    with pytest.raises(Stopped, match="45 minutes"):
        gathering._inside(as_bot(g), _cfg(), "Fishing", None)


def test_a_way_out_that_works_takes_us_out_when_the_bag_is_full() -> None:
    g = Game(map_id=4222, vitality=30)
    g.load = 10000
    assert gathering._inside(as_bot(g), _cfg(), "Fishing", None) == "full"
    assert g.mid == 1041


class CircleBot(TravelMixin):
    """Just enough of the Bot for leave_instance in a gang's production area."""

    def __init__(self, circle: bool = True, confirm: bool = True, answers_after: int = 0, slow: int = 0) -> None:
        self._map = 4201
        self.clock = Clock()
        self.slow = slow                     # looks at the menu before the "are you sure?" shows
        self.talked_at: list[tuple[float, float] | None] = []
        self.p: dict[str, Any] = {"action_menu_key": "lctrl+enter"}
        self.lines: list[str] = []
        self.keys: list[str] = []
        self.page: str | None = None
        self.circle = circle
        self.confirm = confirm
        self.silent = answers_after          # asks that bring no menu first
        self.asked = 0
        self.modes = 0
        self.talk_problem: str | None = None
        self.stop_event = threading.Event()

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)

    def map_id(self) -> int:
        return self._map

    def me(self) -> dict[str, Any]:
        return {"x": 149.0, "y": 195.0, "hp": 100, "name": "Hero"}

    def snap(self) -> dict[str, Any]:
        return {"self": self.me(), "entities": []}

    def key(self, k: str, ms: int | None = None) -> None:
        self.keys.append(k)

    def close_dialogs(self) -> bool:
        self.page = None
        return True

    def set_modes(self) -> None:
        self.modes += 1

    def sleep(self, seconds: float) -> None:
        self.clock.sleep(seconds)

    def talk(self, name: str, at: tuple[float, float] | None = None, stand: tuple[float, float] | None = None) -> bool:
        assert name == travel.GANG_AREA_EXIT
        self.talked_at.append(at)
        if not self.circle:
            self.talk_problem = "not found"
            return False
        self.asked += 1
        if self.asked <= self.silent:
            self.talk_problem = "no answer"
            return False
        self.page = "circle"
        return True

    def _rows(self) -> list[Entry]:
        if self.page == "circle":
            return [("Return to Main mansion", "sure")]
        if self.page == "sure":
            return [("Are you sure you want to Return to Main mansion?", None), ("Confirm", "out"), ("cancel", None)]
        return []

    def dialog(self) -> dict[str, Any]:
        if self.page == "sure" and self.slow > 0:
            self.slow -= 1                   # the circle's menu still up: its question comes a moment later
            rows: list[Entry] = [("Return to Main mansion", "sure")]
            return {"open": 1, "top": {"rows": [[{"text": t}] for t, _a in rows]}}
        rows = self._rows()
        return {"open": 1 if rows else 0, "top": {"rows": [[{"text": t}] for t, _a in rows]} if rows else None}

    def wait_dialog(self, seconds: float = 3.0, want_open: bool = True) -> dict[str, Any] | None:
        d = self.dialog()
        return d if bool(d["open"]) == want_open else None

    def find_entry(self, top: dict[str, Any] | None, pattern: str) -> tuple[int, int] | None:
        import re
        for r, row in enumerate((top or {}).get("rows", [])):
            if re.search(pattern, row[0]["text"], re.I):
                return r, 0
        return None

    def choose(self, pattern: str, row: str | None = None, keys: bool = False) -> dict[str, Any] | None:
        import re
        for text, nxt in self._rows():
            if re.search(pattern, text, re.I):
                if nxt == "out" or (nxt == "sure" and not self.confirm):
                    self._map, self.page = 4001, None          # the base's outer hall, beside the entrance
                else:
                    self.page = nxt if isinstance(nxt, str) else None
                return {"text": text}
        return None

    def wait_map_change(self, mid: int, seconds: float, interruptible: bool = False) -> bool:
        return self._map != mid


def test_a_gangs_area_is_left_through_its_teleportation_circle() -> None:
    b = CircleBot()
    assert b.leave_instance() is True
    assert b.map_id() == 4001
    assert b.keys == []                                       # never the Action menu, which has no "leave" there
    assert b.modes == 1                                       # the target key back on enemies after talking


def test_a_slow_are_you_sure_is_waited_for_not_missed() -> None:
    b = CircleBot(slow=4)                    # the question shows ~0.8 s after the choice
    assert b.leave_instance() is True and b.map_id() == 4001 and b.asked == 1


def test_the_circle_is_walked_to_where_it_stands_on_a_known_area() -> None:
    b = CircleBot()
    b.leave_instance()
    assert b.talked_at == [travel.GANG_AREA_CIRCLES[4201]]


def test_a_circle_with_no_question_still_takes_us_out() -> None:
    b = CircleBot(confirm=False)
    assert b.leave_instance() is True and b.map_id() == 4001


def test_a_circle_whose_menu_didnt_come_is_asked_again() -> None:
    b = CircleBot(answers_after=2)
    assert b.leave_instance() is True and b.asked == 3


def test_no_circle_in_sight_is_no_way_out_and_no_action_menu() -> None:
    b = CircleBot(circle=False)
    assert b.leave_instance() is False
    assert b.map_id() == 4201 and b.keys == [] and b.modes == 1


def test_the_confirm_pattern_matches_the_circles_question() -> None:
    import re
    assert re.search(CONFIRM, "Confirm", re.I)
    assert re.search(travel.GANG_AREA_RETURN, "Return to Main mansion")
    assert all(m in travel.GANG_AREAS for m in (4201, 4211, 4221, 4223))


# ---------------------------------------------------------------------------------------- the window
def test_the_highest_level_box_is_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    import wx
    from unclefarmer.gui.gathering import GatheringDialog

    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    dlg = GatheringDialog(frame, "Hero", lambda: None)
    try:
        assert not dlg.prefer.GetValue()
        assert dlg.saturation.GetValue() == 80
        dlg.prefer.SetValue(True)
        def end(code: int) -> None:
            return None
        monkeypatch.setattr(dlg, "EndModal", end)
        dlg.done(wx.ID_OK)
        reopened = GatheringDialog(frame, "Hero", lambda: None)
        try:
            assert reopened.prefer.GetValue()
        finally:
            reopened.Destroy()
    finally:
        dlg.Destroy()
        frame.Destroy()
        app.Yield()
