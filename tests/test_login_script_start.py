"""A script whose `login` line names a character, started by hand (F5, Start, the Pause key): it runs
in that character's game, else one at the login screen, else one opened for it - and starts by itself
once that game is there (docs/SCRIPTING.md)."""

from __future__ import annotations

import os
from typing import Any

import pytest

from unclefarmer import paths, settings
from unclefarmer.engine import plan as plans

from conftest import Clock

pytest.importorskip("wx")

from unclefarmer.gui import main as gui_main  # noqa: E402
from unclefarmer.gui.mainparts import runs as runs_part, scheduling  # noqa: E402

HERO = settings.character_profile("Hero", 7, "S1")
BOB = settings.character_profile("Bob", 8, "S1")
NIGHT = ("script", "night")          # login "Bob - S1"
PLAIN = ("script", "plain")          # no login line


class Run:
    """The run start() makes: kept as it was set up, never started for real."""

    def __init__(self, text: str, title: str, pid: int, *_args: object, **_kw: object) -> None:
        self.text, self.title, self.pid = text, title, pid
        self.profile: str | None = None
        self.expected_profile: str | None = None
        self.bot = None
        self.stopped = False

    def start(self) -> None: ...

    def stop(self) -> None:
        self.stopped = True


class Timer:
    def __init__(self, *_args: object) -> None:
        self.going = False

    def IsRunning(self) -> bool:
        return self.going

    def Start(self, _ms: int) -> None:
        self.going = True

    def Stop(self) -> None:
        self.going = False


class Frame:
    """A stand-in main window. Whatever it doesn't define is MainFrame's own method, bound here."""

    def __init__(self, *games: tuple[int, str | None], selected: int | None = 1,
                 runs: dict[int, Any] | None = None) -> None:
        self.games = [(pid, name, "") for pid, name in games]
        self.selected = selected if games else None
        self.item: tuple[str, str] = NIGHT
        self.items = [NIGHT, PLAIN]
        self.runs: dict[int, Any] = dict(runs or {})
        self.messengers: dict[int, Any] = {}
        self.pending_logins: dict[str, float] = {}
        self.login_starts: dict[str, Any] = {}
        self.opened_games: dict[int, float] = {}
        self.s: dict[str, Any] = {}
        self.clock = Clock()
        self.last_line: dict[int, str] = {}
        self.destroyed = False
        self.said: list[str] = []
        self.opened = 0                       # game windows opened
        self.cannot_open = ""                 # why opening one fails
        self.selects: list[int] = []

    def __getattr__(self, name: str) -> Any:
        attr = getattr(gui_main.MainFrame, name)
        return attr.__get__(self) if callable(attr) and hasattr(attr, "__get__") else attr

    def refresh_games(self) -> None: ...
    def label_games(self) -> None: ...
    def update_buttons(self) -> None: ...
    def poll(self) -> None: ...
    def Bind(self, *_args: object) -> None: ...
    def on_log(self, *_args: object) -> None: ...
    def on_done(self, *_args: object) -> None: ...
    def locate(self, *_args: object) -> None: ...
    def last_seen(self, *_args: object) -> None: ...

    def selected_pid(self) -> int | None:
        return self.selected

    def selected_item(self) -> tuple[str, str]:
        return self.item

    def select_game(self, pid: int) -> None:
        self.selects.append(pid)

    def open_client_for_login(self) -> str | None:
        if self.cannot_open:
            return self.cannot_open
        self.opened += 1
        return None

    def say(self, text: str, run: object = None, event: bool = False) -> None:
        self.said.append(text)


