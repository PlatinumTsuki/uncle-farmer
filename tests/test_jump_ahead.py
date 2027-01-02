# pyright: reportPrivateUsage=false
"""Escape to jump ahead (Phase 1b item 6, the Hunter's part): Escape jumps 12 tiles, free of the global
cooldown. Seen in game (2026-12-09): the game takes it only with a target selected, and jumps us straight
away from that target whatever way we face. The bot used to turn first and press with nothing selected:
5,654 presses gave 424 jumps in a week. Now it presses only with a living monster selected that stands so
that the landing lies on the planned way, the line there walkable."""
from __future__ import annotations

import math
from typing import Any

import pytest
from conftest import as_kind, stand_in
from test_walking import Map

from unclefarmer import atlas
from unclefarmer.atlaslib import MapModel
from unclefarmer.clock import Clock as RealClock
from unclefarmer.engine import combat, hunter
from unclefarmer.engine.botparts import walking
from unclefarmer.engine.botparts.walking import WalkingMixin


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def time(self) -> float:
        return self.now


class JumpBook:
    ok = True

    def __init__(self, ready: bool = True) -> None:
        self.ready = ready
        self.pressed: list[str] = []

    def jump_back_for(self, now: float) -> dict[str, Any] | None:
        return {"name": "Escape", "key": "e", "page": 1} if self.ready else None

    def press_support(self, x: dict[str, Any], now: float) -> tuple[str, str]:
        self.pressed.append(x["name"])
        return x["key"], x["name"]


class Agent:
    """`mem ui`: the selected target's id (None: nothing selected)."""

    def __init__(self, bot: JumpBot) -> None:
        self.bot = bot

    def send(self, line: str) -> str:
        return ""

    def json(self, line: str) -> dict[str, Any]:
        assert line == "mem ui"
        return {"target": self.bot.selected}


class JumpBot(WalkingMixin):
    def __init__(self, pos: tuple[float, float] = (10.0, 10.0), monster: tuple[float, float] | None = (8.0, 10.0),
                 selected: bool = True, game_jumps: bool = True) -> None:
        self.book = JumpBook()
        self.skillbook = as_kind(combat.SkillBook, self.book)
        self.ticks = Clock()
        self.clock = as_kind(RealClock, self.ticks)
        self.in_fight = False
        self.walk_only = False
        self.pos = pos
        self.monster = monster
        self.monster_hp = 9000
        self.selected: int | None = -7 if selected and monster is not None else None
        self.game_jumps = game_jumps     # False: the game ignores the press (seen without a target)
        self.a = Agent(self)
        self.keys: list[tuple[str, int]] = []
        self.logs: list[str] = []
        self.entities: list[dict[str, Any]] = []

    def snap(self) -> dict[str, Any]:
        me = self.me()
        ents: list[dict[str, Any]] = [me, *self.entities]
        if self.monster is not None:
            ents.append({"id": -7, "kind": "monster", "name": "Wolf", "x": self.monster[0], "y": self.monster[1],
                         "hp": self.monster_hp, "maxhp": 9000})
        return {"map": {"id": self.map_id()}, "self": me, "entities": ents}

    def me(self) -> dict[str, Any]:
        return {"id": 1, "x": self.pos[0], "y": self.pos[1], "hp": 100}

    def map_id(self) -> int:
        return 1

    def dialog(self) -> dict[str, Any]:
        return {}

    def key(self, k: str, ms: int = 60) -> None:
        self.keys.append((k, ms))
        if k == "e" and self.game_jumps and self.selected is not None and self.monster is not None:
            dx, dy = self.pos[0] - self.monster[0], self.pos[1] - self.monster[1]      # away from the target
            d = math.hypot(dx, dy)
            self.pos = (self.pos[0] + 12 * dx / d, self.pos[1] + 12 * dy / d)

    def sleep(self, seconds: float) -> None:
        self.ticks.now += seconds

    def log(self, line: str, speak: bool = False) -> None:
        self.logs.append(line)


