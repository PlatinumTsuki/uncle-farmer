# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
"""The look-after step: which potion is chosen, when HP/MP is drunk or healed, resting, and the
panic / watch / out-of-potions stop rules. Own-HP key readings feed MP."""

from __future__ import annotations

from collections.abc import Generator

import contextlib
import queue
from types import SimpleNamespace

import pytest
from conftest import as_bot, returning, stand_in, Clock

from unclefarmer.clock import CLOCK
from unclefarmer import gamekeys, settings
from unclefarmer.engine import beasts, potions
from unclefarmer.engine.botparts import health
from unclefarmer.engine.botparts.base import Stopped
from unclefarmer.engine.botparts.farming import FarmingMixin
from unclefarmer.engine.botparts.health import HealthMixin
from typing import Any


class Link:
    def __init__(self) -> None:
        self.slots: dict[str, list[int]] = {}
        self.bagfull: list[dict[str, Any]] = []
        self.beasts: list[dict[str, Any]] = []
        self.sent: list[str] = []

    def send(self, line: str) -> str:
        self.sent.append(line)
        return "ok"

    def json(self, line: str) -> Any:
        if line == "mem slots":
            return dict(self.slots)
        if line == "mem bagfull":
            return [dict(r) for r in self.bagfull]
        if line == "mem beasts":
            return [dict(r) for r in self.beasts]
        return {}


class H(HealthMixin):
    def __init__(self, profile: dict[str, Any] | None=None) -> None:
        self.link = Link()
        self.a = self.link
        self.p = dict(settings.PROFILE_DEFAULTS, **(profile or {}))
        self.lines: list[str] = []
        self.keys_pressed: list[str] = []
        self.sleeps: list[float] = []
        self.in_fight = False
        self.walk_only = False
        self._attackers = set()
        self.requests = queue.Queue()             # no chores asked for
        self.watches = []
        self.skillbook = None
        self._heals = False
        self.deaths = 0
        self._use_item: list[str] = []
        self._potions_stopped = False
        self._potions_had = {}
        self.farm_filter: Any = ([], None, None, [])   # a farm run (watch_potions), unless a test says otherwise
        self._potions_warned = set()
        self._potions_warned_out = set()
        self._potions_out = {}
        self.keys_to_fill = False
        self._told_potion = {}
        self.last_hp_key = 0.0
        self.last_mp_key = 0.0
        self.last_vitals_key = 0.0
        self.last_sheet = 0.0
        self.mp_share = None
        self.mp_mark = 80.0
        self.mp_added = 0.0
        self.mp_seen = 0.0
        self.mp_peak = 0
        self.maxmp = 0
        self.load_share = None
        self.low_since = None
        self.resting = False
        self.no_rest_until = 0.0
        self._me: dict[str, Any] = {}

    def log(self, line: str, speak: bool=False) -> None:
        self.lines.append(line)

    def check(self) -> None:
        pass

    def me(self) -> dict[str, Any]:
        return self._me

    def handle_death(self) -> None:  # pyright: ignore[reportIncompatibleMethodOverride]  (the real one never returns)
        pass

    def heal_with_skill(self, me: dict[str, Any], share: float, now: float) -> bool:
        return self._heals

    def support_between_fights(self, me: dict[str, Any], now: float) -> None:
        pass

    def attackers(self) -> set[int]:
        return set(self._attackers)

    def key(self, k: str, ms: int | None=None) -> None:
        self.keys_pressed.append(k)

    def use_item(self, name: str) -> bool:
        self._use_item.append(name)
        return True

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)

    @contextlib.contextmanager
    def timed(self, phase: str) -> Generator[None, None, None]:
        yield


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock()
    monkeypatch.setattr(CLOCK, "time", c)
    monkeypatch.setattr(health.repair, "check", stand_in(health.repair.check, returning(False)))
    monkeypatch.setattr(gamekeys, "slot_key_list", stand_in(gamekeys.slot_key_list, lambda: ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "="]))
    return c


def with_red_on_key(h: H, key: str="5") -> H:
    h.link.slots = {"2": [10, 1]}
    h.link.bagfull = [{"uid": 1, "name": "Large Red Potion", "count": 5, "type": 10}]
    h.p["hp_key"] = "auto"
    h.p["hp_potion"] = "auto"
    return h


# ---------------------------------------------------------------- potion()
def test_potion_explicit_key_wins(clock: Clock) -> None:
    h = H({"hp_key": "5", "hp_potion": "Large Red Potion"})
    assert h.potion("hp") == ("5", "Large Red Potion")
    h.p["hp_potion"] = "auto"
    assert h.potion("hp") == ("5", None)


def test_potion_auto_finds_the_strongest_on_a_hotkey(clock: Clock) -> None:
    h = H()
    h.link.slots = {"1": [9, 90], "2": [10, 1]}
    h.link.bagfull = [{"uid": 1, "name": "Large Red Potion", "count": 5, "type": 10},
                   {"uid": 90, "name": "Small Red Potion", "count": 5, "type": 9}]
    assert h.potion("hp") == ("2", "Large Red Potion")
    assert any("HP potion: Large Red Potion on key 2" in line for line in h.lines)


def test_potion_auto_falls_back_to_the_bag(clock: Clock) -> None:
    h = H()
    h.link.slots = {}
    h.link.bagfull = [{"uid": 1, "name": "Large Red Potion", "count": 5, "type": 10}]
    assert h.potion("hp") == (None, "Large Red Potion")       # used from the bag


def test_potion_auto_nothing_anywhere(clock: Clock) -> None:
    h = H()
    h.link.slots = {}
    h.link.bagfull = []
    assert h.potion("hp") == (None, None)


def test_potion_pet_kind_falls_back_to_the_pet_potion_in_the_bag(clock: Clock) -> None:
    h = H()
    h.link.slots = {}
    h.link.bagfull = [{"uid": 1, "name": "Pet Large Red Potion", "count": 5, "type": 10}]
    assert h.potion("pet_hp") == (None, "Pet Large Red Potion")


def test_potion_explicit_name_off_hotkey_but_in_bag(clock: Clock) -> None:
    h = H({"hp_potion": "Large Red Potion"})
    h.link.slots = {}
    h.link.bagfull = [{"uid": 1, "name": "Large Red Potion", "count": 5, "type": 10}]
    assert h.potion("hp") == (None, "Large Red Potion")
    h.link.bagfull = []
    clock.advance(61)                                         # the slot cache is re-read every minute
    assert h.potion("hp") == (None, None)


def test_hotkey_of_reads_the_slot_map(clock: Clock) -> None:
    h = with_red_on_key(h=H())
    assert h.hotkey_of("Large Red Potion") == "2"
    assert h.hotkey_of("Nope") is None


