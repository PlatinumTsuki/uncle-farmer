"""The "what if" cases of the daily stop (with test_day_stop_kept.py)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from typing import Any

import pytest

import simgame
from conftest import Clock, as_bot, returning, stand_in
from test_craft_equipment import cfg as craft_cfg, world  # noqa: F401  # pyright: ignore[reportUnusedImport]
from test_day_stop_kept import OVER, day_stop_in, due, profile, said_by, script, soak
from unclefarmer import messages
from unclefarmer.engine import craftgear, follow, runner, triggers
from unclefarmer.engine.botparts.base import DayOver, Stopped
from unclefarmer.engine.botparts.reading import ReadingMixin
from unclefarmer.engine.runner import Run


def test_check_raises_once_so_the_cleaning_up_works_and_the_gate_again(clock: Clock) -> None:
    b = due(clock)
    with pytest.raises(DayOver) as e:
        b.check()
    assert e.value.final
    b.check()                                     # closing a menu, putting things back: free to go
    for _n in range(2):
        with pytest.raises(DayOver):
            b.day_gate()


def test_the_gate_waits_in_a_dungeon_and_leaves_stop_its_words(clock: Clock) -> None:
    b = due(clock)
    with pytest.raises(DayOver):
        b.check()
    b.in_instance = True  # type: ignore[attr-defined]
    b.day_gate()
    b.in_instance = False  # type: ignore[attr-defined]
    b.stop_event.set()
    b.day_gate()
    with pytest.raises(Stopped, match="stopped by you"):
        b.check()


def test_the_gate_is_silent_with_no_daily_stop(clock: Clock) -> None:
    b = due(clock)
    b.daily_stop_at = 0.0
    b.check()
    b.day_gate()


def test_on_stop_runs_whole_after_the_daily_stop(sim_env: Callable[..., simgame.SimGame],
                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    game = sim_env()
    day_stop_in(monkeypatch, game, 20)
    s = simgame.Soak(game, "end_at here\nfarm minutes=10\non_stop\n  wait 5\n  say ending done\nend", watchdog=120)
    every = said_by(s)
    s.go()
    assert any("ending done" in line for line in every), every[-30:]
    assert OVER in s.reason


def test_the_after_list_runs_whole_after_the_daily_stop_but_farms_nothing(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch) -> None:
    script("one", "wait 30\n")
    script("again", "farm minutes=5\n")
    script("two", "say second step done\n")
    steps = [triggers.step("script:one"), triggers.step("script:again"), triggers.step("script:two")]
    profile(trigger_sequences={"after": {"steps": steps}})
    game = sim_env()
    stop = day_stop_in(monkeypatch, game, 20)
    s, farmed = soak(game)
    every = said_by(s)
    s.go()
    assert any("second step done" in line for line in every), every[-30:]
    assert len(farmed) == 1 and farmed[0] < stop, every[-30:]


def test_a_stop_time_passing_in_the_after_list_cuts_no_step(sim_env: Callable[..., simgame.SimGame],
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """Farming ended on its own before the stop time, which then passes during an errand: the errand
    goes on, and the run stays one that ended by itself."""
    script("one", "wait 600\nsay first step done\n")
    script("two", "say second step done\n")
    profile(trigger_sequences={"after": {"steps": [triggers.step("script:one"), triggers.step("script:two")]}})
    game = sim_env()
    day_stop_in(monkeypatch, game, 300)
    s = simgame.Soak(game, "end_at here\nfarm minutes=1", watchdog=120)
    every = said_by(s)
    s.go()
    assert any("first step done" in line for line in every), every[-30:]
    assert any("second step done" in line for line in every)
    assert s.run.ended_by_itself and not s.run.failed


def test_a_farm_step_stopped_in_a_triggers_list_leaves_the_other_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[str] = []

    class B:
        p = {"trigger_sequences": {"after": {"steps": [triggers.step("gather"), triggers.step("clean_bag")]}}}
        day_pending = False

        def sleep(self, _s: float) -> None:
            pass

    def step(b: B, job: str, *_a: object) -> None:
        ran.append(job)
        if job == "gather":
            b.day_pending = True
            raise DayOver("over")
    monkeypatch.setattr(triggers, "run_step", step)
    b = B()
    done = triggers.run_stage(as_bot(b), "after", lambda *_a: None, lambda: False)
    assert done == [("gather", False), ("clean_bag", True)] and not b.day_pending


def test_the_farming_window_keeps_a_stop_that_was_passed_over(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    """A custom stop time far from the reset blocks no start: arming the next day's stop must not
    throw away today's, passed over in a Before farming list."""
    b = due(clock)
    b.sleep = ReadingMixin.sleep.__get__(b)
    with pytest.raises(DayOver):
        b.check()
    run = Run("farm", "window", 1, returning(None), returning(None))
    run.bot = as_bot(b)
    monkeypatch.setattr(runner.daily, "plan", stand_in(runner.daily.plan,
                                                      returning((dt.datetime(2030, 1, 1, 12, 0), None))))
    with pytest.raises(DayOver):
        run.farming_window()
    Run._farming_over(as_bot(b))  # pyright: ignore[reportPrivateUsage]  # the after list: armed again for its farm step
    run.farming_window()
    assert b.daily_done is False and b.day_pending is False


