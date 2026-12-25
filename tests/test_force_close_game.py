# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
# White-box tests: the window's force-close methods on a stand-in window (no wx window).
"""Closing a game by force: Delete in the Games list and the menu entry (they ask first) and Shift+Delete (by design a
deliberate chord that doesn't ask) - and all of them SAY it when the game is closed: "Game closed by force" and the
name, once, only when it worked, heard (the list is made again first, then what NVDA is reading is cut off), and the
bot's own "stopped: lost the connection to the game" is not said as well. What happens to the bot, the chain, the
arnebia transfer, the resume row and the schedule history is in test_force_close_game_ends.py; the menu entries
and the shortcut in test_force_close_menu.py."""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, cast

import pytest

wx = pytest.importorskip("wx")

from conftest import stand_in  # noqa: E402
from test_main_window import FakeRun, Win, game_key  # noqa: E402
from unclefarmer import applog, settings, speech  # noqa: E402
from unclefarmer.engine.runner import Run  # noqa: E402
from unclefarmer.gui import main  # noqa: E402
from unclefarmer.gui.mainparts import games as games_part, runs as runs_part  # noqa: E402

CLOSED = "Game closed by force: %s."


class Speaking(Win):
    """The stand-in window with the window's own say (the Log tab, the log file and NVDA) and its own stop, so
    that what NVDA is told can be followed from the key to the end."""

    def say(self, text: str, run: Any = None, event: bool = False) -> None:
        main.MainFrame.say(cast(Any, self), text, run, event)

    def stop(self, pid: int | None = None) -> None:
        self.stopped.append(pid)
        runs_part.RunsMixin.stop(cast(Any, self), pid)

    def refresh_games(self) -> None:
        self.refreshed += 1

    chain_state = None
    transfer_job = None
    refreshed = 0


class Ordered(Win):
    """The stand-in window noting, in one list, the steps _game_killed takes."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.order: list[str] = []

    def refresh_games(self) -> None:
        self.order.append("refresh")

    def say(self, text: str, run: Any = None, event: bool = False) -> None:
        self.order.append("say: " + text)
        super().say(text, run, event)

    def stop(self, pid: int | None = None) -> None:
        self.order.append("stop %s" % pid)
        super().stop(pid)


@pytest.fixture
def heard(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What NVDA is told, in order: each line, and "<cut off>" where what it is saying is cancelled."""
    out: list[str] = []

    def speak(text: str, interrupt: bool = False) -> bool:
        out.append(("<cut off> " if interrupt else "") + text)
        return True

    def cancel() -> bool:
        out.append("<cut off>")
        return True
    monkeypatch.setattr(speech, "speak", stand_in(speech.speak, speak))
    monkeypatch.setattr(speech, "cancel", stand_in(speech.cancel, cancel))
    return out


