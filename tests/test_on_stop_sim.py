"""A run cut off inside the script's on_stop block, in the pretend game (tests/simgame.py): the real Run and
the real bot, only the game is pretended. The daily stop and a part carried on after a cut."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

import simgame
from test_day_stop_kept import OVER, day_stop_in, profile, said_by, script, soak
from unclefarmer.engine import resume, triggers
from unclefarmer.engine.botparts.base import GameLost
from unclefarmer.engine.script import Runner

FARM = "end_at here\nfarm minutes=1\n"


def keyed(soak: simgame.Soak) -> None:
    """Soak's run is a script the window would carry on (a plan or script keeps its place)."""
    soak.run.kind = "script"


def cut_at(monkeypatch: pytest.MonkeyPatch, said: str) -> list[str]:
    """The game goes as the script says this (once). What `say` said, in order, is the result."""
    real = Runner._do_say          # pyright: ignore[reportPrivateUsage]
    spoken: list[str] = []
    armed = [True]

    def say(self: Runner, node: Any, bot: Any, opts: dict[str, Any]) -> None:
        text = self._text(node, opts)     # pyright: ignore[reportPrivateUsage]
        if armed[0] and text == said:
            armed[0] = False
            spoken.append(text)
            raise GameLost("the game went", connection=True)
        spoken.append(text)
        real(self, node, bot, opts)
    monkeypatch.setattr(Runner, "_do_say", say)
    return spoken


# ---------------------------------------------------------------- the daily stop falls during on_stop
def test_on_stop_is_not_cut_by_a_daily_stop_that_comes_during_it(sim_env: Callable[..., simgame.SimGame],
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    """The script ended by itself before the stop time, which then fell in the middle of its cleaning
    up: that goes on to its end (the stop is there to stop the farming), as it does after a stop that
    ended the script."""
    game = sim_env()
    day_stop_in(monkeypatch, game, 90)
    s = simgame.Soak(game, FARM + "on_stop\n  say first\n  wait 120\n  say ending done\nend", watchdog=120)
    every = said_by(s)
    s.go()
    assert any("first" in line for line in every), every[-20:]
    assert any("ending done" in line for line in every), every[-20:]
    assert s.run.ended_by_itself and not s.run.failed, s.reason


def test_an_on_stop_that_farms_is_still_cut_by_the_daily_stop(sim_env: Callable[..., simgame.SimGame],
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    game = sim_env()
    # well past the script's own minute of farming: the fight under way when it ends can run past 90 s
    stop = day_stop_in(monkeypatch, game, 200)
    s = simgame.Soak(game, FARM + "on_stop\n  say first\n  farm minutes=10\n  say ending done\nend", watchdog=120)
    every = said_by(s)
    s.go()
    first = next(i for i, line in enumerate(every) if line.endswith("  first"))
    assert any("finished farming" in line for line in every[:first]), every[-20:]     # the stop came in on_stop
    assert not any("ending done" in line for line in every), every[-20:]
    assert OVER in s.reason, every[-20:]
    assert game.clock.time() < stop + 300             # not ten minutes of farming through the stop time


# ---------------------------------------------------------------- carried on after a cut
def test_a_day_script_cut_in_its_after_steps_carries_on_there(sim_env: Callable[..., simgame.SimGame],
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    game = sim_env()
    text = FARM + "on_stop\n  say step one done\n  say step two done\n  say step three done\nend"
    spoken = cut_at(monkeypatch, "step two done")
    first = simgame.Soak(game, text, watchdog=120)
    keyed(first)
    every = said_by(first)
    first.go()
    assert first.run.game_lost and not first.run.ended_by_itself, every[-20:]
    key = first.run.profile
    assert key
    row = resume.get(key)
    cause = resume.on_stop_cause(row or {})
    assert row is not None and cause is not None and cause["path"] == [{"i": 1}] and cause["farmed"] is True
    assert spoken == ["step one done", "step two done"]
    spoken.clear()

    second = simgame.Soak(game, text, watchdog=120)
    keyed(second)
    second.run.resume_row = row
    again = said_by(second)
    second.go()
    assert spoken == ["step two done", "step three done"], again[-20:]      # the step under way again, the rest
    assert not any("farming Spider cave" in line for line in again), again[-20:]     # the farm does not come again
    assert any("carrying on the end of" in line for line in again)
    assert second.run.ended_by_itself and not second.run.failed, second.reason
    assert resume.get(key) is None


def test_the_cleaning_up_after_the_daily_stop_is_carried_on_after_the_stop_time(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch) -> None:
    """The stop time ended the farm, the cleaning up was cut by a lost game, and the game opens again once
    the stop time is past (the farming day is over): the cleaning up still gets done."""
    game = sim_env()
    day_stop_in(monkeypatch, game, 30)
    text = "end_at here\nfarm minutes=10\non_stop\n  say step one done\n  say step two done\n  say step three done\nend"
    spoken = cut_at(monkeypatch, "step two done")
    first = simgame.Soak(game, text, watchdog=120)
    keyed(first)
    first.go()
    assert first.run.game_lost, first.reason
    key = first.run.profile
    assert key
    row = resume.get(key)
    cause = resume.on_stop_cause(row or {})
    assert row is not None and cause is not None and cause["why"] == "stopped" and cause["path"] == [{"i": 1}]
    spoken.clear()

    second = simgame.Soak(game, text, watchdog=120)
    keyed(second)
    second.run.resume_row = row
    again = said_by(second)
    second.go()
    assert OVER not in "".join(again[:6]) and "the day's farming is over - the drop time resets" not in " ".join(again[:3])
    assert spoken == ["step two done", "step three done"], again[-20:]
    assert OVER in second.reason                      # it ends as the stop time ended it
    assert resume.get(key) is None


def test_a_before_step_whose_on_stop_passes_the_stop_time_does_not_let_the_farming_run_on(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch) -> None:
    """A script run as a step of the Before farming list is not the end of the run: its on_stop (which cuts
    no tidying) goes on to its end, and the stop time that fell meanwhile still ends the farming that follows."""
    script("tidy", "say tidying begins\non_stop\n  wait 600\n  say tidying done\nend\n")
    profile(skip_before_on_farm=False, skip_before_ticked=True,
            trigger_sequences={"before": {"steps": [triggers.step("script:tidy")]}})
    game = sim_env()
    stop = day_stop_in(monkeypatch, game, 300)
    s, farmed = soak(game)
    every = said_by(s)
    s.go()
    assert any("tidying done" in line for line in every), every[-20:]        # on_stop was not cut
    assert not [t for t in farmed if t >= stop], every[-20:]                  # ... and the farm did not run on past the stop
    assert OVER in s.reason, every[-20:]
