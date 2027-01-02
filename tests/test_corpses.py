"""Corpse harvesting (engine/corpses.py) against a pretend game and agent shaped like agent 62's
`cast <skill> <target>`: it casts a learned corpse skill standing, only at a fresh corpse (0 HP)
within 4.5 tiles, the cast comes back as our own cast report, each harvest costs Vitality, and the
game says "lack of vitality" when there is none left. No key is ever pressed and nothing is
selected. Corpses further off are walked up to (the Bot's walk_to), unless the profile says not."""

from __future__ import annotations

import math
import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any

import pytest

from unclefarmer.engine import corpses, gathering
from unclefarmer.engine.bot import Stopped
from unclefarmer.engine.botparts.health import HealthMixin
from conftest import as_bot
from unclefarmer.clock import Waitable

ME = 1234
DRAW_BLOOD = 21
SKILLS: dict[str, Any] = {"combat": [], "talents": [],
                          "profession": [{"id": 13, "name": "Fishing"}, {"id": DRAW_BLOOD, "name": "Draw Blood"}],
                          "profession_ranks": {"13": 3, str(DRAW_BLOOD): 0}}


class Clock:
    def __init__(self) -> None:
        self.now = 1_700_000_000.0

    def time(self) -> float:
        return self.now

    def wait(self, event: Waitable, seconds: float) -> bool:
        self.now += seconds
        return False


class Agent:
    def __init__(self, game: Game) -> None:
        self.g = game

    def json(self, line: str) -> dict[str, Any]:
        g = self.g
        if line == "mem skills":
            return g.skills
        verb, _sp, rest = line.partition(" ")
        since = int(rest or 0)
        if verb == "casts":
            return {"casts": [c for c in g.casts if c["t"] > since]}
        if verb == "said":
            return {"said": [{"t": t, "text": s} for t, s in g.said if t > since]}
        return {"error": "unknown"}

    def send(self, line: str) -> str:
        self.g.sent.append(line)
        verb, _sp, rest = line.partition(" ")
        if verb == "cast":
            if self.g.agent_has_cast is False:
                return "unknown command: cast"
            skill, target = (int(v) for v in rest.split())
            return self.g.cast(skill, target)
        return "ok"


