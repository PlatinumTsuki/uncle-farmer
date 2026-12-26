"""The stop for gear nothing can mend ends the run for good: from a trip, a task or a tool that goes
on past its own failed parts too."""

from __future__ import annotations

import threading
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import as_bot

from unclefarmer.engine import chores, crafting, gathering, repair, survey, town, triggers, turretfire
from unclefarmer.engine.bot import Stopped
from unclefarmer.engine.botparts import walking
from unclefarmer.engine.botparts.farming import FarmingMixin
from unclefarmer.engine.botparts.walking import WalkingMixin


def gear_stop() -> Stopped:
    return repair.gear_stop("gear broken, can't be repaired")


def quiet(line: str, speak: bool = False) -> None:
    pass


def test_it_is_final_and_says_it_is_the_gear() -> None:
    stop = gear_stop()
    assert stop.final and stop.gear_broken and "gear broken" in str(stop)


def test_a_trip_that_passes_over_its_failures_does_not_pass_over_it() -> None:
    bot = SimpleNamespace(stop_event=threading.Event(), log=quiet)

    def action() -> int:
        raise gear_stop()
    with pytest.raises(Stopped) as raised:
        town._try_trip(as_bot(bot), "couldn't store {item}: {why}", "Sword",  # pyright: ignore[reportPrivateUsage]
                       action)
    assert raised.value.gear_broken


def test_the_way_to_the_end_place_does_not_swallow_it() -> None:
    failed: list[Stopped] = []

    class Finisher(FarmingMixin):
        def __init__(self) -> None:
            self.end_place = ("place", 1041, [10.0, 10.0])
            self.stop_event = threading.Event()

        def _out_of_the_dungeon_first(self) -> None:
            pass

        def map_id(self) -> int:
            return 1041

        def me(self) -> dict[str, Any]:
            return {"x": 28.0, "y": 212.0}

        def log(self, line: str, speak: bool = False) -> None:
            pass

        def travel(self, dst: int | str, cell: tuple[float, float] | None = None) -> None:
            raise gear_stop()

        def _way_failed(self, why: Stopped) -> None:
            failed.append(why)
    with pytest.raises(Stopped) as raised:
        Finisher()._finish_at()  # pyright: ignore[reportPrivateUsage]
    assert raised.value.gear_broken and not failed


def test_the_way_back_to_a_gang_base_does_not_swallow_it(monkeypatch: pytest.MonkeyPatch) -> None:
    def hall(b: Any) -> None:
        raise gear_stop()

    def yes(*_a: Any) -> bool:
        return True
    monkeypatch.setattr(crafting, "gang_map", yes)
    monkeypatch.setattr(chores, "_in_the_hall", yes)
    monkeypatch.setattr(chores, "inner_hall", hall)
    bot = SimpleNamespace(stop_event=threading.Event(), log=quiet, map_id=lambda: 1041,
                          close_dialogs=lambda: True)
    def nowhere(b: object, cell: tuple[int, int]) -> bool:
        return False
    monkeypatch.setattr(crafting, "reachable_cell", nowhere)
    with pytest.raises(Stopped) as raised:
        chores.back_to_gang_base(as_bot(bot), 1041, (1, 1), None)
    assert raised.value.gear_broken


def test_a_way_out_of_a_stuck_place_does_not_swallow_it(monkeypatch: pytest.MonkeyPatch) -> None:
    def fighting_alone(b: Any) -> bool:
        return False

    def nowhere_in_town(*_a: Any) -> bool:
        return False
    monkeypatch.setattr(walking.followopts, "heal_only", fighting_alone)
    monkeypatch.setattr(walking.atlas, "in_town", nowhere_in_town)

    class Stuck(WalkingMixin):
        def __init__(self) -> None:
            self.stuck_in_a_row = 3
            self.stop_event = threading.Event()
            self.tried = 0

        def log(self, line: str, speak: bool = False) -> None:
            pass

        def map_id(self) -> int:
            return 5281

        def me(self) -> dict[str, Any]:
            return {"x": 40.0, "y": 50.0}

        def ground(self, mid: int) -> Any:
            return None

        def _must_stay(self, mid: int) -> bool:
            return True

        def fight_back(self) -> None:
            pass

        def _push_out(self, mid: int, start: dict[str, Any]) -> bool:
            self.tried += 1
            raise gear_stop()
    stuck = Stuck()
    with pytest.raises(Stopped) as raised:
        stuck.get_unstuck("40, 50")
    assert raised.value.gear_broken and stuck.tried == 1


