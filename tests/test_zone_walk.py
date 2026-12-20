# pyright: reportPrivateUsage=false
"""Walk to to a cell in a danger zone (engine/zonewalk): into it only when the settings say so and the
character is protected, the zone open for that walk alone, walked out if the protection goes.

The walking tests run the real bot on the real maps of a pretend game that, like the real one, lets the
character walk in the zones, and hurts it there when nothing protects it."""

from __future__ import annotations

import math
import os
import random
import re
import threading
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
import wx

import simgame
from conftest import Clock, as_bot, as_kind, returning
from unclefarmer import atlas, dangerzones, paths, settings
from unclefarmer.engine import beasts, hazards, zonefarm, zonewalk
from unclefarmer.engine.bot import Bot
from unclefarmer.engine.botparts.base import NoWay, Respawned, Stopped
from unclefarmer.engine.botparts.travel import TravelMixin
from unclefarmer.engine.runner import Run
from unclefarmer.gui import walk
from unclefarmer.link import AgentLink

SWAMP, LAVA, FIRE = 5281, 5242, 5881
ABOVE_SWAMP = 5282                          # a neighbouring map of the swamp's
FROM_LAVA, IN_LAVA = (40.0, 40.0), (48, 92)         # 65 steps to the lava's edge, 8 more into it
FROM_SWAMP, IN_SWAMP = (100.0, 212.0), (46, 202)    # 62 steps to the swamp's edge, 3 more into it
MIDDLE = (28, 212)                          # the middle of the swamp: over 20 steps from open ground
SWIFT, FREE, FIERCE = "Wind Spirit Guardian", "Super Wind Spirit Guardian", "Shadow Wolf"
Said = list[tuple[str, bool]]


def _game(sim_env: Callable[..., simgame.SimGame], mid: int, at: tuple[float, float], *,
          beast: str | None = SWIFT, talents: tuple[str, ...] = (), monsters: int = 0,
          **profile: Any) -> tuple[simgame.SimGame, Bot, Said]:
    random.seed(5)
    game = sim_env(map_id=mid, monsters=0, seed=5, start=1_700_000_000.0)
    w = game.world
    w.x, w.y = at
    w.talents = list(talents)
    if beast:
        w.add_beast(beast)
    w.danger()
    w.want_monsters = monsters
    for _i in range(monsters):
        w._spawn()
    said: Said = []

    def log(line: str, speak: bool = False) -> None:
        said.append((line, speak))
    p = dict(settings.PROFILE_DEFAULTS, hazard_farm=True)
    p.update(profile)
    bot = Bot(AgentLink(pid=os.getpid(), run_dir=paths.AGENT_RUN), p, log, threading.Event(), clock=game.clock)
    bot.agent_version, bot.agent_act, bot.agent_sheet = 99, True, True
    bot.walk_into_zones = True                     # the Walk to window's walk
    return game, bot, said


def _every(game: simgame.SimGame, seconds: float, call: Callable[[], object], times: int = 2000) -> None:
    game.at.extend((game.clock.time() + seconds * n, call) for n in range(1, times))
    game.at.sort(key=lambda a: a[0])


def _once_inside(game: simgame.SimGame, call: Callable[[], object]) -> list[float]:
    """call once, the first time the character stands in the zone; when it did, in the list."""
    done: list[float] = []

    def check() -> None:
        if not done and game.world.in_zone():
            done.append(game.clock.time())
            call()
    _every(game, 0.25, check)
    return done


def _inside_log(game: simgame.SimGame) -> list[bool]:
    seen: list[bool] = []
    _every(game, 0.25, lambda: seen.append(game.world.in_zone()))
    return seen


def _lines(said: Said, start: str) -> list[str]:
    return [line for line, _speak in said if line.startswith(start)]


def _spoken(said: Said, start: str) -> list[str]:
    return [line for line, speak in said if speak and line.startswith(start)]


