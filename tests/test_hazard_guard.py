# pyright: reportPrivateUsage=false
"""The position guard of the danger zones (engine/hazards): a character that finds itself in one
walks out at once (the hearthstone when walking doesn't do it), nothing moves after the player's
Stop, a death there never brings it back on the spot, and a big hit nobody cast near an edge moves
it further off.

The walking tests run the real bot on the real map of a pretend game that, like the real one, lets
the character walk in the zone."""

from __future__ import annotations

import copy
import gettext
import math
import os
import random
import re
import threading
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

import simgame
from conftest import Clock, as_bot, raising_with, returning
from unclefarmer import atlas, atlaslib, catalog, dangerzones, paths, settings, travel
from unclefarmer.engine import (beasts, chain, chores, crafting, follow, hazards, hunter, medals, picking, repair,
                                runner, talents, triggers, xpcard)
from unclefarmer.engine.bot import Bot
from unclefarmer.engine.botparts import fighting
from unclefarmer.engine.botparts.base import (RESPAWN, GameBroken, GameLost, Respawned, Stopped,
                                              WrongCharacter)
from unclefarmer.engine.botparts.farming import FarmingMixin
from unclefarmer.engine.botparts.fighting import FightingMixin
from unclefarmer.engine.botparts.health import HealthMixin
from unclefarmer.engine.botparts.parts import EndPlace
from unclefarmer.engine.botparts.walking import WalkingMixin
from unclefarmer.engine.runner import Run
from unclefarmer.engine.script import Runner
from unclefarmer.i18n import label_name
from unclefarmer.link import AgentError, AgentLink

SWAMP, LAVA, FIRE = 5281, 5242, 5881
Said = list[tuple[str, bool]]


# ------------------------------------------------------------------ the real bot on the real map

def _game(sim_env: Callable[..., simgame.SimGame], mid: int, x: float, y: float,
          monsters: int = 0) -> tuple[simgame.SimGame, Bot, Said]:
    game = sim_env(map_id=mid, monsters=monsters)
    kind = dangerzones.for_map(mid)[0].kind
    game.world.model = atlas.open_model(mid, frozenset({kind}))     # the real game lets you walk in it
    game.world.x, game.world.y = float(x), float(y)
    said: Said = []

    def log(line: str, speak: bool = False) -> None:
        said.append((line, speak))
    profile = dict(settings.PROFILE_DEFAULTS, use_travel_items=True)       # (the stones box: the stone may be used)
    bot = Bot(AgentLink(pid=os.getpid(), run_dir=paths.AGENT_RUN), profile, log, threading.Event(), clock=game.clock)
    return game, bot, said


def _in_zone(mid: int, x: float, y: float) -> bool:
    return atlas.model(mid).in_zone(x, y) is not None


def _spoken(said: Said, start: str) -> list[str]:
    return [line for line, speak in said if speak and line.startswith(start)]


@pytest.mark.parametrize("mid,x,y", [(SWAMP, 28, 212), (SWAMP, 9, 193), (SWAMP, 46, 230), (SWAMP, 28, 196),
                                     (FIRE, 110, 290), (LAVA, 30, 150)])
def test_a_character_in_a_zone_walks_out(sim_env: Callable[..., simgame.SimGame], mid: int, x: float,
                                         y: float) -> None:
    game, bot, said = _game(sim_env, mid, x, y)
    assert _in_zone(mid, x, y) and hazards.leave(bot)
    closed = atlas.model(mid)
    cell = (int(game.world.x + 0.5), int(game.world.y + 0.5))
    assert closed.ok(*cell) and not _in_zone(mid, game.world.x, game.world.y)
    name = dangerzones.for_map(mid)[0].name
    assert _spoken(said, "in %s - leaving it" % name) and _spoken(said, "out of %s" % name)
    assert not game.held_keys()


def test_a_farm_started_in_the_swamp_leaves_it_first_and_stays_out(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, SWAMP, 40, 212)
    seen: list[tuple[float, float]] = []
    for n in range(1, 200):
        game.at.append((game.clock.time() + 0.5 * n, lambda: seen.append((game.world.x, game.world.y))))
    bot.farm(SWAMP, minutes=1)
    out = next(i for i, p in enumerate(seen) if not _in_zone(SWAMP, *p))
    assert out < 30 and not any(_in_zone(SWAMP, *p) for p in seen[out:])
    assert _spoken(said, "Poison Swamp on Margit Rainforest") and _spoken(said, "in Poison Swamp - leaving it")
    assert not _in_zone(SWAMP, game.world.x, game.world.y)


def test_a_walk_that_starts_in_the_swamp_leaves_it_then_goes_on(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, SWAMP, 40, 212)
    assert bot.walk_to((60, 212)) == "arrived"
    assert abs(game.world.x - 60) <= 1 and abs(game.world.y - 212) <= 1
    assert _spoken(said, "out of Poison Swamp")


def test_a_trip_starting_in_the_swamp_leaves_it_first(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, SWAMP, 12, 200)
    bot.travel(SWAMP)
    assert not _in_zone(SWAMP, game.world.x, game.world.y) and _spoken(said, "out of Poison Swamp")


def test_the_players_stop_moves_nothing_more(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, SWAMP, 28, 212)
    game.at.append((game.clock.time() + 2.0, bot.stop_event.set))       # (about 20 steps to the edge)
    with pytest.raises(Stopped):
        hazards.leave(bot)
    assert _in_zone(SWAMP, game.world.x, game.world.y) and not game.held_keys()
    assert _spoken(said, "stopped inside Poison Swamp: leave it yourself")
    hazards.stopped(bot)                                                  # said once
    assert len(_spoken(said, "stopped inside")) == 1
    assert not bot.zone.leaving


def test_a_stop_outside_a_zone_says_nothing(sim_env: Callable[..., simgame.SimGame]) -> None:
    _game_, bot, said = _game(sim_env, SWAMP, 60, 212)
    bot.stop_event.set()                                                  # type: ignore[attr-defined]
    hazards.stopped(bot)
    assert not _spoken(said, "stopped inside")


# ------------------------------------------------------------------ deciding where we are

class Fake:
    """A bot that only has what engine/hazards reads; its walks do nothing unless a test says so."""

    def __init__(self, mid: int, x: float, y: float, clock: Clock | None = None) -> None:
        self.mid, self.pos, self.clock = mid, (x, y), clock or Clock()
        self.zone = hazards.ZoneState()
        self.p = dict(settings.PROFILE_DEFAULTS, use_travel_items=True)     # (the stones box: ticked here)
        self.stop_event = threading.Event()
        self._snap_map_id = mid
        self.lines: Said = []
        self.walked: list[tuple[float, float]] = []
        self.hit_by: set[int] = set()
        self.stone = False
        self.stone_works = False
        self.resumed_at = 0.0
        self.defended = 0

    def defend(self) -> None:
        self.defended += 1              # (a run's end watches a character left in a zone)

    def map_id(self) -> int:
        return self.mid

    def me(self) -> dict[str, Any]:
        return {"x": self.pos[0], "y": self.pos[1], "hp": 1000, "maxhp": 1000}

    def snap(self) -> dict[str, Any]:
        return {"self": self.me(), "map": {"id": self.mid}}

    def attackers(self) -> set[int]:
        return self.hit_by

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append((line, speak))

    def walk_to(self, cell: tuple[float, float], map_change: bool = False, near: Any = None) -> str:
        self.walked.append(cell)
        self.clock.advance(5.0)
        return "stuck"

    def has_hearthstone(self) -> bool:
        return self.stone

    def go_home(self, tries: int = 3) -> bool:
        if self.stone_works:
            self.mid, self.pos = 1041, (100.0, 100.0)
        return self.stone_works


def test_a_way_out_that_fails_ends_the_run_and_is_not_tried_again_at_once() -> None:
    b = Fake(SWAMP, 28, 212)
    with pytest.raises(Stopped) as stop:
        hazards.require_out(as_bot(b))
    assert stop.value.stay and stop.value.final
    assert str(stop.value) == "couldn't get out of Poison Swamp - please take over"
    assert 1 <= len(b.walked) <= hazards.EXIT_TRIES and len(set(b.walked)) == len(b.walked)
    tried = len(b.walked)
    assert hazards.leave(as_bot(b)) is False and len(b.walked) == tried         # (the player's now)
    assert not hazards.must_leave(as_bot(b), b.snap())                           # ... so a fight goes on
    b.clock.advance(hazards.GIVE_UP_FOR + 1)
    assert hazards.leave(as_bot(b)) is False and len(b.walked) == tried         # never walked again
    assert hazards.stuck(as_bot(b), b.snap())
    assert [line for line, speak in b.lines if speak and "please take over" in line] == [str(stop.value)]


def test_a_way_out_that_failed_elsewhere_still_ends_the_farm() -> None:
    b = Fake(SWAMP, 28, 212)
    assert hazards.leave(as_bot(b)) is False                  # (a walk or a fight tried, and went on)
    tried = len(b.walked)
    with pytest.raises(Stopped) as stop:
        hazards.guard(as_bot(b), b.snap())
    assert stop.value.stay and len(b.walked) == tried          # no second try: the player takes over


def test_a_dead_character_is_not_walked_anywhere() -> None:
    b = Fake(SWAMP, 28, 212)
    b.me = lambda: {"x": 28.0, "y": 212.0, "hp": 0, "maxhp": 1000}        # type: ignore[method-assign]
    assert hazards.leave(as_bot(b)) and not hazards.must_leave(as_bot(b), b.snap()) and not b.walked


