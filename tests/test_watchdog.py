"""The no-kill watchdog (engine/watchdog.py): no kill for no_kill_minutes -> another part of the
map, twice; the third time the run ends. A kill starts everything again; a trip away or a long
pause starts the minutes again; never in a dungeon nor on the walking assistant; 0 is off."""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Sequence
from typing import Any

import pytest
from conftest import as_bot, Clock, ME, raising_with

from unclefarmer.engine import watchdog, zonefarm
from unclefarmer.engine.botparts.base import Respawned, Stopped
from unclefarmer.link import AgentError


class Farmer:
    def __init__(self, minutes: int = 10) -> None:
        self.p: dict[str, Any] = {"no_kill_minutes": minutes}
        self.clock = Clock()
        self.kills = 0
        self.in_instance = False
        self.walk_only = False
        self.lines: list[str] = []
        self.walked: list[tuple[float, float]] = []
        self.cells: list[tuple[int, int]] = [(10, 10), (300, 300), (50, 50)]
        self.finished = 0
        self.drawn = 0

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)

    def snap(self) -> dict[str, Any]:
        return {"self": {"id": ME, "x": 20.0, "y": 20.0}, "entities": []}

    def random_cell(self, map_id: int, area: Sequence[float] | None, me: dict[str, Any], radius: int = 40,
                    **_kw: Any) -> tuple[int, int] | None:
        self.drawn += 1
        return self.cells[self.drawn % len(self.cells)] if self.cells else None

    def walk_to(self, cell: tuple[float, float], near: Any = None) -> str:
        self.walked.append(cell)
        return "arrived"

    def timed(self, phase: str) -> contextlib.nullcontext[None]:
        return contextlib.nullcontext()

    def finish(self) -> None:
        self.finished += 1


def run(b: Farmer, seconds: float, step: float = 30.0, map_id: int = 5361) -> list[bool]:
    """The farm loop going round every `step` seconds for `seconds`."""
    out: list[bool] = []
    end = b.clock.time() + seconds
    while b.clock.time() < end:
        b.clock.advance(step)
        out.append(watchdog.check(as_bot(b), map_id, None))
    return out


def test_ten_minutes_without_a_kill_tries_the_furthest_part_of_the_map() -> None:
    b = Farmer()
    watchdog.start(as_bot(b), 5361)
    assert not any(run(b, 9 * 60))
    assert run(b, 60) == [False, True]
    assert b.walked == [(300, 300)]                 # the furthest of the cells drawn
    assert b.lines == ["no kill for 10 minutes - trying another part of the map"]


def test_the_third_time_with_still_no_kill_the_run_ends() -> None:
    b = Farmer()
    watchdog.start(as_bot(b), 5361)
    run(b, 20 * 60)
    assert len(b.walked) == 2
    assert b.lines[-1] == "no kill for 20 minutes - trying another part of the map"
    with pytest.raises(Stopped):
        run(b, 10 * 60)
    assert b.finished == 1 and b.lines[-1] == "no kill for 30 minutes - stopping the run"


def test_a_kill_starts_everything_again() -> None:
    b = Farmer()
    watchdog.start(as_bot(b), 5361)
    run(b, 20 * 60)                                  # two warnings
    b.kills += 1
    run(b, 9 * 60)
    assert len(b.walked) == 2                       # the minutes start again from the kill
    run(b, 2 * 60)
    assert len(b.walked) == 3 and b.lines[-1] == "no kill for 10 minutes - trying another part of the map"
    assert b.finished == 0                          # the count of warnings started again too


def test_a_trip_away_or_a_long_pause_starts_the_minutes_again() -> None:
    b = Farmer()
    watchdog.start(as_bot(b), 5361)
    run(b, 8 * 60)
    b.clock.advance(watchdog.GAP + 1)               # a town trip inside one turn of the loop
    run(b, 8 * 60)
    assert b.walked == []
    run(b, 8 * 60, map_id=5362)                     # another map: the minutes start again
    assert b.walked == []


def test_off_in_a_dungeon_on_the_walking_assistant_or_at_zero() -> None:
    for setup in ("dungeon", "walk", "zero"):
        b = Farmer(0 if setup == "zero" else 10)
        b.in_instance = setup == "dungeon"
        b.walk_only = setup == "walk"
        watchdog.start(as_bot(b), 5361)
        assert not any(run(b, 60 * 60))
        assert b.walked == [] and b.finished == 0


def test_nowhere_to_walk_only_says_so() -> None:
    b = Farmer()
    b.cells = []
    watchdog.start(as_bot(b), 5361)
    assert not any(run(b, 10 * 60))
    assert b.lines == ["no kill for 10 minutes - trying another part of the map"]


def test_a_farm_of_only_some_names_never_stops_for_it() -> None:
    b = Farmer()
    watchdog.start(as_bot(b), 5361)
    for _i in range(5 * 20):
        b.clock.advance(30)
        watchdog.check(as_bot(b), 5361, None, hunting=True)
    assert len(b.walked) == 5 and b.finished == 0
    assert b.lines[-1] == "no kill for 50 minutes - trying another part of the map"


