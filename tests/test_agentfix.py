# pyright: reportPrivateUsage=false
"""agentfix.close_then: the games it closes are checked when the worker runs, and a failure still
answers the player."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

wx = pytest.importorskip("wx")

from conftest import returning, stand_in  # noqa: E402
from unclefarmer import gameinstall  # noqa: E402
from unclefarmer.gui import agentfix  # noqa: E402


class Inline:
    """threading.Thread that runs its work on start, so the test sees the whole call."""

    def __init__(self, target: Any, **kwargs: Any) -> None:
        self.target = target

    def start(self) -> None:
        self.target()


@pytest.fixture
def worker(monkeypatch: pytest.MonkeyPatch) -> list[list[int]]:
    answers: list[list[int]] = []
    monkeypatch.setattr(agentfix.threading, "Thread", Inline)

    def call_after(then: Callable[[list[int]], None], left: list[int]) -> None:
        answers.append(left)
    monkeypatch.setattr(agentfix.wx, "CallAfter", call_after)
    return answers


def test_a_pid_that_is_no_longer_a_game_is_not_closed(monkeypatch: pytest.MonkeyPatch, worker: list[list[int]]) -> None:
    closed: list[list[int]] = []
    monkeypatch.setattr(agentfix, "running_pids", returning([10]))

    def close_games(pids: list[int], *a: object, **k: object) -> list[int]:
        closed.append(list(pids))
        return []
    monkeypatch.setattr(gameinstall, "close_games", stand_in(gameinstall.close_games, close_games))
    agentfix.close_then([10, 20], lambda left: None)        # 20 was a game when the question was asked; its pid now is another program's
    assert closed == [[10]]
    assert worker == [[]]


def test_a_failure_while_closing_still_answers(monkeypatch: pytest.MonkeyPatch, worker: list[list[int]]) -> None:
    monkeypatch.setattr(agentfix, "running_pids", returning([10]))

    def fail(pids: list[int], *a: object, **k: object) -> list[int]:
        raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
    monkeypatch.setattr(gameinstall, "close_games", stand_in(gameinstall.close_games, fail))
    agentfix.close_then([10], lambda left: None)
    assert worker == [[10]]             # told "still open", not left waiting


def test_the_error_names_the_file_and_what_to_do() -> None:
    text = agentfix.settings_error(PermissionError(13, "the file is read-only"), "C:/Games/Mist World")
    assert "mw.exe.vmoptions" in text and "read-only" in text


def test_the_file_is_named_once_and_without_doubled_backslashes() -> None:
    folder = "C:\\Games\\Mist World"
    path = folder + "\\mw.exe.vmoptions"
    text = agentfix.settings_error(PermissionError(13, "Access is denied", path), folder)
    assert text.count("mw.exe.vmoptions") == 1 and "\\\\" not in text and "Access is denied" in text


def test_an_error_that_is_not_a_refusal_does_not_blame_the_file() -> None:
    text = agentfix.settings_error(FileNotFoundError(2, "mw.exe isn't in this folder", "C:/nowhere"), "C:/nowhere")
    assert "mw.exe isn't in this folder" in text and "read-only" not in text and "C:/nowhere" not in text
    assert "no text of its own" in agentfix.settings_error(OSError("no text of its own"), "C:/Games")
