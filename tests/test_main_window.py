# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
"""The main window's own logic, part by part (gui/mainparts), without opening a window.

Win is a stand-in window: the widgets are small fakes, and every method it doesn't define itself is
the real one from MainFrame, bound to it - so the parts call each other exactly as in the window.
"""

from __future__ import annotations

import threading
import types
from types import SimpleNamespace
from collections.abc import Callable
from typing import Any, ClassVar, cast

import pytest

wx = pytest.importorskip("wx")

from unclefarmer import chat, messages, scan, settings, speech, stats, tones  # noqa: E402
from unclefarmer.engine import pfollow  # noqa: E402
from unclefarmer.gui import main  # noqa: E402
from unclefarmer.gui.mainparts import gamespeech, games as games_part, results as results_part, runs as runs_part, talk as talk_part  # noqa: E402
from unclefarmer.gui.mainparts.base import LOG_LIMIT, SNAP_FRESH  # noqa: E402

from conftest import returning, stand_in, Clock  # noqa: E402


class Widget:
    """The few widget calls the parts make: a value, a label, a selection, enabled or not."""

    def __init__(self, selection: int=0) -> None:
        self.value, self.label, self.selection, self.enabled = "", "", selection, True
        self.items: dict[tuple[int, int], str] = {}

    def ChangeValue(self, v: str) -> None:
        self.value = v

    def AppendText(self, t: str) -> None:
        self.value += t

    def GetValue(self) -> str:
        return self.value

    def SetInsertionPointEnd(self) -> None:
        pass

    def GetSelection(self) -> int:
        return self.selection

    def SetSelection(self, i: int) -> None:
        self.selection = i

    def GetLabel(self) -> str:
        return self.label

    def SetLabel(self, t: str) -> None:
        self.label = t

    def Enable(self, on: bool=True) -> None:
        self.enabled = on

    def GetNextItem(self, item: int, geometry: int=0, state: int=0) -> int:
        return self.selection if item < 0 else -1      # one selected row, as the Games list has

    def GetItemText(self, i: int, col: int) -> str:
        return self.items.get((i, col), "")

    def SetItem(self, i: int, col: int, text: str) -> None:
        self.items[(i, col)] = text

    def DeleteAllItems(self) -> None:
        self.items.clear()

    def InsertItem(self, i: int, text: str) -> None:
        self.items[(i, 0)] = text

    def SetItemState(self, i: int, _state: int, _mask: int) -> None:
        self.selection = i

    def Focus(self, _i: int) -> None:
        pass

    def EnsureVisible(self, _i: int) -> None:
        pass


class Win:
    """A stand-in main window. Whatever it doesn't define is MainFrame's own method, bound here."""

    def __init__(self, games: list[tuple[int, str, str]] | tuple[()]=(), runs: dict[int, FakeRun] | None=None, s: dict[str, Any] | dict[str, int] | dict[str, str] | None=None) -> None:
        self.clock = Clock()
        self.s = dict(s or {})
        self.games = list(games)
        self.killing_games: set[int] = set()
        self.unavailable_agents: dict[int, tuple[int, str]] = {}
        self.runs = dict(runs or {})
        self.messengers: dict[int, Any] = {}       # a game's messenger, or the test's stand-in for one
        self.follow_keys: dict[int, Any] = {}
        self.chats: dict[int, Any] = {}
        self.chat_windows: dict[int, Any] = {}
        self.items: list[Any] = []
        self.log_lines: list[tuple[str, bool]] = []
        self.last_line: dict[int, str] = {}
        self.silenced: set[int] = set()
        self.always_muted: set[int] = set()
        self.voice_fixed: dict[int, bool] = {}
        self.keys_allowed: dict[int, bool] = {}
        self.destroyed = False
        self.snap: tuple[int, dict[str, Any], float] | None = None
        self.game_list, self.log_filter, self.log_box = Widget(0), Widget(0), Widget()
        self.fields = {"activity": Widget()}
        self.start_btn, self.stop_btn, self.pause_btn, self.what = Widget(), Widget(), Widget(), Widget()
        self.plan_list, self.nb = Widget(), Widget()
        self.said: list[str] = []
        self.started: list[tuple[int | None, Any, bool]] = []     # (pid, what to run, asked remotely)
        self.stopped: list[int | None] = []
        self.shutdowns = 0
        self.status_text = ""

    def __getattr__(self, name: str) -> Any:
        attr = getattr(main.MainFrame, name)
        return attr.__get__(self) if callable(attr) and hasattr(attr, "__get__") else attr

    # what would touch the screen or the computer
    def say(self, text: str, run: FakeRun | None=None, event: bool=False) -> None:
        self.said.append(text)

    def start(self, pid: int | None=None, item: str | None=None, remote: bool=False) -> str:
        self.started.append((pid, item, remote))
        return "started"

    def stop(self, pid: int | None=None) -> None:
        self.stopped.append(pid)

    def poll(self) -> None:
        pass

    def SetStatusText(self, text: str) -> None:
        self.status_text = text

    def shut_down(self) -> None:
        self.shutdowns += 1


def test_restock_now_tool_dispatches_the_shared_script_job() -> None:
    from unclefarmer.gui.mainparts import editing

    calls: list[tuple[str, str]] = []
    def run_errand(text: str, title: str) -> None:
        calls.append((text, title))

    frame: Any = SimpleNamespace(run_errand=run_errand)
    editing.EditingMixin.restock_now(frame)
    assert calls == [("restock\n", "Restocking supplies")]


def game_key(modifiers: int = wx.MOD_NONE, repeat: bool = False, key: int = wx.WXK_DELETE) -> SimpleNamespace:
    return SimpleNamespace(GetKeyCode=returning(key), GetModifiers=returning(modifiers),
                           IsAutoRepeat=returning(repeat), Skip=lambda: None)


@pytest.mark.parametrize("answer", [wx.YES, wx.NO])
def test_delete_confirms_the_selected_game_with_its_server_and_defaults_to_no(
        monkeypatch: pytest.MonkeyPatch, answer: int) -> None:
    profile = settings.character_profile("Second character", 27, "S1")
    frame = Win([(4, "First character", "Town"), (9, profile, "Town")])
    frame.game_list.selection = 1
    confirmations: list[tuple[str, int]] = []
    requests: list[tuple[list[int], bool]] = []

    def confirm(message: str, title: str, style: int, parent: object) -> int:
        confirmations.append((message, style))
        frame.game_list.selection = 0       # a selection change while the modal is open cannot retarget it
        return answer

    def close(pids: list[int], then: Callable[[list[int]], None], *, force: bool) -> None:
        requests.append((pids, force))

    monkeypatch.setattr(wx, "MessageBox", confirm)
    monkeypatch.setattr(games_part.agentfix, "close_then", close)
    frame.on_game_key(game_key())
    assert len(confirmations) == 1
    assert "Second character - S1" in confirmations[0][0]
    assert confirmations[0][1] & wx.YES_NO and confirmations[0][1] & wx.NO_DEFAULT
    assert requests == ([([9], True)] if answer == wx.YES else [])


def test_shift_delete_kills_without_asking_and_refreshes_after_the_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    frame = Win([(4, "First", "Town"), (9, "Second", "Town")])
    frame.game_list.selection = 1
    frame.snap = (9, {"ok": True}, frame.clock.time())
    finished: list[Callable[[list[int]], None]] = []
    refreshed: list[bool] = []

    def unexpected(*_args: object) -> None:
        pytest.fail("unexpected confirmation")

    def close(pids: list[int], then: Callable[[list[int]], None], *, force: bool) -> None:
        assert pids == [9] and force
        finished.append(then)

    monkeypatch.setattr(wx, "MessageBox", unexpected)
    monkeypatch.setattr(games_part.agentfix, "close_then", close)
    monkeypatch.setattr(frame, "refresh_games", lambda: refreshed.append(True))
    frame.on_game_key(game_key(wx.MOD_SHIFT))
    frame.on_game_key(game_key(wx.MOD_SHIFT))      # the same game is already being killed
    assert len(finished) == 1 and frame.killing_games == {9}
    assert not frame.stopped and not refreshed and not frame.said
    finished[0]([])
    assert frame.stopped == [9] and refreshed == [True] and not frame.killing_games
    assert frame.snap is None
    assert frame.said == ["Game closed by force: Second."]        # said once, now that it is done


