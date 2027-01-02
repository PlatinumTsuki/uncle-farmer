"""Fleeing a lost fight (flee_on_panic, "When HP stays low: go to town with the hearthstone, heal
and come back"). Only while farming on the farm's own map, with a hearthstone; one that doesn't
take us home leaves us fighting on for a while. The
FLEE_MOST-th flee within FLEE_WINDOW ends the run in town: the map is too hard."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import Clock, returning, stand_in

from test_farming import Farm
from unclefarmer.clock import CLOCK
from unclefarmer.engine.botparts.base import LosingFight, Stopped
from unclefarmer.engine.botparts import health
from unclefarmer.engine.botparts.health import HealthMixin

FLEE = {"flee_on_panic": True, "panic_below": 30, "panic_after": 3.0}


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock()
    monkeypatch.setattr(CLOCK, "time", c)
    return c


class Fleer(Farm):
    """A farm bot whose HP readings and town are scripted."""

    def __init__(self, hp: list[int], profile: dict[str, Any] | None = None) -> None:
        super().__init__(dict(FLEE, **(profile or {})))
        self.in_instance = False
        self.hearthstone = True
        self.go_home_result = True
        self.go_home_calls: list[int] = []
        self.hp = list(hp)
        self.farming_on = 5281
        self.map = 5281
        self.mode_sets = 0

    def go_home(self, tries: int = 3) -> bool:
        self.go_home_calls.append(tries)
        if self.go_home_result:
            self.map = 1081
        return self.go_home_result

    def look_after(self, me: dict[str, Any] | None = None) -> dict[str, Any]:
        return {"hp": self.hp.pop(0) if len(self.hp) > 1 else self.hp[0], "maxhp": 100, "x": 40.0, "y": 40.0}

    def restock_now(self, start: bool = False) -> bool:
        self.restock_calls.append(start)
        return False

    def set_modes(self) -> None:
        self.mode_sets += 1

    red: tuple[str | None, str | None] = (None, None)          # the red potion on a key (none: no potion)
    no_mp = False                                              # our MP can't pay for the heal skill

    def no_mp_for_heal(self, me: dict[str, Any], now: float) -> bool:
        return self.no_mp

    def potion(self, kind: str) -> tuple[str | None, str | None]:
        return self.red if kind == "hp" else (None, None)

    def potion_plan(self, kind: str, top: float) -> tuple[float, float, dict[str, Any] | None]:
        return 82.0, 11.0, None                                  # drink below 82%, as the game's potion says

    may_flee = HealthMixin.may_flee
    may_leave = HealthMixin.may_leave
    own_hp = HealthMixin.own_hp
    own_hp_share = HealthMixin.own_hp_share
    beast_seen = None
    _panel_looked = True
    swift_hp = 0


def test_it_may_flee_only_farming_on_the_farm_map_with_a_hearthstone() -> None:
    b = Fleer([100])
    assert b.may_flee() is True
    b.map = 1081
    assert b.may_flee() is False                     # in town (or on a trip): no
    b.map, b.farming_on = 5281, None
    assert b.may_flee() is False                     # not farming
    b.farming_on, b.in_instance = 5281, True
    assert b.may_flee() is False                     # a dungeon: its visit can't be left
    b.in_instance, b.p["flee_on_panic"] = False, False
    assert b.may_flee() is False


def test_a_chest_hunt_on_the_farm_map_may_still_flee() -> None:
    b = Fleer([100])
    b.traveling = True
    assert b.may_flee() is False                     # a trip: no
    b.chest_hunting = True
    assert b.may_flee() is True                      # a chest hunt's walk is on the farm map


def test_without_a_hearthstone_it_fights_on_and_says_so_once() -> None:
    b = Fleer([100])
    b.hearthstone = False
    assert b.may_flee() is False and b.may_flee() is False
    assert sum("no hearthstone" in line for line in b.spoken) == 1


def test_a_flee_goes_home_heals_restocks_and_goes_back(clock: Clock) -> None:
    b = Fleer([40, 60, 80, 95])
    b._flee(5281)                                    # pyright: ignore[reportPrivateUsage]
    assert b.go_home_calls == [3]
    assert b.restock_calls == [False]
    assert b.travels == [(5281, None)] and b.map == 5281
    assert any("leaving the fight: hearthstone to town" in line for line in b.spoken)
    assert b.mode_sets == 1


@pytest.mark.parametrize("stones", [False, True])
def test_the_flight_to_town_is_the_players_own_choice_and_needs_no_stones_box(stones: bool) -> None:
    """"Go to town with the hearthstone, heal and come back" is asked for by name: the stones box (for the
    routes and the stuck walks) changes nothing, and the box unticked still lets the character flee."""
    b = Fleer([40, 60, 80, 95], {"use_travel_items": stones})
    assert b.may_flee() is True
    b._flee(5281)                                    # pyright: ignore[reportPrivateUsage]
    assert b.go_home_calls == [3] and b.travels == [(5281, None)]


def test_healing_in_town_takes_the_skills_off_and_ends_at_the_potions_mark(clock: Clock) -> None:
    b = Fleer([40, 60, 83, 85])
    b.red = ("1", "Large Red Potion")
    blocked: list[bool] = []
    real = b.look_after

    def look_after(me: dict[str, Any] | None = None) -> dict[str, Any]:
        blocked.append(bool(getattr(b, "skills_blocked", False)))
        return real(me)
    b.look_after = look_after                                # type: ignore[method-assign]
    b.sleep = lambda s: clock.advance(s)                     # type: ignore[method-assign]
    start = clock.now
    b._flee(5281)                                            # pyright: ignore[reportPrivateUsage]
    assert blocked and all(blocked) and b.skills_blocked is False     # no skill in town, back on after
    assert clock.now - start < 5                             # 83% is past the potion's mark: no 90% wait
    assert b.travels == [(5281, None)]


class HealBook:
    """A healer's skill book: a quick heal that heals us under 85%."""
    def __init__(self, mark: float | None = 85.0) -> None:
        self.mark = mark

    def own_heal_mark(self) -> float | None:
        return self.mark

    def healer(self) -> dict[str, Any]:
        return {"name": "Heal"}