def _closed_again(bot: Bot) -> None:
    st = bot.zone
    assert st.state == hazards.OUT and not st.walking and st.aim is None, st.state
    assert not any(hazards.open_kinds(bot, mid) for mid in (SWAMP, LAVA, FIRE))


def _at(game: simgame.SimGame) -> tuple[int, int]:
    return hazards.cell_of({"x": game.world.x, "y": game.world.y})


def _where(mid: int) -> str:
    return atlas.label(mid)


# ------------------------------------------------------------------ into a zone, protected

def test_walk_to_goes_into_the_lava_on_its_swift(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, LAVA, FROM_LAVA)
    notes: list[tuple[bool, str]] = []
    _every(game, 0.5, lambda: notes.append((game.world.in_zone(), hazards.pm_note(bot))))
    bot.go(LAVA, IN_LAVA)
    w = game.world
    assert math.dist((w.x, w.y), IN_LAVA) <= 1.0 and w.in_zone(), (w.x, w.y)
    assert w.truth["zone_hits"] == 0 and w.truth["bare_longest"] == 0 and w.truth["beasts_on"] == 1, w.truth
    assert w.beasts[0]["active"]                                        # the Swift stays on
    assert _lines(said, "walking into lava lake, protected by Wind Spirit Guardian")
    end = _spoken(said, "in lava lake at 48,92 on Wind Spirit Guardian: it comes off in about ")
    assert len(end) == 1 and end[0].endswith(" minutes - leave before then, nothing watches once Walk to has ended")
    assert not _lines(said, "arrived on")
    outside = [n for inside, n in notes if not inside and n]
    assert outside and all(n.startswith("on the way into lava lake: the fusion beast comes off in ") for n in outside)
    there = [n for inside, n in notes if inside and n]
    assert there and all(n.startswith("in lava lake: the fusion beast comes off in ") for n in there), there
    _closed_again(bot)
    assert not game.held_keys() and hazards.farming_inside(bot) is False


def test_walk_to_walks_into_the_swamp_on_foot_with_the_talent(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, SWAMP, (56.0, 212.0), beast=None, talents=("Poison Immunity",))
    bot.go(SWAMP, MIDDLE)
    w = game.world
    assert math.dist((w.x, w.y), MIDDLE) <= 1.0 and w.truth["zone_hits"] == 0, (w.x, w.y, w.truth)
    assert _spoken(said, "in Poison Swamp at 28,212, protected by Poison Immunity: leave it yourself, nothing "
                         "watches once Walk to has ended")
    assert not _lines(said, "arrived on") and not _lines(said, "stopped at the edge")
    _closed_again(bot)


@pytest.mark.parametrize("beast,power", [(FREE, 3.0), (SWIFT, 11.5)])
def test_a_free_beast_needs_no_power_and_a_costing_one_more_than_the_leave_line(
        sim_env: Callable[..., simgame.SimGame], beast: str, power: float) -> None:
    game, bot, said = _game(sim_env, LAVA, (40.0, 83.0), beast=beast)     # a short walk: the beast is on
    w = game.world
    w.fuse(w.beasts[0])
    w.fusion = power
    bot.go(LAVA, IN_LAVA)
    assert math.dist((w.x, w.y), IN_LAVA) <= 1.0 and w.truth["zone_hits"] == 0, (w.x, w.y, w.truth)
    what = "protected by %s: leave it yourself" % beast if beast == FREE else "on %s: it comes off" % beast
    assert [line for line in _spoken(said, "in lava lake at 48,92") if what in line], said
    assert not _lines(said, "Super Wind Spirit Guardian is off") and not _lines(said, "fusion power")


# ------------------------------------------------------------------ unprotected: to its edge, as ever

