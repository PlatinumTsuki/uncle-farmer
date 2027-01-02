"""A script whose `login` line names a character, started by hand (F5, Start, the Pause key): it runs
in that character's game, else one at the login screen, else one opened for it - and starts by itself
once that game is there (docs/SCRIPTING.md)."""

from __future__ import annotations

import os
import time
from types import SimpleNamespace
from typing import Any

import pytest

from unclefarmer import paths, settings
from unclefarmer.engine import plan as plans

from conftest import Clock

pytest.importorskip("wx")

from unclefarmer.gui import main as gui_main  # noqa: E402
from unclefarmer.gui.mainparts import runs as runs_part  # noqa: E402
from unclefarmer.gui.mainparts.base import LoginStart  # noqa: E402

HERO = settings.character_profile("Hero", 7, "S1")
BOB = settings.character_profile("Bob", 8, "S1")
CARL = settings.character_profile("Carl", 9, "S2")
EVE = settings.character_profile("Eve", 11, "S2")     # on Hero's and Bob's account, on the other server
NIGHT = ("script", "night")          # login "Bob - S1"
PLAIN = ("script", "plain")          # no login line
OTHER = ("script", "other")          # login "Bob - S1" too
CARLS = ("script", "carls")          # login "Carl - S2"
ACCOUNT = "farmers@example.com"      # Hero's and Bob's; Carl has his own
ALIVE: set[int] = set()              # the games opened for a login that are still running
ASKED: list[tuple[str, str]] = []    # the Yes or No questions about putting another character out
ANSWER = [True]                      # ... and what is answered
REAL_ASK = runs_part.ask_other_out   # the question itself, which the fixture stands in for


def waiting_for(item: tuple[str, str]) -> LoginStart:
    return LoginStart(item, 0.0, 1)


class Run:
    """The run start() makes: kept as it was set up, never started for real."""

    def __init__(self, text: str, title: str, pid: int, *_args: object, **_kw: object) -> None:
        self.text, self.title, self.pid = text, title, pid
        self.profile: str | None = None
        self.expected_profile: str | None = None
        self.asked_from: int | None = None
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
        self.items: list[tuple[str, str]] = [NIGHT, PLAIN]
        self.runs: dict[int, Any] = dict(runs or {})
        self.messengers: dict[int, Any] = {}
        self.pending_logins: dict[str, float] = {}
        self.login_starts: dict[str, Any] = {}
        self.opened_games: dict[int, float] = {}
        self.our_games: set[int] = set()
        self.hand_games: set[int] = set()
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
        pid = 100 + self.opened                # as the window's own: noted as opened, running
        self.opened_games[pid] = self.clock.time()
        self.our_games.add(pid)
        ALIVE.add(pid)
        return None

    def say(self, text: str, run: object = None, event: bool = False) -> None:
        self.said.append(text)


