# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false, reportArgumentType=false, reportOptionalMemberAccess=false
# White-box tests: the edges of the run's end (After farming list, shutdown wait, stops), on stand-ins.
"""The edges of what happens when a run ends: every way the game can go during the After farming list, a
list cut twice, a shutdown that waits for a chain and is taken up by the schedules' tick."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from conftest import Clock, returning, stand_in
from test_end_of_run_decisions import HERO, KEY, after_run, finished_with_shutdown, waiting_for_a_chain
from test_health import H, low_red
from test_main_window import FakeRun
from unclefarmer import gamekeys
from unclefarmer.clock import CLOCK
from unclefarmer.engine import chain, resume
from unclefarmer.engine.botparts import health
from unclefarmer.engine.botparts.base import GameBroken, GameLost, Stopped, WrongCharacter
from unclefarmer.gui import main
from unclefarmer.gui.mainparts import runs as runs_part, scheduling
from unclefarmer.link import AgentError


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """The bot's clock, as test_health sets it up for HealthMixin."""
    c = Clock()
    monkeypatch.setattr(CLOCK, "time", c)
    monkeypatch.setattr(health.repair, "check", stand_in(health.repair.check, returning(False)))
    monkeypatch.setattr(gamekeys, "slot_key_list", stand_in(gamekeys.slot_key_list, lambda: ["1", "2", "3", "4", "5"]))
    return c


# ---------------------------------------------------------------- every way the game goes in the After list
@pytest.mark.parametrize("error", [
    GameBroken("the game ran out of memory"), AgentError("no_game"), AgentError("timeout")])
def test_a_game_that_breaks_during_the_after_list_is_lost_and_kept(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                                   error: Exception) -> None:
    run, _logs, jobs = after_run(monkeypatch, tmp_path, app={"after_stop": "close_game"})
    jobs.raises["sell"] = error
    run.run()
    assert jobs.ran == ["sell"]                                   # the list stopped there
    assert run.game_lost and run.failed and not run.ended_by_itself
    row = resume.get(KEY)
    assert row is not None and row.get("stage") == "after"        # the window opens the game again from it
    assert run.bot.finish_calls == 1                              # the way to the end place came before the list


def test_another_character_in_the_game_during_the_after_list_closes_nothing(monkeypatch: pytest.MonkeyPatch,
                                                                            tmp_path: Path) -> None:
    run, _logs, jobs = after_run(monkeypatch, tmp_path, app={"after_stop": "shutdown"})
    jobs.raises["sell"] = WrongCharacter("the logged-in character changed")
    run.run()
    assert jobs.ran == ["sell"]
    assert run.other_character and run.end_kind == "player" and not run.ended_by_itself and not run.game_lost
    assert resume.get(KEY) is None                                # not carried on in a player's game


def test_a_lost_game_in_the_after_list_makes_a_chain_wait_for_it(monkeypatch: pytest.MonkeyPatch,
                                                                 tmp_path: Path) -> None:
    run, _logs, jobs = after_run(monkeypatch, tmp_path)
    run.in_chain = True
    jobs.raises["sell"] = GameLost("the game can't be read: noworld", connection=True)
    run.run()
    state = chain.State(999, [chain.Row(HERO, "plan", "Night")], current=chain.Row(HERO, "plan", "Night"))
    assert chain.after_run(state, False, run.ended_by_itself, run.game_lost, run.drop_spare, run.end_kind) == "wait"