@pytest.mark.parametrize("case,why", [
    ("off", "farming inside zones is off in the character's settings"),
    ("no beast", "Poison Immunity isn't activated and no fusion beast is on"),
    ("lava", "no fusion beast is on"),
    ("low", r"fusion power \d\d isn't over the leave line 40"),
    ("expiring", "Wind Spirit Guardian expires soon"),
    ("unread", "fusion power can't be read"),
])
def test_unprotected_it_stops_at_the_edge_and_says_why(sim_env: Callable[..., simgame.SimGame], case: str,
                                                        why: str) -> None:
    mid, start, cell = (LAVA, FROM_LAVA, IN_LAVA) if case == "lava" else (SWAMP, FROM_SWAMP, IN_SWAMP)
    profile: dict[str, Any] = {"hazard_farm": case != "off"}
    if case == "low":
        profile["hazard_exit_power"] = 40
    game, bot, said = _game(sim_env, mid, start, beast=None if case in ("no beast", "lava") else SWIFT, **profile)
    w = game.world
    if case == "low":
        w.fusion = 30.0
    elif case == "expiring":
        w.beasts[0]["expires_at"] = int((game.clock.time() + 90) * 1000)
    elif case == "unread":
        bot.agent_sheet = False
    inside = _inside_log(game)
    bot.go(mid, cell)
    closed = atlas.model(mid)
    assert not any(inside) and not w.in_zone() and closed.ok(*_at(game)) and w.truth["zone_hits"] == 0
    beside = closed.nearest_walkable(*cell, 20)                     # where walk_to always stopped
    assert beside is not None and math.dist(_at(game), beside) <= 1.0, (w.x, w.y, beside)
    head = "stopped at the edge of %s on %s: " % (dangerzones.for_map(mid)[0].name, _where(mid))
    end = _spoken(said, head)
    assert len(end) == 1 and re.fullmatch(why if case == "low" else re.escape(why), end[0][len(head):]), said
    assert not _lines(said, "arrived on") and not _lines(said, "walking into")
    _closed_again(bot)


def test_only_the_walk_to_window_goes_into_a_zone(sim_env: Callable[..., simgame.SimGame]) -> None:
    """A script's go and a message's errand go on: nothing would watch the character, so the edge."""
    game, bot, said = _game(sim_env, LAVA, FROM_LAVA)
    bot.walk_into_zones = False
    inside = _inside_log(game)
    bot.go(LAVA, IN_LAVA)
    assert not any(inside) and game.world.truth["zone_hits"] == 0
    assert _spoken(said, "stopped at the edge of lava lake on %s: only the Walk to window walks into zones"
                   % _where(LAVA)), said
    _closed_again(bot)


def test_a_run_gets_the_walk_to_window_s_leave_to_walk_into_zones(
        sim_env: Callable[..., simgame.SimGame]) -> None:
    sim_env(map_id=LAVA, monsters=0)
    link = AgentLink(pid=os.getpid(), run_dir=paths.AGENT_RUN)
    run = Run("go 5242 at 48,92\n", "Walking", os.getpid(), returning(None), returning(None), walk=True)
    bot = run._make_bot(link, dict(settings.PROFILE_DEFAULTS), 99, None, None, {})
    assert not bot.walk_into_zones and not bot.home_errand
    run.walk_into_zones = run.home_errand = True
    bot = run._make_bot(link, dict(settings.PROFILE_DEFAULTS), 99, None, None, {})
    assert bot.walk_into_zones and bot.home_errand


@pytest.mark.parametrize("hazard_farm", [False, True])
def test_the_middle_of_a_zone_unprotected_cannot_be_reached_and_says_why(
        sim_env: Callable[..., simgame.SimGame], hazard_farm: bool) -> None:
    game, bot, _said = _game(sim_env, SWAMP, (56.0, 212.0), beast=None, hazard_farm=hazard_farm)
    with pytest.raises(Stopped) as stop:
        bot.go(SWAMP, MIDDLE)
    why = ("Poison Immunity isn't activated and no fusion beast is on" if hazard_farm
           else "farming inside zones is off in the character's settings")
    assert str(stop.value) == "28,212 is inside Poison Swamp on %s, out of reach from outside: %s" % (
        _where(SWAMP), why)
    assert not game.world.in_zone() and (game.world.x, game.world.y) == (56.0, 212.0)
    _closed_again(bot)


