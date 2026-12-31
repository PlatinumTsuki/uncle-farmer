"""One reading of the character's travel settings for every route: the walking window's "Show the
route" shows the route the walk takes, and a hearthstone named otherwise in the profile is a travel
item for the planner and for the leg that uses it. The window's route is the trip's own calculation over
what the game says: what it counted, what the settings left out, whose route it is."""

from __future__ import annotations

import copy
import os
import threading
from collections.abc import Callable, Iterator, Sequence
from types import MethodType, SimpleNamespace
from typing import Any

import pytest
import wx

from conftest import Clock, as_bot, as_kind, stand_in
from unclefarmer import dangerzones, settings, travel
from unclefarmer.engine import combat, teleskill, town, tripplan
from unclefarmer.engine.botparts.base import Stopped
from unclefarmer.engine.botparts.travel import TravelMixin, rides_too_high
from unclefarmer.gui import walk

CENTRAL = 1041                          # central plains, Giant Rock City
SQUARE = (200, 205)                     # its square
MOON = 1101                             # Moon City: a cable car and an airship from central plains
MARIO = 1021                            # an airship from central plains, or a walk
LOKI = 1162                             # only by airship


@pytest.fixture(autouse=True)
def fresh_plans() -> None:
    travel._plan_cache.clear()          # pyright: ignore[reportPrivateUsage]


class Box:
    """The route box of the walking window. It notes the threads that touched it: only the window's own may."""

    def __init__(self) -> None:
        self.text = ""
        self.focused = False
        self.threads: list[threading.Thread] = []

    def SetValue(self, text: str) -> None:
        self.threads.append(threading.current_thread())
        self.text = text

    def SetFocus(self) -> None:
        self.threads.append(threading.current_thread())
        self.focused = True


SPOKEN: list[str] = []                  # what the window said aloud (the screen reader)
SHOWN_ERRORS: list[str] = []            # the message boxes it opened
FOCUS_STAYS = [True]                    # the player is still on the button they pressed (False: they went elsewhere)
REAL_FOCUS_ON = walk.focus_on


def quiet_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """The window speaks into SPOKEN and opens its message boxes into SHOWN_ERRORS (nothing is said or shown)."""
    SPOKEN.clear()
    SHOWN_ERRORS.clear()
    FOCUS_STAYS[:] = [True]
    monkeypatch.setattr(walk.speech, "speak", stand_in(walk.speech.speak, lambda text, interrupt=False: SPOKEN.append(text) or True))
    monkeypatch.setattr(walk, "error", stand_in(walk.error, lambda parent, message, title=None: SHOWN_ERRORS.append(message)))
    monkeypatch.setattr(walk, "focus_on", stand_in(walk.focus_on, lambda *controls: FOCUS_STAYS[0]))


@pytest.fixture(autouse=True)
def screen_reader_and_boxes(monkeypatch: pytest.MonkeyPatch) -> None:
    quiet_window(monkeypatch)




NO_BAG = object()                       # a game reading with no "bag" in it at all


def no_skills() -> list[str]:
    """A skills reader for a character with no teleport skill."""
    return []


def having(*names: str) -> Callable[[], list[str] | None]:
    """A skills reader that lists these skills."""
    def read() -> list[str] | None:
        return list(names)
    return read


class Reader:
    """A skills reader that lists these skills and counts how often it was asked."""

    def __init__(self, *names: str) -> None:
        self.names = list(names)
        self.asked = 0

    def __call__(self) -> list[str] | None:
        self.asked += 1
        return list(self.names)


def unreadable() -> list[str] | None:
    """A skills reader that can't read the game."""
    return None


def never_read() -> list[str] | None:
    """A skills reader that must not be asked."""
    pytest.fail("the skills were read")


def at_once(work: Callable[[], Any], done: Callable[[Any, Exception | None], None]) -> None:
    """The window's in_background without the thread: work, then done, on the caller's thread (the real
    one's thread and hand-over are tested on their own)."""
    try:
        answer, failure = work(), None
    except Exception as e:
        answer, failure = None, e
    done(answer, failure)


def window(goal: int, profile: dict[str, Any], here: int = CENTRAL, sheet: dict[str, Any] | None = None, *,
           bag: Any = None, character: str | None = None, skills: Callable[[], list[str] | None] | None = None,
           state: Callable[[], dict[str, Any] | None] | None = None, at: tuple[float, float] = SQUARE,
           name: str = "Hero", entity: int = 7, server: str = "S1", reading: Any = None,
           cell: tuple[int, int] | None = None, entry: dict[str, Any] | None = None,
           talents: Callable[[], set[str] | None] | None = None,
           background: Callable[[Callable[[], Any], Callable[[Any, Exception | None], None]], None] | None = at_once
           ) -> tuple[walk.WalkDialog, Box]:
    """A walking window whose character (Hero, entity 7 on S1) stands at `at` on map `here` and chose map
    goal (or the dungeon entry), with the bag `bag` in the game's reading (NO_BAG: none in it). The methods of
    the real window that "Show the route" calls are the real ones, on this stand-in; its worker is `background`
    (None: the real thread, handed back by wx.CallAfter)."""
    box = Box()
    me: dict[str, Any] = {"x": at[0], "y": at[1], "name": name, "id": entity}
    if sheet is not None:
        me["sheet"] = sheet
    snap: dict[str, Any] = {"self": me, "map": {"id": here}, "_server": server}
    if bag is not NO_BAG:
        snap["bag"] = [] if bag is None else bag
    seen: Any = snap if reading is None else reading
    dlg = SimpleNamespace(
        goal=lambda: (goal, cell, entry.get("npc") if entry else None, "somewhere"), game=lambda: seen, profile=profile,
        route=box, character=character, read_skills=skills, read_state=state, read_talents=talents, skill_names=None,
        skills_of=None, read_rides=None,
        reading=None, queued=None, asked_from=None, IsBeingDeleted=lambda: False,
        on_dungeon_page=lambda: entry is not None, entrance=lambda: entry)
    for method in ("route_goal", "skills_now", "current_reading", "route_answer", "route_text", "start_route",
                   "show_route", "give_route") + (("goal",) if entry else ()) + (("in_background",) if background is None else ()):
        setattr(dlg, method, MethodType(getattr(walk.WalkDialog, method), dlg))     # (a dungeon page: the real goal)
    if background is not None:
        dlg.in_background = background
    return as_kind(walk.WalkDialog, dlg), box


def press_route(dlg: walk.WalkDialog) -> None:
    walk.WalkDialog.on_route(dlg, wx.CommandEvent())


NOTES = ("Counted from your game", "Not used, because", "The route doesn't use your hearthstone",
         "Your bag couldn't be read", "Your class's teleport skill couldn't be read", "Rides that need a higher level",
         "The character in the game now is", '"Walk whenever')


def lines_of(text: str) -> list[str]:
    """The route's own lines, without the notes under them."""
    return [line for line in text.split("\n") if not line.startswith(NOTES)]


def notes_of(text: str) -> list[str]:
    return [line for line in text.split("\n") if line.startswith(NOTES)]


def shown(goal: int, profile: dict[str, Any], **kw: Any) -> list[str]:
    """The route lines the window shows, without the notes under them."""
    dlg, box = window(goal, profile, **kw)
    press_route(dlg)
    assert box.focused
    return lines_of(box.text)


class Traveller:
    """What TravelMixin._plan_legs reads: where we are, the bag, the profile (and the skills it has learned)."""

    def __init__(self, profile: dict[str, Any], bag: list[dict[str, Any]] | None = None,
                 at: tuple[float, float] = SQUARE, skills: Sequence[str] | None = None) -> None:
        self.p: dict[str, Any] = dict(profile)
        self.vip_refused = False
        self.rows = bag or []
        self.at = at
        if skills is not None:
            self.__dict__["teleport_skills"] = list(skills)

    def me(self) -> dict[str, Any]:
        return {"x": self.at[0], "y": self.at[1]}

    def bag_rows(self) -> list[dict[str, Any]]:
        return self.rows


def taken(goal: int, profile: dict[str, Any]) -> list[str]:
    """What the bot's own trip is planned to be, as the window's lines read."""
    plan_legs: Any = TravelMixin._plan_legs        # pyright: ignore[reportPrivateUsage]
    return travel.describe(plan_legs(as_bot(Traveller(profile)), CENTRAL, goal, None, tripplan.start_avoid(profile)))


PROFILES: list[dict[str, Any]] = [
    {},
    {"use_airships": False},
    {"use_transport": False},
    {"use_transport": False, "use_airships": False},
    {"vip": True},
    {"prefer_walking": True},
    {"prefer_walking": True, "use_airships": True},
]


@pytest.mark.parametrize("goal", [MOON, MARIO, LOKI, 1081])
@pytest.mark.parametrize("profile", PROFILES)
def test_the_route_shown_is_the_route_the_bot_takes(goal: int, profile: dict[str, Any]) -> None:
    try:
        want = taken(goal, profile)
    except Stopped:                                 # no way with these switches: the window says so
        dlg, box = window(goal, profile)
        press_route(dlg)
        assert box.text.startswith("No way found")
        return
    assert shown(goal, profile) == want