def test_game_shortcuts_ignore_repeat_other_modifiers_and_no_game(
        monkeypatch: pytest.MonkeyPatch, spoken: list[str]) -> None:
    def unexpected(*_args: object, **_kwargs: object) -> None:
        pytest.fail("no game should be killed or confirmed")

    monkeypatch.setattr(wx, "MessageBox", unexpected)
    monkeypatch.setattr(games_part.agentfix, "close_then", unexpected)
    # no game in the list: the keys say why nothing happens (they were silent)
    Win().on_game_key(game_key())
    Win().on_game_key(game_key(wx.MOD_SHIFT))
    assert spoken == ["No game with the agent is running."] * 2
    frame = Win([(4, "First", "Town"), (9, "Second", "Town")])
    skipped: list[int] = []

    def pressed(modifiers: int = wx.MOD_NONE, repeat: bool = False, key: int = wx.WXK_DELETE) -> None:
        event = game_key(modifiers, repeat, key)
        event.Skip = lambda: skipped.append(key)
        frame.on_game_key(event)

    pressed(wx.MOD_SHIFT, repeat=True)             # a key held down: swallowed, not passed on
    assert skipped == [] and len(spoken) == 2
    pressed(wx.MOD_CONTROL)                        # Ctrl+Delete, Ctrl+Shift+Delete, Alt+Delete, Backspace: the
    pressed(wx.MOD_SHIFT | wx.MOD_CONTROL)         # system's, nothing is closed, asked or said
    pressed(wx.MOD_ALT)
    pressed(key=wx.WXK_BACK)
    assert skipped == [wx.WXK_DELETE] * 3 + [wx.WXK_BACK] and len(spoken) == 2 and not frame.said


def test_failed_game_kill_reports_the_error_and_refreshes_without_stopping_the_bot(
        monkeypatch: pytest.MonkeyPatch) -> None:
    frame = Win([(4, "Target", "Town")])
    frame.killing_games.add(4)
    messages: list[str] = []

    def report(_parent: object, message: str) -> None:
        messages.append(message)

    monkeypatch.setattr(games_part, "error", report)
    monkeypatch.setattr(frame, "refresh_games", lambda: messages.append("refreshed"))
    frame._game_killed(4, "Target", [4])
    assert "Couldn't close Target by force." in messages[0] and messages[1:] == ["refreshed"]
    assert not frame.killing_games and not frame.stopped
    assert frame.said == []                    # nothing was closed, so nothing is announced as closed


def test_force_close_worker_checks_game_identity_and_keeps_the_requested_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import agentfix

    closed: list[list[int]] = []
    results: list[list[int]] = []

    class ImmediateThread:
        def __init__(self, *, target: Callable[[], None], daemon: bool, name: str) -> None:
            self.target = target

        def start(self) -> None:
            self.target()

    def close(pids: list[int], *, force: bool) -> list[int]:
        assert force
        closed.append(pids)
        return []

    def call_after(done: Callable[[list[int]], None], left: list[int]) -> None:
        done(left)

    monkeypatch.setattr(agentfix.threading, "Thread", ImmediateThread)
    monkeypatch.setattr(agentfix, "running_pids", returning([4, 9]))
    monkeypatch.setattr(agentfix.gameinstall, "close_games", close)
    monkeypatch.setattr(wx, "CallAfter", call_after)
    agentfix.close_then([9, 12], results.append, force=True)
    assert closed == [[9]] and results == [[12]]


class FakeRun:
    def __init__(self, pid: int, title: str="wolves", character: str="Ali", bot: Any = None, tally: Any = None) -> None:
        self.pid, self.title, self.character, self.bot, self.tally = pid, title, character, bot, tally
        self.kind, self.started, self.stops = "plan", 0.0, 0
        self.ended_by_itself, self.after_stop, self._farmed, self.alive = False, "", False, True
        self.log_path: str | None = None          # the character's own log file, once the run has one

    def stop(self) -> None:
        self.stops += 1

    def is_alive(self):
        return self.alive

    def farmed(self) -> bool:
        return self._farmed


def bot(kills: int=0, deaths: int=0, paused: bool=False) -> types.SimpleNamespace:
    b = SimpleNamespace(kills=kills, deaths=deaths, paused=threading.Event())
    if paused:
        b.paused.set()
    return b


def test_a_live_server_label_promotes_the_id_only_game_row_and_never_downgrades() -> None:
    fallback = settings.character_profile("Killua", 2905)
    on_s1 = settings.character_profile("Killua", 2905, "S1")
    w = Win(games=[(1, fallback, "central plains")], runs={1: FakeRun(1)})
    snap = {"self": {"id": 2905, "name": "Killua", "hp": 1, "maxhp": 1},
            "map": {"name": "central plains"}, "_server": "S1"}
    w.render(1, snap, {})
    assert w.games[0][1] == on_s1

    snap["_server"] = ""
    w.render(1, snap, {})
    assert w.games[0][1] == on_s1


