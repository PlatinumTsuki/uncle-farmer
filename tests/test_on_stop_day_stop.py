"""The daily stop and the script's on_stop block: the stop is there to stop the farming, and cuts no sale or
tidying that has begun (as at the end of any run, Bot.finish); an on_stop that does farm a public map is
still held to it."""

from __future__ import annotations

from typing import Any

import pytest

from conftest import Clock, as_bot
from test_on_stop_resume import CutBot, play
from unclefarmer.engine import script as S, triggers
from unclefarmer.engine.botparts.base import DayOver, GameLost

TEXT = "on_stop\n  say s0\n  wait 120\n  say s1\nend\nsay m0\n"


class TimedBot(CutBot):
    """check() raises the daily stop once, as the real one does, when its time has come."""

    def __init__(self, stop_at: float, **kw: Any) -> None:
        super().__init__(**kw)
        self.clock: Any = Clock(0.0)
        self.daily_stop_at = stop_at

    def check(self) -> None:
        super().check()
        if self.daily_stop_at and not self.daily_done and self.clock.time() >= self.daily_stop_at:
            self.daily_done = True
            raise DayOver("the day's farming is over")

    def sleep(self, seconds: float) -> None:
        self.clock.advance(seconds)
        super().sleep(seconds)


def test_a_daily_stop_that_falls_during_on_stop_does_not_cut_it() -> None:
    bot = TimedBot(stop_at=50.0)
    got = play(TEXT, bot=bot)
    assert got.error is None and got.said == ["m0", "s0", "s1"]       # s1 follows the stop time, which fell in the wait
    # the stop is back as it was: due, so what comes after is still held to it. (The end of a run spends it
    # itself, Run.guard and Bot.finish, so the way to the end place is not cut.)
    assert bot.daily_done is False
    with pytest.raises(DayOver):
        bot.check()


def test_a_step_script_whose_on_stop_passes_the_stop_time_leaves_it_due_for_what_follows() -> None:
    """A script run as a step of the Before farming list is not the end of the run: the farming that follows
    is still to be stopped by the day's stop, which fell while the step's on_stop ran."""
    bot = TimedBot(stop_at=50.0)
    runner = S.Runner(as_bot(bot), "say step\non_stop\n  wait 120\n  say tidied\nend\n")
    bot.runner = runner
    runner.run()
    assert bot.said == ["step", "tidied"] and bot.clock.time() >= 50.0
    assert bot.daily_done is False and bot.day_pending is False
    with pytest.raises(DayOver):
        bot.check()                  # the next check of the run that goes on ends it, as before
    bot.check()                      # (once: the stop is spent as it fires)


def test_a_stop_that_fell_in_on_stop_and_a_stop_already_spent_stay_apart() -> None:
    bot = TimedBot(stop_at=50.0)
    bot.daily_done = True            # fired in the script's own lines: on_stop ran past it, as ever
    got = play(TEXT, bot=bot)
    assert got.error is None and bot.daily_done is True


def test_the_daily_stop_not_yet_due_when_on_stop_ends_is_left_armed() -> None:
    bot = TimedBot(stop_at=10_000.0)
    got = play(TEXT, bot=bot)
    assert got.error is None and bot.daily_done is False


def test_a_stop_already_spent_before_on_stop_stays_spent() -> None:
    bot = TimedBot(stop_at=10_000.0)
    bot.daily_done = True
    play(TEXT, bot=bot)
    assert bot.daily_done is True


def test_the_stop_that_ended_the_script_does_not_cut_on_stop_either() -> None:
    bot = TimedBot(stop_at=0.5)
    bot.clock.advance(1.0)
    got = play(TEXT, bot=bot)
    assert isinstance(got.error, DayOver) and got.said == ["s0", "s1"]    # (the first line of the script is cut by it)
    assert bot.daily_done is True


def test_the_daily_stop_is_back_where_it_was_when_on_stop_is_cut() -> None:
    bot = TimedBot(stop_at=10_000.0, cuts={"s0": GameLost("gone")})
    got = play(TEXT, bot=bot)
    assert isinstance(got.error, GameLost) and bot.daily_done is False


def test_an_on_stop_that_farms_a_public_map_is_still_cut_by_the_daily_stop() -> None:
    bot = TimedBot(stop_at=50.0)
    got = play("on_stop\n  say s0\n  wait 120\n  farm map=5121 minutes=10\n  say s3\nend\nsay m0\n", bot=bot)
    assert isinstance(got.error, DayOver)
    assert got.said == ["m0", "s0"] and not [c for c in bot.calls if c[0] == "farm"]


def test_an_on_stop_that_calls_a_sub_that_farms_is_still_cut_by_the_daily_stop() -> None:
    bot = TimedBot(stop_at=50.0)
    text = "sub more\n  farm map=5121 minutes=10\nend\non_stop\n  say s0\n  wait 120\n  call more\nend\nsay m0\n"
    got = play(text, bot=bot)
    assert isinstance(got.error, DayOver) and not [c for c in bot.calls if c[0] == "farm"]


def test_a_sub_that_farms_which_on_stop_never_calls_does_not_hold_it_to_the_daily_stop() -> None:
    bot = TimedBot(stop_at=50.0)
    text = "sub idle\n  farm map=5121 minutes=5\nend\non_stop\n  say s0\n  wait 120\n  say s1\nend\nsay m0\n"
    got = play(text, bot=bot)
    assert got.error is None and got.said == ["m0", "s0", "s1"]


def test_called_from_follows_calls_through_subs_and_blocks() -> None:
    text = ("sub a\n  call b\n  call c\nend\nsub b\n  if kills > 0\n    call c\n  end\nend\nsub c\n  say deep\nend\n"
            "sub lone\n  say alone\nend\non_stop\n  repeat 2\n    call a\n  end\nend\nsay m\n")
    _main, subs, on_stop = S.parse(text)
    said = [n.opts["parts"] for n in triggers.called_from(on_stop, subs) if n.kind == "say"]
    assert said == [["deep"]]                    # sub c is read once, however many calls reach it; lone is never reached
    assert triggers.called_from([], subs) == []


def test_called_from_stops_on_subs_that_call_each_other() -> None:
    # (a script like that is refused when it is read; a row or a test may hand-build one all the same)
    subs = {"a": [S.Node("call", 1, "b")], "b": [S.Node("call", 2, "a"), S.Node("say", 3)], "c": [S.Node("say", 4)]}
    got = triggers.called_from([S.Node("call", 9, "a"), S.Node("call", 9, "missing")], subs)
    assert sorted(n.line for n in got) == [1, 2, 3, 9, 9]


def test_a_sub_that_farms_is_reached_through_the_calls_only() -> None:
    _main, subs, on_stop = S.parse("sub idle\n  farm map=5121\nend\nsub tidy\n  say t\nend\non_stop\n  call tidy\nend\nsay m\n")
    assert triggers.farms_public(on_stop, subs)                                   # (every sub: what the whole script asks)
    assert not triggers.farms_public(triggers.called_from(on_stop, subs))