@pytest.fixture(autouse=True)
def boxes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Two saved characters and their scripts; the message boxes a start shows are kept."""
    shown: list[str] = []

    def box(_frame: object, text: str) -> None:
        shown.append(text)

    accounts = {HERO: ACCOUNT, BOB: ACCOUNT, CARL: "carl@example.com", EVE: ACCOUNT}

    def profiles() -> list[tuple[str, str]]:
        return list(accounts.items())

    def load(key: str) -> dict[str, Any]:
        return {"login_email": accounts.get(key, "")}

    def running() -> list[tuple[int, str]]:
        return [(pid, "") for pid in ALIVE]

    def close(pids: list[int], _then: object, **_kw: object) -> None:
        ALIVE.difference_update(pids)

    def no_answer(_pid: int) -> tuple[str, str]:
        return "", ""                                     # a game counts by the account saved for its character
    ALIVE.clear()
    monkeypatch.setattr(settings, "automatic_login_profiles", profiles)
    monkeypatch.setattr(settings, "load_profile", load)
    monkeypatch.setattr(runs_part.gameinstall, "running_games", running)
    monkeypatch.setattr(runs_part.agentfix, "close_then", close)
    monkeypatch.setattr(runs_part, "account_in", no_answer)
    ASKED.clear()
    ANSWER[0] = True

    def ask(_frame: object, name: str, other: str) -> bool:
        ASKED.append((name, other))
        return ANSWER[0]
    monkeypatch.setattr(runs_part, "ask_other_out", ask)
    monkeypatch.setattr(runs_part, "error", box)
    monkeypatch.setattr(runs_part, "Run", Run)
    monkeypatch.setattr(runs_part.wx, "Timer", Timer)
    assert paths.SCRIPTS                                  # (the test's own folder, conftest)
    for (_kind, name), text in ((NIGHT, 'login "Bob - S1"\nwait 1\n'), (PLAIN, "wait 1\n"),
                                (OTHER, 'login "Bob - S1"\nwait 2\n'), (CARLS, 'login "Carl - S2"\nwait 2\n')):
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
    assert ASKED == []                        # Hero would be in no danger: nothing is asked before the refusal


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
    assert frame.selects == [9]                             # Stop and Pause act on it, as when started at once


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
    frame.login_starts[BOB] = waiting_for(NIGHT)
    runs_part.RunsMixin.stop(frame)  # type: ignore[arg-type]
    assert other.stopped and BOB in frame.login_starts


def test_a_stop_asked_for_one_game_leaves_the_waiting_script() -> None:
    frame = Frame((1, HERO))
    frame.login_starts[BOB] = waiting_for(NIGHT)
    runs_part.RunsMixin.stop(frame, 1)  # type: ignore[arg-type]   # (a game closed by force, say)
    assert BOB in frame.login_starts


def test_it_is_given_up_after_a_while_and_says_why() -> None:
    frame = Frame((1, HERO))
    press(frame)
    frame.clock.advance(runs_part.LOGIN_WAIT_MOST)
    frame.opened_games[101] = frame.clock.time()            # its agent still hasn't shown: on its way
    tick(frame)
    assert frame.login_starts == {} and started(frame) == []
    assert frame.said[-1] == ("Couldn't start night (script) for Bob - S1: the game opened for logging in wasn't "
                              "ready after 5 min")


def test_the_opened_game_closed_by_the_player_is_not_opened_again() -> None:
    frame = Frame((1, HERO))
    press(frame)
    tick(frame)
    assert frame.opened == 1 and BOB in frame.login_starts
    ALIVE.discard(101)                                      # closed, by the player or by force
    frame.pending_logins[BOB] = time.monotonic() - 100      # long enough ago for one more to be opened
    tick(frame)
    assert frame.opened == 1 and frame.login_starts == {} and started(frame) == []
    assert frame.said[-1] == ("Couldn't start night (script) for Bob - S1: the game opened for logging in was "
                              "closed, or is in use")


def test_a_character_of_the_account_logged_in_meanwhile_is_not_put_out() -> None:
    frame = Frame()
    press(frame)
    frame.games.append((101, HERO, ""))                     # the player logged Hero in there by hand
    frame.pending_logins[BOB] = time.monotonic() - 100
    tick(frame)
    frame.games.append((102, None, ""))
    tick(frame)
    assert frame.opened == 1 and started(frame) == [] and frame.login_starts == {}
    assert frame.said[-1] == ("Couldn't start night (script) for Bob - S1: Hero - S1 is using the same account")


def test_the_character_that_was_in_when_it_was_asked_does_not_hold_it_back() -> None:
    frame = Frame((1, HERO))                                # idle, on the same account: as a start by hand
    press(frame)
    frame.games.append((9, None, ""))
    tick(frame)
    assert started(frame) == [(9, "night", BOB)]


def test_that_character_s_farm_stopped_meanwhile_does_not_hold_it_back() -> None:
    farm = Run("", "Caves", 1)
    farm.profile = HERO
    frame = Frame((1, HERO), runs={1: farm})                # farming on the same account when asked
    press(frame)
    assert list(frame.login_starts) == [BOB] and frame.opened == 1
    del frame.runs[1]                                       # stopped, or ended: Hero stays in that game
    frame.games.append((101, None, ""))
    frame.opened_games.pop(101)
    tick(frame)
    assert started(frame) == [(101, "night", BOB)] and frame.login_starts == {}


def test_another_script_started_at_once_says_the_waiting_one_won_t_start() -> None:
    frame = Frame((1, HERO))
    frame.items = [NIGHT, OTHER]
    press(frame)                                            # waits for the game being opened
    frame.games.append((101, BOB, ""))                      # the player logged Bob in there by hand
    frame.opened_games.pop(101)
    press(frame, item=OTHER)
    assert "night (script) for Bob - S1 won't start." in frame.said
    assert started(frame) == [(101, "other", BOB)] and frame.login_starts == {}


def test_that_character_s_farm_started_meanwhile_is_left_alone() -> None:
    frame = Frame((1, HERO))
    press(frame)
    farm = Run("", "Caves", 1)
    farm.profile = HERO
    frame.runs[1] = farm
    frame.games.append((9, None, ""))
    tick(frame)
    assert started(frame) == [(1, "Caves", None)] and frame.login_starts == {}
    assert frame.said[-1].endswith("Hero - S1 is using the same account")


def test_a_second_character_s_script_opens_its_own_game_once_the_first_is_taken() -> None:
    frame = Frame((1, HERO))
    frame.items = [NIGHT, CARLS]
    press(frame)
    press(frame, item=CARLS)                                # waits for the game opening, then has its own
    assert frame.opened == 1
    frame.games.append((101, None, ""))
    frame.opened_games.pop(101)
    tick(frame)
    assert started(frame) == [(101, "night", BOB)] and frame.opened == 2 and list(frame.login_starts) == [CARL]
    frame.games.append((102, None, ""))
    tick(frame)
    assert started(frame)[-1] == (102, "carls", CARL) and frame.login_starts == {}


def test_a_game_that_stops_opening_is_given_up_at_once_with_why() -> None:
    frame = Frame((1, HERO))
    frame.items = [NIGHT, CARLS]
    press(frame)
    press(frame, item=CARLS)
    frame.cannot_open = "Couldn't start the game"
    frame.games.append((101, None, ""))
    frame.opened_games.pop(101)
    tick(frame)
    assert frame.login_starts == {} and frame.said[-1].endswith("for Carl - S2: Couldn't start the game")


def test_another_script_for_the_same_character_says_the_first_won_t_start() -> None:
    frame = Frame((1, HERO))
    frame.items = [NIGHT, PLAIN, OTHER]
    press(frame)
    press(frame, item=OTHER)
    assert "night (script) for Bob - S1 won't start." in frame.said
    assert [wait.item for wait in frame.login_starts.values()] == [OTHER] and frame.opened == 1
    ALIVE.discard(101)                                      # still only one game is opened for them
    tick(frame)
    assert frame.opened == 1 and frame.login_starts == {}


def pause(frame: Frame, monkeypatch: pytest.MonkeyPatch, front: int | None) -> None:
    """The Pause key with front's window in front (None: another program)."""
    def in_front() -> int | None:
        return front
    monkeypatch.setattr(runs_part, "foreground_pid", in_front)
    if front is not None and front != frame.selected:       # as keys.on_hotkey: it is selected first
        frame.selected = front
        name = next(g[1] for g in frame.games if g[0] == front)
        last = frame.s.get("last_runs", {}).get(settings.stable_key(name))
        frame.item = PLAIN if last == "script:plain" else frame.item
    runs_part.RunsMixin.toggle(frame)  # type: ignore[arg-type]