# ---------------------------------------------------------------- _read_potion_slots / keys lost
def test_read_slots_uses_the_item_type_when_the_uid_is_stale(clock: Clock) -> None:
    h = H()
    h.link.slots = {"2": [10, 999]}                             # uid gone, type still right
    h.link.bagfull = [{"uid": 1, "name": "Large Red Potion", "count": 5, "type": 10}]
    assert h.potion("hp") == ("2", "Large Red Potion")


def test_read_slots_skips_empty_and_out_of_range_slots(clock: Clock) -> None:
    h = H()
    h.link.slots = {"2": [10, 1], "14": [11, 2], "3": [12, 3]}
    h.link.bagfull = [{"uid": 1, "name": "Large Red Potion", "count": 5, "type": 10},
                   {"uid": 2, "name": "Large Blue Potion", "count": 0, "type": 11},
                   {"uid": 3, "name": "Large Blue Potion", "count": 5, "type": 12}]
    cache = h._read_potion_slots(None)
    assert cache[1] == {"hp": ("2", "Large Red Potion"), "mp": ("3", "Large Blue Potion")}


def test_potion_keys_lost_flags_a_refill(clock: Clock) -> None:
    h = H()
    h.potion_keys_lost({"hp": ("2", "Large Red Potion")}, {}, {"large red potion": 5})
    assert any("no longer on key 2" in line for line in h.lines)
    assert h.keys_to_fill is True


def test_potion_keys_lost_says_used_up(clock: Clock) -> None:
    h = H()
    h.potion_keys_lost({"hp": ("2", "Large Red Potion")}, {}, {})
    assert any("are used up" in line for line in h.lines)
    assert h.keys_to_fill is False                          # nothing in the bag to refill with


def test_potion_keys_lost_ignores_an_unchanged_kind(clock: Clock) -> None:
    h = H()
    h.potion_keys_lost({"hp": ("2", "Large Red Potion")}, {"hp": ("2", "Large Red Potion")}, {})
    assert h.lines == []


def test_read_slots_reports_a_lost_potion(clock: Clock) -> None:
    h = with_red_on_key(H())
    h._read_potion_slots(None)                               # builds the first cache
    h.link.slots = {}                                           # the game took the key
    h._read_potion_slots(h.potion_slots)
    assert any("no longer on key" in line or "used up" in line for line in h.lines)


# ---------------------------------------------------------------- strongest_in_bag / stock
def test_strongest_in_bag_is_the_biggest_red(clock: Clock) -> None:
    bag = {"small red potion": 5, "large red potion": 2, "super red potion": 1,
           "large blue potion": 9, "pet large red potion": 3}
    assert H.strongest_in_bag("hp", bag) == "Super Red Potion"
    assert H.strongest_in_bag("mp", bag) == "Large Blue Potion"
    assert H.strongest_in_bag("hp", {}) is None


def test_potion_stock_none_before_a_reading_and_sums_after(clock: Clock) -> None:
    h = H()
    assert h.potion_stock("hp") is None
    h.potion_slots = (0.0, {}, {}, {"small red potion": 3, "large red potion": 2, "large blue potion": 7})
    assert h.potion_stock("hp") == 5
    assert h.potion_stock("mp") == 7


# ---------------------------------------------------------------- watch_potions
def test_watch_potions_off_does_nothing(clock: Clock) -> None:
    h = H({"stop_when_out_of_potions": False})
    h.watch_potions(clock.now)


def test_watch_potions_warns_when_low(clock: Clock) -> None:
    h = H()
    h.potion_slots = (0.0, {}, {}, {"large red potion": 5})
    h.watch_potions(clock.now)
    assert any("only 5 red potions left" in line for line in h.lines)
    assert h._potions_had["hp"] is True
    n = len(h.lines)
    h.watch_potions(clock.now)
    assert len(h.lines) == n                                 # warned once


def test_watch_potions_ignores_mp_when_turned_off(clock: Clock) -> None:
    h = H({"mp_use": False})
    h.potion_slots = (0.0, {}, {}, {"large blue potion": 0})
    h._potions_had["mp"] = True
    h.watch_potions(clock.now)
    assert h._potions_stopped is False


def test_watch_potions_stop_after_reading_twice(clock: Clock) -> None:
    h = H()
    h.potion_slots = (0.0, {}, {}, {"large red potion": 0})
    h._potions_had["hp"] = True
    h.watch_potions(clock.now)                               # first sight: read the bag again
    assert h._potions_out["hp"] == clock.now
    assert h._potions_stopped is False
    clock.advance(4)
    with pytest.raises(Stopped):
        h.watch_potions(clock.now)
    assert h._potions_stopped is True


def test_watch_potions_never_stops_a_run_that_does_not_farm(clock: Clock) -> None:
    """A tool that stores or sells the potions, a walk, an errand: none fights on without them."""
    h = H()
    h.farm_filter = None
    h.potion_slots = (0.0, {}, {}, {"large red potion": 0})
    h._potions_had["hp"] = True
    h.watch_potions(clock.now)
    clock.advance(4)
    h.watch_potions(clock.now)
    assert h._potions_stopped is False


def test_watch_potions_still_warns_outside_a_farm(clock: Clock) -> None:
    h = H()
    h.farm_filter = None
    h.potion_slots = (0.0, {}, {}, {"large red potion": 2})
    h.watch_potions(clock.now)
    assert any("only 2 red potions left" in line for line in h.lines)


@pytest.mark.parametrize(("role", "stops"), [("both", True), ("attack", True), ("heal", False)])
def test_watch_potions_stops_a_follower_that_fights(clock: Clock, role: str, stops: bool) -> None:
    """Following a player as a fighter fights for hours: out of potions, it stops as a farm does."""
    h = H({"follow_role": role})
    h.farm_filter = None
    h.following = "Bob"  # type: ignore[attr-defined]
    h.potion_slots = (0.0, {}, {}, {"large red potion": 0})
    h._potions_had["hp"] = True
    h.watch_potions(clock.now)
    clock.advance(4)
    if stops:
        with pytest.raises(Stopped):
            h.watch_potions(clock.now)
    else:
        h.watch_potions(clock.now)
        assert h._potions_stopped is False


def test_watch_potions_leaves_restocked_potions_alone(clock: Clock) -> None:
    h = H({"restock": [{"item": "Large Red Potion", "min": 30, "stock": 200, "source": "buy"}], "gem_keep_arnebia": 0})
    h.bag_rows = lambda: [{"name": "Arnebia", "count": 5000}]  # type: ignore[attr-defined]
    h.potion_slots = (0.0, {}, {}, {"large red potion": 0})
    h._potions_had["hp"] = True
    h.watch_potions(clock.now)
    clock.advance(4)
    h.watch_potions(clock.now)
    assert h._potions_stopped is False