def test_the_hearthstone_when_walking_fails() -> None:
    b = Fake(SWAMP, 28, 212)
    b.stone = b.stone_works = True
    assert hazards.leave(as_bot(b))
    assert ("couldn't get out of Poison Swamp: using the hearthstone", True) in b.lines and b.mid == 1041


def test_with_the_stones_box_unticked_no_stone_takes_us_out_and_the_stop_says_so() -> None:
    b = Fake(SWAMP, 28, 212)
    b.p["use_travel_items"] = False
    b.stone = b.stone_works = True
    with pytest.raises(Stopped) as stop:
        hazards.require_out(as_bot(b))
    kept = label_name(travel.STONES_BOX)
    assert b.mid == SWAMP and stop.value.stuck_in_zone
    assert str(stop.value) == ("couldn't get out of Poison Swamp - please take over (the hearthstone was not used "
                               "because \"%s\" is unticked)" % kept)
    said = ('the hearthstone was not used to leave Poison Swamp because "%s" is unticked' % kept)
    assert [speak for line, speak in b.lines if line == said] == [True]
    with pytest.raises(Stopped) as again:                       # (the player's now: the same words)
        hazards.require_out(as_bot(b))
    assert str(again.value) == str(stop.value)


def test_leaving_is_spoken_at_most_once_a_minute() -> None:
    b = Fake(SWAMP, 28, 212)
    b.stone = b.stone_works = True
    for _ in range(2):
        b.mid, b.pos = SWAMP, (28.0, 212.0)
        assert hazards.leave(as_bot(b))
        b.clock.advance(5.0)
    spoken = [speak for line, speak in b.lines if line == "in Poison Swamp - leaving it"]
    assert spoken == [True, False]
    assert [speak for line, speak in b.lines if line == "out of Poison Swamp"] == [True, False]


@pytest.mark.parametrize("x,y,inside", [(47.4, 200.0, True), (47.6, 200.0, False), (7.6, 192.4, True),
                                        (20.0, 231.6, False)])
def test_the_position_is_rounded_as_the_game_does(x: float, y: float, inside: bool) -> None:
    b = Fake(SWAMP, x, y)
    assert hazards.must_leave(as_bot(b), b.snap()) is inside


def test_a_map_without_zones_is_not_read() -> None:
    b = Fake(1041, 10, 10)

    def no_reading() -> dict[str, Any]:
        raise AssertionError("read the position on a map without zones")
    b.me = no_reading                                                             # type: ignore[method-assign]
    assert hazards.leave(as_bot(b)) and not hazards.inside(as_bot(b))
    assert not hazards.must_leave(as_bot(b), {"map": {"id": 1041}, "self": {}})


class NoState:
    """The tests' small stand-ins of the bot: no zone state, nothing read."""


def test_a_bot_without_the_state_is_left_alone() -> None:
    b = NoState()
    assert hazards.leave(as_bot(b)) and not hazards.inside(as_bot(b)) and not hazards.leaving(b)
    assert hazards.open_kinds(b) == frozenset() and hazards.died_inside(as_bot(b)) is None
    assert not hazards.in_danger(as_bot(b)) and not hazards.handed_over(b)
    hazards.require_out(as_bot(b))                       # nothing to leave, nothing raised
    hazards.watch_hp(as_bot(b), {"hp": 1})
    hazards.stopped(as_bot(b))
    hazards.announce(as_bot(b), SWAMP)
    hazards.reset(as_bot(b))


# ------------------------------------------------------------------ the big hit nobody cast

def _hp(b: Fake, hp: int) -> None:
    hazards.watch_hp(as_bot(b), {"x": b.pos[0], "y": b.pos[1], "hp": hp, "maxhp": 1000})


def test_a_big_hit_nobody_cast_at_the_edge_moves_us_further_off() -> None:
    b = Fake(SWAMP, 49, 212)                       # two cells beyond the swamp: safe ground
    assert not hazards.must_leave(as_bot(b), b.snap())
    _hp(b, 1000)
    _hp(b, 690)                                    # 31 % gone, no monster casting at us
    assert hazards.must_leave(as_bot(b), b.snap())
    b.stone = b.stone_works = True
    assert hazards.leave(as_bot(b))
    assert ("a big hit no monster cast, close to Poison Swamp - moving away from it", True) in b.lines
    far = b.walked[0]
    assert hazards._distance(atlas.model(SWAMP), int(far[0]), int(far[1])) >= hazards.CLEAR


def test_two_hits_in_a_row_count_together_but_not_far_apart() -> None:
    b = Fake(SWAMP, 49, 212)
    _hp(b, 1000)
    _hp(b, 800)
    b.clock.advance(3.0)
    _hp(b, 650)                                    # 20 % then 15 % within 4 s
    assert hazards.must_leave(as_bot(b), b.snap())
    b = Fake(SWAMP, 49, 212)
    _hp(b, 1000)
    _hp(b, 800)
    b.clock.advance(hazards.SURPRISE_WITHIN + 1)
    _hp(b, 650)
    assert not hazards.must_leave(as_bot(b), b.snap())


@pytest.mark.parametrize("mid,x,y,hit_by", [(SWAMP, 49, 212, {-5}), (SWAMP, 60, 212, set[int]()),
                                            (LAVA, 1, 1, set[int]())])
def test_a_hit_that_means_nothing_here(mid: int, x: float, y: float, hit_by: set[int]) -> None:
    """A monster's cast, far from the zone, or a lake without a margin (its bridges are all close)."""
    if mid == LAVA:
        near = np.argwhere(atlaslib.grown(atlas.model(LAVA).zone, 1) & atlas.model(LAVA).walk)
        y, x = float(near[0][0]), float(near[0][1])
    b = Fake(mid, x, y)
    b.hit_by = hit_by
    _hp(b, 1000)
    _hp(b, 500)
    assert not hazards.must_leave(as_bot(b), b.snap())


def test_the_alarm_fades_and_a_death_forgets_it() -> None:
    b = Fake(SWAMP, 49, 212)
    _hp(b, 1000)
    _hp(b, 600)
    b.clock.advance(hazards.ALARM_FOR + 1)
    assert not hazards.must_leave(as_bot(b), b.snap())
    _hp(b, 200)
    hazards.reset(as_bot(b))
    assert b.zone.alarm == -float("inf") and b.zone.hp is None


# ------------------------------------------------------------------ the way out, the models

@pytest.mark.parametrize("mid,here", [(SWAMP, (28, 212)), (FIRE, (110, 290)), (LAVA, (30, 150))])
def test_the_way_out_is_the_shortest_to_open_ground(mid: int, here: tuple[int, int]) -> None:
    closed = atlas.model(mid)
    opened = atlas.open_model(mid, frozenset({dangerzones.for_map(mid)[0].kind}))
    cell = hazards.exit_cell(closed, opened, here, 1, set())
    assert cell and closed.ok(*cell) and not closed.portal[cell[1], cell[0]]
    assert closed.comp_sizes[closed.comp_of(*cell)] >= atlaslib.HAZARD_PART
    steps = opened.multi_steps([here])
    best = int(steps[cell[1] * opened.W + cell[0]])
    safe = closed.walk & ~closed.portal & ~closed.directional & ~closed.zone
    others = steps.reshape(safe.shape)[safe]
    assert best <= int(others[others >= 0].min()) + 1
    again = hazards.exit_cell(closed, opened, here, 1, {cell})
    assert again and again != cell


def test_the_open_model_is_built_once_and_only_on_a_zone_map() -> None:
    closed = atlas.model(SWAMP)
    opened = atlas.open_model(SWAMP, frozenset({dangerzones.POISON}))
    assert opened is atlas.open_model(SWAMP, frozenset({dangerzones.POISON})) and opened is not closed
    assert opened.walk[212, 28] and not closed.walk[212, 28]
    assert atlas.open_model(SWAMP, frozenset()) is closed
    assert atlas.open_model(1041, frozenset({dangerzones.POISON})) is atlas.model(1041)


def test_the_ground_is_the_closed_map_unless_we_walk_out(monkeypatch: pytest.MonkeyPatch) -> None:
    class Walker(WalkingMixin):
        def __init__(self) -> None:
            self.zone = hazards.ZoneState()
    w = Walker()
    asked: list[int] = []

    def closed(mid: int) -> str:
        asked.append(mid)
        return "closed"
    monkeypatch.setattr(atlas, "model", closed)
    assert w.ground(SWAMP) == "closed" and asked == [SWAMP]
    monkeypatch.undo()
    w.zone.leaving, w.zone.through = dangerzones.POISON, True
    assert w.ground(SWAMP).walk[212, 28]


def test_the_walking_distances_of_the_two_maps_are_kept_apart() -> None:
    class Walker(WalkingMixin):
        def __init__(self) -> None:
            self.zone = hazards.ZoneState()
            self._dists = None
    w = Walker()
    snap = {"self": {"x": 2.0, "y": 212.0}, "map": {"id": SWAMP}}
    monster = {"x": 52.0, "y": 212.0}                                  # across the swamp
    around = w.walk_dist(snap, monster)
    w.zone.leaving, w.zone.through = dangerzones.POISON, True
    assert w.walk_dist(snap, monster) < around                          # straight through it
    w.zone.leaving = None
    assert w.walk_dist(snap, monster) == around


# ------------------------------------------------------------------ death, the farm's own word