@pytest.fixture
def grid(monkeypatch: pytest.MonkeyPatch) -> Map:
    m = Map()
    def model(mid: int | str) -> MapModel:
        return as_kind(MapModel, m)

    def owned(b: Any) -> list[dict[str, Any]]:
        return []
    monkeypatch.setattr(atlas, "model", model)
    monkeypatch.setattr(walking.beasts, "owned", stand_in(walking.beasts.owned, owned))
    return m


def test_which_skill_is_a_jump_backward() -> None:
    info = {x["name"]: x for cls in combat.knowledge().values() for x in cls}
    assert hunter.jump_back_skill(info["Escape"])
    assert not hunter.jump_back_skill(info["Leap Slash"])
    assert not hunter.jump_back_skill(info["Wind Step"])


def test_a_monster_selected_behind_us_carries_the_jump_along_the_way(grid: Map) -> None:
    b = JumpBot()                                               # walking east, the wolf 2 tiles west
    assert b._jump_ahead([(40, 10)])
    assert b.keys == [("e", 60)]                                # no turning tap any more: Escape only
    assert b.pos == pytest.approx((22.0, 10.0))
    assert any("Escape to jump ahead" in line for line in b.logs)


def test_a_slanted_jump_lands_on_a_slanted_way(grid: Map) -> None:
    b = JumpBot(pos=(10.0, 10.0), monster=(8.0, 8.0))           # the wolf up-left: the jump goes down-right
    assert b._jump_ahead([(30, 30)])
    assert b.pos[0] == pytest.approx(10.0 + 12 / math.sqrt(2)) and b.pos[1] == pytest.approx(10.0 + 12 / math.sqrt(2))


def test_no_jump_while_the_skills_are_held(grid: Map) -> None:
    b = JumpBot()
    b.skills_blocked = True                                     # a walk to a corpse in a secret room
    assert not b._jump_ahead([(40, 10)]) and b.keys == []
    b.skills_blocked = False
    assert b._jump_ahead([(40, 10)]) and len(b.keys) == 1       # the same walk otherwise jumps


def test_no_press_with_nothing_selected_or_a_dead_one(grid: Map) -> None:
    b = JumpBot(selected=False)
    assert not b._jump_ahead([(40, 10)]) and b.keys == []       # the game wouldn't jump: no press at all
    b = JumpBot()
    b.monster_hp = 0
    assert not b._jump_ahead([(40, 10)]) and b.keys == []
    b = JumpBot(monster=None)
    assert not b._jump_ahead([(40, 10)]) and b.keys == []


def test_no_press_when_the_target_would_send_us_off_the_way(grid: Map) -> None:
    b = JumpBot(monster=(12.0, 10.0))                           # the wolf ahead: the jump would go back west
    assert not b._jump_ahead([(40, 10)]) and b.keys == []
    b = JumpBot(monster=(10.0, 8.0))                            # the wolf north: the jump would go south
    assert not b._jump_ahead([(40, 10)]) and b.keys == []


def test_no_jump_with_a_wall_on_the_line_or_off_the_planned_way(grid: Map) -> None:
    grid.walk[10, 18] = False                                   # a wall 8 tiles east
    b = JumpBot()
    assert not b._jump_ahead([(40, 10)]) and b.keys == []
    grid.walk[10, 18] = True
    b = JumpBot()
    assert not b._jump_ahead([(14, 10), (14, 40)]) and b.keys == []   # the way turns south after 4
    b = JumpBot()
    assert not b._jump_ahead([(40, 10)], solid=frozenset({(15, 10)})) and b.keys == []   # an NPC on the line