class Game:
    """What corpse harvesting uses of the Bot, and the game behind the agent's `cast`."""

    def __init__(self, vitality: float | None = 20.0) -> None:
        self.clock = Clock()
        self.p: dict[str, Any] = {"corpse_skill": True, "corpse_keep_vitality": 0}
        self.a = Agent(self)
        self.agent_version = 62
        self.agent_has_cast = True
        self.answers = True           # False: the server never answers a cast
        self.skills: dict[str, Any] = SKILLS
        self.stop_event = threading.Event()
        self.vitality = vitality
        self.entities: list[dict[str, Any]] = []
        self.counted: dict[int, float] = {}
        self.casts: list[dict[str, Any]] = []
        self.said: list[tuple[int, str]] = []
        self.lines: list[tuple[str, bool]] = []
        self.sent: list[str] = []
        self.hostile: set[int] = set()
        self.pet_hostile: set[int] = set()
        self.x, self.y = 100.0, 100.0                  # where we stand
        self.walks: list[tuple[float, float]] = []    # cells walked to
        self.walls: dict[int, float] = {}             # corpse id -> steps round a wall (walk_dist)
        self.on_walk: Callable[[], None] | None = None   # what happens while we walk
        self.walk_reaches = True                      # False: the walk stops short (stuck)
        self.phases: list[str] = []
        self.kills = 0                                # our kills so far (the Bot's count)

    def ms(self) -> int:
        return int(self.clock.now * 1000)

    def kill(self, mid: int, x: float = 103.0, y: float = 100.0, name: str = "Wolf") -> None:
        """A monster we killed just now: its corpse at 0 HP, counted as ours."""
        self.entities.append({"id": mid, "name": name, "x": x, "y": y, "hp": 0, "maxhp": 500, "kind": "monster"})
        self.counted[mid] = self.clock.now

    def cast(self, skill: int, target: int) -> str:
        """Agent 62's checks (Memory.corpseRefusal), then the server's answer."""
        if skill < 21:
            return "refused: skill %d isn't a corpse skill" % skill
        name = next((r["name"] for r in self.skills.get("profession", []) if r["id"] == skill), None)
        if name is None:
            return "refused: skill %d isn't one of our profession skills" % skill
        e = next((e for e in self.entities if e["id"] == target), None)
        if e is None:
            return "refused: %d isn't in sight" % target
        if e["hp"] != 0:
            return "refused: %d is no fresh corpse (harvested or dried)" % target
        if math.hypot(e["x"] - self.x, e["y"] - self.y) > 20:
            return "refused: %d is out of reach" % target
        if math.hypot(e["x"] - self.x, e["y"] - self.y) > 4.5:
            return "refused: %d is too far to harvest from here" % target
        if not self.answers:
            return "cast %d %d" % (skill, target)
        self.clock.now += 0.3                         # the server's round trip
        if self.vitality is not None and self.vitality <= 0:
            self.said.append((self.ms(), "lack of vitality"))
            return "cast %d %d" % (skill, target)
        if self.vitality is not None:
            self.vitality -= 1
        e["hp"] = -1
        self.casts.append({"t": self.ms(), "caster": ME, "skill": name, "targets": [[target, -1]]})
        return "cast %d %d" % (skill, target)

    # ---- the Bot surface
    def snap(self) -> dict[str, Any]:
        return {"self": {"id": ME, "x": self.x, "y": self.y, "hp": 100, "maxhp": 100},
                "entities": [dict(e) for e in self.entities]}

    def sleep(self, s: float) -> None:
        self.clock.now += s

    def check(self) -> None:
        if self.stop_event.is_set():
            raise Stopped("stopped by you")

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append((line, speak))

    def attackers(self) -> set[int]:
        return self.hostile

    def pet_attackers(self) -> set[int]:
        return self.pet_hostile

    def refresh_sheet(self, force: bool = False) -> dict[str, Any] | None:
        return {} if self.vitality is None else {"vitality": self.vitality}

    def walk_dist(self, snap: dict[str, Any], e: dict[str, Any], limit: float | None = None) -> float:
        steps = self.walls.get(e["id"], math.hypot(e["x"] - self.x, e["y"] - self.y))
        return math.inf if limit is not None and steps > limit else steps

    def walk_to(self, cell: tuple[float, float], map_change: bool = False,
                near: Callable[[dict[str, Any]], bool] | None = None) -> str:
        self.walks.append(cell)
        if self.on_walk is not None:
            self.on_walk()
        if not self.walk_reaches:
            return "stuck"
        self.x, self.y = cell[0] - 1.0, cell[1]      # beside it: near() stops the walk here
        assert near is not None and near(self.snap()["self"])
        self.clock.now += 3.0
        return "near"

    @contextmanager
    def timed(self, phase: str) -> Generator[None, None, None]:
        self.phases.append(phase)
        yield

    def text(self) -> str:
        return "\n".join(line for line, _speak in self.lines)

    def casts_sent(self) -> list[str]:
        return [s for s in self.sent if s.startswith("cast ")]


def harvest(g: Game) -> bool:
    return corpses.harvest(as_bot(g), g.snap())


@pytest.mark.parametrize("skill, skill_id", [("Draw Blood", 21), ("Skinning", 22), ("Cut Flesh", 23)])
@pytest.mark.parametrize("rank", range(len(gathering.RANKS)), ids=gathering.RANKS)
def test_corpse_skill_ranks_keep_the_same_cast_name(skill: str, skill_id: int, rank: int) -> None:
    g = Game()
    g.skills = {"profession": [{"id": skill_id, "name": skill}], "profession_ranks": {str(skill_id): rank}}
    g.kill(-7)
    assert harvest(g)
    assert g.casts_sent() == [f"cast {skill_id} -7"]
    assert g.casts[-1]["skill"] == skill and g.entities[0]["hp"] == -1
    assert corpses.state(as_bot(g)).harvested == 1


def test_a_fresh_kill_gets_the_learned_skill_by_its_id() -> None:
    g = Game()
    g.kill(-7)
    assert harvest(g) is True
    assert g.sent == ["cast 21 -7"]                   # no key, no select: the skill's id and the corpse
    assert corpses.state(as_bot(g)).harvested == 1 and g.vitality == 19
    assert "Draw Blood on our kills" in g.text() and "Draw Blood: Wolf" in g.text()
    assert harvest(g) is False                        # once per corpse
    assert g.sent == ["cast 21 -7"]


