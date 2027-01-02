"""Settings, Alerts: the reminder of a paused run, and the alarm sound and Windows notification when
something goes wrong. All off until chosen. A run that ends as it was meant to (its plan, Stop, the
daily stop, the drop time, a player's call) is no trouble."""

from __future__ import annotations

import datetime as dt
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from conftest import Clock, returning
from unclefarmer import schedule, settings, tones
from unclefarmer.engine import resume, script
from unclefarmer.engine.botparts.base import Stopped
from unclefarmer.engine.botparts.farming import FarmingMixin

wx = pytest.importorskip("wx")

from unclefarmer.gui.mainparts import alerts  # noqa: E402


@pytest.fixture(autouse=True)
def played(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    sounds: list[str] = []
    monkeypatch.setattr(tones, "play", sounds.append)
    return sounds


class FakeRun:
    """What the alerts read of a run (the real one is a thread: hashable, as this is)."""

    def __init__(self, name: str, **over: Any) -> None:
        self.character, self.title, self.stop_event = name, "Night", threading.Event()
        self.closed_by_force, self.end_kind, self.failed, self.game_lost = False, "", False, False
        self.safety_stop, self.expected_end = False, False
        self.bot: Any = SimpleNamespace(paused=threading.Event())
        self.__dict__.update(over)


def run(name: str = "Hero", **over: Any) -> FakeRun:
    return FakeRun(name, **over)


class Window(SimpleNamespace):
    """The alerts of a main window, without one."""

    pause_tick = alerts.AlertsMixin.pause_tick
    alert_run_end = alerts.AlertsMixin.alert_run_end
    alert_problems = alerts.AlertsMixin.alert_problems
    raise_alarm = alerts.AlertsMixin.raise_alarm
    close_alerts = alerts.AlertsMixin.close_alerts
    alarm_at = alerts.AlertsMixin.alarm_at


def window(**app: Any) -> Any:
    w: Any = Window(s=dict(app), destroyed=False, runs={}, clock=Clock(), pause_clock={}, notices=[])
    said: list[str] = []
    shown: list[str] = []

    def say(text: str, r: object = None, event: bool = False) -> None:
        said.append(text)
    w.said, w.shown, w.say, w.show_notification = said, shown, say, shown.append
    return w


def real_notifications(w: Any) -> None:
    """The window's own show_notification (window() records the texts instead)."""
    def show(text: str) -> None:
        alerts.AlertsMixin.show_notification(w, text)
    w.show_notification = show


def test_the_settings_are_off_by_default_and_kept_as_app_settings() -> None:
    assert settings.APP_DEFAULTS["pause_reminder"] is False
    assert settings.APP_DEFAULTS["alarm_sound"] is False and settings.APP_DEFAULTS["alarm_notify"] is False
    assert settings.APP_DEFAULTS["pause_reminder_minutes"] == 5
    assert settings.AppSettings().pause_reminder_minutes == 5


# ---------------------------------------------------------------- the reminder of a paused run
def paused(w: Any, name: str = "Hero", pid: int = 1) -> FakeRun:
    r = run(name)
    r.bot.paused.set()
    w.runs[pid] = r
    return r


def test_off_nothing_is_said_however_long_the_pause(played: list[str]) -> None:
    w = window()
    paused(w)
    for _turn in range(3):
        w.clock.advance(3600)
        w.pause_tick()
    assert not w.said and not played


def test_a_paused_run_is_told_of_every_few_minutes(played: list[str]) -> None:
    w = window(pause_reminder=True, pause_reminder_minutes=2)
    paused(w)
    w.pause_tick()                          # the pause seen: counting starts
    w.clock.advance(119)
    w.pause_tick()
    assert not w.said
    w.clock.advance(2)
    w.pause_tick()
    assert w.said == ["Hero is still paused"] and played == ["reminder"]
    w.clock.advance(100)
    w.pause_tick()
    assert len(w.said) == 1
    w.clock.advance(21)
    w.pause_tick()
    assert len(w.said) == 2


def test_going_on_before_the_time_says_nothing_and_a_new_pause_starts_over(played: list[str]) -> None:
    w = window(pause_reminder=True)
    r = paused(w)
    w.pause_tick()
    w.clock.advance(200)
    r.bot.paused.clear()
    w.pause_tick()
    w.clock.advance(200)
    r.bot.paused.set()
    w.pause_tick()
    w.clock.advance(200)
    w.pause_tick()
    assert not w.said and not played


def test_a_stopped_run_is_forgotten_and_two_games_sound_once(played: list[str]) -> None:
    w = window(pause_reminder=True, pause_reminder_minutes=1)
    paused(w)
    paused(w, "Bob", 2)
    w.pause_tick()
    w.clock.advance(61)
    w.pause_tick()
    assert sorted(w.said) == ["Bob is still paused", "Hero is still paused"] and played == ["reminder"]
    del w.runs[1], w.runs[2]                # Stop, or the game closed during the pause
    w.clock.advance(120)
    w.pause_tick()
    assert len(w.said) == 2 and w.pause_clock == {}


def test_a_run_with_no_bot_yet_and_a_closed_window_are_left_alone(played: list[str]) -> None:
    w = window(pause_reminder=True, pause_reminder_minutes=1)
    w.runs[1] = run(bot=None)
    w.pause_tick()
    w.destroyed = True
    paused(w, "Bob", 2)
    w.clock.advance(600)
    w.pause_tick()
    assert not w.said


# ---------------------------------------------------------------- what counts as trouble
@pytest.mark.parametrize(("over", "problem"), [
    ({}, False),                                                  # the plan's end, a walk arrived
    ({"safety_stop": True}, True),                                # potions, deaths, HP, gear...
    ({"safety_stop": True, "expected_end": True}, False),         # drop time, a player's call, the day
    ({"safety_stop": True, "end_kind": "done"}, False),
    ({"safety_stop": True, "end_kind": "day_over"}, False),
    ({"safety_stop": True, "end_kind": "called_away"}, True),     # stop and let me take over (HP low)
    ({"safety_stop": True, "end_kind": "refused"}, True),
    ({"end_kind": "stuck"}, True),
    ({"failed": True}, True),                                     # an error, a crash, a failing step
    ({"game_lost": True}, True),
    ({"failed": True, "end_kind": "day_over"}, True),
    ({"failed": True, "end_kind": "player"}, False),              # another character came in, or paused game gone
    ({"failed": True, "game_lost": True, "closed_by_force": True}, False),
    # a tool or Triggers run is marked failed on any stop, an expected one too
    ({"failed": True, "expected_end": True}, False),
    ({"failed": True, "expected_end": True, "safety_stop": True, "end_kind": "called_away"}, False),
    ({"failed": True, "expected_end": True, "trouble": True}, True),      # a step of a list failed too
    ({"failed": True, "expected_end": True, "game_lost": True}, True),
    ({"expected_end": True, "end_kind": "stuck"}, True),
])
def test_only_an_end_nobody_asked_for_is_trouble(over: dict[str, Any], problem: bool) -> None:
    assert alerts.is_problem(run(**over)) is problem


def test_the_players_own_stop_is_never_trouble() -> None:
    r = run(failed=True, safety_stop=True)
    r.stop_event.set()
    assert alerts.is_problem(r) is False


def test_the_alarm_sounds_once_for_ends_at_once_and_each_is_notified(played: list[str]) -> None:
    w = window(alarm_sound=True, alarm_notify=True)
    w.alert_run_end(run(failed=True), "lost the connection to the game")
    w.alert_run_end(run("Bob", failed=True), "lost the connection to the game")
    assert played == ["alarm"]
    assert w.shown == ["Hero: lost the connection to the game", "Bob: lost the connection to the game"]
    w.clock.advance(alerts.ALARM_GAP)
    w.alert_run_end(run(failed=True), "again")
    assert played == ["alarm", "alarm"]


@pytest.mark.parametrize(("app", "sounds", "notices"), [
    ({}, 0, 0), ({"alarm_sound": True}, 1, 0), ({"alarm_notify": True}, 0, 1)])
def test_each_box_is_its_own(app: dict[str, Any], sounds: int, notices: int, played: list[str]) -> None:
    w = window(**app)
    w.alert_run_end(run(failed=True), "lost")
    w.alert_problems([])
    assert len(played) == sounds and len(w.shown) == notices


def test_a_good_end_raises_nothing(played: list[str]) -> None:
    w = window(alarm_sound=True, alarm_notify=True)
    w.alert_run_end(run(), "finished")
    assert not played and not w.shown


def test_a_notification_windows_refuses_leaves_the_sound(monkeypatch: pytest.MonkeyPatch,
                                                         played: list[str]) -> None:
    errors: list[str] = []

    class Refused:
        def __init__(self, *args: object, **kwargs: object) -> None:
            raise RuntimeError("refused")
    monkeypatch.setattr(alerts.wx.adv, "NotificationMessage", Refused)

    def noted(e: BaseException, where: str) -> None:
        errors.append(where)
    monkeypatch.setattr(alerts, "carry_on", noted)
    w = window(alarm_sound=True, alarm_notify=True)
    real_notifications(w)
    w.alert_run_end(run(failed=True), "lost")
    assert played == ["alarm"] and errors == ["showing a Windows notification"]


def test_the_notifications_kept_are_closed_with_the_window(monkeypatch: pytest.MonkeyPatch) -> None:
    closed: list[str] = []

    class Note:
        def __init__(self, title: str, message: str, parent: object = None) -> None:
            self.message = message

        def Show(self) -> bool:      # noqa: N802 - (wx's own name)
            return True

        def Close(self) -> bool:     # noqa: N802
            closed.append(self.message)
            return True
    monkeypatch.setattr(alerts.wx.adv, "NotificationMessage", Note)
    w = window(alarm_notify=True)
    real_notifications(w)
    for n in range(alerts.NOTICES_KEPT + 2):
        w.raise_alarm(str(n))
    w.close_alerts()
    assert closed == [str(n) for n in range(2, alerts.NOTICES_KEPT + 2)]


# ---------------------------------------------------------------- the drop time used up is an expected end
def test_the_drop_time_used_up_stops_as_a_normal_end() -> None:
    bot = SimpleNamespace(drop_to_farm=returning((0.0, 0.0)), finish=returning(None), log=returning(None))
    with pytest.raises(Stopped) as stop:
        FarmingMixin.drop_time_check(cast(Any, bot), {})
    assert stop.value.normal_end is True and str(stop.value) == "drop time used up"


def test_a_day_over_in_a_kept_place_is_still_one_after_carrying_on() -> None:
    again = script.Runner._stop_again({"why": "stopped", "normal_end": True})  # pyright: ignore[reportPrivateUsage]
    assert again.normal_end is True
    row: dict[str, Any] = {resume.ON_STOP: {"why": "stopped", "normal_end": True, "path": []}}
    cause = resume.on_stop_cause(row)
    assert cause is not None and cause["normal_end"] is True


# ---------------------------------------------------------------- the schedules' misses
def scheduler(tmp_path: Path, **fields: Any) -> schedule.Scheduler:
    sch = schedule.Scheduler(str(tmp_path / "schedules.json"))
    sch.add({"item": "plan:Night", "character": "Hero", "repeat": schedule.DAILY, "time": "06:00", **fields},
            at("2027-01-01 07:00"))
    return sch


def at(text: str) -> dt.datetime:
    return dt.datetime.strptime(text, "%Y-%m-%d %H:%M")


def test_a_miss_a_skip_and_a_failed_start_are_the_ticks_problems(tmp_path: Path) -> None:
    sch = scheduler(tmp_path)
    sch.items[0]["handled"] = "2027-01-01 07:00"
    sch.tick(at("2027-01-03 12:00"), returning((schedule.STARTED, "")))          # (the app was closed)
    assert len(sch.problems) == 1 and "missed" in sch.problems[0]
    sch.tick(at("2027-01-03 12:01"), returning((schedule.STARTED, "")))
    assert sch.problems == []
    sch.tick(at("2027-01-04 06:00"), returning((schedule.FAILED, "the plan is gone")))
    assert len(sch.problems) == 1 and "couldn't start" in sch.problems[0]
    sch.tick(at("2027-01-05 06:00"), returning((schedule.STARTED, "in Hero's game")))
    assert sch.problems == []


def test_a_wait_is_no_problem_until_it_is_too_late(tmp_path: Path) -> None:
    sch = scheduler(tmp_path)
    sch.items[0]["handled"] = "2027-01-03 07:00"
    busy = returning((schedule.WAIT, "the game is busy"))
    sch.tick(at("2027-01-04 06:00"), busy)
    assert sch.problems == []
    sch.tick(at("2027-01-04 08:00"), busy)
    assert len(sch.problems) == 1 and "skipped" in sch.problems[0]


def test_stop_every_bots_skips_are_the_players_own_and_ring_nothing(tmp_path: Path) -> None:
    sch = scheduler(tmp_path)
    sch.items[0]["handled"] = "2027-01-03 07:00"
    sch.tick(at("2027-01-04 06:00"), returning((schedule.WAIT, "busy")))
    sch.cancel_waiting(at("2027-01-04 06:01"), "stopped by you")
    assert sch.problems == []
