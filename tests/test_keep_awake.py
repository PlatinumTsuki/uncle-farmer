"""Windows is kept from sleeping while the bot works or a schedule waits (keepawake.py, gui/mainparts/awake.py),
unless the application's settings say not to; it may sleep again once nothing is left."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any, cast

import pytest

wx = pytest.importorskip("wx")

from conftest import returning  # noqa: E402
from unclefarmer import jsonio, keepawake, paths, schedule, settings  # noqa: E402
from unclefarmer.gui.mainparts import awake  # noqa: E402
from unclefarmer.gui.mainparts.editing import EditingMixin  # noqa: E402

AWAKE = keepawake.ES_CONTINUOUS | keepawake.ES_SYSTEM_REQUIRED
SLEEP = keepawake.ES_CONTINUOUS
NOW = dt.datetime(2027, 1, 4, 22, 0)


def keeper(took: bool = True) -> tuple[keepawake.KeepAwake, list[int]]:
    asked: list[int] = []

    def ask(flags: int) -> bool:
        asked.append(flags)
        return took
    return keepawake.KeepAwake(ask), asked


def test_windows_is_asked_once_and_only_for_the_system() -> None:
    k, asked = keeper()
    k.want(False)                   # nothing held yet: nothing to take back
    assert asked == []
    k.want(True)
    k.want(True)
    assert asked == [AWAKE] and k.held
    k.want(False)
    k.want(False)
    assert asked == [AWAKE, SLEEP] and not k.held
    assert AWAKE & 0x00000002 == 0                  # never ES_DISPLAY_REQUIRED: the screen may turn off


def test_a_request_windows_refused_is_made_again() -> None:
    k, asked = keeper(took=False)
    k.want(True)
    k.want(True)
    assert asked == [AWAKE, AWAKE] and not k.held


def test_the_real_call_is_taken_by_windows() -> None:
    assert keepawake.set_execution_state(SLEEP)     # (nothing is held by this: the state as it was)


# ---------------------------------------------------------------- what counts as work
class Window(SimpleNamespace):
    def bots_going(self) -> bool:
        return EditingMixin.bots_going(cast(Any, self))


def a_schedule(**fields: Any) -> schedule.Schedule:
    return {"id": "a", "item": "plan:Night", "character": "Hero", "repeat": schedule.DAILY, "time": "06:00",
            "enabled": True, "handled": schedule.stamp(NOW), **fields}


def window(items: list[schedule.Schedule] | None = None, waiting: dict[str, str] | None = None,
           **kw: Any) -> Window:
    scheduler = SimpleNamespace(items=items or [], waiting=waiting or {})
    return Window(**{"runs": {}, "games": [], "scheduler": scheduler, "now": returning(NOW), "destroyed": False,
                     "s": {}, **kw})


def test_nothing_going_and_nothing_to_come() -> None:
    assert not awake.work_under_way(window())
    assert not awake.work_under_way(Window(runs={}, games=[]))       # (no schedules yet)


GOING: list[dict[str, Any]] = [
    {"runs": {7: object()}},                                   # a run, a tool, a walk
    {"chain_state": object()},                                 # a chain between two of its runs
    {"transfer_job": object()},                                # an arnebia transfer between its halves
    {"carry_queue": [object()]},                               # a lost run waiting to carry on
    {"carry_closing": {"Hero"}},                               # ... its game being closed or looked at
    {"login_starts": {"Hero": object()}},                      # a script waiting for its character's game
]


@pytest.mark.parametrize("going", GOING)
def test_anything_going_keeps_the_computer_awake(going: dict[str, Any]) -> None:
    assert awake.work_under_way(window(**going))


def test_a_character_logged_out_for_a_while_keeps_it_awake(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(awake, "waiting_games", returning({7: "Hero"}))
    assert awake.work_under_way(window())


@pytest.mark.parametrize(("fields", "counts"), [
    ({}, True),                                                            # every day: tomorrow at 06:00
    ({"enabled": False}, False),
    ({"repeat": schedule.ONCE, "date": "2027-01-05"}, True),
    ({"repeat": schedule.ONCE, "date": "2027-01-04"}, False),              # over: 06:00 this morning
    ({"repeat": schedule.WEEKLY, "days": []}, False),                      # never comes round
    ({"repeat": schedule.ONCE, "date": "2027-01-04", "time": "21:55", "handled": "2027-01-04 21:00"}, True),
])
def test_a_schedule_with_a_time_ahead_of_it_keeps_it_awake(fields: dict[str, Any], counts: bool) -> None:
    assert awake.work_under_way(window([a_schedule(**fields)])) is counts


def test_a_schedule_waiting_for_its_game_keeps_it_awake() -> None:
    assert awake.work_under_way(window(waiting={"a": "Hero's game is busy"}))


# ---------------------------------------------------------------- the setting and the window
def test_the_box_turns_it_off_and_lets_go_at_once() -> None:
    k, asked = keeper()
    w = window(keep_awake=k, runs={7: object()})
    tick = awake.AwakeMixin.keep_awake_tick
    tick(cast(Any, w))                  # a settings.json with no such key: ticked
    assert asked == [AWAKE]
    w.s["keep_awake"] = False
    tick(cast(Any, w))
    assert asked == [AWAKE, SLEEP]
    w.s["keep_awake"] = True
    tick(cast(Any, w))
    w.runs.clear()
    tick(cast(Any, w))                  # the run ended
    assert asked == [AWAKE, SLEEP, AWAKE, SLEEP]


def test_closing_takes_the_request_back() -> None:
    k, asked = keeper()
    w = window(keep_awake=k, runs={7: object()})
    awake.AwakeMixin.keep_awake_tick(cast(Any, w))
    w.destroyed = True
    awake.AwakeMixin.keep_awake_tick(cast(Any, w))      # a timer still due does nothing
    awake.AwakeMixin.stop_keeping_awake(cast(Any, w))
    assert asked == [AWAKE, SLEEP]


def test_stopping_the_timers_takes_the_request_back() -> None:
    from unclefarmer.gui import main
    k, asked = keeper()
    w = window(keep_awake=k, runs={7: object()})
    awake.AwakeMixin.keep_awake_tick(cast(Any, w))
    timer = SimpleNamespace(Stop=returning(None))
    w.timer = w.awake_timer = timer
    w.stop_keeping_awake = lambda: awake.AwakeMixin.stop_keeping_awake(cast(Any, w))
    main.MainFrame._stop_timers(cast(Any, w))  # pyright: ignore[reportPrivateUsage]
    assert asked == [AWAKE, SLEEP]


def test_an_old_settings_file_gets_the_box_ticked() -> None:
    jsonio.save(paths.SETTINGS, {"speak": False})
    assert settings.load_app()["keep_awake"] is True
    jsonio.save(paths.SETTINGS, {"keep_awake": False})
    assert settings.load_app()["keep_awake"] is False


@pytest.fixture
def frame() -> Iterator[Any]:
    app = wx.GetApp() or wx.App(False)
    window = wx.Frame(None)
    yield window
    window.Destroy()
    app.ProcessPendingEvents()


@pytest.mark.parametrize("ticked", [True, False])
def test_the_settings_window_shows_and_saves_the_box(frame: Any, ticked: bool) -> None:
    from unclefarmer.gui.setup import SetupDialog
    s = settings.load_app()
    s["keep_awake"] = ticked
    d = SetupDialog(frame, s)
    try:
        assert d.keep_awake.GetValue() is ticked
        d.keep_awake.SetValue(not ticked)
        d.apply()
        assert s["keep_awake"] is (not ticked)
    finally:
        d.Destroy()