def test_no_corpse_in_a_timed_experience_dungeon_but_in_others() -> None:
    """An experience dungeon's 15 minutes are its kills: no corpse walk or cast there. Another dungeon
    (one held, a chest dungeon) or a field keeps the player's choice."""
    from unclefarmer.engine import dungeon
    g = Game()
    g.kill(-7)
    g.in_instance = True  # type: ignore[attr-defined]
    g.map_id = lambda: dungeon.CAVES["Spider cave"]["map"]  # type: ignore[attr-defined]
    assert harvest(g) is False and g.sent == []
    g.map_id = lambda: 4531  # type: ignore[attr-defined]   # another dungeon
    assert harvest(g) is True and g.sent == ["cast 21 -7"]


def test_off_by_default_and_nothing_sent() -> None:
    g = Game()
    g.p = {}
    g.kill(-7)
    assert harvest(g) is False and g.sent == []


def test_only_our_own_fresh_kills_in_reach() -> None:
    g = Game()
    g.entities.append({"id": -1, "name": "Wolf", "x": 101, "y": 100, "hp": 0, "maxhp": 500, "kind": "monster"})
    g.kill(-2, x=100 + corpses.REACH + 1)             # too far
    g.kill(-3)
    g.entities[-1]["hp"] = -1                         # harvested or dried already
    g.kill(-4)
    g.clock.now += corpses.FRESH + 1                  # killed too long ago
    g.kill(-5, x=104)
    g.entities.append({"id": -6, "name": "Wolf", "x": 101, "y": 100, "hp": 300, "maxhp": 500, "kind": "monster"})
    g.counted[-6] = g.clock.now                       # alive (a reused id): no corpse
    assert harvest(g) is True and g.casts_sent() == ["cast 21 -5"]   # someone else's (-1) never


def test_the_nearest_corpse_first() -> None:
    g = Game()
    g.kill(-1, x=104)
    g.kill(-2, x=102)
    harvest(g)
    harvest(g)
    assert g.casts_sent() == ["cast 21 -2", "cast 21 -1"] and corpses.state(as_bot(g)).harvested == 2


def test_an_id_that_dies_again_is_a_new_corpse() -> None:
    g = Game()
    g.kill(-7)
    harvest(g)
    g.entities.clear()
    g.clock.now += 30
    g.kill(-7)                                        # the respawn with that id, killed again
    assert harvest(g) is True and corpses.state(as_bot(g)).harvested == 2


def test_fights_come_first() -> None:
    g = Game()
    g.kill(-7)
    g.hostile = {-9}
    assert harvest(g) is False
    g.hostile, g.pet_hostile = set(), {-9}
    assert harvest(g) is False
    g.pet_hostile = set()
    assert harvest(g) is True and g.casts_sent() == ["cast 21 -7"]


def test_a_refused_corpse_is_left_for_the_next() -> None:
    g = Game()
    g.kill(-7)
    g.cast = lambda skill, target: "refused: -7 isn't in a clear line"
    assert harvest(g) is True
    assert harvest(g) is False                        # not tried again
    assert corpses.state(as_bot(g)).misses == 0
    assert ("Draw Blood not cast at Wolf: isn't in a clear line", False) in g.lines


def test_each_kind_of_refusal_is_logged_once() -> None:
    g = Game()
    g.cast = lambda skill, target: "refused: %d isn't in a clear line" % target
    for mid in (-7, -8, -9):
        g.kill(mid)
        assert harvest(g) is True
    said = [line for line, _speak in g.lines if "not cast at" in line]
    assert said == ["Draw Blood not cast at Wolf: isn't in a clear line"]
    assert corpses.state(as_bot(g)).refusals == {"isn't in a clear line": 3}


def test_vitality_used_up_stops_it_for_the_run() -> None:
    g = Game(vitality=0)
    g.kill(-7)
    assert harvest(g) is False and g.sent == []
    st = corpses.state(as_bot(g))
    assert st.off and ("Vitality is used up for today - no more Draw Blood this run (0 done)", True) in g.lines
    g.vitality = 50                                   # never back on in this run
    g.kill(-8)
    assert harvest(g) is False