def test_come_and_home_stops_are_final(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    """The jobs the real commands queue (not following anyone): no task may pass over their stop."""
    jobs: list[Callable[[Any], object]] = []

    class Host:
        def run_for(self, _pid: int) -> object:
            return type("R", (), {"bot": object(), "walk": False, "follows": None})()

    class B:
        end_place: object = None

        def go_home(self, tries: int = 1) -> bool:
            return True

    m = messages.Messenger.__new__(messages.Messenger)
    m.pid, m.host, m.clock = 1, Host(), clock  # type: ignore[assignment]
    def queue(job: Callable[[Any], object], first: str | None, to: int, name: str, ends: float | None = None) -> None:
        jobs.append(job)
    monkeypatch.setattr(m, "chore", stand_in(m.chore, queue))
    monkeypatch.setattr(m, "send", returning(None))
    monkeypatch.setattr(follow, "come_to", stand_in(follow.come_to, returning("coming")))
    messages.Messenger.cmd_come(m, 1, "Bob", "")
    messages.Messenger.cmd_home(m, 1, "Bob", "")          # no start place: the hearthstone
    for job, stay in zip(jobs, (True, False)):
        with pytest.raises(Stopped) as e:
            job(B())
        assert e.value.final and bool(getattr(e.value, "stay", False)) is stay
        assert bool(getattr(e.value, "asked", False)) is not stay


def test_following_does_not_pass_the_daily_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    from test_follow_extra import FollowBot

    class Due(FollowBot):
        def day_gate(self) -> None:
            raise DayOver("over")

    def never(*_a: object) -> None:
        raise AssertionError("followed on")
    b = Due([{"self": {"id": 1}, "map": {"id": 1041}, "entities": []}])
    b.look_after = never  # type: ignore[assignment]
    with pytest.raises(DayOver):
        follow._follow(as_bot(b), "Bob")  # pyright: ignore[reportPrivateUsage]


def test_crafted_pieces_are_still_put_away_at_the_daily_stop(world: Any) -> None:  # noqa: F811
    b, g = world(camel=30, claw=30)
    g.grades = [1]
    real = g.confirm
    seen = {"n": 0}

    def confirm(rid: int, fee: int) -> None:
        seen["n"] += 1
        if seen["n"] == 2:
            raise DayOver("the day's farming is over")
        real(rid, fee)
    g.confirm = confirm
    lines = [dict(craft_cfg()["lines"][0], count=2)]
    with pytest.raises(DayOver):
        craftgear.run(b, craft_cfg(lines=lines, store=True, storage=True))
    assert g.store_visits or g.deposits, b.lines