def test_a_list_cut_twice_goes_on_after_what_both_parts_did(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    first, _logs, jobs = after_run(monkeypatch, tmp_path)
    jobs.raises["clean"] = GameLost("the game can't be read: noworld", connection=True)
    first.run()
    assert jobs.ran == ["sell", "clean"]
    row = resume.get(KEY)
    assert row is not None and row.get("after_done") == ["sell_shards"]
    jobs.ran.clear()
    second, _logs2, jobs2 = after_run(monkeypatch, tmp_path)      # (its own stand-in jobs: said to run the same)
    jobs2.ran = jobs.ran
    second.resume_row = dict(row)
    second.run()
    assert jobs2.ran == ["clean"]
    assert second.ended_by_itself and resume.get(KEY) is None


def test_the_day_over_does_not_keep_a_carried_after_list_from_finishing(monkeypatch: pytest.MonkeyPatch,
                                                                       tmp_path: Path) -> None:
    run, _logs, jobs = after_run(monkeypatch, tmp_path, plan=(None, "04:00"))
    run._farms_in_public = lambda: True
    run.resume_row = {"item": "plan:TestRun", "title": "TestRun", "text": resume.fingerprint(run.text),
                      "stage": "after", "after_done": ["sell_shards"]}
    run.run()
    assert jobs.ran == ["clean"] and run.end_kind == ""            # the list isn't farming: the day's end doesn't cut it


def test_the_day_over_still_keeps_a_plain_run_from_starting(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, _logs, jobs = after_run(monkeypatch, tmp_path, plan=(None, "04:00"))
    run._farms_in_public = lambda: True
    run.run()
    assert jobs.ran == [] and run.end_kind == "day_over"


def test_a_row_saved_in_the_after_list_of_another_plan_is_not_taken(monkeypatch: pytest.MonkeyPatch,
                                                                    tmp_path: Path) -> None:
    run, _logs, jobs = after_run(monkeypatch, tmp_path)
    run.resume_row = {"item": "plan:TestRun", "title": "TestRun", "text": resume.fingerprint("another plan"),
                      "stage": "after", "after_done": ["sell_shards"]}
    run.run()
    assert run.bot.ran and jobs.ran == ["sell", "clean"]          # starts from the beginning, the whole list


@pytest.mark.parametrize("done", [None, "sell_shards", 5, [3, None], {"sell_shards": True}])
def test_an_after_done_that_can_t_be_read_skips_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                        done: Any) -> None:
    run, _logs, jobs = after_run(monkeypatch, tmp_path)
    run.resume_row = {"item": "plan:TestRun", "title": "TestRun", "text": resume.fingerprint(run.text),
                      "stage": "after", "after_done": done}
    run.run()
    assert jobs.ran == ["sell", "clean"] and resume.get(KEY) is None


# ---------------------------------------------------------------- the shutdown and the schedules' tick
class Scheduler:
    def __init__(self) -> None:
        self.ticks = 0

    def tick(self, now: Any, start: Any) -> list[Any]:
        self.ticks += 1
        return []


def test_the_schedules_tick_shuts_the_computer_down_when_the_chain_is_over() -> None:
    w, done = finished_with_shutdown()
    waiting_for_a_chain(w)
    w._done(done)
    w.scheduler = Scheduler()
    w.now = lambda: dt.datetime(2026, 1, 5, 6, 30)
    scheduling.SchedulingMixin.schedule_tick(w)
    assert w.shutdowns == 0 and w.shutdown_wanted                 # the chain is still going
    w.chain_state = None
    scheduling.SchedulingMixin.schedule_tick(w)
    assert w.shutdowns == 1 and not w.shutdown_wanted
    scheduling.SchedulingMixin.schedule_tick(w)
    assert w.shutdowns == 1


def test_nothing_is_asked_to_shut_down_without_a_request() -> None:
    w, _done = finished_with_shutdown()
    w.scheduler = Scheduler()
    w.now = lambda: dt.datetime(2026, 1, 5, 6, 30)
    w.shutdown_wanted = False
    scheduling.SchedulingMixin.schedule_tick(w)
    assert w.shutdowns == 0


def test_stop_every_bot_with_a_shutdown_waiting_and_nothing_running_says_both() -> None:
    w, done = finished_with_shutdown()
    waiting_for_a_chain(w)
    w._done(done)
    w.said.clear()
    runs_part.RunsMixin.stop_all(w)
    assert not w.shutdown_wanted and "Shutdown cancelled." in w.said


def test_a_stop_on_a_game_with_nothing_to_stop_leaves_the_shutdown_alone() -> None:
    w, done = finished_with_shutdown()
    w.runs[2] = FakeRun(2)
    w._done(done)
    runs_part.RunsMixin.stop(w, 9)                                 # a game where nothing runs
    assert w.shutdown_wanted




class UnwritableScheduler:
    def tick(self, now: Any, start: Any) -> list[Any]:
        raise OSError("the schedules' file is read-only")


def test_a_schedules_file_that_can_t_be_written_does_not_keep_the_shutdown_from_coming() -> None:
    w, done = finished_with_shutdown()
    waiting_for_a_chain(w)
    w._done(done)
    w.scheduler = UnwritableScheduler()
    w.now = lambda: dt.datetime(2026, 1, 5, 6, 30)
    scheduling.SchedulingMixin.schedule_tick(w)
    assert w.shutdowns == 0 and any("Couldn't save the schedules" in line for line in w.said)
    w.chain_state = None                                           # the chain is over
    scheduling.SchedulingMixin.schedule_tick(w)
    assert w.shutdowns == 1 and not w.shutdown_wanted


# ---------------------------------------------------------------- which stops are the plan's own
def test_a_stop_when_rule_is_marked_as_the_plan_s_own(clock: Clock) -> None:
    h = low_red(H(), hp=900)
    h.watches = [(lambda: True, "time limit reached")]
    with pytest.raises(Stopped) as raised:
        h.look_after()
    assert raised.value.plan_rule is True and raised.value.final


def test_a_stop_for_low_hp_is_no_rule_of_the_plan(clock: Clock) -> None:
    h = low_red(H({"stop_on_panic": True, "panic_below": 25, "panic_after": 10}), hp=200)
    h.low_since = clock.now - 20
    with pytest.raises(Stopped) as raised:
        h.look_after()
    assert not getattr(raised.value, "plan_rule", False)


# ---------------------------------------------------------------- Stop every bot is there for a waiting schedule
class MenuItem:
    def __init__(self) -> None:
        self.enabled = False

    def Enable(self, on: bool) -> None:
        self.enabled = on


class MenuWindow:
    """What sync_action_menus reads: no game running, nothing carried on, no chain."""

    def __init__(self) -> None:
        self.runs: dict[int, Any] = {}
        self.games: list[Any] = []
        self.items = [("plan", "Farm")]
        self.messengers: dict[int, Any] = {}
        self.action_items = {"run_stop_all": MenuItem(), "run_stop": MenuItem()}
        self.scheduler: Any = SimpleNamespace(waiting={})

    def selected_pid(self) -> int | None:
        return 1

    def active_item(self) -> tuple[str, str] | None:
        return self.items[0]


def test_stop_every_bot_is_there_when_only_a_schedule_waits() -> None:
    w = MenuWindow()
    main.MainFrame.sync_action_menus(w)
    assert not w.action_items["run_stop_all"].enabled              # nothing to stop
    w.scheduler.waiting["s"] = "Hero isn't logged in to one available game"
    main.MainFrame.sync_action_menus(w)
    assert w.action_items["run_stop_all"].enabled and not w.action_items["run_stop"].enabled
    del w.scheduler
    main.MainFrame.sync_action_menus(w)                            # a window without a scheduler (a stand-in)
    assert not w.action_items["run_stop_all"].enabled


# ---------------------------------------------------------------- Stop pressed on the After farming list
@pytest.mark.parametrize("after_stop", ["close_game", "shutdown"])
def test_stop_on_the_after_list_closes_nothing_and_arms_no_shutdown(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                                    after_stop: str) -> None:
    from test_after_farming import Jobs
    from test_runner import FarmingRunner, make
    from unclefarmer import scan as scan_mod
    run, links, _logs, _done = make(monkeypatch, tmp_path, runner=FarmingRunner, app={"after_stop": after_stop})
    profile = {"sell_shards_after_farming": True, "clean_bag_after_farming": True}
    monkeypatch.setattr(scan_mod, "scan_and_save",
                        stand_in(scan_mod.scan_and_save, lambda link, character, game_folder="": (dict(profile), {})))
    jobs = Jobs(monkeypatch)

    def stopping(name: str, b: Any) -> int:
        jobs.ran.append(name)
        run.stop_event.set()                             # the player pressed Stop on the list
        return 1
    jobs.job = stopping                                  # type: ignore[method-assign]
    run.run()
    assert jobs.ran == ["sell"]
    assert run.ended_by_itself is False
    assert "closegame" not in links[0].sent
    w, done = finished_with_shutdown()
    done.ended_by_itself, done.after_stop = run.ended_by_itself, run.after_stop
    w.shutdown_wanted = False
    w._done(done)
    assert not w.shutdown_wanted and w.shutdowns == 0


def test_stop_every_bot_is_there_when_a_wait_is_held_for_its_account() -> None:
    w = MenuWindow()
    w.games = [(1, None, None), (2, None, None)]                  # type: ignore[attr-defined]
    held = SimpleNamespace(waiting_until=1.0, account_held="Bob is using the same account")
    w.waiting_bot = lambda pid: held if pid == 2 else None        # type: ignore[attr-defined]
    main.MainFrame.sync_action_menus(w)                           # the held game isn't the selected one
    assert w.action_items["run_stop_all"].enabled and not w.action_items["run_stop"].enabled