class Closer:
    """games_part.agentfix.close_then, kept: the close is asked for, and finished when the test says."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.asked: list[list[int]] = []
        self.finish: list[Callable[[list[int]], None]] = []
        monkeypatch.setattr(games_part.agentfix, "close_then", stand_in(games_part.agentfix.close_then, self.close_then))

    def close_then(self, pids: list[int], then: Callable[[list[int]], None], *, force: bool = False) -> None:
        assert force, "a forced close ends the program, it doesn't ask the game"
        self.asked.append(list(pids))
        self.finish.append(then)


@pytest.fixture
def closer(monkeypatch: pytest.MonkeyPatch) -> Closer:
    def no_box(*_args: object, **_kwargs: object) -> int:
        pytest.fail("no question was expected")
    monkeypatch.setattr(wx, "MessageBox", no_box)
    return Closer(monkeypatch)


# ================================================================ the key, the question, the targets
@pytest.mark.parametrize("games, chosen, said", [
    ([], 0, "No game with the agent is running."),
    ([(4, "First", "Town"), (9, "Second", "Town")], -1, "Select a game first."),
])
def test_no_game_selected_says_so_and_closes_nothing(
        closer: Closer, heard: list[str], games: list[tuple[int, str, str]], chosen: int, said: str) -> None:
    frame = Win(games)
    frame.game_list.selection = chosen
    frame.force_close_game()
    frame.force_close_game(ask=True)               # the menu entry: nothing to close, so no question about it either
    frame.on_game_key(game_key(wx.MOD_SHIFT))
    frame.on_game_key(game_key())                  # Delete (the closer fixture fails on any question)
    assert heard == [said] * 4 and closer.asked == [] and not frame.killing_games and not frame.said


@pytest.mark.parametrize("how", ["key", "menu"])
@pytest.mark.parametrize("answer", [wx.YES, wx.NO])
def test_delete_and_the_menu_entry_ask_first_and_only_yes_closes_and_says_so(
        monkeypatch: pytest.MonkeyPatch, closer: Closer, heard: list[str], answer: int, how: str) -> None:
    frame = Win([(4, "First", "Town"), (9, "Second", "Town")])
    frame.game_list.selection = 1
    frame.refresh_games = lambda: None
    asked: list[tuple[str, int]] = []

    def confirm(message: str, title: str, style: int, parent: object) -> int:
        asked.append((message, style))
        return answer
    monkeypatch.setattr(wx, "MessageBox", confirm)
    if how == "key":
        frame.on_game_key(game_key())
    else:
        frame.force_close_game(ask=True)             # what the menu entries (and a key given to the action) call
    assert len(asked) == 1 and "Second" in asked[0][0] and asked[0][1] & wx.NO_DEFAULT
    assert asked[0][0].startswith("Are you sure you want to close this game by force?")     # (the entry's own words)
    assert closer.asked == ([[9]] if answer == wx.YES else [])
    assert frame.said == [] and heard == []                        # nothing is said before it is done
    if answer == wx.YES:
        closer.finish[0]([])
        assert frame.said == [CLOSED % "Second"] and not frame.killing_games
    else:
        assert not frame.killing_games and frame.said == []        # No: nothing closed, nothing said


def test_shift_delete_closes_without_asking_and_says_so(closer: Closer, monkeypatch: pytest.MonkeyPatch) -> None:
    frame = Win([(4, "First", "Town"), (9, "Second", "Town")])
    frame.game_list.selection = 1
    monkeypatch.setattr(frame, "refresh_games", lambda: None)
    frame.on_game_key(game_key(wx.MOD_SHIFT))        # (the closer fixture fails on any question)
    assert closer.asked == [[9]] and frame.killing_games == {9}
    closer.finish[0]([])
    assert frame.said == [CLOSED % "Second"] and frame.stopped == [9] and not frame.killing_games


def test_a_run_that_started_while_the_question_was_open_is_the_one_marked(
        monkeypatch: pytest.MonkeyPatch, closer: Closer) -> None:
    """The run is looked up after the answer, not before the question: the box can stay open a long time."""
    frame = Win([(9, "Second", "Town")])
    late = FakeRun(9, "wolves", "Bob")

    def confirm(*_args: object) -> int:
        frame.runs = {9: late}                       # a bot began (or another began) while the player was deciding
        return wx.YES
    monkeypatch.setattr(wx, "MessageBox", confirm)
    frame.force_close_game(ask=True)
    assert closer.asked == [[9]] and late.closed_by_force


def test_a_game_already_being_closed_is_not_asked_about_again(
        monkeypatch: pytest.MonkeyPatch, closer: Closer) -> None:
    """The entry and Delete ask, but not for a game that is already being closed (the closer fixture fails on any
    question)."""
    frame = Win([(9, "Second", "Town")])
    monkeypatch.setattr(frame, "refresh_games", lambda: None)
    frame.force_close_game()                         # a first, asked nothing: it is on its way
    frame.force_close_game(ask=True)
    frame.on_game_key(game_key())
    assert closer.asked == [[9]]


def test_a_game_gone_while_the_question_is_open_is_left_alone(
        monkeypatch: pytest.MonkeyPatch, closer: Closer, heard: list[str]) -> None:
    frame = Win([(4, "First", "Town"), (9, "Second", "Town")])
    frame.game_list.selection = 1

    def confirm(*_args: object) -> int:
        frame.games = [(4, "First", "Town")]        # the list was made again while the box was open
        return wx.YES
    monkeypatch.setattr(wx, "MessageBox", confirm)
    frame.on_game_key(game_key())
    assert closer.asked == [] and not frame.killing_games and frame.said == [] and heard == []


def test_the_window_closed_while_the_question_is_open_closes_nothing(
        monkeypatch: pytest.MonkeyPatch, closer: Closer) -> None:
    frame = Win([(4, "First", "Town")])

    def confirm(*_args: object) -> int:
        frame.destroyed = True
        return wx.YES
    monkeypatch.setattr(wx, "MessageBox", confirm)
    frame.force_close_game(ask=True)
    assert closer.asked == [] and not frame.killing_games


def test_a_game_without_a_character_is_named_by_its_process(closer: Closer) -> None:
    frame = Win([(12, "", "")])
    frame.force_close_game()
    closer.finish[0]([])
    assert frame.said == [CLOSED % "Not logged in (process 12)"]


def test_the_name_is_the_characters_with_its_server(closer: Closer) -> None:
    profile = settings.character_profile("Hero", 27, "S1")
    frame = Win([(5, profile, "Town")])
    frame.force_close_game()
    closer.finish[0]([])
    assert frame.said == [CLOSED % "Hero - S1"]


def test_only_the_selected_game_is_closed_the_other_keeps_its_bot(closer: Closer) -> None:
    keeps, ends = FakeRun(4, "wolves", "Ali"), FakeRun(9, "monkeys", "Bob")
    frame = Win([(4, "Ali", "Town"), (9, "Bob", "Town")], runs={4: keeps, 9: ends})
    frame.game_list.selection = 1
    frame.refresh_games = lambda: None
    frame.force_close_game()
    assert closer.asked == [[9]] and ends.closed_by_force and not getattr(keeps, "closed_by_force", False)
    closer.finish[0]([])
    assert frame.stopped == [9] and frame.said == [CLOSED % "Bob"]
    assert frame.runs == {4: keeps, 9: ends} and keeps.stops == 0


# ================================================================ a key held down, a second press
def test_a_key_held_down_closes_one_game_only(closer: Closer) -> None:
    frame = Win([(4, "First", "Town"), (9, "Second", "Town")])
    frame.game_list.selection = 1
    frame.refresh_games = lambda: None
    skipped: list[bool] = []

    def pressed(repeat: bool) -> None:
        event = game_key(wx.MOD_SHIFT, repeat=repeat)
        event.Skip = lambda: skipped.append(True)
        frame.on_game_key(event)
    pressed(False)
    for _ in range(4):
        pressed(True)                                # the key repeating: swallowed, not even passed on
    pressed(False)                                   # a second real press, before the worker is done: ignored
    assert closer.asked == [[9]] and skipped == [] and frame.killing_games == {9}
    closer.finish[0]([])
    assert frame.said == [CLOSED % "Second"]         # said once, not once for each press


def test_a_press_on_the_game_just_closed_while_its_bot_ends_does_nothing(closer: Closer) -> None:
    """The closed game's row stays in the list until its bot has ended: a press on it must not ask a second close
    (which could only report "couldn't close ... by force. It may have already closed" in a box)."""
    run = FakeRun(9, "monkeys", "Bob")
    frame = Win([(4, "First", "Town"), (9, "Second", "Town")], runs={9: run})
    frame.game_list.selection = 1
    frame.refresh_games = lambda: None
    frame.force_close_game()
    closer.finish[0]([])
    assert frame.said == [CLOSED % "Second"] and not frame.killing_games and run.closed_by_force
    frame.force_close_game()
    frame.on_game_key(game_key(wx.MOD_SHIFT))
    assert closer.asked == [[9]] and frame.said == [CLOSED % "Second"]


def test_a_new_press_after_the_close_is_for_the_game_then_selected(closer: Closer) -> None:
    """Pressing again once the first game is closed and the list has moved on closes THAT game - the player has
    heard which one went (its name is said) - and says it, once for each."""
    frame = Win([(4, "First", "Town"), (9, "Second", "Town")])
    frame.game_list.selection = 1

    def made_again() -> None:                        # the list without the closed game; the selection on row 0
        frame.games = [g for g in frame.games if g[0] != 9]
        frame.game_list.selection = 0
    frame.refresh_games = made_again
    frame.force_close_game()
    closer.finish[0]([])
    frame.force_close_game()
    closer.finish[1]([])
    assert closer.asked == [[9], [4]]
    assert frame.said == [CLOSED % "Second", CLOSED % "First"]


# ================================================================ only when it really worked
def test_a_failed_close_says_nothing_of_the_kind_and_the_bot_speaks_for_itself_again(
        monkeypatch: pytest.MonkeyPatch, closer: Closer, heard: list[str]) -> None:
    run = FakeRun(4, "wolves", "Ali")
    frame = Win([(4, "Ali", "Town")], runs={4: run})
    shown: list[str] = []
    monkeypatch.setattr(games_part, "error", lambda _parent, message: shown.append(message))
    refreshed: list[bool] = []
    monkeypatch.setattr(frame, "refresh_games", lambda: refreshed.append(True))
    frame.force_close_game()
    assert run.closed_by_force and frame.killing_games == {4}
    closer.finish[0]([4])                            # the game couldn't be closed (it was gone, or refused)
    assert not run.closed_by_force and not frame.killing_games
    assert len(shown) == 1 and "Couldn't close Ali by force." in shown[0] and refreshed == [True]
    assert frame.said == [] and heard == [] and frame.stopped == [] and run.stops == 0


def test_a_worker_that_could_not_start_says_nothing_of_the_kind_either(
        monkeypatch: pytest.MonkeyPatch, allow_ignored_failures: None) -> None:
    run = FakeRun(4, "wolves", "Ali")
    frame = Win([(4, "Ali", "Town")], runs={4: run})
    shown: list[str] = []

    def no_worker(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("can't start new thread")
    monkeypatch.setattr(games_part.agentfix, "close_then", stand_in(games_part.agentfix.close_then, no_worker))
    monkeypatch.setattr(games_part, "error", lambda _parent, message: shown.append(message))
    monkeypatch.setattr(frame, "refresh_games", lambda: None)
    monkeypatch.setattr(wx, "MessageBox", lambda *_a: pytest.fail("no question was expected"))
    frame.force_close_game()
    assert len(shown) == 1 and "Couldn't close Ali by force." in shown[0]
    assert frame.said == [] and not run.closed_by_force and not frame.killing_games and frame.stopped == []


def test_a_window_closed_meanwhile_is_not_touched(closer: Closer, heard: list[str]) -> None:
    run = FakeRun(4, "wolves", "Ali")
    frame = Win([(4, "Ali", "Town")], runs={4: run})
    frame.force_close_game()
    frame.destroyed = True
    closer.finish[0]([])
    assert frame.said == [] and heard == [] and frame.stopped == [] and not frame.killing_games


def test_the_close_marks_the_run_before_its_program_is_ended(closer: Closer) -> None:
    """The run notices its game gone within a moment, long before the close is reported: it must already know."""
    run = FakeRun(4, "wolves", "Ali")
    frame = Win([(4, "Ali", "Town")], runs={4: run})
    frame.force_close_game()
    assert run.closed_by_force and closer.asked == [[4]]


# ================================================================ what is said, and in which order
def test_the_list_is_made_again_first_then_the_line_cuts_off_the_reading_then_the_bot_is_stopped(
        monkeypatch: pytest.MonkeyPatch, closer: Closer) -> None:
    """The new row takes the focus when the list is made again, and NVDA reads it: the line is said after that, with
    what NVDA was saying cut off, as the keys that move the selection do. Stopping follows it, not the other way."""
    frame = Ordered([(4, "First", "Town"), (9, "Second", "Town")])
    frame.game_list.selection = 1
    monkeypatch.setattr(speech, "cancel", stand_in(speech.cancel, lambda: frame.order.append("cut off") or True))
    frame.force_close_game()
    closer.finish[0]([])
    assert frame.order == ["refresh", "cut off", "say: " + CLOSED % "Second", "stop 9"]


def test_the_character_s_own_log_tells_why_it_ended(
        monkeypatch: pytest.MonkeyPatch, closer: Closer) -> None:
    run = FakeRun(4, "wolves", "Ali")
    run.log_path = "ali.log"
    frame = Win([(4, "Ali", "Town")], runs={4: run})
    written: list[tuple[str, str, str]] = []
    monkeypatch.setattr(applog, "character", stand_in(
        applog.character, lambda path, text, level="INFO", who="": written.append((path, text, who)) or None))
    monkeypatch.setattr(frame, "refresh_games", lambda: None)
    frame.force_close_game()
    closer.finish[0]([])
    assert written == [("ali.log", CLOSED % "Ali", "Ali")]


def test_a_game_with_no_bot_is_only_announced(closer: Closer) -> None:
    frame = Win([(4, "Ali", "Town")])
    frame.refresh_games = lambda: None
    frame.force_close_game()
    closer.finish[0]([])
    assert frame.said == [CLOSED % "Ali"] and frame.stopped == [4]      # (stop finds nothing to stop)


def test_a_game_logged_out_for_a_while_with_no_bot_is_closed_like_any_other(closer: Closer) -> None:
    """A private message's wait has no run: the game is closed and said, nothing else to stop."""
    waiting = SimpleNamespace(idle_bot_ref=object())
    frame = Win([(4, "Ali", "Town")])
    frame.messengers = {4: waiting}
    frame.refresh_games = lambda: None
    frame.force_close_game()
    closer.finish[0]([])
    assert frame.said == [CLOSED % "Ali"] and not frame.killing_games