@pytest.mark.parametrize("store", [False, True])
def test_gathering_s_sale_and_storehouse_do_not_swallow_it(monkeypatch: pytest.MonkeyPatch, store: bool) -> None:
    def broken(*_a: Any, **_k: Any) -> int:
        raise gear_stop()

    def catch(b: Any, skill: str) -> list[tuple[str, int]]:
        return [("Milkfish", 3)]
    monkeypatch.setattr(gathering.town, "sell_collection", broken)
    monkeypatch.setattr(gathering.town, "deposit", broken)
    monkeypatch.setattr(gathering, "_to_dispose", catch)
    bot = SimpleNamespace(stop_event=threading.Event(), log=quiet)
    with pytest.raises(Stopped) as raised:
        gathering._sell(as_bot(bot), {"sell": True, "store": store}, "Fishing")  # pyright: ignore[reportPrivateUsage]
    assert raised.value.gear_broken


@pytest.mark.parametrize("where", ["firing", "going there"])
def test_a_turret_round_does_not_swallow_it(monkeypatch: pytest.MonkeyPatch, where: str) -> None:
    def broken(*_a: Any, **_k: Any) -> Any:
        raise gear_stop()

    def not_needed(s: Any) -> bool:
        return False
    monkeypatch.setattr(turretfire, "fire_here", broken)
    monkeypatch.setattr(turretfire, "needs_held", not_needed)
    monkeypatch.setattr(chores, "enter_highland", broken)
    bot = SimpleNamespace(stop_event=threading.Event(), log=quiet, close_dialogs=lambda: True)
    anything: Any = None
    with pytest.raises(Stopped) as raised:
        if where == "firing":
            turretfire.Day.fire(anything, as_bot(bot), anything, 1, False)
        else:
            turretfire._visit(as_bot(bot), anything, 1, False, anything)  # pyright: ignore[reportPrivateUsage]
    assert raised.value.gear_broken


def test_a_survey_does_not_skip_past_it(monkeypatch: pytest.MonkeyPatch) -> None:
    surveyed: list[int] = []

    def broken(b: Any, mid: int, **_k: Any) -> None:
        surveyed.append(mid)
        raise gear_stop()

    def two(scope: Any) -> list[int]:
        return [5281, 1041]

    def no(*_a: Any, **_k: Any) -> bool:
        return False

    def anywhere(*_a: Any, **_k: Any) -> None:
        return None
    monkeypatch.setattr(survey, "survey_map", broken)
    monkeypatch.setattr(survey, "plan_targets", two)
    def as_planned(start: Any, targets: list[int]) -> list[int]:
        return targets
    monkeypatch.setattr(survey, "tour", as_planned)
    monkeypatch.setattr(survey, "done", no)
    monkeypatch.setattr(survey, "city_rect", anywhere)
    monkeypatch.setattr(survey.poisonmap, "survey_skips", no)
    bot = SimpleNamespace(stop_event=threading.Event(), log=quiet, map_id=lambda: 1041, daily_stop_at=12.0)
    with pytest.raises(Stopped) as raised:
        survey._survey(as_bot(bot), "cities", True, False)  # pyright: ignore[reportPrivateUsage]
    assert raised.value.gear_broken and surveyed == [5281] and bot.daily_stop_at == 12.0


@pytest.mark.parametrize("stage", ["before", "after"])
def test_a_triggers_list_ends_with_it(stage: str) -> None:
    bot = SimpleNamespace(day_pending=False)
    assert triggers._ends_stage(as_bot(bot), gear_stop(), stage, lambda: False)  # pyright: ignore[reportPrivateUsage]