@pytest.mark.parametrize("reply_delay", [0.4, 3.0], ids=["fresh-reply", "late-after-timeout"])
@pytest.mark.parametrize("keep", [0, 10], ids=["empty", "at-keep-mark"])
def test_stale_low_vitality_cannot_disable_harvest(
        reply_delay: float, keep: int, monkeypatch: pytest.MonkeyPatch) -> None:
    g = Game()
    g.p["corpse_keep_vitality"] = keep
    reply_at = math.inf
    send_action = g.a.send

    def send(command: str) -> str:
        nonlocal reply_at
        if command == "ask sheet":
            if reply_at != math.inf:
                return "error: too soon"
            reply_at = g.clock.time() + reply_delay
            return "asked"
        return send_action(command)

    def player() -> dict[str, Any]:
        arrived = g.clock.time() >= reply_at
        return {"sheet": {"vitality": g.vitality if arrived else keep, "age": 0 if arrived else 60}}

    monkeypatch.setattr(g, "last_sheet", 0.0, raising=False)
    monkeypatch.setattr(g, "me", player, raising=False)
    monkeypatch.setattr(g.a, "send", send)
    monkeypatch.setattr(g, "refresh_sheet", lambda force=False: HealthMixin.ask_sheet(as_bot(g), force))
    g.kill(-7)
    worked = harvest(g)
    if reply_delay > 2.0:
        assert not worked
        assert g.casts_sent() == [] and not corpses.state(as_bot(g)).off
        g.sleep(corpses.VITALITY_RETRY)
        worked = harvest(g)
    assert worked
    assert g.casts_sent() == ["cast 21 -7"]
    assert corpses.state(as_bot(g)).harvested == 1


def _never_delivers(g: Game, monkeypatch: pytest.MonkeyPatch, cached: float) -> dict[str, Any]:
    """The game takes `ask sheet` but never brings a new sheet: only an old low one is known."""
    state: dict[str, Any] = {"asks": 0, "arrives": False}
    send_action = g.a.send

    def send(command: str) -> str:
        if command == "ask sheet":
            state["asks"] += 1
            return "asked"
        return send_action(command)

    def player() -> dict[str, Any]:
        if state["arrives"]:
            return {"sheet": {"vitality": g.vitality, "age": 0}}
        return {"sheet": {"vitality": cached, "age": 60}}

    monkeypatch.setattr(g, "last_sheet", 0.0, raising=False)
    monkeypatch.setattr(g, "me", player, raising=False)
    monkeypatch.setattr(g.a, "send", send)
    monkeypatch.setattr(g, "refresh_sheet", lambda force=False: HealthMixin.ask_sheet(as_bot(g), force))
    return state


def test_a_fresh_sheet_that_never_comes_is_said_and_not_asked_for_again_and_again(
        monkeypatch: pytest.MonkeyPatch) -> None:
    g = Game()
    g.p["corpse_keep_vitality"] = 10
    state = _never_delivers(g, monkeypatch, cached=10)
    for i in range(12):
        g.kill(-(i + 1))
        harvest(g)
        g.sleep(corpses.VITALITY_RETRY)
    assert state["asks"] == 6                                      # 3 tries (a plain look and a forced one each), then it rests
    assert g.casts_sent() == [] and not corpses.state(as_bot(g)).off
    said = [line for line, speak in g.lines if speak and "Vitality" in line]
    assert len(said) == 1 and "5 minutes" in said[0]
    g.sleep(corpses.REST)                                          # a rest later the reading comes
    state["arrives"] = True
    g.vitality = 30
    g.kill(-50)
    assert harvest(g)
    assert g.casts_sent() == ["cast 21 -50"]
    assert corpses.state(as_bot(g)).unread == 0


def test_one_fresh_reading_clears_the_count_of_unread_sheets(monkeypatch: pytest.MonkeyPatch) -> None:
    g = Game()
    g.p["corpse_keep_vitality"] = 10
    state = _never_delivers(g, monkeypatch, cached=10)
    for i in range(2):                                             # one try short of saying so
        g.kill(-(i + 1))
        harvest(g)
        g.sleep(corpses.VITALITY_RETRY)
    assert corpses.state(as_bot(g)).unread == 2
    state["arrives"] = True
    g.vitality = 30
    g.kill(-60)
    assert harvest(g) and corpses.state(as_bot(g)).unread == 0
    assert not any("5 minutes" in line for line, _speak in g.lines)


def test_the_players_vitality_mark() -> None:
    g = Game(vitality=12)
    g.p["corpse_keep_vitality"] = 10
    for mid in (-1, -2, -3):
        g.kill(mid, x=100 + abs(mid))
    assert harvest(g) and harvest(g)                  # 12 -> 11 -> 10
    assert harvest(g) is False and g.vitality == 10
    assert "Vitality is down to 10" in g.text() and "(2 done)" in g.text()