@pytest.mark.parametrize("line_first", [True, False])
def test_nvda_hears_the_announcement_then_stopping_and_never_the_bots_own_stopped_line(
        closer: Closer, heard: list[str], line_first: bool) -> None:
    """Through the real Log tab code (_append) and the speech module: the run that loses its game says "stopped: lost
    the connection to the game" at its end - before or after the close is reported, in either order - and the
    player, who just closed the game, hears only the announcement and "Stopping"."""
    frame = Speaking([(9, "Ali", "Town")])
    run = Run("farm\n", "Night", 9, lambda line, speak, who: frame._append(line, speak, who), lambda *_a: None)
    run.character = "Ali"
    frame.runs = {9: cast(Any, run)}
    frame.force_close_game()
    assert run.closed_by_force

    def the_run_ends() -> None:
        run._wrap_up({}, "lost the connection to the game", [])      # (what its thread does when the game is gone)

    def the_close_is_reported() -> None:
        closer.finish[0]([])
    for step in ([the_run_ends, the_close_is_reported] if line_first else [the_close_is_reported, the_run_ends]):
        step()
    assert heard == ["<cut off>", CLOSED % "Ali", "Stopping"]
    log = [line for line, _important in frame.log_lines]
    assert any(line.endswith("stopped: lost the connection to the game") for line in log)     # (it is written down)
    assert any(line.endswith(CLOSED % "Ali") for line in log)