def test_the_pause_key_again_stops_the_script_that_went_to_another_game(monkeypatch: pytest.MonkeyPatch) -> None:
    frame = Frame((1, HERO), (2, BOB))
    frame.s = {"last_runs": {settings.stable_key(HERO): "script:plain"}}    # Hero ran something else last
    pause(frame, monkeypatch, 1)
    assert started(frame) == [(2, "night", BOB)]
    frame.selected = 2                                      # (select_game)
    pause(frame, monkeypatch, 1)
    assert frame.runs[2].stopped and started(frame) == [(2, "night", BOB)]   # nothing started on Hero


def test_once_that_window_has_a_run_of_its_own_the_key_is_that_run_s(monkeypatch: pytest.MonkeyPatch) -> None:
    frame = Frame((1, HERO), (2, BOB))
    press(frame)
    press(frame, item=PLAIN)                                # Hero starts something in the game still picked
    hero = frame.runs[1]
    pause(frame, monkeypatch, 1)
    assert hero.stopped and not frame.runs[2].stopped
    del frame.runs[1]                                       # ... and it ends
    frame.item = PLAIN
    pause(frame, monkeypatch, 1)
    assert not frame.runs[2].stopped and frame.runs[1].title == "plain"


@pytest.mark.parametrize("front", [1, None])
def test_the_pause_key_again_cancels_a_script_that_waits(monkeypatch: pytest.MonkeyPatch, front: int | None) -> None:
    frame = Frame((1, HERO))
    pause(frame, monkeypatch, front)
    assert BOB in frame.login_starts
    pause(frame, monkeypatch, front)
    assert frame.login_starts == {} and frame.opened == 1
    assert frame.said[-1] == "night (script) for Bob - S1 won't start."
    frame.games.append((9, None, ""))
    tick(frame)
    assert started(frame) == []


