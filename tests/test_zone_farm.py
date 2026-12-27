# pyright: reportPrivateUsage=false
"""Farming inside the danger zones (engine/zonefarm), with a protection: the cycle's rules, the guard
of the fusion beast (beasts.ensure and off), and whole visits against the pretend game, where a
character in a zone with nothing protecting it loses 45 % of its HP a pulse."""

from __future__ import annotations

import math
import os
import random
import re
import threading
from collections.abc import Callable
from typing import Any, cast

import numpy as np
import pytest

import simgame
from conftest import Clock, as_bot
from unclefarmer import atlas, dangerzones, messages, paths, settings, stats
from unclefarmer.engine import beasts, hazards, logout, zonefarm
from unclefarmer.engine.bot import Bot
from unclefarmer.engine.botparts.base import NoWay, Stopped
from unclefarmer.engine.botparts.farming import FarmingMixin
from unclefarmer.engine.botparts.walking import WalkingMixin
from unclefarmer.link import AgentLink

SWAMP, LAVA, FIRE = 5281, 5242, 5881
Said = list[tuple[str, bool]]
LAVA_SIDE = (40.0, 83.0)          # safe ground three cells from the lava
SWAMP_SIDE = (56.0, 212.0)        # ... and nine east of the swamp


# ------------------------------------------------------------------ the profile's lines

@pytest.mark.parametrize("exit_power,back_power,lines", [
    (10, 100, (10, 100)),
    (2, 100, (6, 100)),            # never under 6...
    (95, 100, (90, 100)),          # ... nor over 90
    (50, 40, (50, 60)),            # back at least 10 over the leave line
    (80, 200, (80, 100)),
    (10, 5, (10, 20)),
    ("", None, (10, 100)),         # empty or not a number: the defaults
    (True, "90", (10, 100)),
    (math.nan, math.inf, (10, 100)),
])
def test_the_lines_are_kept_in_their_bounds(exit_power: Any, back_power: Any, lines: tuple[float, float]) -> None:
    class B:
        p = {"hazard_exit_power": exit_power, "hazard_back_power": back_power}
    assert zonefarm.lines(as_bot(B())) == lines


def test_the_settings_of_farming_inside_zones() -> None:
    assert (settings.PROFILE_DEFAULTS["hazard_farm"], settings.PROFILE_DEFAULTS["hazard_exit_power"],
            settings.PROFILE_DEFAULTS["hazard_back_power"]) == (False, 10, 100)
    got = settings.Profile.model_validate({"hazard_farm": True, "hazard_exit_power": 20}).model_dump()
    assert got["hazard_farm"] is True and got["hazard_exit_power"] == 20 and got["hazard_back_power"] == 100


# ------------------------------------------------------------------ the beast that may go in

def _row(i: int, name: str, kind: str, **kw: Any) -> dict[str, Any]:
    return dict({"id": i, "name": name, "kind": kind, "active": False, "usable_at": 0, "expires_at": 0}, **kw)


class Picker:
    def __init__(self, pick: str) -> None:
        self.p = {"fight_beast": pick}
        self.zone = hazards.ZoneState()
        self.clock = Clock(1000.0)


ROWS = [_row(1, "Shadow Wolf", "fierce", level=90, hp=17100), _row(2, "Iron Beetle", "fierce", level=45, hp=3000),
        _row(3, "Wind Spirit Guardian", "swift", level=90), _row(4, "New Beast", "unknown"),
        _row(5, "Radiation-proof armor", "special")]


@pytest.mark.parametrize("pick,beast,why", [
    ("none", None, "none"),
    ("auto", 1, ""),                                  # the strongest Fierce one
    ("Iron Beetle", 2, ""),
    ("Wind Spirit Guardian", None, "swift:Wind Spirit Guardian"),     # its skills would be off
    ("New Beast", None, "unknown:New Beast"),          # not in the bot's list: not used, it can't tell
    ("Radiation-proof armor", None, "none"),
    ("Werewolf", None, "none"),                       # not ours
])
def test_the_zone_beast_is_a_fierce_one_of_the_fight_setting(pick: str, beast: int | None, why: str) -> None:
    b = Picker(pick)
    got, reason = zonefarm.zone_beast(as_bot(b), [dict(r) for r in ROWS])
    assert (got["id"] if got else None) == beast and reason == why


def test_an_expired_beast_is_not_used() -> None:
    old = _row(9, "Shadow Wolf", "fierce", expires_at=1)
    assert zonefarm.zone_beast(as_bot(Picker("auto")), [old]) == (None, "none")


# ------------------------------------------------------------------ nobody else touches the beast

class Panel:
    """The beast panel of a bot without the rest: what beasts.ensure, off and wear use."""

    def __init__(self, rows: list[dict[str, Any]], **profile: Any) -> None:
        self.rows = rows
        self.p = dict(settings.PROFILE_DEFAULTS, **profile)
        self.zone = hazards.ZoneState()
        self.clock = Clock(1000.0)
        self.beasts_refused: dict[int, float] = {}
        self.last_beast_change, self.last_combat, self.last_attacked = 0.0, 0.0, 0.0
        self.cursor, self.presses = 0, 0
        self.lines: list[str] = []

    @property
    def a(self) -> Panel:
        return self

    def json(self, line: str) -> Any:
        return [dict(r) for r in self.rows] if line == "mem beasts" else {}

    def me(self) -> dict[str, Any]:
        return {}

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)

    def panel_cursor(self, panel: int, index: int, size: int) -> bool:
        self.cursor = index
        return True

    def key(self, k: str, ms: int = 60) -> None:
        self.presses += 1
        row = self.rows[self.cursor]
        was = row["active"]
        for r in self.rows:
            r["active"] = False
        row["active"] = not was

    def sleep(self, seconds: float) -> None:
        self.clock.advance(seconds)

    def active(self) -> str | None:
        return next((r["name"] for r in self.rows if r["active"]), None)


def _panel(active: int | None = None, **profile: Any) -> Panel:
    rows = [_row(1, "Shadow Wolf", "fierce", level=90), _row(2, "Iron Beetle", "fierce", level=45),
            _row(3, "Wind Spirit Guardian", "swift", speed=4.2), _row(4, "Lord", "swift", speed=3.0, free=True)]
    for r in rows:
        r["active"] = r["id"] == active
    return Panel(rows, **profile)


@pytest.mark.parametrize("state,how,mounting,leaving", [
    (hazards.IN, "beast", False, None), (hazards.LEAVING, "beast", False, None),
    (hazards.WANT, "", True, None), (hazards.OUT, "", False, dangerzones.FIRE),
])
def test_no_other_part_of_the_bot_swaps_or_removes_the_zone_beast(state: str, how: str, mounting: bool,
                                                                  leaving: str | None) -> None:
    b = _panel(active=1, fight_beast="Iron Beetle", speed_beast="auto")
    b.zone.state, b.zone.how, b.zone.mounting, b.zone.leaving = state, how, mounting, leaving
    for purpose in (beasts.FIGHT, beasts.TRAVEL):
        beasts.ensure(as_bot(b), purpose)
    beasts.off(as_bot(b))
    assert b.presses == 0 and b.active() == "Shadow Wolf"
    assert beasts.take_off(as_bot(b)) and b.active() is None          # only the zone farming takes it off


def test_a_character_handed_over_keeps_its_beast() -> None:
    b = _panel(active=1)
    b.zone.handed_over = True
    beasts.off(as_bot(b))
    assert b.active() == "Shadow Wolf"


@pytest.mark.parametrize("state", [hazards.WANT, hazards.RECHARGE])
def test_no_beast_that_costs_power_goes_on_while_it_refills_for_a_zone(state: str) -> None:
    b = _panel(fight_beast="auto", speed_beast="auto")
    b.zone.state = state
    beasts.ensure(as_bot(b), beasts.FIGHT)
    assert b.active() is None
    beasts.ensure(as_bot(b), beasts.TRAVEL)
    assert b.active() == "Lord"                    # a free Swift costs no fusion power
    b.rows[3]["active"] = False
    b.p["speed_beast"] = "Wind Spirit Guardian"
    b.clock.advance(beasts.GAP)
    beasts.ensure(as_bot(b), beasts.TRAVEL)
    assert b.active() is None and "on foot: the fusion power is kept for the danger zone" in b.lines


def test_a_swift_beast_still_comes_off_for_a_fight_while_the_power_is_kept() -> None:
    b = _panel(active=3, fight_beast="auto")
    b.zone.state = hazards.RECHARGE
    beasts.ensure(as_bot(b), beasts.FIGHT)
    assert b.active() is None


def test_out_of_a_visit_the_beasts_work_as_before() -> None:
    b = _panel(fight_beast="auto")
    beasts.ensure(as_bot(b), beasts.FIGHT)
    assert b.active() == "Shadow Wolf"
    b.clock.advance(beasts.GAP)
    beasts.off(as_bot(b))
    assert b.active() is None


def test_the_zone_farming_puts_its_beast_on_after_a_quiet_moment() -> None:
    b = _panel()
    b.zone.mounting = True
    b.last_attacked = b.clock.time()
    assert not beasts.wear(as_bot(b), 1) and b.presses == 0          # attacked: not now, and no refusal
    b.clock.advance(beasts.QUIET + 1)
    assert beasts.wear(as_bot(b), 1) and b.active() == "Shadow Wolf"
    assert beasts.wear(as_bot(b), 1) and b.presses == 1              # already on: nothing pressed
    assert not beasts.wear(as_bot(b), 77)


# ------------------------------------------------------------------ the guard of a protected character

