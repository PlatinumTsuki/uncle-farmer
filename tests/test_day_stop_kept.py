"""The daily stop (and the other stops raised only once) must not be lost when a task passes over
a failed part. Real Run, real Bot; only the game is pretended (tests/simgame.py).
"""

from __future__ import annotations

import datetime as dt
import os
import threading
from collections.abc import Callable
from typing import Any

import pytest

import simgame
from conftest import Clock, as_bot, returning, stand_in
from unclefarmer import daily, paths, settings
from unclefarmer.engine import chests, town, triggers
from unclefarmer.engine.botparts.base import Stopped
from unclefarmer.engine.runner import Run
from unclefarmer.messages import Messenger

OVER = "the day's farming is over"


def day_stop_in(monkeypatch: pytest.MonkeyPatch, game: simgame.SimGame, seconds: float) -> float:
    """The daily stop, `seconds` of game time from now; the reset blocks right after it."""
    stop = game.clock.time() + seconds

    def plan(_app: dict[str, Any], now: dt.datetime | None = None) -> tuple[dt.datetime, str | None]:
        if game.clock.time() < stop:
            return dt.datetime.fromtimestamp(stop), None
        return dt.datetime.fromtimestamp(stop + 86400), "05:00"
    monkeypatch.setattr(daily, "plan", plan)
    return stop


def profile(**values: Any) -> None:
    settings.save_profile(simgame.NAME, dict(settings.PROFILE_DEFAULTS, **values))


def script(name: str, text: str) -> None:
    with open(os.path.join(paths.SCRIPTS, name + ".mwf"), "w", encoding="utf-8") as f:
        f.write(text)


def soak(game: simgame.SimGame) -> tuple[simgame.Soak, list[float]]:
    """A ten-minute farm, and the game time at which each farm line set out."""
    s = simgame.Soak(game, "end_at here\nfarm minutes=10", watchdog=120)
    farmed: list[float] = []
    log = s.run.on_log

    def on_log(line: str, speak: bool, run: Run) -> None:
        if "  farming Spider cave" in line:              # (each line begins with its time)
            farmed.append(game.clock.time())
        log(line, speak, run)
    s.run.on_log = on_log
    return s, farmed


@pytest.mark.parametrize("stage_step", ["before"])
def test_stop_during_a_before_farming_step_still_ends_the_run(sim_env: Callable[..., simgame.SimGame],
                                                              monkeypatch: pytest.MonkeyPatch,
                                                              stage_step: str) -> None:
    script("pause", "wait 600\n")
    profile(skip_before_on_farm=False, skip_before_ticked=True,     # unticked by the player
            trigger_sequences={stage_step: {"steps": [triggers.step("script:pause")]}})
    game = sim_env()
    stop = day_stop_in(monkeypatch, game, 300)
    s, farmed = soak(game)
    every = said_by(s)
    s.go()
    assert any("script pause" in line for line in every), every[:20]       # the step did run
    assert not [t for t in farmed if t >= stop], every[-20:]           # no farming after the stop
    assert OVER in s.reason, every[-20:]


def secret_room_on() -> None:
    profile(chores={"secret_room": True, "share_trips": True, "trip_lead": 30})


def said_by(s: simgame.Soak) -> list[str]:
    """Every line of the run (Soak keeps only the last ones of a long night)."""
    every: list[str] = []
    log = s.run.on_log

    def on_log(line: str, speak: bool, run: Run) -> None:
        every.append(line)
        log(line, speak, run)
    s.run.on_log = on_log
    return every