def test_the_pause_key_from_another_game_in_use_cancels_it_too(monkeypatch: pytest.MonkeyPatch) -> None:
    frame = Frame((1, HERO), (2, CARL))
    pause(frame, monkeypatch, None)
    frame.selected = 2                                      # another game chosen in the list meanwhile
    pause(frame, monkeypatch, None)
    assert frame.login_starts == {} and started(frame) == []


@pytest.mark.parametrize("name", [None, BOB])
def test_the_pause_key_in_a_game_that_can_take_it_starts_it_at_once(monkeypatch: pytest.MonkeyPatch,
                                                                    name: str | None) -> None:
    frame = Frame((1, HERO))
    press(frame)
    frame.games.append((101, name, ""))                     # the opened game, before the next tick
    frame.opened_games.pop(101)
    pause(frame, monkeypatch, 101)
    assert started(frame) == [(101, "night", BOB)] and frame.login_starts == {}
    assert not any("won't start" in line for line in frame.said)      # it is the one that waited


def test_with_no_game_the_pause_key_cancels_it_too(monkeypatch: pytest.MonkeyPatch) -> None:
    frame = Frame()
    pause(frame, monkeypatch, None)
    pause(frame, monkeypatch, None)
    assert frame.login_starts == {} and frame.opened == 1


def test_a_script_that_waited_is_stopped_by_the_key_in_the_window_it_was_asked_in(
        monkeypatch: pytest.MonkeyPatch) -> None:
    frame = Frame((1, HERO))
    press(frame)
    frame.games.append((9, None, ""))
    tick(frame)
    frame.selected = 9
    pause(frame, monkeypatch, 1)
    assert frame.runs[9].stopped and 1 not in frame.runs


def test_logged_out_for_a_while_in_the_picked_game_it_runs_there(monkeypatch: pytest.MonkeyPatch) -> None:
    def waits(_frame: object) -> dict[int, str]:
        return {2: BOB}
    monkeypatch.setattr(runs_part, "waiting_games", waits)
    frame = Frame((1, HERO), (2, None), selected=2)
    press(frame)
    assert started(frame) == [(2, "night", BOB)] and frame.opened == 0


def test_closing_uncle_farmer_stops_the_timer_of_a_waiting_script() -> None:
    frame = Frame((1, HERO))
    frame.__dict__["timer"] = Timer()                       # the game list's, which is always there
    press(frame)
    assert frame.login_timer.going
    gui_main.MainFrame._stop_timers(frame)  # type: ignore[arg-type]  # pyright: ignore[reportPrivateUsage]
    assert not frame.login_timer.going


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


def test_a_schedule_waits_for_a_script_about_to_log_the_account_in() -> None:
    frame = Frame()
    frame.login_starts[BOB] = waiting_for(NIGHT)
    assert runs_part.account_user(frame, HERO) == "Bob - S1"
    assert runs_part.account_user(frame, BOB) is None


def test_the_computer_isn_t_shut_down_while_a_script_waits() -> None:
    frame = Frame()
    assert not frame.shutdown_blocked() and not frame.bots_going()
    frame.login_starts[BOB] = waiting_for(NIGHT)
    assert frame.shutdown_blocked() and frame.bots_going()


# ---------------------------------------------------------------- another character of the account is in
def test_it_asks_before_putting_that_character_out_and_no_does_nothing() -> None:
    ANSWER[0] = False
    frame = Frame((1, HERO), (2, None))
    press(frame)
    assert ASKED == [("Bob - S1", "Hero - S1")]
    assert started(frame) == [] and frame.opened == 0 and frame.login_starts == {} and frame.said == []
    frame = Frame((1, HERO))                                # ... no game is opened either
    press(frame)
    assert frame.opened == 0 and frame.login_starts == {}


def test_yes_goes_on_as_before() -> None:
    frame = Frame((1, HERO), (2, None))
    press(frame)
    assert ASKED == [("Bob - S1", "Hero - S1")] and started(frame) == [(2, "night", BOB)]