def flee_healer(monkeypatch: pytest.MonkeyPatch, clock: Clock, hp: list[int], steps: int = 12) -> Fleer:
    from unclefarmer.engine.botparts import farming
    b = Fleer(hp)
    b.red = ("1", "Large Red Potion")
    b.skillbook = HealBook()                                 # type: ignore[assignment]
    b.sleep = lambda s: clock.advance(s)                     # type: ignore[method-assign]
    def cast_spot(mid: int, cell: Any) -> tuple[int, tuple[int, int]]:
        return steps, (5, 5)

    def in_safe_zone(mid: int, x: float, y: float) -> bool:
        return False
    monkeypatch.setattr(farming.travel, "cast_spot", cast_spot)
    monkeypatch.setattr(farming.atlas, "in_safe_zone", in_safe_zone)
    return b


def test_a_healer_walks_out_of_the_safe_zone_and_heals_with_its_skill(monkeypatch: pytest.MonkeyPatch,
                                                                      clock: Clock) -> None:
    b = flee_healer(monkeypatch, clock, [40, 55, 70, 85, 95])
    blocked: list[bool] = []
    real = b.look_after

    def look_after(me: dict[str, Any] | None = None) -> dict[str, Any]:
        blocked.append(bool(getattr(b, "skills_blocked", False)))
        return real(me)
    b.look_after = look_after                                # type: ignore[method-assign]
    b._flee(5281)                                            # pyright: ignore[reportPrivateUsage]
    assert b.walk_calls == [(5.0, 5.0)]                      # out of the safe zone, as an Elf does to cast
    assert not any(blocked) and b.heal_up_to is None         # its skill heals there; the mark put back
    assert any("walking out of the safe zone to heal with Heal" in line for line in b.lines)
    assert b.travels == [(5281, None)]


