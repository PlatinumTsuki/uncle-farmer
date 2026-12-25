# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false, reportArgumentType=false, reportOptionalMemberAccess=false
# White-box tests: the run's end, the window's shutdown wait and the schedules' wait, on stand-ins.
"""What happens when a run ends or is stopped: the computer's shutdown waits for every chain, transfer and
reopened game and is cancelled by Stop; a character stopped for safety isn't sent back to farm by the
chain; the stop "so you take over" stays where it is; a run carried on keeps where it started and takes
up its After farming list again; a schedule due between two characters of a chain waits, and Stop every
bot keeps a waiting one from starting."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from conftest import Clock, returning, stand_in
from test_after_farming import farming_run
from test_carry_on import make_run
from test_health import H, low_red
from test_main_window import FakeRun, Win
from test_runner import FakeBot, FakeRunner, FakeTally, FarmingRunner, make
from unclefarmer import gamekeys, schedule, settings, stats
from unclefarmer.clock import CLOCK
from unclefarmer.engine.botparts import health
from unclefarmer.engine import chain, resume, runner as R
from unclefarmer.engine.bot import Stopped
from unclefarmer.engine.botparts.base import GameLost
from unclefarmer.gui.mainparts import chain as chain_part, runs as runs_part, scheduling
from unclefarmer.gui.mainparts.transfer import Job

@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """The bot's clock, as test_health sets it up for HealthMixin."""
    c = Clock()
    monkeypatch.setattr(CLOCK, "time", c)
    monkeypatch.setattr(health.repair, "check", stand_in(health.repair.check, returning(False)))
    monkeypatch.setattr(gamekeys, "slot_key_list", stand_in(gamekeys.slot_key_list, lambda: ["1", "2", "3", "4", "5"]))
    return c


HERO = "Hero\x1fS1\x1f1"
KEY = settings.character_profile("Hero", 7, "S1")      # the character the stand-in game shows


# ---------------------------------------------------------------- the computer's shutdown
def finished_with_shutdown() -> tuple[Win, FakeRun]:
    done = FakeRun(1)
    done.ended_by_itself, done._farmed, done.after_stop = True, True, "shutdown"
    w = Win(games=[(1, "Ali", "")], runs={1: done}, s={"after_stop": "shutdown"})
    return w, done


def waiting_for_a_chain(w: Win) -> None:
    w.chain_state = chain.State(2, [chain.Row(HERO, "autopilot")])


def waiting_for_a_transfer(w: Win) -> None:
    w.transfer_job = Job(2, "Hero - Bob")


def waiting_for_a_game(w: Win) -> None:
    w.carry_queue = [(HERO, {}, ("plan", "Night"), 0.0)]


def waiting_for_a_game_to_close(w: Win) -> None:
    w.carry_closing = {HERO}


@pytest.mark.parametrize("wait", [waiting_for_a_chain, waiting_for_a_transfer, waiting_for_a_game,
                                  waiting_for_a_game_to_close])
def test_the_computer_waits_for_a_chain_a_transfer_or_a_game_being_opened_again(wait: Any) -> None:
    w, done = finished_with_shutdown()
    wait(w)
    w._done(done)
    assert w.shutdowns == 0 and w.shutdown_wanted        # nothing runs just now, but something is still to come
    w.shutdown_if_idle()
    assert w.shutdowns == 0
    w.chain_state, w.transfer_job, w.carry_queue, w.carry_closing = None, None, [], set()
    w.shutdown_if_idle()                                 # the last of it is over: now
    assert w.shutdowns == 1 and not w.shutdown_wanted
    w.shutdown_if_idle()
    assert w.shutdowns == 1                              # once


def test_a_pending_shutdown_is_cancelled_by_stop_every_bot() -> None:
    w, done = finished_with_shutdown()
    other = FakeRun(2)
    w.runs[2] = other
    w._done(done)
    assert w.shutdown_wanted                             # waiting for the other bot
    runs_part.RunsMixin.stop_all(w)
    assert not w.shutdown_wanted and other.stops == 1
    w._done(other)
    assert w.shutdowns == 0


def test_a_pending_shutdown_is_cancelled_by_stop() -> None:
    w, done = finished_with_shutdown()
    other = FakeRun(2)
    w.runs[2] = other
    w._done(done)
    runs_part.RunsMixin.stop(w, 2)
    assert not w.shutdown_wanted
    w._done(other)
    assert w.shutdowns == 0


def test_a_shutdown_the_settings_no_longer_ask_for_doesn_t_happen() -> None:
    w, done = finished_with_shutdown()
    other = FakeRun(2)
    w.runs[2] = other
    w._done(done)
    w.s["after_stop"] = "nothing"                        # changed its mind in Settings meanwhile
    w._done(other)
    assert w.shutdowns == 0 and not w.shutdown_wanted