# ================================================================ the run's own line
def stopped_run(forced: bool) -> tuple[list[tuple[str, bool]], list[str]]:
    """A run that lost its game, at its end: (what it logged with whether it speaks it, what it told the player)."""
    logged: list[tuple[str, bool]] = []
    told: list[str] = []
    run = Run("farm\n", "Night", 9, lambda line, speak, who: logged.append((line.split("  ", 1)[1], speak)),
              lambda *_a: None)
    run.closed_by_force = forced
    run.tell = told.append                     # a run asked for by private message
    run._wrap_up({}, "lost the connection to the game", [])
    return logged, told


def test_a_run_that_lost_its_game_says_so_aloud_unless_the_player_closed_the_game() -> None:
    assert stopped_run(False)[0] == [("stopped: lost the connection to the game", True)]
    assert stopped_run(True)[0] == [("stopped: lost the connection to the game", False)]     # written, not spoken


def test_the_player_who_sent_the_run_by_private_message_is_still_told_it_stopped() -> None:
    assert stopped_run(True)[1] == ["Stopped: lost the connection to the game"]
    assert stopped_run(False)[1] == ["Stopped: lost the connection to the game"]


def voiced(forced: bool, what: Callable[[Run], None]) -> list[tuple[str, bool]]:
    """What a run logs (text, spoken or not) while `what` happens to it."""
    logged: list[tuple[str, bool]] = []
    run = Run("farm\n", "Night", 9, lambda line, speak, who: logged.append((line.split("  ", 1)[1], speak)),
              lambda *_a: None)
    run.closed_by_force = forced
    what(run)
    return logged