def test_a_cell_outside_the_zones_is_walked_to_as_ever(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, SWAMP, FROM_SWAMP, talents=("Poison Immunity",))
    aims: list[object] = []
    _every(game, 0.5, lambda: aims.append(bot.zone.aim))
    inside = _inside_log(game)
    bot.go(SWAMP, (60, 202))                        # just east of the swamp, where its edge is walked round
    assert not any(inside) and not any(aims) and _spoken(said, "arrived on")
    assert not _lines(said, "stopped at the edge") and not _lines(said, "in Poison Swamp")


def test_the_other_walking_assistants_keep_to_the_open_ground(sim_env: Callable[..., simgame.SimGame]) -> None:
    """A dungeon entrance's walk, gathering's and the survey's set walk_only too: the zone stays a wall."""
    game, bot, _said = _game(sim_env, SWAMP, (60.0, 202.0), talents=("Poison Immunity",))
    bot.walk_only = True
    assert bot.walk_to(IN_SWAMP) == "arrived"
    assert not game.world.in_zone() and atlas.model(SWAMP).ok(*_at(game))


def test_walking_up_to_an_npc_is_as_before(monkeypatch: pytest.MonkeyPatch) -> None:
    """go to an NPC (go_dungeon's way too): no cell of a zone is aimed at."""
    seen: list[object] = []

    class Npc:
        walk_only = False
        zone = hazards.ZoneState()

        def travel(self, dst: int | str, cell: tuple[float, float] | None = None) -> None:
            seen.append((cell, self.zone.aim))

        def approach(self, name: str, at: tuple[float, float] | None = None,
                     stand: tuple[float, float] | None = None) -> dict[str, Any]:
            seen.append(self.zone.aim)
            return {"name": name}

        def sleep(self, seconds: float) -> None:
            pass

        def log(self, line: str, speak: bool = False) -> None:
            pass
    monkeypatch.setattr(beasts, "owned", returning(list[dict[str, Any]]()))
    TravelMixin.go(as_kind(TravelMixin, Npc()), SWAMP, IN_SWAMP, npc="Bob")
    assert seen == [(None, None), None]


# ------------------------------------------------------------------ the protection lost on the way

@pytest.mark.parametrize("lose,said_first", [
    ("beast", "Wind Spirit Guardian is off: leaving lava lake"),
    ("power", "fusion power "),
    ("talent", "Poison Immunity can't be confirmed: leaving Poison Swamp"),
])
def test_a_protection_lost_on_the_way_walks_us_out_and_ends_there(sim_env: Callable[..., simgame.SimGame],
                                                                 lose: str, said_first: str) -> None:
    if lose == "talent":
        mid, start, cell = SWAMP, (56.0, 212.0), MIDDLE
        game, bot, said = _game(sim_env, mid, start, beast=None, talents=("Poison Immunity",))
    else:
        mid, start, cell = LAVA, FROM_LAVA, IN_LAVA
        game, bot, said = _game(sim_env, mid, start)
    w = game.world

    def drop() -> None:
        if lose == "beast":
            w.unfuse(w.beasts[0])
        elif lose == "power":
            w.fusion = 9.0
        else:
            w.talents.clear()
    lost = _once_inside(game, drop)
    bot.go(mid, cell)
    zone = dangerzones.for_map(mid)[0].name
    assert lost and not w.in_zone() and w.truth["deaths"] == 0 and w.truth["bare_longest"] <= 10, w.truth
    assert _lines(said, said_first), said
    assert _lines(said, "out of %s" % zone)
    assert _spoken(said, "stopped at the edge of %s on %s: the protection was lost" % (zone, _where(mid)))
    assert not _lines(said, "in %s at" % zone) and not _lines(said, "arrived on")
    _closed_again(bot)
    assert not game.held_keys()


