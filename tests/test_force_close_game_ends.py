# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
# White-box tests: the window's force-close methods with the real chain, transfer and lost-game methods, on stand-in frames.
"""What closing a game by force does to what that game carried, in both orders in which the news can come (the
bot sees its game gone before the close is reported, or after): the character chain ends and says so, the arnebia
transfer ends and says so, the bot's place isn't kept and the game isn't opened again, a scheduled run is written
down as stopped, not as an error. The key, the question and what is said are in test_force_close_game.py."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

wx = pytest.importorskip("wx")

from conftest import stand_in  # noqa: E402
from test_chain_window import A, ROWS, Frame as ChainFrame, ended as chain_ended, go as chain_go  # noqa: E402
from test_lost_game_restart import HERO, Window, can_log_in as can_log_in, lost_run, revive  # noqa: E402, F401  # pyright: ignore[reportUnusedImport]  (a fixture)
from test_transfer_window import MAIN, PAIR, PAYER, Frame as TransferFrame, ended as transfer_ended, go as transfer_go  # noqa: E402
from unclefarmer import daily, paths, schedule, settings  # noqa: E402
from unclefarmer.engine import chain as chain_engine, resume, transfer  # noqa: E402
from unclefarmer.engine.runner import Run  # noqa: E402
from unclefarmer.gui.mainparts import chain as chain_part, games as games_part, runs as runs_part, scheduling  # noqa: E402
from unclefarmer.gui.mainparts import transfer as transfer_part  # noqa: E402

CLOSED = "Game closed by force: %s."


class Closer:
    """games_part.agentfix.close_then, kept: the close is asked for, and finished when the test says."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.finish: list[Callable[[list[int]], None]] = []
        monkeypatch.setattr(games_part.agentfix, "close_then", stand_in(games_part.agentfix.close_then, self.close_then))

    def close_then(self, pids: list[int], then: Callable[[list[int]], None], *, force: bool = False) -> None:
        assert force
        self.finish.append(then)

    def done(self) -> None:
        self.finish[-1]([])


@pytest.fixture
def closer(monkeypatch: pytest.MonkeyPatch) -> Closer:
    monkeypatch.setattr(wx, "MessageBox", stand_in(wx.MessageBox, lambda *_a, **_k: pytest.fail("no question")))
    return Closer(monkeypatch)


class ForceClosing:
    """What the force-close methods of the window need beyond what a chain's or a transfer's stand-in has."""

    def __init__(self) -> None:
        self.killing_games = set[int]()
        self.snap: Any = None

    def selected_index(self) -> int | None:
        return 0 if self.games else None

    stop = runs_part.RunsMixin.stop
    force_close_game = games_part.GamesMixin.force_close_game
    _game_killed = games_part.GamesMixin._game_killed


class ChainGame(ForceClosing, ChainFrame):
    def __init__(self, showing: str | None) -> None:
        ChainFrame.__init__(self, showing)
        ForceClosing.__init__(self)


class TransferGame(ForceClosing, TransferFrame):
    def __init__(self, showing: str | None) -> None:
        TransferFrame.__init__(self, showing)
        ForceClosing.__init__(self)