@pytest.mark.parametrize("forced", [False, True])
def test_the_other_lines_a_run_says_when_its_game_goes_follow_the_same_rule(
        monkeypatch: pytest.MonkeyPatch, forced: bool) -> None:
    """The game goes while the run is guarding, in its After farming list, or asking if the server is dead: the line
    about the game is spoken unless the player closed the game by force, in which case it is written down only."""
    from unclefarmer.engine import deadserver
    from unclefarmer.engine.botparts.base import GameLost, WrongCharacter
    from unclefarmer.link import AgentError
    speak = not forced
    assert voiced(forced, lambda r: r._lost_while_guarding(GameLost("the game can't be read", connection=True))) == [
        ("the game can't be read", speak)]
    assert voiced(forced, lambda r: r._lost_in_after(AgentError("boom"))) == [
        ("lost the connection to the game", speak)]
    assert voiced(forced, lambda r: r._lost_in_after(AgentError("no_game"))) == [
        ("the game isn't running with the agent", speak)]

    def dead(b: Any) -> bool:
        raise GameLost("the server answers nothing", connection=True)
    monkeypatch.setattr(deadserver, "settle", stand_in(deadserver.settle, dead))

    def asks_if_dead(r: Run) -> None:
        r._server_was_dead(cast(Any, SimpleNamespace()), cast(Any, RuntimeError("x")))
    assert voiced(forced, asks_if_dead) == [("the server answers nothing", speak)]
    # what is not about the game going stays spoken: another character came into it
    assert voiced(forced, lambda r: r._lost_while_guarding(WrongCharacter("Bob is in this game"))) == [
        ("Bob is in this game", True)]
    assert voiced(forced, lambda r: r._lost_in_after(WrongCharacter("Bob is in this game"))) == [
        ("Bob is in this game", True)]