@pytest.mark.parametrize("games", [((1, BOB),),                  # its own game: no login
                                   ((1, None), (2, None)),       # nobody is in
                                   ((1, EVE), (2, None)),        # the account's other server
                                   ((1, CARL), (2, None))])      # another account
def test_no_question_when_nobody_would_be_put_out(games: tuple[tuple[int, str | None], ...]) -> None:
    frame = Frame(*games, selected=games[-1][0])
    press(frame)
    assert ASKED == [] and len(started(frame)) == 1


def test_no_question_for_a_character_on_its_way_in_already(monkeypatch: pytest.MonkeyPatch) -> None:
    going = Run("", "Caves", 2)
    going.profile = BOB
    frame = Frame((1, HERO), (2, None), runs={2: going})
    press(frame)

    def waits(_frame: object) -> dict[int, str]:
        return {2: BOB}
    monkeypatch.setattr(runs_part, "waiting_games", waits)
    press(Frame((1, HERO), (2, None), (3, None)))            # logged out for a while: back by itself
    assert ASKED == []


def test_a_character_about_to_be_logged_in_is_asked_about() -> None:
    ANSWER[0] = False
    frame = Frame((1, None), (2, None))
    frame.__dict__["chain_state"] = SimpleNamespace(current=SimpleNamespace(profile=HERO), phase="run", waiting=0.0, pid=9)
    press(frame)
    assert ASKED == [("Bob - S1", "Hero - S1")] and started(frame) == []


def test_a_run_carried_on_that_waits_is_not_asked_about() -> None:
    frame = Frame((1, None), (2, None))
    frame.__dict__["carry_queue"] = [(HERO, {}, ("plan", "Farm"), 0.0)]    # it waits for the account itself
    press(frame)
    assert ASKED == [] and len(started(frame)) == 1


def test_a_script_that_waits_is_not_asked_again_for_the_same_characters() -> None:
    frame = Frame((1, HERO))
    press(frame)
    press(frame)                                             # Start again while its game opens
    assert len(ASKED) == 1 and list(frame.login_starts) == [BOB]
    frame.runs[1] = Run("", "Caves", 1)                      # Hero starts farming: asked again
    frame.runs[1].profile = HERO
    ANSWER[0] = False
    press(frame)
    assert len(ASKED) == 2 and BOB in frame.login_starts


def test_a_key_pressed_again_while_it_asks_opens_no_second_question(monkeypatch: pytest.MonkeyPatch) -> None:
    frame = Frame((1, HERO), (2, None))
    told: list[str] = []

    def speak(text: str, interrupt: bool = False) -> bool:
        told.append(text)
        return True
    monkeypatch.setattr(runs_part.speech, "speak", speak)

    def ask(_frame: object, name: str, other: str) -> bool:
        ASKED.append((name, other))
        press(frame)                                        # the Pause key, the question still up
        return True
    monkeypatch.setattr(runs_part, "ask_other_out", ask)
    press(frame)
    assert len(ASKED) == 1 and told == ["Close the open Uncle Farmer window first."]
    assert started(frame) == [(2, "night", BOB)] and frame.asking_login is False


def test_a_private_message_and_a_waiting_start_are_never_asked() -> None:
    frame = Frame((1, HERO))
    press(frame)
    ASKED.clear()
    frame.games.append((9, None, ""))
    tick(frame)                                              # the game is there: it starts by itself
    assert ASKED == [] and started(frame) == [(9, "night", BOB)]
    frame = Frame((1, None), (2, HERO))
    runs_part.RunsMixin.start(frame, 1, None, remote=True)   # type: ignore[arg-type]
    assert ASKED == []


@pytest.mark.parametrize("front", ["the game", "Uncle Farmer"])
def test_the_question_comes_in_front_and_the_game_gets_the_keys_back(monkeypatch: pytest.MonkeyPatch,
                                                                    front: str) -> None:
    mine = front == "Uncle Farmer"
    done: list[str] = []
    monkeypatch.setattr(runs_part, "foreground_window", lambda: (555, os.getpid() if mine else 12))
    monkeypatch.setattr(runs_part, "foreground_pid", lambda: os.getpid() if mine else 12)

    def bring(hwnd: int) -> bool:
        done.append("front %d" % hwnd)
        return True
    monkeypatch.setattr(runs_part, "bring_forward", bring)

    def warn(_parent: object, text: str) -> bool:
        done.append(text)
        return False
    monkeypatch.setattr(runs_part, "ask_warning", warn)

    def restore(_on: bool) -> None:
        done.append("restore")
    window = SimpleNamespace(IsIconized=lambda: True, Iconize=restore,
                             Raise=lambda: done.append("raise"), GetHandle=lambda: 777)
    assert REAL_ASK(window, "Bob", "Hero") is False
    question = "Hero is using the same account: logging Bob in would put Hero out of the game. Log Bob in anyway?"
    assert done == ([question] if mine else ["restore", "raise", "front 777", question, "front 555"])