@pytest.mark.parametrize("x,zone", [(28, "Poison Swamp"), (48, "Poison Swamp"), (60, None)])
def test_dead_in_a_zone_or_at_its_edge(x: int, zone: str | None) -> None:
    assert hazards.died_inside(as_bot(Fake(SWAMP, x, 212))) == zone


class Dead(HealthMixin):
    """A character dead at (x, 212) of the swamp map, the respawn menu up."""

    MENU = ["back to the City", "Map Respawn", "On-Spot with Resurrection Crystal",
            "Map Respawn with Resurrection Crystal"]

    def __init__(self, x: float, crystals: bool) -> None:
        self.zone = hazards.ZoneState()
        self.p = dict(settings.PROFILE_DEFAULTS, use_resurrection_crystal=crystals)
        self.clock = Clock()
        self.deaths = 0
        self.x, self.alive = x, False
        self.chosen: list[str] = []
        self.lines: Said = []

    def map_id(self) -> int:
        return SWAMP

    def me(self) -> dict[str, Any]:
        return {"x": self.x, "y": 212.0, "hp": 100 if self.alive else 0, "maxhp": 100}

    def let_go(self, k: str | None = None) -> None:
        pass

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append((line, speak))

    def sleep(self, seconds: float) -> None:
        pass

    def dialog(self) -> dict[str, Any]:
        rows = [[{"text": t}] for t in self.MENU]
        return {"open": 0} if self.alive else {"open": 1, "top": {"rows": rows}}

    @staticmethod
    def entry_texts(e: dict[str, Any]) -> list[str]:
        return [e["text"]]

    def find_entry(self, top: dict[str, Any] | None, pattern: str) -> tuple[int, int] | None:
        rows: list[list[dict[str, Any]]] = (top or {}).get("rows", [])
        return next(((r, 0) for r, row in enumerate(rows) if re.search(pattern, row[0]["text"], re.I)), None)

    def choose(self, pattern: str, row: str | None = None, keys: bool = False) -> dict[str, Any] | None:
        self.chosen.append(pattern)
        self.alive = True
        return {}


@pytest.mark.parametrize("x,crystals,how", [
    (28, True, "crystal_map"),      # in the swamp: the map's start with a crystal, never the spot
    (28, False, "city"),            # ... without the crystals, the city as ever
    (60, True, "crystal_spot"),     # away from any zone, the spot as the player chose
])
def test_dead_in_a_zone_everything_but_the_spot(x: int, crystals: bool, how: str) -> None:
    b = Dead(x, crystals)
    with pytest.raises(Respawned):
        b.handle_death()
    assert b.chosen == [RESPAWN[how]]
    assert any(line.startswith("died in Poison Swamp") for line, _speak in b.lines) is (x == 28)


def test_the_spot_is_the_only_choice_taken_away() -> None:
    order = ["crystal_spot", "crystal_map", "city", "map"]
    assert HealthMixin._out_of_zone_order(order) == ["crystal_map", "city", "map"]
    assert HealthMixin._out_of_zone_order(["city", "map"]) == ["city", "map"]
    assert HealthMixin._out_of_zone_order(["crystal_spot", "crystal_map", "map", "city"]) == [
        "crystal_map", "map", "city"]


def test_a_farmed_zone_map_is_said_once_a_run() -> None:
    b = Fake(SWAMP, 60, 212)
    for _ in range(3):
        hazards.announce(as_bot(b), SWAMP)
    hazards.announce(as_bot(b), 1041)
    assert b.lines == [("Poison Swamp on Margit Rainforest is dangerous: the bot stays out of it", True)]


@pytest.mark.parametrize("code", ["fr", "ur"])
@pytest.mark.parametrize("line", [
    "{zone} on {map} is dangerous: the bot stays out of it",
    "in {zone} - leaving it",
    "couldn't get out of {zone}",
    "a big hit no monster cast, close to {zone} - moving away from it",
    "out of {zone}",
    "couldn't get out of {zone}: using the hearthstone",
    "couldn't get out of {zone} - please take over",
    "couldn't get out of {zone} - please take over (the hearthstone was not used because \"{box}\" is unticked)",
    "the hearthstone was not used to leave {zone} because \"{box}\" is unticked",
    "stopped inside {zone}: leave it yourself",
    "died in {zone}: not coming back on the spot",
    "{zone} on {map} couldn't be walled off: the bot can walk into it",
    "{name} is in {zone}: waiting at its edge",
    "I can't come any closer: you are in {zone}.",
    "in a danger zone, out of reach from safe ground",
    "The character chain stopped: {why}",
])
def test_the_new_lines_are_translated(code: str, line: str) -> None:
    t = gettext.translation(catalog.DOMAIN, localedir=paths.LANG, languages=[code])
    got = t.gettext(line)
    assert got != line and all(p in got for p in ("{zone}", "{name}", "{why}", "{map}") if p in line)


# ------------------------------------------------------------------ what the reviews found

def test_a_pause_is_not_counted_against_the_walk_out() -> None:
    b = Fake(SWAMP, 28, 212)

    def paused(cell: tuple[float, float], map_change: bool = False, near: Any = None) -> str:
        b.walked.append(cell)
        b.clock.advance(60.0)                      # a pause of a minute, then the run goes on
        b.resumed_at = b.clock.time()
        return "stuck"
    b.walk_to = paused                                                          # type: ignore[method-assign]
    assert hazards.leave(as_bot(b)) is False and len(b.walked) == hazards.EXIT_TRIES


def test_the_retries_go_elsewhere() -> None:
    b = Fake(SWAMP, 28, 212)
    hazards.leave(as_bot(b))
    cells = [(int(x), int(y)) for x, y in b.walked]
    for i, (x, y) in enumerate(cells):
        for x2, y2 in cells[i + 1:]:
            assert max(abs(x - x2), abs(y - y2)) >= hazards.RETRY_APART


def test_a_failed_way_out_is_said_once() -> None:
    b = Fake(SWAMP, 28, 212)
    assert hazards.leave(as_bot(b)) is False
    assert ("couldn't get out of Poison Swamp", True) in b.lines and hazards.stuck(as_bot(b), b.snap())
    b = Fake(SWAMP, 28, 212)
    with pytest.raises(Stopped) as stop:
        hazards.require_out(as_bot(b))
    assert ("couldn't get out of Poison Swamp", True) not in b.lines            # the run's end says it
    assert stop.value.stuck_in_zone and stop.value.chain_end == "stuck"


def test_the_precaution_never_uses_the_stone_nor_ends_the_run() -> None:
    b = Fake(SWAMP, 49, 212)
    b.stone = b.stone_works = True
    opened: list[frozenset[str]] = []

    def blocked(cell: tuple[float, float], map_change: bool = False, near: Any = None) -> str:
        opened.append(hazards.open_kinds(b))
        b.walked.append(cell)
        return "stuck"
    b.walk_to = blocked                                                          # type: ignore[method-assign]
    _hp(b, 1000)
    _hp(b, 600)
    hazards.require_out(as_bot(b))                          # no stop raised
    assert b.walked and opened and all(k == frozenset() for k in opened)          # never through the zone
    assert b.mid == SWAMP and not any(line.startswith("couldn't get out") for line, _ in b.lines)
    assert not any(line.startswith("out of") for line, _ in b.lines)
    assert not hazards.must_leave(as_bot(b), b.snap())      # taken once


def test_a_zone_that_could_not_be_closed_is_only_said(monkeypatch: pytest.MonkeyPatch) -> None:
    cut = copy.copy(atlas.model(SWAMP))
    cut.zone_cut = True

    def model(mid: int) -> Any:
        return cut
    monkeypatch.setattr(atlas, "model", model)
    b = Fake(SWAMP, 28, 212)
    hazards.announce(as_bot(b), SWAMP)
    assert b.lines == [("Poison Swamp on Margit Rainforest couldn't be walled off: the bot can walk into it", True)]
    assert hazards.leave(as_bot(b)) and not b.walked and not hazards.must_leave(as_bot(b), b.snap())


def _monster(mid: int, x: float, y: float) -> dict[str, Any]:
    return {"id": mid, "kind": "monster", "name": "Red Ant", "hp": 100, "maxhp": 100, "x": x, "y": y}


def test_an_attacker_in_a_zone_out_of_reach_is_left_alone() -> None:
    b = Fake(SWAMP, 49, 212)
    monsters = [_monster(-1, 30.0, 212.0), _monster(-2, 46.0, 212.0), _monster(-3, 60.0, 212.0)]
    snap = {"self": b.me(), "map": {"id": SWAMP}, "entities": monsters}
    danger = hazards.monsters_inside(as_bot(b), snap, monsters)
    assert danger == {-1, -2}
    notes = picking.Notes(now=0.0, hitting=frozenset({-1, -2}), danger=danger)
    reach = {-1: math.inf, -2: 3.0, -3: 11.0}
    got = picking.choose(snap, picking.Rules(boss_keep=0), notes, walk=lambda e, lim: reach[e["id"]],
                         doomed=lambda e, steps: False)
    assert sorted(e["id"] for e in got.targets) == [-3, -2] and got.left == {"danger": 1}


def test_the_follow_attack_is_not_pressed_through_a_zone() -> None:
    b = Fake(SWAMP, 49, 212)
    assert hazards.blocks_walk(as_bot(b), b.snap(), {"x": 42.0, "y": 212.0})
    assert not hazards.blocks_walk(as_bot(b), b.snap(), {"x": 55.0, "y": 212.0})
    assert not hazards.blocks_walk(as_bot(NoState()), b.snap(), {"x": 42.0, "y": 212.0})