def test_a_protection_lost_before_the_zone_is_still_walked_to_its_edge(
        sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, LAVA, FROM_LAVA)
    w = game.world

    def drop() -> None:                              # the beast off on the way, well short of the lava
        if w.beasts[0]["active"] and _lines(said, "walking into"):
            w.unfuse(w.beasts[0])
    _every(game, 0.25, drop, times=40)
    bot.go(LAVA, IN_LAVA)
    beside = atlas.model(LAVA).nearest_walkable(*IN_LAVA, 20)
    assert beside is not None and math.dist(_at(game), beside) <= 1.0 and w.truth["zone_hits"] == 0
    assert _spoken(said, "stopped at the edge of lava lake on %s: the protection was lost" % _where(LAVA)), said
    _closed_again(bot)


def test_a_stop_inside_moves_nothing_and_says_how_long(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, LAVA, FROM_LAVA)
    stopped: list[tuple[float, float]] = []

    def stop() -> None:
        stopped.append((game.world.x, game.world.y))
        bot.stop_event.set()
    _once_inside(game, stop)
    with pytest.raises(Stopped):
        bot.go(LAVA, IN_LAVA)
    hazards.stopped(bot)                                                 # (the run does)
    assert math.dist((game.world.x, game.world.y), stopped[0]) <= 2.0 and game.world.in_zone()
    assert _spoken(said, "stopped inside lava lake: leave it yourself (Wind Spirit Guardian comes off in about ")
    assert not _lines(said, "in lava lake at") and not game.held_keys()
    _closed_again(bot)


