"""The secret room's share list read under another key than written, a tool's end handing the team
over or staying to manage it, a "Check only" ending like a real job.

The last two run the real Run and Bot against the pretend game (tests/simgame.py): only the game link is
faked. The first runs the real chores code against test_chores' pretend menus."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

import simgame
from conftest import as_bot, returning
from test_chores import HALF, Game, cfg, room_game, world  # noqa: F401  (world: a fixture)
from unclefarmer import settings
from unclefarmer.engine import chores, dungeonhold, teamlead

__all__ = ["world"]                                    # a fixture, used by name
KEY = settings.character_profile("Hero", 7, "S1")      # what the run knows when the game gives the id


def keyed(world_: type[Game], now: float) -> tuple[Game, Any]:
    g, state = room_game(world_)
    g.profile_key = KEY  # type: ignore[attr-defined]   # engine/runner.py: bot.profile_key = self.profile
    g.p["chores"] = cfg(secret_room=True, trip_lead=10)
    g.clock.now = now
    return g, state


# ---------------------------------------------------------------- the secret room's shares
def test_b6_no_share_trip_once_the_day_is_done(world: type[Game]) -> None:  # noqa: F811
    g, _state = keyed(world, 1000 * HALF - 9 * 60)
    chores.put(KEY, "_shares", {"count": 5, "slots": [1, 2, 3, 4, 5]})
    assert not chores.trip_due(as_bot(g)), "all five are made: no trip"


def test_b6_no_second_trip_for_a_half_hour_already_shared(world: type[Game]) -> None:  # noqa: F811
    g, _state = keyed(world, 1000 * HALF - 9 * 60)
    chores.put(KEY, "_shares", {"count": 1, "slots": [999]})
    assert not chores.trip_due(as_bot(g)), "this half hour's share is made"


def test_b6_the_visit_reports_the_shares_it_made(world: type[Game]) -> None:  # noqa: F811
    g, state = keyed(world, 1000 * HALF + 300)
    made, _where = chores.share_visit(as_bot(g), chores.config(g.p))
    assert len(state.shared) == 1
    assert made == 1, "one share was made and written; the visit says %d" % made


def test_b6_the_fifth_share_finishes_the_day(world: type[Game]) -> None:  # noqa: F811
    g, state = keyed(world, 1000 * HALF + 300)
    state.shared = ["x"] * 4
    chores.put(KEY, "_shares", {"count": 4, "slots": [1, 2, 3, 4]})
    chores.run(as_bot(g), cfg(secret_room=True))
    assert len(state.shared) == 5
    assert "secret_room" in chores.done_today(KEY), "five shares made but the chore isn't marked done"


# ---------------------------------------------------------------- the team handover and Check only (real Run)
NO_CHORES = dict(chores.DEFAULTS, bank=False)


def errand(sim_env: Callable[..., simgame.SimGame], text: str, **profile: Any) -> simgame.Soak:
    settings.save_profile(simgame.NAME, dict(settings.PROFILE_DEFAULTS, chores=NO_CHORES, **profile))
    game = sim_env()
    soak = simgame.Soak(game, text, watchdog=20)
    soak.run.kind = "errand"                  # as gui/mainparts/runs.py run_errand does
    return soak


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Which of the end-of-run team gestures were made (watched, then left undone: the pretend game
    has no team menus)."""
    calls: list[str] = []

    def hand_over(_b: object) -> str:
        calls.append("hand_over")
        return "Bob"

    def stay(_b: object) -> None:
        calls.append("stay")
    monkeypatch.setattr(teamlead, "hand_over", hand_over)
    monkeypatch.setattr(teamlead, "stay", stay)
    return calls


def test_b7_a_tool_does_not_hand_the_team_over(sim_env: Callable[..., simgame.SimGame], asked: list[str]) -> None:
    s = errand(sim_env, "end_at here\nwait 1", team_hand_over=True, team_hand_to=["Bob"]).go()
    assert s.reason == "finished", list(s.lines)[-10:]
    assert asked == [], "a one-off tool gave the team away"


def test_b7_a_tool_does_not_stay_to_manage_the_team(sim_env: Callable[..., simgame.SimGame], asked: list[str],
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(teamlead, "in_town", returning(True))
    s = errand(sim_env, "end_at here\nwait 1", team_stay_in_town=True, team_accept=True).go()
    assert asked == [], "a one-off tool stayed to manage the team"
    assert s.reason == "finished"


def moved(s: simgame.Soak) -> list[str]:
    return s.said("going home with the hearthstone") + s.said("done here - going to") + s.said("going back to")


def test_b8_check_only_does_not_use_the_hearthstone(sim_env: Callable[..., simgame.SimGame]) -> None:
    s = errand(sim_env, "chores check\n")
    s.game.world.bag["Hearthstone"] = 3
    cell = (s.game.world.x, s.game.world.y)
    s.go()
    assert moved(s) == [], moved(s)
    assert (s.game.world.x, s.game.world.y) == cell and s.reason == "finished", list(s.lines)[-10:]


def test_b8_check_only_does_not_farm_the_dungeon_it_is_in(sim_env: Callable[..., simgame.SimGame],
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    s = errand(sim_env, "chores check\n")
    monkeypatch.setattr(dungeonhold, "kept", returning("dungeon"))        # we stand in a dungeon
    held: list[int] = []

    def hold(_b: object, mid: int, _dst: int | None) -> None:
        held.append(mid)
    monkeypatch.setattr(dungeonhold, "hold", hold)                       # watched: the real one farms for hours
    s.go()
    assert held == [], "the check set about farming the dungeon"