# ---------------------------------------------------------------- a character stopped for safety
class SparingBot(FakeBot):
    """A bot whose character has plenty of drop time left."""

    def drop_to_farm(self, sheet: dict[str, Any]) -> tuple[float, float]:
        return 40000.0, 30000.0


def chain_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, runner: type[FakeRunner]) -> R.Run:
    run, _links, _logs, _done = make(monkeypatch, tmp_path, runner=runner)
    monkeypatch.setattr(R, "Bot", SparingBot)
    run.in_chain = True
    return run


class ThreeDeaths(FarmingRunner):
    def run(self) -> None:
        super().run()
        raise Stopped("died 3 times - stopping; this place may be too hard", final=True)


class TimeLimit(FarmingRunner):
    def run(self) -> None:
        super().run()
        stop = Stopped("time limit reached", final=True)
        stop.plan_rule = True                            # the plan's own stop_when rule
        raise stop


def test_a_character_stopped_for_safety_is_not_sent_back_to_farm(monkeypatch: pytest.MonkeyPatch,
                                                                 tmp_path: Path) -> None:
    run = chain_run(monkeypatch, tmp_path, ThreeDeaths)
    run.run()
    assert run.ended_by_itself and run.drop_spare is None
    state = chain.State(999, [chain.Row(HERO, "plan", "Night")], current=chain.Row(HERO, "plan", "Night"))
    assert chain.after_run(state, False, run.ended_by_itself, run.game_lost, run.drop_spare, run.end_kind) == "next"
    assert chain.next_row(state.rows, chain.done_today(), {}) is None       # done for the day, not done again


def test_a_plan_that_ended_early_is_still_done_again(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run = chain_run(monkeypatch, tmp_path, TimeLimit)
    run.run()
    assert run.drop_spare == 30000.0
    plain = chain_run(monkeypatch, tmp_path, FarmingRunner)
    plain.run()                                          # the plan simply ended
    assert plain.drop_spare == 30000.0


# ---------------------------------------------------------------- the stop "so you take over"
def test_the_low_hp_stop_stays_where_the_character_is(clock: Clock) -> None:
    h = low_red(H({"stop_on_panic": True, "panic_below": 25, "panic_after": 10}), hp=200)
    h.low_since = clock.now - 20
    with pytest.raises(Stopped) as raised:
        h.look_after()
    assert raised.value.stay is True                     # no end place, no After farming, no closing the game


class TakeOver(FarmingRunner):
    def run(self) -> None:
        super().run()
        stop = Stopped("HP stayed under 25% for 10 seconds - stopping so you can take over", final=True)
        stop.stay = True
        raise stop


def test_a_stop_that_stays_runs_no_after_list_and_closes_nothing(monkeypatch: pytest.MonkeyPatch,
                                                                 tmp_path: Path) -> None:
    run, _logs, jobs = farming_run(monkeypatch, tmp_path, True, True, runner=TakeOver,
                                   app={"after_stop": "shutdown"})
    run.run()
    assert jobs.ran == [] and not run.ended_by_itself and run.end_kind == "called_away"
    assert run.bot.finish_calls == 0 and run.after_stop == "shutdown"


# ---------------------------------------------------------------- where a run carried on started
def test_a_run_carried_on_keeps_where_the_first_part_started(monkeypatch: pytest.MonkeyPatch) -> None:
    run = make_run()
    monkeypatch.setattr(run.script, "position", lambda: {"path": [{"i": 2}]})
    run.bot = SimpleNamespace(start_place=(5121, 10, 20), start_name="Wolf Prairie")
    run.save_place()
    row = resume.get("Hero--S1--1")
    assert row is not None and row.get("start") == [5121, 10, 20, "Wolf Prairie"]
    later = make_run()
    later.bot = SimpleNamespace(start_place=(1, 77, 88), start_name="Town")     # where it was carried on from
    later.resume_row = dict(row, text=resume.fingerprint(later.text))
    later._take_place(later.script)
    assert later.bot.start_place == (5121, 10, 20) and later.bot.start_name == "Wolf Prairie"


def test_a_run_lost_before_its_first_save_is_carried_on_with_its_start() -> None:
    from unclefarmer.gui.mainparts.carryon import _row_of
    run = make_run()
    resume.clear("Hero--S1--1")
    run.bot = SimpleNamespace(start_place=(5121, 10, 20), start_name=None)
    row = _row_of(run, "Hero--S1--1", ("plan", "Night"))
    assert row["start"] == [5121, 10, 20, None] and row["item"] == "plan:Night"


@pytest.mark.parametrize("start", [None, "x", [1, 2], [1, 2, "a"], [True, 2, 3], {"map": 1}])
def test_a_saved_start_that_can_t_be_read_changes_nothing(start: Any) -> None:
    run = make_run()
    run.bot = SimpleNamespace(start_place=(1, 77, 88), start_name="Town")
    run.resume_row = {"text": resume.fingerprint(run.text), "start": start, "path": []}
    run._take_place(run.script)
    assert run.bot.start_place == (1, 77, 88) and run.bot.start_name == "Town"


# ---------------------------------------------------------------- the After farming list, cut off
class ChainTally(FakeTally):
    chain = None
    started = 0.0


class Carried(FarmingRunner):
    """A script runner that can be carried on and has no place once it has ended."""

    def resume_from(self, row: dict[str, Any]) -> None:
        pass

    def position(self) -> dict[str, Any] | None:
        return None

    def phase(self) -> tuple[bool, bool]:
        return False, False


def after_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **kw: Any) -> Any:
    run, logs, jobs = farming_run(monkeypatch, tmp_path, True, True, runner=Carried, **kw)
    monkeypatch.setattr(stats, "Tally", ChainTally)
    run.kind = "plan"
    run.profile = KEY
    return run, logs, jobs