# ---------------------------------------------------------------- F5 and Start with no game or a busy one
class Widget:
    def __init__(self, selection: int = 0) -> None:
        self.selection, self.enabled, self.label = selection, True, ""

    def GetSelection(self) -> int:
        return self.selection

    def SetSelection(self, i: int) -> None:
        self.selection = i

    def Enable(self, on: bool = True) -> None:
        self.enabled = on

    def GetLabel(self) -> str:
        return self.label

    def SetLabel(self, label: str) -> None:
        self.label = label


def buttons(*games: tuple[int, str | None], runs: dict[int, Any] | None = None,
            items: tuple[tuple[str, str], ...] = (NIGHT, PLAIN), choice: int = 0) -> Frame:
    """A stand-in window with the Bot tab's choice and buttons; the choice says which item is selected."""
    frame = Frame(*games, runs=runs)
    frame.items = list(items)
    widgets = {name: Widget() for name in ("start_btn", "stop_btn", "pause_btn", "what")}
    widgets["what"].selection = choice
    frame.__dict__.update(widgets)
    frame.__dict__["selected_item"] = lambda: frame.items[widgets["what"].selection]
    return frame


def refresh(frame: Frame) -> tuple[bool, bool, int]:
    """(Start enabled, the choice enabled, the item chosen) once the buttons follow."""
    runs_part.RunsMixin.update_buttons(frame)  # type: ignore[arg-type]
    seen: Any = frame.__dict__
    return seen["start_btn"].enabled, seen["what"].enabled, seen["what"].selection


def farming(title: str = "plain") -> Run:
    run = Run("", title, 1)
    run.__dict__["kind"] = "script"
    return run


def test_start_works_with_no_game_for_a_script_that_names_its_character() -> None:
    assert refresh(buttons())[0] is True                                     # night: login Bob
    assert refresh(buttons(choice=1))[0] is False                            # plain: needs a game


def test_start_works_on_a_busy_game_for_such_a_script_and_the_choice_stays_open() -> None:
    frame = buttons((1, HERO), runs={1: farming()}, choice=0)
    assert refresh(frame) == (False, True, 1)            # what the game runs is shown, once ...
    frame.__dict__["what"].selection = 0                 # ... the player picks the login script
    assert refresh(frame) == (True, True, 0)             # and it stays picked
    frame.runs[1] = farming("night")                     # another run starts in that game: shown again
    assert refresh(frame)[2] == 0
    frame.runs[1] = farming()
    assert refresh(frame)[2] == 1


def test_with_no_such_script_a_busy_game_s_choice_is_shut_as_before() -> None:
    frame = buttons((1, HERO), runs={1: farming()}, items=(PLAIN,))
    assert refresh(frame) == (False, False, 0)


def test_a_script_that_can_t_be_read_or_names_nobody_needs_a_game() -> None:
    assert not runs_part.names_login(Frame(), ("script", "gone"))
    assert not runs_part.names_login(Frame(), PLAIN)
    assert not runs_part.names_login(Frame(), ("plan", "night"))
    assert not runs_part.names_login(Frame(), None)
    with open(plans.script_path("broken"), "w", encoding="utf-8") as f:
        f.write('login "Bob - S1"\nthis is no command\n')
    assert not runs_part.names_login(Frame(), ("script", "broken"))
    assert runs_part.names_login(Frame(), NIGHT)


@pytest.mark.parametrize("available, running", [(False, False), (True, True)])
def test_f5_is_there_for_such_a_script_with_no_game_or_a_busy_one(available: bool, running: bool) -> None:
    def state(login: bool) -> bool:
        return gui_main.action_menu_states(available=available, running=running, any_running=running,
                                           has_items=True, has_messengers=False, selected=NIGHT,
                                           login=login)["run_start"]
    assert state(True) and not state(False)