@pytest.mark.parametrize("forced", [False, True])
def test_the_end_line_is_silent_for_a_reason_already_said_and_for_a_game_closed_by_force(forced: bool) -> None:
    """Two reasons not to say "stopped: ..." again are independent: the bot said its reason aloud when it decided
    (told_why: only that very sentence), or the player closed the game by force (any reason: the window says it)."""
    logged: list[tuple[str, bool]] = []
    run = Run("farm\n", "Night", 9, lambda line, speak, who: logged.append((line.split("  ", 1)[1], speak)),
              lambda *_a: None)
    run.closed_by_force = forced
    run.told_why = "stuck for good"
    run._wrap_up({}, "stuck for good", [])             # the sentence the bot said itself
    run._wrap_up({}, "an After step failed", [])       # some other reason
    assert logged == [("stopped: stuck for good", False), ("stopped: an After step failed", not forced)]


def test_a_new_run_has_not_been_closed_by_force() -> None:
    assert Run("farm\n", "Night", 9, lambda *_a: None, lambda *_a: None).closed_by_force is False


# ================================================================ what the window knows
def test_a_game_is_closing_while_its_close_runs_and_while_its_bot_ends() -> None:
    run = FakeRun(4, "wolves", "Ali")
    frame = SimpleNamespace(runs={4: run}, killing_games=set[int]())
    assert not games_part.closing_game(frame, 4) and not games_part.closing_game(frame, None)
    frame.killing_games.add(4)
    assert games_part.closing_game(frame, 4) and not games_part.closing_game(frame, 9)
    frame.killing_games.clear()
    run.closed_by_force = True
    assert games_part.closing_game(frame, 4) and not games_part.closing_game(frame, 9)
    assert not games_part.closing_game(SimpleNamespace(), 4)              # (a stand-in window with neither)


# ================================================================ speech.cancel
class FakeDll:
    def __init__(self, running: int = 0, fail: bool = False) -> None:
        self.running, self.fail, self.cancels = running, fail, 0

    def nvdaController_testIfRunning(self) -> int:
        if self.fail:
            raise OSError("gone")
        return self.running

    def nvdaController_cancelSpeech(self) -> int:
        self.cancels += 1
        return 0


@pytest.mark.parametrize("dll, told, cancels", [
    (None, False, 0), (FakeDll(running=1), False, 0), (FakeDll(), True, 1), (FakeDll(fail=True), False, 0)])
def test_cancel_tells_nvda_only_when_it_is_there(
        monkeypatch: pytest.MonkeyPatch, dll: FakeDll | None, told: bool, cancels: int) -> None:
    monkeypatch.setattr(speech, "_tried", True)
    monkeypatch.setattr(speech, "_dll", dll)
    assert speech.cancel() is told
    assert (dll.cancels if dll is not None else 0) == cancels