def test_jump_clears_an_outdoor_player(grid: Map, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(atlas, "safe_zones", stand_in(atlas.safe_zones, lambda mid: []))
    b = JumpBot()
    b.entities.append({"id": 1001, "kind": "player", "x": 18.0, "y": 10.0})
    assert b._jump_ahead([(40, 10)])
    assert b.pos == (22.0, 10.0)


@pytest.mark.parametrize(("kind", "pid", "x"), [("player", 1001, 22.0), ("npc", -5, 18.0)])
def test_escape_respects_occupied_landing_and_npcs(grid: Map, monkeypatch: pytest.MonkeyPatch,
                                                   kind: str, pid: int, x: float) -> None:
    monkeypatch.setattr(atlas, "safe_zones", stand_in(atlas.safe_zones, lambda mid: []))
    b = JumpBot()
    b.entities.append({"id": pid, "kind": kind, "x": x, "y": 10.0})
    assert not b._jump_ahead([(40, 10)])
    assert b.keys == []


def test_player_steps_onto_landing_before_cast(grid: Map, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(atlas, "safe_zones", stand_in(atlas.safe_zones, lambda mid: []))
    b = JumpBot()

    def dialog() -> dict[str, Any]:
        b.entities.append({"id": 1001, "kind": "player", "x": 22.0, "y": 10.0})
        return {}

    b.dialog = dialog
    assert not b._jump_ahead([(40, 10)])
    assert b.keys == []


def test_no_jump_on_a_short_walk_in_a_fight_or_with_escape_not_ready(grid: Map) -> None:
    b = JumpBot()
    assert not b._jump_ahead([(20, 10)])                        # 10 steps: shorter than the jump + 3
    b = JumpBot()
    b.in_fight = True
    assert not b._jump_ahead([(40, 10)])
    b = JumpBot()
    b.book = JumpBook(ready=False)
    b.skillbook = as_kind(combat.SkillBook, b.book)
    assert not b._jump_ahead([(40, 10)])
    assert b.keys == []


def test_a_jump_the_game_ignored_pauses_the_next_tries(grid: Map) -> None:
    b = JumpBot(game_jumps=False)
    assert b._jump_ahead([(40, 10)])                            # pressed: the walk plans again from here
    assert b.keys == [("e", 60)]
    waited = b.ticks.now - 1000.0
    assert waited <= hunter.JUMP_SEEN + 0.11                         # no longer a whole second of waiting
    assert not b._jump_ahead([(40, 10)]) and len(b.keys) == 1   # within JUMP_REFUSED: not again
    b.ticks.now += hunter.JUMP_REFUSED
    assert b._jump_ahead([(40, 10)]) and len(b.keys) == 2


def test_a_jump_makes_the_walk_plan_again() -> None:
    b = JumpBot()
    assert b._pad_outcome(Map(), [(40, 10)], (10, 10), (40, 10), "leapt") == "jumped"


def test_a_jump_that_went_pauses_nothing(grid: Map) -> None:
    b = JumpBot()
    assert b._jump_ahead([(40, 10)])
    assert "jump_refused_until" not in b.__dict__                 # it went: the next one may go at once
    b.monster = (b.pos[0] - 2.0, 10.0)                            # a monster behind us again
    assert b._jump_ahead([(60, 10)]) and len(b.keys) == 2


@pytest.mark.parametrize("who", ["npc", "player"])
def test_no_press_with_an_npc_or_a_player_selected(grid: Map, who: str) -> None:
    b = JumpBot()
    real = b.snap

    def snap() -> dict[str, Any]:
        s = real()
        for e in s["entities"]:
            if e["id"] == -7:
                e["kind"] = who
        if who == "player":
            s["entities"][-1]["id"] = 77
            b.selected = 77
        return s
    b.snap = snap                                                  # type: ignore[method-assign]
    assert not b._jump_ahead([(40, 10)]) and b.keys == []


@pytest.mark.parametrize("why", ["beast", "dialog"])
def test_no_jump_on_a_beast_or_with_a_menu_open(grid: Map, monkeypatch: pytest.MonkeyPatch, why: str) -> None:
    b = JumpBot()
    if why == "beast":
        def ridden(b: Any) -> list[dict[str, Any]]:
            return [{"active": True}]
        monkeypatch.setattr(walking.beasts, "owned", stand_in(walking.beasts.owned, ridden))
    else:
        b.dialog = lambda: {"open": True}                          # type: ignore[method-assign]
    assert not b._jump_ahead([(40, 10)]) and b.keys == []


def test_no_press_when_the_selection_cant_be_read(grid: Map) -> None:
    b = JumpBot()

    def broken(line: str) -> dict[str, Any]:
        raise OSError("the agent didn't answer")
    b.a.json = broken                                              # type: ignore[method-assign]
    assert not b._jump_ahead([(40, 10)]) and b.keys == []
