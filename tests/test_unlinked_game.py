"""A start that finds no game says why a Mist World that is running without the agent isn't one, and what
to do about it (gui/agentfix.unlinked_text)."""
from __future__ import annotations

import types
from typing import Any

import pytest

from unclefarmer import gameinstall, link
from unclefarmer.gui import agentfix
from unclefarmer.gui.mainparts import runs as runs_part

REAL_UNLINKED = gameinstall.unlinked_games      # conftest puts a stand-in in place for every test

NOT_INSTALLED = ("Mist World is running without the agent. Choose File, Settings, Install, then close the game "
                 "and open it again.")
REOPEN = "Mist World is running without the agent. Close it and open it again."
STARTING = "Mist World is still starting. Try again in a moment."


def games(monkeypatch: pytest.MonkeyPatch, running: list[int], linked: list[int], state: str = "installed",
          age: float | None = 600.0) -> None:
    def pretend_running() -> list[tuple[int, str]]:
        return [(pid, "game") for pid in running]

    def pretend_agents() -> list[tuple[int, int, str]]:
        return [(17311, pid, "secret") for pid in linked]
    monkeypatch.setattr(gameinstall, "unlinked_games", REAL_UNLINKED)
    monkeypatch.setattr(gameinstall, "running_games", pretend_running)
    monkeypatch.setattr(link, "agents", pretend_agents)

    def status(_folder: str | None) -> str:
        return state

    def game_age(_pid: int) -> float | None:
        return age
    monkeypatch.setattr(gameinstall, "status", status)
    monkeypatch.setattr(agentfix, "game_age", game_age)


def test_no_game_at_all_says_nothing_of_it(monkeypatch: pytest.MonkeyPatch) -> None:
    games(monkeypatch, [], [])
    assert agentfix.unlinked_text() is None


def test_a_game_the_agent_answers_for_says_nothing_of_it(monkeypatch: pytest.MonkeyPatch) -> None:
    games(monkeypatch, [4], [4])
    assert agentfix.unlinked_text() is None


def test_installed_but_not_loaded_says_to_open_the_game_again(monkeypatch: pytest.MonkeyPatch) -> None:
    games(monkeypatch, [4], [])
    assert agentfix.unlinked_text() == REOPEN


@pytest.mark.parametrize("state", ["missing", "other"])
def test_not_installed_says_to_install(monkeypatch: pytest.MonkeyPatch, state: str) -> None:
    games(monkeypatch, [4], [], state, age=1.0)      # even a young one: it won't load it
    assert agentfix.unlinked_text() == NOT_INSTALLED


def test_settings_that_cannot_be_read(monkeypatch: pytest.MonkeyPatch) -> None:
    games(monkeypatch, [4], [], "unreadable")
    assert agentfix.unlinked_text() == agentfix.unreadable_text()


def test_a_young_game_is_still_starting(monkeypatch: pytest.MonkeyPatch) -> None:
    games(monkeypatch, [4], [], age=5.0)
    assert agentfix.unlinked_text() == STARTING


def test_a_game_this_window_opened_is_still_starting(monkeypatch: pytest.MonkeyPatch) -> None:
    games(monkeypatch, [4], [], age=None)
    assert agentfix.unlinked_text({4: 100.0}) == STARTING     # frame.opened_games: pid -> when
    assert agentfix.unlinked_text() == REOPEN


def test_one_linked_and_one_not_tells_of_the_other(monkeypatch: pytest.MonkeyPatch) -> None:
    games(monkeypatch, [3, 4], [3])
    assert agentfix.unlinked_text() == REOPEN


def test_the_age_of_this_very_process_is_small() -> None:
    import os
    age = agentfix.game_age(os.getpid())
    assert age is not None and -5 <= age < 3600


def window(said: list[str]) -> Any:
    return types.SimpleNamespace(say=said.append, selected_pid=lambda: None, runs={}, games=[], opened_games={})


def test_a_tool_started_with_no_game_says_it(monkeypatch: pytest.MonkeyPatch) -> None:
    games(monkeypatch, [4], [])
    said: list[str] = []
    assert runs_part.RunsMixin.run_errand(window(said), "restock", "Restock") is False
    assert said == [REOPEN]


def test_with_nothing_running_the_old_words_stay(monkeypatch: pytest.MonkeyPatch) -> None:
    games(monkeypatch, [], [])
    said: list[str] = []
    assert runs_part.RunsMixin.run_errand(window(said), "restock", "Restock") is False
    assert said == ["No game with the agent is running."]
