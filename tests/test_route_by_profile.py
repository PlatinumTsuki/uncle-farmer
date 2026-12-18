"""One reading of the character's travel settings for every route: the walking window's "Show the
route" shows the route the walk takes, and a hearthstone named otherwise in the profile is a travel
item for the planner and for the leg that uses it."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
import wx

from conftest import Clock, as_bot, as_kind, stand_in
from unclefarmer import travel
from unclefarmer.engine import town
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
    """The route box of the walking window."""

    def __init__(self) -> None:
        self.text = ""
        self.focused = False

    def SetValue(self, text: str) -> None:
        self.text = text

    def SetFocus(self) -> None:
        self.focused = True


def window(goal: int, profile: dict[str, Any], here: int = CENTRAL, sheet: dict[str, Any] | None = None
           ) -> tuple[walk.WalkDialog, Box]:
    """A walking window whose character stands on central plains' square and chose map goal."""
    box = Box()
    me: dict[str, Any] = {"x": SQUARE[0], "y": SQUARE[1]}
    if sheet is not None:
        me["sheet"] = sheet
    reading = {"self": me, "map": {"id": here}}
    dlg = as_kind(walk.WalkDialog, SimpleNamespace(
        goal=lambda: (goal, None, None, "somewhere"), game=lambda: reading, profile=profile, route=box))
    return dlg, box


def press_route(dlg: walk.WalkDialog) -> None:
    walk.WalkDialog.on_route(dlg, wx.CommandEvent())


NOTE = "This route doesn't count what is in your bag"


def shown(goal: int, profile: dict[str, Any], **kw: Any) -> list[str]:
    """The route lines the window shows, without the note about what it doesn't count."""
    dlg, box = window(goal, profile, **kw)
    press_route(dlg)
    assert box.focused
    return [line for line in box.text.split("\n") if not line.startswith(NOTE)]


class Traveller:
    """What TravelMixin._plan_legs reads: where we are, the bag, the profile."""

    def __init__(self, profile: dict[str, Any], bag: list[dict[str, Any]] | None = None,
                 at: tuple[float, float] = SQUARE) -> None:
        self.p: dict[str, Any] = dict(profile)
        self.vip_refused = False
        self.rows = bag or []
        self.at = at

    def me(self) -> dict[str, Any]:
        return {"x": self.at[0], "y": self.at[1]}

    def bag_rows(self) -> list[dict[str, Any]]:
        return self.rows


def taken(goal: int, profile: dict[str, Any]) -> list[str]:
    """What the bot's own trip is planned to be, as the window's lines read."""
    plan_legs: Any = TravelMixin._plan_legs        # pyright: ignore[reportPrivateUsage]
    return travel.describe(plan_legs(as_bot(Traveller(profile)), CENTRAL, goal, None, set()))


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


def test_what_the_window_does_not_count_is_said_under_the_route() -> None:
    dlg, box = window(MOON, {})
    press_route(dlg)
    assert box.text.splitlines()[-1].startswith(NOTE) and walk.NOT_COUNTED.startswith(NOTE)


def test_a_route_with_no_settings_is_the_default_plan() -> None:
    """A window opened with no profile (nothing known of the character) plans as an unset profile does."""
    dlg, box = window(MOON, {})
    press_route(dlg)
    assert [x for x in box.text.splitlines() if not x.startswith(NOTE)] \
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
    monkeypatch.setattr(town.teleskill, "options", stand_in(town.teleskill.options, lambda b: []))
    planner = town._planner(as_bot(who))                            # pyright: ignore[reportPrivateUsage]
    planner(CENTRAL, (float(SQUARE[0]), float(SQUARE[1])), MOON, None)
    assert asked and asked[0]["hearth_item"] == STONE


def shopping_legs(profile: dict[str, Any], goal: int, monkeypatch: pytest.MonkeyPatch,
                  too_high: dict[int, int] | None = None) -> list[dict[str, Any]] | None:
    """The way the shopping planner (the nearest NPC of a trip) plans from the square to goal."""
    monkeypatch.setattr(town.teleskill, "options", stand_in(town.teleskill.options, lambda b: []))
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
    assert "turns you away from is only found out on the trip" in box.text.splitlines()[-1]