@pytest.fixture
def chain_world(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[Any]:
    """test_chain_window's world: its files in a folder of the test, and what the chain puts off kept in a list."""
    monkeypatch.setattr(paths, "PROFILES", str(tmp_path))
    monkeypatch.setattr(chain_engine, "CHAIN_FILE", str(tmp_path / "chain.json"))
    put_off: list[Any] = []
    monkeypatch.setattr(chain_part.wx, "CallLater", lambda ms, fn, *a: put_off.append(fn))
    monkeypatch.setattr(chain_part.wx, "CallAfter", lambda fn, *a: put_off.append(fn))
    monkeypatch.setattr(chain_part.wx, "Timer", lambda owner: type("T", (), {"Start": lambda s, ms: None,
                                                                              "Stop": lambda s: None})())
    monkeypatch.setattr(daily, "plan", lambda app: (None, None))
    monkeypatch.setattr(settings, "is_profile_of", lambda game, key: game == key)
    monkeypatch.setattr(settings, "same_character", lambda a, b: a == b)
    monkeypatch.setattr(settings, "profile_display", lambda key: key.split("\x1f")[0])
    return put_off


@pytest.fixture
def transfer_world(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    put_off: list[Any] = []
    monkeypatch.setattr(transfer_part.wx, "CallLater", lambda ms, fn, *a: put_off.append(fn))
    monkeypatch.setattr(transfer_part.wx, "CallAfter", lambda fn, *a: put_off.append(fn))
    monkeypatch.setattr(transfer_part.wx, "Timer", lambda owner: type("T", (), {"Start": lambda s, ms: None,
                                                                                 "Stop": lambda s: None})())
    monkeypatch.setattr(settings, "is_profile_of", lambda game, key: game == key)
    monkeypatch.setattr(settings, "profile_display", lambda key: key.split("\x1f")[0])
    transfer.save_settings({**transfer.DEFAULTS, "payer": PAYER, "receiver": MAIN})
    return put_off


# ================================================================ the character chain
def chain_on_a_game(chain_world: list[Any]) -> ChainGame:
    chain_engine.save(ROWS, "stay")
    f = ChainGame(A)
    f.start_chain()
    chain_go(chain_world)
    return f


def game_is_gone(f: Any) -> None:
    """Its program ended: the window's list has no such game any more, and asking it gets no answer."""
    f.games = []
    f.in_game = (False, None)


@pytest.mark.parametrize("close_first", [True, False])
def test_a_chain_ends_when_its_game_is_closed_by_force_in_either_order(
        chain_world: list[Any], closer: Closer, close_first: bool) -> None:
    f = chain_on_a_game(chain_world)
    assert f.chain_state is not None and 7 in f.runs
    f.force_close_game()
    game_is_gone(f)
    if close_first:
        closer.done()                                           # the close is reported: Stop for the bot...
        chain_ended(f, chain_world, game_lost=True, failed=True)      # ...whose end then finds the chain stopped
        assert "The character chain stopped." in f.said
    else:
        run = f.runs.pop(7)                                           # the bot saw its game gone first
        run.game_lost = run.failed = True
        f.chain_run_ended(run)
        assert f.chain_state is not None                              # (the chain waits to see if its game is back)
        closer.done()                                                 # the close is reported: no bot, the chain itself
        assert "The character chain stopped." in f.said
        chain_go(chain_world)
    assert f.chain_state is None                                # the chain is over: nothing starts in a dead game
    assert chain_engine.done_today() == {} and f.logged_out == [] and len(f.started) == 1
    assert CLOSED % "Hero" in f.said and not f.killing_games


def test_a_chain_whose_dead_game_is_missed_ends_with_its_own_words_and_the_close_adds_nothing(
        chain_world: list[Any], closer: Closer) -> None:
    """When the chain has already given the game up (it was not there three times), the close only says it."""
    f = chain_on_a_game(chain_world)
    f.force_close_game()
    game_is_gone(f)
    chain_ended(f, chain_world, game_lost=True, failed=True)       # (its steps run: the game isn't there)
    assert f.chain_state is None and any("isn't running any more" in s for s in f.said)
    before = list(f.said)
    closer.done()
    assert f.said == before + [CLOSED % "Hero"] and f.chain_state is None


# ================================================================ the arnebia transfer
@pytest.mark.parametrize("close_first", [True, False])
def test_a_transfer_half_ends_the_transfer_when_its_game_is_closed_by_force_in_either_order(
        transfer_world: list[Any], closer: Closer, close_first: bool) -> None:
    f = TransferGame(PAYER)
    f.start_transfer()
    transfer_go(transfer_world)
    assert f.halves == [("give", PAYER)] and 7 in f.runs
    f.force_close_game()
    game_is_gone(f)
    if close_first:
        closer.done()
        transfer_ended(f, transfer_world, game_lost=True, failed=True, ended_by_itself=False)
        assert f.said[-1] == "The arnebia transfer stopped. Start carries on where it was."     # Stop's words
    else:
        transfer_ended(f, transfer_world, game_lost=True, failed=True, ended_by_itself=False)
        assert "the game was lost" in f.said[-1]
        closer.done()
    assert f.transfer_job is None and CLOSED % "Hero" in f.said and not f.killing_games
    assert transfer.load_state(PAIR) is not None


def test_a_transfer_between_its_two_halves_ends_with_its_game(transfer_world: list[Any], closer: Closer) -> None:
    f = TransferGame(PAYER)
    f.start_transfer()
    transfer_go(transfer_world)
    transfer_ended(f, transfer_world, transfer.State(stored=[717150], spent=60000))      # the payer's half is over
    assert f.logged_out == [PAYER] and 7 not in f.runs and f.transfer_job is not None
    f.force_close_game()                          # the game is at the login screen now, the job waiting for it
    game_is_gone(f)
    closer.done()
    assert f.transfer_job is None
    assert f.said[-2:] == [CLOSED % "Not logged in (process 7)", "The arnebia transfer stopped."]


# ================================================================ the bot's place, and the game not opened again
class LostGame(Window):
    """test_lost_game_restart's window, with the force-close methods the real window has."""

    def __init__(self, run: Run) -> None:
        super().__init__(destroyed=False, killing_games=set(), s={"restart_lost_games": True},
                         items=[("plan", "Night")])
        self.runs: dict[int, Any] = {run.pid: run}
        self.games: list[Any] = [(run.pid, HERO, "Night map")]
        self.snap: Any = None
        self.refresh_games = lambda: None            # (the list is made again: nothing to see here)
        self.selected_index = lambda: 0
        self.stopped = 0

    def stop(self, pid: int | None = None) -> None:
        self.stopped += 1
        runs_part.RunsMixin.stop(cast(Any, self), pid)

    _game_killed = games_part.GamesMixin._game_killed


@pytest.mark.parametrize("close_first", [True, False])
def test_a_bot_whose_game_is_closed_by_force_keeps_no_place_and_is_not_opened_again(
        can_log_in: None, closer: Closer, close_first: bool) -> None:
    resume.save(HERO, {"item": "plan:Night", "text": "x", "path": [{"i": 4}]})
    run = lost_run()                                  # the game it lost: its program ended
    frame = LostGame(run)
    games_part.GamesMixin.force_close_game(cast(Any, frame))
    assert run.closed_by_force and frame.killing_games == {7}
    if close_first:
        closer.done()                                  # the bot is told to stop...
        assert run.stop_event.is_set()
        revive(frame, run)                             # ...and its end finds that
    else:
        revive(frame, run)                             # the bot's end reached the window first
        closer.done()
    assert frame.reopened == [] and frame.said[-2:] == [CLOSED % "Hero - S1", "Stopping"]
    assert resume.get(HERO) is None and resume.restarts_today(HERO) == 0


def test_a_failed_close_leaves_the_bot_and_its_place_alone(
        can_log_in: None, closer: Closer, monkeypatch: pytest.MonkeyPatch) -> None:
    resume.save(HERO, {"item": "plan:Night", "text": "x"})
    run = lost_run(game_lost=False)
    frame = LostGame(run)
    games_part.GamesMixin.force_close_game(cast(Any, frame))
    shown: list[str] = []
    monkeypatch.setattr(games_part, "error", lambda _parent, message: shown.append(message))
    closer.finish[-1]([7])
    assert run.closed_by_force is False and not frame.killing_games and frame.stopped == 0
    assert not run.stop_event.is_set() and resume.get(HERO) is not None and "Couldn't close " in shown[0]


# ================================================================ the schedule's history
def scheduled(forced: bool, failed: bool = True) -> list[tuple[Any, ...]]:
    """What the schedule's history is told when a scheduled run ends (its game lost, as a closed one is)."""
    told: list[tuple[Any, ...]] = []
    frame = SimpleNamespace(
        scheduler=SimpleNamespace(ended=lambda *args: told.append(args)), now=lambda: None, say=lambda *a, **k: None)
    run = Run("farm\n", "Night", 7, lambda *_a: None, lambda *_a: None)
    run.schedule = ("s1", "2026-12-22 10:00")
    run.failed, run.game_lost, run.closed_by_force = failed, True, forced
    scheduling.SchedulingMixin.schedule_ended(cast(Any, frame), run, "lost the connection to the game")
    return told


def test_a_scheduled_run_whose_game_the_player_closed_is_written_down_as_stopped() -> None:
    assert scheduled(True)[0][2] == "stopped"
    assert scheduled(True)[0][3] == "lost the connection to the game"          # (the reason is kept)


def test_a_scheduled_run_that_lost_its_game_by_itself_is_still_an_error() -> None:
    assert scheduled(False)[0][2] == schedule.FAILED