@pytest.fixture
def spoken(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    out: list[str] = []
    monkeypatch.setattr(speech, "speak", stand_in(speech.speak, lambda text, interrupt=False: out.append(text) or True))
    return out


# ================================================================ games
def test_a_game_row_says_who_where_and_what_runs() -> None:
    w = Win(games=[(1, "Ali", "turkey cave"), (2, "", "")],
            runs={1: FakeRun(1, bot=bot())})
    assert w.game_row(w.games[0]) == ("Ali", "turkey cave", "Running wolves")
    assert w.game_row(w.games[1]) == ("Not logged in", "", "Stopped")
    w.runs[1].bot.paused.set()
    assert w.game_row(w.games[0])[2] == "Paused wolves"
    w.label_games()
    assert w.game_list.items[(0, 2)] == "Paused wolves"


def test_the_selected_game_is_the_list_s_selection() -> None:
    w = Win(games=[(1, "Ali", "a"), (2, "Sara", "b")])
    w.game_list.selection = 1
    assert (w.selected_pid(), w.selected_character()) == (2, "Sara")
    w.game_list.selection = -1                   # nothing selected
    assert w.selected_pid() is None and w.selected_character() is None


def test_plan_commands_follow_the_visible_plan_control() -> None:
    w = Win()
    w.items = [("plan", "wolves"), ("script", "daily")]
    w.what, w.plan_list, w.nb = Widget(0), Widget(1), Widget(1)
    assert w.active_item() == ("script", "daily")
    w.nb.selection = 0
    assert w.active_item() == ("plan", "wolves")


def test_menu_actions_follow_the_selected_game_and_plan_state() -> None:
    none = main.action_menu_states(available=False, running=False, any_running=True, has_items=True,
                                   has_messengers=False, selected=None)
    assert not none["run_start"] and none["run_stop_all"] and none["run_results"]
    assert none["messages_private"] and none["character_import"] and not none["tools_gather"]

    stopped = main.action_menu_states(available=True, running=False, any_running=False, has_items=True,
                                      has_messengers=True, selected=("plan", "wolves"))
    assert stopped["run_start"] and stopped["run_walk"] and stopped["character_scan"]
    assert stopped["tools_gem"] and stopped["plans_duplicate"] and stopped["plans_export"]

    running = main.action_menu_states(available=True, running=True, any_running=True, has_items=True,
                                      has_messengers=True, selected=("script", "daily"))
    assert running["run_stop"] and running["run_pause"] and running["run_stop_all"]
    assert not running["run_start"] and not running["run_walk"] and not running["character_scan"]
    assert not running["tools_dungeon"] and not running["plans_duplicate"] and not running["plans_export"]
    # Force-close this game: needs a game, and is there for a game whose bot runs (that is when it is wanted)
    closing = main.action_menu_states(available=True, running=True, any_running=True, has_items=True,
                                      has_messengers=True, selected=("script", "daily"), closing=True)
    assert not none["game_force_close"] and stopped["game_force_close"] and running["game_force_close"]
    assert not closing["game_force_close"]            # greyed while that game is being closed


def test_a_reading_is_reused_only_for_its_game_and_while_fresh() -> None:
    w = Win()
    w.snap = (1, {"ok": True}, w.clock.time())
    assert w.cached(1) == {"ok": True}
    assert w.cached(2) is None
    w.clock.advance(SNAP_FRESH + 1)
    assert w.cached(1) is None


def test_the_run_text_says_how_long_and_how_it_went() -> None:
    w = Win()
    assert w.run_text(None) == "Not running"
    run = FakeRun(1, bot=bot(kills=12, deaths=1))
    w.clock.now = run.started + 3700
    assert w.run_text(run) == "1 h 1 min, 12 kills, 1 deaths"


# ================================================================ runs
def test_the_pause_key_acts_on_the_game_in_front_if_it_is_ours(monkeypatch: pytest.MonkeyPatch) -> None:
    w = Win(games=[(1, "Ali", ""), (2, "Sara", "")], runs={2: FakeRun(2)})
    monkeypatch.setattr(runs_part, "foreground_pid", stand_in(runs_part.foreground_pid, lambda: 2))
    w.toggle()
    assert w.stopped == [2] and w.started == []          # Sara's runs: Pause stops it
    monkeypatch.setattr(runs_part, "foreground_pid", stand_in(runs_part.foreground_pid, lambda: 999))     # not one of ours
    w.game_list.selection = 0
    w.toggle()
    assert w.started == [(1, None, False)]               # the selected game starts


def test_pause_and_go_on() -> None:
    run = FakeRun(1, bot=bot())
    w = Win(games=[(1, "Ali", "")], runs={1: run})
    w.toggle_pause(1)
    assert run.bot.paused.is_set() and w.said[-1] == "Paused"
    assert w.pause_btn.label == "Go &on"
    w.toggle_pause(1)
    assert not run.bot.paused.is_set() and w.said[-1] == "Going on"
    w.toggle_pause(5)
    assert w.said[-1] == "The bot isn't running."


def test_stop_every_bot() -> None:
    w = Win()
    w.stop_all()
    assert w.said == ["No bot is running."]
    runs = {1: FakeRun(1), 2: FakeRun(2)}
    w.runs = runs
    w.stop_all()
    assert [r.stops for r in runs.values()] == [1, 1]


def test_stop_also_ends_the_walks_of_the_follow_key() -> None:
    class Keeper:
        cancelled = 0

        def cancel(self) -> None:
            self.cancelled += 1

    w = Win(runs={1: FakeRun(1)})
    w.follow_keys = {1: Keeper(), 2: Keeper()}
    runs_part.RunsMixin.stop(cast(Any, w), 1)                   # (Win.stop only records)
    assert [k.cancelled for k in w.follow_keys.values()] == [1, 0]
    w.runs = {}
    w.stop_all()                                                # a walk is no run
    assert [k.cancelled for k in w.follow_keys.values()] == [2, 1]


def test_log_lines_say_whose_they_are_once_there_are_two_games() -> None:
    w = Win(games=[(1, "Ali", "")])
    assert not w.tagged()
    w.games.append((2, "Sara", ""))
    assert w.tagged()


# ================================================================ log
def test_a_log_line_is_kept_shown_and_spoken_when_it_matters(spoken: list[Any]) -> None:
    run = FakeRun(1, character="Ali")
    w = Win(games=[(1, "Ali", ""), (2, "Sara", "")], runs={1: run})
    w._append("12:00:00  wolf down", False, run)
    w._append("12:00:01  stuck near 4,5", True, run)
    assert w.log_lines == [("12:00:00  Ali: wolf down", False), ("12:00:01  Ali: stuck near 4,5", True)]
    assert w.last_line[1] == "stuck near 4,5"
    assert w.fields["activity"].value == "stuck near 4,5"     # the selected game's activity field
    assert spoken == ["Ali: stuck near 4,5"]


def test_the_log_keeps_its_last_lines_only() -> None:
    w = Win()
    for i in range(LOG_LIMIT + 1):
        w._append("line %d" % i, False)
    assert len(w.log_lines) < LOG_LIMIT and w.log_lines[-1][0] == "line %d" % LOG_LIMIT


def test_a_finished_run_leaves_and_a_farming_end_can_shut_the_computer_down() -> None:
    done = FakeRun(1)
    done.ended_by_itself, done._farmed, done.after_stop = True, True, "shutdown"
    other = FakeRun(2)
    w = Win(games=[(1, "Ali", ""), (2, "Sara", "")], runs={1: done, 2: other}, s={"after_stop": "shutdown"})
    w._done(done)
    assert 1 not in w.runs and w.shutdowns == 0
    assert w.said == ["The computer shuts down once the other bots have finished."]
    w._done(other)
    assert w.runs == {} and w.shutdowns == 1


def test_a_run_that_didn_t_farm_never_shuts_the_computer_down() -> None:
    run = FakeRun(1)
    run.ended_by_itself, run.after_stop = True, "shutdown"         # a tool or a walk: no farming
    w = Win(runs={1: run})
    w._done(run)
    assert w.shutdowns == 0


# ================================================================ private messages and chat
def test_our_characters_are_found_through_their_own_game() -> None:
    class Link:
        def json(self, line: str) -> Any:
            return {"ok": True, "map": {"id": 5302}, "self": {"x": 10.0, "y": 20.0}}

    w = Win(games=[(1, "Ali", ""), (2, "Sara", "")])
    w.messengers = {1: SimpleNamespace(link=Link()), 2: SimpleNamespace(link=None)}
    assert w.locate(" ali ") == (5302, 10.0, 20.0)
    assert w.locate("Sara") is None                       # her game has no link yet
    assert w.locate("Nobody") is None


def test_a_character_with_its_own_key_is_still_found_and_started_by_its_name() -> None:
    class Link:
        def json(self, line: str) -> Any:
            return {"ok": True, "map": {"id": 5302}, "self": {"x": 10.0, "y": 20.0}}

    key = settings.character_profile("Ali", 2905, "S1")
    w = Win(games=[(1, key, "")], s={"last_runs": {"Ali": "plan:wolves"}})     # saved before keys
    w.messengers = {1: SimpleNamespace(link=Link())}
    assert w.locate("ali") == (5302, 10.0, 20.0)
    w.items = [("plan", "wolves")]
    assert w.start_bot(1, "") == "started" and w.started[-1][1] == ("plan", "wolves")


def test_the_latest_sighting_of_a_player_counts_while_it_is_recent() -> None:
    w = Win()
    now = w.clock.time()
    w.messengers = {1: SimpleNamespace(sightings={"kim": (1041, 1, 2, now - 100)}),
                    2: SimpleNamespace(sightings={"kim": (5302, 3, 4, now - 10)})}
    assert w.last_seen("Kim") == (5302, 3, 4, 10)
    w.clock.advance(talk_part.TalkMixin.SEEN_FOR)
    assert w.last_seen("Kim") is None


def test_start_from_a_private_message_finds_the_plan() -> None:
    w = Win(games=[(1, "Ali", "")], s={"last_runs": {"Ali": "plan:wolves"}})
    w.items = [("plan", "wolves"), ("plan", "turkey cave"), ("script", "daily")]
    assert w.start_bot(1, "TURKEY") == "started" and w.started[-1] == (1, ("plan", "turkey cave"), True)
    assert w.start_bot(1, "") == "started" and w.started[-1][1] == ("plan", "wolves")    # the last one
    assert w.start_bot(1, "bears") == "No plan called bears."
    w.s = {}
    assert w.start_bot(1, "") == "Which plan? Send: start <plan name>"


def test_a_private_message_plays_its_tone_and_a_channel_line_is_read_when_wanted(monkeypatch: pytest.MonkeyPatch, spoken: list[Any]) -> None:
    played: list[str] = []
    monkeypatch.setattr(tones, "play", stand_in(tones.play, lambda name: played.append(name)))
    monkeypatch.setattr(talk_part, "foreground_pid", stand_in(talk_part.foreground_pid, lambda: None))
    w = Win(games=[(1, "Ali", "")], s={"pm_trusted": ["Boss"], "chat_read": "open", "chat_speak": ["4"]})
    w.chat_line(1, {"channel": chat.PRIVATE, "name": "Boss", "text": "hi"})
    w.chat_line(1, {"channel": chat.PRIVATE, "name": "Kim", "text": "hi"})
    assert played == ["chime", "ding"] and spoken == []

    team = {"channel": "4", "name": "Sara", "text": "need heals", "when": 0}
    w.chat_line(1, team)
    assert spoken == []                                    # read only while the Chat window is open
    shown: list[dict[str, Any]] = []
    w.chat_windows[1] = SimpleNamespace(add=shown.append)
    w.chat_line(1, team)
    w.chat_line(1, dict(team, channel="0"))                # Global isn't one to read
    w.chat_line(1, dict(team, name="ali"))                 # our own line
    assert spoken == ["Team, Sara: need heals"] and len(shown) == 3


def test_nothing_is_read_or_played_while_that_game_is_in_front(monkeypatch: pytest.MonkeyPatch, spoken: list[Any]) -> None:
    played: list[str] = []
    monkeypatch.setattr(tones, "play", stand_in(tones.play, lambda name: played.append(name)))
    monkeypatch.setattr(talk_part, "foreground_pid", stand_in(talk_part.foreground_pid, lambda: 1))
    w = Win(games=[(1, "Ali", "")], s={"chat_read": "always", "chat_speak": ["4"]})
    w.chat_line(1, {"channel": chat.PRIVATE, "name": "Kim", "text": "hi"})
    w.chat_line(1, {"channel": "4", "name": "Sara", "text": "hi", "when": 0})
    assert played == [] and spoken == []


def test_with_two_games_each_chat_line_read_starts_with_the_character(
        monkeypatch: pytest.MonkeyPatch, spoken: list[Any]) -> None:
    monkeypatch.setattr(talk_part, "foreground_pid", stand_in(talk_part.foreground_pid, lambda: None))
    ali = settings.character_profile("Ali", 2905, "S1")
    w = Win(games=[(1, ali, ""), (2, "Sara", ""), (3, "", "")], s={"chat_read": "always", "chat_speak": ["4", "3"]})
    team = {"channel": "4", "name": "Kim", "text": "need heals", "when": 0}
    for pid in (1, 2, 3):                                     # one team line, heard by each game: read for each
        w.chat_line(pid, team)
    assert spoken == ["Ali: Team, Kim: need heals", "Sara: Team, Kim: need heals", "game 3: Team, Kim: need heals"]
    spoken.clear()
    own = {"channel": "3", "name": "Ali", "text": "hi all", "when": 0}
    w.chat_line(1, own)                                       # what we said ourselves: not read by that game
    w.chat_line(2, own)
    assert spoken == ["Sara: Gang, Ali: hi all"]


def test_with_two_games_the_bot_s_lines_and_private_messages_say_the_name(spoken: list[Any]) -> None:
    w = Win(games=[(1, "Ali", ""), (2, "Sara", "")])
    w._note("message from Kim: hi", True, "Sara", private=True)
    w._append("12:00:00  stuck", True, FakeRun(pid=1, character="Ali"))
    assert spoken == ["Sara: message from Kim: hi", "Ali: stuck"]


def test_each_game_gets_one_messenger_and_one_chat_feed(monkeypatch: pytest.MonkeyPatch) -> None:
    class Fake:
        made: ClassVar[list[int]] = []

        def __init__(self, pid: int, *a: object, **k: object) -> None:
            self.pid, self.stopped, self.unsupported = pid, False, False
            Fake.made.append(pid)

        def start(self) -> None:
            pass

        def stop(self) -> None:
            self.stopped = True

        def is_alive(self):
            return not self.stopped

    monkeypatch.setattr(messages, "Messenger", Fake)
    monkeypatch.setattr(chat, "Feed", Fake)
    monkeypatch.setattr(pfollow, "Keeper", Fake)
    w = Win(games=[(1, "Ali", ""), (2, "Sara", "")])
    w.keep_messengers()
    w.keep_chats()
    assert sorted(w.messengers) == [1, 2] and sorted(w.chats) == [1, 2]
    gone = w.messengers[2]
    w.games = [(1, "Ali", "")]                             # Sara's game closed
    w.keep_messengers()
    w.keep_messengers()
    assert sorted(w.messengers) == [1] and gone.stopped
    assert Fake.made.count(1) == 2                         # one messenger and one feed, never again
    w.keep_follow_keys()
    assert sorted(w.follow_keys) == [1]
    services = [*w.messengers.values(), *w.chats.values(), *w.follow_keys.values()]
    w.games = []
    monkeypatch.setattr(games_part, "agents", returning([]))
    w.poll = types.MethodType(games_part.GamesMixin.poll, w)
    w.poll()
    assert not w.messengers and not w.chats and not w.follow_keys and all(service.stopped for service in services)
    assert w.status_text == "0 games, 0 bots running"


# ================================================================ results and the game's voice
def test_shift_pause_speaks_the_running_results_else_the_last_run(monkeypatch: pytest.MonkeyPatch, spoken: list[Any]) -> None:
    monkeypatch.setattr(results_part, "foreground_pid", stand_in(results_part.foreground_pid, lambda: None))
    monkeypatch.setattr(stats, "short", stand_in(stats.short, lambda r, drop=None: "%d kills, drop %s" % (r["kills"], drop)))
    monkeypatch.setattr(stats, "runs", stand_in(stats.runs, lambda character, since=None, kind=stats.FARMING, until=None: [{"kills": 7}] if character == "Sara" and kind == stats.FARMING else []))
    tally = SimpleNamespace(result=lambda: {"kills": 40}, drop_left=3600)
    w = Win(games=[(1, "Ali", ""), (2, "Sara", ""), (3, "New", "")], runs={1: FakeRun(1, tally=tally)})
    w.speak_results()
    w.game_list.selection = 1
    w.snap = (2, {"ok": True, "self": {"sheet": {"drop_seconds": 1200, "age": 0}}}, w.clock.time())   # Sara's game, open
    w.speak_results()
    w.game_list.selection = 2
    w.speak_results()
    assert spoken == ["Ali: 40 kills, drop 3600", "Sara, last run: 7 kills, drop 1200", "No results yet."]


def test_results_are_spoken_every_so_often_while_farming(monkeypatch: pytest.MonkeyPatch, spoken: list[Any]) -> None:
    monkeypatch.setattr(stats, "short", stand_in(stats.short, lambda r, drop=None: "ok"))
    tally = SimpleNamespace(result=returning(dict[str, Any]()), spoken=0.0, drop_left=None)
    w = Win(runs={1: FakeRun(1, tally=tally)}, s={"results_every": 30})
    w.clock.now = 29 * 60
    w.progress()
    assert spoken == []
    w.clock.now = 30 * 60
    w.progress()
    w.progress()
    assert spoken == ["Ali: ok"]
    w.s["results_every"] = 0
    w.clock.now = 120 * 60
    w.progress()
    assert spoken == ["Ali: ok"]


def test_every_game_is_muted_once_when_its_speech_is_always_off(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[Callable[[], object]] = []

    def thread(target: Callable[..., object], args: tuple[object, ...] = (), daemon: bool | None = None) -> SimpleNamespace:
        return SimpleNamespace(start=lambda: started.append(target))
    monkeypatch.setattr(gamespeech.threading, "Thread", thread)
    w = Win(games=[(1, "Ali", ""), (2, "Sara", "")], s={"game_speech": "always"})
    w.keep_silent()
    w.keep_silent()
    assert w.silenced == {1, 2} and len(started) == 1     # once per game
    w2 = Win(games=[(1, "Ali", "")], s={"game_speech": "running"})
    w2.keep_silent()
    assert w2.silenced == set()


def test_the_voice_fix_is_sent_only_when_it_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[Callable[[], object]] = []
    sent: list[tuple[int, str]] = []

    def thread(target: Callable[[], object], daemon: bool | None = None, name: str | None = None) -> SimpleNamespace:
        return SimpleNamespace(start=lambda: started.append(target))

    class Link:
        def __init__(self, pid: int, timeout: float) -> None:
            self.pid = pid

        def __enter__(self) -> "Link":
            return self

        def __exit__(self, *exc: object) -> None:
            pass

        def send(self, line: str) -> str:
            sent.append((self.pid, line))
            return line.split()[-1]
    monkeypatch.setattr(results_part.threading, "Thread", thread)
    monkeypatch.setattr(results_part, "AgentLink", Link)
    w = Win(games=[(1, "Ali", ""), (2, "Sara", "")], s={})
    w.keep_voice_fix()
    assert started == [] and sent == []                  # on by default, as every game starts: nothing to say
    w.s["fix_voice"] = False
    w.keep_voice_fix()
    w.keep_voice_fix()
    assert len(started) == 1                             # once per change
    started[0]()
    assert sent == [(1, "voicefix off"), (2, "voicefix off")]
    w.games.append((3, "Zoya", ""))
    w.keep_voice_fix()
    started[1]()
    assert sent[-1] == (3, "voicefix off")               # a game opened later is told too
    w.s["fix_voice"] = True
    w.keep_voice_fix()
    started[2]()
    assert sent[-3:] == [(1, "voicefix on"), (2, "voicefix on"), (3, "voicefix on")]


def test_other_programs_keys_are_switched_only_when_the_setting_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[Callable[[], object]] = []
    sent: list[tuple[int, str]] = []

    def thread(target: Callable[[], object], daemon: bool | None = None, name: str | None = None) -> SimpleNamespace:
        return SimpleNamespace(start=lambda: started.append(target))

    class Link:
        def __init__(self, pid: int, timeout: float) -> None:
            self.pid = pid

        def __enter__(self) -> "Link":
            return self

        def __exit__(self, *exc: object) -> None:
            pass

        def send(self, line: str) -> str:
            sent.append((self.pid, line))
            return line.split()[-1]
    monkeypatch.setattr(results_part.threading, "Thread", thread)
    monkeypatch.setattr(results_part, "AgentLink", Link)
    w = Win(games=[(1, "Ali", ""), (2, "Sara", "")], s={})
    w.keep_other_keys()
    assert started == [] and sent == []                  # taken by default, as every game with the agent starts: nothing to say
    w.s["other_keys"] = False
    w.keep_other_keys()
    w.keep_other_keys()
    assert len(started) == 1                             # once per change
    started[0]()
    assert sent == [(1, "injected off"), (2, "injected off")]
    w.games.append((3, "Zoya", ""))
    w.keep_other_keys()
    started[1]()
    assert sent[-1] == (3, "injected off")               # a game opened later is told too
    w.s["other_keys"] = True
    w.keep_other_keys()
    started[2]()
    assert sent[-3:] == [(1, "injected on"), (2, "injected on"), (3, "injected on")]


def test_an_empty_game_folder_setting_is_filled_in_from_the_installed_agent(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer import gameinstall
    from unclefarmer.gui.mainparts import editing

    saved: list[dict[str, Any]] = []
    monkeypatch.setattr(gameinstall, "status", stand_in(gameinstall.status, lambda folder: "installed" if folder == "D:/Game" else "nogame"))
    monkeypatch.setattr(gameinstall, "find_installed", stand_in(gameinstall.find_installed, lambda remembered="": "D:/Game"))
    def save(parent: object, writer: Callable[..., object], data: dict[str, Any]) -> bool:
        saved.append(dict(data))
        return True
    monkeypatch.setattr(editing, "save_file", save)
    frame: Any = types.SimpleNamespace(s={"game_folder": ""})
    assert editing.EditingMixin.remember_game_folder(frame) == "D:/Game"
    assert frame.s["game_folder"] == "D:/Game" and saved == [{"game_folder": "D:/Game"}]
    assert editing.EditingMixin.remember_game_folder(frame) == "D:/Game" and len(saved) == 1   # once


def test_automatic_login_opens_only_one_client_then_uses_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """A schedule tick cannot make a new window every time the game is still loading."""
    opened: list[None] = []
    frame = cast(Any, types.SimpleNamespace(games=[], runs={}, pending_logins={}))
    frame.refresh_games = lambda: None
    frame.open_client_for_login = lambda: opened.append(None) or None
    monkeypatch.setattr(runs_part.time, "monotonic", lambda: 10.0)

    first = runs_part.RunsMixin.automatic_login_window(frame, "Hero\x1fS1\x1f1")
    second = runs_part.RunsMixin.automatic_login_window(frame, "Hero\x1fS1\x1f1")
    frame.games = [(44, None, None)]
    ready = runs_part.RunsMixin.automatic_login_window(frame, "Hero\x1fS1\x1f1")

    assert first == (None, "opening a game for Hero - S1")
    assert second == first and opened == [None]
    assert ready == (44, "") and frame.pending_logins == {}


def test_a_stale_agent_record_does_not_make_the_game_refresh_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    """An old port file with a reused PID must not prevent the main window from appearing."""
    reads: list[None] = []
    def no_games() -> list[tuple[int, str | None, str | None]]:
        reads.append(None)
        return []

    monkeypatch.setattr(games_part, "games", no_games)
    def agent_rows() -> list[tuple[int, int, str]]:
        return [(9000, 42, "old")]

    monkeypatch.setattr(games_part, "agents", agent_rows)
    window = Win()

    window.refresh_games()
    window.poll()

    assert reads == [None]
    assert window.unavailable_agents == {42: (9000, "old")}


def test_a_start_from_inside_a_game_runs_the_last_plans_own_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    """The last-run swap must read that plan's text, never run the selected plan under its name."""
    made: list[tuple[str, str]] = []

    class Run:
        def __init__(self, text: str, title: str, pid: int, *a: object, **k: object) -> None:
            made.append((text, title))
            self.title = title

        def start(self) -> None:
            pass

    def read(item: Any, profile: str | None) -> tuple[str, str | None, None]:
        return "steps of %s" % item[1], profile, None

    monkeypatch.setattr(runs_part, "Run", Run)
    monkeypatch.setattr(runs_part, "run_text_and_profile", read)
    def saved(*args: object) -> bool:
        return True
    monkeypatch.setattr(runs_part, "save_file", saved)
    frame: Any = SimpleNamespace(
        s={"last_runs": {"Ali": "plan:wolves"}}, games=[(1, "Ali", ""), (2, "Sara", "")], runs={}, last_line={},
        items=[("plan", "turkey"), ("plan", "wolves")], clock=Clock(), said=[],
        selected_item=lambda: None, selected_pid=lambda: 2, label_games=lambda: None, update_buttons=lambda: None,
        poll=lambda: None, on_log=None, on_done=None, locate=None, last_seen=None)
    frame.say = frame.said.append
    frame._item_for_game = types.MethodType(runs_part.RunsMixin._item_for_game, frame)

    assert runs_part.RunsMixin.start(frame, 1) == "Starting wolves."    # nothing selected: the last run
    frame.selected_item = lambda: ("plan", "turkey")
    frame.runs = {}
    assert runs_part.RunsMixin.start(frame, 1) == "Starting wolves."    # another one selected
    assert made == [("steps of wolves", "wolves"), ("steps of wolves", "wolves")]
    taken: list[tuple[int, str | None]] = []          # a run started takes a looked-at silent game over

    def drop_silent_look(pid: int, character: str | None) -> None:
        taken.append((pid, character))
    frame.drop_silent_look, frame.runs = drop_silent_look, {}
    runs_part.RunsMixin.start(frame, 1)
    assert taken == [(1, "Ali")]


def test_a_game_that_was_slow_once_comes_back_to_the_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """A live game that missed one refresh is pinged again later, not hidden until it restarts."""
    listed: list[list[tuple[int, str | None, str | None]]] = [[], [(42, "Ali", "Town")]]
    pinged: list[int] = []
    monkeypatch.setattr(games_part, "games", lambda: listed.pop(0))
    monkeypatch.setattr(games_part, "agents", lambda: [(9000, 42, "live")])
    def answers(pid: int) -> bool:
        pinged.append(pid)
        return True
    monkeypatch.setattr(games_part, "_answers", answers)
    window: Any = Win()
    window.refresh_games()
    assert window.games == [] and window.unavailable_agents == {42: (9000, "live")}

    window.poll = types.MethodType(games_part.GamesMixin.poll, window)
    window.SetStatusText = lambda text: None  # pyright: ignore[reportUnknownLambdaType]
    window.snap_busy = True                               # no game reading in this test
    window.poll()                                         # too soon: no ping, no rebuild
    assert pinged == []
    window.clock.advance(games_part.UNAVAILABLE_RETRY)
    window.poll()
    assert pinged == [42] and window.games == [(42, "Ali", "Town")] and window.unavailable_agents == {}


# ---------------------------------------------------------------- every row follows its character
def test_a_row_not_selected_follows_switch_account() -> None:
    bob = settings.character_profile("Bob", 9, "S1")
    hero = settings.character_profile("Hero", 7, "S1")
    w: Any = Win(games=[(1, hero, "Tulip City"), (2, hero, "Margit Rainforest")])
    w.game_list.selection = 0
    labelled: list[int] = []
    w.label_games = lambda: labelled.append(1)
    games_part.GamesMixin._got_names(w, [(1, hero, "Tulip City"), (2, bob, "Tulip City")])  # pyright: ignore[reportPrivateUsage]
    assert w.games == [(1, hero, "Tulip City"), (2, bob, "Tulip City")] and labelled == [1]
    games_part.GamesMixin._got_names(w, [(1, None, None)])     # game 2 didn't answer: its row stays
    assert w.games[1] == (2, bob, "Tulip City")                # (and the selected row is render's)


# ---------------------------------------------------------------- a reading older than the game list
def _hero_reading() -> dict[str, Any]:
    return {"ok": True, "self": {"name": "Hero", "id": 7}, "map": {"name": "Tulip City"}, "_server": "S1"}


def test_after_switch_account_an_older_reading_does_not_bring_the_character_back(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Seen live: half a second after Switch account the game list said nobody, but the poll
    rendered the reading of a few seconds before and wrote the character back into the row; the
    arnebia transfer then logged it out again at the login screen and stopped."""
    hero = settings.character_profile("Hero", 7, "S1")
    monkeypatch.setattr(games_part, "games", lambda: [(42, None, None)])
    monkeypatch.setattr(games_part, "agents", lambda: [(9000, 42, "live")])
    w: Any = Win(games=[(42, hero, "Tulip City")])
    w.snap = (42, _hero_reading(), w.clock.time())        # read just before the logout
    w.clock.advance(1.0)

    w.refresh_games()

    assert w.games == [(42, None, None)]
    assert w.snap is None and w.cached(42, 10.0) is None  # the poll can't render Hero back


def test_a_reading_of_the_same_character_survives_a_refresh(monkeypatch: pytest.MonkeyPatch) -> None:
    hero = settings.character_profile("Hero", 7, "S1")
    monkeypatch.setattr(games_part, "games", lambda: [(42, hero, "Tulip City")])
    monkeypatch.setattr(games_part, "agents", lambda: [(9000, 42, "live")])
    w: Any = Win(games=[(42, hero, "Tulip City")])
    reading = (42, _hero_reading(), w.clock.time())
    w.snap = reading
    w.clock.advance(1.0)

    w.refresh_games()

    assert w.snap == reading                              # nothing to read again


def test_a_login_screen_reading_survives_a_refresh_that_says_nobody_too(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(games_part, "games", lambda: [(42, None, None)])
    monkeypatch.setattr(games_part, "agents", lambda: [(9000, 42, "live")])
    w: Any = Win(games=[(42, None, None)])  # pyright: ignore[reportArgumentType]
    reading = (42, None, w.clock.time())                  # a failed reading: nobody in
    w.snap = reading
    w.clock.advance(1.0)

    w.refresh_games()

    assert w.snap == reading


def test_a_reading_of_a_game_gone_from_the_list_is_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    hero = settings.character_profile("Hero", 7, "S1")
    nothing: list[tuple[int, str | None, str | None]] = []
    monkeypatch.setattr(games_part, "games", lambda: nothing)
    monkeypatch.setattr(games_part, "agents", lambda: [(9000, 41, "other")][:0])
    w: Any = Win(games=[(42, hero, "Tulip City")])
    w.snap = (42, _hero_reading(), w.clock.time())
    w.clock.advance(1.0)

    w.refresh_games()

    assert w.snap is None


def test_a_reading_asked_before_the_list_and_answered_after_it_is_left_out() -> None:
    """The reading's time is when it was asked: one asked before the logout and answered after
    the list was read must not land in the cache (the next poll would render it)."""
    w: Any = Win(games=[(42, None, None)])  # pyright: ignore[reportArgumentType]
    w.snap_busy = True
    polled: list[int] = []
    w.poll = lambda: polled.append(1)
    asked = w.clock.time()
    w.clock.advance(1.0)
    w.games_read = w.clock.time()                         # the list was read meanwhile: nobody

    games_part.GamesMixin._got_snapshot(w, 42, _hero_reading(), asked)

    assert w.snap is None and polled == [] and w.snap_busy is False


def test_a_reading_asked_after_the_list_is_kept_with_the_time_it_was_asked() -> None:
    w: Any = Win(games=[(42, None, None)])  # pyright: ignore[reportArgumentType]
    w.poll = lambda: None
    w.games_read = w.clock.time()
    w.clock.advance(0.5)
    asked = w.clock.time()
    w.clock.advance(2.0)                                  # a slow answer

    games_part.GamesMixin._got_snapshot(w, 42, _hero_reading(), asked)

    assert w.snap is not None and w.snap[2] == asked      # logged in after the list: Hero is real


def test_the_names_of_every_game_read_before_the_list_are_left_out() -> None:
    hero = settings.character_profile("Hero", 7, "S1")
    bob = settings.character_profile("Bob", 9, "S1")
    w: Any = Win(games=[(1, hero, "Tulip City"), (2, None, None)])  # pyright: ignore[reportArgumentType]
    w.game_list.selection = 0
    w.label_games = lambda: None
    asked = w.clock.time()
    w.clock.advance(1.0)
    w.games_read = w.clock.time()                         # game 2 logged out, then the list was read

    games_part.GamesMixin._got_names(w, [(1, hero, "Tulip City"), (2, bob, "Tulip City")], asked)

    assert w.games[1] == (2, None, None) and w.names_busy is False
    games_part.GamesMixin._got_names(w, [(1, hero, "Tulip City"), (2, bob, "Tulip City")], w.clock.time())
    assert w.games[1] == (2, bob, "Tulip City")           # a newer reading still updates the row


def test_the_windows_own_lines_go_to_the_days_log_file_too() -> None:
    """A stopped arnebia transfer said why only in the window: the player's log file had nothing."""
    import os
    import time
    from unclefarmer import paths
    from unclefarmer.gui.mainparts import logpane
    shown: list[str] = []
    def append(text: str, speak: bool, run: object, answer: bool = False) -> None:
        shown.append(text)
    w: Any = SimpleNamespace(_append=append)
    logpane.LogMixin.say(w, "The arnebia transfer stopped: why")
    logpane.LogMixin.say(w, "Stopping", cast(Any, SimpleNamespace(character="Hero", log_path=None)))
    with open(os.path.join(paths.LOGS, time.strftime("%Y-%m-%d") + ".log"), encoding="utf-8") as f:
        lines = f.read().splitlines()
    assert shown == ["The arnebia transfer stopped: why", "Stopping"]
    assert lines[-2].endswith("  The arnebia transfer stopped: why") and lines[-1].endswith("  Hero: Stopping")


def test_character_message_goes_to_its_log_and_private_message_stays_in_the_window() -> None:
    from pathlib import Path
    from unclefarmer import applog, paths

    who = settings.character_profile("Hero", 1001, "S1")
    path = applog.character_path("S1", 1001, "Hero", "elf")
    assert path
    applog.ensure_character(path)
    shown: list[str] = []

    def append(line: str, speak: bool) -> None:
        shown.append(line)

    window: Any = SimpleNamespace(destroyed=False, tagged=lambda: True, _append=append)
    talk_part.TalkMixin._note(window, "Automation started", False, who)
    talk_part.TalkMixin._note(window, "Private message", False, who, private=True)
    text = Path(path).read_text(encoding="utf-8")
    assert "Automation started" in text and "Private message" not in text
    assert len(shown) == 2 and "Hero: Private message" in shown[-1]
    assert not list(Path(paths.LOGS).glob("????-??-??.log"))


def test_a_slow_game_is_not_read_again_at_once_after_its_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """The throttle counts from the answer: a reading that took 3 s is older than 2 s when it comes
    back, and counting from the question started the next one at once, read after read."""
    w: Any = Win(games=[(42, None, None)])  # pyright: ignore[reportArgumentType]
    w.poll = lambda: None
    started: list[int] = []
    def thread(target: Callable[[], None], daemon: bool) -> SimpleNamespace:
        return SimpleNamespace(start=lambda: started.append(1))
    monkeypatch.setattr(games_part.threading, "Thread", thread)
    asked = w.clock.time()
    w.clock.advance(3.0)                                  # a slow game: 3 s for its answer
    games_part.GamesMixin._got_snapshot(w, 42, None, asked)
    games_part.GamesMixin.request_snapshot(w, 42)
    assert started == []                                  # not straight away
    w.clock.advance(2.5)
    games_part.GamesMixin.request_snapshot(w, 42)
    assert started == [1]


def test_a_running_game_that_missed_the_list_keeps_its_reading(monkeypatch: pytest.MonkeyPatch) -> None:
    """A game with a bot running stays in the list when it is slow to answer; its reading stays too."""
    hero = settings.character_profile("Hero", 7, "S1")
    none: list[tuple[int, str | None, str | None]] = []
    monkeypatch.setattr(games_part, "games", lambda: none)                    # it didn't answer this time
    monkeypatch.setattr(games_part, "agents", lambda: [(9000, 42, "live")])
    run = FakeRun(42, character="Hero")
    run.profile = hero  # pyright: ignore[reportAttributeAccessIssue]
    w: Any = Win(games=[(42, hero, "Tulip City")], runs={42: run})
    reading = (42, _hero_reading(), w.clock.time())
    w.snap = reading
    w.clock.advance(1.0)

    w.refresh_games()

    assert w.games == [(42, hero, None)] and w.snap == reading


# ================================================================ the player's own mute, and what a mute leaves
class MuteLink:
    """A game that takes the speech commands and says what it now does."""

    sent: ClassVar[list[tuple[int, str]]] = []

    def __init__(self, pid: int, timeout: float = 3) -> None:
        self.pid = pid

    def __enter__(self) -> "MuteLink":
        return self

    def __exit__(self, *exc: object) -> None:
        pass

    def send(self, line: str) -> str:
        if line == "speech":
            return "on"
        MuteLink.sent.append((self.pid, line))
        return line.split()[-1]


@pytest.fixture
def speech_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ctrl+M and Ctrl+U ask the games on a worker and say the answer from the window's thread:
    here both happen at once, so the answer can be read right after the call."""
    class Now:
        def __init__(self, target: Callable[..., object], args: tuple[Any, ...] = (), daemon: bool | None = None) -> None:
            self.target, self.args = target, args

        def start(self) -> None:
            self.target(*self.args)
    monkeypatch.setattr(results_part.threading, "Thread", Now)
    def at_once(f: Callable[..., object], *a: object) -> None:
        f(*a)
    monkeypatch.setattr(results_part.wx, "CallAfter", at_once)


def test_a_mute_by_hand_is_left_as_it_is_by_the_run_and_by_always(monkeypatch: pytest.MonkeyPatch, speech_at_once: None) -> None:
    MuteLink.sent = []
    monkeypatch.setattr(results_part, "AgentLink", MuteLink)
    run = SimpleNamespace(speech_choice=None)
    w = Win(games=[(1, "Ali", ""), (2, "Sara", "")], runs={1: cast(Any, run)})
    w.always_muted = {1, 2}
    w.game_list.selection = 0
    w.set_game_speech(False)
    assert MuteLink.sent == [(1, "speech off")] and run.speech_choice == "off"
    assert w.silenced == {1} and w.always_muted == {2}               # Ali's mute is the player's now
    w.game_list.selection = 1
    w.set_game_speech(True)
    assert w.silenced == {1, 2} and w.always_muted == set()


def test_the_choice_of_a_game_with_no_run_is_noted_too() -> None:
    w = Win(games=[(1, "Ali", "")])
    w.always_muted = {1}
    w.speech_chosen(1, "off")
    assert w.silenced == {1} and w.always_muted == set()
    bare = Win(games=[(1, "Ali", "")])
    bare.speech_chosen(1, "on")                                      # a window with no always_muted yet
    assert bare.silenced == {1}


# ================================================================ results of a character that only ran tools
def test_speaking_the_results_of_a_character_that_only_ran_tools(monkeypatch: pytest.MonkeyPatch, spoken: list[Any]) -> None:
    """A job's own record tells what it made, not "No results yet"."""
    job = {"kind": "tool", "tool": "gem_maker", "picked": {"Gem": 3}, "used": {"Shard": 9}}
    asked: list[tuple[str, str | None]] = []

    def runs(character: str, since: float | None = None, kind: str | None = "farming",
             until: float | None = None) -> list[dict[str, Any]]:
        asked.append((character, kind))
        return [job] if kind == "tool" else []
    monkeypatch.setattr(stats, "runs", runs)
    w = Win(games=[(1, "Ali", "")])
    w.snap = (1, {"ok": True, "self": {"sheet": {"drop_seconds": 1200, "age": 0}}}, w.clock.time())
    w.speak_results()
    assert asked == [("Ali", "farming"), ("Ali", "tool")]
    assert len(spoken) == 1 and spoken[0].startswith("Ali, last run: ") and "3 made or received" in spoken[0]


def test_a_farming_run_is_spoken_before_a_job(monkeypatch: pytest.MonkeyPatch, spoken: list[Any]) -> None:
    def runs(character: str, since: float | None = None, kind: str | None = "farming",
             until: float | None = None) -> list[dict[str, Any]]:
        return [{"kind": "tool", "tool": "gem_maker"}] if kind == "tool" else [{"kills": 7}]
    monkeypatch.setattr(stats, "runs", runs)
    monkeypatch.setattr(stats, "short", stand_in(stats.short, lambda r, drop=None: "%d kills" % r["kills"]))
    w = Win(games=[(1, "Ali", "")])
    w.snap = (1, {"ok": True, "self": {}}, w.clock.time())
    w.speak_results()
    assert spoken == ["Ali, last run: 7 kills"]


def test_a_character_with_nothing_recorded_has_no_results(monkeypatch: pytest.MonkeyPatch, spoken: list[Any]) -> None:
    monkeypatch.setattr(stats, "runs", stand_in(stats.runs, lambda character, since=None, kind="farming", until=None: []))
    w = Win(games=[(1, "Ali", "")])
    w.snap = (1, {"ok": True, "self": {}}, w.clock.time())
    w.speak_results()
    assert spoken == ["No results yet."]


# ================================================================ Scan now
def scanning(monkeypatch: pytest.MonkeyPatch, outcome: Exception | None) -> tuple[Win, list[str]]:
    """A window with a character selected, whose scan ends as outcome says (None: it works)."""
    scans: list[str] = []

    def scan_and_save(link: object, name: str, folder: str = "") -> None:
        scans.append(name)
        if outcome is not None:
            raise outcome

    class Link:
        def __init__(self, pid: int | None = None, timeout: float = 3) -> None:
            pass

        def __enter__(self) -> "Link":
            return self

        def __exit__(self, *exc: object) -> None:
            pass
    monkeypatch.setattr(games_part.scan, "scan_and_save", scan_and_save)
    monkeypatch.setattr(games_part, "AgentLink", Link)
    monkeypatch.setattr(games_part, "carry_on", stand_in(games_part.carry_on, lambda exc, where="": None))   # tests make it fatal
    w = Win(games=[(1, "Ali", "")])
    w.clock.now = 10 * scan.RESCAN_AFTER                            # long since the character was last scanned
    w.selected_profile = lambda: "Ali"                              # pyright: ignore[reportAttributeAccessIssue]
    w.selected_pid = lambda: 1                                      # pyright: ignore[reportAttributeAccessIssue]
    return w, scans


class _Busy:
    def __enter__(self) -> "_Busy":
        return self

    def __exit__(self, *exc: object) -> None:
        pass


def test_scan_now_says_scanned_when_the_scan_worked(monkeypatch: pytest.MonkeyPatch) -> None:
    w, scans = scanning(monkeypatch, None)
    monkeypatch.setattr(games_part.wx, "BusyCursor", _Busy)
    w.scan_now()
    assert scans == ["Ali"] and w.said == ["Ali scanned."]


def test_scan_now_says_when_the_scan_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.link import AgentError
    w, scans = scanning(monkeypatch, AgentError("the game doesn't answer"))
    monkeypatch.setattr(games_part.wx, "BusyCursor", _Busy)
    w.scan_now()
    assert scans == ["Ali"]
    assert w.said == ["couldn't scan Ali: the game doesn't answer"]


def test_a_failed_scan_is_tried_again_in_a_minute_not_called_fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.link import AgentError
    w, scans = scanning(monkeypatch, AgentError("down"))
    monkeypatch.setattr(games_part.wx, "BusyCursor", _Busy)
    w.scan_now()
    w.clock.now += 61
    assert w.auto_scan("Ali") is not None and scans == ["Ali", "Ali"]     # a minute on, it is looked at again
    assert scan.RESCAN_AFTER > 61



# ================================================================ answers to the player's own keys
def own_lines(w: Any, run: Any = None) -> None:
    """The window's replies to what the player just did, as Pause and Stop give them."""
    from unclefarmer.gui.mainparts import logpane
    logpane.LogMixin.say(w, "Paused", run)
    logpane.LogMixin.say(w, "Stopping", run)
    logpane.LogMixin.say(w, "No game with the agent is running.")


@pytest.mark.parametrize("speak_setting", [True, False])
def test_the_answers_to_your_own_actions_are_spoken_whatever_the_events_box_says(
        spoken: list[Any], speak_setting: bool) -> None:
    run = FakeRun(1, character="Ali")
    w = Win(games=[(1, "Ali", "")], runs={1: run}, s={"speak": speak_setting})
    own_lines(w, run)
    assert spoken == ["Paused", "Stopping", "No game with the agent is running."]
    assert [text for text, _important in w.log_lines] == spoken        # and they stay in the log


def test_the_events_box_still_silences_the_bots_important_events(spoken: list[Any]) -> None:
    run = FakeRun(1, character="Ali")
    quiet = Win(games=[(1, "Ali", "")], runs={1: run}, s={"speak": False})
    quiet._append("12:00:01  stuck near 4,5", True, run)
    assert spoken == [] and quiet.log_lines == [("12:00:01  stuck near 4,5", True)]
    loud = Win(games=[(1, "Ali", "")], runs={1: run}, s={"speak": True})
    loud._append("12:00:01  stuck near 4,5", True, run)
    assert spoken == ["stuck near 4,5"]


def test_a_progress_line_of_the_window_follows_the_events_box_but_an_answer_does_not(spoken: list[Any]) -> None:
    from unclefarmer.gui.mainparts import logpane
    quiet = Win(s={"speak": False})
    logpane.LogMixin.say(cast(Any, quiet), "Character chain: logging Ali out for Bob", None, event=True)
    logpane.LogMixin.say(cast(Any, quiet), "Stopping")
    assert spoken == ["Stopping"]
    loud = Win(s={"speak": True})
    logpane.LogMixin.say(cast(Any, loud), "Character chain: logging Ali out for Bob", None, event=True)
    assert spoken == ["Stopping", "Character chain: logging Ali out for Bob"]


# ================================================================ mute and unmute say the character's name
class NamedMuteLink:
    """The agent of a game whose speech is on, as set_game_speech talks to it."""
    state = "on"

    def __init__(self, pid: int, timeout: float) -> None:
        self.pid = pid

    def __enter__(self) -> "NamedMuteLink":
        return self

    def __exit__(self, *exc: object) -> None:
        pass

    def send(self, line: str) -> str:
        if line == "speech":
            return NamedMuteLink.state
        NamedMuteLink.state = line.split()[1]
        return NamedMuteLink.state


@pytest.mark.parametrize("profile,said", [
    (settings.character_profile("Hero", 27, "S1"), "Hero - S1 muted."),
    (settings.character_profile("Hero", 27), "Hero - character 27 muted."),
    ("Hero", "Hero muted."),
    ("", "This game muted."),
])
def test_muting_a_game_says_the_name_the_games_list_shows_not_the_internal_key(
        monkeypatch: pytest.MonkeyPatch, speech_at_once: None, profile: str, said: str) -> None:
    monkeypatch.setattr(results_part, "AgentLink", NamedMuteLink)
    NamedMuteLink.state = "on"
    w = Win(games=[(7, profile, "Tulip City")])
    w.game_list.selection = 0
    w.set_game_speech(False)
    assert w.said == [said]
    assert "\x1f" not in w.said[0]


def test_unmuting_and_the_already_cases_say_the_name_too(monkeypatch: pytest.MonkeyPatch, speech_at_once: None) -> None:
    monkeypatch.setattr(results_part, "AgentLink", NamedMuteLink)
    hero = settings.character_profile("Hero", 27, "S1")
    NamedMuteLink.state = "off"
    w = Win(games=[(7, hero, "Tulip City")])
    w.game_list.selection = 0
    w.set_game_speech(True)
    w.set_game_speech(True)
    assert w.said == ["Hero - S1 unmuted.", "Hero - S1 was already talking."]
    w.set_game_speech(False)
    w.set_game_speech(False)
    assert w.said[2:] == ["Hero - S1 muted.", "Hero - S1 was already muted."]


def test_what_was_noted_about_a_closed_game_is_forgotten_when_the_list_is_remade(monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows gives a process id to the next program that asks: a new game with the id of a closed one
    was taken for it, and never silenced or set."""
    monkeypatch.setattr(games_part, "games", lambda: [(42, None, None)])
    monkeypatch.setattr(games_part, "agents", lambda: [(9000, 42, "live")])
    w: Any = Win(games=[(42, "", ""), (43, "", "")])
    w.silenced, w.always_muted, w.speech_owed = {42, 43}, {42, 43}, {43}
    w.voice_fixed, w.keys_allowed = {42: False, 43: False}, {43: False}

    w.refresh_games()

    assert w.silenced == {42} and w.always_muted == {42} and w.speech_owed == set()
    assert w.voice_fixed == {42: False} and w.keys_allowed == {}


def test_a_slow_game_that_is_still_alive_keeps_its_notes(monkeypatch: pytest.MonkeyPatch) -> None:
    nothing: list[tuple[int, str | None, str | None]] = []
    monkeypatch.setattr(games_part, "games", lambda: nothing)     # it didn't answer this time...
    monkeypatch.setattr(games_part, "agents", lambda: [(9000, 42, "live")])      # ...but its agent is there
    w: Any = Win(games=[(42, "", "")])
    w.silenced = {42}
    w.refresh_games()
    assert w.silenced == {42}
