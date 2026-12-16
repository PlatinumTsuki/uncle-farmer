"""Tools, XP loser: two cases found while checking the fix.

1. "lose N" in the Before farming list, the game lost in the middle of it: the run is opened again
   from its start (there is no saved place yet) and the whole N is lost a second time.
2. "lose N" carried on after experience was gained back: never more than N from where it is.

The real runner.Run, triggers.run_stage, CarryOnMixin.revive and xploss.run; only the game and the
window are pretend.
"""

from __future__ import annotations

from typing import Any

import pytest

from unclefarmer import settings
from unclefarmer.engine import resume, script, xploss
from unclefarmer.engine.botparts.base import GameLost
from unclefarmer.engine.runner import Run
from conftest import as_bot, returning
from test_xp_loser_amount import Scripted

pytest.importorskip("wx")

from test_lost_game_restart import Window, revive  # noqa: E402

HERO = settings.character_profile("Hero", 1, "S1")


def quiet(*_args: object) -> None:
    pass


@pytest.fixture(autouse=True)
def pretend_world(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(xploss.pets, "recall", returning(None))
    monkeypatch.setattr(xploss.beasts, "off", returning(None))
    monkeypatch.setattr(xploss.town, "nearest", returning(None))
    monkeypatch.setattr(xploss.atlas, "safe_zones", returning([]))
    monkeypatch.setattr(xploss, "attack_key", returning(("j", None, None)))
    monkeypatch.setattr(settings, "automatic_login_profiles", returning([(HERO, "hero@example.com")]))


def farmer(xp: int) -> Scripted:
    g = Scripted(xp=xp, loss=500)
    g.p.update(xp_loser={"mode": "lose", "lose": 1500, "where": "guard"}, lose_xp_before_farming=True)
    return g


def make_bot_of(run: Run, g: Scripted) -> None:
    """What Run._make_bot hands the bot of a run."""
    run.bot = as_bot(g)
    g.before_places = getattr(run, "before_places", None)  # type: ignore[attr-defined]


def started(g: Scripted, row: dict[str, Any] | None) -> Run:
    """A plan's run up to and including its Before farming list, as Run._play goes."""
    run = Run("farm map=5121\n", "Night", 7, quiet, quiet)
    run.kind, run.profile, run.resume_row = "plan", HERO, row
    make_bot_of(run, g)
    plan = script.Runner(as_bot(g), run.text)
    run._take_place(plan)                                   # pyright: ignore[reportPrivateUsage]
    if not run._carried_on_past_before():                   # pyright: ignore[reportPrivateUsage]
        run._before_farming()                               # pyright: ignore[reportPrivateUsage]
    return run


def test_a_game_lost_in_before_farming_does_not_lose_it_all_again() -> None:
    first = farmer(1000)
    die = first.handle_death

    def die_then_lose_the_game() -> None:
        try:
            die()
        finally:
            if first.deaths == 2:                           # 1000 of the 1500 lost
                raise GameLost("the game closed")
    first.handle_death = die_then_lose_the_game             # type: ignore[method-assign]
    run = Run("farm map=5121\n", "Night", 7, quiet, quiet)
    run.kind, run.profile = "plan", HERO
    make_bot_of(run, first)
    run._take_place(script.Runner(as_bot(first), run.text))  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(GameLost):
        run._before_farming()                               # pyright: ignore[reportPrivateUsage]
    assert first.xp == 2000 and resume.get(HERO) is None    # no place was saved yet

    run.game_lost = True
    frame = Window(destroyed=False, killing_games=set(), s={"restart_lost_games": True},
                   items=[("plan", "Night")])
    revive(frame, run)
    (_key, row, _item), = frame.reopened                    # opened again, from the start
    again = farmer(first.xp)
    started(again, row)
    assert again.xp == 1000 + 1500                          # 1500 lost in all


def test_carried_on_after_experience_was_gained_back_loses_no_more_than_the_amount() -> None:
    g = farmer(1200)
    sheet: dict[str, Any] = g.refresh_sheet() or {}
    place: dict[str, Any] = {"i": 0, "xp_goal": {"goal": 2900, "lose": 1500, "level": sheet.get("level")}}
    xploss.run(as_bot(g), xploss.config(g.p), False, place)
    assert g.deaths == 3                                    # 1500, not the 1700 up to the old goal


def test_a_second_loss_of_the_game_still_keeps_the_goal() -> None:
    def lose_after(g: Scripted, deaths: int) -> None:
        die = g.handle_death

        def die_then_lose_the_game() -> None:
            try:
                die()
            finally:
                if g.deaths == deaths:
                    raise GameLost("the game closed")
        g.handle_death = die_then_lose_the_game             # type: ignore[method-assign]

    g = farmer(1000)
    row: dict[str, Any] | None = None
    for _loss in range(2):
        lose_after(g, 1)
        with pytest.raises(GameLost):
            run = started(g, row)
        run = Run("farm map=5121\n", "Night", 7, quiet, quiet)
        run.kind, run.profile, run.resume_row, run.game_lost = "plan", HERO, row, True
        run.script = script.Runner(as_bot(g), run.text)
        run.before_places = dict(g.before_places or {})     # type: ignore[attr-defined]
        frame = Window(destroyed=False, killing_games=set(), s={"restart_lost_games": True},
                       items=[("plan", "Night")])
        revive(frame, run)
        (_key, row, _item), = frame.reopened
        g = farmer(g.xp)
    started(g, row)
    assert g.xp == 1000 + 1500