def test_watch_potions_healer_only_warns(clock: Clock) -> None:
    h = H()
    h._heals = True
    h.potion_slots = (0.0, {}, {}, {"large red potion": 0, "large blue potion": 40})
    h._potions_had["hp"] = True
    h.watch_potions(clock.now)
    clock.advance(4)
    h.watch_potions(clock.now)
    assert h._potions_stopped is False
    assert any("healing with skills only" in line for line in h.lines)


def test_watch_potions_never_had_any_does_nothing(clock: Clock) -> None:
    h = H()
    h.potion_slots = (0.0, {}, {}, {"large red potion": 0})
    h.watch_potions(clock.now)
    assert h._potions_stopped is False and h._potions_out == {}


# ---------------------------------------------------------------- potion_plan
def test_potion_plan_auto_from_the_potion_text(clock: Clock) -> None:
    h = H({"hp_key": "5", "hp_potion": "Large Red Potion"})
    below, gap, _inf = h.potion_plan("hp", 100000)
    assert below == pytest.approx(100 - 100 * (0.15 * 100000 + 1500) / 100000)
    assert gap == pytest.approx(11.3)
    assert any("HP:" in line for line in h.lines)


def test_potion_plan_uses_explicit_numbers(clock: Clock) -> None:
    h = H({"hp_below": 70, "hp_cooldown": 4})
    below, gap, _inf = h.potion_plan("hp", 10000)
    assert (below, gap) == (70.0, 4.0)


@pytest.mark.parametrize("kind, potion", [("hp", "Large Red Potion"), ("mp", "Large Blue Potion")])
def test_a_typed_time_is_never_shorter_than_the_potions_own(clock: Clock, kind: str, potion: str) -> None:
    h = H({kind + "_cooldown": 3, kind + "_key": "5", kind + "_potion": potion})
    assert h.potion_plan(kind, 10000)[1] == pytest.approx(11.3)       # its 11 s, and the pet's margin
    assert any("every 11.3 seconds at most" in line for line in h.lines)
    h.p[kind + "_cooldown"] = 20.0
    assert h.potion_plan(kind, 10000)[1] == 20.0                      # a longer one stays as typed
    h.p.update({kind + "_cooldown": 3, kind + "_potion": "Mystery Potion"})
    assert h.potion_plan(kind, 10000)[1] == 3.0                       # the game hasn't said its time


