"""The "what if" list of the three fixes (secret room key, team at a run's end, Check only's end)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

import simgame
from conftest import as_bot, returning
from test_chores import HALF, Game, cfg, room_game, world  # noqa: F401  (world: a fixture)
from test_run_ends import KEY, asked, errand, keyed, moved  # noqa: F401  (asked: a fixture)
from unclefarmer import settings
from unclefarmer.engine import activities, chores, dungeonhold, teamlead, triggers
from unclefarmer.engine.bot import Stopped
from unclefarmer.engine.botparts.farming import FarmingMixin
from unclefarmer.engine.script import parse


__all__ = ["asked", "world"]                           # fixtures, used by name


# ---------------------------------------------------------------- the secret room's shares
def test_a_list_kept_by_name_by_an_older_version_still_counts(world: type[Game]) -> None:  # noqa: F811
    g, _state = keyed(world, 1000 * HALF - 9 * 60)
    chores.put("Hero", "_shares", {"count": 5, "slots": [1, 2, 3, 4, 5]})
    assert not chores.trip_due(as_bot(g))


def test_the_same_name_and_id_on_another_server_counts_for_itself(world: type[Game]) -> None:  # noqa: F811
    g, _state = keyed(world, 1000 * HALF - 9 * 60)
    chores.put(settings.character_profile("Hero", 7, "S2"), "_shares", {"count": 5, "slots": [1, 2, 3, 4, 5]})
    chores.put(KEY, "_shares", {"count": 1, "slots": [1]})
    assert chores.trip_due(as_bot(g))


def test_no_id_the_name_is_the_key_as_before(world: type[Game]) -> None:  # noqa: F811
    g, _state = room_game(world)
    g.p["chores"] = cfg(secret_room=True, trip_lead=10)
    g.clock.now = 1000 * HALF - 9 * 60
    chores.put("Hero", "_shares", {"count": 5, "slots": [1, 2, 3, 4, 5]})
    assert not chores.trip_due(as_bot(g))


def test_the_game_says_five_are_made_the_next_trip_is_not_due(world: type[Game]) -> None:  # noqa: F811
    g, state = keyed(world, 1000 * HALF + 300)
    state.shared = ["x"] * 5                      # made by hand, unknown to the bot
    made, _where = chores.share_visit(as_bot(g), chores.config(g.p))
    assert made == 5 and len(state.shared) == 5
    g.clock.now = 1001 * HALF - 9 * 60
    assert not chores.trip_due(as_bot(g))


def test_nobody_to_share_with_counts_nothing(world: type[Game]) -> None:  # noqa: F811
    g, _state = keyed(world, 1000 * HALF + 300)
    g.p["chores"] = cfg(secret_room=True, share_with="Nobody", share_anyone=False)
    made, _where = chores.share_visit(as_bot(g), chores.config(g.p))
    assert made == 0 and chores.shares(KEY) == (0, set())


# ---------------------------------------------------------------- the team handover
def farming(sim_env: Callable[..., simgame.SimGame], text: str, kind: str = "plan", **profile: Any) -> simgame.Soak:
    s = errand(sim_env, text, **profile)
    s.run.kind = kind
    s.watchdog = 60
    return s


@pytest.mark.parametrize("kind", ["plan", "script"])
def test_a_farming_run_still_hands_the_team_over(sim_env: Callable[..., simgame.SimGame], asked: list[str],  # noqa: F811
                                                  kind: str) -> None:
    s = farming(sim_env, "end_at here\nfarm minutes=1", kind, team_hand_over=True, team_hand_to=["Bob"]).go()
    assert s.reason == "finished", list(s.lines)[-10:]
    assert asked == ["hand_over"]


def test_a_farming_run_still_stays_in_town(sim_env: Callable[..., simgame.SimGame], asked: list[str],  # noqa: F811
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(teamlead, "in_town", returning(True))
    farming(sim_env, "end_at here\nfarm minutes=1", team_stay_in_town=True, team_accept=True).go()
    assert asked == ["stay"]


def test_a_farming_run_stopped_half_way_still_hands_over(sim_env: Callable[..., simgame.SimGame],
                                                         asked: list[str]) -> None:  # noqa: F811
    s = farming(sim_env, "end_at here\nfarm minutes=1\ngem_maker", team_hand_over=True, team_hand_to=["Bob"]).go()
    assert "set it up first" in s.reason, s.reason
    assert asked == ["hand_over"]


@pytest.mark.parametrize("kind", ["errand", "tool"])
def test_a_tool_that_stops_itself_hands_nothing_over(sim_env: Callable[..., simgame.SimGame],
                                                     asked: list[str], kind: str) -> None:  # noqa: F811
    s = farming(sim_env, "end_at here\ngem_maker", kind, team_hand_over=True, team_hand_to=["Bob"]).go()
    assert "set it up first" in s.reason, s.reason
    assert asked == []


def test_a_script_with_no_farm_line_hands_nothing_over(sim_env: Callable[..., simgame.SimGame],
                                                       asked: list[str]) -> None:  # noqa: F811
    farming(sim_env, "end_at here\nwait 1", "script", team_hand_over=True, team_hand_to=["Bob"]).go()
    assert asked == []


def test_manage_team_still_manages_in_a_script_that_farms_nothing(sim_env: Callable[..., simgame.SimGame],
                                                                 asked: list[str]) -> None:  # noqa: F811
    farming(sim_env, "end_at here\nmanage_team", "script").go()
    assert asked == ["stay"]


def test_a_dungeon_line_is_a_farming_run() -> None:
    main, subs, _stop = parse("dungeon")
    assert triggers.farms(main, subs)


# ---------------------------------------------------------------- Check only
@pytest.mark.parametrize("text, expected", [
    ("chores check", True),
    ("end_at here\nmarket buy item=Arnebia count=1 max=10 check", True),
    ("dungeon check", True),
    ("chores check\ngather check", True),
    ("chores", False),
    ("chores check\nchores", False),
    ("end_at here", False),
    ("", False),
    ("wait 1", False),
])
def test_what_is_a_check_only_run(text: str, expected: bool) -> None:
    assert triggers.only_checks(*parse(text)) is expected


def with_stone(s: simgame.Soak) -> simgame.Soak:
    s.game.world.bag["Hearthstone"] = 3
    return s


def test_a_check_stopped_half_way_spends_no_stone(sim_env: Callable[..., simgame.SimGame]) -> None:
    s = with_stone(errand(sim_env, "gem_maker check\n")).go()        # not set up: the run stops itself
    assert "set it up first" in s.reason and moved(s) == [] and s.game.world.bag["Hearthstone"] == 3, s.reason


def test_a_dungeon_check_in_a_field_stays(sim_env: Callable[..., simgame.SimGame]) -> None:
    s = with_stone(errand(sim_env, "dungeon check\n")).go()
    assert moved(s) == [] and s.game.world.bag["Hearthstone"] == 3, list(s.lines)[-10:]


def test_a_job_that_did_not_move_the_character_leaves_it_there(sim_env: Callable[..., simgame.SimGame]) -> None:
    s = with_stone(errand(sim_env, "chores\n"))
    cell = (s.game.world.x, s.game.world.y)
    s.go()
    assert moved(s) == [] and s.game.world.bag["Hearthstone"] == 3, list(s.lines)[-10:]
    assert (s.game.world.x, s.game.world.y) == cell and s.said("didn't move the character")


def test_a_job_that_moved_the_character_still_ends_as_before(sim_env: Callable[..., simgame.SimGame]) -> None:
    # (the box "go home with the hearthstone first", ticked by the player: nothing else in the pretend
    # game leads to a map without monsters)
    s = with_stone(errand(sim_env, "chores\n", end_with_hearthstone=True, end_hearthstone_off=True))
    x, y = s.game.world.x, s.game.world.y
    s.run.text = "walk %d %d\nchores\n" % (x + 8, y)
    s.go()
    assert moved(s), list(s.lines)[-10:]


def test_an_end_at_line_still_has_its_say(sim_env: Callable[..., simgame.SimGame]) -> None:
    s = with_stone(errand(sim_env, "end_at hearthstone\nchores check\n")).go()
    assert s.said("using Hearthstone")


def test_an_end_at_line_never_takes_a_check_out_of_a_dungeon(sim_env: Callable[..., simgame.SimGame],
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    s = with_stone(errand(sim_env, "end_at hearthstone\nchores check\n"))
    monkeypatch.setattr(dungeonhold, "kept", returning("dungeon"))
    s.go()
    assert s.game.world.bag["Hearthstone"] == 3 and s.said("farming it") == []


class Checker(FarmingMixin):
    def __init__(self, start: tuple[int, int, int] | None, mid: int, cell: tuple[int, int], monsters: bool) -> None:
        self.start_place, self.mid, self.cell, self.monsters = start, mid, cell, monsters
        self.did: list[str] = []

    def map_id(self) -> int:
        return self.mid

    def me(self) -> dict[str, Any]:
        return {"x": self.cell[0], "y": self.cell[1]}

    def spawns_at(self, mid: int, cell: tuple[float, float]) -> bool:  # type: ignore[override]
        return self.monsters

    def leave_monsters(self) -> None:
        self.did.append("leave")

    def _finish_off(self) -> None:
        self.did.append("off")


@pytest.mark.parametrize("start, mid, cell, monsters, leaves", [
    ((1, 10, 10), 1, (11, 10), True, False),      # didn't walk: stays where the player left it
    ((1, 10, 10), 1, (90, 10), True, True),       # walked among monsters
    ((1, 10, 10), 2, (10, 10), True, True),       # another map, same square
    ((1, 10, 10), 2, (10, 10), False, False),     # walked to a town
    (None, 1, (10, 10), True, True),              # where it started wasn't read
    (None, 1, (10, 10), False, False),
])
def test_where_a_check_ends(start: tuple[int, int, int] | None, mid: int, cell: tuple[int, int], monsters: bool,
                            leaves: bool) -> None:
    c = Checker(start, mid, cell, monsters)
    c._finish_check()  # pyright: ignore[reportPrivateUsage]
    assert c.did == (["leave", "off"] if leaves else ["off"])


@pytest.mark.parametrize("kind", ["dungeon", "wedding"])
def test_a_check_that_would_have_to_leave_a_dungeon_stops_there(monkeypatch: pytest.MonkeyPatch, kind: str) -> None:
    monkeypatch.setattr(dungeonhold, "kept", returning(kind))

    class B:
        check_only = True
        held_inside = False

        def farm(self, *_a: object, **_kw: object) -> None:
            pytest.fail("a check farmed the dungeon")
    b = B()
    with pytest.raises(Stopped) as stopped:
        dungeonhold.hold(as_bot(b), 1503, 1041)
    assert stopped.value.stay and stopped.value.final and b.held_inside
    assert ("gift" if kind == "wedding" else "Check only") in str(stopped.value)


def test_every_tool_with_a_check_only_is_read_as_one() -> None:
    """The line Tools, ... , Check only runs (gui/mainparts/editing.py: the command and " check")."""
    for job in activities.ACTIVITIES:
        if job.checks:
            assert triggers.only_checks(*parse(job.key + " check\n")), job.key


# ---------------------------------------------------------------- Check only, the rest of the run
def test_a_check_in_a_wedding_hall_still_says_the_gift(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dungeonhold, "kept", returning("wedding"))

    class B:
        check_only = True
        held_inside = False
    with pytest.raises(Stopped) as stopped:
        dungeonhold.hold(as_bot(B()), 1503, 1041)
    assert "gift" in str(stopped.value) and stopped.value.final


def test_a_dungeon_check_script_hands_nothing_over(sim_env: Callable[..., simgame.SimGame],
                                                   asked: list[str]) -> None:  # noqa: F811
    farming(sim_env, "end_at here\ndungeon check", "script", team_hand_over=True, team_hand_to=["Bob"]).go()
    assert asked == []


def test_a_check_script_does_no_real_chores_first(sim_env: Callable[..., simgame.SimGame],
                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[bool] = []

    def run(_b: object, _cfg: object, check_only: bool = False, _only: object = None, **_kw: object) -> list[Any]:
        calls.append(check_only)
        return []
    s = farming(sim_env, "chores check", "script")
    profile = dict(settings.load_profile(simgame.NAME))
    profile["chores"] = dict(chores.DEFAULTS, before_farming=True)
    settings.save_profile(simgame.NAME, profile)
    monkeypatch.setattr(chores, "run", run)
    s.go()
    assert calls == [True]


def test_a_login_line_keeps_a_check_a_check() -> None:
    assert triggers.only_checks(*parse("login Hero\nchores check"))
