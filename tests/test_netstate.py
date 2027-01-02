"""Windows' own word on the internet (netstate) chooses what the waits for the server say, and nothing
else: the waits, the tries and the logouts are the same with it and without."""

from __future__ import annotations

import ctypes
from typing import Any

import pytest
from conftest import Clock
from test_deadserver import Dead, menu as menu      # noqa: F401 - (the setting menu's Switch account)
from test_reading import clock as clock            # noqa: F401 - (the bot's clock, moved by hand)
from test_restarts import HERE, Away, good
from unclefarmer import netstate

_real_level = netstate._level    # pyright: ignore[reportPrivateUsage] - (before conftest stands in for it)

DOWN = "the internet connection is down: waiting for it to come back"
BACK = "the internet connection is back: waiting for the server"
SILENT = "the server doesn't answer: waiting for it to come back"


def answers(monkeypatch: pytest.MonkeyPatch, level: Any) -> None:
    monkeypatch.setattr(netstate, "_level", level if callable(level) else lambda: level)


@pytest.mark.parametrize(("level", "down"), [(1, True), (2, True), (3, False), (4, None), (5, None), (0, None),
                                             (None, None)])
def test_only_no_network_and_local_only_count_as_down(monkeypatch: pytest.MonkeyPatch, level: int | None,
                                                      down: bool | None) -> None:
    answers(monkeypatch, level)
    assert netstate.down() is down


class Library:
    def __init__(self, result: int, level: int) -> None:
        self.result, self.level = result, level

    def GetNetworkConnectivityHint(self, ref: Any) -> int:      # noqa: N802 - (Windows' own name)
        ref._obj.level = self.level
        return self.result


def test_the_answer_of_windows_is_read_and_a_failed_or_missing_one_is_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    class Windll:
        iphlpapi: Any = None
    windll = Windll()
    monkeypatch.setattr(ctypes, "windll", windll, raising=False)
    windll.iphlpapi = Library(0, 2)
    assert _real_level() == 2
    windll.iphlpapi = Library(5, 2)                 # (an error code)
    assert _real_level() is None
    windll.iphlpapi = object()                      # (a Windows without the function)
    assert _real_level() is None


def test_no_internet_at_all_is_said_as_such_and_back_at_the_end(clock: Clock,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    b = Away(clock, 600)
    answers(monkeypatch, lambda: 1)
    assert b._read("mem self", good) == HERE                    # pyright: ignore[reportPrivateUsage]
    assert b.spoken[0] == DOWN and len(b.spoken) == 2
    assert b.spoken[-1].startswith("the internet connection is back after")


def test_the_internet_back_before_the_server_is_said_once(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    b = Away(clock, 900)
    up_at = clock.now + 120
    answers(monkeypatch, lambda: 1 if clock.now < up_at else 3)
    b._read("mem self", good)                                   # pyright: ignore[reportPrivateUsage]
    assert b.spoken[:2] == [DOWN, BACK] and len(b.spoken) == 3
    assert b.spoken[-1].startswith("the server is back after")


def test_the_internet_lost_during_a_wait_for_the_server_is_said(clock: Clock,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    b = Away(clock, 900)
    down_at = clock.now + 120
    answers(monkeypatch, lambda: 3 if clock.now < down_at else 2)
    b._read("mem self", good)                                   # pyright: ignore[reportPrivateUsage]
    assert b.spoken[0] == SILENT and b.spoken[1] == DOWN and len(b.spoken) == 3
    assert b.spoken[-1].startswith("the internet connection is back after")


def test_an_unknown_answer_keeps_the_usual_words(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    b = Away(clock, 600)
    answers(monkeypatch, None)
    b._read("mem self", good)                                   # pyright: ignore[reportPrivateUsage]
    assert b.spoken[0] == SILENT and b.spoken[-1].startswith("the server is back after")


def test_a_dead_game_logged_out_of_says_the_internet_is_down_and_waits_the_same(
        clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    def played() -> tuple[Dead, list[float], list[float]]:
        start = clock.now
        bot = Dead(clock, back_after=600, dies=50)
        bot.play(400)
        return bot, [t - start for t in bot.switched], [t - start for t in bot.tries]
    usual, switched, tries = played()
    answers(monkeypatch, 1)
    b, switched_down, tries_down = played()
    assert "the internet connection is down: logging out of the game" in b.lines
    assert not any("has answered nothing" in line for line in b.lines)
    assert any("has answered nothing" in line for line in usual.lines)
    assert switched_down == switched and tries_down == tries              # the same, the words aside