@pytest.mark.parametrize("why", ["stall", "attacked", "far", "no skill", "no magic"])
def test_a_healer_falls_back_on_red_potions(why: str, monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    b = flee_healer(monkeypatch, clock, [40] if why == "stall" else [40, 60, 80, 95],
                    steps=500 if why == "far" else 12)
    b.no_mp = why == "no magic"
    if why == "attacked":
        b.attackers_result = {-1}
    if why == "no skill":
        b.skillbook = HealBook(None)                         # type: ignore[assignment]
    blocked: list[bool] = []
    real = b.look_after

    def look_after(me: dict[str, Any] | None = None) -> dict[str, Any]:
        blocked.append(bool(getattr(b, "skills_blocked", False)))
        return real(me)
    b.look_after = look_after                                # type: ignore[method-assign]
    b._flee(5281)                                            # pyright: ignore[reportPrivateUsage]
    assert any(blocked)                                      # the potion wait, skills off
    if why in ("far", "no skill", "no magic"):
        assert b.walk_calls == []


def test_attacked_outside_it_goes_back_into_town_for_the_potion_wait(monkeypatch: pytest.MonkeyPatch,
                                                                     clock: Clock) -> None:
    b = flee_healer(monkeypatch, clock, [40, 50, 60, 70, 95])
    b.attackers_result = {-1}
    b._flee(5281)                                            # pyright: ignore[reportPrivateUsage]
    assert b.walk_calls == [(5.0, 5.0), (40.0, 40.0)]        # out, then back where the hearthstone left us


def test_no_walk_out_with_a_monster_near_the_spot(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    b = flee_healer(monkeypatch, clock, [40, 60, 80, 95])
    b.sn = {"self": {"x": 40.0, "y": 40.0}, "entities": [
        {"id": -9, "kind": "monster", "name": "Wolf", "hp": 500, "maxhp": 500, "x": 12.0, "y": 9.0}]}
    b._flee(5281)                                            # pyright: ignore[reportPrivateUsage]
    assert b.walk_calls == []                                # potions in town instead


def test_a_walk_that_ends_still_in_the_safe_zone_falls_back_on_potions(monkeypatch: pytest.MonkeyPatch,
                                                                       clock: Clock) -> None:
    from unclefarmer.engine.botparts import farming
    b = flee_healer(monkeypatch, clock, [40, 60, 80, 95])

    def in_safe_zone(mid: int, x: float, y: float) -> bool:
        return True                                          # the walk didn't get out
    monkeypatch.setattr(farming.atlas, "in_safe_zone", in_safe_zone)
    blocked: list[bool] = []
    real = b.look_after

    def look_after(me: dict[str, Any] | None = None) -> dict[str, Any]:
        blocked.append(bool(getattr(b, "skills_blocked", False)))
        return real(me)
    b.look_after = look_after                                # type: ignore[method-assign]
    b._flee(5281)                                            # pyright: ignore[reportPrivateUsage]
    assert any(blocked)


def test_with_no_red_potion_town_has_nothing_to_wait_for(clock: Clock) -> None:
    b = Fleer([40])                                          # no red potion (Fleer.red is (None, None))
    b.sleep = lambda s: clock.advance(s)                     # type: ignore[method-assign]
    start = clock.now
    b._flee(5281)                                            # pyright: ignore[reportPrivateUsage]
    assert clock.now - start < 5 and b.travels == [(5281, None)]


def test_healing_in_town_gives_up_after_a_while(clock: Clock) -> None:
    b = Fleer([40])
    b.sleep = lambda s: clock.advance(s)              # type: ignore[method-assign]
    b._flee(5281)                                    # pyright: ignore[reportPrivateUsage]
    assert b.travels == [(5281, None)]               # went back anyway, after FLEE_HEAL_MOST


def test_a_hearthstone_that_fails_leaves_us_fighting_for_a_while(clock: Clock) -> None:
    b = Fleer([20])
    b.go_home_result = False
    b._flee(5281)                                    # pyright: ignore[reportPrivateUsage]
    assert any("couldn't get away - fighting on" in line for line in b.spoken)
    assert b.travels == [] and b.may_flee() is False
    clock.advance(b.FLEE_RETRY + 1)
    assert b.may_flee() is True


def test_the_third_flee_in_half_an_hour_stops_in_town(clock: Clock) -> None:
    b = Fleer([95])
    for _i in range(2):
        b._flee(5281)                                # pyright: ignore[reportPrivateUsage]
        clock.advance(10 * 60)
    with pytest.raises(Stopped) as e:
        b._flee(5281)                                # pyright: ignore[reportPrivateUsage]
    assert e.value.stay is True and b.map == 1081
    assert any("fled 3 times in 30 minutes" in line for line in b.spoken)


def test_a_hearthstone_that_didn_t_take_us_is_no_flee(clock: Clock) -> None:
    # two hearthstones that didn't take us home and one real flee ended the night "fled 3 times
    # in 30 minutes"
    b = Fleer([95])
    b.go_home_result = False
    for _i in range(2):
        b._flee(5281)                                # pyright: ignore[reportPrivateUsage]
        clock.advance(b.FLEE_RETRY + 1)
    b.go_home_result = True
    b._flee(5281)                                    # pyright: ignore[reportPrivateUsage]
    assert b.flees == [clock.time()] and b.travels == [(5281, None)]
    assert not any("fled 3 times" in line for line in b.spoken)


def test_flees_further_apart_never_stop(clock: Clock) -> None:
    b = Fleer([95])
    for _i in range(4):
        b._flee(5281)                                # pyright: ignore[reportPrivateUsage]
        clock.advance(20 * 60)


def test_the_farm_loop_turns_a_lost_fight_into_a_flee(monkeypatch: pytest.MonkeyPatch) -> None:
    b = Fleer([95])
    fled: list[int] = []

    def flee(self: Fleer, map_id: int, by: str | None = None) -> None:
        fled.append(map_id)
    monkeypatch.setattr(Fleer, "_flee", flee)
    assert b._set_back(5281, LosingFight()) is False  # pyright: ignore[reportPrivateUsage]
    assert fled == [5281]


@pytest.fixture
def no_repair(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health.repair, "check", stand_in(health.repair.check, returning(False)))


@pytest.mark.usefixtures("no_repair")
def test_hp_that_stays_low_while_farming_raises_a_lost_fight(clock: Clock) -> None:
    from test_health import H, low_red
    h = low_red(H(dict(FLEE)), hp=200)
    h.may_flee = lambda: True                         # type: ignore[method-assign]
    h.low_since = clock.now - 5
    with pytest.raises(LosingFight):
        h.look_after()
    assert h.low_since is None                        # the next low counts from scratch


@pytest.mark.usefixtures("no_repair")
def test_off_the_farm_the_stop_choice_still_stops(clock: Clock) -> None:
    from test_health import H, low_red
    h = low_red(H({"stop_on_panic": True, "panic_below": 30, "panic_after": 3}), hp=200)
    h.low_since = clock.now - 5
    with pytest.raises(Stopped):
        h.look_after()


def test_no_second_flee_while_the_hearthstone_is_being_used(clock: Clock) -> None:
    """go_home fights back when the hearthstone didn't take us, and that fight's look_after must not
    flee again: nothing would catch the second LosingFight."""
    b = Fleer([40, 95])
    during: list[bool] = []

    def go_home(tries: int = 3) -> bool:
        during.append(b.may_flee())                   # still on the farm map, HP low
        b.map = 1081
        return True
    b.go_home = go_home                               # type: ignore[method-assign]
    b._flee(5281)                                    # pyright: ignore[reportPrivateUsage]
    assert during == [False]
    assert b.may_flee() is True                       # and allowed again afterwards


@pytest.mark.usefixtures("no_repair")
def test_with_hp_fine_the_hearthstone_is_not_looked_for(clock: Clock) -> None:
    from test_health import H, low_red
    h = low_red(H(dict(FLEE)), hp=1000)               # full HP
    asked: list[int] = []

    def may_flee() -> bool:
        asked.append(1)
        return True
    h.may_flee = may_flee                             # type: ignore[method-assign]
    h.look_after()
    assert asked == []                                # it can read the bag: only once HP is low


def test_a_death_on_the_way_to_town_counts_as_a_flee(clock: Clock) -> None:
    # not counted, a map too hard for the character killed it again and again and "fled too many"
    # never came
    from unclefarmer.engine.botparts.base import Respawned
    b = Fleer([95])

    def died(tries: int = 3) -> bool:
        raise Respawned()
    b.go_home = died                                  # type: ignore[method-assign]
    b._flee(5281)                                    # pyright: ignore[reportPrivateUsage]
    assert b.flees == [clock.time()]