def test_the_fight_drops_a_target_the_follow_attack_would_walk_through_a_zone_to() -> None:
    class Fighter(Fake):
        _hold_behind_zone = FightingMixin._hold_behind_zone

        def __init__(self) -> None:
            super().__init__(SWAMP, 49, 212)
            self.why: list[str] = []

        def downed(self, mid: int, since: float) -> bool:
            return False

        def leave(self, mid: int, why: str) -> float:   # type: ignore[override]  (FightingMixin.leave)
            self.why.append(why)
            return 5.0

    class Look:
        mid, start, dist, rng, sb = -1, 0.0, 7.0, 3.0, None
        press_block: str | None = None

        def __init__(self, bot: Fighter) -> None:
            self.position_at = bot.clock.time()
            self.m = self.seen = _monster(-1, 42.0, 212.0)
            self.snap = bot.snap()
    b = Fighter()
    f = Look(b)
    assert FightingMixin.fight_can_press(as_bot(b), f, follow=True) is False      # type: ignore[arg-type]
    assert f.press_block == "return" and b.why == ["behind zone"]
    assert b.__dict__["zone_held"] == {-1: 5.0}            # held, while it stays behind the zone


class Follower(Fake):
    def __init__(self, x: float, y: float) -> None:
        super().__init__(SWAMP, x, y)
        self.agent_version, self.in_fight, self.p = 25, False, dict(settings.PROFILE_DEFAULTS)
        self.keys: list[str] = []
        self.sleeps: list[float] = []
        self.entities: list[dict[str, Any]] = []

    def check(self) -> None:
        pass

    def snap(self) -> dict[str, Any]:
        return {"self": self.me(), "map": {"id": self.mid}, "entities": self.entities}

    def key(self, k: str) -> None:
        self.keys.append(k)

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)


def test_a_followed_player_in_a_zone_is_waited_for_at_its_edge() -> None:
    b = Follower(60, 212)
    them = {"x": 30.0, "y": 212.0}
    for _ in range(2):
        assert follow._waits_at_zone_edge(as_bot(b), "Friend", b.snap(), b.me(), them, 3)
    assert b.walked and not hazards.zone_name_at(SWAMP, *b.walked[0])
    assert [line for line, speak in b.lines if speak] == ["Friend is in Poison Swamp: waiting at its edge"]
    assert not follow._waits_at_zone_edge(as_bot(b), "Friend", b.snap(), b.me(), {"x": 70.0, "y": 212.0}, 3)
    assert b.zone.beside is None


def test_no_teleport_to_a_player_in_a_zone() -> None:
    b = Follower(200, 212)
    assert follow.teleport(as_bot(b), "Friend", {"x": 30.0, "y": 212.0}) is False and not b.keys


def test_come_answers_from_the_edge_of_a_zone() -> None:
    b = Follower(60, 212)
    b.entities = [{"kind": "player", "id": 2000, "name": "Friend", "x": 30.0, "y": 212.0}]

    def arrive(cell: tuple[float, float], map_change: bool = False, near: Any = None) -> str:
        b.walked.append(cell)
        b.pos = (float(cell[0]), float(cell[1]))
        return "arrived"
    b.walk_to = arrive                                       # type: ignore[method-assign]
    assert follow.come_to(as_bot(b), "Friend") == "I can't come any closer: you are in Poison Swamp."
    assert b.walked and not hazards.zone_name_at(SWAMP, *b.walked[-1])


def test_the_panic_rules_wait_for_the_walk_out() -> None:
    class Hurt(HealthMixin):
        def __init__(self) -> None:
            self.zone = hazards.ZoneState()
            self.p = dict(settings.PROFILE_DEFAULTS, stop_on_panic=True, panic_below=50, panic_after=0)
            self.low_since = 1.0

        def may_flee(self) -> bool:
            return False
    b = Hurt()
    b.zone.leaving = dangerzones.POISON
    b._check_panic(10.0, 100.0)
    b.zone.leaving = None
    with pytest.raises(Stopped):
        b._check_panic(10.0, 200.0)


