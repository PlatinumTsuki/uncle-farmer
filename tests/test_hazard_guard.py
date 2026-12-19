# pyright: reportPrivateUsage=false
"""The position guard of the danger zones (engine/hazards): a character that finds itself in one
walks out at once (the hearthstone when walking doesn't do it), nothing moves after the player's
Stop, a death there never brings it back on the spot, and a big hit nobody cast near an edge moves
it further off.

The walking tests run the real bot on the real map of a pretend game that, like the real one, lets
the character walk in the zone."""

from __future__ import annotations

import gettext
import os
import threading
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest

import simgame
from conftest import Clock, as_bot
from unclefarmer import atlas, atlaslib, catalog, dangerzones, paths, settings
from unclefarmer.engine import hazards
from unclefarmer.engine.bot import Bot
from unclefarmer.engine.botparts.base import Stopped
from unclefarmer.engine.botparts.health import HealthMixin
from unclefarmer.engine.botparts.walking import WalkingMixin
from unclefarmer.link import AgentLink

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
    bot = Bot(AgentLink(pid=os.getpid(), run_dir=paths.AGENT_RUN), dict(settings.PROFILE_DEFAULTS), log,
              threading.Event(), clock=game.clock)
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
    assert _spoken(said, "in %s with nothing to protect us" % name) and _spoken(said, "out of %s" % name)
    assert not game.held_keys()


def test_a_farm_started_in_the_swamp_leaves_it_first_and_stays_out(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, SWAMP, 40, 212)
    seen: list[tuple[float, float]] = []
    for n in range(1, 200):
        game.at.append((game.clock.time() + 0.5 * n, lambda: seen.append((game.world.x, game.world.y))))
    bot.farm(SWAMP, minutes=1)
    out = next(i for i, p in enumerate(seen) if not _in_zone(SWAMP, *p))
    assert out < 30 and not any(_in_zone(SWAMP, *p) for p in seen[out:])
    assert _spoken(said, "Poison Swamp on Margit Rainforest") and _spoken(said, "in Poison Swamp with nothing")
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
        self.stop_event = threading.Event()
        self._snap_map_id = mid
        self.lines: Said = []
        self.walked: list[tuple[float, float]] = []
        self.hit_by: set[int] = set()
        self.stone = False
        self.stone_works = False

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
    assert hazards.leave(as_bot(b)) is False and len(b.walked) == tried         # (given up for now)
    assert not hazards.must_leave(as_bot(b), b.snap())                           # ... so a fight goes on
    b.clock.advance(hazards.GIVE_UP_FOR + 1)
    assert hazards.leave(as_bot(b)) is False and len(b.walked) > tried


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


def test_leaving_is_spoken_at_most_once_a_minute() -> None:
    b = Fake(SWAMP, 28, 212)
    b.stone = b.stone_works = True
    for _ in range(2):
        b.mid, b.pos = SWAMP, (28.0, 212.0)
        assert hazards.leave(as_bot(b))
        b.clock.advance(5.0)
    spoken = [speak for line, speak in b.lines if line.startswith("in Poison Swamp with nothing")]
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
    w.zone.leaving = dangerzones.POISON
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
    w.zone.leaving = dangerzones.POISON
    assert w.walk_dist(snap, monster) < around                          # straight through it
    w.zone.leaving = None
    assert w.walk_dist(snap, monster) == around


# ------------------------------------------------------------------ death, the farm's own word

@pytest.mark.parametrize("x,zone", [(28, "Poison Swamp"), (48, "Poison Swamp"), (60, None)])
def test_dead_in_a_zone_or_at_its_edge(x: int, zone: str | None) -> None:
    assert hazards.died_inside(as_bot(Fake(SWAMP, x, 212))) == zone


def test_dead_in_a_zone_the_city_first_and_never_the_spot() -> None:
    order = ["crystal_spot", "crystal_map", "city", "map"]
    assert HealthMixin._out_of_zone_order(order, False) == ["city", "crystal_map", "map"]
    assert HealthMixin._out_of_zone_order(["crystal_spot", "crystal_map", "map", "city"], True) == [
        "crystal_map", "map", "city"]


def test_a_farmed_zone_map_is_said_once_a_run() -> None:
    b = Fake(SWAMP, 60, 212)
    for _ in range(3):
        hazards.announce(as_bot(b), SWAMP)
    hazards.announce(as_bot(b), 1041)
    assert b.lines == [("Poison Swamp on Margit Rainforest (5281) is dangerous: the bot stays out of it", True)]


@pytest.mark.parametrize("code", ["fr", "ur"])
@pytest.mark.parametrize("line", [
    "{zone} on {map} is dangerous: the bot stays out of it",
    "in {zone} with nothing to protect us - leaving it",
    "a big hit no monster cast, close to {zone} - moving away from it",
    "out of {zone}",
    "couldn't get out of {zone}: using the hearthstone",
    "couldn't get out of {zone} - please take over",
    "stopped inside {zone}: leave it yourself",
    "died in {zone}: not coming back on the spot",
])
def test_the_new_lines_are_translated(code: str, line: str) -> None:
    t = gettext.translation(catalog.DOMAIN, localedir=paths.LANG, languages=[code])
    got = t.gettext(line)
    assert got != line and all(p in got for p in ("{zone}",) if p in line)