class Visitor:
    """What engine/hazards and zonefarm read of a bot farming inside a zone."""

    def own_hp(self, me: dict[str, Any]) -> tuple[float, float]:
        return me.get("hp", 0), me.get("maxhp") or 1       # (no Swift beast's HP to take off here)

    def __init__(self, mid: int, x: float, y: float) -> None:
        self.mid, self.pos, self.clock = mid, (x, y), Clock()
        self.zone = hazards.ZoneState()
        self.zone.farm = mid
        self.p = dict(settings.PROFILE_DEFAULTS, hazard_farm=True)
        self.in_fight = False
        self.walk_target: tuple[int, tuple[int, int]] | None = None
        self.talents = ["Poison Immunity"]
        self.walked: list[tuple[float, float]] = []
        self.lines: list[str] = []
        self.agent_sheet = False
        self.tally: stats.Tally | None = None

    @property
    def a(self) -> Visitor:
        return self

    def json(self, line: str) -> Any:
        if line == "mem skills":
            return {"talents": [{"id": 1, "b": 1, "name": t} for t in self.talents]}
        return []

    def map_id(self) -> int:
        return self.mid

    def me(self) -> dict[str, Any]:
        return {"x": self.pos[0], "y": self.pos[1], "hp": 1000, "maxhp": 1000}

    def snap(self) -> dict[str, Any]:
        return {"self": self.me(), "map": {"id": self.mid}, "entities": []}

    def attackers(self) -> set[int]:
        return set()

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)

    def walk_to(self, cell: tuple[float, float], map_change: bool = False, near: Any = None) -> str:
        self.walked.append(cell)
        self.pos = (float(cell[0]), float(cell[1]))
        return "arrived"

    def has_hearthstone(self) -> bool:
        return False


def _in_talent(b: Visitor) -> None:
    st = b.zone
    st.state, st.how, st.mid, st.kind, st.name = hazards.IN, "talent", SWAMP, dangerzones.POISON, "Poison Swamp"


def test_a_protected_character_in_a_zone_is_not_walked_out() -> None:
    b = Visitor(SWAMP, 28, 212)
    _in_talent(b)
    assert not hazards.guard(as_bot(b), b.snap()) and not hazards.must_leave(as_bot(b), b.snap())
    assert not hazards.inside(as_bot(b)) and hazards.leave(as_bot(b)) and not b.walked
    assert hazards.open_kinds(b, SWAMP) == {dangerzones.POISON}
    assert hazards.ground(b, SWAMP).walk[212, 28] and not atlas.model(SWAMP).walk[212, 28]
    assert not hazards.open_kinds(b) and not hazards.open_kinds(b, FIRE)      # only on its own map
    assert not hazards.ground(b, FIRE).walk[290, 110]
    assert not hazards.blocks_walk(as_bot(b), b.snap(), {"x": 14.0, "y": 212.0})
    assert hazards.monsters_inside(as_bot(b), b.snap(), [{"id": -1, "x": 20.0, "y": 212.0}]) == frozenset()


def test_found_inside_already_protected_it_farms_there() -> None:
    b = Visitor(SWAMP, 28, 212)
    assert not hazards.guard(as_bot(b), b.snap()) and not b.walked
    assert b.zone.state == hazards.IN and b.zone.how == "talent"
    assert "in Poison Swamp, protected by Poison Immunity" in b.lines


@pytest.mark.parametrize("change", ["off", "no talent", "not farming", "another map's farm", "on a trip"])
def test_found_inside_without_protection_it_walks_out(change: str) -> None:
    b = Visitor(SWAMP, 28, 212)
    if change == "off":
        b.p["hazard_farm"] = False
    elif change == "no talent":
        b.talents = []
    elif change == "not farming":
        b.zone.farm = None
    elif change == "on a trip":
        b.traveling = True                                                      # type: ignore[attr-defined]
    else:
        b.zone.farm = LAVA
    assert hazards.guard(as_bot(b), b.snap()) and b.walked
    assert not hazards.zone_name_at(SWAMP, *b.pos) and b.zone.state == hazards.OUT


def test_a_reason_to_leave_walks_it_out_and_ends_the_visit() -> None:
    b = Visitor(SWAMP, 28, 212)
    _in_talent(b)
    b.zone.due, b.zone.due_at = "talent", b.clock.time()
    assert hazards.pulled_in(as_bot(b), b.me()) and hazards.must_leave(as_bot(b), b.snap())
    assert hazards.guard(as_bot(b), b.snap()) and b.walked and b.zone.state == hazards.OUT
    assert "in Poison Swamp - leaving it" in b.lines and "out of Poison Swamp" in b.lines


def test_a_reason_to_leave_outside_the_zone_closes_it_without_a_walk() -> None:
    b = Visitor(SWAMP, 60, 212)
    _in_talent(b)
    b.zone.due = "off"
    b.walk_target = (SWAMP, (28, 212))
    assert hazards.pulled_in(as_bot(b), b.me()) and hazards.inside(as_bot(b))    # the walk in breaks off
    hazards.require_out(as_bot(b))
    assert not b.walked and b.zone.state == hazards.OUT and not hazards.open_kinds(b, SWAMP)


def test_low_power_lets_a_fight_under_way_finish_for_a_while() -> None:
    b = Visitor(LAVA, 30, 150)
    st = b.zone
    st.state, st.how, st.mid, st.due, st.due_at, st.power = hazards.IN, "beast", LAVA, "power", b.clock.time(), 10.0
    b.in_fight = True
    assert not hazards.due_now(b, st)
    st.power = hazards.FIGHT_FLOOR
    assert hazards.due_now(b, st)
    st.power = 10.0
    b.clock.advance(hazards.FINISH_FIGHT)
    assert hazards.due_now(b, st)
    b.in_fight, st.due = False, "beast"
    assert hazards.due_now(b, st)


def test_max_hp_lowered_by_a_beast_coming_off_is_no_hit() -> None:
    b = Visitor(SWAMP, 49, 212)
    b.zone.farm = None
    b._snap_map_id = SWAMP                                                       # type: ignore[attr-defined]
    hazards.watch_hp(as_bot(b), {"hp": 190_000, "maxhp": 190_000})
    hazards.watch_hp(as_bot(b), {"hp": 110_000, "maxhp": 110_000})               # capped: nothing lost
    assert b.zone.alarm == -math.inf
    hazards.watch_hp(as_bot(b), {"hp": 70_000, "maxhp": 110_000})                 # 36 % gone
    assert b.zone.alarm == b.clock.time()


def test_farming_inside_a_hit_with_the_protection_there_changes_nothing() -> None:
    b = Visitor(SWAMP, 28, 212)
    _in_talent(b)
    b._snap_map_id = SWAMP                                                       # type: ignore[attr-defined]
    b.zone.entered_at = b.clock.time()
    hazards.watch_hp(as_bot(b), {"hp": 1000, "maxhp": 1000})
    hazards.watch_hp(as_bot(b), {"hp": 790, "maxhp": 1000})
    b.clock.advance(0.1)
    zonefarm.watch(as_bot(b), {"x": 28.0, "y": 212.0, "hp": 790, "maxhp": 1000})
    assert not b.zone.due and b.zone.alarm == -math.inf and b.zone.state == hazards.IN


@pytest.mark.parametrize("sheet,power", [
    ({"fusion": 55.5, "age": 3}, 55.5),
    ({"fusion": 55.5, "age": 13}, None),
    ({"fusion": -1, "age": 1}, None),
    (None, None),
])
def test_the_power_read_to_leave_on_is_fresh(sheet: dict[str, Any] | None, power: float | None) -> None:
    assert zonefarm.fresh_power(as_bot(object()), {"sheet": sheet} if sheet else {}) == power
    assert zonefarm.fresh_power(as_bot(object()), {"points": {"fusion": 40, "age_ms": 2000}}) == 40.0


# ------------------------------------------------------------------ whole visits in the pretend game