# ------------------------------------------------------------------ a map with a danger zone

SWAMP = 5281


class InSwamp(Farmer):
    """On Margit Rainforest: the snapshot says which map, and lines are kept with whether spoken."""

    def __init__(self, map_id: int = SWAMP) -> None:
        super().__init__()
        self.map = map_id
        self.spoken: list[str] = []
        self.snaps = 0

    def log(self, line: str, speak: bool = False) -> None:
        super().log(line, speak)
        if speak:
            self.spoken.append(line)

    def snap(self) -> dict[str, Any]:
        self.snaps += 1
        return dict(super().snap(), map={"id": self.map})


ZONE = "the only monsters left are in Poison Swamp"
RETRY = "no kill for {} minutes - trying another part of the map"


def _only_inside(monkeypatch: pytest.MonkeyPatch, answer: Callable[[Any, dict[str, Any]], str | None]) -> None:
    monkeypatch.setattr(zonefarm, "only_inside", answer)


def test_the_zone_is_named_with_every_retry_and_the_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    _only_inside(monkeypatch, lambda _b, _s: "Poison Swamp")
    b = InSwamp()
    watchdog.start(as_bot(b), SWAMP)
    run(b, 20 * 60, map_id=SWAMP)
    with pytest.raises(Stopped):
        run(b, 10 * 60, map_id=SWAMP)
    assert b.spoken == [RETRY.format(10), ZONE, RETRY.format(20), ZONE,
                        "no kill for 30 minutes - stopping the run", ZONE]
    assert b.finished == 1 and len(b.walked) == 2       # the retries walk on as before


def test_a_farm_of_only_some_names_hears_it_each_time(monkeypatch: pytest.MonkeyPatch) -> None:
    _only_inside(monkeypatch, lambda _b, _s: "Poison Swamp")
    b = InSwamp()
    watchdog.start(as_bot(b), SWAMP)
    for _i in range(3 * 20):
        b.clock.advance(30)
        watchdog.check(as_bot(b), SWAMP, None, hunting=True)
    assert b.spoken.count(ZONE) == 3 and b.finished == 0


def test_nothing_more_said_with_monsters_outside_the_zone(monkeypatch: pytest.MonkeyPatch) -> None:
    _only_inside(monkeypatch, lambda _b, _s: None)
    b = InSwamp()
    watchdog.start(as_bot(b), SWAMP)
    run(b, 10 * 60, map_id=SWAMP)
    assert b.spoken == [RETRY.format(10)]


def test_a_map_without_zones_is_not_looked_at(monkeypatch: pytest.MonkeyPatch) -> None:
    def no(_b: Any, _s: dict[str, Any]) -> str | None:
        raise AssertionError("asked")
    _only_inside(monkeypatch, no)
    b = InSwamp(5361)
    watchdog.start(as_bot(b), 5361)
    run(b, 20 * 60)
    with pytest.raises(Stopped):
        run(b, 10 * 60)
    assert b.spoken == [RETRY.format(10), RETRY.format(20), "no kill for 30 minutes - stopping the run"]
    assert b.snaps == 2                             # the two looks for another part of the map, as ever


def test_taken_to_another_map_nothing_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    def no(_b: Any, _s: dict[str, Any]) -> str | None:
        raise AssertionError("asked")
    _only_inside(monkeypatch, no)
    b = InSwamp(1041)                               # the farm's map is 5281
    watchdog.start(as_bot(b), SWAMP)
    run(b, 10 * 60, map_id=SWAMP)
    assert b.spoken == [RETRY.format(10)] and len(b.walked) == 1


def test_a_reading_that_fails_leaves_the_warning_and_its_walk(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_b: Any, _s: dict[str, Any]) -> str | None:
        raise KeyError("entities")
    _only_inside(monkeypatch, broken)
    monkeypatch.delenv("UNCLEFARMER_TESTING")      # as the player runs it: said once, carried on
    b = InSwamp()
    watchdog.start(as_bot(b), SWAMP)
    run(b, 20 * 60, map_id=SWAMP)
    with pytest.raises(Stopped):
        run(b, 10 * 60, map_id=SWAMP)
    assert len(b.walked) == 2 and b.finished == 1
    failed = [line for line in b.lines if line.startswith("looking at the monsters in a danger zone failed")]
    assert len(failed) == 1 and failed[0] not in b.spoken


@pytest.mark.parametrize("lost", [AgentError("the game is gone"), Respawned()])
def test_a_lost_game_or_a_death_while_looking_is_not_swallowed(monkeypatch: pytest.MonkeyPatch,
                                                               lost: Exception) -> None:
    _only_inside(monkeypatch, raising_with(lost))
    b = InSwamp()
    watchdog.start(as_bot(b), SWAMP)
    with pytest.raises(type(lost)):
        run(b, 10 * 60, map_id=SWAMP)
    assert b.walked == []
