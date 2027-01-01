# pyright: reportPrivateUsage=false
"""Trusted players' commands that outlast a call: a wait with no run answers meanwhile, quit game lets
the run write its end, an error is not sent as Python wrote it, and the help names every command."""

from __future__ import annotations

import re
import threading
import types
from collections.abc import Callable
from typing import Any

import pytest

from conftest import Clock, as_kind
from test_messages_extra import FakeHost, FakeLink, Made, make
from unclefarmer import messages
from unclefarmer.engine import logout
from unclefarmer.engine.bot import Stopped
from unclefarmer.engine.runner import Run
from unclefarmer.link import AgentError


def answers(m: messages.Messenger) -> list[str]:
    return [item[2] for item in m.outbox]


@pytest.fixture(autouse=True)
def wait_links(monkeypatch: pytest.MonkeyPatch) -> list[FakeLink]:
    """The connections a wait opens for itself (the game is faked: each one is a FakeLink)."""
    opened: list[FakeLink] = []

    def open_link(pid: int | None = None, **_k: Any) -> FakeLink:
        link = FakeLink()
        opened.append(link)
        return link
    monkeypatch.setattr(messages, "AgentLink", open_link)
    return opened


# ---------------------------------------------------------------- the help
def test_the_help_names_every_command_a_trusted_player_can_send() -> None:
    doc = messages.__doc__ or ""
    for word in messages.COMMANDS:
        assert re.search(r"\b%s\b" % word, doc), word
    assert set(messages.details()) == set(messages.COMMANDS)          # and each has its own "help <command>"


def test_the_help_does_not_say_the_messages_are_read_once_a_second() -> None:
    assert "once a second" not in (messages.__doc__ or "")


# ---------------------------------------------------------------- an error in a command
def test_a_program_error_is_not_sent_to_the_player(allow_ignored_failures: None) -> None:
    m = make()

    def broken(to: int, name: str, rest: str) -> str:
        raise TypeError("'NoneType' object is not subscriptable")
    m.cmd_status = broken                                              # type: ignore[method-assign]
    m.command(4, "Ann", "status", "")
    assert answers(m) == ["that didn't work, the log has the details"]


def test_our_own_wording_of_a_failure_is_still_sent(allow_ignored_failures: None) -> None:
    m = make()

    def stopped(to: int, name: str, rest: str) -> str:
        raise Stopped("the menu can't be read")

    def lost(to: int, name: str, rest: str) -> str:
        raise AgentError("closed")
    m.cmd_status, m.cmd_where = stopped, lost                          # type: ignore[method-assign]
    m.command(4, "Ann", "status", "")
    m.command(4, "Ann", "where", "")
    assert answers(m) == ["that didn't work: closed", "that didn't work: the menu can't be read"]     # (newest first)


# ---------------------------------------------------------------- a wait with no run
class Game:
    """What the idle bot of the test needs: a stop event and the lines it logs."""

    def __init__(self) -> None:
        self.stop_event = threading.Event()
        self.lines: list[str] = []

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)


def idle_returning(bot: Game | None) -> Callable[[Any], Game | None]:
    """A stand-in for Messenger.idle_bot, which takes the connection the wait opened."""
    def idle(link: Any = None) -> Game | None:
        return bot
    return idle


def test_a_wait_with_no_run_leaves_the_messenger_free_to_answer_and_to_stop_it(monkeypatch: pytest.MonkeyPatch) -> None:
    m = make(FakeHost(run=None))
    bot = Game()
    monkeypatch.setattr(messages, "config", lambda: dict(messages.DEFAULTS, pm_wait=True, pm_wait_minutes=30))
    monkeypatch.setattr(messages, "GAP", 0.0)
    monkeypatch.setattr(m, "idle_bot", idle_returning(bot))
    begun, ended = threading.Event(), threading.Event()
    seen: dict[str, Any] = {}

    def wait_out(b: Any, minutes: int, who: str, tell: Any) -> None:
        begun.set()
        seen["stopped"] = b.stop_event.wait(3)         # a wait that nobody ends gives up after 3 s
        ended.set()
    monkeypatch.setattr(logout, "wait_out", wait_out)
    m.command(5, "Bob", "wait", "20")
    assert m.busy is not None and m.busy[0] == "wait"      # the call came back while the wait goes on
    assert m.wait_bot is bot                               # (Uncle Farmer's Stop finds it)
    assert begun.wait(3) and not ended.is_set()
    m.flush_now()
    m.outbox.clear()
    m.command(5, "Bob", "home", "")
    assert answers(m) == ["Busy, one command at a time. Still on: wait (20 min left)."]
    m.outbox.clear()
    m.command(5, "Bob", "status", "")                       # a question is answered meanwhile
    assert answers(m) == ["Not logged in."]
    m.outbox.clear()
    m.command(5, "Bob", "stop", "")
    assert answers(m) == ["Ending the wait: the character stays logged out until it is logged back in."]
    assert ended.wait(3) and seen["stopped"] is True
    for thread in threading.enumerate():
        if thread.name.startswith("unclefarmer-pm-wait"):
            thread.join(3)
    assert m.busy is None and m.wait_bot is None


