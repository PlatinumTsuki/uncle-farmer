"""The no-kill watchdog on a map with a danger zone: with its warnings it also says "the only monsters
left are in {zone}" when every monster in sight that the farm could otherwise fight stands in a zone
we keep out of (zonefarm.only_inside). The real bot on the real maps of the pretend game."""

# pyright: reportPrivateUsage=false
from __future__ import annotations

import math
import os
import threading
from collections.abc import Callable
from typing import Any

import pytest

import simgame
from conftest import returning
from unclefarmer import atlas, dangerzones, paths, settings
from unclefarmer.engine import hazards, zonefarm
from unclefarmer.engine.bot import Bot
from unclefarmer.engine.botparts.base import Stopped
from unclefarmer.link import AgentLink

SWAMP, LAVA, FIRE = 5281, 5242, 5881
Said = list[tuple[str, bool]]
SWAMP_LINE = "the only monsters left are in Poison Swamp"
# map -> (where we stand on safe ground, a spot deep in its zone that nothing there reaches)
SPOTS = {SWAMP: ((56.0, 212.0), (28.0, 212.0)), LAVA: ((40.0, 83.0), (45.0, 89.0)),
         FIRE: ((120.0, 291.0), (110.0, 291.0))}
DEEP = ("Sim Wolf", 28.0, 212.0)          # in the swamp, 21 cells from the nearest safe one
OUTSIDE = ("Red Ant", 64.0, 212.0)        # on safe ground, too far to strike us
EDGE = ("Sim Wolf", 47.0, 212.0)          # in the swamp's last row: hit from safe ground


def _game(sim_env: Callable[..., simgame.SimGame], mid: int, monsters: list[tuple[str, float, float]],
          **profile: Any) -> tuple[simgame.SimGame, Bot, Said]:
    """The bot on safe ground beside the zone, the monsters where the test puts them (ids from -200,
    each staying put)."""
    game = sim_env(map_id=mid, monsters=0)
    w = game.world
    w.x, w.y = SPOTS[mid][0]
    for i, (name, x, y) in enumerate(monsters):
        m = simgame.Monster(-200 - i, x, y, (x, y, x, y), 55)
        m.name = name
        w.monsters[m.id] = m
    said: Said = []

    def log(line: str, speak: bool = False) -> None:
        said.append((line, speak))
    p = dict(settings.PROFILE_DEFAULTS, attack_range=2, **profile)
    bot = Bot(AgentLink(pid=os.getpid(), run_dir=paths.AGENT_RUN), p, log, threading.Event(), clock=game.clock)
    return game, bot, said


def _asked(bot: Bot, *, only: str = "", skip: str = "", area: tuple[float, float, float, float] | None = None,
           avoid: tuple[tuple[float, float, float, float], ...] = ()) -> str | None:
    bot.farm_filter = (area, only, skip, list(avoid))
    return zonefarm.only_inside(bot, bot.snap())


def test_the_zone_s_monster_by_a_demonized_elite_asks_for_no_visit(
        sim_env: Callable[..., simgame.SimGame]) -> None:
    """With "skip demonized elites" ticked, the farm goes in for no monster targets() leaves alone."""
    _game_, bot, _said = _game(sim_env, SWAMP, [DEEP, ("Demonized Red Ant", 64.0, 212.0)],
                               skip_demonized_elites=True)
    bot.farm_filter = (None, "", "", [])
    zone = dangerzones.for_map(SWAMP)[0]
    assert not zonefarm._find_prey(bot, bot.snap(), zone)
    bot.p["skip_demonized_elites"] = False
    assert zonefarm._find_prey(bot, bot.snap(), zone)


@pytest.mark.parametrize("mid", [SWAMP, LAVA, FIRE])
def test_monsters_only_deep_in_a_zone_name_it(sim_env: Callable[..., simgame.SimGame], mid: int) -> None:
    _game_, bot, _said = _game(sim_env, mid, [("Sim Wolf", *SPOTS[mid][1])])
    assert atlas.model(mid).in_zone(*SPOTS[mid][1]) is not None
    assert bot.targets(bot.snap()) == []                      # nothing reaches it from safe ground
    assert _asked(bot) == dangerzones.for_map(mid)[0].name


@pytest.mark.parametrize("monsters,named", [
    ([DEEP, OUTSIDE], False),             # one outside is left to fight
    ([OUTSIDE], False),
    ([], False),                          # nothing at all: nothing "left" anywhere
    ([DEEP, EDGE], True),                 # hit from safe ground, it stands in the swamp all the same
    ([EDGE], True),
])
def test_every_monster_to_fight_must_stand_in_it(sim_env: Callable[..., simgame.SimGame],
                                                 monsters: list[tuple[str, float, float]], named: bool) -> None:
    _game_, bot, _said = _game(sim_env, SWAMP, monsters)
    assert _asked(bot) == ("Poison Swamp" if named else None)