def test_stop_during_a_trip_out_of_the_farm_still_ends_the_run(sim_env: Callable[..., simgame.SimGame],
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    secret_room_on()
    game = sim_env()
    stop = day_stop_in(monkeypatch, game, 2.5)          # due while the trip leaves the cave
    s, _farmed = soak(game)
    every = said_by(s)
    s.go()
    assert any("off to the secret room" in line for line in every), every[-20:]
    assert OVER in s.reason, every[-20:]
    assert game.clock.time() < stop + 240       # today: farms on to the end of the plan's ten minutes


def test_home_asked_during_a_step_that_may_fail_is_not_lost(sim_env: Callable[..., simgame.SimGame],
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """A private "home" is taken off the queue and raised once, wherever the bot is: here during a
    Before farming step (a walk), which passes over a failure and goes on."""
    game = sim_env()
    x, y = int(game.world.x), int(game.world.y)
    script("stroll", "go 1503 at %d,%d\n" % (x + 40 if x < 90 else x - 40, y))
    profile(skip_before_on_farm=False, skip_before_ticked=True,
            trigger_sequences={"before": {"steps": [triggers.step("script:stroll")]}})
    s, farmed = soak(game)

    class Host:
        def run_for(self, _pid: int) -> Run:
            return s.run

    asked: list[str] = []
    every = said_by(s)
    log = s.run.on_log

    def on_log(line: str, speak: bool, run: Run) -> None:
        if "script stroll" in line and not asked and run.bot is not None:
            m = Messenger.__new__(Messenger)          # the real command, without its thread
            m.pid, m.host, m.busy, m.clock = os.getpid(), Host(), None, game.clock  # type: ignore[assignment]
            asked.append(str(Messenger.cmd_home(m, 1, "Bob", "")))
        log(line, speak, run)
    s.run.on_log = on_log
    s.go()
    assert asked, every[:20]
    assert not farmed, every[-20:]                    # asked to go home: no farming after that
    assert "as Bob asked" in s.reason, every[-20:]


# ------------------------------------------------ the single places that pass over a stop
def due(clock: Clock) -> Any:
    """A real ReadingMixin (check, sleep) whose daily stop is due."""
    from test_reading import Read
    b = Read()
    b.daily_stop_at = clock.now - 1
    b.daily_reset = "05:00"
    return b


def test_a_town_sale_does_not_pass_over_the_daily_stop(clock: Clock) -> None:
    from unclefarmer.engine.botparts.reading import ReadingMixin
    b = due(clock)
    b.sleep = ReadingMixin.sleep.__get__(b)
    with pytest.raises(Stopped, match=OVER):
        town._try_trip(  # pyright: ignore[reportPrivateUsage]
            as_bot(b), "couldn't sell {item}: {why}", "Wolf Fur", lambda: (b.sleep(1), 1)[1])


def test_a_reading_that_never_stops_a_run_does_not_eat_the_daily_stop(clock: Clock) -> None:
    from unclefarmer.engine.botparts.reading import ReadingMixin
    b = due(clock)
    b.sleep = ReadingMixin.sleep.__get__(b)              # the real wait, which checks the stops
    b.daily_stop_at = clock.now + 0.5                    # due while the chest's loot is waited for
    b.bag_rows = lambda: [{"name": "Wolf Fur", "count": 1}, {"name": "Arnebia", "count": 5}]
    chests._say_loot(as_bot(b), {"wolf fur": 1})  # pyright: ignore[reportPrivateUsage]
    assert clock.now > b.daily_stop_at
    with pytest.raises(Stopped, match=OVER):             # before farming goes on
        getattr(b, "day_gate", b.check)()


def test_a_way_out_of_a_stuck_does_not_pass_over_a_final_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    import test_walking as w
    from unclefarmer import atlas
    ground = w.Map()
    monkeypatch.setattr(atlas, "model", stand_in(atlas.model, lambda mid: ground))
    b = w.MapBot(ground, pos=(5, 5))
    b.stop_event = threading.Event()

    def out_of_potions(*_a: object) -> bool:
        raise Stopped("out of red potions - stopping", final=True)
    b._push_out = out_of_potions                         # type: ignore[method-assign]
    b._walk_out = lambda *_a: False                      # type: ignore[method-assign]
    b._must_stay = lambda _mid: True                     # type: ignore[method-assign]
    with pytest.raises(Stopped, match="red potions"):
        b.get_unstuck("5,5")


def test_the_guard_is_not_cut_short_by_the_daily_stop(clock: Clock) -> None:
    """A run stopped just before the day's end (a full bag): the stop time passes while it defends;
    the walk to the end place must still be made."""
    b = due(clock)
    b.daily_stop_at = clock.now + 5
    done: list[str] = []
    from unclefarmer.engine.botparts.reading import ReadingMixin
    b.sleep = ReadingMixin.sleep.__get__(b)
    b.defend = lambda: b.sleep(10)
    b.finish = lambda: done.append("finish")
    run = Run("farm", "guard", 1, returning(None), returning(None))
    run.guard(as_bot(b))
    assert done == ["finish"]