def test_a_wait_with_no_run_has_its_own_connection_and_closes_it(monkeypatch: pytest.MonkeyPatch, wait_links: list[FakeLink]) -> None:
    m = make(FakeHost(run=None))
    monkeypatch.setattr(messages, "config", lambda: dict(messages.DEFAULTS, pm_wait=True))
    monkeypatch.setattr(messages, "GAP", 0.0)
    got: dict[str, Any] = {}

    def idle(link: Any = None) -> Game:
        got["link"] = link
        return Game()
    monkeypatch.setattr(m, "idle_bot", idle)
    inside = threading.Event()
    seen: dict[str, Any] = {}

    def wait_out(b: Any, minutes: int, who: str, tell: Any) -> None:
        seen["open_during"] = not wait_links[0].closed
        inside.set()
        b.stop_event.wait(3)
    monkeypatch.setattr(logout, "wait_out", wait_out)
    m.command(5, "Bob", "wait", "5")
    assert inside.wait(3)
    assert len(wait_links) == 1 and got["link"] is wait_links[0] and got["link"] is not m.fake
    assert seen["open_during"] is True
    m.command(5, "Bob", "stop", "")
    for thread in threading.enumerate():
        if thread.name.startswith("unclefarmer-pm-wait"):
            thread.join(3)
    assert wait_links[0].closed and not m.fake.closed        # the wait's own one is closed, the messenger's is not


def test_a_wait_that_fails_closes_its_connection(monkeypatch: pytest.MonkeyPatch, wait_links: list[FakeLink],
                                                 allow_ignored_failures: None) -> None:
    m = make(FakeHost(run=None))
    monkeypatch.setattr(messages, "config", lambda: dict(messages.DEFAULTS, pm_wait=True))
    monkeypatch.setattr(messages, "GAP", 0.0)
    monkeypatch.setattr(m, "idle_bot", idle_returning(Game()))

    def wait_out(b: Any, minutes: int, who: str, tell: Any) -> None:
        raise RuntimeError("the menu changed")
    monkeypatch.setattr(logout, "wait_out", wait_out)
    m.command(5, "Bob", "wait", "5")
    for thread in threading.enumerate():
        if thread.name.startswith("unclefarmer-pm-wait"):
            thread.join(3)
    assert len(wait_links) == 1 and wait_links[0].closed and m.busy is None


def test_a_wait_that_does_not_begin_closes_its_connection(monkeypatch: pytest.MonkeyPatch, wait_links: list[FakeLink]) -> None:
    m = make(FakeHost(run=None))
    monkeypatch.setattr(messages, "config", lambda: dict(messages.DEFAULTS, pm_wait=True))
    monkeypatch.setattr(m, "idle_bot", idle_returning(None))                 # not logged in
    assert m.cmd_wait(5, "Bob", "5") == "Not logged in."
    assert len(wait_links) == 1 and wait_links[0].closed and m.busy is None

    def broken(link: Any = None) -> Game:
        raise AgentError("closed")
    monkeypatch.setattr(m, "idle_bot", broken)                                  # the game went while it was read
    with pytest.raises(AgentError):
        m.cmd_wait(5, "Bob", "5")
    assert len(wait_links) == 2 and wait_links[1].closed and m.busy is None


def test_a_wait_in_a_game_that_cannot_be_reached_says_not_logged_in(monkeypatch: pytest.MonkeyPatch) -> None:
    m = make(FakeHost(run=None))
    monkeypatch.setattr(messages, "config", lambda: dict(messages.DEFAULTS, pm_wait=True))

    def gone(pid: int | None = None, **_k: Any) -> FakeLink:
        raise AgentError("no_game")
    monkeypatch.setattr(messages, "AgentLink", gone)
    assert m.cmd_wait(5, "Bob", "5") == "Not logged in." and m.busy is None


def test_closing_uncle_farmer_ends_a_wait_the_messenger_holds(monkeypatch: pytest.MonkeyPatch) -> None:
    m = make(FakeHost(run=None))
    bot = Game()
    monkeypatch.setattr(messages, "config", lambda: dict(messages.DEFAULTS, pm_wait=True))
    monkeypatch.setattr(m, "idle_bot", idle_returning(bot))
    ended = threading.Event()

    def wait_out(b: Any, minutes: int, who: str, tell: Any) -> None:
        b.stop_event.wait(3)
        ended.set()
    monkeypatch.setattr(logout, "wait_out", wait_out)
    monkeypatch.setattr(messages, "GAP", 0.0)
    m.command(5, "Bob", "wait", "5")
    m.stop()
    assert ended.wait(3) and bot.stop_event.is_set()