def _game(sim_env: Callable[..., simgame.SimGame], mid: int, at: tuple[float, float], *, monsters: int = 25,
          beast: str | None = "Shadow Wolf", talents: tuple[str, ...] = (),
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
    p.update({"fight_beast": beast or "none"}, **profile)
    bot = Bot(AgentLink(pid=os.getpid(), run_dir=paths.AGENT_RUN), p, log, threading.Event(), clock=game.clock)
    bot.agent_version, bot.agent_act, bot.agent_sheet = 99, True, True
    return game, bot, said


def _lines(said: Said, start: str) -> list[str]:
    return [line for line, _speak in said if line.startswith(start)]


def _watch(game: simgame.SimGame, every: float, call: Callable[[], object], times: int = 2000) -> None:
    for n in range(1, times):
        game.at.append((game.clock.time() + every * n, call))


def _safe_at_the_end(game: simgame.SimGame) -> None:
    w = game.world
    assert w.truth["zone_hits"] == 0 and w.truth["deaths"] == 0
    assert w.truth["bare_longest"] <= 3, w.truth["bare_longest"]     # (a step over an edge, walked back at once)
    assert not w.in_zone() and not game.held_keys()


def test_whole_cycles_on_the_lava_with_the_beast(sim_env: Callable[..., simgame.SimGame]) -> None:
    """Leave at 90 to keep the cycle short: in, out at the line, the beast off outside, refilled, and
    in again - never a pulse, never in the lava without the beast."""
    game, bot, said = _game(sim_env, LAVA, LAVA_SIDE, hazard_exit_power=90)
    inside: list[bool] = []
    _watch(game, 2.0, lambda: inside.append(game.world.in_zone()))
    bot.farm(LAVA, minutes=16)
    w = game.world
    _safe_at_the_end(game)
    assert any(inside) and w.truth["kills"] > 0 and w.truth["beast_ran_out"] == 0
    assert len(_lines(said, "in lava lake, protected by Shadow Wolf")) >= 2
    assert _lines(said, "fusion power 90: leaving lava lake") or _lines(said, "fusion power 89: leaving lava lake")
    assert w.truth["fusion_low"] >= 85, w.truth["fusion_low"]
    assert _lines(said, "got off Shadow Wolf")
    spoken = [line for line, speak in said if speak and line.startswith("in lava lake, protected")]
    assert len(spoken) == 1


def test_the_talent_farms_the_swamp_without_a_beast(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, SWAMP, SWAMP_SIDE, monsters=0, beast=None, talents=("Poison Immunity",))
    w = game.world
    rect = (8.0, 192.0, 47.0, 231.0)
    for i in range(8):
        w.monsters[-200 - i] = simgame.Monster(-200 - i, 38.0 + i, 205.0 + 2 * i, rect, 55)
    inside: list[bool] = []
    _watch(game, 1.0, lambda: inside.append(w.in_zone()))
    bot.farm(SWAMP, minutes=4)
    _safe_at_the_end(game)
    assert any(inside) and w.truth["kills"] >= 3
    assert _lines(said, "in Poison Swamp, protected by Poison Immunity")
    assert w.truth["beasts_on"] == 0


@pytest.mark.parametrize("beast,hazard_farm,line", [
    (None, True, "choose a Fierce fusion beast to fight in lava lake"),
    ("Wind Spirit Guardian", True, "Wind Spirit Guardian is a Swift: its skills would be off - not used in lava lake"),
    ("Shadow Wolf", False, ""),
])
def test_without_protection_or_the_choice_it_stays_out(sim_env: Callable[..., simgame.SimGame], beast: str | None,
                                                       hazard_farm: bool, line: str) -> None:
    game, bot, said = _game(sim_env, LAVA, LAVA_SIDE, beast=beast, hazard_farm=hazard_farm)
    bot.farm(LAVA, minutes=3)
    _safe_at_the_end(game)
    assert bot.zone.state == hazards.OUT and not _lines(said, "in lava lake, protected")
    if line:
        assert [speak for text, speak in said if text == line] == [True]
    else:
        assert not _lines(said, "choose a Fierce")


def test_a_beast_dropped_inside_walks_us_out(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, LAVA, LAVA_SIDE)
    w = game.world
    dropped: list[float] = []
    out: list[float] = []

    def drop() -> None:
        if not dropped and w.in_zone() and any(b["active"] for b in w.beasts):
            w.unfuse(w.beasts[0])
            dropped.append(game.clock.time())
        elif dropped and not out and not w.in_zone():
            out.append(game.clock.time())
    _watch(game, 0.5, drop, times=1200)
    bot.farm(LAVA, minutes=5)
    assert dropped and out and out[0] - dropped[0] < 30.0
    assert w.truth["deaths"] == 0 and w.truth["zone_hits"] <= 2
    assert _lines(said, "Shadow Wolf is off: leaving lava lake")
    assert [speak for line, speak in said if line == "in lava lake - leaving it"][:1] == [True]


def test_a_big_hit_from_something_else_changes_nothing_on_the_beast(sim_env: Callable[..., simgame.SimGame],
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    game, bot, said = _game(sim_env, LAVA, LAVA_SIDE)
    w = game.world

    def still(m: simgame.Monster, now: float, dt: float) -> None:
        pass                                             # (no monster casts)
    monkeypatch.setattr(w, "_monster", still)
    struck: list[float] = []

    def strike() -> None:
        if not struck and w.in_zone() and bot.zone.state == hazards.IN:
            w.hp = int(w.hp - w.maxhp * 0.3)             # a hit no monster cast, the beast on
            struck.append(game.clock.time())
    _watch(game, 0.5, strike, times=1200)
    bot.farm(LAVA, minutes=4)
    assert struck and w.truth["deaths"] == 0 and w.truth["zone_hits"] == 0
    assert not _lines(said, "in lava lake - leaving it") and not _lines(said, "Shadow Wolf did not protect us")


def test_a_talent_lost_inside_walks_us_out(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, SWAMP, SWAMP_SIDE, monsters=0, beast=None, talents=("Poison Immunity",))
    w = game.world
    for i in range(6):
        w.monsters[-200 - i] = simgame.Monster(-200 - i, 30.0 + i, 210.0 + i, (8.0, 192.0, 47.0, 231.0), 55)
    lost: list[float] = []

    def lose() -> None:
        if not lost and w.in_zone():
            w.talents.clear()
            lost.append(game.clock.time())
    _watch(game, 0.5, lose, times=1200)
    bot.farm(SWAMP, minutes=4)
    assert lost and not w.in_zone() and w.truth["deaths"] == 0 and w.truth["zone_hits"] <= 1
    assert _lines(said, "Poison Immunity can't be confirmed: leaving Poison Swamp")


def test_a_stop_inside_with_the_beast_on_says_it(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, LAVA, LAVA_SIDE)
    w = game.world

    def stop() -> None:
        if bot.zone.state == hazards.IN and w.in_zone() and not bot.stop_event.is_set():
            bot.stop_event.set()                                               # type: ignore[attr-defined]
    _watch(game, 0.5, stop, times=1200)
    with pytest.raises(Stopped):
        bot.farm(LAVA, minutes=8)
    assert w.in_zone() and any(b["active"] for b in w.beasts) and not game.held_keys()
    stops = [(line, speak) for line, speak in said if line.startswith("stopped inside lava lake")]
    got = re.fullmatch(r"stopped inside lava lake: leave it yourself \(Shadow Wolf comes off in about (\d+) minutes\)",
                       stops[0][0])
    assert len(stops) == 1 and stops[0][1] and got and abs(int(got[1]) - w.fusion // 3) <= 1
    assert bot.zone.state == hazards.OUT and bot.zone.farm is None


# ------------------------------------------------------------------ and when things go otherwise

def test_a_death_inside_says_the_zone_and_keeps_nothing_back() -> None:
    b = Visitor(LAVA, 30, 150)
    st = b.zone
    st.state, st.how, st.mid, st.kind, st.name, st.beast = (hazards.IN, "beast", LAVA, dangerzones.FIRE,
                                                           "lava lake", (501, "Shadow Wolf"))
    assert hazards.died_inside(as_bot(b)) == "lava lake"
    hazards.reset(as_bot(b))
    assert st.state == hazards.OUT and not st.blocks_beast() and not st.holds_beast()


def test_a_death_among_monsters_inside_is_not_the_protection_failing() -> None:
    b = Visitor(SWAMP, 28, 212)
    _in_talent(b)
    b.attackers = lambda: {-5}                                                  # type: ignore[method-assign]
    assert hazards.died_inside(as_bot(b)) == "Poison Swamp" and b.zone.state == hazards.IN


def test_a_trip_taken_while_waiting_to_go_in_ends_the_wait() -> None:
    b = Visitor(LAVA, 40, 83)
    st = b.zone
    st.state, st.mounted, st.beast = hazards.WANT, False, (501, "Shadow Wolf")
    hazards.require_out(as_bot(b))
    assert st.state == hazards.OUT and not b.walked
    st.state = hazards.RECHARGE
    hazards.require_out(as_bot(b))
    assert st.state == hazards.RECHARGE                          # the power goes on refilling


@pytest.mark.parametrize("age,left_for", [(1, ""), (99, "unread")])
def test_no_fresh_power_inside_for_too_long_leaves(age: int, left_for: str) -> None:
    b = Visitor(LAVA, 30, 150)
    st = b.zone
    st.state, st.how, st.mid, st.beast = hazards.IN, "beast", LAVA, (501, "Shadow Wolf")
    st.power_at = st.entered_at = b.clock.time()
    rows = [{"id": 501, "name": "Shadow Wolf", "active": True}]
    b.json = lambda line: rows if line == "mem beasts" else {}                     # type: ignore[method-assign]
    b.ask_sheet = lambda force=False: None                                        # type: ignore[attr-defined]
    b.resumed_at = 0.0                                                            # type: ignore[attr-defined]
    b.clock.advance(zonefarm.STALE + 1)
    me = {"x": 30.0, "y": 150.0, "hp": 1000, "maxhp": 1000, "sheet": {"fusion": 80, "age": age}}
    zonefarm.watch(as_bot(b), me)
    assert st.due == left_for


def test_an_unreadable_talent_leaves_only_after_a_while() -> None:
    b = Visitor(SWAMP, 28, 212)
    _in_talent(b)
    b.resumed_at = 0.0                                                            # type: ignore[attr-defined]
    b.zone.talent_at = b.clock.time()
    b.json = lambda line: {"error": "busy"}                                      # type: ignore[method-assign]
    zonefarm.watch(as_bot(b), b.me())
    assert not b.zone.due
    b.clock.advance(zonefarm.STALE + 1)
    zonefarm.watch(as_bot(b), b.me())
    assert b.zone.due == "talent"
    assert "Poison Immunity can't be confirmed: leaving Poison Swamp" in b.lines


def test_inside_the_ready_loop_goes_through_the_zone_and_points_inside_it_are_kept() -> None:
    drawn = [(20, 212), (60, 212)]
    closed = [(56, 212), (60, 212)]
    b = Visitor(SWAMP, 49, 212)
    b.zone.loop = drawn
    assert zonefarm.loop_now(as_bot(b), closed) == closed
    _in_talent(b)
    assert zonefarm.loop_now(as_bot(b), closed) == drawn and zonefarm.patrol_area(as_bot(b), None) is None
    b.zone.how = "beast"
    assert zonefarm.patrol_area(as_bot(b), None) == (8.0, 192.0, 47.0, 231.0)
    assert zonefarm.patrol_area(as_bot(b), (40.0, 200.0, 90.0, 260.0)) == (40.0, 200.0, 47.0, 231.0)
    assert zonefarm.patrol_area(as_bot(b), (60.0, 200.0, 90.0, 260.0)) == (60.0, 200.0, 90.0, 260.0)


class Points(FarmingMixin):
    def __init__(self, hazard_farm: bool) -> None:
        self.p = dict(settings.PROFILE_DEFAULTS, hazard_farm=hazard_farm)

    def me(self) -> dict[str, Any]:
        return {"x": 60.0, "y": 212.0}

    def log(self, line: str, speak: bool = False) -> None:
        pass


def test_patrol_points_in_a_zone_are_walked_only_while_we_farm_it() -> None:
    points = [(28, 212), (60, 212)]                    # the first in the swamp, 20 cells from its edge
    walked, drawn = Points(True)._point_loops(SWAMP, points)
    assert drawn == points and walked and all(atlas.model(SWAMP).ok(*c) for c in walked)
    walked, drawn = Points(False)._point_loops(SWAMP, points)
    assert walked == drawn and walked and all(atlas.model(SWAMP).ok(*c) for c in walked)


def test_a_walk_under_way_stops_when_the_zone_closes_under_it() -> None:
    class Walker(WalkingMixin):
        def __init__(self) -> None:
            self.zone = hazards.ZoneState()

        def _left_map(self, mid: int) -> bool:
            return False
    w = Walker()
    _in_talent(as_bot(w))                                                        # type: ignore[arg-type]
    opened = hazards.open_kinds(w, SWAMP)
    assert opened and w._walk_over(SWAMP, opened) is None
    w.zone.state = hazards.OUT
    assert w._walk_over(SWAMP, opened) == "near"


def test_a_wait_by_message_leaves_the_zone_first(monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []

    def out(bot: Any) -> None:
        order.append("out")

    def who(bot: Any) -> tuple[str, int, str]:
        return "a@example.invalid", 1, "s1"

    def gone(bot: Any) -> str:
        order.append("logout")
        return "no"
    monkeypatch.setattr(hazards, "require_out", out)
    monkeypatch.setattr(logout, "account", who)
    monkeypatch.setattr(logout, "log_out", gone)
    b = Visitor(SWAMP, 28, 212)
    b.let_go = lambda: None                                                       # type: ignore[attr-defined]
    logout.wait_out(as_bot(b), 5, "Hero", lambda line: None)
    _in_talent(b)
    logout.wait_out(as_bot(b), 5, "Hero", lambda line: None)
    assert order == ["logout", "out", "logout"]


def test_the_setting_turned_off_inside_walks_us_out(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, LAVA, LAVA_SIDE)
    w = game.world
    off: list[float] = []

    def turn_off() -> None:
        if not off and bot.zone.state == hazards.IN and w.in_zone():
            bot.p["hazard_farm"] = False
            off.append(game.clock.time())
    _watch(game, 0.5, turn_off, times=1200)
    bot.farm(LAVA, minutes=6)
    _safe_at_the_end(game)
    assert off and _lines(said, "farming inside zones is off: leaving lava lake")
    assert len(_lines(said, "in lava lake, protected")) == 1


def test_a_trip_from_inside_walks_out_and_takes_the_beast_off(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, _said = _game(sim_env, LAVA, LAVA_SIDE)
    w = game.world
    trips: list[tuple[bool, bool]] = []

    def trip(b: Bot) -> None:
        b.travel(LAVA)                                        # (a restock or a full bag does the same)
        trips.append((w.in_zone(), any(row["active"] for row in w.beasts)))

    def ask() -> None:
        if not trips and bot.zone.state == hazards.IN and w.in_zone() and bot.requests.empty():
            bot.requests.put(trip)
    _watch(game, 0.5, ask, times=1200)
    bot.farm(LAVA, minutes=6)
    _safe_at_the_end(game)
    assert trips and trips[0] == (False, False)


@pytest.mark.parametrize("why,line", [
    ("refused", "Shadow Wolf wouldn't go on - staying out of lava lake"),
    ("old agent", "fusion power can't be read (the game's agent is too old: update it) - staying out of the zones"),
    ("sheet asked", "fusion power can't be read - staying out of lava lake"),   # (a new agent: it failed)
])
def test_a_beast_that_cannot_go_in_keeps_us_out(sim_env: Callable[..., simgame.SimGame],
                                                monkeypatch: pytest.MonkeyPatch, why: str, line: str) -> None:
    game, bot, said = _game(sim_env, LAVA, LAVA_SIDE)
    w = game.world

    def never(beast: dict[str, Any]) -> None:
        pass
    if why == "refused":
        monkeypatch.setattr(w, "_use_beast", never)
    else:
        bot.agent_sheet = False
        if why == "old agent":
            bot.agent_version = 42
    bot.farm(LAVA, minutes=5)
    _safe_at_the_end(game)
    assert not _lines(said, "in lava lake, protected")
    assert [speak for text, speak in said if text == line][:1] == [True]


def test_without_red_potions_full_health_before_the_beast_is_enough(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, LAVA, LAVA_SIDE, monsters=8)
    w = game.world
    del w.bag["Large Red Potion"]
    for row in list(w.monsters):
        m = w.monsters[row]
        m.hit_at = 1e18                                  # (nothing bites: HP stays full)
    w.want_monsters = 0
    bot.farm(LAVA, minutes=4)
    _safe_at_the_end(game)
    assert _lines(said, "in lava lake, protected by Shadow Wolf")


# ------------------------------------------------------------------ on the way in, one step at a time

class Keeper(Visitor):
    """A bot waiting outside the lava with its beast panel, its potions and a monster in the lava."""

    def __init__(self, hp: int = 1000, power: float = 100.0, red: bool = True, **profile: Any) -> None:
        super().__init__(LAVA, *LAVA_SIDE)
        self.talents = []
        self.agent_sheet = True
        self.p.update({"fight_beast": "Shadow Wolf"}, **profile)
        self.rows = [{"id": 501, "name": "Shadow Wolf", "active": False, "usable_at": 0, "expires_at": 0}]
        self.hp, self.maxhp, self.power = hp, 1000, power
        self.red = ("1", "Large Red Potion") if red else (None, None)
        self.works = True                          # the game takes the beast panel's use key
        self.hit_by: set[int] = set()
        self.last_combat = self.last_attacked = -1e9
        self.last_beast_change = self.resumed_at = 0.0
        self.last_hp_key = -1e9
        self.beasts_refused: dict[int, float] = {}
        self.farm_filter: tuple[None, str, str, list[tuple[float, float, float, float]]] = (None, "", "", [])
        self.spot_no_go: list[tuple[float, float, float]] = []
        self.skip: dict[int, float] = {}
        self.skip_names: dict[tuple[int, str], float] = {}
        self.cursor = 0
        zone = atlas.model(LAVA).zone
        ys, xs = np.nonzero(zone)
        i = int(np.argmin(np.hypot(xs - LAVA_SIDE[0], ys - LAVA_SIDE[1])))
        self.monsters = [{"id": -1, "kind": "monster", "name": "Red Ant", "hp": 100, "maxhp": 100,
                          "x": float(xs[i]), "y": float(ys[i])}]

    def json(self, line: str) -> Any:
        if line == "mem beasts":
            return [dict(r) for r in self.rows]
        return {"talents": []}

    def me(self) -> dict[str, Any]:
        return {"x": self.pos[0], "y": self.pos[1], "hp": self.hp, "maxhp": self.maxhp,
                "sheet": {"fusion": self.power, "age": 0}}

    def snap(self) -> dict[str, Any]:
        return {"self": self.me(), "map": {"id": self.mid}, "entities": self.monsters}

    def attackers(self) -> set[int]:
        return self.hit_by

    def ask_sheet(self, force: bool = False) -> None:
        pass

    def panel_cursor(self, panel: int, index: int, size: int) -> bool:
        self.cursor = index
        return True

    def key(self, k: str, ms: int = 60) -> None:
        if self.works:
            row = self.rows[self.cursor]
            row["active"] = not row["active"]
            self.maxhp += 100 if row["active"] else -100           # max HP with the beast; HP as it was
            self.hp = min(self.hp, self.maxhp)

    def sleep(self, seconds: float) -> None:
        self.clock.advance(seconds)

    def potion(self, kind: str) -> tuple[str | None, str | None]:
        return self.red

    def potion_plan(self, kind: str, top: float) -> tuple[float, float, None]:
        return 80.0, 11.0, None

    def drink(self, kind: str, name: str | None, key: str | None) -> bool:
        self.hp = min(self.maxhp, self.hp + 200)
        return True

    def bag_in_fight(self) -> bool:
        return True

    def look_after(self, me: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.me()

    def on(self) -> bool:
        return any(r["active"] for r in self.rows)

    def at_the_monster(self) -> tuple[float, float]:
        return float(self.monsters[0]["x"]), float(self.monsters[0]["y"])      # (in the lava)

    def steps(self, n: int = 1) -> None:
        for _i in range(n):
            zonefarm.tick(as_bot(self), self.snap())
            self.clock.advance(3.0)


def _until_in(b: Keeper, steps: int = 6) -> None:
    for _i in range(steps):
        if b.zone.state == hazards.IN:
            return
        b.steps()


@pytest.mark.parametrize("hp,red", [(1000, True), (900, True), (1000, False)])
def test_in_once_the_beast_is_on_and_hp_is_back(hp: int, red: bool) -> None:
    """The beast raises max HP only: a red potion fills up to 95 %, or without one full before is
    enough."""
    b = Keeper(hp=hp, red=red)
    _until_in(b)
    assert b.zone.state == hazards.IN and b.zone.how == "beast" and b.on()
    assert not atlas.model(LAVA).in_zone(*b.pos)                              # put on outside
    assert hazards.zone_distance(atlas.model(LAVA), hazards.cell_of(b.me())) >= zonefarm.ENTER_MARGIN
    assert "in lava lake, protected by Shadow Wolf" in b.lines


def test_without_potions_and_not_full_it_waits_and_never_puts_the_beast_on() -> None:
    """The HP wait isn't for the power: the fight beast stays free meanwhile."""
    b = Keeper(hp=900, red=False)
    b.steps(8)
    assert b.zone.state == hazards.OUT and not b.on() and not b.zone.blocks_beast()
    assert b.lines.count("not enough HP to go into lava lake yet") == 1
    b.hp = 1000
    _until_in(b)
    assert b.zone.state == hazards.IN


def test_too_little_hp_with_the_beast_and_no_potion_to_drink_takes_it_off_again() -> None:
    b = Keeper(hp=1000)
    b.drink = lambda kind, name, key: False                                   # type: ignore[method-assign]
    b.steps(2)
    b.rows[0]["active"], b.maxhp = True, 2000                                 # on already, HP now 50 %
    b.zone.entry_until = -1.0
    b.steps(1)
    b.clock.advance(zonefarm.FILL_WAIT)
    b.steps(2)
    assert b.zone.state != hazards.IN and "not enough HP to go into lava lake yet" in b.lines


def test_a_beast_the_game_refuses_is_tried_again_later_and_less_often() -> None:
    b = Keeper()
    b.works = False
    b.steps(4)
    assert "Shadow Wolf wouldn't go on - staying out of lava lake" in b.lines and not b.on()
    first = b.zone.block_for
    b.clock.advance(first + 1)
    b.steps(4)
    assert b.zone.block_for == 2 * first and b.zone.state != hazards.IN


def test_attacked_while_filling_up_it_fights_then_goes_in() -> None:
    b = Keeper(hp=900)

    def drink(kind: str, name: str | None, key: str | None) -> bool:
        b.hit_by = {-1}                                                        # struck as we drink
        return True
    b.drink = drink                                                           # type: ignore[method-assign]
    b.steps(3)
    assert b.on() and b.zone.entry_until > b.clock.time() and b.zone.state == hazards.WANT
    del b.drink                                                                # (potions heal again)
    b.hit_by, b.hp, b.last_attacked = set(), 1000, b.clock.time() - 25.0
    b.power = 90.0                                        # (worn a while: less than the go back line)
    _until_in(b)
    assert b.zone.state == hazards.IN


def test_the_beast_on_with_too_little_power_comes_off_again() -> None:
    b = Keeper(hazard_exit_power=90)
    b.steps(1)
    b.ask_sheet = lambda force=False: setattr(b, "power", 60.0)               # type: ignore[method-assign]
    b.zone.power_read_at = b.clock.time() + 100                                # (the earlier reading stands)
    b.zone.power = 100.0
    b.steps(2)
    assert b.zone.state != hazards.IN and not b.on() and b.zone.block_for


def test_waiting_for_quiet_takes_no_new_monster_but_fights_what_strikes() -> None:
    b = Keeper()
    b.last_combat = b.clock.time()
    b.steps(1)
    assert zonefarm.tick(as_bot(b), b.snap())                                 # holding, or stepping back
    assert "waiting for a quiet moment" in b.lines
    zonefarm.tick(as_bot(b), b.snap())
    b.hit_by = {-1}
    b.monsters[0]["x"], b.monsters[0]["y"] = b.pos
    assert not zonefarm.tick(as_bot(b), b.snap())                             # the farm loop fights it
    b.hit_by = set()
    b.clock.advance(zonefarm.CALM_WAIT)
    b.last_combat = b.clock.time()
    assert not zonefarm.tick(as_bot(b), b.snap())                             # enough waiting: farm on


def test_a_recharge_takes_the_beast_off_and_waits_for_the_power() -> None:
    b = Keeper(power=40.0)
    b.zone.state = hazards.RECHARGE
    b.rows[0]["active"], b.maxhp = True, 1100
    b.steps(2)
    assert not b.on() and b.zone.state == hazards.RECHARGE
    assert any(line.startswith("fusion power 40: waiting for 100") for line in b.lines)
    b.power = 99.8
    b.clock.advance(zonefarm.RECHARGE_READ)
    b.steps(1)
    assert b.zone.state == hazards.WANT


def test_on_another_map_a_visit_inside_ends_and_a_recharge_goes_on() -> None:
    b = Keeper()
    _until_in(b)
    b.mid, b.pos = 1041, (100.0, 100.0)
    b.steps(1)
    assert b.zone.state == hazards.OUT and not b.on()
    b.zone.state = hazards.WANT
    b.rows[0]["active"], b.maxhp = True, 1100
    b.clock.advance(zonefarm.TAKE_OFF_AGAIN)
    b.steps(1)
    assert not b.on() and b.zone.state == hazards.WANT


@pytest.mark.parametrize("state", [hazards.WANT, hazards.RECHARGE])
def test_switched_off_the_cycle_stops(state: str) -> None:
    b = Keeper()
    b.zone.state = state
    b.p["hazard_farm"] = False
    b.steps(1)
    assert b.zone.state == hazards.OUT and not b.zone.blocks_beast()


def test_no_beast_taken_off_while_dead_or_in_a_zone() -> None:
    b = Keeper()
    b.rows[0]["active"] = True
    st = b.zone
    st.take_off, st.beast = True, (501, "Shadow Wolf")
    b.pos = b.at_the_monster()                                            # in the lava
    zonefarm._take_off_later(as_bot(b), st, urgent=True)
    b.pos, b.hp = LAVA_SIDE, 0                                           # dead
    zonefarm._take_off_later(as_bot(b), st, urgent=True)
    assert b.on() and st.take_off
    b.hp = 1000
    zonefarm._take_off_later(as_bot(b), st, urgent=True)
    assert not b.on() and not st.take_off


def test_found_inside_with_the_zone_beast_on_and_power_it_stays() -> None:
    b = Keeper()
    b.rows[0]["active"] = True
    b.pos = b.at_the_monster()
    assert not hazards.guard(as_bot(b), b.snap()) and b.zone.state == hazards.IN and not b.walked
    b = Keeper(power=8.0)                                                # ... but not under the leave line
    b.rows[0]["active"] = True
    b.pos = b.at_the_monster()
    assert hazards.guard(as_bot(b), b.snap()) and b.walked


@pytest.mark.parametrize("beast,line", [
    ("New Beast", "New Beast isn't in the bot's list of fusion beasts yet - not used in lava lake"),
    ("Wind Spirit Guardian", "Wind Spirit Guardian is a Swift: its skills would be off - not used in lava lake"),
])
def test_a_beast_that_cannot_fight_there_is_named(beast: str, line: str) -> None:
    b = Keeper(fight_beast=beast)
    b.rows.append({"id": 502, "name": beast, "active": False, "usable_at": 0, "expires_at": 0})
    b.steps(3)
    assert b.lines.count(line) == 1 and b.zone.state == hazards.OUT


def test_the_swamp_without_its_talent_or_a_beast_says_both() -> None:
    b = Keeper(fight_beast="none")
    b.mid, b.pos, b.zone.farm = SWAMP, SWAMP_SIDE, SWAMP
    b.steps(3)
    assert "Poison Immunity isn't activated: staying out of Poison Swamp" in b.lines
    assert "choose a Fierce fusion beast to fight in Poison Swamp" in b.lines
    b = Keeper(fight_beast="none")                               # the talents unreadable: not said to be off
    b.mid, b.pos, b.zone.farm = SWAMP, SWAMP_SIDE, SWAMP
    b.json = lambda line: [] if line == "mem beasts" else {"error": "busy"}       # type: ignore[method-assign]
    b.steps(3)
    assert not any("isn't activated" in line for line in b.lines)


def test_the_talent_taking_over_takes_off_a_beast_put_on_for_the_entry() -> None:
    b = Keeper()
    b.mid, b.pos, b.zone.farm = SWAMP, SWAMP_SIDE, SWAMP
    b.monsters = [_beside_us(30.0, 212.0)]
    b.zone.state, b.zone.mounted, b.zone.beast = hazards.WANT, True, (501, "Shadow Wolf")
    b.rows[0]["active"], b.maxhp = True, 1100
    b.json = lambda line: ([dict(r) for r in b.rows] if line == "mem beasts"      # type: ignore[method-assign]
                           else {"talents": [{"id": 1, "b": 1, "name": "Poison Immunity"}]})
    b.hp = 1100
    b.steps(1)
    assert b.zone.state == hazards.IN and b.zone.how == "talent"
    b.steps(1)
    assert not b.on()


def _beside_us(x: float, y: float) -> dict[str, Any]:
    return {"id": -1, "kind": "monster", "name": "Red Ant", "hp": 100, "maxhp": 100, "x": x, "y": y}


def test_no_prey_for_long_the_wait_to_go_in_is_given_up() -> None:
    b = Keeper(power=40.0)
    b.steps(1)
    assert b.zone.state == hazards.WANT
    b.power, b.monsters = 100.0, []
    b.clock.advance(zonefarm.REASON_FRESH + 1)
    b.steps(2)
    assert b.zone.state == hazards.OUT and not b.zone.blocks_beast()


def test_the_wait_to_go_in_ends_when_the_beast_is_gone() -> None:
    b = Keeper()
    b.steps(1)
    b.rows = []
    b.steps(1)
    assert b.zone.state == hazards.OUT and "choose a Fierce fusion beast to fight in lava lake" in b.lines


def test_another_beast_on_is_taken_off_while_the_power_refills() -> None:
    b = Keeper(power=40.0)
    b.rows.append({"id": 502, "name": "Iron Beetle", "active": True, "usable_at": 0, "expires_at": 0})
    b.maxhp = 1100
    b.zone.state = hazards.WANT
    b.steps(2)
    assert not b.on()


def test_the_step_away_from_the_zone_that_fails_is_not_tried_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    b = Keeper()

    def no_way(cell: tuple[float, float], map_change: bool = False, near: Any = None) -> str:
        raise NoWay("no way")
    b.walk_to = no_way                                                        # type: ignore[method-assign]
    b.steps(2)
    assert b.zone.state == hazards.WANT and b.zone.block_until > b.clock.time() and not b.on()


def test_a_beast_gone_right_after_it_went_on_counts_as_refused() -> None:
    b = Keeper()
    b.steps(1)

    def drop(force: bool = False) -> None:
        b.rows[0]["active"] = False
    b.ask_sheet = drop                                                        # type: ignore[method-assign]
    b.steps(2)
    assert b.zone.state != hazards.IN and "Shadow Wolf wouldn't go on - staying out of lava lake" in b.lines


def test_a_hit_with_the_beast_gone_is_the_beast_gone() -> None:
    b = Keeper()
    _until_in(b)
    st = b.zone
    b.rows[0]["active"] = False
    b.pos = b.at_the_monster()
    st.alarm = b.clock.time()
    zonefarm.watch(as_bot(b), b.me())
    assert st.due == "beast"


def test_a_trip_while_waiting_with_the_beast_on_takes_it_off() -> None:
    b = Keeper()
    b.zone.state, b.zone.mounted, b.zone.beast = hazards.WANT, True, (501, "Shadow Wolf")
    b.rows[0]["active"], b.maxhp = True, 1100
    hazards.require_out(as_bot(b))
    assert b.zone.state == hazards.OUT and not b.on()


# ------------------------------------------------------------------ walking out, blocked on the way

def _farming_in(bot: Bot, game: simgame.SimGame, mid: int, kind: str, name: str) -> None:
    """A farm of the zone under way on the beast, as engine/zonefarm leaves it."""
    game.world.fuse(game.world.beasts[0])
    st = bot.zone
    st.farm = st.mid = mid
    st.state, st.how, st.kind, st.name = hazards.IN, "beast", kind, name
    st.beast, st.mounted = (501, "Shadow Wolf"), True


def _ring(game: simgame.SimGame, monkeypatch: pytest.MonkeyPatch) -> None:
    """Monsters on the eight tiles round us, which they block, and that stay there."""
    w = game.world
    x, y = simgame.tile(w.x), simgame.tile(w.y)
    around = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]
    for i, (dx, dy) in enumerate(around):
        m = w.monsters[-200 - i] = simgame.Monster(-200 - i, x + dx, y + dy, (0.0, 0.0, 999.0, 999.0), 55)
        m.hp = m.maxhp = 6000
    w.solid = True

    def still(m: simgame.Monster, now: float, dt: float) -> None:
        pass
    monkeypatch.setattr(w, "_monster", still)


def test_a_protected_walk_out_fights_what_blocks_the_way(sim_env: Callable[..., simgame.SimGame],
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """Deep in the lava on the beast, monsters all round: the way out fights the ones in the way."""
    game, bot, said = _game(sim_env, LAVA, (47.0, 7.0), monsters=0)
    _farming_in(bot, game, LAVA, dangerzones.FIRE, "lava lake")
    _ring(game, monkeypatch)
    hazards.require_out(bot)
    w = game.world
    assert not w.in_zone() and w.truth["kills"] >= 1 and w.truth["zone_hits"] == 0
    assert _lines(said, "Sim Wolf is in the way - fighting it") and not game.held_keys()


class Fought(Visitor):
    """A walk out where every try is a long fight with what stands in the way."""

    def __init__(self, gets_out_on: int) -> None:
        super().__init__(SWAMP, 28, 212)
        _in_talent(self)
        self.gets_out_on = gets_out_on
        self.last_combat = -1e9
        self.fights = 0

    def walk_to(self, cell: tuple[float, float], map_change: bool = False, near: Any = None) -> str:
        for _fight in range(20):
            self.fights += 1
            self.clock.advance(30.0)
            self.last_combat = self.clock.time()
            if self.fights == self.gets_out_on:
                self.pos = (float(cell[0]), float(cell[1]))
                return "arrived"
            if near(self.me()):
                return "near"
        return "stuck"


def test_fights_on_the_way_out_do_not_use_up_the_walks_time() -> None:
    b = Fought(gets_out_on=3)                  # 90 s, all of it fighting what stands in the way
    hazards.require_out(as_bot(b))
    assert b.fights == 3 and atlas.model(SWAMP).in_zone(*b.pos) is None


def test_a_walk_out_that_only_fights_is_given_up_in_the_end() -> None:
    b = Fought(gets_out_on=99)
    with pytest.raises(Stopped):
        hazards.require_out(as_bot(b))
    assert b.fights == 4                       # (hazards.EXIT_MOST: 120 s, however much is fought)


@pytest.mark.parametrize("talent,due,leaving,clears", [
    (True, "power", True, True),            # the talent protects: what blocks us is fought
    (False, "talent", True, False),         # it can't be confirmed, no beast on: never
    (True, "power", False, False),          # not on a way out: the farm's own fights
])
def test_what_a_protected_walk_out_may_fight(talent: bool, due: str, leaving: bool, clears: bool) -> None:
    b = Visitor(SWAMP, 28, 212)
    _in_talent(b)
    b.talents = ["Poison Immunity"] if talent else []
    b.zone.due = due
    if leaving:
        b.zone.state, b.zone.leaving = hazards.LEAVING, dangerzones.POISON
    assert hazards.clearing(as_bot(b)) is clears


# ------------------------------------------------------------------ what can change around the visit

class Flaky(Keeper):
    """A keeper whose beast list comes back unreadable once when asked to (fail_next)."""

    def __init__(self, **kw: Any) -> None:
        super().__init__(**kw)
        self.fail_next = False

    def json(self, line: str) -> Any:
        if line == "mem self":
            return self.me()
        if line == "mem beasts" and self.fail_next:
            self.fail_next = False
            return {"error": "busy"}
        return super().json(line)

    def _where(self) -> tuple[int, float, float]:
        return self.mid, self.pos[0], self.pos[1]


def test_the_beast_gone_while_hp_fills_takes_no_one_in() -> None:
    """Filling HP runs our other jobs too (a `wait` by message logs out and back in): looked at again."""
    b = Keeper(hp=900)

    def drink(kind: str, name: str | None, key: str | None) -> bool:
        b.rows[0]["active"], b.maxhp, b.hp = False, 1000, 1000      # the beast comes off meanwhile
        return True
    b.drink = drink                                                           # type: ignore[method-assign]
    b.steps(3)
    assert b.zone.state != hazards.IN and not any(line.startswith("in lava lake, protected") for line in b.lines)


def test_once_in_the_first_reading_is_at_once() -> None:
    b = Keeper()
    _until_in(b)
    assert b.zone.read_at <= b.clock.time()


def test_no_quiet_moment_gives_the_visit_up_and_the_beast_back() -> None:
    """Monsters never let us have 20 quiet seconds: 90 s of waiting at most, then the fight beast is free
    again; the next quiet moment is still taken."""
    b = Keeper()
    b.last_combat = b.clock.time()
    free: list[bool] = []
    for _i in range(60):                                   # three minutes, never calm
        b.last_combat = b.clock.time()
        b.steps()
        free.append(not b.zone.blocks_beast())
    assert any(free) and free.count(False) * 3.0 <= zonefarm.CALM_WAIT + 9.0
    b.last_combat = -1e9                                   # quiet at last
    _until_in(b)
    assert b.zone.state == hazards.IN


@pytest.mark.parametrize("what", ["refused", "no way"])
def test_after_a_try_that_failed_the_beast_is_free(what: str) -> None:
    b = Keeper()
    if what == "refused":
        b.works = False
    else:
        b.pos = (float(LAVA_SIDE[0]) - 2.0, LAVA_SIDE[1])                     # too near: step back first

        def walk_to(cell: tuple[float, float], map_change: bool = False, near: Any = None) -> str:
            raise NoWay("no way")
        b.walk_to = walk_to                                                  # type: ignore[method-assign]
    b.steps(8)
    assert b.zone.block_until > b.clock.time() and b.zone.state == hazards.OUT and not b.zone.blocks_beast()


@pytest.mark.parametrize("state", [hazards.WANT, hazards.RECHARGE])
def test_the_beast_stays_on_while_something_attacks(state: str) -> None:
    b = Keeper(power=40.0)
    b.rows[0]["active"], b.maxhp, b.hit_by = True, 1100, {-1}
    b.zone.state = state
    b.steps(3)
    assert b.on()
    b.hit_by = set()
    b.steps(3)
    assert not b.on()


@pytest.mark.parametrize("state", [hazards.WANT, hazards.RECHARGE])
def test_attacks_that_never_stop_keep_a_refilling_beast_on_only_so_long(state: str) -> None:
    b = Keeper(power=40.0)
    b.rows[0]["active"], b.maxhp, b.hit_by = True, 1100, {-1}
    b.zone.state = state
    b.steps(4)                          # 9 s of attacks: still on
    assert b.on()
    b.steps(3)                          # past OFF_WAIT: off, though still attacked
    assert not b.on()


def test_a_busy_spot_still_lets_the_beast_refill(sim_env: Callable[..., simgame.SimGame]) -> None:
    """Something nearly always strikes there: the beast comes off all the same, the power comes back and
    we go in. (Waiting for a quiet moment to take it off, we never went in.)"""
    game, bot, said = _game(sim_env, LAVA, LAVA_SIDE, monsters=80)
    w = game.world
    w.fusion = 99.0
    w.fuse(w.beasts[0])
    bot.farm(LAVA, minutes=5)
    assert _lines(said, "in lava lake, protected by Shadow Wolf"), [line for line, _speak in said][-10:]
    assert w.truth["zone_hits"] == 0 and w.truth["deaths"] == 0


@pytest.mark.parametrize("pick", ["auto", "Shadow Wolf"])
def test_a_beast_about_to_expire_is_not_taken_in(pick: str) -> None:
    b = Keeper(fight_beast=pick)
    b.rows[0]["expires_at"] = int((b.clock.time() + 100) * 1000)
    b.steps(4)
    assert b.zone.state == hazards.OUT and not b.on()
    assert b.lines.count("Shadow Wolf expires soon - not used in lava lake") == 1


def test_inside_a_beast_about_to_expire_walks_us_out() -> None:
    b = Keeper()
    b.rows[0]["expires_at"] = int((b.clock.time() + 600) * 1000)
    _until_in(b)
    assert b.zone.state == hazards.IN
    b.rows[0]["expires_at"] = int((b.clock.time() + 100) * 1000)
    zonefarm.watch(as_bot(b), b.me())
    assert b.zone.due == "expiring" and "Shadow Wolf expires soon: leaving lava lake" in b.lines


@pytest.mark.parametrize("refusals,usable_at,got,why", [
    ({1: 1}, 0, 2, ""),                       # refused, not taken since: the other Fierce one
    ({1: 1, 2: 1}, 0, 1, ""),                 # both once: the strongest again
    ({1: 2, 2: 1}, 0, 2, ""),                 # ... then the less refused one
    ({}, 1_010_000, None, "cooldown"),        # not for ten seconds yet: waited for
])
def test_auto_passes_over_a_refused_beast_and_waits_out_a_cooldown(
        refusals: dict[int, int], usable_at: int, got: int | None, why: str) -> None:
    b = Picker("auto" if not usable_at else "Shadow Wolf")
    b.beast_refusals = refusals                                      # type: ignore[attr-defined]
    rows = [dict(r) for r in ROWS]
    rows[0]["usable_at"] = usable_at
    beast, reason = zonefarm.zone_beast(as_bot(b), rows)
    assert (beast["id"] if beast else None) == got and reason == why


def test_a_beast_the_game_will_not_take_gives_way_to_the_other_fierce_one() -> None:
    """The stronger one too high a level, say: its retries come with the zone's, each later, and it was
    taken up again every time."""
    b = Keeper(fight_beast="auto")
    b.rows.append({"id": 502, "name": "Iron Beetle", "active": False, "usable_at": 0, "expires_at": 0})
    real = b.key

    def key(k: str, ms: int = 60) -> None:
        if b.rows[b.cursor]["name"] != "Shadow Wolf":                  # the game never takes it
            real(k, ms)
    b.key = key                                                             # type: ignore[method-assign]
    for _i in range(100):
        b.steps()
        if b.zone.state == hazards.IN:
            break
        b.clock.advance(30.0)
    assert b.zone.state == hazards.IN and b.zone.beast == (502, "Iron Beetle")


def test_a_beast_cooling_down_is_waited_for_without_a_word() -> None:
    b = Keeper()
    b.rows[0]["usable_at"] = int((b.clock.time() + 10) * 1000)
    b.steps(2)
    assert b.zone.state == hazards.OUT and not any("choose a Fierce" in line for line in b.lines)
    _until_in(b)
    assert b.zone.state == hazards.IN


@pytest.mark.parametrize("where", ["want", "confirm"])
def test_one_unreadable_beast_list_refuses_nothing(where: str) -> None:
    b = Flaky()
    if where == "want":
        b.steps(1)
        assert b.zone.state == hazards.WANT
        b.fail_next = True
        b.steps(1)
    else:
        b.ask_sheet = lambda force=False: setattr(b, "fail_next", True)       # type: ignore[method-assign]
    _until_in(b)
    assert b.zone.state == hazards.IN
    assert not any(line.startswith(("choose a Fierce", "Shadow Wolf wouldn't")) for line in b.lines)


def test_an_unreadable_beast_list_keeps_the_beast_to_take_off() -> None:
    b = Flaky()
    b.rows[0]["active"] = True
    st = b.zone
    st.take_off, st.beast = True, (501, "Shadow Wolf")
    b.json = lambda line: [] if line == "mem beasts" else {"talents": []}      # type: ignore[method-assign]
    zonefarm._take_off_later(as_bot(b), st, urgent=True)
    assert st.take_off


def test_after_an_unreadable_power_the_go_back_line_is_read_afresh() -> None:
    b = Keeper()
    _until_in(b)
    st = b.zone
    st.power, st.power_read_at, st.due = 99.8, b.clock.time() + 20, "unread"
    zonefarm.left(as_bot(b))
    b.power = 16.0
    b.steps(1)
    assert st.state == hazards.RECHARGE and any(line.startswith("fusion power 16: waiting for 100")
                                                for line in b.lines)


def test_a_boss_coming_ends_the_wait_for_a_quiet_moment() -> None:
    b = Keeper()
    b.last_combat = b.clock.time()
    b.steps(1)
    b.farming_on = LAVA                                              # type: ignore[attr-defined]
    b.monsters.append({"id": -9, "kind": "monster", "name": "Death Worm", "hp": 1000, "maxhp": 1000,
                       "x": b.pos[0] + 20, "y": b.pos[1]})
    walked = len(b.walked)
    assert not zonefarm.tick(as_bot(b), b.snap()) and len(b.walked) == walked


def test_a_pause_a_stop_and_a_message_say_how_long_the_beast_lasts() -> None:
    b = Flaky()
    _until_in(b)
    b.pos, b.power = b.at_the_monster(), 30.0
    hazards.paused(as_bot(b))
    assert b.lines[-1] == "paused in lava lake: the fusion beast comes off in about 10 minutes"
    b.zone.power, b._snap_map_id = 27.0, LAVA                        # type: ignore[attr-defined]
    assert hazards.pm_note(b) == "in lava lake: the fusion beast comes off in about 9 minutes"
    assert hazards.pm_note(object()) == ""
    b.stop_event = threading.Event()                                 # type: ignore[attr-defined]
    b.stop_event.set()                                               # type: ignore[attr-defined]
    hazards.stopped(as_bot(b))
    assert b.lines[-1] == "stopped inside lava lake: leave it yourself (Shadow Wolf comes off in about 10 minutes)"


@pytest.mark.parametrize("due", ["beast", "talent"])
def test_no_minutes_in_a_message_when_nothing_protects_us_in_a_zone(due: str) -> None:
    b = Flaky()
    _until_in(b)
    b.zone.power, b._snap_map_id = 45.0, LAVA                        # type: ignore[attr-defined]
    b.zone.state, b.zone.due = hazards.LEAVING, due
    assert hazards.pm_note(b) == ""


def test_a_message_answers_with_the_minutes_left_in_a_zone() -> None:
    b = Flaky()
    _until_in(b)
    b.zone.power, b._snap_map_id = 45.0, LAVA                        # type: ignore[attr-defined]

    class Host:
        def run_for(self, pid: int) -> Any:
            return type("Run", (), {"bot": b})()

    class Me:
        host, pid = Host(), 1
    note = messages.Messenger._fusion_note(cast(Any, Me()))
    assert note == " In lava lake: the fusion beast comes off in about 15 minutes"


def test_with_the_talent_a_pause_gives_no_countdown() -> None:
    b = Flaky()
    b.mid, b.pos = SWAMP, (28.0, 212.0)
    b.rows[0]["active"] = True
    b.json = lambda line: ([dict(r) for r in b.rows] if line == "mem beasts"      # type: ignore[method-assign]
                           else {"talents": [{"id": 1, "b": 1, "name": "Poison Immunity"}]})
    hazards.paused(as_bot(b))
    assert not b.lines


def test_the_pause_line_comes_on_a_pause_inside(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, LAVA, LAVA_SIDE)
    w = game.world
    paused: list[float] = []
    real = game.clock.wait

    def pause() -> None:
        if not paused and bot.zone.state == hazards.IN and w.in_zone():
            paused.append(game.clock.time())
            bot.paused.set()

    def wait(event: Any, timeout: float | None = None) -> bool:     # (paused, only the clock moves)
        if bot.paused.is_set() and game.clock.time() - paused[0] > 3:
            bot.paused.clear()
        return real(event, timeout)
    game.clock.wait = wait                                          # type: ignore[method-assign]
    _watch(game, 0.5, pause, times=1200)
    bot.farm(LAVA, minutes=4)
    assert paused and [speak for line, speak in said
                       if line.startswith("paused in lava lake: the fusion beast comes off in about")] == [True]


def test_the_talent_line_is_said_once_we_stand_in_the_zone() -> None:
    b = Keeper()
    b.mid, b.pos, b.zone.farm = SWAMP, (120.0, 60.0), SWAMP
    b.json = lambda line: ([] if line == "mem beasts"                         # type: ignore[method-assign]
                           else {"talents": [{"id": 1, "b": 1, "name": "Poison Immunity"}]})
    b.steps(2)
    assert b.zone.state == hazards.IN and not any(line.startswith("in Poison Swamp") for line in b.lines)
    b.pos = (28.0, 212.0)
    zonefarm.watch(as_bot(b), b.me())
    zonefarm.watch(as_bot(b), b.me())
    assert b.lines.count("in Poison Swamp, protected by Poison Immunity") == 1


@pytest.mark.parametrize("due", ["", "power"])
def test_low_hp_leaves_at_once_even_while_a_low_power_exit_waits(due: str) -> None:
    b = Keeper()
    _until_in(b)
    st = b.zone
    b.in_fight = True
    if due:
        st.power = 30.0
        zonefarm._leave_for(as_bot(b), st, due)
        assert not hazards.due_now(as_bot(b), st)          # the fight is finished first...
    b.hp = 400
    zonefarm.watch(as_bot(b), b.me())
    assert hazards.due_now(as_bot(b), st) and "HP is low: leaving lava lake" in b.lines
    assert st.due == (due or "hp")                          # (a power exit still recharges)


# ------------------------------------------------------------------ what the results count

def _results(game: simgame.SimGame, bot: Bot) -> stats.Tally:
    """The run's results, kept as the runner keeps them."""
    bot.tally = stats.Tally("Hero", "farm", clock=game.clock)
    return bot.tally


def _counted(tally: stats.Tally) -> tuple[int, int, int]:
    """(entries, left for low fusion power, left for anything else)."""
    r = tally.result()
    return r["zone_entries"], r["zone_leaves_power"], r["zone_leaves_other"]


def test_the_results_count_each_visit_of_the_lava(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, LAVA, LAVA_SIDE, hazard_exit_power=90)
    tally = _results(game, bot)
    inside: list[bool] = []                            # a second apart: is a visit under way?
    _watch(game, 1.0, lambda: inside.append(bot.zone.state in (hazards.IN, hazards.LEAVING)))
    bot.farm(LAVA, minutes=16)
    visits = len(_lines(said, "in lava lake, protected"))
    entries, power, other = _counted(tally)
    assert entries == visits >= 2 and power >= 1 and power + other == entries
    r = tally.result()
    assert r["zone_minutes"] == pytest.approx(sum(inside) / 60, abs=0.6)
    assert 0 < r["zone_minutes"] < r["farm_minutes"]
    assert any(line.startswith("Danger zones: %d entries" % visits) for line in stats.report(r, "farm").splitlines())


def test_the_talent_visit_of_the_swamp_is_one_entry_ended_with_the_farm(
        sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, _said = _game(sim_env, SWAMP, SWAMP_SIDE, monsters=0, beast=None, talents=("Poison Immunity",))
    for i in range(8):
        game.world.monsters[-200 - i] = simgame.Monster(-200 - i, 38.0 + i, 205.0 + 2 * i, (8.0, 192.0, 47.0, 231.0), 55)
    tally = _results(game, bot)
    bot.farm(SWAMP, minutes=4)
    assert _counted(tally) == (1, 0, 1)
    assert 1 < tally.result()["zone_minutes"] <= tally.result()["farm_minutes"]


@pytest.mark.parametrize("at", [hazards.IN, hazards.LEAVING])
def test_the_results_keep_a_stopped_visit_without_a_leave(sim_env: Callable[..., simgame.SimGame], at: str) -> None:
    """Stop inside, or on the way out for low power: the character stays in, so no leave."""
    game, bot, _said = _game(sim_env, LAVA, LAVA_SIDE, hazard_exit_power=90)
    tally = _results(game, bot)
    w = game.world
    since: list[float] = []

    def stop() -> None:
        if bot.zone.state == hazards.IN and w.in_zone() and not since:
            since.append(game.clock.time())
        if since and bot.zone.state == at and w.in_zone() and game.clock.time() - since[0] >= 12:
            bot.stop_event.set()                                               # type: ignore[attr-defined]
    _watch(game, 0.5, stop, times=2000)
    with pytest.raises(Stopped):
        bot.farm(LAVA, minutes=8)
    assert w.in_zone() and _counted(tally) == (1, 0, 0) and tally.result()["zone_minutes"] >= 0.2


def test_the_results_count_no_pause_inside(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, _said = _game(sim_env, LAVA, LAVA_SIDE)
    tally = _results(game, bot)
    w = game.world
    at: dict[str, float] = {}                          # when the visit began and ended, and the pause

    def look() -> None:
        now = game.clock.time()
        if bot.zone.state in (hazards.IN, hazards.LEAVING):
            at.setdefault("in", now)
        elif "in" in at:
            at.setdefault("out", now)
        if "pause" not in at and bot.zone.state == hazards.IN and w.in_zone():
            at["pause"] = now
            bot.paused.set()
    real = game.clock.wait

    def wait(event: Any, timeout: float | None = None) -> bool:     # (paused, only the clock moves)
        if bot.paused.is_set() and game.clock.time() - at["pause"] > 600:
            at["resume"] = game.clock.time()
            bot.paused.clear()
        return real(event, timeout)
    game.clock.wait = wait                                          # type: ignore[method-assign]
    _watch(game, 1.0, look, times=2000)
    bot.farm(LAVA, minutes=20)
    r = tally.result()
    assert r["paused_minutes"] >= 9.9 and r["zone_entries"] == 1
    there = at.get("out", game.clock.time()) - at["in"] - (at["resume"] - at["pause"])
    assert r["zone_minutes"] == pytest.approx(there / 60, abs=0.15)


@pytest.mark.parametrize("what", ["death", "talent lost", "setting off", "trip"])
def test_the_results_count_the_other_ends_of_a_visit(sim_env: Callable[..., simgame.SimGame], what: str) -> None:
    swamp = what == "talent lost"
    game, bot, said = _game(sim_env, SWAMP if swamp else LAVA, SWAMP_SIDE if swamp else LAVA_SIDE,
                            monsters=0 if swamp else 25, beast=None if swamp else "Shadow Wolf",
                            talents=("Poison Immunity",) if swamp else ())
    w = game.world
    if swamp:
        for i in range(6):
            w.monsters[-200 - i] = simgame.Monster(-200 - i, 30.0 + i, 210.0 + i, (8.0, 192.0, 47.0, 231.0), 55)
    tally = _results(game, bot)
    done: list[float] = []

    def act() -> None:
        if done or bot.zone.state != hazards.IN or not w.in_zone():
            return
        done.append(game.clock.time())
        if what == "death":
            w.die()
        elif what == "talent lost":
            w.talents.clear()
        elif what == "setting off":
            bot.p["hazard_farm"] = False
        else:
            bot.requests.put(lambda b: b.travel(SWAMP if swamp else LAVA))
    _watch(game, 0.5, act, times=1500)
    bot.farm(SWAMP if swamp else LAVA, minutes=6)
    entries, power, other = _counted(tally)
    assert done and power == 0 and other == entries >= 1
    assert entries == len(_lines(said, "in Poison Swamp, protected" if swamp else "in lava lake, protected"))


@pytest.mark.parametrize("due,counted", [("", (1, 0, 1)), ("power", (1, 1, 0))])
def test_the_results_count_a_visit_found_over_on_another_map(due: str, counted: tuple[int, int, int]) -> None:
    """A stone or a summons takes us off: one leave, for low power only when that was why we were going."""
    b = Visitor(LAVA, 30, 150)
    b.tally = stats.Tally("Hero", "farm", clock=b.clock)
    st = b.zone
    st.state, st.how, st.mid, st.kind, st.name, st.due = hazards.IN, "beast", LAVA, "fire", "lava lake", due
    stats.zone_entered(as_bot(b), LAVA)
    b.clock.advance(30)
    b.mid = SWAMP
    zonefarm.moved_off(as_bot(b))
    assert _counted(b.tally) == counted and b.tally.result()["zone_minutes"] == 0.0     # (when isn't known)


def test_a_talent_visit_is_counted_once_we_stand_in_the_swamp() -> None:
    """With the talent the swamp opens wherever we are on the map: no visit is counted for a farm that
    never goes in."""
    b = Visitor(SWAMP, 80, 212)                                                  # outside, on open ground
    b.tally = stats.Tally("Hero", "farm", clock=b.clock)
    zonefarm._go_in(as_bot(b), b.zone, dangerzones.for_map(SWAMP)[0], "talent", None)
    assert b.zone.state == hazards.IN and _counted(b.tally) == (0, 0, 0)
    b.pos = (28.0, 212.0)
    zonefarm.watch(as_bot(b), b.me())
    assert _counted(b.tally) == (1, 0, 0)


@pytest.mark.parametrize("gone", [False, True])
def test_a_talent_turned_on_takes_over_a_beast_visit(gone: bool) -> None:
    """On a beast in the swamp, then Poison Immunity turned on: the talent protects from here on - no
    leave for the power or the beast, and the beast we put on comes off once outside."""
    b = Visitor(SWAMP, 28, 212)
    st = b.zone
    st.state, st.how, st.mid, st.kind, st.name = hazards.IN, "beast", SWAMP, dangerzones.POISON, "Poison Swamp"
    st.beast, st.mounted, st.read_at, st.read_done = (501, "Shadow Wolf"), True, -math.inf, b.clock.time()
    if gone:
        st.entered_at = st.alarm = b.clock.time()                                # a big hit, the beast gone
    else:
        st.due, st.due_at = "power", b.clock.time()
    zonefarm.watch(as_bot(b), b.me())
    assert st.how == "talent" and not st.due and st.take_off and not st.mounted
    assert not [line for line in b.lines if "leaving" in line]


def test_a_talent_turned_on_ends_the_wait_for_power_away_from_the_map() -> None:
    b = Visitor(SWAMP, 28, 212)
    b.mid = LAVA                                                                 # a boss walk-off's wait
    b.zone.state = hazards.RECHARGE
    assert not zonefarm.tick(as_bot(b), b.snap()) and b.zone.state == hazards.OUT


def test_the_results_count_a_death_as_no_leave_for_low_power() -> None:
    """Dead on the way out for low power: the leave is the death's."""
    b = Visitor(LAVA, 30, 150)
    b.tally = stats.Tally("Hero", "farm", clock=b.clock)
    st = b.zone
    st.state, st.how, st.mid, st.kind, st.name, st.due = hazards.IN, "beast", LAVA, "fire", "lava lake", "power"
    stats.zone_entered(as_bot(b), LAVA)
    b.me = lambda: {"x": b.pos[0], "y": b.pos[1], "hp": 0, "maxhp": 1000}          # type: ignore[method-assign]
    assert hazards.leave(as_bot(b), must=True) and st.state == hazards.RECHARGE
    assert _counted(b.tally) == (1, 0, 1)
    st.state, st.due = hazards.IN, ""
    stats.zone_entered(as_bot(b), LAVA)
    hazards.reset(as_bot(b))                                                     # a death seen by the farm
    assert _counted(b.tally) == (2, 0, 2)
