# pyright: reportPrivateUsage=false
"""Small corrections in the main window and the character window: what a trusted player's "start"
picks, a call the window never got to, the menu for a character logged out by a wait, the update flag
while the games close, the log's time stamps, a schedule whose job is gone, games that did not hear
the voice and keys settings, and the character window's Save, Copy and Advanced."""

from __future__ import annotations

import threading
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from conftest import returning  # noqa: E402
from test_main_window import FakeRun, Win  # noqa: E402
from unclefarmer import schedule, speech  # noqa: E402
from unclefarmer.gui import main  # noqa: E402
from unclefarmer.gui.mainparts import base, logpane, results as results_part, scheduling, talk as talk_part, updates  # noqa: E402
from unclefarmer.link import AgentError  # noqa: E402


@pytest.fixture
def spoken(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    said: list[str] = []

    def speak(text: str, interrupt: bool = False) -> bool:
        said.append(text)
        return True
    monkeypatch.setattr(speech, "speak", speak)
    return said


# ---------------------------------------------------------------- "start" by message
def test_start_by_message_takes_a_name_that_fits_one_plan_and_asks_for_more_when_it_fits_several() -> None:
    w = Win(games=[(1, "Ali", "")])
    w.items = [("plan", "turkey cave"), ("plan", "turkey nest"), ("script", "daily"), ("plan", "wolves")]
    assert w.start_bot(1, "nest") == "started" and w.started[-1][1] == ("plan", "turkey nest")
    assert w.start_bot(1, "TURKEY CAVE") == "started" and w.started[-1][1] == ("plan", "turkey cave")
    before = len(w.started)
    answer = w.start_bot(1, "turkey")
    assert answer == "Several plans fit turkey: turkey cave, turkey nest. Send the whole name."
    assert len(w.started) == before                                  # nothing started on a guess
    assert w.start_bot(1, "a") .startswith("Several plans fit a:")    # "a" is in most names


# ---------------------------------------------------------------- a call to the window thread
def test_a_call_the_window_never_got_to_is_never_made_later(monkeypatch: pytest.MonkeyPatch) -> None:
    queued: list[Callable[[], None]] = []
    monkeypatch.setattr(talk_part.wx, "CallAfter", queued.append)
    w = Win()
    made: list[int] = []
    outcome: list[object] = []
    worker = threading.Thread(target=lambda: outcome.append(w.call(lambda: made.append(1) or "done")))
    worker.start()
    worker.join(5)
    assert outcome == [None]                                         # the window did not get to it in time
    queued[0]()                                                      # ... and it does so now: nothing happens
    assert made == []


def test_a_call_the_window_makes_in_time_is_answered_and_a_failure_is_not_python_text(
        monkeypatch: pytest.MonkeyPatch, allow_ignored_failures: None) -> None:
    def at_once(f: Callable[[], None]) -> None:
        f()
    monkeypatch.setattr(talk_part.wx, "CallAfter", at_once)
    w = Win()
    out: list[object] = []

    def ask(fn: Callable[[], object]) -> None:
        out.append(w.call(fn))

    def broken() -> str:
        raise KeyError("secret")
    for fn in (lambda: "done", broken):
        t = threading.Thread(target=ask, args=(fn,))
        t.start()
        t.join(5)
    assert out == ["done", "that didn't work, the log has the details"]


# ---------------------------------------------------------------- Pause or go on while a wait holds the character out
def test_pause_or_go_on_is_there_while_a_message_wait_has_the_character_logged_out() -> None:
    def states(waiting: bool) -> dict[str, bool]:
        return main.action_menu_states(available=True, running=False, any_running=False, has_items=True,
                                       has_messengers=True, selected=None, waiting=waiting)
    assert not states(False)["run_pause"]
    assert states(True)["run_pause"] and not states(True)["run_stop"]


def test_the_menu_reads_the_wait_of_the_selected_game() -> None:
    class Entry:
        enabled = False

        def Enable(self, on: bool) -> None:
            self.enabled = on

    class Window:
        runs: dict[int, Any] = {}
        games: list[Any] = []
        items = [("plan", "Farm")]
        messengers: dict[int, Any] = {}

        def __init__(self) -> None:
            self.action_items = {"run_pause": Entry()}
            self.logged_out = False

        def selected_pid(self) -> int:
            return 1

        def active_item(self) -> tuple[str, str]:
            return self.items[0]

        def waiting_bot(self, pid: int) -> object | None:
            return object() if self.logged_out else None
    w = Window()
    main.MainFrame.sync_action_menus(w)                                   # type: ignore[arg-type]
    assert not w.action_items["run_pause"].enabled
    w.logged_out = True
    main.MainFrame.sync_action_menus(w)                                   # type: ignore[arg-type]
    assert w.action_items["run_pause"].enabled


# ---------------------------------------------------------------- closing and updating
def test_closing_with_an_update_waiting_and_a_bot_still_running_says_why_nothing_closes() -> None:
    said: list[str] = []
    ended: list[str] = []

    class Event:
        def CanVeto(self) -> bool:
            return True

        def Veto(self) -> None:
            ended.append("veto")

    class Process:
        def poll(self) -> int | None:
            return None

    class Window:
        close_reason = ""
        runs: dict[int, Any] = {}
        pending_update = SimpleNamespace(process=Process())
        preparing_update = False

        def say(self, text: str, *a: Any, **k: Any) -> None:
            said.append(text)
    run = FakeRun(1)
    run.join = lambda timeout=None: None                                  # type: ignore[attr-defined]
    run.pid = 1
    Window.runs = {1: run}
    original = main.ask
    main.ask = returning(True)                                            # type: ignore[assignment]
    try:
        main.MainFrame.on_close(Window(), Event())                        # type: ignore[arg-type]
    finally:
        main.ask = original                                               # type: ignore[assignment]
    assert ended == ["veto"] and said and "Uncle Farmer stays open" in said[0]


@pytest.mark.usefixtures("update_inline")
def test_the_update_flag_stays_up_while_the_open_games_are_closing(monkeypatch: pytest.MonkeyPatch) -> None:
    from test_built_copy import REL, Window
    frame: Any = Window()
    frame.preparing_update = False
    frame.pending_update = None
    callbacks: list[Callable[[list[int]], None]] = []
    monkeypatch.setattr(updates.agentfix, "running_pids", returning([4242]))
    monkeypatch.setattr(updates.updater, "preflight", returning(None))
    monkeypatch.setattr(updates, "ask_ok", returning(True))
    errors: list[str] = []

    def close_then(games: list[int], then: Callable[[list[int]], None]) -> None:
        callbacks.append(then)

    def error(parent: object, message: str, *more: object) -> None:
        errors.append(message)
    monkeypatch.setattr(updates.agentfix, "close_then", close_then)
    monkeypatch.setattr(updates, "error", error)
    frame._apply_downloaded_update(REL, "stage", None)
    assert callbacks and frame.updating                                   # the schedules, the carry-on and a second update wait
    callbacks[0]([4242])                                                  # one window did not close
    assert not frame.updating and errors


def test_checking_for_updates_says_so_aloud(monkeypatch: pytest.MonkeyPatch) -> None:
    from test_built_copy import Window
    frame: Any = Window()
    def no_thread(target: Callable[[], object], daemon: bool | None = None) -> SimpleNamespace:
        return SimpleNamespace(start=lambda: None)
    monkeypatch.setattr(updates.threading, "Thread", no_thread)
    quiet: list[str] = []
    def written(text: str, speak: bool, *more: Any, **named: Any) -> None:
        quiet.append(text)                                                # a line that is only written, never spoken
    frame._append = written
    frame.check_updates()
    assert frame.said == ["Looking for a new version"] and quiet == []    # say(): spoken whatever the events box says


# ---------------------------------------------------------------- the log
def test_a_line_without_a_time_is_spoken_and_shown_whole(spoken: list[str]) -> None:
    run = FakeRun(1, character="Ali")
    w = Win(games=[(1, "Ali", ""), (2, "Sara", "")], runs={1: run})
    w._append("Margit Rainforest  east gate", True, run)                  # a window's own line: no time in front
    assert w.log_lines == [("Ali: Margit Rainforest  east gate", True)]
    assert w.last_line[1] == "Margit Rainforest  east gate"
    assert spoken == ["Ali: Margit Rainforest  east gate"]
    w._append("12:00:01  Margit Rainforest  east gate", True, run)        # a run's line: its time is not read
    assert w.log_lines[-1][0] == "12:00:01  Ali: Margit Rainforest  east gate"
    assert w.last_line[1] == "Margit Rainforest  east gate" and spoken[-1] == "Ali: Margit Rainforest  east gate"
    assert logpane.without_stamp("23:59:59  a  b") == "a  b" and logpane.without_stamp("a  b") == "a  b"


# ---------------------------------------------------------------- schedules
@pytest.mark.parametrize("kind,word", [("plan", "plan"), ("script", "script"), ("tool", "tool"), ("trigger", "farming list")])
def test_a_schedule_whose_job_is_gone_names_what_kind_of_job_it_was(kind: str, word: str) -> None:
    w = Win()
    w.scheduled_items = lambda: []                                        # type: ignore[attr-defined]
    row: Any = {"id": "a1", "item": "%s:Gone" % kind, "character": "Hero", "repeat": schedule.DAILY, "time": "06:00",
           "date": "", "days": [], "enabled": True}
    import datetime as dt
    got = scheduling.SchedulingMixin.start_scheduled(w, row, dt.datetime(2026, 11, 2, 6, 0))      # type: ignore[arg-type]
    assert got == (schedule.FAILED, "the %s Gone doesn't exist any more" % word)


# ---------------------------------------------------------------- voice and keys told to a game
class Link:
    fails: set[int] = set()
    sent: list[tuple[int, str]] = []

    def __init__(self, pid: int, timeout: float) -> None:
        self.pid = pid

    def __enter__(self) -> "Link":
        if self.pid in Link.fails:
            raise AgentError("timed out")
        return self

    def __exit__(self, *exc: object) -> None:
        pass

    def send(self, line: str) -> str:
        Link.sent.append((self.pid, line))
        return line.split()[-1]


@pytest.fixture
def told(monkeypatch: pytest.MonkeyPatch) -> list[Callable[[], object]]:
    started: list[Callable[[], object]] = []
    Link.fails, Link.sent = set(), []
    def thread(target: Callable[[], object], daemon: bool | None = None, name: str | None = None) -> SimpleNamespace:
        return SimpleNamespace(start=lambda: started.append(target))
    monkeypatch.setattr(results_part.threading, "Thread", thread)
    monkeypatch.setattr(results_part, "AgentLink", Link)
    return started


def test_a_game_that_did_not_hear_the_voice_setting_is_told_again(told: list[Callable[[], object]]) -> None:
    w = Win(games=[(1, "Ali", ""), (2, "Sara", "")], s={"fix_voice": False})
    Link.fails = {1}
    w.keep_voice_fix()
    told.pop()()
    assert Link.sent == [(2, "voicefix off")] and w.voice_fixed == {2: False}      # Ali's game was slow
    Link.fails = set()
    w.keep_voice_fix()
    told.pop()()
    assert Link.sent[-1] == (1, "voicefix off") and w.voice_fixed == {1: False, 2: False}


def test_a_game_that_did_not_hear_the_keys_setting_is_told_again(told: list[Callable[[], object]]) -> None:
    w = Win(games=[(1, "Ali", "")], s={"other_keys": False})
    Link.fails = {1}
    w.keep_other_keys()
    told.pop()()
    assert w.keys_allowed == {} and Link.sent == []
    Link.fails = set()
    w.keep_other_keys()
    told.pop()()
    assert Link.sent == [(1, "injected off")] and w.keys_allowed == {1: False}


def test_the_player_changing_the_setting_meanwhile_is_not_undone_by_a_late_failure(told: list[Callable[[], object]]) -> None:
    w = Win(games=[(1, "Ali", "")], s={"fix_voice": False})
    Link.fails = {1}
    w.keep_voice_fix()
    w.s["fix_voice"] = True
    w.keep_voice_fix()                                                   # now told "on" (it was told "off" first)
    assert w.voice_fixed == {1: True}
    told[0]()                                                            # the first, slow one fails late
    assert w.voice_fixed == {1: True}


def test_a_game_that_never_hears_is_asked_a_few_times_only(told: list[Callable[[], object]]) -> None:
    w = Win(games=[(1, "Ali", "")], s={"fix_voice": False})
    Link.fails = {1}
    for _ in range(base.TELL_TRIES + 5):
        w.keep_voice_fix()
        while told:
            told.pop()()
    assert w.voice_fixed == {1: False}                                   # left alone after TELL_TRIES, not asked for ever


# ---------------------------------------------------------------- the runner
def test_a_run_has_a_kind_before_the_window_gives_it_one() -> None:
    from unclefarmer.engine import runner
    def nothing(*_a: object) -> None:
        return None
    run = runner.Run("say hi\n", "Test", 1, nothing, nothing)
    assert run.kind == ""


def test_a_game_told_to_mend_its_voice_again_is_asked_again_when_it_did_not_answer(told: list[Callable[[], object]]) -> None:
    w = Win(games=[(1, "Ali", "")], s={"fix_voice": False})
    w.keep_voice_fix()
    told.pop()()
    assert Link.sent == [(1, "voicefix off")] and w.voice_fixed == {1: False}
    w.s["fix_voice"] = True
    Link.fails = {1}
    w.keep_voice_fix()
    told.pop()()                                                         # "on" is lost: the game still has it off
    assert w.voice_fixed == {1: False}
    Link.fails = set()
    w.keep_voice_fix()
    told.pop()()
    assert Link.sent[-1] == (1, "voicefix on") and w.voice_fixed == {1: True}


def test_a_game_told_to_take_other_keys_again_is_asked_again_when_it_did_not_answer(told: list[Callable[[], object]]) -> None:
    w = Win(games=[(1, "Ali", "")], s={"other_keys": False})
    w.keep_other_keys()
    told.pop()()
    w.s["other_keys"] = True
    Link.fails = {1}
    w.keep_other_keys()
    told.pop()()
    assert w.keys_allowed == {1: False}
    Link.fails = set()
    w.keep_other_keys()
    told.pop()()
    assert Link.sent[-1] == (1, "injected on") and w.keys_allowed == {1: True}
