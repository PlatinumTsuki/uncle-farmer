"""What the alarm makes of a real Run's end. A player's call and the daily stop ring nothing, also for a
tool or a Triggers run (marked failed on any stop); something else that failed with them still does."""

from __future__ import annotations

import types
from pathlib import Path
from typing import Any

import pytest

from conftest import returning
from test_automation_sequences import profile
from test_messages_extra import make as messenger
from test_on_stop_run import play
from test_runner import FarmingRunner
from test_triggers import MarkingRunner, ticks, triggered
from unclefarmer import paths
from unclefarmer.engine import follow, triggers
from unclefarmer.engine.botparts.base import DayOver, Stopped

wx = pytest.importorskip("wx")

from unclefarmer.gui.mainparts import alerts  # noqa: E402


def day_over() -> Stopped:
    return DayOver("the day's farming is over")


def home() -> Stopped:
    stop = Stopped("went home as Bob asked", final=True)
    stop.asked = True
    return stop


def trouble() -> Stopped:
    return Stopped("no Shard Market can be reached")


def step(job: str, must: bool = False) -> dict[str, Any]:
    return triggers.step(job, deterministic=must)


@pytest.mark.parametrize(("stop", "problem"), [(day_over, False), (home, False), (trouble, True)])
def test_a_tool_run_rings_only_for_a_stop_nobody_asked_for(monkeypatch: pytest.MonkeyPatch, stop: Any,
                                                           problem: bool) -> None:
    got = play(monkeypatch, "say m0\n", {"m0": stop()}, kind="tool")
    got.run.stop_event.clear()          # (play sets it after the run, to end its thread)
    assert got.run.failed               # the schedule's history still says so
    assert alerts.is_problem(got.run) is problem


@pytest.mark.parametrize(("stage", "must", "raises", "problem"), [
    ("after", False, {"sell_shards": day_over}, False),
    ("after", False, {"sell_shards": home}, False),
    ("after", True, {"sell_shards": day_over}, False),
    ("before", False, {"sell_shards": day_over}, False),
    ("after", False, {"sell_shards": trouble}, True),
    ("after", True, {"sell_shards": trouble}, True),
    ("after", False, {"sell_shards": trouble, "clean_bag": day_over}, True),
    ("after", False, {"sell_shards": trouble, "clean_bag": home}, True),
    ("before", False, {"sell_shards": trouble, "clean_bag": day_over}, True),
])
def test_a_triggers_run_cut_as_meant_rings_only_for_what_else_failed(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, stage: str, must: bool, raises: dict[str, Any],
        problem: bool) -> None:
    cfg = profile(step("sell_shards", must), step("clean_bag"), stage=stage)
    run, _logs, jobs = triggered(monkeypatch, tmp_path, cfg)
    run.kind, run.text = "trigger", stage
    jobs.raises.update({job: stop() for job, stop in raises.items()})
    run.run()
    assert run.failed and jobs.ran[0] == "sell_shards"
    assert alerts.is_problem(run) is problem


def test_a_farming_step_held_back_by_the_daily_stop_rings_nothing(monkeypatch: pytest.MonkeyPatch,
                                                                   tmp_path: Path) -> None:
    (Path(paths.SCRIPTS) / "farms.mwf").write_text("farm minutes=30\n", encoding="utf-8")
    run, _logs, _jobs = triggered(monkeypatch, tmp_path, profile(step("script:farms"), stage="after"),
                                  plan=(None, "06:00"))
    run.kind, run.text = "trigger", "after"
    run.run()
    assert run.failed and run.expected_end
    assert alerts.is_problem(run) is False


class DayRunner(MarkingRunner):
    """A farm the daily stop ends."""

    def run(self) -> None:
        super().run()
        raise day_over()


@pytest.mark.parametrize("fails", [False, True])
def test_an_after_farming_step_that_failed_rings_though_the_day_ended_the_farm(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fails: bool) -> None:
    cfg = profile(step("sell_shards", must=True), stage="after")
    run, _logs, jobs = triggered(monkeypatch, tmp_path, cfg, runner=DayRunner)
    if fails:
        jobs.raises["sell_shards"] = trouble()
    run.run()
    assert jobs.ran == ["FARMING", "sell_shards"] and run.expected_end
    assert alerts.is_problem(run) is fails


@pytest.mark.parametrize("short", [False, True])
def test_a_come_during_a_farm_rings_only_when_it_couldnt_get_there(monkeypatch: pytest.MonkeyPatch,
                                                                   tmp_path: Path, short: bool) -> None:
    def come_to(bot: Any, name: str, map_id: object = None, cell: object = None) -> str:
        bot.come_short = short
        return "Here!"
    monkeypatch.setattr(follow, "come_to", come_to)
    monkeypatch.setattr(follow, "parse_location", returning((None, None)))
    m = messenger()
    m.fake_host.run = types.SimpleNamespace(bot=None, follows="someoneelse")
    monkeypatch.setattr(m, "idle_bot", returning(types.SimpleNamespace()))
    monkeypatch.setattr(m, "flush_now", returning(None))
    with pytest.raises(Stopped) as came:
        m.cmd_come(1, "Bob", "")             # the stop the message's job raises in a running farm

    class Called(FarmingRunner):
        def run(self) -> None:
            super().run()
            raise came.value
    run, _logs, _jobs = triggered(monkeypatch, tmp_path, ticks(), runner=Called)
    run.run()
    assert run.end_kind == "called_away" and not run.failed
    assert alerts.is_problem(run) is short
