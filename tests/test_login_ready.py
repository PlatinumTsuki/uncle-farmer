# pyright: reportPrivateUsage=false
# White-box tests: they check the run's internal helpers (leading-underscore names) directly.
"""A login right after a game starts (a schedule, a script, a run carried on) waits until its sign-in
screen is there (agent 92 `gameready`), instead of failing on "no game window" or "server selector is
unavailable"."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from conftest import Clock, as_kind

from unclefarmer import settings
from unclefarmer.engine import runner as R
from unclefarmer.engine.botparts.base import Stopped

CONTRACT = Path(__file__).resolve().parents[1] / "agent" / "test" / "contract.txt"


def contract(key: str) -> dict[str, Any]:
    """A `gameready` reply as AgentTests.java checks the agent writes it."""
    lines = CONTRACT.read_text(encoding="utf-8").splitlines()
    return json.loads(next(x.split("=", 1)[1] for x in lines if x.startswith(key + "=")))


class Link:
    """A game just started: `gameready` answers in turn (the last one for ever), then a login that works."""

    def __init__(self, *answers: dict[str, Any]) -> None:
        self.answers = list(answers)
        self.asked: list[str] = []

    def send(self, line: str) -> str:
        self.asked.append(line)
        return "armed"

    def json(self, line: str) -> dict[str, Any]:
        self.asked.append(line)
        if line == "gameready":
            return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if line == "autologinstatus":
            return {"running": False, "status": "ready"}
        return {"ok": True}


def login(monkeypatch: pytest.MonkeyPatch, link: Link, clock: Clock, agent: int = R.AGENT_READY,
          stop_at: float | None = None) -> list[str]:
    """One login of the saved character in that game: the lines the run said."""
    lines: list[str] = []
    run = R.Run("", "", 1, lambda line, speak, run: lines.append(line), lambda reason, run: None, clock=clock)
    run.profile = settings.character_profile("Hero", 7, "S1")

    def saved(_name: str) -> dict[str, Any]:
        return {"login_email": "hero@example.com"}
    monkeypatch.setattr(settings, "load_profile", saved)

    def wait(event: Any, timeout: float | None = None) -> bool:
        clock.advance(timeout or 0.0)
        if stop_at is not None and clock.now >= stop_at:
            event.set()
        return bool(event.is_set())
    def no_wait(timeout: float | None = None) -> bool:       # the login's own poll: no real time
        return run.stop_event.is_set()
    monkeypatch.setattr(clock, "wait", wait)
    monkeypatch.setattr(run.stop_event, "wait", no_wait)
    run._login_once(as_kind(R.AgentLink, link), agent)
    return lines


def sent(link: Link) -> list[str]:
    return [x.split()[0] for x in link.asked]


def test_the_login_waits_for_the_sign_in_screen(monkeypatch: pytest.MonkeyPatch) -> None:
    link = Link(contract("ready_starting"), contract("ready_no_menu"), contract("ready"))
    clock = Clock()
    lines = login(monkeypatch, link, clock)
    assert sent(link) == ["gameready", "gameready", "gameready", "arm", "autologin", "autologinstatus"]
    assert sum(x.endswith("waiting for the game to be ready to log in") for x in lines) == 1
    assert clock.now == pytest.approx(1000.0 + 2 * R.READY_LOOK)


def test_a_game_ready_at_once_is_logged_in_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    link = Link(contract("ready"))
    lines = login(monkeypatch, link, Clock())
    assert sent(link) == ["gameready", "arm", "autologin", "autologinstatus"]
    assert not any("waiting for the game" in x for x in lines)


def test_a_game_never_ready_is_tried_all_the_same(monkeypatch: pytest.MonkeyPatch) -> None:
    """The wait is bounded, and the login then says for itself what is wrong: never stricter than before."""
    link = Link(contract("ready_starting"))
    clock = Clock()
    lines = login(monkeypatch, link, clock)
    assert "autologin" in sent(link)
    assert R.READY_MOST <= clock.now - 1000.0 < R.READY_MOST + 2 * R.READY_LOOK
    assert any("still isn't ready after 120 seconds (the game is still starting)" in x for x in lines)


@pytest.mark.parametrize("key", ["ready_starting", "ready_no_menu"])
def test_why_it_isnt_ready_is_said_in_the_players_language(monkeypatch: pytest.MonkeyPatch, key: str) -> None:
    why = str(contract(key)["why"])
    assert why in R.NOT_READY

    def translated(text: str, **values: Any) -> str:
        said = "<%s>" % text if text == why else text
        return said.format(**values) if values else said
    monkeypatch.setattr(R, "_", translated)
    lines = login(monkeypatch, Link(contract(key)), Clock())
    assert any("still isn't ready after 120 seconds (<%s>)" % why in x for x in lines)


def test_the_agents_reasons_are_all_in_the_translation_table() -> None:
    """A reason the agent gives and the table misses would be logged in English."""
    source = (CONTRACT.parents[1] / "src" / "unclefarmer" / "agent" / "AutomaticLogin.java").read_text(
        encoding="utf-8")
    assert set(re.findall(r'notReady\("([^"]+)"\)', source)) == set(R.NOT_READY)


@pytest.mark.parametrize("answer", [{"ok": False, "error": "the sign-in screen can't be read"}, {}])
def test_an_agent_that_cant_tell_is_not_waited_for(monkeypatch: pytest.MonkeyPatch, answer: dict[str, Any]) -> None:
    link = Link(answer)
    login(monkeypatch, link, Clock())
    assert sent(link) == ["gameready", "arm", "autologin", "autologinstatus"]


def test_an_older_agent_is_not_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    link = Link(contract("ready_starting"))
    login(monkeypatch, link, Clock(), agent=R.AGENT_READY - 1)
    assert sent(link) == ["arm", "autologin", "autologinstatus"]


def test_stop_ends_the_wait_before_any_login(monkeypatch: pytest.MonkeyPatch) -> None:
    link = Link(contract("ready_starting"))
    with pytest.raises(Stopped, match="stopped by you"):
        login(monkeypatch, link, Clock(), stop_at=1003.0)
    assert "arm" not in sent(link) and "autologin" not in sent(link)