def test_an_auto_time_stays_the_potions_own_however_short(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(potions, "info", returning({"pct": 5.0, "flat": 100, "cd": 1.0, "from": "x"}))
    h = H({"hp_key": "5", "hp_potion": "Large Red Potion"})
    assert h.potion_plan("hp", 10000)[1] == pytest.approx(1.3)        # not raised to the 3 s of an unknown one


def test_a_short_typed_time_does_not_press_again_during_the_cooldown(clock: Clock) -> None:
    h = low_red(H())                                                   # typed: every 3 s, Large Red: 11 s
    h.look_after()
    clock.advance(4)
    h.look_after()
    assert h.keys_pressed == ["5"]
    clock.advance(8)
    h.look_after()
    assert h.keys_pressed == ["5", "5"]


def test_potion_plan_falls_back_for_an_unknown_potion(clock: Clock) -> None:
    h = H({"hp_below": "auto", "hp_cooldown": "auto", "hp_potion": "Mystery Potion"})
    below, gap, inf = h.potion_plan("hp", 10000)
    assert below == 80.0 and gap == 3.0 and inf is None


def test_potion_plan_logs_once_per_change(clock: Clock) -> None:
    h = H({"hp_below": 80, "hp_cooldown": 3, "hp_potion": "Large Red Potion"})
    h.potion_plan("hp", 10000)
    n = len(h.lines)
    h.potion_plan("hp", 10000)
    assert len(h.lines) == n


# ---------------------------------------------------------------- drink
def test_drink_presses_the_key(clock: Clock) -> None:
    h = H()
    assert h.drink("hp", "Large Red Potion", "5") is True
    assert h.keys_pressed == ["5"]


def test_drink_from_the_bag_between_fights(clock: Clock) -> None:
    h = H()
    assert h.drink("hp", "Large Red Potion", None) is True
    assert h._use_item == ["Large Red Potion"]


def test_drink_from_the_bag_in_a_fight_is_not_done(clock: Clock) -> None:
    h = H()
    h.in_fight = True
    assert h.drink("hp", "Large Red Potion", None) is False
    assert h._use_item == []


# ---------------------------------------------------------------- mp_now
def test_mp_now_from_a_fresh_vitals_reading(clock: Clock) -> None:
    h = H()
    pair = h.mp_now({"vitals": {"mp": 400, "age_ms": 1000}}, clock.now)
    assert pair is not None
    mp, top = pair
    assert (mp, top) == (400, 400)                           # no max seen: highest read stands in


def test_mp_now_prefers_the_sheet_max(clock: Clock) -> None:
    h = H()
    pair = h.mp_now({"sheet": {"maxmp": 1000, "mp": 400, "age": 0}}, clock.now)
    assert pair is not None
    mp, top = pair
    assert (mp, top) == (400, 1000)
    assert h.maxmp == 1000


def test_mp_now_none_without_a_reading(clock: Clock) -> None:
    h = H()
    assert h.mp_now({}, clock.now) is None
    assert h.mp_now({"vitals": {"mp": -1, "age_ms": 1}}, clock.now) is None


# ---------------------------------------------------------------- check_mp
def test_check_mp_presses_the_own_hp_key(clock: Clock) -> None:
    h = H({"vitals_key": "r"})
    h.mp_share = 30.0
    h.check_mp(clock.now)
    assert h.keys_pressed == ["r"]
    h.keys_pressed.clear()
    h.check_mp(clock.now)                                    # too soon
    assert h.keys_pressed == []


def test_check_mp_is_quiet_when_mp_is_high(clock: Clock) -> None:
    h = H({"vitals_key": "r"})
    h.mp_share = 95.0
    h.last_vitals_key = clock.now - 15
    h.check_mp(clock.now)                                    # every is stretched to 30
    assert h.keys_pressed == []


def test_check_mp_without_a_key_does_nothing(clock: Clock) -> None:
    h = H()
    h.check_mp(clock.now)
    assert h.keys_pressed == []


# ---------------------------------------------------------------- look_after
def low_red(h: H, hp: int=500, top: int=1000) -> H:
    h.p.update(hp_key="5", hp_potion="Large Red Potion", hp_below=80, hp_cooldown=3)
    h._me = {"hp": hp, "maxhp": top}
    return h


def test_look_after_drinks_an_hp_potion_below_the_mark(clock: Clock) -> None:
    h = low_red(H())
    h.look_after()
    assert h.keys_pressed == ["5"]
    assert h.last_hp_key == clock.now


def test_look_after_leaves_high_hp_alone(clock: Clock) -> None:
    h = low_red(H(), hp=950)
    h.look_after()
    assert h.keys_pressed == []


def test_look_after_drinks_an_mp_potion(clock: Clock) -> None:
    h = H({"mp_key": "6", "mp_potion": "Large Blue Potion", "mp_below": 80, "mp_cooldown": 3})
    h.maxmp = 1000                                           # a sheet read set the pool earlier
    h._me = {"hp": 900, "maxhp": 1000, "vitals": {"mp": 400, "age_ms": 500}}
    h.look_after()
    assert h.keys_pressed == ["6"]
    assert h.last_mp_key == clock.now


def _short_of_mp(mp: int, **profile: Any) -> H:
    h = H({"mp_key": "6", "mp_potion": "Large Blue Potion", "mp_below": 80, "mp_cooldown": 3, **profile})
    h.maxmp = 1000
    h._me = {"hp": 900, "maxhp": 1000, "vitals": {"mp": mp, "age_ms": 500}}
    return h


def test_short_of_mp_for_a_teleport_a_blue_potion_is_drunk_first(clock: Clock) -> None:
    h = _short_of_mp(200)                                    # the teleport costs 30%
    assert h.mp_up_to(0.30)
    assert h.keys_pressed == ["6"] and h.last_mp_key == clock.now


def test_enough_mp_for_a_teleport_drinks_nothing(clock: Clock) -> None:
    h = _short_of_mp(500)
    assert h.mp_up_to(0.30) and h.keys_pressed == []


def test_no_blue_potion_means_not_enough_mp(clock: Clock) -> None:
    h = _short_of_mp(200, mp_key="", mp_potion="")
    assert not h.mp_up_to(0.30) and h.keys_pressed == []


def test_mp_not_known_lets_the_cast_be_tried(clock: Clock) -> None:
    h = _short_of_mp(200)
    h._me = {"hp": 900, "maxhp": 1000}
    h.maxmp = 0
    assert h.mp_up_to(0.30) and h.keys_pressed == []


def test_a_blue_potion_still_cooling_down_is_waited_for(clock: Clock) -> None:
    h = _short_of_mp(200)
    h.last_mp_key = clock.now - 1.0                          # a potion a second ago
    assert h.mp_up_to(0.30)
    assert h.keys_pressed == ["6"]
    assert len(h.sleeps) == 2 and 0 < h.sleeps[0] <= health.MP_TOP_UP_WAIT   # the cooldown, then the potion taking


def test_look_after_healer_drinks_red_only_below_the_backup(clock: Clock) -> None:
    h = low_red(H(), hp=700)                                 # 70%
    h._heals = True
    h.p["heal_potion_below"] = 50
    h.look_after()
    assert h.keys_pressed == []                              # the heal skill covers 70%


def test_in_a_town_after_a_flee_a_healer_drinks_as_anyone_does(clock: Clock) -> None:
    # the game takes no skill in a town: holding red potions back for the heal skill left a Priest at
    # 50% for the whole wait after each flee
    h = low_red(H(), hp=700)                                 # 70%
    h._heals = True
    h.p["heal_potion_below"] = 50
    h.skills_blocked = True
    h.look_after()
    assert h.keys_pressed != []


def test_in_any_safe_zone_a_healer_drinks_as_anyone_does(clock: Clock) -> None:
    # Tulip City's (1081) safe zone holds 31,31 to 66,66: the game takes no skill there
    h = low_red(H(), hp=700)
    h._heals = True
    h.p["heal_potion_below"] = 50
    h.map_id = lambda: 1081                                  # type: ignore[method-assign]
    h._me = {"hp": 700, "maxhp": 1000, "x": 40.0, "y": 40.0}
    assert h.skills_off(h._me)
    h.look_after()
    assert h.keys_pressed == ["5"]
    h = low_red(H(), hp=700)
    h._heals = True
    h.p["heal_potion_below"] = 50
    h.map_id = lambda: 1081                                  # type: ignore[method-assign]
    h._me = {"hp": 700, "maxhp": 1000, "x": 10.0, "y": 10.0}   # out of it: the heal skill covers 70%
    assert not h.skills_off(h._me)
    h.look_after()
    assert h.keys_pressed == []


def test_a_whole_instance_marked_safe_isn_t_counted_on(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer import atlas
    h = H()
    h.map_id = lambda: 4706                                  # type: ignore[method-assign]  # land of ice and snow
    def kind(mid: int) -> str:
        return "instance"

    def in_safe_zone(mid: int, x: float, y: float) -> bool:
        return True
    monkeypatch.setattr(atlas, "kind", kind)
    monkeypatch.setattr(atlas, "in_safe_zone", in_safe_zone)
    assert not h.skills_off({"x": 10.0, "y": 10.0})


def test_the_map_is_read_once_every_few_seconds_for_skills_off(clock: Clock) -> None:
    h = H()
    reads: list[int] = []

    def map_id() -> int:
        reads.append(1)
        return 1081
    h.map_id = map_id                                        # type: ignore[method-assign]
    for _i in range(5):
        h.skills_off({"x": 40.0, "y": 40.0})
    assert len(reads) == 1
    clock.now += h.ZONE_MAP_EVERY
    h.skills_off({"x": 40.0, "y": 40.0})
    assert len(reads) == 2


def test_look_after_stops_on_panic(clock: Clock) -> None:
    h = low_red(H({"stop_on_panic": True, "panic_below": 25, "panic_after": 10}), hp=200)
    h.low_since = clock.now - 20
    with pytest.raises(Stopped):
        h.look_after()


def test_look_after_panic_resets_when_hp_recovers(clock: Clock) -> None:
    h = low_red(H({"stop_on_panic": True, "panic_below": 25, "panic_after": 10}), hp=900)
    h.low_since = clock.now - 100
    h.look_after()
    assert h.low_since is None


def test_look_after_watch_stops_the_run(clock: Clock) -> None:
    h = low_red(H(), hp=950)
    h.watches = [(lambda: True, "a stop rule fired")]
    with pytest.raises(Stopped):
        h.look_after()


# ---------------------------------------------------------------- resting
def test_rest_returns_false_when_hp_is_fine(clock: Clock) -> None:
    h = H({"rest_below": 60})
    assert h._rest_up({"hp": 900, "maxhp": 1000}) is False


def test_rest_returns_false_with_attackers(clock: Clock) -> None:
    h = H({"rest_below": 60})
    h._attackers = {-7}                              # a monster hitting us
    assert h._rest_up({"hp": 400, "maxhp": 1000}) is False


def test_rest_returns_false_just_after_a_useless_rest(clock: Clock) -> None:
    h = H({"rest_below": 60})
    h.no_rest_until = clock.now + 50
    assert h._rest_up({"hp": 400, "maxhp": 1000}) is False


def test_rest_waits_until_hp_comes_back(clock: Clock) -> None:
    h = H({"rest_below": 60, "rest_until": 90})
    h.sleep = lambda seconds: clock.advance(1)
    h._me = {"hp": 400, "maxhp": 1000}                       # 40%

    def look(me: dict[str, Any] | None = None) -> dict[str, Any]:
        h._me = {"hp": 950, "maxhp": 1000}                   # a potion brings it back
        return h._me

    h.look_after = look
    assert h._rest_up({"hp": 400, "maxhp": 1000}) is True


def test_rest_gives_up_when_hp_does_not_come_back(clock: Clock) -> None:
    h = H({"rest_below": 60, "rest_until": 90})
    h.sleep = lambda seconds: clock.advance(5)
    h._me = {"hp": 400, "maxhp": 1000}

    def look(me: dict[str, Any] | None = None) -> dict[str, Any]:
        return h._me                                        # stays at 40%

    h.look_after = look
    assert h._rest_up({"hp": 400, "maxhp": 1000}) is False
    assert h.no_rest_until > clock.now
    assert any("isn't coming back while resting" in line for line in h.lines)


def test_rest_up_sets_and_clears_the_resting_flag(clock: Clock) -> None:
    h = H({"rest_below": 60})
    seen: list[tuple[str, bool]] = []

    @contextlib.contextmanager
    def timed(phase: str) -> Generator[None, None, None]:
        seen.append((phase, h.resting))
        yield

    h.timed = timed
    h._rest_up = lambda me: False
    assert h.rest_up({"hp": 400}) is False
    assert seen == [("rest", True)]
    assert h.resting is False


def test_a_potion_off_the_hotkeys_is_drunk_in_a_fight_when_the_agent_uses_it_by_uid() -> None:
    from unclefarmer.engine.botparts.health import HealthMixin

    class Drinker(HealthMixin):
        def __init__(self) -> None:
            self.in_fight, self.agent_act = True, True
            self.used: list[str] = []

        def use_item(self, name: str) -> bool:
            self.used.append(name)
            return True

    b = Drinker()
    assert b.drink("hp", "Large Red Potion", None) is True
    assert b.used == ["Large Red Potion"]
    b.agent_act = False                    # the bag by arrow keys: never in a fight
    assert b.drink("hp", "Large Red Potion", None) is False
    b.in_fight = False
    assert b.drink("hp", "Large Red Potion", None) is True


def test_a_fall_in_our_hp_counts_as_an_attack_for_the_fusion_beast(clock: Clock) -> None:
    h = low_red(H(), hp=950)
    h.look_after()
    assert getattr(h, "last_attacked", 0.0) == 0.0          # the first reading: nothing to compare
    clock.advance(1.0)
    h._me = {"hp": 900, "maxhp": 1000}
    h.look_after()
    assert h.last_attacked == clock.now
    clock.advance(1.0)
    h._me = {"hp": 940, "maxhp": 1000}                     # healing is no attack
    h.look_after()
    assert h.last_attacked == clock.now - 1.0


def test_health_only_in_combat_respects_configured_limits_and_waits_for_attack(clock: Clock) -> None:
    h = low_red(H({"health_only_in_combat": True, "rest_below": 60,
                   "vitals_key": "r", "mp_use": True, "mp_key": "6", "mp_below": 80, "mp_cooldown": 5}),
                hp=90000)
    h.p.update(hp_below=60, hp_cooldown=5)                 # (after low_red, which sets its own)
    h._me = {"hp": 90000, "maxhp": 100000, "vitals": {"hp": 90000, "mp": 900, "age_ms": 0},
             "sheet": {"mp": 900, "maxmp": 1000, "age": 0}}
    h.look_after()
    assert h.keys_pressed == ["r"]                         # startup runs vitals read once, above limits -> no potions

    clock.advance(20.0)
    h.keys_pressed.clear()
    h._me = {"hp": 90000, "maxhp": 100000, "vitals": {"hp": 90000, "mp": 900, "age_ms": 0},
             "sheet": {"mp": 900, "maxmp": 1000, "age": 0}}
    h.look_after()
    assert h.keys_pressed == []                            # idle & above configured 60% (60000): silent

    clock.advance(1.0)
    h._me = {"hp": 85000, "maxhp": 100000, "vitals": {"hp": 85000, "mp": 900, "age_ms": 0},
             "sheet": {"mp": 900, "maxmp": 1000, "age": 0}}
    h.look_after()                                         # HP drop triggers attack window + vitals reset
    assert h.keys_pressed == ["r"]

    clock.advance(20.0)
    h.keys_pressed.clear()
    h._me = {"hp": 50000, "maxhp": 100000, "vitals": {"hp": 50000, "mp": 900, "age_ms": 0},
             "sheet": {"mp": 900, "maxmp": 1000, "age": 0}}
    h._attack_vitals_until = clock.now - 1.0               # outside 4s window, yet below configured 60% limit
    h.hp_seen = 50000
    h.look_after()
    assert h.keys_pressed == ["5"]                         # still heals below limit without polling vitals_key

    h.in_fight = True
    clock.advance(12.0)                                    # past the red potion's own 11 s
    h.keys_pressed.clear()
    h.look_after()
    assert h.keys_pressed == ["5", "r"]                    # active fight checks both HP potion & vitals


def test_health_only_in_combat_keeps_rest_panic_buffs_and_async_startup_mp(clock: Clock,
                                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    support_calls: list[float] = []
    h = low_red(H({"health_only_in_combat": True, "hp_below": 60, "hp_cooldown": 5, "rest_below": 60,
                   "rest_until": 90, "stop_on_panic": True, "panic_below": 30, "panic_after": 3,
                   "mp_use": True, "mp_key": "6", "mp_below": 80, "mp_cooldown": 5}), hp=100000)
    h.agent_ask = True
    sent: list[str] = []

    def send(line: str) -> str:
        sent.append(line)
        return "asked"

    def support(me: dict[str, Any], now: float) -> None:
        support_calls.append(now)

    monkeypatch.setattr(h.a, "send", stand_in(h.a.send, send))
    monkeypatch.setattr(h, "support_between_fights", stand_in(h.support_between_fights, support))
    h._me = {"hp": 100000, "maxhp": 100000}                # tick 0: MP not arrived yet -> ask vitals goes out
    h.look_after()
    assert sent == ["ask vitals"]
    assert not h._init_health_done

    clock.advance(0.4)
    h._me = {"hp": 100000, "maxhp": 100000,
             "vitals": {"hp": 100000, "mp": 100, "age_ms": 50},
             "sheet": {"mp": 100, "maxmp": 1000, "age": 0}}
    h.look_after()                                         # async reply arrives -> startup MP potion drinks once
    assert h.keys_pressed == ["6"]
    assert h._init_health_done

    clock.advance(20.0)
    h.keys_pressed.clear()
    h._me = {"hp": 45000, "maxhp": 100000,
             "vitals": {"hp": 45000, "mp": 900, "age_ms": 0},
             "sheet": {"mp": 900, "maxmp": 1000, "age": 0}}
    h._attack_vitals_until = clock.now - 1.0
    h.hp_seen = 45000
    h.look_after()
    assert len(support_calls) == 3                         # between-fight buffs/dispels remain active out of combat
    h.sleeps.clear()
    # Resting between fights must work even when >4s out of combat if HP < rest_below
    clock.advance(1.0)
    rested = [0]
    orig_look = h.look_after

    def rest_look(me: dict[str, Any] | None = None) -> dict[str, Any]:
        rested[0] += 1
        h._me = {"hp": 95000, "maxhp": 100000}
        return orig_look()

    with monkeypatch.context() as mp:
        mp.setattr(h, "look_after", rest_look)
        assert h._rest_up({"hp": 45000, "maxhp": 100000}) is True
    assert rested[0] == 1

    # Panic timer keeps running when HP stays below panic_below outside combat
    clock.advance(10.0)
    h._me = {"hp": 20000, "maxhp": 100000}
    h.hp_seen = 20000
    h._attack_vitals_until = clock.now - 1.0
    h.look_after()
    assert h.low_since == clock.now
    clock.advance(4.0)
    with pytest.raises(Stopped, match="HP stayed under 30%"):
        h.look_after()


def test_health_only_in_combat_keeps_dispels_and_refreshes_post_support_mp(
        clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeSB:
        ok = True
        dispel_try: tuple[float, int] | None = None
        no_dispel: int | None = None
        next_cast: tuple[str, str] | None = None

        def self_dispel(self, x: dict[str, Any]) -> bool:
            return bool(x.get("dispel"))

        def support_skills(self) -> list[dict[str, Any]]:
            return [{"dispel": True}]

        def healer(self) -> None:
            return None

        def read_casts(self, me_id: Any) -> None:
            pass

        def emergency(self, me: dict[str, Any], now: float) -> tuple[str, str] | None:
            return None

        def support(self, me: dict[str, Any], now: float) -> tuple[str, str] | None:
            cast, self.next_cast = self.next_cast, None
            if cast and cast[0] == "shift+8":
                vitals: dict[str, Any] = me.get("vitals") or {}
                self.dispel_try = (now, int(vitals.get("debuffs") or 0))
            return cast

    def no_dialog() -> dict[str, Any]:
        return {}

    h = low_red(H({"health_only_in_combat": True, "hp_below": 60, "mp_use": True, "mp_key": "6",
                   "mp_below": 80, "mp_cooldown": 5, "use_dispel": True, "use_buffs": True}), hp=100000)
    h.agent_ask = True
    sb = FakeSB()
    h.skillbook = sb                                       # type: ignore[assignment]
    monkeypatch.setattr(h, "dialog", no_dialog, raising=False)
    sent: list[str] = []

    def send(line: str) -> str:
        sent.append(line)
        return "asked"

    monkeypatch.setattr(h.a, "send", stand_in(h.a.send, send))
    monkeypatch.setattr(h, "support_between_fights", HealthMixin.support_between_fights.__get__(h, H))

    # Finish startup check with full MP and no debuffs
    h._me = {"hp": 100000, "maxhp": 100000, "vitals": {"hp": 100000, "mp": 950, "debuffs": 0, "age_ms": 50},
             "sheet": {"mp": 950, "maxmp": 1000, "age": 0}}
    h.look_after()
    assert h._init_health_done and sent == ["ask vitals"]

    # Out of combat with a lingering debuff: keeps polling vitals even at high MP until dispelled
    sent.clear()
    clock.advance(20.0)
    h._me = {"hp": 100000, "maxhp": 100000, "vitals": {"hp": 100000, "mp": 950, "debuffs": 1, "age_ms": 2000},
             "sheet": {"mp": 950, "maxmp": 1000, "age": 20}}
    h.look_after()
    assert sent == ["ask vitals"]                          # debuff overrides quiet MP out of combat

    # Dispel comes off cooldown and casts; post-cast vitals show cleared debuff & low MP -> blue potion drinks
    clock.advance(5.0)
    sent.clear()
    sb.next_cast = ("shift+8", "Purify")
    h.look_after()
    assert h.keys_pressed == ["shift+8"] and h._mp_spent_at == clock.now
    assert sent == ["ask vitals"]

    clock.advance(2.0)
    sent.clear()
    h.keys_pressed.clear()
    sb.dispel_try = None
    h._me = {"hp": 100000, "maxhp": 100000, "vitals": {"hp": 100000, "mp": 600, "debuffs": 0, "age_ms": 50},
             "sheet": {"mp": 950, "maxmp": 1000, "age": 27}}
    h.look_after()
    assert h.keys_pressed == ["6"]

    # Recovery to full MP settles; a pure buff cast out of combat refreshes MP once and then goes quiet
    clock.advance(10.0)
    h.keys_pressed.clear()
    sent.clear()
    h._me = {"hp": 100000, "maxhp": 100000, "vitals": {"hp": 100000, "mp": 960, "debuffs": 0, "age_ms": 50},
             "sheet": {"mp": 960, "maxmp": 1000, "age": 0}}
    h.look_after()
    assert h.keys_pressed == []

    clock.advance(10.0)
    sent.clear()
    sb.next_cast = ("7", "Holy Shield")
    h._me = {"hp": 100000, "maxhp": 100000, "vitals": {"hp": 100000, "mp": 960, "debuffs": 0, "age_ms": 10000},
             "sheet": {"mp": 960, "maxmp": 1000, "age": 10}}
    h.look_after()
    assert h.keys_pressed == ["7"] and sent == ["ask vitals"]

    clock.advance(1.0)
    sent.clear()
    h._me = {"hp": 100000, "maxhp": 100000, "vitals": {"hp": 100000, "mp": 920, "debuffs": 0, "age_ms": 50},
             "sheet": {"mp": 960, "maxmp": 1000, "age": 11}}
    h.look_after()
    clock.advance(10.0)
    h.look_after()
    assert sent == []                                      # MP refreshed above mp_mark: silent again


def test_health_only_in_combat_asks_nothing_between_fights_yet_still_watches_the_potions(clock: Clock) -> None:
    """Ticked, what is asked of the game waits for a fight; what is decided from what was read already
    doesn't: running out of red potions between fights still ends the run, as it always did."""
    h = low_red(H({"health_only_in_combat": True, "vitals_key": "r"}), hp=100000)
    h._me = {"hp": 100000, "maxhp": 100000}
    h.look_after()
    assert h.keys_pressed == ["r"]                         # the start: read once
    clock.advance(30.0)
    h.keys_pressed.clear()
    h.look_after()
    assert h.keys_pressed == []                            # between fights, all well: nothing asked
    h.potion_slots = (clock.now, {}, {}, {"large red potion": 0})
    h._potions_had["hp"] = True
    h.look_after()                                         # first sight: looked at again a moment later
    clock.advance(4.0)
    h.potion_slots = (clock.now, {}, {}, {"large red potion": 0})
    with pytest.raises(Stopped, match="out of red potions"):
        h.look_after()
    assert h.keys_pressed == []                            # (and still nothing asked)


@pytest.mark.parametrize("blue_potion, asked", [(False, []), (True, ["r"])])
def test_health_only_in_combat_low_mp_asks_only_with_a_blue_potion_to_drink(
        clock: Clock, blue_potion: bool, asked: list[str]) -> None:
    """Between fights, MP below the mark asks for a reading only when a blue potion waits for it: with
    none, a Warrior at half MP was asked for every 3 seconds, for nothing."""
    profile: dict[str, Any] = {"health_only_in_combat": True, "vitals_key": "r", "mp_use": True}
    if blue_potion:
        profile.update(mp_key="6", mp_potion="Large Blue Potion", mp_below=80, mp_cooldown=30)
    h = H(profile)
    h._me = {"hp": 1000, "maxhp": 1000, "vitals": {"hp": 1000, "mp": 500, "age_ms": 0},
             "sheet": {"mp": 500, "maxmp": 1000, "age": 0}}
    h.look_after()                                         # the start: read once (and a potion drunk)
    for _ in range(3):
        clock.advance(40.0)                                # between fights, MP still at half
        h.keys_pressed.clear()
        h._me = {"hp": 1000, "maxhp": 1000, "vitals": {"hp": 1000, "mp": 500, "age_ms": 0},
                 "sheet": {"mp": 500, "maxmp": 1000, "age": 0}}
        h.look_after()
        assert [k for k in h.keys_pressed if k == "r"] == asked


# ---------------------------------------------------------------- the dispel does not need the MP potions
class DispelBook:
    ok = True
    dispel_try: tuple[float, int] | None = None
    no_dispel: int | None = None
    dispel_unsent: int | None = None

    def self_dispel(self, x: dict[str, Any]) -> bool:
        return bool(x.get("dispel"))

    def support_skills(self) -> list[dict[str, Any]]:
        return [{"dispel": True}]

    def healer(self) -> None:
        return None              # no heal skill on its keys: nothing of it to ask MP for


def vitals_requests(clock: Clock, monkeypatch: pytest.MonkeyPatch, profile: dict[str, Any], book: Any,
                    later: tuple[float, ...] = ()) -> list[str]:
    h = H(dict({"hp_below": 60, "mp_below": 80, "use_dispel": True}, **profile))
    h.agent_ask = True
    h.skillbook = book
    h._me = {"hp": 100000, "maxhp": 100000, "vitals": {"hp": 100000, "mp": 950, "debuffs": 0, "age_ms": 50}}
    sent: list[str] = []

    def send(line: str) -> str:
        sent.append(line)
        return "asked"

    monkeypatch.setattr(h.a, "send", stand_in(h.a.send, send))
    def support(me: dict[str, Any], now: float) -> None:
        return None

    monkeypatch.setattr(h, "support_between_fights", stand_in(h.support_between_fights, support))
    h.look_after()
    for wait in later:                      # (more ticks, this many seconds apart)
        clock.advance(wait)
        h.look_after()
    return sent


def test_a_class_with_a_dispel_still_reads_its_debuffs_with_the_mp_potions_off(
        clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    # the debuffs are in the game's answer to the HP and MP request, which nothing else would send
    assert vitals_requests(clock, monkeypatch, {"mp_use": False}, DispelBook()) == ["ask vitals"]


def test_with_the_mp_potions_off_the_debuffs_are_looked_at_slowly_while_nothing_is_wrong(
        clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    # no MP is ever read then: the calm rhythm (ASK_QUIET), not a request every ASK_EVERY seconds
    off = {"mp_use": False}
    assert vitals_requests(clock, monkeypatch, off, DispelBook(), later=(health.ASK_EVERY + 0.1,)) == ["ask vitals"]
    assert len(vitals_requests(clock, monkeypatch, off, DispelBook(),
                               later=(health.ASK_EVERY + 0.1, health.ASK_QUIET))) == 2


def test_no_vitals_are_asked_for_with_the_mp_potions_off_and_nothing_to_dispel(
        clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    assert vitals_requests(clock, monkeypatch, {"mp_use": False}, None) == []
    assert vitals_requests(clock, monkeypatch, {"mp_use": False, "use_dispel": False}, DispelBook()) == []


def test_a_debuff_count_left_for_a_dispel_that_never_goes_is_not_waited_on() -> None:
    h = H({"use_dispel": True})
    book = DispelBook()
    h.skillbook = book                                     # type: ignore[assignment]
    assert h._dispel_vitals_due({"vitals": {"debuffs": 1}})
    book.dispel_unsent = 1
    assert not h._dispel_vitals_due({"vitals": {"debuffs": 1}})
    assert h._dispel_vitals_due({"vitals": {"debuffs": 2}})


def test_rest_until_under_rest_below_still_rests_up_to_the_mark(clock: Clock) -> None:
    h = H({"rest_below": 60, "rest_until": 40})
    h.sleep = lambda seconds: clock.advance(1)
    h._me = {"hp": 500, "maxhp": 1000}                       # 50%: under the mark, over "until"
    seen: list[float] = []

    def look(me: dict[str, Any] | None = None) -> dict[str, Any]:
        seen.append(clock.now)
        h._me = {"hp": 500 + 20 * len(seen) * 1, "maxhp": 1000}      # a potion gives back 2% a second
        return h._me

    h.look_after = look
    assert h._rest_up({"hp": 500, "maxhp": 1000}) is True
    assert len(seen) == 5                                    # up to 60%, not out at the first look


def test_rest_until_under_rest_below_does_not_loop_without_resting(clock: Clock) -> None:
    h = H({"rest_below": 60, "rest_until": 40})
    h.sleep = lambda seconds: clock.advance(5)
    h._me = {"hp": 500, "maxhp": 1000}

    def look(me: dict[str, Any] | None = None) -> dict[str, Any]:
        return h._me                                         # HP stays at 50%

    h.look_after = look
    assert h._rest_up({"hp": 500, "maxhp": 1000}) is False   # it gives up (and the farm fights), it doesn't say "rested"
    assert h.no_rest_until > clock.now


def test_the_heal_skill_mark_of_a_rest_follows_the_same_goal() -> None:
    from unclefarmer.engine import combat
    assert combat.rest_goal({"rest_below": 60, "rest_until": 40}) == 60.0
    assert combat.rest_goal({"rest_below": 60, "rest_until": 90}) == 90.0
    assert combat.rest_goal({}) == 90.0


# ---------------------------------------------------------------- what a speed fusion adds is not filled
def beast(kind: str = "swift", on: bool = True, hp: int = 500, mp: int = 600, bid: int = 1) -> dict[str, Any]:
    return {"id": bid, "name": "Horse %d" % bid, "kind": kind, "hp": hp, "mp": mp, "active": on}


def on_beast(h: H, *rows: dict[str, Any]) -> None:
    """The panel holds these, and the bot has just read it (as it does when it changes beasts)."""
    h.link.beasts = list(rows)
    beasts.owned(as_bot(h))


def test_no_potion_for_the_hp_a_speed_fusion_adds(clock: Clock) -> None:
    h = low_red(H(), hp=1000)
    on_beast(h, beast(on=False))
    h.look_after()                                    # on foot, full
    on_beast(h, beast())
    h._me = {"hp": 1000, "maxhp": 1500}                # getting on: the maximum goes up, not our HP
    h.look_after()
    assert h.keys_pressed == []
    h._me = {"hp": 700, "maxhp": 1500}                 # hit on the way: missing what we keep
    h.look_after()
    assert h.keys_pressed == ["5"]


@pytest.mark.parametrize("hp, drinks", [(1000, False), (700, True)])
def test_a_run_that_began_riding_reads_the_panel_once(clock: Clock, hp: int, drinks: bool) -> None:
    h = low_red(H(), hp=hp, top=1500)
    h.link.beasts = [beast()]                          # nothing has read it yet
    h.look_after()
    assert bool(h.keys_pressed) is drinks


def test_a_fight_fusion_before_the_speed_one_leaves_nothing_behind(clock: Clock) -> None:
    h = low_red(H(), hp=1000)
    on_beast(h, beast("fierce", hp=800, bid=2), beast(on=False))
    h._me = {"hp": 1000, "maxhp": 1800}                # the fight fusion's HP is filled, as before
    h.look_after()
    assert h.keys_pressed == ["5"]
    clock.advance(10)
    on_beast(h, beast("fierce", on=False, hp=800, bid=2), beast())    # one press: never on foot between
    h._me = {"hp": 1000, "maxhp": 1500}
    h.look_after()
    assert h.keys_pressed == ["5"]                     # not another one


@pytest.mark.parametrize("panel", [[beast(on=False)], []])
def test_a_speed_fusion_that_came_off_by_itself_hides_no_injury(clock: Clock, panel: list[dict[str, Any]]) -> None:
    h = low_red(H(), hp=1500, top=1500)
    on_beast(h, beast())
    h.look_after()
    h.link.beasts = panel                              # off (a death, no power), or a list that can't be read
    clock.advance(5)
    h._me = {"hp": 700, "maxhp": 1000}
    h.look_after()
    assert h.keys_pressed == ["5"]


def test_no_rest_and_no_panic_stop_for_the_hp_a_speed_fusion_adds(clock: Clock) -> None:
    h = low_red(H({"stop_on_panic": True, "panic_below": 30, "panic_after": 3, "rest_below": 60}), hp=1000, top=5000)
    on_beast(h, beast(hp=4000))                        # full, and 20% of the figure with the beast's
    assert h._rest_up(h._me) is False and h.sleeps == []
    for _ in range(3):
        clock.advance(5)
        h.look_after()                                # would have stopped the run
    h._me = {"hp": 200, "maxhp": 5000}                # really hurt: 20% of our own
    h.look_after()
    clock.advance(5)
    with pytest.raises(Stopped):
        h.look_after()


class Town(H, FarmingMixin):
    """H, with the farm's healing up after a flee."""


def test_healing_up_in_town_waits_for_none_of_a_speed_fusion_s_hp(clock: Clock) -> None:
    h = Town()
    low_red(h, hp=1000, top=5000)
    on_beast(h, beast(hp=4000))
    h._heal_in_town()
    assert h.sleeps == [] and h.keys_pressed == []


def test_no_heal_skill_while_a_speed_fusion_is_on(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    h = H()
    monkeypatch.setattr(h, "skills_off", returning(False))
    h.skillbook = SimpleNamespace(ok=True, healer=lambda: {"name": "Heal"})  # type: ignore[assignment]
    me = {"hp": 400, "maxhp": 1000}
    on_beast(h, beast(on=False))
    assert HealthMixin.heal_with_skill(h, me, 40.0, clock.now) is True
    on_beast(h, beast())
    assert HealthMixin.heal_with_skill(h, me, 40.0, clock.now) is False   # red potions at their usual mark
    HealthMixin.support_between_fights(h, me, clock.now)                  # and nothing pressed
    assert h.keys_pressed == []


def test_a_fight_fusion_and_a_protecting_one_are_filled_as_before(clock: Clock) -> None:
    h = low_red(H(), hp=1000, top=1500)
    on_beast(h, beast("fierce"))
    h.look_after()
    assert h.keys_pressed == ["5"]
    h = low_red(H(), hp=1000, top=1500)
    on_beast(h, beast())
    h.zone = SimpleNamespace(holds_beast=lambda: True, keeps_beast_on=lambda b: False)  # type: ignore[attr-defined]
    assert beasts.speed_bonus(as_bot(h)) is None


def test_mp_goes_by_our_own_maximum_while_a_speed_fusion_is_on(clock: Clock) -> None:
    h = H({"mp_key": "6", "mp_potion": "Large Blue Potion", "mp_below": 80, "mp_cooldown": 3})
    on_beast(h, beast("fierce", mp=900, bid=2), beast(on=False))
    h._me = {"hp": 1000, "maxhp": 1000, "sheet": {"maxmp": 1900, "mp": 1900, "age": 0}}
    h.look_after()
    clock.advance(5)
    on_beast(h, beast("fierce", on=False, mp=900, bid=2), beast())
    # a sheet read before the change: the fight beast's maximum, by which 1000 MP would look low
    h._me = {"hp": 1000, "maxhp": 1500, "sheet": {"maxmp": 1900, "mp": 1000, "age": 3}}
    h.look_after()
    assert h.keys_pressed == []
    clock.advance(5)
    h._me = {"hp": 1000, "maxhp": 1500, "sheet": {"maxmp": 1600, "mp": 1000, "age": 0}}
    h.look_after()
    assert h.maxmp == 1000 and h.keys_pressed == []
    clock.advance(5)
    on_beast(h, beast(on=False))
    h._me = {"hp": 1000, "maxhp": 1000, "sheet": {"maxmp": 1600, "mp": 1000, "age": 5}}   # that same reading
    h.look_after()
    assert h.maxmp == 1000 and h.keys_pressed == []