def test_the_games_lack_of_vitality_ends_it() -> None:
    g = Game(vitality=None)                           # the sheet doesn't say (an old agent)
    g.kill(-7)
    harvest(g)
    assert corpses.state(as_bot(g)).harvested == 1
    g.vitality = 0                                    # the sheet still says nothing ...
    g.refresh_sheet = lambda force=False: {}          # ... but the game is out of it
    g.kill(-8)
    assert harvest(g) is True
    assert corpses.state(as_bot(g)).off and "Vitality is used up for today" in g.text()


def test_casts_the_game_never_answers_are_said_and_tried_again_later() -> None:
    g = Game()
    g.answers = False
    for mid in range(1, corpses.MISSES + 2):
        g.kill(-mid, x=100 + mid * 0.5)
    for _i in range(corpses.MISSES):
        assert harvest(g) is True
    said = [(line, speak) for line, speak in g.lines if "never answered" in line]
    assert len(said) == 1 and said[0][1] and "4 corpses in a row" in said[0][0]
    assert harvest(g) is False                        # resting
    g.clock.now += corpses.REST + 1
    g.answers = True
    g.kill(-50)
    assert harvest(g) is True and corpses.state(as_bot(g)).harvested == 1   # never off for good


def test_no_corpse_skill_is_said_once() -> None:
    g = Game()
    g.skills = {"profession": [{"id": 13, "name": "Fishing"}]}
    g.kill(-7)
    assert harvest(g) is False
    g.kill(-8)
    assert harvest(g) is False
    said = [line for line, speak in g.lines if "no Draw Blood, Skinning or Cut Flesh" in line and speak]
    assert len(said) == 1 and g.sent == []


def test_an_old_agent_is_told_once_and_nothing_sent() -> None:
    g = Game()
    g.agent_version = 61
    g.kill(-7)
    assert harvest(g) is False and g.sent == []
    assert "agent 62 or newer (this game has 61)" in g.text()
    g.kill(-8)
    assert harvest(g) is False
    assert sum("agent 62" in line for line, _speak in g.lines) == 1


def test_an_agent_without_cast_ends_it_for_the_run() -> None:
    g = Game()
    g.agent_version = 0                               # not known: the command's answer tells
    g.agent_has_cast = False
    g.kill(-7)
    assert harvest(g) is False
    assert corpses.state(as_bot(g)).off and "restart the game so the new agent loads" in g.text()


def test_a_skill_forgotten_since_is_read_again() -> None:
    g = Game()
    g.kill(-7)
    harvest(g)
    g.skills = {"profession": [{"id": 22, "name": "Skinning"}]}     # changed at the Guru Elder
    g.kill(-8)
    assert harvest(g) is True                         # refused: not one of ours any more
    g.kill(-9)
    harvest(g)
    assert g.casts_sent()[-1] == "cast 22 -9"


def test_the_corpse_skills_by_name_with_their_ids() -> None:
    assert corpses.skill_of({"profession": [{"id": 22, "name": "Skinning"}]}) == ("Skinning", 22)
    assert corpses.skill_of({"profession": [{"id": 23, "name": "Cut Flesh"}]}) == ("Cut Flesh", 23)
    assert corpses.skill_of({"profession": [{"id": 11, "name": "Mining"}, {"id": 1, "name": "Snuggle"}]}) is None


def test_attacked_while_waiting_leaves_the_corpse() -> None:
    g = Game()
    g.answers = False
    g.kill(-7)
    calls = {"n": 0}

    def attackers() -> set[int]:
        calls["n"] += 1
        return {-9} if calls["n"] > 1 else set()      # nothing at first, then a monster comes
    g.attackers = attackers
    assert harvest(g) is True
    assert corpses.state(as_bot(g)).misses == 0       # not counted as a cast the game ignored


def test_with_walking_off_a_corpse_out_of_harvesting_range_is_left_where_it_lies() -> None:
    """Live 2026-11-12: every harvest landed 1.1-4.5 tiles from the corpse."""
    g = Game()
    g.p["corpse_walk"] = False
    g.kill(-7, x=100 + corpses.REACH + 0.5)
    assert harvest(g) is False and g.sent == [] and g.walks == []
    assert harvest(g) is False                        # said once for that corpse
    said = [line for line, _speak in g.lines if "left the corpse of" in line]
    assert said == ["left the corpse of Wolf: too far to harvest from where we stand, "
                    "and walking to corpses is off"]
    g.kill(-8, x=100 + corpses.REACH - 0.2)
    assert harvest(g) is True and g.casts_sent() == ["cast 21 -8"]