def test_a_game_lost_during_the_after_list_is_a_lost_game(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, _logs, jobs = after_run(monkeypatch, tmp_path, app={"after_stop": "close_game"})
    jobs.raises["sell"] = GameLost("the game can't be read: noworld", connection=True)
    run.run()
    assert jobs.ran == ["sell"]
    assert run.game_lost and run.lost_connection and run.failed and not run.ended_by_itself
    row = resume.get(KEY)
    assert row is not None and row.get("stage") == "after"            # the window opens the game again from it


def test_the_after_list_saves_where_it_is(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, _logs, jobs = after_run(monkeypatch, tmp_path)
    seen: list[Any] = []
    job = jobs.job

    def noting(name: str, b: Any) -> int:
        seen.append(resume.get(KEY))
        return job(name, b)
    jobs.job = noting                                    # type: ignore[method-assign]
    run.run()
    assert [(row or {}).get("stage") for row in seen] == ["after", "after"]
    assert (seen[0] or {}).get("after_done") == [] and (seen[1] or {}).get("after_done") == ["sell_shards"]


def test_a_run_carried_on_inside_the_after_list_goes_on_with_it(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, _logs, jobs = after_run(monkeypatch, tmp_path)
    run.resume_row = {"item": "plan:TestRun", "title": "TestRun", "text": resume.fingerprint(run.text),
                      "stage": "after", "after_done": ["sell_shards"]}
    run.run()
    assert jobs.ran == ["clean"]                         # the sale was done: not the farming, not the sale again
    assert not run.bot.ran and run.bot.finish_calls == 0 and run.ended_by_itself      # no farming, no way to the end again
    assert resume.get(KEY) is None             # finished: its place is taken away


def test_an_after_list_changed_since_the_cut_is_done_from_its_first_step(monkeypatch: pytest.MonkeyPatch,
                                                                          tmp_path: Path) -> None:
    run, _logs, jobs = after_run(monkeypatch, tmp_path)
    run.resume_row = {"item": "plan:TestRun", "title": "TestRun", "text": resume.fingerprint(run.text),
                      "stage": "after", "after_done": ["gather", "sell_shards"]}
    run.run()
    assert jobs.ran == ["sell", "clean"]


def test_uncle_farmer_closed_during_the_after_list_keeps_the_run_to_carry_on(monkeypatch: pytest.MonkeyPatch,
                                                                              tmp_path: Path) -> None:
    run, _logs, jobs = after_run(monkeypatch, tmp_path, app={"after_stop": "shutdown"})

    def closing(name: str, b: Any) -> int:
        jobs.ran.append(name)
        run.app_closing = True
        run.stop_event.set()
        raise Stopped("stopped")
    jobs.job = closing                                   # type: ignore[method-assign]
    run.run()
    assert jobs.ran == ["sell"] and not run.ended_by_itself
    row = resume.get(KEY)
    assert row is not None and row.get("stage") == "after"


# ---------------------------------------------------------------- a schedule and the chain, Stop every bot
class Window:
    """Just what start_scheduled and stop_all read."""

    def __init__(self) -> None:
        self.games = [(1, HERO, "")]
        self.runs: dict[int, Any] = {}
        self.started: list[int] = []
        self.said: list[str] = []
        self.scheduler: Any = None
        self.chain_state = None
        self.chain_starting = False

    def scheduled_items(self) -> list[tuple[str, str]]:
        return [("plan", "Farm")]

    def start(self, pid: int, item: tuple[str, str], **kw: Any) -> str:
        self.started.append(pid)
        self.runs[pid] = SimpleNamespace(title=item[1])
        return "started"

    def say(self, text: str, run: Any = None) -> None:
        self.said.append(text)

    def now(self) -> dt.datetime:
        return dt.datetime(2026, 1, 5, 6, 30)

    def cancel_carry_on(self) -> bool:
        return False

    def cancel_shutdown(self) -> None:
        pass

    def cancel_waiting_schedules(self) -> bool:
        return runs_part.RunsMixin.cancel_waiting_schedules(self)


def test_a_schedule_due_between_two_characters_of_a_chain_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "automatic_login_profiles", lambda: [])
    window = Window()
    window.chain_state = chain.State(1, [chain.Row(HERO, "autopilot")])      # between two of its runs
    window.chain_owns = lambda pid, profile=None: chain_part.ChainMixin.chain_owns(window, pid, profile)
    wanted: Any = {"id": "s", "item": "plan:Farm", "character": "Hero"}
    outcome, why = scheduling.SchedulingMixin.start_scheduled(window, wanted, window.now())
    assert outcome == schedule.WAIT and "character chain" in why
    assert window.started == []
    window.chain_state = None                            # the chain is over: it starts
    assert scheduling.SchedulingMixin.start_scheduled(window, wanted, window.now())[0] == schedule.STARTED


def test_stop_every_bot_keeps_a_waiting_schedule_from_starting(tmp_path: Path) -> None:
    now = dt.datetime(2026, 1, 5, 6, 30)
    sched = schedule.Scheduler(str(tmp_path / "schedules.json"))
    made = sched.add({"item": "plan:Farm", "character": "Hero", "repeat": "daily", "time": "06:30", "days": [],
                      "date": "", "enabled": True}, now - dt.timedelta(days=1))
    calls: list[int] = []

    def busy(s: Any, due: Any) -> tuple[str, str]:
        calls.append(1)
        return schedule.WAIT, "Hero's game is busy"
    sched.tick(now + dt.timedelta(seconds=10), busy)
    assert calls == [1] and made["id"] in sched.waiting
    window = Window()
    window.scheduler = sched
    window.now = lambda: now + dt.timedelta(seconds=20)   # type: ignore[method-assign]
    runs_part.RunsMixin.stop_all(window)
    assert sched.waiting == {} and window.said                # told, and the occurrence is written down
    sched.tick(now + dt.timedelta(seconds=40), busy)
    assert calls == [1]                                       # not tried again
    assert [h["outcome"] for h in made["history"]] == ["skipped"]
    assert "stopped by you" in made["history"][0]["detail"]


def waiting_scheduler(tmp_path: Path, **fields: Any) -> tuple[schedule.Scheduler, Any, dt.datetime]:
    now = dt.datetime(2026, 1, 5, 6, 30)
    sched = schedule.Scheduler(str(tmp_path / "schedules.json"))
    made = sched.add({"item": "plan:Farm", "character": "Hero", "repeat": "daily", "time": "06:30", "days": [],
                      "date": "", "enabled": True, **fields}, now - dt.timedelta(days=1))
    sched.tick(now + dt.timedelta(seconds=10), lambda s, due: (schedule.WAIT, "busy"))
    return sched, made, now


def test_a_waiting_occurrence_that_is_too_old_is_left_to_the_tick(tmp_path: Path) -> None:
    sched, made, now = waiting_scheduler(tmp_path)
    assert sched.cancel_waiting(now + schedule.LATE + dt.timedelta(minutes=1), "stopped by you") == []
    assert sched.waiting == {} and made["history"] == []           # the tick writes it down as missed or skipped


def test_a_waiting_schedule_that_is_gone_or_off_is_dropped_quietly(tmp_path: Path) -> None:
    sched, made, now = waiting_scheduler(tmp_path)
    sched.set_enabled(made["id"], False, now)
    sched.waiting[made["id"]] = "busy"
    sched.waiting["gone"] = "busy"
    assert sched.cancel_waiting(now + dt.timedelta(seconds=20), "stopped by you") == []
    assert sched.waiting == {}


def test_a_waiting_once_schedule_is_turned_off_when_it_is_cancelled(tmp_path: Path) -> None:
    sched, made, now = waiting_scheduler(tmp_path, repeat=schedule.ONCE, date="2026-01-05")
    assert [s["id"] for s in sched.cancel_waiting(now + dt.timedelta(seconds=20), "stopped by you")] == [made["id"]]
    assert made["enabled"] is False and made["history"][0]["outcome"] == "skipped"