def test_a_death_inside_closes_the_zone_again(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, _said = _game(sim_env, LAVA, FROM_LAVA)
    _once_inside(game, game.world.die)
    with pytest.raises(Respawned):
        bot.go(LAVA, IN_LAVA)
    _closed_again(bot)


# ------------------------------------------------------------------ from another map

def test_from_another_map_the_way_is_planned_beside_the_zone(sim_env: Callable[..., simgame.SimGame]) -> None:
    """The planner walks the closed map, which has no way into the middle of the swamp: it plans to the
    open ground beside it, and the last stretch goes in."""
    game, bot, said = _game(sim_env, SWAMP, (56.0, 212.0), beast=None, talents=("Poison Immunity",))
    w = game.world
    w.go_to(ABOVE_SWAMP, (55.0, 5.0))
    w.loading = False
    w.use_doors()
    bot.go(SWAMP, MIDDLE)
    assert w.map_id == SWAMP and math.dist((w.x, w.y), MIDDLE) <= 1.0 and w.truth["zone_hits"] == 0, w.truth
    assert _spoken(said, "in Poison Swamp at 28,212, protected by Poison Immunity")


def test_from_another_map_with_the_box_off_it_is_refused_as_before(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, _said = _game(sim_env, SWAMP, (56.0, 212.0), beast=None, talents=("Poison Immunity",),
                             hazard_farm=False)
    w = game.world
    w.go_to(ABOVE_SWAMP, (55.0, 5.0))
    w.loading = False
    with pytest.raises(NoWay):
        bot.go(SWAMP, MIDDLE)
    assert w.map_id == ABOVE_SWAMP


@pytest.mark.parametrize("hazard_farm", [False, True])
def test_show_the_route_plans_a_zone_cell_as_the_trip_does(hazard_farm: bool) -> None:
    """The walking window's "Show the route": the way to the middle of the swamp is found when the
    settings let Walk to go in, and it ends at the cell chosen."""
    shown: list[str] = []
    box = SimpleNamespace(SetValue=shown.append, SetFocus=returning(None))
    reading = {"self": {"x": 55, "y": 5}, "map": {"id": ABOVE_SWAMP}}
    window = as_kind(walk.WalkDialog, SimpleNamespace(goal=lambda: (SWAMP, MIDDLE, None, "there"),
                                                      game=lambda: reading, profile={"hazard_farm": hazard_farm},
                                                      route=box))
    walk.WalkDialog.on_route(window, wx.CommandEvent())
    text = shown[-1]
    assert ("28,212" in text) is hazard_farm and ("No way found" in text) is not hazard_farm, text


@pytest.mark.parametrize("mid,cell,inside", [(SWAMP, MIDDLE, True), (SWAMP, IN_SWAMP, True),
                                             (SWAMP, (48, 210), True),            # its margin
                                             (FIRE, (110, 290), True), (LAVA, IN_LAVA, True),
                                             (SWAMP, (60, 202), False), (LAVA, (40, 83), False),
                                             (1041, (200, 205), False)])
def test_the_open_ground_beside_a_zone_cell(mid: int, cell: tuple[int, int], inside: bool) -> None:
    got = zonewalk.beside(mid, cell)
    assert (zonewalk.zone_at(mid, cell) is not None) is inside and (got is not None) is inside
    if got is not None:
        closed = atlas.model(mid)
        x, y = int(got[0]), int(got[1])
        assert closed.ok(x, y) and closed.in_zone(x, y) is None


# ------------------------------------------------------------------ the visit's end, piece by piece

def _rows(active: bool = True) -> list[dict[str, Any]]:
    return [{"id": 7, "name": SWIFT, "active": active, "usable_at": 0, "expires_at": 0}]


class Walker:
    """What zonewalk and zonefarm.watch read; each walk_to does what the test says."""

    def __init__(self, *walks: Callable[[Walker], str]) -> None:
        self.zone = hazards.ZoneState()
        self.p = dict(settings.PROFILE_DEFAULTS, hazard_farm=True)
        self.clock, self.stop_event = Clock(1000.0), threading.Event()
        self.agent_sheet, self.in_fight, self.resumed_at = True, False, 0.0
        self.walks, self.open_at_walk = list(walks), list[bool]()
        self.walk_into_zones = True
        self.pos, self.hp = (48.0, 92.0), 1000
        self.lines: Said = []

    @property
    def a(self) -> Walker:
        return self

    def json(self, line: str) -> Any:
        return _rows() if line == "mem beasts" else {"error": "?"}

    def me(self) -> dict[str, Any]:
        return {"x": self.pos[0], "y": self.pos[1], "hp": self.hp, "maxhp": 1000,
                "sheet": {"fusion": 80.0, "age": 0}}

    def ask_sheet(self, force: bool = False) -> None:
        pass

    def attackers(self) -> set[int]:
        return set()

    def map_id(self) -> int:
        return LAVA

    def _where(self) -> tuple[int, float, float]:
        return LAVA, self.pos[0], self.pos[1]

    def sleep(self, seconds: float) -> None:
        self.clock.advance(seconds)

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append((line, speak))

    def walk_to(self, cell: tuple[float, float], map_change: bool = False, near: Any = None) -> str:
        self.open_at_walk.append(dangerzones.FIRE in hazards.open_kinds(self, LAVA))
        return self.walks.pop(0)(self)

    def stretch(self) -> str:
        return zonewalk.last_stretch(as_bot(self), {"do": "walk", "map": LAVA, "cell": [48, 92]})


def _ends(why: str, got: str) -> Callable[[Walker], str]:
    def walk(b: Walker) -> str:
        b.zone.due = why
        zonefarm.left(as_bot(b))
        return got
    return walk


def _arrives(b: Walker) -> str:
    return "arrived"


def test_a_visit_a_wait_ended_is_looked_at_again() -> None:
    b = Walker(_ends("trip", "near"), _arrives)
    with zonewalk.aim(as_bot(b), LAVA, IN_LAVA) as way:
        assert way is not None and b.stretch() == "arrived"
        assert way.line.startswith("in lava lake at 48,92 on Wind Spirit Guardian: it comes off in about 26 minutes")
    assert b.open_at_walk == [True, True] and b.zone.state == hazards.OUT and b.zone.aim is None


def test_a_protection_lost_on_a_walk_that_left_the_map_is_not_gone_back_to() -> None:
    b = Walker(_ends("beast", "map"), _arrives)
    with zonewalk.aim(as_bot(b), LAVA, IN_LAVA) as way:
        assert way is not None and b.stretch() == "map"
        assert b.stretch() == "arrived"                  # planned again: to the edge now
        assert way.line.endswith(": the protection was lost")
    assert b.open_at_walk == [True, False]


def test_a_walk_off_the_map_closes_the_zone_and_looks_again() -> None:
    b = Walker(lambda _b: "map", _arrives)
    with zonewalk.aim(as_bot(b), LAVA, IN_LAVA) as way:
        assert way is not None and b.stretch() == "map" and way.line == ""
        assert b.zone.state == hazards.OUT and b.stretch() == "arrived"
    assert b.open_at_walk == [True, True]


def test_a_message_s_note_on_the_walk_out_of_a_zone_names_it_as_the_place(
        sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, _said = _game(sim_env, SWAMP, (56.0, 212.0), beast=FIERCE)
    w = game.world
    w.fuse(w.beasts[0])
    notes: list[tuple[bool, str]] = []
    _every(game, 0.25, lambda: notes.append((w.in_zone(), hazards.pm_note(bot))))
    _once_inside(game, lambda: setattr(w, "fusion", 6.0))         # under the leave line: walked out
    bot.go(SWAMP, MIDDLE)
    low = [n for inside, n in notes if inside and n.endswith(("about 2 minutes", "about 1 minutes"))]
    assert low and all(n.startswith("in Poison Swamp: ") for n in low), notes


def test_a_pause_short_of_the_zone_says_the_way_not_the_place() -> None:
    def pause(b: Walker) -> str:
        b.pos = (40.0, 83.0)                        # on the ground, well short of the lava
        hazards.paused(as_bot(b))
        b.pos = (48.0, 92.0)
        hazards.paused(as_bot(b))
        return "arrived"
    b = Walker(pause)
    with zonewalk.aim(as_bot(b), LAVA, IN_LAVA):
        b.stretch()
    said = [line for line, speak in b.lines if speak and "the fusion beast comes off" in line]
    assert said == ["on the way into lava lake: the fusion beast comes off in about 26 minutes",
                    "paused in lava lake: the fusion beast comes off in about 26 minutes"]


def test_low_hp_does_not_end_a_walk_to_nor_is_it_left_open() -> None:
    def hurt(b: Walker) -> str:
        b.hp = 100
        zonefarm.watch(as_bot(b), b.me())
        assert not b.zone.due
        return "arrived"
    b = Walker(hurt)
    with zonewalk.aim(as_bot(b), LAVA, IN_LAVA):
        b.stretch()
    assert b.zone.state == hazards.OUT


@pytest.mark.parametrize("outside", [False, True])
def test_a_walk_that_fails_inside_says_where_it_left_us(outside: bool) -> None:
    def stuck(b: Walker) -> str:
        if outside:
            b.pos = (40.0, 83.0)
        raise Stopped("stuck near 48,92 and every way out failed - stopping")
    b = Walker(stuck)
    with zonewalk.aim(as_bot(b), LAVA, IN_LAVA), pytest.raises(Stopped):
        b.stretch()
    said = [line for line, speak in b.lines if speak and line.startswith("in lava lake at")]
    assert len(said) == (0 if outside else 1) and b.zone.state == hazards.OUT


def test_a_route_leg_that_is_not_walk_tos_cell_is_walked_as_ever() -> None:
    b = Walker(_arrives, _arrives)
    assert zonewalk.last_stretch(as_bot(b), {"do": "walk", "map": LAVA, "cell": [48, 92]}) == "arrived"
    with zonewalk.aim(as_bot(b), LAVA, IN_LAVA):                 # a shop's walk on the way, say
        assert zonewalk.last_stretch(as_bot(b), {"do": "walk", "map": LAVA, "cell": [40, 83]}) == "arrived"
    assert b.open_at_walk == [False, False]
