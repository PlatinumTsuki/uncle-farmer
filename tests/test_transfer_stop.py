# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
"""The arnebia transfer on the main window: the log-out between two halves ends when the transfer is
stopped, and the message about a half that never started names its character."""

from __future__ import annotations

import threading
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from test_transfer_window import MAIN, PAIR, PAYER, Frame, go  # noqa: E402
from unclefarmer import settings  # noqa: E402
from unclefarmer.engine import logout, transfer  # noqa: E402
from unclefarmer.engine import bot as bot_module  # noqa: E402
from unclefarmer.gui.mainparts import transfer as part  # noqa: E402


@pytest.fixture(autouse=True)
def later(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """The window's put-off calls, kept in a list the test runs by hand (as test_transfer_window does)."""
    put_off: list[Any] = []
    monkeypatch.setattr(part.wx, "CallLater", lambda ms, fn, *a: put_off.append(fn))
    monkeypatch.setattr(part.wx, "CallAfter", lambda fn, *a: put_off.append(fn))
    monkeypatch.setattr(part.wx, "Timer", lambda owner: type("T", (), {"Start": lambda s, ms: None,
                                                                         "Stop": lambda s: None})())
    monkeypatch.setattr(settings, "is_profile_of", lambda game, key: game == key)
    monkeypatch.setattr(settings, "profile_display", lambda key: key.split("\x1f")[0])
    transfer.save_settings({**transfer.DEFAULTS, "payer": PAYER, "receiver": MAIN})
    return put_off


class SeenBot:
    """A stand-in bot that keeps the stop event it was given."""
    made: list[SeenBot] = []

    def __init__(self, link: Any, profile: Any, log: Any, stop_event: threading.Event, clock: Any = None) -> None:
        self.stop_event = stop_event
        self.profile_key = ""
        SeenBot.made.append(self)


class Link:
    def __init__(self, pid: int, timeout: float = 5) -> None:
        pass

    def __enter__(self) -> Link:
        return self

    def __exit__(self, *a: object) -> None:
        pass

    def send(self, line: str) -> str:
        return "armed"


class Inline:
    """threading.Thread that runs its work when started, so the test sees what it did."""

    def __init__(self, target: Any, name: str = "", daemon: bool = False) -> None:
        self.target = target

    def start(self) -> None:
        self.target()


def test_stopping_the_transfer_ends_the_log_out_going_on(later: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    SeenBot.made = []
    monkeypatch.setattr(bot_module, "Bot", SeenBot)
    monkeypatch.setattr(part, "AgentLink", Link)
    monkeypatch.setattr(part.threading, "Thread", Inline)
    monkeypatch.setattr(settings, "load_profile", lambda key: {})
    stopped_during: list[bool] = []

    def log_out(bot: SeenBot) -> str | None:
        f.cancel_transfer()                       # the player presses Stop while the character is leaving
        stopped_during.append(bot.stop_event.is_set())
        return None
    monkeypatch.setattr(logout, "log_out", log_out)
    f = Frame(MAIN)                               # the other character is in the game: it is logged out first
    f.transfer_log_out = part.TransferMixin.transfer_log_out.__get__(f)
    f.transfer_log = lambda line, speak=False: None
    f.start_transfer()
    later.pop(0)()          # the transfer's first step; the log-out's answer is not run
    assert f.transfer_job is None and len(SeenBot.made) == 1
    assert stopped_during == [True]


def test_a_log_out_that_is_not_stopped_keeps_going(later: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    SeenBot.made = []
    monkeypatch.setattr(bot_module, "Bot", SeenBot)
    monkeypatch.setattr(part, "AgentLink", Link)
    monkeypatch.setattr(part.threading, "Thread", Inline)
    monkeypatch.setattr(settings, "load_profile", lambda key: {})
    seen: list[bool] = []
    monkeypatch.setattr(logout, "log_out", lambda bot: seen.append(bot.stop_event.is_set()))
    f = Frame(MAIN)
    f.transfer_log_out = part.TransferMixin.transfer_log_out.__get__(f)
    f.transfer_log = lambda line, speak=False: None
    f.start_transfer()
    later.pop(0)()
    assert seen == [False] and f.transfer_job is not None


def test_the_message_about_a_half_that_never_started_names_its_character(later: list[Any]) -> None:
    f = Frame(PAYER)
    f.start_transfer()
    go(later)
    f.runs.clear()                                # its run vanished without an end
    f.clock.now += part.START_MOST + 1
    f.transfer_tick()
    assert f.transfer_job is None
    assert f.said[-1] == "The arnebia transfer stopped: the half of Hero never started"


def test_the_main_character_s_half_that_never_started_names_the_main_character(later: list[Any]) -> None:
    f = Frame(MAIN)
    f.transfer_job = part.Job(7, PAIR, phase="run", side="take", character=MAIN, since=0.0)
    f.clock.now = part.START_MOST + 1
    f.transfer_tick()
    assert f.transfer_job is None
    assert f.said[-1] == "The arnebia transfer stopped: the half of Bob never started"
