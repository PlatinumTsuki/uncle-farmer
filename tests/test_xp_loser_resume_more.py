"""Checker: the game opened again fails before its Before farming list (login refused by a server
that is down), then is opened a third time: does "lose N" still count what was lost?"""

from __future__ import annotations

import pytest

from unclefarmer.engine import script
from unclefarmer.engine.botparts.base import GameLost
from unclefarmer.engine.runner import Run
from conftest import as_bot
from test_xp_loser_resume import HERO, farmer, make_bot_of, quiet, started, pretend_world  # noqa: F401  # pyright: ignore[reportUnusedImport]
from test_lost_game_restart import Window, revive


def window() -> Window:
    return Window(destroyed=False, killing_games=set(), s={"restart_lost_games": True}, items=[("plan", "Night")])


def test_a_failed_login_in_between_does_not_forget_the_goal() -> None:
    first = farmer(1000)
    die = first.handle_death

    def die_then_lose_the_game() -> None:
        try:
            die()
        finally:
            if first.deaths == 2:
                raise GameLost("the game closed")
    first.handle_death = die_then_lose_the_game             # type: ignore[method-assign]
    run = Run("farm map=5121\n", "Night", 7, quiet, quiet)
    run.kind, run.profile = "plan", HERO
    make_bot_of(run, first)
    run._take_place(script.Runner(as_bot(first), run.text))  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(GameLost):
        run._before_farming()                               # pyright: ignore[reportPrivateUsage]
    run.game_lost = True
    frame = window()
    revive(frame, run)
    (_k, row, _i), = frame.reopened

    failed = Run("farm map=5121\n", "Night", 7, quiet, quiet)   # as _start leaves it: login failed
    failed.kind, failed.profile, failed.resume_row, failed.game_lost = "plan", HERO, row, True
    frame = window()
    revive(frame, failed)
    (_k, row2, _i), = frame.reopened

    again = farmer(first.xp)
    started(again, row2)
    assert again.xp == 1000 + 1500, row2