def test_airships_off_leave_no_airship_in_the_route_shown() -> None:
    assert any("airship" in line for line in shown(MOON, {}))
    assert not any("airship" in line for line in shown(MOON, {"use_airships": False}))


def test_a_vip_route_shows_no_fare() -> None:
    assert any("arnebia" in line for line in shown(MOON, {}))
    assert not any("arnebia" in line for line in shown(MOON, {"vip": True}))


def test_walking_first_is_shown_walking() -> None:
    assert any("airship" in line for line in shown(MARIO, {}))
    assert not any("airship" in line or "cable car" in line for line in shown(MARIO, {"prefer_walking": True}))


def test_a_ride_above_the_character_s_level_is_left_out_of_the_route_shown() -> None:
    needs = {t["id"]: travel.ride_level(t) for t in travel.transports()}
    high = [i for i, level in needs.items() if level > 1]
    assert high, "the data has rides that need a level"
    legs = travel.plan_for_profile({}, CENTRAL, SQUARE, MOON, level=1)
    assert legs is not None and not any(leg["do"] == "npc" and leg["id"] in high for leg in legs)
    assert shown(MOON, {}, sheet={"level": 1, "age": 0}) == travel.describe(legs)


def test_a_route_with_no_settings_is_the_default_plan() -> None:
    """A window opened with no profile (nothing known of the character) plans as an unset profile does."""
    dlg, box = window(MOON, {})
    press_route(dlg)
    assert lines_of(box.text) \
        == travel.describe(travel.plan(CENTRAL, SQUARE, MOON, items=False) or [])


# ================================================================ a hearthstone with another name
FAR = 1101                              # Moon City: far from central plains' square on foot
HOME = "giant rock square"
STONE = "Home Stone"


