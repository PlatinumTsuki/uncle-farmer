"""The daily stop and the players' "home" and "come": what must hold after them."""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from typing import Any

import pytest

import simgame
from conftest import Clock
from test_craft_equipment import cfg as craft_cfg, world  # noqa: F401  # pyright: ignore[reportUnusedImport]
from test_day_stop_kept import OVER, day_stop_in, due, profile, said_by, script, soak
from unclefarmer.engine import craftgear, triggers
from unclefarmer.engine.botparts.base import DayOver, Stopped
from unclefarmer.engine.script import Runner


def test_a_before_script_whose_last_line_passed_over_the_stop_does_not_farm_past_it(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch) -> None:
    """The safety net: a line that passes over a failure (chests._gained, the construction
    scanner without rights) is the last one of a Before farming script."""
    def passes_over(_self: Runner, _node: Any, b: Any, _o: dict[str, Any]) -> None:
        with contextlib.suppress(Exception):
            b.sleep(600)
    monkeypatch.setattr(Runner, "_do_say", passes_over)
    script("pause", "say x\n")
    profile(skip_before_on_farm=False, skip_before_ticked=True,
            trigger_sequences={"before": {"steps": [triggers.step("script:pause")]}})
    game = sim_env()
    stop = day_stop_in(monkeypatch, game, 300)
    s, farmed = soak(game)
    every = said_by(s)
    s.go()
    assert not [t for t in farmed if t >= stop], every[-15:]
    assert OVER in s.reason, every[-15:]


def test_a_script_that_ends_keeps_a_stop_passed_over_before_it(clock: Clock) -> None:
    b = due(clock)
    with pytest.raises(DayOver):
        b.check()
    runner = Runner.__new__(Runner)
    runner.bot, runner.on_stop = b, []
    runner.finish()
    assert b.day_pending


def test_home_during_crafting_still_puts_the_pieces_away(world: Any) -> None:  # noqa: F811
    """"home" is now final: craftgear's tidying (kept pieces stored) is skipped, it ran before."""
    b, g = world(camel=30, claw=30)
    g.grades = [1]
    real = g.confirm
    seen = {"n": 0}

    def confirm(rid: int, fee: int) -> None:
        seen["n"] += 1
        if seen["n"] == 2:
            done = Stopped("went home as Bob asked")
            done.asked, done.final = True, True  # type: ignore[attr-defined]
            raise done
        real(rid, fee)
    g.confirm = confirm
    lines = [dict(craft_cfg()["lines"][0], count=2)]
    with pytest.raises(Stopped):
        craftgear.run(b, craft_cfg(lines=lines, store=True, storage=True))
    assert g.store_visits or g.deposits, b.lines


@pytest.mark.parametrize("back", ["_talents_back", "_medals_back"])
@pytest.mark.parametrize("flag", ["asked", "stay", "gear_broken"])
def test_home_or_come_while_the_usual_ones_go_back_on_does_not_fail_the_run(
        monkeypatch: pytest.MonkeyPatch, back: str, flag: str) -> None:
    from unclefarmer.engine import medals, talents
    from unclefarmer.engine.runner import Run

    def asked(_b: object) -> None:
        done = Stopped("went home as Bob asked", final=True)
        setattr(done, flag, True)
        raise done
    monkeypatch.setattr(talents, "put_back", asked)
    monkeypatch.setattr(medals, "put_back", asked)

    class B:
        p = {"farm_talents": True, "talents_back": True, "farm_medals": True, "medals_back": True}

    said: list[str] = []
    run = Run.__new__(Run)
    run.bot, run.walk, run.ended_by_itself = B(), False, True  # type: ignore[assignment]
    run.farmed = lambda: True  # type: ignore[method-assign]
    run._dead = lambda _b: False  # type: ignore[method-assign]
    run._off_again = lambda _b: None  # type: ignore[method-assign]
    run.stop_event = __import__("threading").Event()
    run.log = lambda line, speak=False: said.append(line)  # type: ignore[method-assign]
    getattr(run, back)()
    assert said and "Bob asked" in said[-1]


def test_a_farming_step_of_the_after_list_leaves_the_stop_spent_for_the_next_step(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """The runner arms the daily stop for a step that farms; once it is over the stop is spent
    again, or the next step (a sale) would be cut by it."""
    from conftest import as_bot
    from test_script import FakeBot

    fake = FakeBot()
    fake.p = {"trigger_sequences": {"after": {"steps": [triggers.step("gather"), triggers.step("clean_bag")]}}}
    bot = as_bot(fake)
    bot.daily_done = True
    seen: list[bool] = []

    def arm() -> None:
        bot.daily_done = False

    def run_step(_b: Any, job: str, window: Callable[[], None] | None, _log: Any) -> None:
        if job == "gather" and window:
            window()
        else:
            seen.append(bot.daily_done)

    monkeypatch.setattr(triggers, "run_step", run_step)
    triggers.run_stage(bot, "after", fake.log, fake.stop_event.is_set, arm)
    assert seen == [True]