@pytest.mark.parametrize("rules,named", [
    ({}, False),                                          # the ant outside counts
    ({"only": "Sim Wolf"}, True),                         # only-these-names: the ant isn't fought
    ({"only": "Red Ant"}, False),                         # ... the ant is the one to fight
    ({"only": "Dragon"}, False),                          # none of these is one to fight
    ({"skip": "Red Ant"}, True),
    ({"skip": "Sim Wolf|Red Ant"}, False),
    ({"area": (0.0, 180.0, 48.0, 240.0)}, True),          # the ant is outside the farm's area
    ({"avoid": ((60.0, 208.0, 68.0, 216.0),)}, True),     # ... or in a zone the plan keeps out of
])
def test_the_farms_own_filters_apply(sim_env: Callable[..., simgame.SimGame], rules: dict[str, Any],
                                     named: bool) -> None:
    _game_, bot, _said = _game(sim_env, SWAMP, [DEEP, OUTSIDE])
    assert _asked(bot, **rules) == ("Poison Swamp" if named else None)


def test_a_no_go_circle_and_a_demonized_elite_are_left_out(sim_env: Callable[..., simgame.SimGame]) -> None:
    _game_, bot, _said = _game(sim_env, SWAMP, [DEEP, OUTSIDE])
    bot.spot_no_go = [(64.0, 212.0, 3.0)]
    assert _asked(bot) == "Poison Swamp"
    # an elite the player leaves alone, far from the swamp's monster: left out itself
    _game_, bot, _said = _game(sim_env, SWAMP, [DEEP, ("Demonized Red Ant", 64.0, 240.0)],
                               skip_demonized_elites=True)
    assert _asked(bot) == "Poison Swamp"
    # ... and close to it, the swamp's monster is left too (targets() keeps clear of an elite):
    # nothing is one to fight
    _game_, bot, _said = _game(sim_env, SWAMP, [DEEP, ("Demonized Red Ant", 64.0, 212.0)],
                               skip_demonized_elites=True)
    assert _asked(bot) is None


def test_one_left_alone_for_now_outside_is_not_one_to_fight(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch) -> None:
    _game_, bot, _said = _game(sim_env, SWAMP, [DEEP, OUTSIDE])
    ant = -201
    assert _asked(bot) is None
    bot.skip[ant] = bot.clock.time() + 100.0            # left alone for now: targets() leaves it too
    assert _asked(bot) == "Poison Swamp"
    bot.__dict__["zone_held"] = {ant: bot.skip[ant]}    # left only for being behind the swamp...
    monkeypatch.setattr(hazards, "blocks_walk", returning(True))
    assert _asked(bot) is None                          # ... it is still there, and not in it
    bot.__dict__["zone_held"] = {}
    monkeypatch.setattr(bot, "attackers", lambda: {ant})         # it strikes us: fought whatever was held
    assert _asked(bot) is None


@pytest.mark.parametrize("why", ["skip", "behind zone", "unselectable"])
def test_one_in_the_zone_counts_whatever_is_held_against_it(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch, why: str) -> None:
    """The farm tried it from the edge and set it aside for a moment: it still stands in the swamp."""
    _game_, bot, _said = _game(sim_env, SWAMP, [EDGE])
    edge, until = -200, bot.clock.time() + 100.0
    bot.skip[edge] = until
    if why == "behind zone":
        bot.__dict__["zone_held"] = {edge: until}
        monkeypatch.setattr(hazards, "blocks_walk", returning(True))
    elif why == "unselectable":
        bot.__dict__["unselectable"] = {edge: (1, (47.0, 212.0), until)}
    assert bot.targets(bot.snap()) == []                 # the farm leaves it for now
    assert _asked(bot) == "Poison Swamp"
    assert bot.skip == {edge: until}                     # asking lifted nothing
    bot.skip_names[(SWAMP, "sim wolf")] = until          # a kind that can't be attacked: none to fight
    assert _asked(bot) is None


@pytest.mark.parametrize("state", [hazards.OUT, hazards.WANT, hazards.RECHARGE])
def test_while_we_keep_out_waiting_too(sim_env: Callable[..., simgame.SimGame], state: str) -> None:
    _game_, bot, _said = _game(sim_env, SWAMP, [DEEP], hazard_farm=True)
    bot.zone.state = state
    assert _asked(bot) == "Poison Swamp"