def test_f5_on_the_busy_game_of_its_own_character_says_so(boxes: list[str]) -> None:
    caves = Run("", "Caves", 1)
    frame = Frame((1, BOB), runs={1: caves})
    press(frame)
    assert boxes == ["Bob - S1's game is busy with Caves"] and frame.runs == {1: caves} and ASKED == []


# ================================================================ several games at the login screen
def window(frame: Frame, profile: str = BOB) -> tuple[int | None, str]:
    """A start nobody pressed (a schedule, a run carried on): which game it gets."""
    return runs_part.RunsMixin.automatic_login_window(frame, profile)  # type: ignore[arg-type]


def two_of_the_players(**more: object) -> Frame:
    frame = Frame((1, None), (2, None))
    frame.s.update(more)
    return frame


def test_without_the_setting_several_login_screens_are_refused_as_before() -> None:
    frame = two_of_the_players()
    assert window(frame)[0] is None and "more than one signed-out game" in window(frame)[1]
    assert frame.opened == 0


def test_with_the_setting_a_game_of_its_own_is_opened_once_and_used() -> None:
    frame = two_of_the_players(login_own_games=True)
    assert window(frame) == (None, "opening a game for Bob - S1")
    assert window(frame) == (None, "waiting for the game opened for Bob - S1 to start")
    assert frame.opened == 1
    frame.games.append((101, None, ""))                         # its agent shows at the login screen
    assert window(frame) == (101, "") and frame.opened == 1


def test_with_the_setting_the_first_game_uncle_farmer_opened_is_taken() -> None:
    frame = two_of_the_players(login_own_games=True)
    frame.games += [(7, None, ""), (8, None, "")]
    frame.our_games = {7, 8}
    assert window(frame) == (7, "") and frame.opened == 0


def test_a_game_the_player_opened_from_the_menu_is_never_picked() -> None:
    frame = two_of_the_players(login_own_games=True)
    frame.our_games, frame.hand_games = {1}, {1}
    assert window(frame) == (None, "opening a game for Bob - S1") and frame.opened == 1


def test_one_login_screen_is_taken_as_before() -> None:
    frame = Frame((1, None))
    frame.s["login_own_games"] = True
    assert window(frame) == (1, "") and frame.opened == 0


def test_when_none_can_be_opened_the_reason_is_given() -> None:
    frame = two_of_the_players(login_own_games=True)
    frame.cannot_open = "The agent isn't installed in the game yet."
    assert window(frame) == (None, "The agent isn't installed in the game yet.")
    assert frame.pending_logins == {}


def test_a_start_by_hand_never_opens_a_game_beside_several() -> None:
    frame = two_of_the_players(login_own_games=True)
    frame.selected = None
    assert runs_part.RunsMixin._game_to_start(frame, BOB)[0] is None  # type: ignore[arg-type]
    assert frame.opened == 0


def test_a_waiting_script_gets_a_game_of_its_own_among_several() -> None:
    frame = Frame((1, HERO))                                    # Bob's game is opened for the script
    frame.s["login_own_games"] = True
    press(frame)
    assert frame.opened == 1
    frame.games += [(5, None, ""), (6, None, "")]               # two of the player's at the login screen
    tick(frame)
    assert started(frame) == [] and BOB in frame.login_starts      # ours is still starting
    frame.games.append((101, None, ""))
    frame.opened_games.pop(101)
    tick(frame)
    assert started(frame) == [(101, "night", BOB)]


def test_a_game_opened_from_the_menu_is_noted_as_the_players(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui.mainparts import editing
    frame = Frame((1, None))
    frame.our_games = {5}                                       # one opened for a login earlier

    def is_game_folder(_folder: str) -> bool:
        return True

    def status(_folder: str) -> str:
        return "installed"

    def later(*_a: object) -> None: ...
    monkeypatch.setattr(editing.gameinstall, "is_game_folder", is_game_folder)
    monkeypatch.setattr(editing.gameinstall, "status", status)
    monkeypatch.setattr(editing.wx, "CallLater", later)
    frame.remember_game_folder = lambda: "game"  # type: ignore[attr-defined]
    editing.EditingMixin.open_client(frame)  # type: ignore[arg-type]
    assert frame.our_games == {5, 101} and frame.hand_games == {101}
