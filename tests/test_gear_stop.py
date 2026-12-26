"""The stop for gear nothing can mend ends the run for good: from a trip, a task or a tool that goes
on past its own failed parts too."""

from __future__ import annotations

import threading
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import as_bot

from unclefarmer.engine import chores, crafting, repair, town
from unclefarmer.engine.bot import Stopped
from unclefarmer.engine.botparts.farming import FarmingMixin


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