@pytest.mark.parametrize("state", [hazards.IN, hazards.LEAVING])
def test_not_while_the_zone_is_open_to_us(sim_env: Callable[..., simgame.SimGame], state: str) -> None:
    _game_, bot, _said = _game(sim_env, SWAMP, [DEEP], hazard_farm=True)
    st = bot.zone
    st.state, st.how, st.mid, st.kind, st.name = state, "talent", SWAMP, dangerzones.POISON, "Poison Swamp"
    assert _asked(bot) is None


def test_unreadable_entries_and_the_dead_are_no_monsters(sim_env: Callable[..., simgame.SimGame]) -> None:
    _game_, bot, _said = _game(sim_env, SWAMP, [DEEP])
    bot.farm_filter = (None, "", "", [])
    snap = bot.snap()
    snap["entities"] += [
        {"id": -900, "kind": "monster", "name": "No Place", "hp": 100, "maxhp": 100},
        {"id": -901, "kind": "monster", "name": "Red Ant", "hp": 0, "maxhp": 100, "x": 64.0, "y": 212.0},
        {"id": -902, "kind": "monster", "name": "Red Ant", "hp": 100, "maxhp": 20_000_000,
         "x": 64.0, "y": 212.0},                                              # a town NPC
        {"id": -903, "kind": "monster", "name": "Red Ant", "hp": 100, "maxhp": 100, "x": math.nan, "y": 212.0},
    ]
    assert zonefarm.only_inside(bot, snap) == "Poison Swamp"


def test_asking_changes_nothing_the_farm_keeps(sim_env: Callable[..., simgame.SimGame]) -> None:
    _game_, bot, _said = _game(sim_env, SWAMP, [DEEP, OUTSIDE])
    bot.targets(bot.snap(), skip="Sim Wolf")             # the loop's own look
    kept = (dict(bot.left_out), dict(bot.walk_steps), dict(bot.mob_names), dict(bot.skip), dict(bot.skip_names),
            set(bot.contested), list(bot.no_way_at))
    assert _asked(bot, only="Sim Wolf") == "Poison Swamp"
    assert (dict(bot.left_out), dict(bot.walk_steps), dict(bot.mob_names), dict(bot.skip), dict(bot.skip_names),
            set(bot.contested), list(bot.no_way_at)) == kept


def test_a_zone_the_map_could_not_close_is_not_kept_out_of(sim_env: Callable[..., simgame.SimGame],
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    _game_, bot, _said = _game(sim_env, SWAMP, [DEEP])
    monkeypatch.setattr(atlas.model(SWAMP), "zone_cut", True)
    assert _asked(bot) is None


def test_nothing_is_looked_at_on_a_map_without_zones(sim_env: Callable[..., simgame.SimGame],
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    game = sim_env(map_id=1503, monsters=3)
    bot = Bot(AgentLink(pid=os.getpid(), run_dir=paths.AGENT_RUN), dict(settings.PROFILE_DEFAULTS),
              lambda _line, speak=False: None, threading.Event(), clock=game.clock)
    snap = bot.snap()

    def no(*_a: Any, **_k: Any) -> list[dict[str, Any]]:
        raise AssertionError("looked at")
    monkeypatch.setattr(bot, "targets", no)
    assert zonefarm.only_inside(bot, snap) is None


def test_a_farm_with_monsters_only_in_the_swamp_says_so_with_each_warning(
        sim_env: Callable[..., simgame.SimGame]) -> None:
    """A whole farm, the box unticked: both retries, then the stop, each with the zone's line."""
    _game_, bot, said = _game(sim_env, SWAMP, [DEEP, ("Sim Wolf", 30.0, 205.0), ("Sim Wolf", 30.0, 219.0)],
                              no_kill_minutes=3)
    bot.end_place = ("here",)
    with pytest.raises(Stopped):
        bot.farm(SWAMP, area=(20.0, 200.0, 64.0, 224.0), minutes=20)    # within sight of the swamp
    spoken = [line for line, speak in said if speak]
    warnings = [i for i, line in enumerate(spoken) if line.startswith("no kill for")]
    assert [spoken[i] for i in warnings] == ["no kill for 3 minutes - trying another part of the map",
                                             "no kill for 6 minutes - trying another part of the map",
                                             "no kill for 9 minutes - stopping the run"]
    assert [spoken[i + 1] for i in warnings] == [SWAMP_LINE] * 3
    assert spoken.count(SWAMP_LINE) == 3