def test_a_corpse_further_off_is_walked_up_to_then_harvested() -> None:
    """A ranged character kills ~18 tiles away: by default the bot walks up as the game's key does."""
    g = Game()
    g.kill(-7, x=118.0, name="Fox")
    assert harvest(g) is True
    assert g.walks == [(118.0, 100.0)] and g.phases == ["approach"]
    assert g.casts_sent() == ["cast 21 -7"]           # cast from beside it, standing
    st = corpses.state(as_bot(g))
    assert st.walked == 1 and st.harvested == 1 and "Draw Blood: Fox" in g.text()
    assert harvest(g) is False                        # once per corpse


def test_a_corpse_in_reach_comes_before_a_walk() -> None:
    g = Game()
    g.kill(-1, x=110)
    g.kill(-2, x=103)
    harvest(g)
    assert g.walks == [] and g.casts_sent() == ["cast 21 -2"]
    harvest(g)
    assert g.walks == [(110, 100.0)] and g.casts_sent() == ["cast 21 -2", "cast 21 -1"]


def test_the_fewest_steps_first_round_walls() -> None:
    g = Game()
    g.kill(-1, x=108)
    g.walls[-1] = 25                                  # nearer, but round a wall
    g.kill(-2, x=112)
    harvest(g)
    assert g.casts_sent() == ["cast 21 -2"]


def test_corpses_too_far_to_walk_to_are_left_and_said_once() -> None:
    g = Game()
    g.kill(-1, x=100 + corpses.WALK_REACH + 1)
    g.kill(-2, x=110)
    g.walls[-2] = corpses.WALK_STEPS + 5              # round a long wall
    g.kill(-3, x=100 + corpses.WALK_REACH + 3)
    assert harvest(g) is False and g.walks == [] and g.sent == []
    assert harvest(g) is False
    said = [line for line, _speak in g.lines if "left the corpse of" in line]
    assert said == ["left the corpse of Wolf: further off than we walk for a corpse"]
    assert corpses.state(as_bot(g)).left == {"further off than we walk for a corpse": 3}


def test_never_walks_to_a_corpse_near_a_boss() -> None:
    g = Game()
    g.kill(-7, x=112)
    g.entities.append({"id": -50, "name": "Dark Priest", "x": 120, "y": 100, "hp": 9000, "maxhp": 9000,
                       "kind": "monster"})
    assert harvest(g) is False and g.walks == []
    assert "left the corpse of Wolf: near a boss" in g.text()
    g.p["boss_distance"] = 0                          # the player keeps no distance from bosses
    assert harvest(g) is True and g.walks == [(112, 100.0)]


def test_a_corpse_harvested_while_we_walk_is_left() -> None:
    g = Game()
    g.kill(-7, x=112)

    def someone_else() -> None:
        g.entities[0]["hp"] = -1
    g.on_walk = someone_else
    assert harvest(g) is True and g.walks and g.sent == []
    assert "left the corpse of Wolf: harvested by someone else, or dried, before we got there" in g.text()
    assert corpses.state(as_bot(g)).misses == 0       # not a cast the game ignored


def test_a_walk_that_never_gets_there_casts_nothing() -> None:
    g = Game()
    g.walk_reaches = False
    g.kill(-7, x=112)
    assert harvest(g) is True and g.sent == []
    assert "left the corpse of Wolf: not reached on foot" in g.text()
    assert harvest(g) is False                        # not tried again


# ---------------------------------------------------------------- every fresh corpse in sight (corpse_all)
def theirs(g: Game, mid: int, x: float = 103.0, y: float = 100.0, **kw: Any) -> None:
    """A corpse of another player's kill: 0 HP, not counted as ours."""
    g.entities.append(dict({"id": mid, "name": "Bear", "x": x, "y": y, "hp": 0, "maxhp": 900, "kind": "monster"}, **kw))


def every_corpse(**profile: Any) -> Game:
    g = Game()
    g.p.update(corpse_all=True, **profile)
    return g


def test_another_player_s_corpse_is_left_unless_asked() -> None:
    g = Game()
    theirs(g, -40)
    assert harvest(g) is False and g.sent == []