def test_a_queued_message_waits_until_out(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, _said = _game(sim_env, SWAMP, 40, 212)
    ran: list[tuple[bool, bool]] = []
    bot.requests.put(lambda b: ran.append((hazards.leaving(b), _in_zone(SWAMP, game.world.x, game.world.y))))
    assert hazards.leave(bot)
    bot.look_after()
    assert ran == [(False, False)]


def test_a_character_chain_stops_for_a_character_stuck_in_a_zone() -> None:
    row = chain.Row("Hero", "plan", "Ant hill")
    st = chain.State(1, [row])
    st.current = row
    assert chain.after_run(st, stopped=False, ended_by_itself=False, game_lost=False, spare=None,
                           end_kind="stuck") == "stop"


def _stuck_stop() -> Stopped:
    stop = Stopped("couldn't get out", final=True)
    stop.stuck_in_zone = True
    return stop


def test_the_way_to_the_end_place_does_not_go_elsewhere_from_a_zone() -> None:
    failed: list[Stopped] = []

    class Finisher(FarmingMixin):
        def __init__(self) -> None:
            self.end_place: EndPlace = ("place", 1041, [10.0, 10.0])
            self.stop_event = threading.Event()

        def _out_of_the_dungeon_first(self) -> None:
            pass

        def map_id(self) -> int:
            return SWAMP

        def me(self) -> dict[str, Any]:
            return {"x": 28.0, "y": 212.0}

        def log(self, line: str, speak: bool = False) -> None:
            pass

        def travel(self, dst: int | str, cell: tuple[float, float] | None = None) -> None:
            raise _stuck_stop()

        def _way_failed(self, why: Stopped) -> None:
            failed.append(why)
    with pytest.raises(Stopped):
        Finisher()._finish_at()
    assert not failed


def test_the_way_back_to_a_gang_base_does_not_swallow_it(monkeypatch: pytest.MonkeyPatch) -> None:
    def hall(b: Any) -> None:
        raise _stuck_stop()

    def yes(*_a: Any) -> bool:
        return True
    monkeypatch.setattr(crafting, "gang_map", yes)
    monkeypatch.setattr(chores, "_in_the_hall", yes)
    monkeypatch.setattr(chores, "inner_hall", hall)
    b = Fake(SWAMP, 28, 212)
    with pytest.raises(Stopped):
        chores.back_to_gang_base(as_bot(b), 1041, (1, 1), None)


# ------------------------------------------------------------------ what the second review found

@pytest.mark.parametrize("x,killed", [(48.0, True), (40.0, False)])
def test_a_follow_attacker_at_the_edge_never_walks_in_nor_spins(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch, x: float, killed: bool) -> None:
    """A melee character (its attack keys walk it to the target) and a monster that stays at the edge
    of the swamp, or deep in it: killed from outside, or left alone - never followed in, never picked
    again and again without a press."""
    game, bot, _said = _game(sim_env, SWAMP, 58, 212)
    bot.p["attack_style"] = "follow"
    bot.agent_version, bot.agent_act = 99, True          # (targets selected by id, as the runner sets it)
    world = game.world

    def still(m: simgame.Monster, now: float, dt: float) -> None:
        pass
    monkeypatch.setattr(world, "_monster", still)
    world.monsters[-101] = simgame.Monster(-101, x, 212.0, (0.0, 0.0, 400.0, 400.0), 60)
    seen: list[tuple[float, float]] = []
    for n in range(1, 600):
        game.at.append((game.clock.time() + 0.2 * n, lambda: seen.append((world.x, world.y))))
    mob = next(e for e in bot.snap()["entities"] if e["id"] == -101)
    bot.set_modes()
    start = game.clock.time()
    bot.fight(mob)
    assert game.clock.time() - start < 60.0
    assert not any(_in_zone(SWAMP, *p) for p in seen)
    monster = world.monsters.get(-101)
    if killed:
        assert monster is None or monster.hp <= 0
    else:
        assert monster is not None and monster.hp == monster.maxhp
        assert bot.__dict__["zone_held"][-101] > bot.clock.time()             # held, behind the zone


def test_the_approach_counts_reach_past_our_own_only_on_an_open_way() -> None:
    class Way(Fake):
        def clear_shot(self, me: dict[str, Any], mob: dict[str, Any], mid: int | None = None) -> bool:
            return True
    b = Way(SWAMP, 49, 212)
    approach = fighting._Approach.__new__(fighting._Approach)
    approach.b, approach.rng, approach.here = as_bot(b), 3.0, SWAMP     # type: ignore[assignment]
    assert approach.reachable(b.me(), {"x": 47.6, "y": 212.0}, 12.0)     # within our own reach
    assert not approach.reachable(b.me(), {"x": 40.0, "y": 212.0}, 12.0)  # the walk would cross it
    assert approach.reachable(b.me(), {"x": 55.0, "y": 212.0}, 12.0)


def test_a_shot_passes_over_the_swamp_but_not_over_lava() -> None:
    class Shooter:
        def map_id(self) -> int:
            return SWAMP
    swamp = FightingMixin.clear_shot(as_bot(Shooter()), {"x": 56.0, "y": 212.0}, {"x": 44.0, "y": 212.0}, SWAMP)
    assert swamp
    assert hazards.seen_over(atlas.model(SWAMP)) is not None and hazards.seen_over(atlas.model(LAVA)) is None
    assert hazards.seen_over(atlas.model(1041)) is None


@pytest.mark.parametrize("x,near", [(48.0, True), (49.0, True), (55.0, False)])
def test_no_leap_next_to_a_zone(x: float, near: bool) -> None:
    assert hazards.lands_by_zone(as_bot(Fake(SWAMP, 58, 212)), {"x": x, "y": 212.0}) is near


def test_no_escape_back_into_a_zone() -> None:
    b = Fake(SWAMP, 52, 212)
    assert hunter.jumps_into_zone(as_bot(b), b.me(), {"x": 54.0, "y": 212.0}, 12.0)      # back into it
    assert not hunter.jumps_into_zone(as_bot(b), b.me(), {"x": 50.0, "y": 212.0}, 12.0)  # away from it
    assert not hunter.jumps_into_zone(as_bot(NoState()), b.me(), {"x": 54.0, "y": 212.0}, 12.0)
    assert hunter.jumps_into_zone(as_bot(b), b.me(), {"x": 52.0, "y": 212.0}, 12.0)      # on our tile: which way?
    town = Fake(1041, 52, 212)                                                            # (a map with no zones)
    assert not hunter.jumps_into_zone(as_bot(town), town.me(), {"x": 52.0, "y": 212.0}, 12.0)


def test_a_walk_pulled_into_a_zone_breaks_off() -> None:
    class Walker(WalkingMixin):
        def __init__(self) -> None:
            self.zone = hazards.ZoneState()
            self.clock = Clock()
            self.walk_target = (SWAMP, (60, 212))

        def map_id(self) -> int:
            return SWAMP

        def hit(self, me: dict[str, Any]) -> bool:
            return False
    w = Walker()
    assert w._walk_broken({"x": 14.0, "y": 212.0, "hp": 100}, 0) == "moved"
    w.zone.gave_up_until = w.clock.time() + 10
    assert w._walk_broken({"x": 14.0, "y": 212.0, "hp": 100}, 0) is None


def test_a_monster_past_the_chase_is_far_not_in_danger() -> None:
    b = Fake(SWAMP, 49, 212)
    monsters = [_monster(-1, 30.0, 212.0)]
    snap = {"self": b.me(), "map": {"id": SWAMP}, "entities": monsters}
    notes = picking.Notes(now=0.0, danger=frozenset({-1}))
    got = picking.choose(snap, picking.Rules(boss_keep=0, limit=10.0), notes,
                         walk=lambda e, lim: math.inf if lim is not None else 30.0, doomed=lambda e, s: False)
    assert got.left == {"far": 1}


def test_following_a_leader_seen_last_inside_a_zone_waits_and_reports_the_loss() -> None:
    b = Follower(60, 212)
    spot = hazards.safe_spot(as_bot(b), 30.0, 212.0, SWAMP)
    b.pos = (float(spot[0]), float(spot[1]))
    assert follow._after_them(as_bot(b), "Friend", SWAMP, b.me(), (SWAMP, 30.0, 212.0)) is None
    assert not b.walked


def test_waiting_for_a_followed_player_is_said_at_most_once_a_minute() -> None:
    b = Follower(60, 212)
    for p in ({"x": 30.0, "y": 212.0}, {"x": 70.0, "y": 212.0}) * 3:
        follow._waits_at_zone_edge(as_bot(b), "Friend", b.snap(), b.me(), p, 3)
        b.clock.advance(5.0)
    assert [speak for line, speak in b.lines if "waiting at its edge" in line] == [True, False, False]


def test_come_goes_on_when_the_player_leaves_the_zone() -> None:
    b = Follower(60, 212)
    friend = {"kind": "player", "id": 2000, "name": "Friend", "x": 30.0, "y": 212.0}
    b.entities = [friend]

    def walk(cell: tuple[float, float], map_change: bool = False, near: Any = None) -> str:
        b.walked.append(cell)
        friend["x"] = 70.0                       # they walk out of the swamp meanwhile
        b.pos = (69.0, 212.0)
        return "arrived"
    b.walk_to = walk                                                             # type: ignore[method-assign]
    assert follow.come_to(as_bot(b), "Friend") == "Here, next to you."


def test_a_stuck_after_step_ends_the_list_and_is_passed_on(monkeypatch: pytest.MonkeyPatch) -> None:
    def rows(p: Any, stage: str) -> list[dict[str, Any]]:
        return [{"enabled": True, "action": "one"}, {"enabled": True, "action": "two"}]

    def stuck(*_a: Any, **_k: Any) -> None:
        raise _stuck_stop()
    monkeypatch.setattr(triggers, "steps", rows)
    monkeypatch.setattr(triggers, "_run_listed", stuck)
    b = Fake(SWAMP, 28, 212)
    b.p = dict(settings.PROFILE_DEFAULTS)                                        # type: ignore[attr-defined]
    with pytest.raises(Stopped):
        triggers.run_stage(as_bot(b), "after", b.log, lambda: False)


def test_a_stuck_character_keeps_on_stop_from_walking_it() -> None:
    ran: list[str] = []

    class Bot_:
        def __init__(self) -> None:
            self.stop_event = threading.Event()

        def log(self, line: str, speak: bool = False) -> None:
            pass
    script = Runner.__new__(Runner)
    script.bot, script.main = as_bot(Bot_()), []

    def block(_nodes: Any) -> None:
        raise _stuck_stop()
    script.block = block                                                         # type: ignore[method-assign]
    script.finish = lambda: ran.append("on_stop")                               # type: ignore[method-assign]
    with pytest.raises(Stopped):
        script.run()
    assert not ran


def test_a_start_inside_a_zone_survives_a_death_on_the_way_out(monkeypatch: pytest.MonkeyPatch) -> None:
    tries: list[int] = []

    def out(bot: Any) -> None:
        tries.append(1)
        if len(tries) == 1:
            raise Respawned()
    monkeypatch.setattr(hazards, "require_out", out)
    hazards.require_out_at_start(as_bot(Fake(SWAMP, 28, 212)))
    assert len(tries) == 2


def test_a_farm_that_ends_in_a_zone_and_cannot_get_out_is_not_finished() -> None:
    b = Fake(SWAMP, 28, 212)
    with pytest.raises(Stopped) as stop, hazards.around_farm(as_bot(b)):
        pass
    assert stop.value.stuck_in_zone and b.zone.handed_over


def test_stop_with_the_game_unreadable_says_nothing() -> None:
    class Gone(Fake):
        def _where(self) -> None:
            raise AgentError("garbled")
    b = Gone(SWAMP, 28, 212)
    b.stop_event.set()
    hazards.stopped(as_bot(b))
    assert not b.lines


def test_out_of_the_zone_a_failed_way_out_is_forgotten() -> None:
    b = Fake(SWAMP, 28, 212)
    assert hazards.leave(as_bot(b)) is False
    tried = len(b.walked)
    b.pos = (60.0, 212.0)                                     # out, by hand
    assert not hazards.must_leave(as_bot(b), b.snap())
    b.pos = (28.0, 212.0)
    assert hazards.must_leave(as_bot(b), b.snap())
    hazards.leave(as_bot(b))
    assert len(b.walked) > tried


# ------------------------------------------------------------------ what the third review found

class Pages:
    """A skill book's two pages, the second one up, keys that walk (follow) and their Alt form."""

    def __init__(self) -> None:
        self.slots = {0: [{"name": "Bash", "key": "y", "still": "alt+y"}],
                      1: [{"name": "Leap Slash", "key": "y", "still": "alt+y"},
                          {"name": "Bash", "key": "h", "still": "alt+h"},
                          {"name": "Holy Light", "key": "u", "still": "alt+u"}]}

    def page(self) -> int:
        return 1


@pytest.mark.parametrize("press,expected", [
    (("h", "Bash"), ("alt+h", "Bash")),                  # the key of the page that is up, not page 1's
    (("shift+u", "Holy Light"), ("shift+u", "Holy Light")),   # a self dispel keeps its Shift
])
def test_a_standing_press_uses_the_page_that_is_up(press: tuple[str, str], expected: tuple[str, str]) -> None:
    assert FightingMixin._standing_press(Pages(), press, True) == expected     # type: ignore[arg-type]
    assert FightingMixin._standing_press(Pages(), press, False) == press        # type: ignore[arg-type]


def test_a_held_monster_is_let_go_once_in_reach_or_the_way_is_open() -> None:
    class Holder(Fake):
        _walk_failed_and_held = FightingMixin._walk_failed_and_held

        def __init__(self) -> None:
            super().__init__(SWAMP, 49, 212)
            self.skip = {-1: 1e12, -2: 1e12}
            self.__dict__["zone_held"] = {-1: 1e12, -2: 1e12}
    b = Holder()
    behind, near = _monster(-1, 40.0, 212.0), _monster(-2, 50.0, 212.0)
    got = b._walk_failed_and_held(b.snap(), [behind, near], 3.0, 0.0)          # type: ignore[misc]
    assert set(got) == {-1} and b.__dict__["zone_held"] == {-1: 1e12} and set(b.skip) == {-1}


def test_no_leap_across_a_zone() -> None:
    b = Fake(SWAMP, 49, 212)
    assert hazards.crosses_zone(as_bot(b), b.me(), {"x": 40.0, "y": 212.0})
    assert not hazards.crosses_zone(as_bot(b), b.me(), {"x": 55.0, "y": 212.0})


@pytest.mark.parametrize("seen", [(27.6, 211.6), (30.0, 212.0)])
def test_following_to_a_point_seen_inside_a_zone_waits_once_there(seen: tuple[float, float]) -> None:
    b = Follower(60, 212)
    spot = hazards.safe_spot(as_bot(b), int(seen[0]), int(seen[1]), SWAMP)
    b.pos = (float(spot[0]), float(spot[1]))
    assert follow._after_them(as_bot(b), "Friend", SWAMP, b.me(), (SWAMP, *seen)) is None
    assert not b.walked


def test_a_walk_never_goes_on_from_a_zone_it_could_not_leave() -> None:
    b = Fake(SWAMP, 28, 212)
    with pytest.raises(Stopped) as stop:
        WalkingMixin._left_map(as_bot(b), SWAMP)
    assert stop.value.stuck_in_zone and b.zone.handed_over


def test_guarding_a_stuck_character_only_keeps_it_alive() -> None:
    class Guarded(Fake):
        def __init__(self) -> None:
            super().__init__(SWAMP, 28, 212)
            self.zone.handed_over = True
            self.fights = 0
            self.watches: list[Any] = []
            self.slept = 0

        def check(self) -> None:
            pass

        def look_after(self, me: dict[str, Any] | None = None) -> dict[str, Any]:
            return me or self.me()

        def fight(self, mob: dict[str, Any]) -> None:
            self.fights += 1

        def sleep(self, seconds: float) -> None:
            self.slept += 1
            self.clock.advance(seconds)
    b = Guarded()
    FightingMixin.defend(as_bot(b), quiet=2.0, limit=5.0)
    assert b.fights == 0 and not b.walked and b.slept >= 9


def test_a_run_still_in_a_zone_once_guarded_is_the_players() -> None:
    run = Run.__new__(Run)
    run.stop_event, run.game_lost, run.other_character = threading.Event(), False, False
    run.end_kind, run.why, run.ended_by_itself = "done", "", True
    b = Fake(SWAMP, 28, 212)
    run._left_in_zone(as_bot(b))
    assert run.end_kind == "stuck" and not run.ended_by_itself and "Poison Swamp" in run.why
    assert b.defended == 1                                  # ... and it is watched where it is


# ------------------------------------------------------------------ what the fourth review found

def _over(end_kind: str = "", said: Said | None = None) -> Run:
    """A run at its end; what it logs goes to said."""
    def note(line: str, speak: bool, run: Run) -> None:
        if said is not None:
            said.append((line[10:], speak))          # (past the time of day)
    run = Run("", "test", 1, note, lambda reason, run: None)
    run.end_kind = end_kind
    return run


class Ending(Fake):
    """What a run's end asks of the bot in the swamp: a game check, a guard and an end place that do
    nothing; a test sets what the walk out does."""

    daily_done = False
    day_pending = False

    def __init__(self, run: Run) -> None:
        super().__init__(SWAMP, 28, 212)
        self.stop_event = run.stop_event
        run.bot = as_bot(self)

    def check_game(self, force: bool = False) -> None:
        pass

    def finish(self) -> None:
        pass

    def _where(self) -> tuple[int, float, float]:
        return self.mid, self.pos[0], self.pos[1]


def _walk_raising(error: BaseException, then: Callable[[], None] = lambda: None) -> Callable[..., str]:
    def walk(cell: tuple[float, float], map_change: bool = False, near: Any = None) -> str:
        then()
        raise error
    return walk


@pytest.mark.parametrize("error", [GameLost("gone", connection=True), WrongCharacter("Bob is logged in"),
                                   GameBroken("frozen"), AgentError("closed"), OSError("reset")])
def test_a_game_lost_on_the_walk_out_is_not_a_run_that_ended_by_itself(error: BaseException) -> None:
    run = _over()
    b = Ending(run)
    b.walk_to = _walk_raising(error)                                           # type: ignore[method-assign]
    run._stopped(Stopped("died 3 times - stopping", final=True))
    assert run.failed and not run.ended_by_itself
    if isinstance(error, WrongCharacter):
        assert run.other_character and not run.game_lost and run.end_kind == "player"
    else:
        assert run.game_lost and not run.other_character


def test_a_chain_stops_when_another_character_takes_the_game_on_the_walk_out() -> None:
    run = _over("done")                                    # its drop time: nothing more today...
    b = Ending(run)
    b.walk_to = _walk_raising(WrongCharacter("Bob is logged in"))              # type: ignore[method-assign]
    done = Stopped("drop time used up")
    done.stay, done.chain_end = True, "done"
    run._stopped(done)
    st = chain.State(1, [chain.Row("Hero", "plan", "Ant hill")])
    st.current = st.rows[0]
    assert chain.after_run(st, False, run.ended_by_itself, run.game_lost, None, run.end_kind) == "stop"


def test_another_character_while_guarding_is_the_players() -> None:
    run = _over("done")
    b = Ending(run)
    b.defend = raising_with(WrongCharacter("Bob is logged in"))                # type: ignore[method-assign]
    run.guard(as_bot(b))
    assert run.other_character and run.end_kind == "player"


@pytest.mark.parametrize("trouble", ["another character", "frozen"])
def test_the_walk_out_at_the_end_notes_a_game_lost_under_it(sim_env: Callable[..., simgame.SimGame],
                                                            monkeypatch: pytest.MonkeyPatch, trouble: str) -> None:
    game, bot, _said = _game(sim_env, SWAMP, 28, 212)
    bot.char_id, bot.agent_version = simgame.ME, 43
    real_me = game.world.me

    def happens() -> None:
        if trouble == "frozen":
            game.world.frozen = True
        else:
            monkeypatch.setattr(game.world, "me", lambda: dict(real_me(), id=simgame.ME + 1, name="Bob"))
    game.at.append((game.clock.time() + 1.0, happens))
    run = _over()
    run._left_in_zone(bot)
    assert run.failed and not game.held_keys()
    assert (run.game_lost, run.other_character) == ((True, False) if trouble == "frozen" else (False, True))


def test_a_walk_out_broken_off_at_the_end_leaves_the_character_to_the_player() -> None:
    said: Said = []
    run = _over(said=said)
    b = Ending(run)
    b.walk_to = _walk_raising(Stopped("key w didn't work", final=True))        # type: ignore[method-assign]
    reason = run._stopped(Stopped("died 3 times - stopping", final=True))
    assert run.end_kind == "stuck" and not run.ended_by_itself and b.zone.handed_over
    assert reason == run.why == "couldn't get out of Poison Swamp - please take over"
    assert ("key w didn't work", True) in said and b.defended == 2       # (the guard, then the watch)


def test_a_walk_out_broken_off_with_the_game_unreadable_is_the_players() -> None:
    run = _over()
    b = Ending(run)

    def unreadable() -> None:
        b.me = raising_with(Stopped("the game can't be read", final=True))     # type: ignore[method-assign]
    b.walk_to = _walk_raising(Stopped("key w didn't work", final=True), unreadable)   # type: ignore[method-assign]
    run._stopped(Stopped("died 3 times - stopping", final=True))
    assert run.end_kind == "stuck" and not run.ended_by_itself and run.why == "the game can't be read"
    assert run.told_why == run.why                  # said when found: the end writes it down only


@pytest.mark.parametrize("kept", [False, True], ids=["no stone", "stone kept by the box"])
@pytest.mark.parametrize("earlier", [None, "died 3 times - stopping"],
                         ids=["handed over on the farm", "handed over at the end"])
def test_the_hand_over_reason_is_spoken_once(monkeypatch: pytest.MonkeyPatch, earlier: str | None,
                                             kept: bool) -> None:
    said: Said = []
    run = _over(said=said)
    b = Ending(run)
    if kept:
        b.p["use_travel_items"] = False
        b.stone = b.stone_works = True

    def play(bot: Any) -> str | None:
        if earlier:
            raise Stopped(earlier, final=True)      # (a stop of its own: then the walk out at the end fails)
        hazards.require_out(bot)
        return None
    monkeypatch.setattr(run, "_start", returning(as_bot(b)))
    monkeypatch.setattr(run, "_play", play)
    run.run()
    assert run.end_kind == "stuck" and run.why.startswith("couldn't get out of Poison Swamp - please take over")
    assert ("the hearthstone was not used" in run.why) is kept
    assert [line for line, speak in b.lines + said if speak and "please take over" in line] == [run.why]
    assert ("stopped: %s" % run.why, False) in said                    # written down all the same


@pytest.mark.parametrize("error", [Stopped("died 3 times - stopping", final=True), Respawned()])
def test_a_walk_out_broken_off_once_out_leaves_the_end_as_it_was(error: BaseException) -> None:
    run = _over()
    b = Ending(run)

    def out() -> None:
        b.pos = (60.0, 212.0)                 # back in the city, or past the edge
    b.walk_to = _walk_raising(error, out)                                      # type: ignore[method-assign]
    run._stopped(Stopped("no kill for 30 minutes", final=True))
    assert run.end_kind == "" and run.ended_by_itself and not b.zone.handed_over


def test_a_stop_on_the_walk_out_at_the_end_only_says_where_we_are() -> None:
    run = _over()
    b = Ending(run)
    b.walk_to = _walk_raising(Stopped("stopped by you"), run.stop)             # type: ignore[method-assign]
    run._stopped(Stopped("no kill for 30 minutes", final=True))
    assert run.end_kind == "" and not run.ended_by_itself and not b.zone.handed_over and b.defended == 1
    assert ("stopped inside Poison Swamp: leave it yourself", True) in b.lines


def _spy_beast_off(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Each time the bot gets off its fusion beast."""
    off: list[bool] = []

    def note(_bot: object) -> None:
        off.append(True)
    monkeypatch.setattr(beasts, "off", note)
    return off


# the end of a run keeps a character it can't get out as it is

@pytest.mark.parametrize("end", [("here",), ("check",)])
def test_the_end_of_a_run_keeps_the_beast_on_a_character_that_cannot_get_out(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch, end: EndPlace) -> None:
    _game_, bot, _said = _game(sim_env, SWAMP, 28, 212)
    off = _spy_beast_off(monkeypatch)
    monkeypatch.setattr(bot, "walk_to", returning("stuck"))          # nothing gets it out
    bot.end_place, bot.start_place = end, (SWAMP, 28, 212)
    with pytest.raises(Stopped) as stop:
        bot.finish()
    assert stop.value.stuck_in_zone and not off and bot.zone.handed_over


def test_the_guard_leaves_a_stuck_character_on_its_beast(sim_env: Callable[..., simgame.SimGame],
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    game, bot, _said = _game(sim_env, SWAMP, 28, 212)
    off = _spy_beast_off(monkeypatch)
    monkeypatch.setattr(bot, "walk_to", returning("stuck"))
    bot.end_place = ("here",)
    run = _over()
    run.guard(bot)
    assert not off and run.end_kind == "stuck" and not game.held_keys()


def test_a_run_that_ends_in_a_zone_it_cannot_leave_is_not_over_by_itself(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch) -> None:
    game, bot, _said = _game(sim_env, SWAMP, 60, 212)
    off = _spy_beast_off(monkeypatch)

    class Script:
        main: list[Any] = []
        subs: dict[str, Any] = {}

        def __init__(self, b: Any, text: str) -> None:
            pass

        def run(self) -> None:
            game.world.x = 28.0                       # its last line left the character in the swamp
            game.clock.advance(1.0)
            monkeypatch.setattr(bot, "walk_to", returning("stuck"))
    monkeypatch.setattr(runner, "Runner", Script)
    bot.end_place = ("here",)
    run = _over()
    with pytest.raises(Stopped) as stop:
        run._play(bot)
    assert stop.value.stuck_in_zone and not run.ended_by_itself and not off


# a character left to the player is watched, and only watched

class Guarded:
    """A bot whose guard raises what it is told to, one error each time it is called."""

    daily_done = False
    day_pending = False

    def __init__(self, *errors: BaseException | None, finish: BaseException | None = None) -> None:
        self.errors = list(errors)
        self.finish_error = finish
        self.calls: list[str] = []
        self.p: dict[str, Any] = {}

    def defend(self) -> None:
        self.calls.append("defend")
        error = self.errors.pop(0) if self.errors else None
        if error is not None:
            raise error

    def finish(self) -> None:
        self.calls.append("finish")
        if self.finish_error is not None:
            raise self.finish_error


def test_the_guard_watches_on_after_a_hand_over_in_its_last_round() -> None:
    run, b = _over(), Guarded(Respawned(), _stuck_stop())
    run.guard(as_bot(b))
    assert b.calls == ["defend", "defend", "defend"] and run.end_kind == "stuck"


def test_the_guard_watches_on_after_a_hand_over_that_follows_a_failed_way_to_the_end(
        allow_ignored_failures: None) -> None:
    run, b = _over(), Guarded(None, _stuck_stop(), finish=Stopped("no way back"))
    run.guard(as_bot(b))
    assert b.calls == ["defend", "finish", "defend", "defend"] and run.end_kind == "stuck"


def test_the_watch_goes_on_past_a_rule_and_a_death() -> None:
    run, b = _over(), Guarded(_stuck_stop(), Stopped("gear broken, can't be repaired"), Respawned())
    run.guard(as_bot(b))
    assert b.calls == ["defend"] * 4 and not run.game_lost


def test_the_watch_ends_at_a_stop_or_a_lost_game() -> None:
    run, b = _over("stuck"), Guarded(Stopped("stopped by you"))
    run.stop()
    run._watch_handed_over(as_bot(b))
    assert b.calls == ["defend"]
    run, b = _over("stuck"), Guarded(GameLost("gone"))
    run._watch_handed_over(as_bot(b))
    assert b.calls == ["defend"] and run.game_lost and not run.ended_by_itself


def test_low_hp_does_not_stop_a_watch_over_a_character_left_to_the_player() -> None:
    class Hurt(HealthMixin):
        def __init__(self) -> None:
            self.zone = hazards.ZoneState()
            self.zone.handed_over = True
            self.p = dict(settings.PROFILE_DEFAULTS, stop_on_panic=True, panic_below=50, panic_after=0)
            self.low_since = 1.0

        def may_flee(self) -> bool:
            return False
    Hurt()._check_panic(10.0, 200.0)                        # it is the player's already: nothing raised


def test_a_character_left_to_the_player_is_never_made_to_fight_again(
        sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, _said = _game(sim_env, SWAMP, 60, 212)
    bot.agent_version, bot.agent_act = 99, True             # (targets selected by id, as the runner sets it)
    bot.zone.handed_over, bot.zone.handed_zone = True, "Poison Swamp"         # walked out by hand since
    game.world.monsters[-101] = simgame.Monster(-101, 62.0, 212.0, (0.0, 0.0, 400.0, 400.0), 60)
    game.world.hp = int(game.world.maxhp * 0.2)
    bot.defend(quiet=3.0, limit=20.0)
    assert (game.world.x, game.world.y) == (60.0, 212.0) and game.world.truth["casts"] == 0
    assert game.world.truth["potions"] >= 1 and not game.held_keys()


@pytest.mark.parametrize("x", [46, 28])      # by the edge (a walk would start beyond it), and deep
def test_a_walk_does_not_go_on_from_a_zone_a_way_out_just_failed_from(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch, x: int) -> None:
    game, bot, _said = _game(sim_env, SWAMP, x, 212)
    walk = bot.walk_to
    monkeypatch.setattr(bot, "walk_to", returning("stuck"))
    assert hazards.leave(bot) is False                      # as fighting back tries it, and goes on
    monkeypatch.setattr(bot, "walk_to", walk)
    with pytest.raises(Stopped) as stop:
        bot.walk_to((60, 212))
    assert getattr(stop.value, "stuck_in_zone", False) and (game.world.x, game.world.y) == (x, 212)


# the profile's own attack keys (Smart skills off)

class Modes:
    def __init__(self, swap: bool | None) -> None:
        self.swap = swap

    def json(self, line: str) -> dict[str, Any]:
        return {} if self.swap is None else {"swap_attack": self.swap}


@pytest.mark.parametrize("swap,key,pressed", [
    (False, "j", "alt+j"), (False, "J", "alt+j"), (False, "alt+j", "alt+j"),
    (True, "j", "j"), (True, "alt+j", "j"),            # swapped: Alt is the form that walks
    (None, "alt+j", "alt+j"),                           # not known: as typed
    (False, "shift+j", "shift+j"),                      # on ourselves
    (False, "lctrl+y", "lctrl+y"),                      # with Alt, LCtrl+Y puts a skill on the key
    (False, "f1", "f1"),                                # not one of the game's attack keys
])
def test_the_profiles_attack_key_is_made_stationary_the_way_the_game_reads_it(
        swap: bool | None, key: str, pressed: str) -> None:
    class Typed(Fake):
        _attack_keys = ["y", "u", "h", "j", "n", "m", "i", ",", ".", "/"]
        a = Modes(swap)
    b = Typed(SWAMP, 55, 212)
    f = SimpleNamespace(snap=b.snap(), m={"x": 57.0, "y": 212.0}, keeping=False)
    assert FightingMixin._profile_key(as_bot(b), key, f) == pressed           # type: ignore[arg-type]


# ------------------------------------------------------------------ what the fifth review found

def _break_gear(monkeypatch: pytest.MonkeyPatch) -> None:
    """A broken sword, and no toolbox in the pretend game's bag."""
    monkeypatch.setattr(repair, "equipment", returning([{"name": "Sword"}]))
    monkeypatch.setattr(repair, "broken", returning(["Sword"]))


@pytest.mark.parametrize("due", [False, True])      # the broken piece seen on the way, or a stop already due
def test_broken_gear_on_the_way_out_of_a_zone_waits_until_out(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch, due: bool) -> None:
    game, bot, _said = _game(sim_env, SWAMP, 28, 212)
    off: list[bool] = []

    def note(_bot: object) -> None:
        off.append(_in_zone(SWAMP, game.world.x, game.world.y))
    monkeypatch.setattr(beasts, "off", note)
    _break_gear(monkeypatch)
    bot.p["repair_with"] = "toolbox"          # (no blacksmith: the stop is what is put off here)
    bot.end_place, bot.gear.stuck = ("here",), due
    hazards.require_out(bot)                  # the walk out is neither broken off nor ends the run
    assert not off and not _in_zone(SWAMP, game.world.x, game.world.y)
    with pytest.raises(Stopped, match="gear broken"):
        bot.look_after()                      # out of it, the stop comes...
    assert off == [False]                     # ...and the beast comes off outside the zone


def test_gear_broken_while_watching_a_character_left_to_the_player_walks_nothing(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch) -> None:
    game, bot, _said = _game(sim_env, SWAMP, 60, 212)               # walked out by hand since
    bot.zone.handed_over, bot.zone.handed_zone = True, "Poison Swamp"
    _break_gear(monkeypatch)
    _over("stuck")._watch_handed_over(bot)
    assert (game.world.x, game.world.y) == (60.0, 212.0) and not game.held_keys()


def test_the_watch_over_a_character_left_to_the_player_lasts_while_it_is_hit(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch) -> None:
    game, bot, _said = _game(sim_env, SWAMP, 60, 212)
    bot.zone.handed_over, bot.zone.handed_zone = True, "Poison Swamp"
    monkeypatch.setattr(bot, "attackers", returning({-101}))         # something keeps hitting us
    began = game.clock.time()
    bot.defend(quiet=3.0, limit=20.0)
    assert game.clock.time() - began >= 19.0 and game.world.truth["casts"] == 0


@pytest.mark.parametrize("step", ["_after_farming", "_medals_back", "_talents_back"])
def test_a_step_after_farming_that_ends_in_a_zone_is_watched(monkeypatch: pytest.MonkeyPatch, step: str) -> None:
    def stuck(*_a: object, **_kw: object) -> None:
        raise _stuck_stop()
    monkeypatch.setattr(triggers, "run_stage", stuck)
    monkeypatch.setattr(medals, "put_back", stuck)
    monkeypatch.setattr(talents, "put_back", stuck)
    run, b = _over(), Guarded()
    b.p.update(farm_talents=True, talents_back=True, farm_medals=True, medals_back=True)
    run.bot, run.walk, run.ended_by_itself = as_bot(b), False, True
    monkeypatch.setattr(run, "farmed", returning(True))
    monkeypatch.setattr(run, "_dead", returning(False))
    monkeypatch.setattr(run, "save_place", returning(None))
    getattr(run, step)()
    assert b.calls == ["defend"] and run.end_kind == "stuck" and not run.ended_by_itself
    assert b.daily_done                          # (the daily stop can't cut the watch short)


def test_a_walk_out_that_reads_nonsense_leaves_the_character_to_the_player() -> None:
    run = _over()
    b = Ending(run)
    b.walk_to = _walk_raising(ValueError("no position"))                       # type: ignore[method-assign]
    run._stopped(Stopped("died 3 times - stopping", final=True))
    assert run.end_kind == "stuck" and not run.ended_by_itself and run.why == "no position"


# ------------------------------------------------------------------ what the sixth review found

TOOLBOX_QUESTION = ["Do you want to repair all the equipment that is already equipped?", "Confirm", "Cancel"]


@pytest.mark.parametrize("late", [0.5, 5.0])      # seconds into the walk out
def test_a_repair_question_that_comes_late_on_the_way_out_is_closed_and_asked_again(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch, late: float) -> None:
    game, bot, _said = _game(sim_env, SWAMP, 60, 212)
    asked: list[float] = []
    real_window_key, real_hotkey = simgame.World.window_key, simgame.World._hotkey

    def ask_later(seconds: float) -> None:
        game.at.append((game.clock.time() + seconds,
                        lambda: game.world.open_window("repair", list(TOOLBOX_QUESTION))))

    def window_key(world: simgame.World, key: str) -> None:
        d = world.dialog
        if d is not None and d["kind"] == "repair" and key == "enter":
            if d["rows"][d["row"]][0] == "Confirm":
                world.bag["Alloy Toolbox"] -= 1              # only Confirm spends it, as in the game
            world.dialog = None
            return
        real_window_key(world, key)

    def hotkey(world: simgame.World, key: str) -> None:
        if world.hotkeys.get(key) != "Alloy Toolbox":
            real_hotkey(world, key)
            return
        asked.append(game.clock.time())
        if len(asked) > 1:                                    # asked again: answered in time
            ask_later(0.5)
    monkeypatch.setattr(simgame.World, "window_key", window_key)
    monkeypatch.setattr(simgame.World, "_hotkey", hotkey)
    game.world.hotkeys["4"], game.world.bag["Alloy Toolbox"] = "Alloy Toolbox", 1
    bot.last_me = {"sheet": {"level": 60}}                    # (the level known: no sheet to read)
    bot.gear.warned = {1: "low"}
    repair.check(bot)                                         # asked: no question in time
    assert bot.gear.pending is not None and len(asked) == 1
    game.world.x, game.world.y = 28.0, 212.0                  # pulled into the swamp
    ask_later(late)
    hazards.require_out(bot)                                  # the late question doesn't hold us there
    assert not _in_zone(SWAMP, game.world.x, game.world.y)
    assert game.world.dialog is None and game.world.bag["Alloy Toolbox"] == 1       # closed, nothing spent
    bot.look_after()                                          # out of it, asked again
    assert len(asked) == 2 and game.world.bag["Alloy Toolbox"] == 0


@pytest.mark.parametrize("when", ["at once", "while watched"])
@pytest.mark.parametrize("step", ["_after_farming", "_talents_back"])
def test_another_characters_game_is_left_alone_after_a_step(
        monkeypatch: pytest.MonkeyPatch, step: str, when: str) -> None:
    other = WrongCharacter("Bob is logged in")

    def ends(*_a: object, **_kw: object) -> None:
        raise other if when == "at once" else _stuck_stop()
    monkeypatch.setattr(triggers, "run_stage", ends)
    monkeypatch.setattr(talents, "put_back", ends)
    off = _spy_beast_off(monkeypatch)
    run, b = _over(), Guarded(other)                          # (the watch meets the other character)
    b.p.update(farm_talents=True, talents_back=True)
    run.bot, run.walk, run.ended_by_itself = as_bot(b), False, True
    monkeypatch.setattr(run, "farmed", returning(True))
    monkeypatch.setattr(run, "_dead", returning(False))
    monkeypatch.setattr(run, "save_place", returning(None))
    try:
        getattr(run, step)()
    except WrongCharacter:
        assert step == "_talents_back" and when == "at once"  # (passed on to the run's end)
    assert run.other_character and run.end_kind == "player" and not off


# ------------------------------------------------------------------ what the seventh review found

def test_the_hearthstone_gets_us_out_past_a_window_the_player_keeps_open(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch) -> None:
    game, bot, _said = _game(sim_env, SWAMP, 28, 212)
    bot.p["close_popups"] = False                  # the player answers the game's windows
    bot.agent_version, bot.agent_act = 99, True    # (the stone can be used by its id)
    town, real_use = 1041, simgame.World.use

    def use(world: simgame.World, item: str) -> bool:
        if item == "Hearthstone" and world.bag.get(item, 0) > 0:
            world.bag[item] -= 1
            world.map_id, world.model = town, atlas.model(town)
            spot = world.model.nearest_walkable(100, 100, 60)
            assert spot is not None
            world.x, world.y = float(spot[0]), float(spot[1])
            return True
        return real_use(world, item)
    monkeypatch.setattr(simgame.World, "use", use)
    game.world.hotkeys["9"], game.world.bag["Hearthstone"] = "Hearthstone", 2
    game.at.append((game.clock.time() + 1.0,
                    lambda: game.world.open_window("notice", ["Bob invites you to join the team", "Accept"])))
    began = game.clock.time()
    hazards.require_out(bot)                       # the walk can't: the window has the keys
    assert game.world.map_id == town and game.world.dialog is not None      # home, the window left open
    assert game.clock.time() - began < 10.0        # (at once: no walking against the window first)


@pytest.mark.parametrize("stone", ["none", "old agent"])
def test_with_no_stone_past_it_a_kept_window_is_closed_on_the_way_out(
        sim_env: Callable[..., simgame.SimGame], stone: str) -> None:
    game, bot, said = _game(sim_env, SWAMP, 28, 212)
    bot.p["close_popups"] = False                  # the player answers the game's windows
    if stone == "old agent":                       # its stone goes by the keys, which the window takes
        game.world.hotkeys["9"], game.world.bag["Hearthstone"] = "Hearthstone", 2
    game.at.append((game.clock.time() + 1.0,
                    lambda: game.world.open_window("notice", ["Bob invites you to join the team", "Accept"])))
    hazards.require_out(bot)
    assert game.world.map_id == SWAMP and not _in_zone(SWAMP, game.world.x, game.world.y)
    assert game.world.dialog is None and _spoken(said, "closed a window the game opened")


def test_the_card_of_a_character_that_came_in_since_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    toggled: list[object] = []
    monkeypatch.setattr(xpcard, "away", lambda *a: toggled.append(a))       # type: ignore[misc]

    def switched(_me: object) -> None:
        raise WrongCharacter("Bob is logged in")         # nothing has noticed them yet but the game
    run = _over()
    nothing: dict[str, Any] = {}
    bot = SimpleNamespace(farmed=True, same_character=switched, a=SimpleNamespace(json=returning(nothing)))
    run._pause_card(as_bot(bot))
    assert toggled == []


# ------------------------------------------------------------------ unprotected, the way is walked

def test_an_unprotected_walk_out_of_the_swamp_never_stops_to_fight(sim_env: Callable[..., simgame.SimGame],
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """A monster right in the way out, nothing protecting us: walked round, never fought (a fight
    there only takes time the swamp's hits use)."""
    random.seed(5)
    game, bot, said = _game(sim_env, SWAMP, 28, 212)
    w = game.world
    w.monsters[-200] = simgame.Monster(-200, 30.0, 212.0, (8.0, 192.0, 47.0, 231.0), 55)
    w.solid = True

    def still(m: simgame.Monster, now: float, dt: float) -> None:
        pass
    monkeypatch.setattr(w, "_monster", still)
    hazards.require_out(bot)
    assert not _in_zone(SWAMP, w.x, w.y) and w.truth["casts"] == 0 and w.truth["kills"] == 0
    assert not [line for line, _speak in said if "is in the way" in line]