def test_a_wait_that_fails_leaves_the_messenger_free_again(monkeypatch: pytest.MonkeyPatch, allow_ignored_failures: None) -> None:
    m = make(FakeHost(run=None))
    monkeypatch.setattr(messages, "config", lambda: dict(messages.DEFAULTS, pm_wait=True))
    monkeypatch.setattr(m, "idle_bot", idle_returning(Game()))
    monkeypatch.setattr(messages, "GAP", 0.0)
    gone = threading.Event()

    def wait_out(b: Any, minutes: int, who: str, tell: Any) -> None:
        gone.set()
        raise RuntimeError("the menu changed")
    monkeypatch.setattr(logout, "wait_out", wait_out)
    m.command(5, "Bob", "wait", "5")
    assert gone.wait(3)
    for thread in threading.enumerate():
        if thread.name.startswith("unclefarmer-pm-wait"):
            thread.join(3)
    assert m.busy is None                                  # not "Busy" for ever


# ---------------------------------------------------------------- stop while a lost run's game is looked at
def test_stop_during_the_look_at_a_silent_game_ends_that_run() -> None:
    class Looking(FakeHost):
        looked: int | None = 1

        def looking_at_game(self, pid: int) -> bool:
            return pid == self.looked
    host = Looking(run=None)
    m = make(host)
    m.command(5, "Bob", "stop", "")
    assert host.stopped == [m.pid] and answers(m) == ["Stopping."]
    m.outbox.clear()
    host.looked = None
    m.command(5, "Bob", "stop", "")
    assert host.stopped == [m.pid] and answers(m) == ["The bot isn't running."]


# ---------------------------------------------------------------- quit game
class EndingHost(FakeHost):
    """A run that takes a few looks to end once it is stopped."""

    def __init__(self) -> None:
        super().__init__(run=types.SimpleNamespace())
        self.looks_left: int | None = None

    def stop_bot(self, pid: int) -> None:
        super().stop_bot(pid)
        self.looks_left = 3

    def run_for(self, pid: int) -> Run | None:
        if self.looks_left is not None:
            self.looks_left -= 1
            if self.looks_left < 0:
                self.run = None
        return None if self.run is None else as_kind(Run, self.run)


def test_quit_game_closes_the_game_once_the_stopped_run_has_ended(monkeypatch: pytest.MonkeyPatch) -> None:
    host = EndingHost()
    link = FakeLink()
    closed_with_run: list[bool] = []
    send = link.send

    def spy(line: str) -> str:
        if line == "closegame":
            closed_with_run.append(host.run is not None)
        return send(line)
    link.send = spy                                         # type: ignore[method-assign]
    m = Made(host, link)
    m.clock = Clock()
    monkeypatch.setattr(m, "flush_now", lambda: None)
    assert m.cmd_quit(1, "Ann", "") is None
    assert host.stopped == [1] and closed_with_run == [False]


def test_quit_game_does_not_wait_for_ever_for_a_run_that_does_not_end(monkeypatch: pytest.MonkeyPatch) -> None:
    m = make(FakeHost(run=types.SimpleNamespace()))
    m.clock = Clock()
    monkeypatch.setattr(m, "flush_now", lambda: None)
    start = m.clock.time()
    assert m.cmd_quit(1, "Ann", "") is None
    assert "closegame" in m.fake.sent
    assert messages.Messenger.RUN_END_WAIT <= m.clock.time() - start < messages.Messenger.RUN_END_WAIT + 1


def test_a_wait_that_ends_leaves_another_action_s_busy_mark_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    m = make(FakeHost(run=None))
    monkeypatch.setattr(messages, "config", lambda: dict(messages.DEFAULTS, pm_wait=True))
    monkeypatch.setattr(m, "idle_bot", idle_returning(Game()))
    monkeypatch.setattr(messages, "GAP", 0.0)
    other: tuple[str, float | None, Run | None] = ("pause", None, None)
    go = threading.Event()

    def wait_out(b: Any, minutes: int, who: str, tell: Any) -> None:
        go.wait(3)
        m.busy = other                                     # another action took the mark while the wait went on
    monkeypatch.setattr(logout, "wait_out", wait_out)
    m.command(5, "Bob", "wait", "5")
    go.set()
    for thread in threading.enumerate():
        if thread.name.startswith("unclefarmer-pm-wait"):
            thread.join(3)
    assert m.busy is other