def test_with_corpse_all_another_player_s_fresh_corpse_is_harvested() -> None:
    g = every_corpse()
    theirs(g, -40)
    assert harvest(g) is True and g.sent == ["cast 21 -40"]
    assert corpses.state(as_bot(g)).harvested == 1
    assert "every fresh corpse in sight" in g.text()
    assert harvest(g) is False                                   # once: it shows -1 HP now


def test_ours_first_from_where_we_stand_and_on_foot() -> None:
    g = every_corpse()
    theirs(g, -40, x=101.0)                                      # nearer
    g.kill(-7, x=104.0)
    assert harvest(g) is True and g.casts_sent() == ["cast 21 -7"]
    g = every_corpse()
    theirs(g, -40, x=108.0)                                      # nearer, but a walk away too
    g.kill(-7, x=115.0)
    assert harvest(g) is True and g.casts_sent() == ["cast 21 -7"]


def test_up_to_eight_others_after_each_kill_of_ours() -> None:
    g = every_corpse()
    for i in range(corpses.OTHERS_MOST + 3):
        theirs(g, -100 - i, x=101.0 + i * 0.1)
    for _ in range(corpses.OTHERS_MOST + 3):
        harvest(g)
    assert len(g.casts_sent()) == corpses.OTHERS_MOST            # the field doesn't keep us from fighting
    g.kills = 1                                                  # a kill of ours: more of them
    assert harvest(g) is True and len(g.casts_sent()) == corpses.OTHERS_MOST + 1


def test_loot_npcs_players_summons_and_harvested_corpses_are_never_taken() -> None:
    g = every_corpse()
    theirs(g, -50, maxhp=0)                                      # loot on the ground: no HP to have had
    theirs(g, -51, kind="player")
    theirs(g, -52, kind="other")
    theirs(g, -53, kind="npc")
    theirs(g, -54, hp=-1)                                        # harvested already
    theirs(g, -55, maxhp=20_000_000)                             # a town NPC's HP
    assert harvest(g) is False and g.sent == []


def test_a_corpse_seen_dead_too_long_ago_is_left() -> None:
    g = every_corpse()
    theirs(g, -40, x=130.0)                                      # out of the walk: only seen
    assert harvest(g) is False
    g.clock.now += corpses.FRESH + 1
    g.entities[0]["x"] = 101.0                                   # (or we came close since)
    assert harvest(g) is False and g.sent == []


def test_an_id_we_killed_long_ago_can_be_someone_else_s_corpse_now() -> None:
    g = every_corpse()
    g.counted[-40] = g.clock.now - 10 * corpses.FRESH            # our kill of that id, long gone
    theirs(g, -40, hp=900)                                       # the game gave the id to a new monster...
    assert harvest(g) is False
    g.clock.now += 5
    g.entities[0]["hp"] = 0                                      # ... which another player killed
    assert harvest(g) is True and g.sent == ["cast 21 -40"]
    assert corpses.state(as_bot(g)).others == 1                  # counted as another's


def test_our_own_old_corpse_is_never_taken_again_as_another_s() -> None:
    g = every_corpse()
    g.answers = False                                            # our try brings no report
    g.kill(-7)
    assert harvest(g) is True and g.casts_sent() == ["cast 21 -7"]
    g.clock.now += corpses.FRESH + 1
    assert harvest(g) is False and g.casts_sent() == ["cast 21 -7"]


def test_a_race_lost_to_another_player_is_no_miss_of_ours() -> None:
    g = every_corpse()
    g.answers = False
    theirs(g, -40)

    def they_harvest(seconds: float) -> None:
        g.clock.now += seconds
        g.entities[0]["hp"] = -1                                 # their key got there first
    g.sleep = they_harvest                                       # type: ignore[method-assign]
    assert harvest(g) is True
    assert corpses.state(as_bot(g)).misses == 0
    assert "harvested by someone else" in g.text()


def test_another_s_corpse_further_than_a_short_walk_is_left() -> None:
    g = every_corpse()
    theirs(g, -40, x=100.0 + corpses.OTHERS_REACH + 2)           # within our walk for our own, not for theirs
    assert harvest(g) is False and g.sent == [] and g.walks == []
    g.kill(-7, x=100.0 + corpses.OTHERS_REACH + 2)
    assert harvest(g) is True and g.walks                        # our own: walked to as before


