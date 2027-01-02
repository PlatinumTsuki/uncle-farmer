"""The game speaks without cutting off NVDA (speech_no_cut): each game's agent is told whether its lines
may still cancel the screen reader; off by default, and nothing is sent while it is never ticked."""
from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from unclefarmer import gameinstall, settings
from unclefarmer.gui.mainparts import gamespeech
from unclefarmer.gui.mainparts.base import TELL_TRIES
from unclefarmer.link import AgentError

ROOT = Path(__file__).resolve().parents[1]


class Agents:
    """The games' agents: their versions, what they answer to "speech cut", and what was sent."""

    def __init__(self) -> None:
        self.version: dict[int, int] = {}
        self.answer: dict[int, str] = {}      # pid -> a reply other than the one asked for
        self.down: set[int] = set()
        self.sent: list[tuple[int, str]] = []

    def link(self, pid: int, timeout: float) -> "Link":
        return Link(self, pid)


class Link:
    def __init__(self, agents: Agents, pid: int) -> None:
        self.agents, self.pid = agents, pid

    def __enter__(self) -> "Link":
        if self.pid in self.agents.down:
            raise AgentError("no answer")
        return self

    def __exit__(self, *_a: object) -> None:
        pass

    def send(self, line: str) -> str:
        if line == "version":
            return "mwagent %d" % self.agents.version.get(self.pid, gamespeech.AGENT_SPEECH_CUT)
        self.agents.sent.append((self.pid, line))
        return self.agents.answer.get(self.pid, line.split()[-1])


class Now:
    def __init__(self, target: Callable[..., object], args: tuple[Any, ...] = (), daemon: bool | None = None) -> None:
        self.target, self.args = target, args

    def start(self) -> None:
        self.target(*self.args)


class Window(gamespeech.GameSpeechMixin):
    """What keep_speech_cut needs of the main window."""

    def __init__(self, *pids: int) -> None:  # pyright: ignore[reportMissingSuperCall]
        self.s: dict[str, Any] = {}
        self.games = [(pid, settings.character_profile("Hero", pid, "S1"), "") for pid in pids]
        self.said: list[str] = []

    def say(self, text: str, run: object = None, event: bool = False) -> None:
        self.said.append(text)


@pytest.fixture
def agents(monkeypatch: pytest.MonkeyPatch) -> Agents:
    got = Agents()
    monkeypatch.setattr(gamespeech, "AgentLink", got.link)
    monkeypatch.setattr(gamespeech.threading, "Thread", Now)

    def at_once(f: Callable[..., object], *a: object, **k: object) -> None:
        f(*a, **k)
    monkeypatch.setattr(gamespeech.wx, "CallAfter", at_once)
    return got


def test_the_box_is_off_until_ticked_and_then_nothing_is_sent(agents: Agents) -> None:
    assert settings.APP_DEFAULTS["speech_no_cut"] is False
    w = Window(1, 2)
    w.keep_speech_cut()
    w.keep_speech_cut()
    assert agents.sent == [] and w.said == []


def test_each_game_is_told_once_and_again_when_the_box_is_unticked(agents: Agents) -> None:
    w = Window(1, 2)
    w.s["speech_no_cut"] = True
    w.keep_speech_cut()
    w.keep_speech_cut()
    assert agents.sent == [(1, "speech cut off"), (2, "speech cut off")]
    w.games.append((3, None, ""))                              # a game opened later
    w.keep_speech_cut()
    assert agents.sent[-1] == (3, "speech cut off") and len(agents.sent) == 3
    w.s["speech_no_cut"] = False
    w.keep_speech_cut()
    w.keep_speech_cut()
    assert agents.sent[3:] == [(1, "speech cut on"), (2, "speech cut on"), (3, "speech cut on")]
    assert w.said == []


def test_an_older_agent_is_not_asked_and_is_said_once(agents: Agents) -> None:
    agents.version = {1: gamespeech.AGENT_SPEECH_CUT - 1}
    w = Window(1)
    w.s["speech_no_cut"] = True
    w.keep_speech_cut()
    w.keep_speech_cut()
    assert agents.sent == []
    assert w.said == ["Hero: restart this game so that its speech no longer cuts off NVDA."]
    w.s["speech_no_cut"] = False                               # nothing to put back there
    w.keep_speech_cut()
    assert agents.sent == [] and len(w.said) == 1
    w.s["speech_no_cut"] = True
    w.games = [(2, settings.character_profile("Hero", 1, "S1"), "")]     # the game started again
    w.forget_games({2})
    w.keep_speech_cut()
    assert agents.sent == [(2, "speech cut off")]


def test_a_screen_reader_not_loaded_yet_is_asked_until_it_takes(agents: Agents) -> None:
    w = Window(1)
    w.s["speech_no_cut"] = True
    agents.answer = {1: "unknown"}
    for _ in range(TELL_TRIES * 3):
        w.keep_speech_cut()
    assert len(agents.sent) == TELL_TRIES * 3
    agents.answer = {}
    w.keep_speech_cut()
    w.keep_speech_cut()
    assert len(agents.sent) == TELL_TRIES * 3 + 1


def test_a_game_that_does_not_answer_is_asked_again_then_left_alone(agents: Agents) -> None:
    w = Window(1)
    w.s["speech_no_cut"] = True
    agents.down = {1}
    for _ in range(TELL_TRIES - 1):
        w.keep_speech_cut()
    agents.down = set()
    w.keep_speech_cut()
    assert agents.sent == [(1, "speech cut off")]
    w.s["speech_no_cut"] = False
    agents.down = {1}
    w.keep_speech_cut()                                        # unticked while it was busy: kept to do
    agents.down = set()
    w.keep_speech_cut()
    assert agents.sent[-1] == (1, "speech cut on")
    w.s["speech_no_cut"] = True
    agents.down = {1}
    for _ in range(TELL_TRIES + 2):
        w.keep_speech_cut()
    agents.down = set()
    w.keep_speech_cut()
    assert len(agents.sent) == 2                               # given up until the box changes again


def test_the_game_closed_is_forgotten(agents: Agents) -> None:
    w = Window(1, 2)
    w.s["speech_no_cut"] = True
    w.keep_speech_cut()
    w.forget_games({2})
    assert w.cut_told == {2: True}


def test_the_shipped_agent_has_the_switch() -> None:
    java = (ROOT / "agent" / "src" / "unclefarmer" / "agent" / "StateServer.java").read_text(encoding="utf-8")
    found = re.search(r"static\s+final\s+int\s+VERSION\s*=\s*(\d+)\s*;", java)
    assert found and int(found.group(1)) >= gamespeech.AGENT_SPEECH_CUT
    assert gameinstall.AGENT_VERSION >= gamespeech.AGENT_SPEECH_CUT