@pytest.fixture(autouse=True)
def boxes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Two saved characters and their scripts; the message boxes a start shows are kept."""
    shown: list[str] = []

    def box(_frame: object, text: str) -> None:
        shown.append(text)

    def profiles() -> list[tuple[str, str]]:
        return [(HERO, "farmers@example.com"), (BOB, "farmers@example.com")]
    monkeypatch.setattr(settings, "automatic_login_profiles", profiles)
    monkeypatch.setattr(runs_part, "error", box)
    monkeypatch.setattr(runs_part, "Run", Run)
    monkeypatch.setattr(runs_part.wx, "Timer", Timer)
    assert paths.SCRIPTS                                  # (the test's own folder, conftest)
    for (_kind, name), text in ((NIGHT, 'login "Bob - S1"\nwait 1\n'), (PLAIN, "wait 1\n")):
        with open(plans.script_path(name), "w", encoding="utf-8") as f:
            f.write(text)
    return shown


def press(frame: Frame, pid: int | None = None, item: tuple[str, str] | None = None) -> None:
    runs_part.RunsMixin.start(frame, pid, item)  # type: ignore[arg-type]


def tick(frame: Frame) -> None:
    runs_part.RunsMixin.login_tick(frame)  # type: ignore[arg-type]


def started(frame: Frame) -> list[tuple[int, str, str | None]]:
    return [(pid, run.title, run.expected_profile) for pid, run in frame.runs.items() if isinstance(run, Run)]


def test_it_runs_in_its_character_s_game_not_the_picked_one() -> None:
    frame = Frame((1, HERO), (2, BOB))
    press(frame)
    assert started(frame) == [(2, "night", BOB)] and frame.selects == [2] and frame.opened == 0


def test_the_picked_game_is_its_character_s() -> None:
    frame = Frame((1, BOB), (2, HERO))
    press(frame)
    assert started(frame) == [(1, "night", BOB)] and frame.selects == []


def test_its_character_s_game_comes_before_the_picked_login_screen() -> None:
    frame = Frame((1, None), (2, BOB))
    press(frame)
    assert started(frame) == [(2, "night", BOB)]


def test_else_a_game_at_the_login_screen() -> None:
    frame = Frame((1, HERO), (2, None))
    press(frame)
    assert started(frame) == [(2, "night", BOB)] and frame.opened == 0


def test_the_picked_login_screen_is_taken_even_beside_another() -> None:
    frame = Frame((1, None), (2, None), selected=2)
    press(frame)
    assert started(frame) == [(2, "night", BOB)] and frame.selects == []


def test_two_login_screens_beside_a_picked_game_in_use_stop_it_as_documented() -> None:
    frame = Frame((1, HERO), (2, None), (3, None))
    press(frame)
    assert started(frame) == [] and frame.opened == 0 and frame.login_starts == {}
    assert "more than one signed-out game" in frame.said[-1]


def test_else_a_game_is_opened_and_the_script_starts_once_it_is_there() -> None:
    frame = Frame((1, HERO))
    press(frame)
    assert started(frame) == [] and frame.opened == 1 and list(frame.login_starts) == [BOB]
    assert frame.login_timer.going and frame.said == ["opening a game for Bob - S1"]
    assert runs_part.stoppable(frame, 1) and runs_part.stoppable(frame, None)
    tick(frame)                                             # not there yet
    assert started(frame) == [] and frame.opened == 1
    frame.games.append((9, None, ""))
    tick(frame)
    assert started(frame) == [(9, "night", BOB)] and frame.login_starts == {} and not frame.login_timer.going
    assert frame.s["last_run"] == "script:night"


def test_with_no_game_at_all_it_starts_too() -> None:
    frame = Frame()
    press(frame)                                            # the Pause key: F5 is greyed with no game
    assert frame.opened == 1
    frame.games.append((9, None, ""))
    tick(frame)
    assert started(frame) == [(9, "night", BOB)]


def test_a_game_that_can_t_be_opened_is_said_and_nothing_waits() -> None:
    frame = Frame((1, HERO))
    frame.cannot_open = "Couldn't start the game"
    press(frame)
    assert frame.said == ["Couldn't start the game"] and frame.login_starts == {} and started(frame) == []


def test_a_character_logged_out_for_a_while_is_left_to_come_back(monkeypatch: pytest.MonkeyPatch) -> None:
    def waits(_frame: object) -> dict[int, str]:
        return {2: BOB}
    monkeypatch.setattr(runs_part, "waiting_games", waits)
    frame = Frame((1, None), (2, None))
    press(frame)
    assert started(frame) == [] and frame.opened == 0 and frame.login_starts == {}
    assert "logs back in by itself" in frame.said[-1]


@pytest.mark.parametrize("by_stop", ["stop", "stop_all"])
def test_stop_keeps_a_waiting_script_from_starting(by_stop: str) -> None:
    frame = Frame((1, HERO))
    press(frame)
    getattr(runs_part.RunsMixin, by_stop)(frame)
    assert frame.login_starts == {} and frame.said[-1] == "night (script) for Bob - S1 won't start."
    frame.games.append((9, None, ""))
    tick(frame)
    assert started(frame) == []


def test_stop_cancels_it_before_any_game_is_there() -> None:
    frame = Frame()
    press(frame)
    runs_part.RunsMixin.stop(frame)  # type: ignore[arg-type]
    assert frame.login_starts == {} and not runs_part.stoppable(frame, None)


def test_a_script_deleted_while_it_waits_is_said_and_not_started(boxes: list[str]) -> None:
    frame = Frame((1, HERO))
    press(frame)
    os.remove(plans.script_path(NIGHT[1]))
    frame.games.append((9, None, ""))
    tick(frame)
    assert started(frame) == [] and frame.login_starts == {} and boxes == []     # (a timer shows no box)
    assert frame.said[-1].startswith("Couldn't start night (script) for Bob - S1: Couldn't open it")


def test_stop_on_a_running_game_stops_that_run_and_no_more() -> None:
    other = Run("", "Caves", 1)
    frame = Frame((1, HERO), runs={1: other})
    frame.login_starts[BOB] = (NIGHT, 0.0)
    runs_part.RunsMixin.stop(frame)  # type: ignore[arg-type]
    assert other.stopped and BOB in frame.login_starts


def test_a_stop_asked_for_one_game_leaves_the_waiting_script() -> None:
    frame = Frame((1, HERO))
    frame.login_starts[BOB] = (NIGHT, 0.0)
    runs_part.RunsMixin.stop(frame, 1)  # type: ignore[arg-type]   # (a game closed by force, say)
    assert BOB in frame.login_starts


def test_it_is_given_up_after_a_while_and_says_why() -> None:
    frame = Frame((1, HERO))
    press(frame)
    frame.clock.advance(runs_part.LOGIN_WAIT_MOST)
    tick(frame)
    assert frame.login_starts == {} and started(frame) == []
    assert frame.said[-1] == "Couldn't start night (script) for Bob - S1: opening a game for Bob - S1"


@pytest.mark.parametrize("title,said", [
    ("night", None),                                         # this very script, started by hand meanwhile
    ("Caves", "Couldn't start night (script) for Bob - S1: Bob - S1's game is busy with Caves")])
def test_a_character_started_meanwhile_isn_t_started_again(title: str, said: str | None) -> None:
    frame = Frame((1, HERO))
    press(frame)
    run = Run("", title, 2)
    run.profile = BOB
    frame.runs[2] = run
    before = len(frame.said)
    tick(frame)
    assert frame.login_starts == {} and frame.said[before:] == ([said] if said else [])


def test_a_busy_game_of_its_character_is_said_and_nothing_else_is_touched(boxes: list[str]) -> None:
    caves = Run("", "Caves", 2)
    frame = Frame((1, HERO), (2, BOB), (3, None), runs={2: caves})
    press(frame)
    assert boxes == ["Bob - S1's game is busy with Caves"]
    assert frame.runs == {2: caves} and frame.opened == 0


def test_a_run_still_logging_the_character_in_opens_no_second_game(boxes: list[str]) -> None:
    going = Run("", "Caves", 2)
    going.profile = BOB
    frame = Frame((1, HERO), (2, None), runs={2: going})
    press(frame)
    assert boxes == ["Bob - S1's game is busy with Caves"] and frame.opened == 0


def test_a_script_with_no_login_line_runs_in_the_picked_game_as_before() -> None:
    frame = Frame((1, HERO), (2, BOB))
    frame.item = PLAIN
    press(frame)
    assert started(frame) == [(1, "plain", None)] and frame.selects == []


def test_the_pause_key_in_another_game_runs_what_its_character_ran_last() -> None:
    frame = Frame((1, HERO), (2, BOB), (3, None))
    frame.item = PLAIN
    frame.s = {"last_runs": {settings.stable_key(HERO): "script:night"}}
    frame.selected = 3
    press(frame, 1)                                          # Hero's window: that script names Bob
    assert started(frame) == [(2, "night", BOB)]


def test_a_schedule_waits_for_a_script_about_to_log_the_account_in(monkeypatch: pytest.MonkeyPatch) -> None:
    def load(_key: str) -> dict[str, Any]:
        return {"login_email": "farmers@example.com"}
    monkeypatch.setattr(settings, "load_profile", load)
    frame = Frame()
    frame.login_starts[BOB] = (NIGHT, 0.0)
    assert scheduling.account_user(frame, HERO) == "Bob - S1"
    assert scheduling.account_user(frame, BOB) is None


def test_the_computer_isn_t_shut_down_while_a_script_waits() -> None:
    frame = Frame()
    assert not frame.shutdown_blocked() and not frame.bots_going()
    frame.login_starts[BOB] = (NIGHT, 0.0)
    assert frame.shutdown_blocked() and frame.bots_going()