def test_a_new_map_forgets_the_ids_seen_on_the_last() -> None:
    g = every_corpse()
    theirs(g, -40, x=130.0)
    corpses.harvest(as_bot(g), dict(g.snap(), map={"id": 5301}))
    st = corpses.state(as_bot(g))
    assert -40 in st.seen_dead
    g.entities.clear()
    corpses.harvest(as_bot(g), dict(g.snap(), map={"id": 5281}))
    assert st.seen_dead == {} and st.map_id == 5281


def test_an_id_that_comes_back_alive_starts_fresh_when_it_dies_again() -> None:
    g = every_corpse()
    theirs(g, -40, x=130.0)
    harvest(g)
    st = corpses.state(as_bot(g))
    assert -40 in st.seen_dead
    g.entities[0]["hp"] = 900                                    # a new monster with that id
    harvest(g)
    assert -40 not in st.seen_dead


def test_another_s_corpse_waits_for_the_fight() -> None:
    g = every_corpse()
    theirs(g, -40)
    g.hostile = {-9}
    assert harvest(g) is False and g.sent == []


# ---------------------------------------------------------------- an attack cuts the harvest (corpse_retry)
class Struck(Game):
    """A monster comes at us as the cast goes out, which the server then doesn't answer."""

    strikes = True

    def cast(self, skill: int, target: int) -> str:
        if not self.strikes:
            return super().cast(skill, target)
        self.hostile = {-9}
        return "cast %d %d" % (skill, target)

    def fought(self) -> None:
        self.hostile = set()
        self.strikes = False


def cut_one(**profile: Any) -> Struck:
    g = Struck()
    g.p.update(corpse_retry=True, **profile)
    g.kill(-7)
    assert harvest(g) is True
    assert corpses.state(as_bot(g)).harvested == 0
    return g


def test_a_cut_harvest_is_left_unless_asked() -> None:
    g = Struck()
    g.kill(-7)
    assert harvest(g) is True
    g.fought()
    assert harvest(g) is False
    assert "once more" not in g.text()


def test_a_cut_harvest_is_taken_again_after_the_fight() -> None:
    g = cut_one()
    assert "an attack cut the harvest of Wolf - once more after the fight" in g.text()
    assert harvest(g) is False                        # the fight first
    g.fought()
    assert harvest(g) is True
    st = corpses.state(as_bot(g))
    assert st.harvested == 1 and st.misses == 0
    assert g.casts_sent() == ["cast 21 -7"] * 2       # the cut one, then the one that harvested
    assert harvest(g) is False


def test_cut_twice_it_is_left() -> None:
    g = cut_one()
    g.hostile = set()
    assert harvest(g) is True                         # the second try, cut too
    g.fought()
    assert harvest(g) is False
    assert g.text().count("once more after the fight") == 1


def test_a_corpse_that_dried_in_the_fight_is_not_taken() -> None:
    g = cut_one()
    g.fought()
    g.entities[0]["hp"] = -2
    assert harvest(g) is False


def test_the_same_id_killed_again_gets_its_own_second_try() -> None:
    g = cut_one()
    g.hostile = set()
    assert harvest(g) is True
    g.fought()
    g.clock.now += corpses.FRESH + 1
    g.entities.clear()
    g.kill(-7)
    g.strikes = True
    assert harvest(g) is True
    assert g.text().count("once more after the fight") == 2


def test_another_s_cut_corpse_counts_once_toward_the_others() -> None:
    g = Struck()
    g.p.update(corpse_retry=True, corpse_all=True)
    theirs(g, -40)
    assert harvest(g) is True
    assert corpses.state(as_bot(g)).others == 0
    g.fought()
    assert harvest(g) is True
    assert corpses.state(as_bot(g)).others == 1 and corpses.state(as_bot(g)).harvested == 1


def test_a_walk_an_attack_cut_is_walked_again() -> None:
    g = Game()
    g.p["corpse_retry"] = True
    g.kill(-7, x=112)
    g.walk_reaches = False

    def strike() -> None:
        g.hostile = {-9}
    g.on_walk = strike
    assert harvest(g) is True and g.sent == []
    assert "not reached on foot" not in g.text()
    g.hostile, g.walk_reaches, g.on_walk = set(), True, None
    assert harvest(g) is True and g.casts_sent() == ["cast 21 -7"]


def test_a_walk_that_failed_with_nothing_attacking_is_not_walked_again() -> None:
    g = Game()
    g.p["corpse_retry"] = True
    g.kill(-7, x=112)
    g.walk_reaches = False
    assert harvest(g) is True
    assert "left the corpse of Wolf: not reached on foot" in g.text()
    assert harvest(g) is False