def far_trip(profile: dict[str, Any], bag: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """_plan_legs from Moon City to central plains with no rides, so a stone is the shortest way."""
    plan_legs: Any = TravelMixin._plan_legs        # pyright: ignore[reportPrivateUsage]
    base = {"use_transport": False, "use_airships": False, "use_travel_items": True, "hearth_home": HOME}
    port = travel._ports(FAR)[0]                                    # pyright: ignore[reportPrivateUsage]
    who = Traveller({**base, **profile}, bag, at=(float(port["x"]), float(port["y"])))
    legs: list[dict[str, Any]] = plan_legs(as_bot(who), FAR, CENTRAL, None, set())
    return legs


def items_of(legs: list[dict[str, Any]]) -> list[str]:
    return [leg["item"] for leg in legs if leg["do"] == "item"]


def test_the_usual_hearthstone_is_planned_from_the_bag() -> None:
    """The setup of the next tests: from far away on foot the hearthstone is the way."""
    assert items_of(far_trip({}, [{"name": "Hearthstone", "count": 1}])) == ["Hearthstone"]


def test_a_hearthstone_with_another_name_is_planned_under_that_name() -> None:
    legs = far_trip({"hearthstone_item": STONE}, [{"name": STONE, "count": 1}])
    assert items_of(legs) == [STONE]


def test_another_name_is_not_the_usual_stone() -> None:
    """The bag holds the usual name but the profile asks for another, and the other way round."""
    assert items_of(far_trip({"hearthstone_item": STONE}, [{"name": "Hearthstone", "count": 1}])) == []
    assert items_of(far_trip({}, [{"name": STONE, "count": 1}])) == []


def test_the_name_is_matched_whatever_its_case_and_spaces() -> None:
    legs = far_trip({"hearthstone_item": "  home STONE "}, [{"name": STONE, "count": 1}])
    assert items_of(legs) == ["home STONE"]


def test_no_stone_in_the_bag_is_no_item_leg() -> None:
    assert items_of(far_trip({"hearthstone_item": STONE}, [])) == []
    assert items_of(far_trip({"hearthstone_item": STONE}, [{"name": STONE, "count": 0}])) == []


def test_a_hearthstone_on_a_key_needs_no_bag_row() -> None:
    legs = far_trip({"hearthstone_item": STONE, "hearthstone_key": "F5"}, [])
    assert items_of(legs) == [STONE]


def test_an_empty_name_is_the_usual_one() -> None:
    assert travel.hearth_name({"hearthstone_item": ""}) == "Hearthstone"
    assert travel.hearth_name({"hearthstone_item": "   "}) == "Hearthstone"
    assert travel.hearth_name({}) == "Hearthstone"
    assert travel.hearth_name(None) == "Hearthstone"
    assert travel.hearth_name({"hearthstone_item": " Home Stone "}) == STONE
    assert items_of(far_trip({"hearthstone_item": ""}, [{"name": "Hearthstone", "count": 1}])) == ["Hearthstone"]


def test_stones_stay_out_of_the_plan_unless_the_player_allows_them() -> None:
    legs = far_trip({"hearthstone_item": STONE, "use_travel_items": False}, [{"name": STONE, "count": 1}])
    assert items_of(legs) == []


def test_the_shopping_planner_knows_the_stone_s_name(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[dict[str, Any]] = []

    def plan(*args: Any, **kw: Any) -> tuple[None, None]:
        asked.append(kw)
        return None, None
    monkeypatch.setattr(travel, "plan", plan)
    who = Traveller({"hearthstone_item": STONE, "use_travel_items": True, "hearth_home": HOME},
                    [{"name": STONE, "count": 1}])
    monkeypatch.setattr(teleskill, "options", stand_in(teleskill.options, lambda b: []))
    planner = town._planner(as_bot(who))                            # pyright: ignore[reportPrivateUsage]
    planner(CENTRAL, (float(SQUARE[0]), float(SQUARE[1])), MOON, None)
    assert asked and asked[0]["hearth_item"] == STONE


def shopping_legs(profile: dict[str, Any], goal: int, monkeypatch: pytest.MonkeyPatch,
                  too_high: dict[int, int] | None = None) -> list[dict[str, Any]] | None:
    """The way the shopping planner (the nearest NPC of a trip) plans from the square to goal."""
    monkeypatch.setattr(teleskill, "options", stand_in(teleskill.options, lambda b: []))
    who = Traveller(profile)
    if too_high:
        rides_too_high(who).update(too_high)
    legs, _cost = town._planner(as_bot(who))(CENTRAL, (float(SQUARE[0]), float(SQUARE[1])), goal, None)  # pyright: ignore[reportPrivateUsage]
    return legs


@pytest.mark.parametrize("goal", [MOON, MARIO, LOKI, 1081])
@pytest.mark.parametrize("profile", PROFILES)
def test_the_shopping_planner_plans_as_the_bot_takes_the_trip(goal: int, profile: dict[str, Any],
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    plan_legs: Any = TravelMixin._plan_legs        # pyright: ignore[reportPrivateUsage]
    try:
        want = plan_legs(as_bot(Traveller(profile)), CENTRAL, goal, None, set())
    except Stopped:
        want = None
    assert shopping_legs(profile, goal, monkeypatch) == want


def test_the_shopping_planner_walks_first_when_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    assert any(leg["do"] == "npc" for leg in shopping_legs({}, MARIO, monkeypatch) or [])
    walked = shopping_legs({"prefer_walking": True}, MARIO, monkeypatch)
    assert walked and not any(leg["do"] == "npc" for leg in walked)


def test_the_shopping_planner_leaves_out_the_rides_that_turned_us_away(monkeypatch: pytest.MonkeyPatch) -> None:
    free = shopping_legs({}, MOON, monkeypatch)
    assert free is not None
    first = next(leg for leg in free if leg["do"] == "npc")
    again = shopping_legs({}, MOON, monkeypatch, too_high={int(first["id"]): 99})
    assert again is None or first["id"] not in [leg.get("id") for leg in again]


class Hearth:
    """What TravelMixin.teleport reads for a travel item: the map, the keys, the bag use."""

    STONE_WAIT = 8.0

    def __init__(self, profile: dict[str, Any], used: bool = True, moves: bool = True) -> None:
        self.p = dict(profile)
        self.where = 1
        self.pressed: list[str] = []
        self.used: list[str] = []
        self.learned = 0
        self.logs: list[str] = []
        self.clock = Clock()
        self.use_ok, self.moves = used, moves

    def map_id(self) -> int:
        return self.where

    def log(self, text: str, speak: bool = False) -> None:
        self.logs.append(text)

    def key(self, key: str, ms: int = 60) -> None:
        self.pressed.append(key)

    def use_item(self, name: str) -> bool:
        self.used.append(name)
        return self.use_ok

    def wait_map_change(self, mid: int, seconds: float, interruptible: bool = False) -> bool:
        if self.moves:
            self.where = 2
        return self.moves

    def learn_hearth_home(self) -> None:
        self.learned += 1

    def close_dialogs(self) -> None:
        pass


def leg(item: str) -> dict[str, Any]:
    return {"do": "item", "item": item, "choose": [], "dest": CENTRAL, "lands": list(SQUARE)}


def test_a_hearthstone_leg_with_another_name_presses_the_key_and_learns_home() -> None:
    who = Hearth({"hearthstone_item": STONE, "hearthstone_key": "F5"})
    assert TravelMixin.teleport(as_kind(TravelMixin, who), leg(STONE)) is True
    assert who.pressed == ["F5"] and who.used == [] and who.learned == 1


def test_a_hearthstone_leg_with_another_name_is_used_from_the_bag_by_that_name() -> None:
    who = Hearth({"hearthstone_item": STONE})
    assert TravelMixin.teleport(as_kind(TravelMixin, who), leg(STONE)) is True
    assert who.used == [STONE] and who.learned == 1


def test_a_stone_that_is_not_the_hearthstone_never_learns_home() -> None:
    who = Hearth({"hearthstone_item": STONE, "hearthstone_key": "F5"})
    assert TravelMixin.teleport(as_kind(TravelMixin, who), leg("Giant rock City Teleportation stone")) is True
    assert who.pressed == [] and who.used == ["Giant rock City Teleportation stone"] and who.learned == 0


def test_a_hearthstone_the_game_did_not_take_learns_nothing() -> None:
    who = Hearth({"hearthstone_item": STONE}, moves=False)
    assert TravelMixin.teleport(as_kind(TravelMixin, who), leg(STONE)) is False
    assert who.learned == 0
    refused = Hearth({"hearthstone_item": STONE}, used=False)
    assert TravelMixin.teleport(as_kind(TravelMixin, refused), leg(STONE)) is False
    assert refused.learned == 0


# ================================================================ the settings read in one place
def test_stones_in_the_bag_count_only_when_allowed() -> None:
    bag = [{"name": "Hearthstone", "count": 1}]
    port = travel._ports(FAR)[0]                                    # pyright: ignore[reportPrivateUsage]
    here = (float(port["x"]), float(port["y"]))
    off = {"use_transport": False, "use_airships": False, "hearth_home": HOME}
    assert items_of(travel.plan_for_profile(off, FAR, here, CENTRAL, bag=bag) or []) == []
    assert items_of(travel.plan_for_profile({**off, "use_travel_items": True}, FAR, here, CENTRAL, bag=bag) or []) \
        == ["Hearthstone"]


def test_the_stones_box_is_read_in_one_place_and_unticked_by_default() -> None:
    assert travel.stones_allowed({"use_travel_items": True}) is True
    for profile in ({"use_travel_items": False}, {}, None, {"use_travel_items": None},
                    # a hearthstone key, a learned home and a stone's name are no say to use it on its own
                    {"hearthstone_key": "F5", "hearth_home": HOME, "hearthstone_item": STONE}):
        assert travel.stones_allowed(profile) is False, profile


def test_no_stone_is_planned_for_a_profile_older_than_the_box_even_with_a_key_and_a_home() -> None:
    port = travel._ports(FAR)[0]                                    # pyright: ignore[reportPrivateUsage]
    here = (float(port["x"]), float(port["y"]))
    old = {"use_transport": False, "use_airships": False, "hearth_home": HOME, "hearthstone_key": "F5"}
    assert items_of(travel.plan_for_profile(old, FAR, here, CENTRAL, bag=[{"name": "Hearthstone", "count": 1}]) or []) == []
    assert items_of(travel.plan_for_profile(old, FAR, here, CENTRAL) or []) == []        # (a key, and no bag read)
    assert items_of(travel.plan_for_profile({**old, "use_travel_items": True}, FAR, here, CENTRAL) or []) == ["Hearthstone"]


@pytest.mark.parametrize("ticked", [False, True])
def test_walking_first_with_no_way_on_foot_goes_on_to_the_stones_only_when_ticked(
        ticked: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    """"Walk whenever the maps connect on foot" keeps the stones out of a way that is found on foot. With
    none, the plan goes on as the other settings say: stones only with the box ticked."""
    asked: list[dict[str, Any]] = []

    def plan(*args: Any, **kw: Any) -> None:
        asked.append(kw)                                  # no way on foot, no way at all
        return None

    monkeypatch.setattr(travel, "plan", plan)
    bag = [{"name": "Hearthstone", "count": 1}]
    profile = {"prefer_walking": True, "hearth_home": HOME, "use_travel_items": ticked}
    assert travel.plan_for_profile(profile, FAR, (0.0, 0.0), CENTRAL, bag=bag) is None
    on_foot, then = asked
    assert on_foot["items"] is False and on_foot["bag"] == []
    assert then["items"] is ticked and then["bag"] == (bag if ticked else [])


def test_what_failed_and_what_is_too_high_are_both_left_out() -> None:
    free = travel.plan_for_profile({}, CENTRAL, SQUARE, MOON)
    assert free is not None
    first = next(leg for leg in free if leg["do"] == "npc")
    by_avoid = travel.plan_for_profile({}, CENTRAL, SQUARE, MOON, avoid={first["id"]})
    by_level = travel.plan_for_profile({}, CENTRAL, SQUARE, MOON, too_high={first["id"]})
    assert by_avoid == by_level
    assert by_avoid is None or first["id"] not in [leg.get("id") for leg in by_avoid]


def test_an_unset_vip_follows_the_profile_and_a_given_one_wins() -> None:
    mine = travel.plan_for_profile({"vip": True}, CENTRAL, SQUARE, MOON)
    refused = travel.plan_for_profile({"vip": True}, CENTRAL, SQUARE, MOON, vip=False)
    assert mine == travel.plan(CENTRAL, SQUARE, MOON, items=False, vip=True)
    assert refused == travel.plan(CENTRAL, SQUARE, MOON, items=False, vip=False)


def test_the_note_says_a_refused_ride_is_only_found_out_on_the_trip() -> None:
    dlg, box = window(MOON, {})
    press_route(dlg)
    assert "a ride, a stone or a skill the game turns you away from is only found out on the trip" in box.text.splitlines()[-1]


# ================================================================ what "Show the route" counted from the game
def item(name: str, count: object = 1) -> dict[str, Any]:
    return {"name": name, "count": count}


GIANT = "Giant rock City Teleportation stone"
FAR_PORT = travel._ports(FAR)[0]                                    # pyright: ignore[reportPrivateUsage]
FAR_AT = (float(FAR_PORT["x"]), float(FAR_PORT["y"]))
NO_RIDES = {"use_transport": False, "use_airships": False}


def text_of(goal: int, profile: dict[str, Any], **kw: Any) -> str:
    dlg, box = window(goal, profile, **kw)
    press_route(dlg)
    assert box.focused
    return box.text


def far_text(profile: dict[str, Any], bag: Any, **kw: Any) -> str:
    """The route from Moon City's port to central plains, where a stone or the hearthstone is the way."""
    return text_of(CENTRAL, {**NO_RIDES, **profile}, here=FAR, at=FAR_AT, bag=bag, skills=no_skills, **kw)


def test_the_route_says_what_it_counted_from_the_game() -> None:
    bag = [item(GIANT, 2), item("Hearthstone", 1), item("Arnebia", 340)]
    text = text_of(MOON, {"use_travel_items": True, "hearth_home": HOME}, bag=bag, skills=having("Teleportation"))
    assert f"Counted from your game: {GIANT} x2, Hearthstone x1, Teleportation, 340 Arnebia." in notes_of(text)


def test_a_stone_in_the_route_is_one_that_was_counted() -> None:
    text = far_text({"use_travel_items": True}, [item(GIANT, 1)])
    assert any(line.startswith("use " + GIANT) for line in lines_of(text))
    assert f"Counted from your game: {GIANT} x1." in notes_of(text)


def test_the_unticked_box_leaves_the_stones_out_and_says_so() -> None:
    text = far_text({"use_travel_items": False, "hearth_home": HOME}, [item(GIANT, 2), item("Hearthstone", 1)])
    assert not any(line.startswith("use ") for line in lines_of(text))
    notes = notes_of(text)
    assert 'Not used, because "Use teleport stones and the hearthstone from the bag in routes and when stuck" ' \
           f"is unticked: {GIANT} x2, Hearthstone x1." in notes
    assert not any(n.startswith("Counted from your game: " + GIANT) for n in notes)
    assert "Counted from your game: nothing that changes the route." in notes


def test_the_route_without_stones_is_the_trip_without_stones() -> None:
    bag = [item(GIANT, 2), item("Hearthstone", 1)]
    profile = {**NO_RIDES, "use_travel_items": False, "hearth_home": HOME}
    assert lines_of(far_text(profile, bag)) == lines_of(far_text(profile, []))


@pytest.mark.parametrize("bag", [[item(GIANT, 0)], [item(GIANT, None)], [item(GIANT, "none")], [item(GIANT, 1.5)],
                                 [item(GIANT, 0), item(GIANT, 0)]])
def test_a_stone_at_zero_is_neither_counted_nor_used(bag: list[dict[str, Any]]) -> None:
    text = far_text({"use_travel_items": True}, bag)
    assert GIANT not in text and not any(line.startswith("use ") for line in lines_of(text))
    assert "Counted from your game: nothing that changes the route." in notes_of(text)


def test_two_rows_of_a_stone_are_one_stone_in_the_route_and_in_the_note() -> None:
    text = far_text({"use_travel_items": True}, [item(GIANT, 2), item(GIANT, 0)])
    assert any(line.startswith("use " + GIANT) for line in lines_of(text))
    assert f"Counted from your game: {GIANT} x2." in notes_of(text)


def test_a_hearthstone_whose_home_is_not_known_is_said_and_not_planned() -> None:
    text = far_text({"use_travel_items": True, "hearth_home": ""}, [item("Hearthstone", 1)])
    assert not any("Hearthstone" in line for line in lines_of(text))
    assert any(n.startswith("The route doesn't use your hearthstone yet") for n in notes_of(text))
    assert not any(n.startswith("Counted from your game: Hearthstone") for n in notes_of(text))


def test_a_hearthstone_on_a_key_needs_no_row_and_counts_as_zero_held() -> None:
    text = far_text({"use_travel_items": True, "hearthstone_key": "F5", "hearth_home": HOME}, [])
    assert any(line.startswith("use Hearthstone") for line in lines_of(text))
    assert "Counted from your game: Hearthstone." in notes_of(text)


def test_the_hearthstone_is_named_as_the_profile_names_it() -> None:
    text = far_text({"use_travel_items": True, "hearthstone_item": STONE, "hearth_home": HOME}, [item(STONE, 1), item("Hearthstone", 1)])
    assert f"Counted from your game: {STONE} x1." in notes_of(text)
    assert any(line.startswith("use " + STONE) for line in lines_of(text))


def test_the_purse_is_said_and_decides_the_rides() -> None:
    bag = [item("Arnebia", 340)]
    assert "Counted from your game: 340 Arnebia." in notes_of(text_of(MOON, {}, bag=bag, skills=no_skills))
    poor = text_of(MOON, {}, bag=[item("Arnebia", 0)], skills=no_skills)
    assert "Counted from your game: 0 Arnebia." in notes_of(poor)
    assert lines_of(poor) != lines_of(text_of(MOON, {}, bag=[item("Arnebia", 500000)], skills=no_skills))


def test_no_arnebia_row_is_not_an_empty_purse() -> None:
    text = text_of(MOON, {}, bag=[item(GIANT, 1)], skills=no_skills)
    assert not any("Arnebia" in n for n in notes_of(text))
    assert lines_of(text) == lines_of(text_of(MOON, {}, bag=[item("Arnebia", 500000)], skills=no_skills))


def test_an_empty_bag_counts_nothing() -> None:
    assert "Counted from your game: nothing that changes the route." in notes_of(text_of(MOON, {}, bag=[], skills=no_skills))


def test_with_both_ride_boxes_unticked_the_purse_is_not_counted_and_they_are_named() -> None:
    text = text_of(MARIO, NO_RIDES, bag=[item("Arnebia", 340)], skills=no_skills)
    notes = notes_of(text)
    assert not any("Arnebia" in n and n.startswith("Counted") for n in notes)
    assert 'Not used, because "Use cable cars and teleport circles" is unticked: cable cars and teleport circles.' in notes
    assert 'Not used, because "Use airships (they may cost Arnebia)" is unticked: airships.' in notes


def test_one_unticked_ride_box_is_named_alone() -> None:
    notes = notes_of(text_of(MOON, {"use_airships": False}, bag=[], skills=no_skills))
    assert 'Not used, because "Use airships (they may cost Arnebia)" is unticked: airships.' in notes
    assert not any("cable cars" in n for n in notes)


def test_no_way_found_still_says_what_was_counted_and_what_is_off() -> None:
    dlg, box = window(LOKI, {"use_airships": False}, bag=[item("Arnebia", 340)], skills=no_skills)
    press_route(dlg)
    lines = box.text.split("\n")
    assert lines[0].startswith("No way found from ")
    assert "Counted from your game: 340 Arnebia." in lines
    assert 'Not used, because "Use airships (they may cost Arnebia)" is unticked: airships.' in lines
    assert not any(line.startswith("Rides that need") for line in lines)


def test_a_poor_purse_that_leaves_no_way_says_the_purse() -> None:
    """The only way to Loki Union is the airship: with no Arnebia in the purse there is none, and the
    route says what it counted instead of leaving the player to guess."""
    rich = text_of(LOKI, {}, bag=[item("Arnebia", 500000)], skills=no_skills)
    poor = text_of(LOKI, {}, bag=[item("Arnebia", 0)], skills=no_skills)
    assert not rich.startswith("No way found")
    assert poor.startswith("No way found") and "Counted from your game: 0 Arnebia." in poor.split("\n")


def test_walking_first_that_found_a_way_counts_nothing_and_says_so() -> None:
    bag = [item(GIANT, 2), item("Hearthstone", 1), item("Arnebia", 340)]
    text = text_of(MARIO, {"prefer_walking": True, "use_travel_items": True, "hearth_home": HOME}, bag=bag,
                   skills=having("Teleportation"))
    notes = notes_of(text)
    assert len(notes) == 1 and notes[0].startswith('"Walk whenever the maps connect on foot" is ticked and a way on foot was found')
    assert not any(line.startswith(("Counted", "Not used")) for line in text.split("\n"))


def test_walking_first_with_no_way_on_foot_goes_on_to_the_rides_and_counts_them() -> None:
    text = text_of(LOKI, {"prefer_walking": True}, bag=[item("Arnebia", 340)], skills=no_skills)
    assert "Counted from your game: 340 Arnebia." in notes_of(text)
    assert not any(n.startswith('"Walk whenever') for n in notes_of(text))


def test_the_long_list_of_stones_is_cut_short() -> None:
    names = list(travel.ITEMS)[:9]
    text = text_of(CENTRAL, {"use_travel_items": True}, bag=[item(n, 1) for n in names], skills=no_skills, here=MOON, at=FAR_AT)
    counted = next(n for n in notes_of(text) if n.startswith("Counted from your game"))
    assert counted.count(" x1") == walk.STONE_KINDS_SHOWN and "3 more kinds of stone" in counted


def test_the_last_line_says_what_only_the_trip_finds_out() -> None:
    text = text_of(MOON, {}, bag=[], skills=no_skills)
    assert text.split("\n")[-1].startswith("Rides that need a higher level than your last character sheet shows")


# ---------------------------------------------------------------- the bag of the game, read or not
def test_a_bag_that_is_not_in_the_reading_is_planned_without_and_said() -> None:
    text = text_of(MOON, {"use_travel_items": True, "hearth_home": HOME}, bag=NO_BAG, skills=no_skills)
    assert "Your bag couldn't be read, so this route doesn't count your stones or your Arnebia." in notes_of(text)
    assert not any(n.startswith("Counted") for n in notes_of(text))
    assert lines_of(text) == shown(MOON, {"use_travel_items": True, "hearth_home": HOME}, skills=no_skills)


def test_when_the_full_reading_fails_the_lean_one_plans_without_the_bag() -> None:
    """The game's full reading is refused whole when only its bag can't be read (agent: Unavailable "nobag"):
    the window asks for the lean one, and says the bag wasn't."""
    lean = {"self": {"x": SQUARE[0], "y": SQUARE[1], "name": "Hero", "id": 7}, "map": {"id": CENTRAL}, "_server": "S1"}
    want = shown(MOON, {}, skills=no_skills)
    SPOKEN.clear()
    dlg, box = window(MOON, {}, reading=None, skills=no_skills, state=lambda: lean)
    dlg.game = lambda: None                                      # pyright: ignore[reportAttributeAccessIssue]
    press_route(dlg)
    assert "Your bag couldn't be read, so this route doesn't count your stones or your Arnebia." in notes_of(box.text)
    assert lines_of(box.text) == want
    assert SPOKEN == ["Working out the route..."]      # one announcement for the reads and the plan


def test_when_neither_reading_works_the_window_says_the_game_is_not_readable() -> None:
    dlg, box = window(MOON, {}, state=lambda: None)
    dlg.game = lambda: None                                      # pyright: ignore[reportAttributeAccessIssue]
    press_route(dlg)
    assert SHOWN_ERRORS == [walk.NOT_SEEN] and box.text == "" and not box.focused
    dlg2, box2 = window(MOON, {})                                # a window with no way to read it again
    dlg2.game = lambda: None                                     # pyright: ignore[reportAttributeAccessIssue]
    press_route(dlg2)
    assert SHOWN_ERRORS == [walk.NOT_SEEN, walk.NOT_SEEN] and not box2.focused


def test_a_reading_with_no_character_is_not_seen_and_reads_no_skills() -> None:
    for reading in ({}, {"map": {"id": CENTRAL}}, {"self": {}, "map": {"id": CENTRAL}},
                    {"self": {"x": 1, "y": 1}, "map": {}}, {"self": {"x": 1, "y": 1}, "map": {"id": None}},
                    {"self": {"x": 1, "y": 1}, "map": {"id": "1041"}}, {"self": {"x": 1, "y": 1}, "map": {"id": True}}):
        dlg, box = window(MOON, {}, skills=never_read, reading=reading)
        press_route(dlg)
        assert not box.focused
    assert SHOWN_ERRORS == [walk.NOT_SEEN] * 7


def test_the_map_changing_is_told_not_planned() -> None:
    dlg, box = window(MOON, {}, here=0, skills=never_read)
    press_route(dlg)
    assert box.text == "You are changing maps right now: wait a moment, then show the route again." and box.focused
    assert SHOWN_ERRORS == []


def test_on_a_ride_the_walk_waits() -> None:
    ride = next(mid for mid in travel.atlas.maps() if travel.atlas.is_ride(mid))
    dlg, box = window(MOON, {}, here=ride, skills=never_read)
    press_route(dlg)
    assert box.text == "You are riding now: the walk waits for the ride to end, then plans the way from where it lands."
    assert box.focused


def test_already_on_the_map_says_so() -> None:
    text = text_of(CENTRAL, {}, bag=[], skills=no_skills)
    assert text.split("\n") == [f"You are already on {travel.atlas.label(CENTRAL)}."]


# ---------------------------------------------------------------- the class's teleport skills
def test_the_skills_are_read_when_the_route_is_asked_for_and_said_aloud() -> None:
    reader = Reader("Teleportation")
    dlg, box = window(1121, {**NO_RIDES}, at=(134.0, 200.0), bag=[], skills=reader)
    press_route(dlg)
    assert reader.asked == 1 and SPOKEN == ["Working out the route..."]
    assert lines_of(box.text)[0].startswith("Teleportation to")
    assert "Counted from your game: Teleportation." in notes_of(box.text)


def test_the_skills_are_read_once_per_window() -> None:
    reader = Reader("Teleportation")
    dlg, box = window(1121, {**NO_RIDES}, at=(134.0, 200.0), bag=[], skills=reader)
    press_route(dlg)
    first = box.text
    press_route(dlg)
    assert reader.asked == 1 and box.text == first and SPOKEN == ["Working out the route..."] * 2      # twice the same route


def test_a_failed_read_is_asked_again_and_the_scan_stands_in() -> None:
    tries: list[int] = []
    got: list[list[str] | None] = [None, ["Teleportation"]]

    def reader() -> list[str] | None:
        tries.append(1)
        return got.pop(0)
    scan = {"scan": {"skills": ["Teleportation"]}}
    dlg, box = window(1121, {**NO_RIDES, **scan}, at=(134.0, 200.0), bag=[], skills=reader)
    press_route(dlg)
    assert "Counted from your game: Teleportation." in notes_of(box.text)      # the scan said it
    press_route(dlg)
    assert tries == [1, 1] and "Counted from your game: Teleportation." in notes_of(box.text)
    press_route(dlg)
    assert tries == [1, 1]                                                       # kept once it was read


def test_unreadable_skills_are_planned_without_and_said() -> None:
    dlg, box = window(1121, {**NO_RIDES}, at=(134.0, 200.0), bag=[], skills=unreadable)
    press_route(dlg)
    assert "Your class's teleport skill couldn't be read, so this route doesn't count it." in notes_of(box.text)
    assert not any("Teleportation" in line for line in lines_of(box.text))


def test_a_window_with_no_skills_reader_says_they_were_not_read() -> None:
    dlg, box = window(1121, {**NO_RIDES}, at=(134.0, 200.0), bag=[])
    press_route(dlg)
    assert "Your class's teleport skill couldn't be read, so this route doesn't count it." in notes_of(box.text)
    assert SPOKEN == ["Working out the route..."]


def test_unticked_skills_are_not_read_and_the_box_is_named() -> None:
    dlg, box = window(1121, {**NO_RIDES, "use_teleport_skills": False}, at=(134.0, 200.0), bag=[],
                      skills=never_read)
    press_route(dlg)
    assert 'Not used, because "Use the class\'s teleport skill (Mage, Elf)" is unticked: your class\'s teleport skill.' \
        in notes_of(box.text)
    assert SPOKEN == ["Working out the route..."]


def test_a_class_with_no_teleport_skill_reads_nothing_and_says_nothing() -> None:
    none = [c for c, rows in combat.knowledge().items() if not any(s["name"] in travel.SPELLS for s in rows)]
    assert none
    for off in (True, False):
        profile = {"scan": {"class": none[0]}, **({"use_teleport_skills": False} if off else {})}
        dlg, box = window(MOON, profile, bag=[], skills=never_read)
        press_route(dlg)
        assert not any("teleport skill" in n for n in notes_of(box.text))
    assert SPOKEN == ["Working out the route..."] * 2


def test_an_elf_s_preview_is_the_trip_and_writes_no_file(tmp_path: Any) -> None:
    learned = teleskill._path()                                     # pyright: ignore[reportPrivateUsage]
    assert not os.path.exists(learned)
    elf = ["Elven Teleportation"]
    port = travel._ports(TULIP_CITY)[0]                            # pyright: ignore[reportPrivateUsage]
    at = (float(port["x"]), float(port["y"]))
    p = dict(NO_RIDES)
    want = travel.describe(TravelMixin._plan_legs(as_bot(Traveller(p, [], at, elf)), TULIP_CITY, 1701, None, set()))  # pyright: ignore[reportPrivateUsage]
    dlg, box = window(1701, p, here=TULIP_CITY, at=at, bag=[], skills=lambda: elf)
    press_route(dlg)
    assert lines_of(box.text) == want
    assert not os.path.exists(learned)


TULIP_CITY = 1081


def test_the_places_a_character_learned_are_the_ones_its_preview_plans_with() -> None:
    """The learned places are kept under the key the run files its character under: the window plans under it
    too, even when the window was opened with an id-only key (a run replaces that key by the live one)."""
    live = settings.character_profile("Hero", 7, "S1")
    id_only = settings.character_profile("Hero", 7)

    def learn(data: dict[str, Any]) -> bool:
        data[live] = {"Teleportation": ["holy blood square"]}
        data[id_only] = {"Teleportation": ["sunset square"]}
        return True
    teleskill.json.update_object(teleskill._path(), learn)           # pyright: ignore[reportPrivateUsage]
    for opened_with in (id_only, "Hero", live, None):
        dlg, box = window(1121, NO_RIDES, at=(134.0, 200.0), bag=[], skills=having("Teleportation"),
                          character=opened_with)
        press_route(dlg)
        assert "holy blood square" in lines_of(box.text)[0], opened_with


# ---------------------------------------------------------------- whose route it is
HERO = settings.character_profile("Hero", 7, "S1")


def test_another_character_in_the_game_gets_its_own_route_and_the_text_says_whose(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def load(key: str) -> dict[str, Any]:
        asked.append(key)
        return {"use_travel_items": True, "hearth_home": HOME, **NO_RIDES}
    monkeypatch.setattr(walk.settings, "load_profile", load)
    dlg, box = window(CENTRAL, {}, here=FAR, at=FAR_AT, name="Bob", entity=8, bag=[item(GIANT, 1)],
                      character=HERO, skills=no_skills)
    press_route(dlg)
    bob = settings.character_profile("Bob", 8, "S1")
    assert asked == [bob]
    lines = box.text.split("\n")
    assert lines[0] == (f"The character in the game now is {settings.profile_display(bob)}, not "
                        f"{settings.profile_display(HERO)}. This route is {settings.profile_display(bob)}'s, with "
                        f"{settings.profile_display(bob)}'s settings, bag and teleport skill; Go won't start anything "
                        f"until {settings.profile_display(HERO)} is back in the game.")
    assert any(line.startswith("use " + GIANT) for line in lines)               # Bob's stone, Bob's settings
    assert f"Counted from your game: {GIANT} x1." in lines


@pytest.mark.parametrize("opened_with", [HERO, settings.character_profile("Hero", 7), "Hero", None])
def test_the_character_the_window_was_opened_for_is_not_questioned(opened_with: str | None,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(walk.settings, "load_profile", no_load)
    dlg, box = window(MOON, {}, bag=[], skills=no_skills, character=opened_with)
    press_route(dlg)
    assert not any(n.startswith("The character in the game now is") for n in notes_of(box.text))


def loader(asked: list[str]) -> Callable[[str], dict[str, Any]]:
    """A profile loader that notes which keys it was asked for (and gives the defaults)."""
    def load(key: str) -> dict[str, Any]:
        asked.append(key)
        return {}
    return load


def no_load(key: str) -> dict[str, Any]:
    pytest.fail("another profile was loaded")


def test_the_same_name_on_another_server_is_another_character(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []
    monkeypatch.setattr(walk.settings, "load_profile", loader(asked))
    dlg, box = window(MOON, {}, bag=[], skills=no_skills, character=settings.character_profile("Hero", 7, "S2"))
    press_route(dlg)
    assert asked == [HERO]
    assert box.text.startswith("The character in the game now is")


def test_a_window_with_no_character_given_plans_for_the_one_in_the_game(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(walk.settings, "load_profile", no_load)
    dlg, box = window(MOON, {}, bag=[item("Arnebia", 340)], skills=no_skills)
    press_route(dlg)
    assert "Counted from your game: 340 Arnebia." in notes_of(box.text)


# ---------------------------------------------------------------- where the walk starts
def test_the_window_plans_with_the_level_of_the_last_sheet() -> None:
    needs = {t["id"]: travel.ride_level(t) for t in travel.transports()}
    high = [i for i, level in needs.items() if level > 1]
    young = text_of(MOON, {}, sheet={"level": 1, "age": 0}, bag=[], skills=no_skills)
    old = text_of(MOON, {}, sheet={"level": 1, "age": 99999}, bag=[], skills=no_skills)       # an old sheet: not ours now
    unknown = text_of(MOON, {}, bag=[], skills=no_skills)
    assert lines_of(old) == lines_of(unknown)
    assert high and lines_of(young) == travel.describe(travel.plan_for_profile({}, CENTRAL, SQUARE, MOON, level=1) or [])


def test_in_a_dungeon_the_first_step_is_the_way_out() -> None:
    dungeon = next(mid for mid in travel.atlas.maps() if travel.is_instance(mid) and travel.gang_exit(mid) is None)
    dlg, box = window(MOON, {}, here=dungeon, at=(10.0, 10.0), bag=[], skills=no_skills)
    press_route(dlg)
    lines = box.text.split("\n")
    assert "leave through the Action menu" in lines[0]
    assert any(line.startswith("This is only the first step, out of ") for line in lines)


def test_in_a_gang_base_the_way_out_comes_first_and_nothing_is_counted() -> None:
    base = next(mid for mid in travel.atlas.maps() if travel.gang_exit(mid) is not None)
    way = travel.gang_exit(base)
    assert way is not None
    stand = way[1]["stand"]
    bag = [item(GIANT, 2), item("Arnebia", 340)]
    dlg, box = window(MOON, {"use_travel_items": True}, here=base, at=(float(stand[0]), float(stand[1])), bag=bag,
                      skills=no_skills)
    press_route(dlg)
    lines = box.text.split("\n")
    assert lines[0].endswith("walk out of the gang base")
    assert any(line.startswith("This is only the first step, out of ") for line in lines)
    assert not any(line.startswith(("Counted", "Not used")) for line in lines)


def test_a_failing_plan_is_said_and_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    def explode(*a: object, **k: object) -> None:
        raise KeyError("map 9 has no geometry")
    monkeypatch.setattr(tripplan, "trip", explode)
    monkeypatch.delenv("UNCLEFARMER_TESTING", raising=False)         # as players run it: carried on, not raised
    dlg, box = window(MOON, {}, bag=[], skills=no_skills)
    press_route(dlg)
    assert box.text == "Couldn't work out a route: 'map 9 has no geometry'" and box.focused      # (read like a route)


# ---------------------------------------------------------------- the entrance of a dungeon
ENTRY_AT = {"name": "Gate", "map": MOON, "at": [30, 40], "npc": "Guard", "team": False}
ENTRY_SPOTS = {"name": "Cave", "map": MOON, "spots": [[10, 10, "north"], [20, 20, "south"]]}


def test_a_dungeon_entrance_is_planned_to_its_map_and_the_last_line_says_the_rest() -> None:
    text = text_of(0, {}, entry=ENTRY_AT, bag=[], skills=no_skills)
    assert lines_of(text)[:-1] == shown(MOON, {}, skills=no_skills)                    # to the map, no cell
    assert "Then walk up to Guard at 30,40." in text.split("\n")
    assert not any("walk to 30,40" in line for line in lines_of(text))


def test_marked_entrances_say_where_the_walk_looks() -> None:
    text = text_of(0, {}, entry=ENTRY_SPOTS, bag=[], skills=no_skills)
    assert f"Then look for the Cave circle at the 2 entrances the game marks on {travel.atlas.label(MOON)}." \
        in text.split("\n")


def test_an_entrance_that_is_already_here_keeps_its_last_line() -> None:
    entry = {**ENTRY_AT, "map": CENTRAL}
    text = text_of(0, {}, entry=entry, bag=[], skills=no_skills)
    assert text.split("\n") == [f"You are already on {travel.atlas.label(CENTRAL)}.", "Then walk up to Guard at 30,40."]


def test_an_entrance_with_no_cell_and_no_marks_is_no_goal() -> None:
    dlg, box = window(0, {}, entry={"name": "Nowhere", "map": MOON}, bag=[], skills=never_read)
    press_route(dlg)
    assert box.text == "" and not box.focused and SHOWN_ERRORS == []


def test_no_choice_is_no_route() -> None:
    dlg, box = window(0, {}, bag=[])
    dlg.goal = lambda: None                                          # pyright: ignore[reportAttributeAccessIssue]
    press_route(dlg)
    assert box.text == "" and SHOWN_ERRORS == []


# ---------------------------------------------------------------- what the window never touches
def test_the_preview_changes_no_file_and_no_setting(tmp_path: Any) -> None:
    from unclefarmer import paths
    profile = settings.load_profile("Hero")
    before = copy.deepcopy(dict(profile))
    dlg, box = window(MOON, profile, bag=[item(GIANT, 1)], skills=having("Teleportation"))
    press_route(dlg)
    assert box.text and dict(profile) == before
    assert dlg.profile == before                                      # the window's own copy: untouched too
    assert not os.listdir(paths.PROFILES)


def test_an_old_profile_with_none_of_the_new_things_plans_as_before() -> None:
    old = {"vip": False, "use_airships": True}                         # a file from before: nothing about stones or skills
    assert lines_of(text_of(MOON, old, bag=[item(GIANT, 1)], skills=no_skills)) \
        == travel.describe(travel.plan_for_profile(old, CENTRAL, SQUARE, MOON, bag=[], arnebia=None) or [])


def test_the_snapshot_the_window_shares_is_left_as_it_was() -> None:
    bag = [item(GIANT, 1), item("Arnebia", 3)]
    snap = {"self": {"x": SQUARE[0], "y": SQUARE[1], "name": "Hero", "id": 7}, "map": {"id": CENTRAL}, "bag": bag}
    before = copy.deepcopy(snap)
    dlg, _box = window(MOON, {"use_travel_items": True}, reading=snap, skills=having("Teleportation"))
    press_route(dlg)
    assert snap == before


def test_pressing_twice_gives_the_same_route() -> None:
    dlg, box = window(MOON, {}, bag=[item("Arnebia", 340)], skills=no_skills)
    press_route(dlg)
    first = box.text
    press_route(dlg)
    assert box.text == first


# ---------------------------------------------------------------- the game is read on a worker, not on the window
class Held:
    """A worker that waits: what the window hands to in_background is kept for the test to run, or not."""

    def __init__(self) -> None:
        self.jobs: list[tuple[Callable[[], Any], Callable[[Any, Exception | None], None]]] = []

    def __call__(self, work: Callable[[], Any], done: Callable[[Any, Exception | None], None]) -> None:
        self.jobs.append((work, done))

    def finish(self) -> None:
        """The oldest job ends: its work runs and its answer is handed to the window."""
        work, done = self.jobs.pop(0)
        at_once(work, done)


def test_a_slow_game_is_read_off_the_window_and_the_answer_handed_back_to_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """The press returns at once while the game is still being read, on a thread of its own that never
    touches the route box; the answer is handed to the window's thread (wx.CallAfter), which fills the box."""
    handed: list[tuple[Callable[..., None], tuple[Any, ...]]] = []
    arrived = threading.Event()
    gate = threading.Event()
    readers: list[threading.Thread] = []

    def call_after(fn: Callable[..., None], *args: Any) -> None:
        handed.append((fn, args))
        arrived.set()
    monkeypatch.setattr(wx, "CallAfter", call_after)
    dlg, box = window(MOON, {}, bag=[], skills=having("Teleportation"), background=None)
    seen = dlg.game()

    def slow_game() -> dict[str, Any] | None:
        readers.append(threading.current_thread())
        assert gate.wait(10), "the test never let the game answer"
        return seen
    dlg.game = slow_game                                             # pyright: ignore[reportAttributeAccessIssue]
    press_route(dlg)                                                 # returns while the game has not answered
    assert box.text == "" and not box.focused and not handed and SPOKEN == ["Working out the route..."]
    gate.set()
    assert arrived.wait(10)
    assert box.threads == []                                         # the worker touched no window
    fn, args = handed[0]
    fn(*args)                                                        # the window's own thread, in the real app
    assert box.text and box.focused and set(box.threads) == {threading.current_thread()}
    assert readers and readers[0] is not threading.current_thread() and readers[0].daemon


def test_an_error_of_the_worker_is_handed_back_and_not_lost(monkeypatch: pytest.MonkeyPatch) -> None:
    handed: list[tuple[Callable[..., None], tuple[Any, ...]]] = []
    arrived = threading.Event()

    def call_after(fn: Callable[..., None], *args: Any) -> None:
        handed.append((fn, args))
        arrived.set()

    def explode(*a: object, **k: object) -> None:
        raise KeyError("map 9 has no geometry")
    monkeypatch.setattr(wx, "CallAfter", call_after)
    monkeypatch.setattr(tripplan, "trip", explode)
    monkeypatch.delenv("UNCLEFARMER_TESTING", raising=False)         # as players run it: carried on, not raised
    dlg, box = window(MOON, {}, bag=[], skills=no_skills, background=None)
    press_route(dlg)
    assert arrived.wait(10)
    fn, args = handed[0]
    assert args[0] is None and isinstance(args[1], KeyError)
    fn(*args)
    assert box.text == "Couldn't work out a route: 'map 9 has no geometry'"
    assert dlg.reading is None                                       # the next press reads again


def test_the_application_closing_while_the_game_is_read_is_not_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[str] = []

    class Inline:
        """A thread that runs where it starts, to see what it does without waiting for it."""

        def __init__(self, target: Callable[[], None], daemon: bool = False, name: str = "") -> None:
            self.target = target

        def start(self) -> None:
            self.target()

    def gone(fn: Callable[..., None], *args: Any) -> None:
        raise RuntimeError("the application is closing")
    monkeypatch.setattr(walk, "threading", SimpleNamespace(Thread=Inline))      # (only the window's own use of it)
    monkeypatch.setattr(wx, "CallAfter", gone)
    walk.WalkDialog.in_background(as_kind(walk.WalkDialog, SimpleNamespace()), lambda: ran.append("read"),
                                  lambda answer, failure: ran.append("shown"))
    assert ran == ["read"]


def test_pressing_again_while_the_route_is_worked_out_says_it_again_and_reads_once() -> None:
    held = Held()
    dlg, box = window(MOON, {}, bag=[], skills=having("Teleportation"), background=held)
    press_route(dlg)
    press_route(dlg)
    press_route(dlg)
    assert len(held.jobs) == 1 and SPOKEN == ["Working out the route..."] * 3 and box.text == ""
    held.finish()
    assert box.text and box.focused and not held.jobs and dlg.reading is None and dlg.queued is None
    first = box.text
    press_route(dlg)                                                 # a press once it is done reads again
    held.finish()
    assert box.text == first


def test_another_place_asked_meanwhile_is_read_when_the_first_ends_and_only_it_is_shown() -> None:
    held = Held()
    dlg, box = window(MOON, {}, bag=[], skills=no_skills, background=held)
    press_route(dlg)
    dlg.goal = lambda: (MARIO, None, None, "elsewhere")              # pyright: ignore[reportAttributeAccessIssue]
    press_route(dlg)
    assert len(held.jobs) == 1 and dlg.queued is not None
    held.finish()                                                    # the first route is not shown...
    assert box.text == "" and not box.focused and len(held.jobs) == 1
    held.finish()                                                    # ...the second one is
    assert lines_of(box.text) == shown(MARIO, {}, skills=no_skills, bag=[])


def test_asking_for_the_first_place_again_cancels_the_other_one() -> None:
    held = Held()
    dlg, box = window(MOON, {}, bag=[], skills=no_skills, background=held)
    first = dlg.goal
    press_route(dlg)
    dlg.goal = lambda: (MARIO, None, None, "elsewhere")              # pyright: ignore[reportAttributeAccessIssue]
    press_route(dlg)
    dlg.goal = first                                                 # pyright: ignore[reportAttributeAccessIssue]
    press_route(dlg)
    assert dlg.queued is None
    held.finish()
    assert box.text and box.focused and not held.jobs


def test_a_route_for_a_place_no_longer_chosen_is_not_shown() -> None:
    held = Held()
    dlg, box = window(MOON, {}, bag=[], skills=no_skills, background=held)
    press_route(dlg)
    dlg.goal = lambda: (MARIO, None, None, "elsewhere")              # pyright: ignore[reportAttributeAccessIssue]
    held.finish()
    assert box.text == "" and not box.focused and SHOWN_ERRORS == [] and dlg.reading is None
    assert SPOKEN == ["Working out the route...",                    # and the end of that is said, not left in silence
                      "The place changed while the route was worked out: show the route again."]


def test_a_player_who_went_elsewhere_while_the_route_was_worked_out_hears_it_and_keeps_the_focus() -> None:
    """A read-only box that has no focus is never read: the first line is spoken, the focus left where it is."""
    held = Held()
    dlg, box = window(MOON, {}, bag=[], skills=no_skills, background=held)
    press_route(dlg)
    FOCUS_STAYS[0] = False                                           # (typing in a Find box, say)
    held.finish()
    assert box.text and not box.focused
    assert SPOKEN == ["Working out the route...", box.text.split("\n")[0]]


def test_a_failure_is_heard_too_whether_the_focus_stayed_or_not(monkeypatch: pytest.MonkeyPatch) -> None:
    def explode(*a: object, **k: object) -> None:
        raise KeyError("map 9 has no geometry")
    monkeypatch.setattr(tripplan, "trip", explode)
    monkeypatch.delenv("UNCLEFARMER_TESTING", raising=False)
    said = "Couldn't work out a route: 'map 9 has no geometry'"
    stayed, box = window(MOON, {}, bag=[], skills=no_skills)
    press_route(stayed)
    assert box.text == said and box.focused and SPOKEN == ["Working out the route..."]       # (the box is read as it gets the focus)
    FOCUS_STAYS[0] = False
    moved, box2 = window(MOON, {}, bag=[], skills=no_skills)
    press_route(moved)
    assert box2.text == said and not box2.focused and SPOKEN[-1] == said


def test_a_route_with_nothing_to_read_in_it_speaks_nothing_more() -> None:
    FOCUS_STAYS[0] = False
    dlg, box = window(MOON, {}, bag=[], skills=no_skills)
    dlg.give_route("")
    dlg.give_route("\n  \n")
    assert SPOKEN == [] and not box.focused


def test_the_route_is_asked_from_the_button_that_was_pressed() -> None:
    marker = object()
    dlg, _box = window(MOON, {}, bag=[], skills=no_skills)
    walk.WalkDialog.on_route(dlg, as_kind(wx.Event, SimpleNamespace(GetEventObject=lambda: marker)))
    assert dlg.asked_from is marker                                  # pyright: ignore[reportAttributeAccessIssue]


def test_the_focus_is_on_the_control_given_or_not() -> None:
    button, box, other = object(), object(), object()
    for focused, controls, expected in ((button, (box, button), True), (box, (box, None), True), (other, (box, button), False),
                                        (None, (box, None), False), (button, (), False)):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(walk, "wx", SimpleNamespace(Window=SimpleNamespace(FindFocus=lambda focused=focused: focused)))
            assert REAL_FOCUS_ON(*controls) is expected


def test_a_window_closed_meanwhile_shows_nothing_not_even_that_the_game_is_unreadable() -> None:
    held = Held()
    dlg, box = window(MOON, {}, bag=[], skills=no_skills, background=held)
    dlg.game = lambda: None                                          # pyright: ignore[reportAttributeAccessIssue]
    press_route(dlg)
    dlg.IsBeingDeleted = lambda: True                                # pyright: ignore[reportAttributeAccessIssue]
    held.finish()
    assert box.text == "" and not box.focused and SHOWN_ERRORS == [] and dlg.reading is None


def test_the_game_not_readable_is_said_when_the_worker_is_done() -> None:
    held = Held()
    dlg, box = window(MOON, {}, bag=[], skills=never_read, state=lambda: None, background=held)
    dlg.game = lambda: None                                          # pyright: ignore[reportAttributeAccessIssue]
    press_route(dlg)
    assert SHOWN_ERRORS == []                                        # not before the game was asked
    held.finish()
    assert SHOWN_ERRORS == [walk.NOT_SEEN] and box.text == "" and dlg.reading is None


# ---------------------------------------------------------------- the window is bound to its game and its character
class FakeFrame:
    """What EditingMixin.walk reads of the main window."""

    def __init__(self, pid: int | None = 42, runs: dict[int, object] | None = None, profile: str | None = "Hero",
                 named: str | None = "Hero") -> None:
        self.pid, self.runs, self.profile, self.named = pid, runs or {}, profile, named
        self.read: list[int | None] = []
        self.said: list[str] = []
        self.errands: list[dict[str, Any]] = []

    def selected_pid(self) -> int | None:
        return self.pid

    def refresh_games(self) -> None:
        return None

    def say(self, text: str) -> None:
        self.said.append(text)

    def selected_profile(self) -> str | None:
        return self.profile

    def snapshot(self, pid: int | None = None, max_age: float = 5.0) -> dict[str, Any] | None:
        self.read.append(pid)
        return {"self": {"name": self.named}} if self.named else {"self": {}}

    def run_errand(self, text: str, title: str, **kw: Any) -> bool:
        self.errands.append({"text": text, **kw})
        return True


class SeenWindow:
    """A stand-in for WalkDialog that notes what it was opened with."""

    made: list[dict[str, Any]] = []
    script, title = "go 1\n", "Walk to somewhere"

    def __init__(self, parent: object, game: Callable[[], Any], profile: Any = None, **kw: Any) -> None:
        self.made.append({"game": game, "profile": profile, **kw})

    def __enter__(self) -> SeenWindow:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def ShowModal(self) -> int:
        return wx.ID_OK


def walk_of(frame: FakeFrame) -> None:
    from unclefarmer.gui.mainparts import editing
    editing.EditingMixin.walk(as_kind(editing.EditingMixin, frame))


def test_walk_binds_the_window_to_its_game_and_its_character(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import walk as walk_module
    from unclefarmer.gui.mainparts import editing

    def load(name: str) -> dict[str, Any]:
        return {"vip": True}
    SeenWindow.made = []
    monkeypatch.setattr(walk_module, "WalkDialog", SeenWindow)
    monkeypatch.setattr(editing.settings, "load_profile", load)
    frame = FakeFrame()
    walk_of(frame)
    assert len(SeenWindow.made) == 1 and SeenWindow.made[0]["profile"] == {"vip": True}
    assert SeenWindow.made[0]["character"] == "Hero"
    SeenWindow.made[0]["game"]()
    frame.pid = 99                                                     # another game is selected meanwhile
    SeenWindow.made[0]["game"]()
    assert frame.read == [42, 42]                                      # the window keeps to its own game
    assert frame.errands == [{"text": "go 1\n", "walk": True, "pid": 42, "expect": "Hero", "into_zones": True}]


def test_the_window_reads_its_game_s_skills_and_lean_state(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import walk as walk_module
    jobs: list[int] = []

    def skills_of(pid: int, timeout: float = 1.5) -> list[str] | None:
        jobs.append(pid)
        return ["Teleportation"]

    def state_of(pid: int, timeout: float = 1.5) -> dict[str, Any] | None:
        jobs.append(-pid)
        return None

    def talents_of(pid: int, timeout: float = 1.5) -> set[str] | None:
        jobs.append(pid * 100)
        return set()
    SeenWindow.made = []
    monkeypatch.setattr(walk_module, "WalkDialog", SeenWindow)
    monkeypatch.setattr(tripplan, "game_skills", skills_of)
    monkeypatch.setattr(tripplan, "game_state", state_of)
    monkeypatch.setattr(tripplan, "game_talents", talents_of)
    walk_of(FakeFrame())
    made = SeenWindow.made[0]
    assert made["skills"]() == ["Teleportation"] and made["state"]() is None and made["talents"]() == set()
    assert jobs == [42, -42, 4200]


POLSON_GROUND = (200.0, 25.0)           # open ground of Polson Wetland
TO_SQUARE = "Teleportation to giant rock square (central plains (1041))"


@pytest.mark.parametrize("talents, immune", [({"Poison Immunity"}, True), (set[str](), False), (None, False)],
                         ids=["immune", "not immune", "unread"])
def test_on_polson_wetland_the_route_casts_the_teleport_skill_only_off_the_poison_unless_immune(
        talents: set[str] | None, immune: bool) -> None:
    """The trip casts no teleport skill from the poisoned ground without the talent (it would cast off the
    fusion beast): it walks out, plans again and casts it from there. The route shown says the same."""
    dlg, box = window(CENTRAL, {"use_transport": False, "use_airships": False}, here=dangerzones.POLSON.map,
                      at=POLSON_GROUND, skills=lambda: ["Teleportation"], talents=lambda: talents)
    press_route(dlg)
    walk_out = [] if immune else ["Polson Wetland (5141): walk out to Fertile Wilds (1061)"]
    assert lines_of(box.text) == walk_out + [TO_SQUARE], box.text
    assert any(note.startswith("Counted from your game:") and "Teleportation" in note
               for note in notes_of(box.text)), box.text


def test_a_route_that_stays_on_polson_wetland_counts_no_teleport_skill_without_the_talent() -> None:
    dlg, box = window(dangerzones.POLSON.map, {}, here=dangerzones.POLSON.map, at=POLSON_GROUND, cell=(260, 30),
                      skills=lambda: ["Teleportation"], talents=lambda: set[str]())
    press_route(dlg)
    assert lines_of(box.text) == ["Polson Wetland (5141): walk to 260,30"], box.text
    assert "Teleportation" not in box.text


def test_the_way_off_polson_wetland_is_the_one_the_walk_takes() -> None:
    """Each leg of the trip is planned where the walk then stands: the preview's first leg is the walk's
    first one, and what follows is the walk's plan from where that leg puts it."""
    p: dict[str, Any] = {}
    bag = [{"name": "Arnebia", "count": 50000}]
    goal = (260.0, 130.0)
    dlg, box = window(MARIO, p, here=dangerzones.POLSON.map, at=POLSON_GROUND, cell=(260, 130), bag=bag,
                      skills=lambda: ["Teleportation"], talents=lambda: set[str]())
    press_route(dlg)
    spells = tuple(teleskill.options_for(p, "Hero", ["Teleportation"]))
    first = travel.plan_for_profile(p, dangerzones.POLSON.map, POLSON_GROUND, MARIO, goal, bag=bag, arnebia=50000)
    assert first
    land = travel.arrival_of(first[0])
    assert land is not None and land[0] != dangerzones.POLSON.map
    rest = travel.plan_for_profile(p, land[0], land[1], MARIO, goal, bag=bag, arnebia=50000, spells=spells)
    assert rest and rest[0]["do"] == "skill"
    assert lines_of(box.text) == travel.describe([first[0], *rest]), box.text


@pytest.mark.parametrize("frame_args", [dict(pid=None), dict(runs={42: object()}), dict(profile=None, named=None)],
                         ids=["no game", "bot running", "no character"])
def test_no_walk_window_without_a_game_a_stopped_bot_or_a_character(frame_args: dict[str, Any],
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import walk as walk_module
    SeenWindow.made = []
    monkeypatch.setattr(walk_module, "WalkDialog", SeenWindow)
    frame = FakeFrame(**frame_args)
    walk_of(frame)
    assert not SeenWindow.made and len(frame.said) == 1 and not frame.errands


# ---------------------------------------------------------------- the boxes the notes quote are the boxes shown
def test_the_character_window_shows_the_boxes_the_notes_quote(frame: Any) -> None:
    from unclefarmer.gui import profile as profile_window
    from unclefarmer.i18n import _
    with profile_window.AdvancedDialog(frame, "Hero", settings.load_profile("Hero")) as dlg:
        shown_boxes = {box.GetLabel() for box in (dlg.prefer_walking, dlg.use_transport, dlg.use_airships,
                                                  dlg.travel_items, dlg.teleport_skills)}
    quoted = {_(label) for label in (travel.WALK_FIRST_BOX, travel.CABLE_CARS_BOX, travel.AIRSHIPS_BOX,
                                     travel.STONES_BOX, travel.SKILLS_BOX)}
    assert shown_boxes == quoted
    assert walk.box_name(travel.STONES_BOX) == ("Use teleport stones and the hearthstone from the bag in routes "
                                                "and when stuck")


def test_every_box_label_keeps_its_alt_letter_for_the_window() -> None:
    letters = [label.split("&", 1)[1][0].lower() for label in (travel.WALK_FIRST_BOX, travel.CABLE_CARS_BOX,
                                                              travel.AIRSHIPS_BOX, travel.STONES_BOX, travel.SKILLS_BOX)]
    assert len(set(letters)) == 5


@pytest.fixture
def frame() -> Iterator[Any]:
    app = wx.GetApp() or wx.App(False)
    try:
        window_ = wx.Frame(None)
    except Exception as e:                      # no desktop to make windows on
        pytest.skip("no windows here: %s" % e)
    yield window_
    window_.Destroy()
    app.ProcessPendingEvents()


def test_working_out_the_route_is_said_aloud_once_and_the_route_is_read_after_it() -> None:
    dlg, box = window(MOON, {}, bag=[], skills=having("Teleportation"))
    press_route(dlg)
    assert SPOKEN == ["Working out the route..."] and box.text and box.focused


def test_nothing_chosen_is_not_worked_out() -> None:
    dlg, box = window(0, {}, bag=[])
    dlg.goal = lambda: None                                          # pyright: ignore[reportAttributeAccessIssue]
    press_route(dlg)
    assert SPOKEN == [] and box.text == ""


def test_the_skills_read_belong_to_the_character_in_the_game_at_the_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """The skills are kept for the window, but not across a Switch account: Bob's list is read afresh."""
    monkeypatch.setattr(walk.settings, "load_profile", loader([]))
    reader = Reader("Teleportation")
    dlg, box = window(1121, {**NO_RIDES}, at=(134.0, 200.0), bag=[], skills=reader, character=HERO)
    press_route(dlg)
    press_route(dlg)
    assert reader.asked == 1
    bob: dict[str, Any] = {"self": {"x": 134.0, "y": 200.0, "name": "Bob", "id": 8}, "map": {"id": CENTRAL}, "bag": [],
                           "_server": "S1"}
    dlg.game = lambda: bob                                           # pyright: ignore[reportAttributeAccessIssue]
    press_route(dlg)
    assert reader.asked == 2 and box.text.startswith("The character in the game now is")
    press_route(dlg)
    assert reader.asked == 2                                         # kept again for Bob


def test_an_old_profile_file_is_read_by_the_preview_and_survives_unchanged() -> None:
    """A profile saved before any of this (no stones, no skills, no scan, keys this version never heard of):
    the preview plans from it and changes not a byte of the file; saving it afterwards keeps every value."""
    import json
    old = {"vip": True, "use_airships": False, "an_old_key_nobody_reads": [1, 2], "hearthstone_item": "Home Stone"}
    path = settings.profile_path("Hero")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(old, f)
    with open(path, "rb") as f:
        before = f.read()
    profile = settings.load_profile("Hero")
    dlg, box = window(MOON, profile, bag=[item("Arnebia", 340)], skills=no_skills, character="Hero")
    press_route(dlg)
    assert lines_of(box.text) == travel.describe(travel.plan_for_profile(old, CENTRAL, SQUARE, MOON, arnebia=340) or [])
    with open(path, "rb") as f:
        assert f.read() == before                                  # the preview wrote nothing
    loaded = dict(settings.load_profile("Hero"))
    settings.save_profile("Hero", profile)
    assert settings.load_profile("Hero") == loaded and loaded["an_old_key_nobody_reads"] == [1, 2]
    assert loaded["vip"] is True and loaded["hearthstone_item"] == "Home Stone"
