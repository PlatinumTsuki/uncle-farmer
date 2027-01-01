# pyright: reportPrivateUsage=false
"""Walking on after a cast (agent 91 `freewalk`): who asks for it, when, and the fight carried on while
walking to the next monster."""
from __future__ import annotations

import math
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
import simgame
import test_reading
from conftest import as_bot, as_kind, returning
from test_assassin_profile import StunWalker, walk_steps
from test_fighting import Clock, Link, Pick, fight_bot, monster, straight_walk
from test_walking import Clock as WalkClock

from unclefarmer import applog, settings, stats
from unclefarmer.clock import CLOCK
from unclefarmer.engine import bosses, classplay, combat, freewalk
from unclefarmer.engine.bosszone import BossZone
from unclefarmer.engine.botparts import fighting
from unclefarmer.engine.botparts.base import NoWay


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock()
    monkeypatch.setattr(CLOCK, "time", c.time)
    return c


def nothing(*_args: Any) -> None:
    return None


def no(*_args: Any) -> bool:
    return False


def yes(*_args: Any) -> bool:
    return True


# ------------------------------------------------------------------ who asks
def test_one_place_decides_and_says_why() -> None:
    ticked = {"shoot_while_walking": True}
    assert freewalk.wanted(ticked, 91) == (True, "box ticked, run going")
    assert freewalk.wanted(ticked, 90) == (False, "older agent")
    assert freewalk.wanted({"shoot_while_walking": False}, 91) == (False, "box unticked")
    assert freewalk.wanted({}, 91) == (False, "box unticked")


class Said(list[str]):
    """The bot's log as FreeWalk uses it: every line, and in `aloud` the ones said aloud."""

    def __init__(self) -> None:
        super().__init__()
        self.aloud: list[str] = []

    def __call__(self, line: str, speak: bool = False) -> None:
        self.append(line)
        if speak:
            self.aloud.append(line)


NEXT_LOGIN = '"Attack while moving" is off until the next login'
GAME_AGAIN = '"Attack while moving" is off until the game is started again'


class Agent(Link):
    """The agent's side: answers `freewalk`, one answer after the other (the last one stays)."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers) or ["on"]
        super().__init__(send=self.answer)

    def answer(self, line: str) -> str:
        if line == "freewalk off":
            return "off"
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


def test_it_is_asked_for_once_and_not_again_while_it_is_on() -> None:
    link, said = Agent(), Said()
    w = freewalk.FreeWalk(link, said)
    w.keep(True, {}, 10.0)
    assert link.sent == ["freewalk on"] and w.on
    for i in range(500):
        w.keep(True, {"freewalk": True}, 10.0 + i)
    assert link.sent == ["freewalk on"] and w.on and said == []     # once, silently


def test_dropped_by_another_login_it_is_asked_for_again() -> None:
    link = Agent()
    w = freewalk.FreeWalk(link, print)
    w.keep(True, {}, 10.0)
    w.keep(True, {}, 11.0)                        # (that reading was older than the answer)
    assert not w.on and link.sent == ["freewalk on"]
    w.keep(True, {}, 10.0 + freewalk.ASK_AGAIN)
    assert w.on and link.sent == ["freewalk on"] * 2


def test_on_for_another_connection_is_not_ours() -> None:
    # another connection has it on: a run still asks, or it would end with that one
    link = Agent()
    freewalk.FreeWalk(link, print).keep(True, {"freewalk": True}, 10.0)
    assert link.sent == ["freewalk on"]


def test_a_paused_run_gives_the_game_its_pause_back_and_takes_it_again_after() -> None:
    link = Agent()
    w = freewalk.FreeWalk(link, print)
    b = as_bot(SimpleNamespace(free_walk=w))
    w.keep(True, {}, 10.0)
    freewalk.paused(b)
    freewalk.paused(b)                      # once
    assert link.sent == ["freewalk on", "freewalk off"] and not freewalk.on(b)
    w.keep(True, {}, 10.5)                  # going on: at the first reading, no wait
    assert link.sent == ["freewalk on", "freewalk off", "freewalk on"] and freewalk.on(b)
    freewalk.paused(as_bot(SimpleNamespace()))          # a run without it


def test_the_bot_s_own_pause_gives_it_back_and_the_next_reading_takes_it_again(clock: Clock) -> None:
    b = test_reading.Read()
    b.link.answers["mem"] = {"ok": True, "self": {"id": 1}}
    b.link.send_answers.update({"freewalk on": "on", "speech": "on"})
    b.p, b.agent_version = {"shoot_while_walking": True}, 91
    b._server_at = math.inf                    # (no look for a dead server: it reads the pause flag too)
    b.free_walk = freewalk.FreeWalk(b.link, b.lines.append)
    b.free_walk.keep(True, {}, clock.now)
    b.paused = test_reading.OnceSet()
    b.check()
    assert [x for x in b.link.sent if x.startswith("freewalk")] == ["freewalk on", "freewalk off"]
    b.snap()
    assert [x for x in b.link.sent if x.startswith("freewalk")] == ["freewalk on", "freewalk off", "freewalk on"]


def test_unwanted_it_goes_off_once_and_never_without_having_asked() -> None:
    link = Agent()
    w = freewalk.FreeWalk(link, print)
    w.keep(False, {"freewalk": True}, 10.0)       # (another connection's)
    assert link.sent == []
    w.keep(True, {}, 11.0)
    w.keep(False, {"freewalk": True}, 12.0)
    w.keep(False, {}, 13.0)
    assert link.sent == ["freewalk on", "freewalk off"] and not w.on


def test_the_servers_no_is_said_once_and_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    written: list[dict[str, Any]] = []
    monkeypatch.setattr(applog, "field", written.append)
    link, said = Agent("refused: the server puts our character back"), Said()
    w = freewalk.FreeWalk(link, said)
    for t in range(0, 900):
        w.keep(True, {}, float(t))
    assert said == said.aloud == [NEXT_LOGIN]
    assert len(link.sent) == 3 and not w.on       # 0, 300 and 600 s: another login may have come
    # the agent's own words are kept for the logs, not said
    assert written == [{"kind": "walk refused", "why": "refused: the server puts our character back"}]


def test_after_a_login_takes_it_again_a_new_no_is_said_again() -> None:
    link, said = Agent("refused: the server puts our character back", "on",
                       "refused: the server puts our character back"), Said()
    w = freewalk.FreeWalk(link, said)
    b = as_bot(SimpleNamespace(free_walk=w))
    w.keep(True, {}, 0.0)
    assert freewalk.refused(b)
    freewalk.paused(b)                            # a pause asks for nothing and says nothing
    w.keep(True, {}, 1.0)
    assert freewalk.refused(b) and said == [NEXT_LOGIN]
    w.keep(True, {}, freewalk.REST)               # another login: it is taken again
    assert w.on and not freewalk.refused(b) and said == [NEXT_LOGIN]
    w.keep(True, {}, freewalk.REST + 10)          # dropped, and the server's no again
    assert said.aloud == [NEXT_LOGIN] * 2 and freewalk.refused(b)
    assert not freewalk.refused(as_bot(SimpleNamespace()))


@pytest.mark.parametrize(("answer", "line"), [
    ("refused: the server puts our character back", NEXT_LOGIN),
    ("refused: the connection was lost right after such steps", GAME_AGAIN),
    ("error: it failed 3 times in a row", GAME_AGAIN),
    ("error: fields moved: game.ak.L", GAME_AGAIN),
    ("error: java.lang.IllegalStateException", GAME_AGAIN),
    ("", NEXT_LOGIN),
])
def test_the_line_says_only_that_the_box_is_off_and_until_when(answer: str, line: str) -> None:
    link, said = Agent(answer), Said()
    w = freewalk.FreeWalk(link, said)
    for t in range(0, 60):
        w.keep(True, {}, float(t))
    assert said == said.aloud == [line]
    assert not any(word in line.lower() for word in ("pause", "speed", "cast", "walk", "step", "server"))


def test_a_game_of_another_shape_is_given_up_after_a_few_tries() -> None:
    link, said = Agent("error: fields moved: game.ak.L"), Said()
    w = freewalk.FreeWalk(link, said)
    w.keep(True, {}, 0.0)
    w.keep(True, {}, 5.0)
    assert said == []                             # a map loading answers like that too
    w.keep(True, {}, 10.0)
    w.keep(True, {}, 100.0)
    assert said == said.aloud == [GAME_AGAIN]
    assert len(link.sent) == 3


@pytest.mark.parametrize("answer", ["error: fields moved: game.ak.L", "error: it failed 3 times in a row"])
def test_after_an_error_it_is_not_asked_again_so_the_line_stays_true(answer: str) -> None:
    link, said = Agent(answer, answer, answer, "on"), Said()
    w = freewalk.FreeWalk(link, said)
    for t in range(0, 2000, 5):
        w.keep(True, {}, float(t))
    w.stop()                                      # the box unticked, then ticked again
    w.keep(True, {}, 2000.0)
    assert not w.on and said == [GAME_AGAIN]
    assert link.sent == ["freewalk on"] * (1 if "it failed" in answer else 3)


@pytest.mark.parametrize("away", ["error: nowin: no game.Win frame", "error: noworld: not logged in",
                                  "error: noplayer: our character isn't in the world",
                                  "error: busy: the game kept changing the map"])
def test_between_two_maps_nothing_is_said_of_the_walk(away: str) -> None:
    link, said = Agent(*[away] * 10, "on"), Said()
    w = freewalk.FreeWalk(link, said)
    for t in range(0, 100, 5):
        w.keep(True, {"freewalk": w.asked}, float(t))
    assert said == [] and w.on and link.sent == ["freewalk on"] * 11


def test_what_is_only_away_does_not_count_against_the_game() -> None:
    away, moved = "error: noplayer: our character isn't in the world", "error: fields moved: game.ak.L"
    link, said = Agent(moved, away, away, away, moved, "on"), Said()
    w = freewalk.FreeWalk(link, said)
    for t in range(0, 30, 5):
        w.keep(True, {"freewalk": w.asked}, float(t))
    assert said == [] and w.on


def test_a_runs_bot_asks_as_it_is_set_up_only_with_the_box() -> None:
    for box, agent, want in ((True, 91, ["freewalk on"]), (False, 91, []), (True, 90, [])):
        link = Agent()
        b = as_bot(SimpleNamespace(a=link, p={"shoot_while_walking": box}, agent_version=agent, free_walk=None,
                                   log=print))
        freewalk.start(b)
        assert link.sent == want and freewalk.on(b) is bool(want)
        freewalk.look(b, {"freewalk": True} if want else {})
        freewalk.look(b, None)
        assert link.sent == want


def test_the_box_counts_for_a_run_under_way_too(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    key = settings.character_profile("Hero", 41, "S2")

    def tick(on: bool) -> None:
        p = settings.load_profile(key)
        p["shoot_while_walking"] = on
        settings.save_profile(key, p)
        clock.advance(freewalk.Box.EVERY)
    tick(False)
    link = Agent()
    p = settings.load_profile(key)
    b = as_bot(SimpleNamespace(a=link, p=p, agent_version=91, free_walk=None, log=print, profile_key=key))
    freewalk.start(b)
    freewalk.look(b, {})
    assert link.sent == []
    tick(True)
    freewalk.look(b, {})
    freewalk.look(b, {"freewalk": True})
    assert link.sent == ["freewalk on"] and p["shoot_while_walking"] is True      # (and it shoots on its way from now on)
    real = settings.load_profile_strict

    def locked(_key: str) -> dict[str, Any]:
        raise OSError("in use")
    monkeypatch.setattr(settings, "load_profile_strict", locked)
    tick(False)
    freewalk.look(b, {"freewalk": True})
    assert link.sent == ["freewalk on"]                       # not known: as it was
    monkeypatch.setattr(settings, "load_profile_strict", real)
    clock.advance(freewalk.Box.EVERY)
    freewalk.look(b, {"freewalk": True})
    assert link.sent == ["freewalk on", "freewalk off"] and p["shoot_while_walking"] is False
    # what the run saves later is what it learnt, not this box
    settings.save_profile(key, dict(settings.load_profile(key), shoot_while_walking=True))
    p["attack_range"] = 12.5
    settings.save_profile(key, p)
    assert settings.load_profile(key)["shoot_while_walking"] is True


def test_a_connection_lost_right_after_is_said_and_not_tried_again_soon() -> None:
    link, said = Agent("refused: the connection was lost right after such steps"), Said()
    w = freewalk.FreeWalk(link, said)
    for t in range(0, 600):
        w.keep(True, {}, float(t))
    assert len(link.sent) == 2 and said == said.aloud == [GAME_AGAIN]


# ------------------------------------------------------------------ what came of it
def counts(**changed: int) -> dict[str, Any]:
    return {"ok": True, "on": True, "casts": 10, "moving": 4, "stood": 3, "stood_ms": 60, "ended": 9, "put": 1, "back": 0,
            **changed}


def test_a_farms_counts_go_to_the_field_log_and_the_results(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    written: list[dict[str, Any]] = []
    monkeypatch.setattr(applog, "field", written.append)
    now = counts()
    tally = stats.Tally("Hero", "Farming")
    b = as_bot(SimpleNamespace(a=Link(json=lambda line: now), agent_version=91, kills=5, character="Hero", tally=tally,
                               p={"shoot_while_walking": True}, free_walk=None))
    c = freewalk.Count(b, 1503)
    clock.advance(freewalk.NOTE_EVERY - 1)
    c.note(b)
    assert written == []
    now.update(casts=110, moving=64, stood=60, stood_ms=660, ended=99, put=3, back=2)
    b.kills = 45
    clock.advance(1)
    c.note(b)
    row = written[0]
    assert (row["kind"], row["map"], row["s"], row["kills"], row["why"]) == ("walk", 1503, 600.0, 40, "box ticked, run going")
    assert {k: row[k] for k in freewalk.COUNTS} == {"casts": 100, "moving": 60, "stood": 57, "stood_ms": 600, "ended": 90,
                                                    "put": 2, "back": 2}
    assert row["before"]["casts"] == 10 and row["before"]["put"] == 1       # farmed without it until then
    c.note(b, final=True)
    assert len(written) == 1                      # nothing cast since: no line
    now.update(counts(casts=7))                   # the game was started again: its counts begin at 0
    c.note(b, final=True)
    assert written[1]["casts"] == 7 and written[1]["ended"] == 9 and "before" not in written[1]
    now.update(casts=27)                          # a farm held inside this one counted these itself
    b.kills = 60
    c.restart(b)
    c.note(b, final=True)
    assert len(written) == 2 and c.kills == 60
    r = tally.result()
    assert r["own_casts"] == 107 and r["put_back"] == 2
    lines = "\n".join(stats._time_lines(stats.add_up([r, r])))
    assert "Casts on the move: 128 of 214, stopped 0.01 s each; the server put the character back 4 times" in lines


def test_a_dungeons_casts_are_the_tools_results() -> None:
    tally = stats.Tally("Hero", "Dungeon", tool="dungeon")
    tally.note_walk({"own_casts": 50, "casts_moving": 5, "pauses_ended": 5})
    assert [r["own_casts"] for r in tally.results()] == [50]
    assert "Casts on the move: 5 of 50" in "\n".join(stats._time_lines(tally.result()))


def test_nothing_is_said_of_it_where_no_pause_was_ended() -> None:
    tally = stats.Tally("Hero", "Farming")
    tally.note_walk({"own_casts": 50, "casts_moving": 5})
    assert "Casts on the move" not in "\n".join(stats._time_lines(tally.result()))
    assert "own_casts" not in stats.Tally("Hero", "Farming").result()       # an older agent: nothing at all


def test_a_farm_without_it_sends_nothing_at_all(clock: Clock) -> None:
    link = Link(json=lambda line: counts())
    b = as_bot(SimpleNamespace(a=link, agent_version=91, kills=0, p={}, tally=None, free_walk=None))
    assert freewalk.count(b, 1503) is None and link.calls == []
    b.free_walk = freewalk.FreeWalk(link, print)
    assert freewalk.count(b, 1503) is not None and link.calls == ["freewalk"]


def test_counts_that_cannot_be_read_are_left_out(clock: Clock) -> None:
    def gone(line: str) -> Any:
        raise OSError("closed")
    for link, agent in ((Link(json=gone), 91), (Link(json=lambda line: {"ok": False}), 91), (Link(json=gone), 90)):
        b = as_bot(SimpleNamespace(a=link, agent_version=agent, kills=0, p={}, tally=None))
        c = freewalk.Count(b, 1503)
        assert c.was is None
        c.note(b, final=True)                     # a farm that ends with the game gone still ends


# ------------------------------------------------------------------ the fight on the way
class Book(Pick):
    """A ranged book on the test's clock: a press is cast 0.1 s later, then a second's cooldown."""
    class_play = classplay.of("Hunter")

    def __init__(self, clock: Clock, hit: Callable[[int], None]) -> None:
        super().__init__(ready=0.0, pick=("j", "Arcane Shot"), cls="Hunter")
        self.clock, self.hit = clock, hit
        self.press_confirmed = True
        self.at, self.last = 0.0, -10.0
        self.target = 0
        self.takes = True                         # the game casts what is pressed
        self.better = False
        self.moving: list[bool] = []

    def ready_in(self, now: float, *, burst: bool = False) -> float:
        if not self.press_confirmed:
            return max(0.0, self.at + combat.RETRY - now)       # (as the real book: a press not cast yet)
        return max(0.0, self.last + 1.0 - now)

    def gcd_wait(self, now: float) -> bool:
        return self.ready_in(now) > 0

    def pick(self, snap: dict[str, Any], target: dict[str, Any], *,
             target_check: Callable[[combat.Skill], bool] | None = None, burst: bool = False) -> Any:
        if self.gcd_wait(self.clock.now):
            return "wait"
        got = super().pick(snap, target, target_check=target_check)
        if isinstance(got, tuple):
            self.moving.append(bool(self.__dict__.get("on_the_move")))
            self.press_confirmed, self.at, self.target = False, self.clock.now, target["id"]
        return got

    def read_casts(self, me: Any) -> None:
        if not self.press_confirmed and self.takes and self.clock.now - self.at >= 0.1:
            self.press_confirmed, self.last = True, self.clock.now
            self.casts_done += 1
            self.hit(self.target)

    def note_first_burst_send(self, now: float) -> None:
        pass

    def better_standing(self, snap: dict[str, Any], target: dict[str, Any]) -> bool:
        return self.better


class Field:
    """A ranged character (10 tiles) farming on open ground; its monsters, and a walk at 4 tiles a second."""

    def __init__(self, clock: Clock, monkeypatch: pytest.MonkeyPatch, *monsters: dict[str, Any]) -> None:
        self.clock, self.mobs = clock, {m["id"]: m for m in monsters}
        b = self.b = fight_bot(attack_range=10.0, shoot_while_walking=True, fight_timeout=60.0, emergency_below=50)
        straight_walk(b)
        b.clock = as_kind(type(CLOCK), clock)
        b.self_ = {"id": 1, "x": 100.0, "y": 100.0, "hp": 100.0, "maxhp": 100.0}
        b.agent_act, b.farm_filter = True, (None, "", "", [])
        b.walk_on_to = lambda snap: b.targets(snap, None, "", "", [])      # (as the farm loop sets it for its fights)
        b.boss_zone, b.in_instance = None, False
        b.own_hp_share = combat.hp_pct
        b.snap = lambda: {"map": {"id": 5121}, "self": dict(b.self_), "entities": [dict(m) for m in self.mobs.values()]}
        b.field_record = {"id": -1}
        b.free_walk = as_kind(freewalk.FreeWalk, SimpleNamespace(on=True))
        b.attackers = lambda: set[int]()
        b.pet_attackers = lambda: set[int]()
        b.doomed = lambda e, me, steps=None, rng=None: False
        b.count_kills = lambda snap=None: []
        self.sb = Book(clock, self.hit)
        b.skillbook = as_kind(combat.SkillBook, self.sb)
        self.walks: list[tuple[float, float]] = []
        self.outcome: str | None = None           # what the walk answers without a step
        self.each: Callable[[], None] = lambda: None
        b.walk_to = self.walk_to
        monkeypatch.setattr(fighting.pets, "look_after", nothing)
        monkeypatch.setattr(fighting.pets, "heal_in_fight", no)
        monkeypatch.setattr(fighting.teamheal, "look_after", no)
        monkeypatch.setattr(fighting.bosses, "coming", nothing)

    def hit(self, mid: int) -> None:
        if mid in self.mobs:
            self.mobs[mid]["hp"] = max(0, self.mobs[mid]["hp"] - 200)

    def walk_to(self, cell: tuple[float, float], map_change: bool = False,
                near: Callable[[dict[str, Any]], bool] | None = None) -> str:
        self.walks.append(cell)
        if self.outcome is not None:
            return self.outcome
        me, near_at = self.b.self_, 0.0
        for _step in range(5000):
            d = math.hypot(cell[0] - me["x"], cell[1] - me["y"])
            if d < 0.3:
                return "arrived"
            self.clock.advance(0.04)
            me["x"] += (cell[0] - me["x"]) / d * 0.16
            me["y"] += (cell[1] - me["y"]) / d * 0.16
            self.each()
            stop, near_at = self.b._near_due(near, me, near_at)
            if stop:
                return "near"
        raise AssertionError("a walk without end")

    def go(self) -> tuple[bool, fighting._Fight]:
        f = fighting._Fight(self.b, self.mobs[-1])
        return fighting._OnTheWay(self.b, f).go(), f


def test_the_picked_monster_is_finished_on_the_way_to_the_next(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=700, maxhp=700), monster(-2, x=130.0, y=102.0))
    over, f = w.go()
    assert not over                               # (the standing fight's own look finds it dead, and counts it)
    assert w.mobs[-1]["hp"] == 0 and f.checked == 0.0
    assert w.b.self_["x"] > 107.0                 # four casts, a second apart: some 12 tiles walked
    assert w.walks == [(130.0, 102.0)] and w.sb.moving == [True] * 4
    rec = w.b.field_record
    assert rec is not None and rec["moving_shots"] >= 3 and rec["moving_s"] > 2.0
    assert w.sb.__dict__["on_the_move"] is False and w.b.look_early is None        # nothing left set


@pytest.mark.parametrize("why", ["not on", "box off in the field", "melee", "not picked by the farm", "on the way to a door",
                                 "lost once"])
def test_without_it_the_fight_stands_as_ever(clock: Clock, monkeypatch: pytest.MonkeyPatch, why: str) -> None:
    w = Field(clock, monkeypatch, monster(-1, x=109.0), monster(-2, x=130.0))
    if why == "not on":
        w.b.free_walk = as_kind(freewalk.FreeWalk, SimpleNamespace(on=False))
    elif why == "box off in the field":
        w.b.p["shoot_while_walking"] = False
    elif why == "melee":
        w.b.p["attack_range"] = 3.0
    elif why == "not picked by the farm":
        w.b.field_record = None
    elif why == "on the way to a door":
        w.b.walk_on_to = None                     # (leave_fighting, farm_away: they pick by rules of their own)
    else:
        w.b.lost_walking = -1, fighting._Fight(w.b, w.mobs[-1]).map, clock.now + 5
    assert w.go()[0] is False
    assert w.walks == [] and w.sb.picked == [] and w.b.keys_pressed == []


def test_one_lost_on_another_map_or_a_while_ago_is_no_matter(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    for lost in ((-1, 777, clock.now + 5), (-1, None, clock.now - 1), (-9, None, clock.now + 5)):
        w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=700, maxhp=700), monster(-2, x=130.0))
        w.b.lost_walking = lost
        w.go()
        assert w.walks == [(130.0, 100.0)]


@pytest.mark.parametrize("others", [
    [],                                                       # nobody else
    [monster(-2, x=92.0)],                                    # in reach already: shot from here, after this one
    [monster(-2, x=60.0)],                                    # behind us: this one would be out of reach at once
])
def test_with_nobody_to_walk_to_it_stands(clock: Clock, monkeypatch: pytest.MonkeyPatch, others: list[dict[str, Any]]) -> None:
    w = Field(clock, monkeypatch, monster(-1, x=109.5), *[dict(m) for m in others])
    assert w.go()[0] is False and w.walks == []


def super_text(tmp_path: Any, monkeypatch: pytest.MonkeyPatch, *lines: str) -> Any:
    """A game folder whose list of beings holds these lines; the file's path."""
    folder = tmp_path / "game" / "language" / "english" / "more"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "role_description_npc.txt"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    monkeypatch.setattr(settings, "load_app", returning({"game_folder": str(tmp_path / "game")}))
    monkeypatch.setattr(bosses, "_super", None)
    return path


def bossed(clock: Clock, monkeypatch: pytest.MonkeyPatch, name: str, **extra: Any) -> Field:
    return Field(clock, monkeypatch, dict(monster(-1, x=109.0, hp=90000, maxhp=90000, name=name), **extra),
                 monster(-2, x=130.0))


def test_a_field_boss_we_do_not_keep_away_from_is_finished_standing(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    w = bossed(clock, monkeypatch, "Monkey King Wukong")
    w.b.p["boss_distance"] = 0                    # "0: off": a boss is picked as any monster
    assert w.go()[0] is False
    assert w.walks == [] and w.sb.picked == [] and w.b.keys_pressed == []      # the standing fight does it all


def test_in_a_dungeon_its_boss_is_finished_standing(clock: Clock, monkeypatch: pytest.MonkeyPatch,
                                                    tmp_path: Any) -> None:
    super_text(tmp_path, monkeypatch,
               "Princess Cathy; level {d} super monster; The lady of the manor.",
               "Princess Cathy; level $1 super monster; The lady of the manor.",
               "Maid; level {d} elite monster; A maid.", "Maid; level $1 elite monster; A maid.", "")
    for name, inside, walks in (("Princess Cathy", True, 0), ("Maid", True, 1), ("Princess Cathy", False, 1)):
        w = bossed(clock, monkeypatch, name)
        w.b.in_instance, w.b.move_shots = inside, True
        w.go()
        assert len(w.walks) == walks, (name, inside)      # (outside one, only the field bosses are bosses)


def test_a_dungeon_boss_is_known_under_either_of_its_names(clock: Clock, monkeypatch: pytest.MonkeyPatch,
                                                           tmp_path: Any) -> None:
    # a language pack shows another name than the server sends (agent 85: server_name)
    super_text(tmp_path, monkeypatch, "Grizzly King; level 60 super monster; A bear.",
               "Roi Grizzly; level 60 super monster; Un ours.")
    for shown, sent in (("Roi Grizzly", "Grizzly King"), ("grizzly  KING", None), ("Big Bear", "Grizzly King")):
        w = bossed(clock, monkeypatch, shown, **({"server_name": sent} if sent else {}))
        w.b.in_instance, w.b.move_shots = True, True
        w.go()
        assert w.walks == [], shown


def test_without_the_games_list_no_dungeon_boss_is_known(clock: Clock, monkeypatch: pytest.MonkeyPatch,
                                                         tmp_path: Any) -> None:
    path = super_text(tmp_path, monkeypatch, "Old Bear Hero; level 60 super monster; A bear.")
    path.unlink()                                 # can't be read: as before, the walk goes on
    w = bossed(clock, monkeypatch, "Old Bear Hero")
    w.b.in_instance, w.b.move_shots = True, True
    w.go()
    assert len(w.walks) == 1
    path.write_text("Old Bear Hero; level 60 super monster; A bear.\n", encoding="utf-8")
    assert bosses.is_super(monster(-1, name="Old Bear Hero"))       # read again: a failure isn't kept
    assert not bosses.is_super(monster(-1, name="Old Bear Hero", kind="other"))
    assert not bosses.is_super(monster(-1, name=""))
    monkeypatch.setattr(settings, "load_app", returning({"game_folder": ""}))
    assert bosses.super_monsters() == frozenset()                  # no game folder set


def test_a_dungeon_boss_of_the_data_list_needs_no_game_list(clock: Clock, monkeypatch: pytest.MonkeyPatch,
                                                            tmp_path: Any) -> None:
    # the names the distance kept from a boss goes by (data/bosses.json "others") are bosses here too
    super_text(tmp_path, monkeypatch).unlink()
    for inside, walks in ((True, 0), (False, 1)):
        w = bossed(clock, monkeypatch, "Grizzly King")
        w.b.in_instance, w.b.move_shots = inside, True
        w.go()
        assert len(w.walks) == walks, inside


def test_a_hurt_boss_in_sight_keeps_us_standing_only_with_the_distance_kept(clock: Clock, monkeypatch: pytest.MonkeyPatch,
                                                                            tmp_path: Any) -> None:
    # neither striking us nor hurt by us: the team's fight, which the distance kept from it counts us in
    super_text(tmp_path, monkeypatch).unlink()
    for keep, walks in ((True, 0), (False, 1)):
        w = Field(clock, monkeypatch, monster(-1, x=105.0, hp=90000, maxhp=90000), monster(-2, x=140.0),
                  monster(-3, x=108.0, hp=400000, maxhp=500000, name="Grizzly King"))
        w.b.in_instance, w.b.move_shots = True, True
        w.b.p["boss_fight_keep"] = keep
        w.sb.cls = "Hunter"
        w.go()
        assert (len(w.walks) == 0) == (walks == 0), keep


def boss_beside(clock: Clock, monkeypatch: pytest.MonkeyPatch, name: str) -> Field:
    """We fight a wolf; another stands far off; `name` stands beside us."""
    w = Field(clock, monkeypatch, monster(-1, x=105.0, hp=90000, maxhp=90000), monster(-2, x=140.0),
              monster(-3, x=108.0, hp=500000, maxhp=500000, name=name))
    w.b.p["boss_distance"] = 0                    # a field boss is then picked as any monster
    return w


@pytest.mark.parametrize("how", ["strikes us", "strikes our pet", "hurt by us"])
@pytest.mark.parametrize("dungeon", [True, False])
def test_a_boss_that_joined_the_fight_keeps_us_by_the_monster_we_hit(
        clock: Clock, monkeypatch: pytest.MonkeyPatch, tmp_path: Any, dungeon: bool, how: str) -> None:
    super_text(tmp_path, monkeypatch, "Grizzly King; level 60 super monster; A bear.")
    w = boss_beside(clock, monkeypatch, "Grizzly King" if dungeon else "Monkey King Wukong")
    w.b.in_instance, w.b.move_shots = dungeon, True
    if how == "strikes us":
        w.b.attackers = lambda: {-3}
    elif how == "strikes our pet":
        w.b.pet_attackers = lambda: {-3}
    else:
        w.b.kill_tracker.hit[-3] = 1
    over, f = w.go()
    assert not over and w.walks == [] and w.sb.picked == [] and f.checked == 0.0


@pytest.mark.parametrize("why", ["only in sight", "dead", "a plain monster strikes", "that name outside a dungeon"])
def test_a_boss_that_is_not_in_the_fight_changes_nothing(
        clock: Clock, monkeypatch: pytest.MonkeyPatch, tmp_path: Any, why: str) -> None:
    super_text(tmp_path, monkeypatch, "Grizzly King; level 60 super monster; A bear.")
    names = {"a plain monster strikes": "Bear", "that name outside a dungeon": "Grizzly King"}
    w = boss_beside(clock, monkeypatch, names.get(why, "Monkey King Wukong"))
    if why != "only in sight":
        w.b.attackers = lambda: {-3}
    if why == "dead":
        w.mobs[-3]["hp"] = 0
    w.go()
    assert len(w.walks) == 1 and w.sb.picked


def test_a_boss_that_starts_striking_during_the_walk_ends_it(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    w = boss_beside(clock, monkeypatch, "Monkey King Wukong")
    striking: set[int] = set()
    w.b.attackers = lambda: striking

    def strikes() -> None:
        if w.b.self_["x"] > 101.0:
            striking.add(-3)
    w.each = strikes
    over, f = w.go()
    assert not over and len(w.walks) == 1 and f.checked == 0.0
    assert 101.0 < w.b.self_["x"] < 102.0         # a look later at most, not the 40 tiles to the next one


def test_a_monster_left_behind_goes_back_to_the_farm_loop_once(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Field(clock, monkeypatch, monster(-1, x=104.0, hp=90000, maxhp=90000), monster(-2, x=140.0))
    seen: list[float] = []
    w.each = lambda: seen.append(w.b.self_["x"] - 104.0)
    w.go()
    assert max(seen) <= 10.0                      # it stops while this one is still in reach...
    # ...unless it leaps off: out of reach is not fought on standing, and not left alone either
    w = Field(clock, monkeypatch, monster(-1, x=104.0, hp=90000, maxhp=90000), monster(-2, x=140.0))
    began = clock.now

    def leaps() -> None:
        if clock.now - began > 0.5:
            w.mobs[-1]["x"] = 80.0
    w.each = leaps
    over, _f = w.go()
    rec = w.b.field_record
    assert over and rec is not None and rec["why"] == "walked on" and -1 not in w.b.skip
    assert "walked on" in fighting.NO_KILL
    assert w.b.lost_walking is not None and w.b.lost_walking[0] == -1
    w.mobs[-1]["x"], w.walks = w.b.self_["x"] + 4.0, []
    assert w.go()[0] is False and w.walks == []


def stands(w: Field, change: Callable[[], None]) -> None:
    """Half a second into the walk something changes: the walk ends, the fight goes on standing."""
    began = w.clock.now

    def each() -> None:
        if w.clock.now - began > 0.5:
            change()
    w.each = each
    over, f = w.go()
    assert not over and f.seen is not None and f.seen["hp"] > 0
    assert w.clock.now - began < 1.2 and len(w.walks) == 1


@pytest.mark.parametrize("why", ["our pet loses HP fast", "low HP", "HP to rest at", "a boss", "a danger zone",
                                 "a channel", "the box unticked", "the server's no", "a wall between"])
def test_what_needs_us_on_the_spot_ends_the_walk(clock: Clock, monkeypatch: pytest.MonkeyPatch, why: str) -> None:
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=90000, maxhp=90000), monster(-2, x=150.0))
    b = w.b

    def change() -> None:
        if why == "our pet loses HP fast":
            b.pet_threat_until, b.pet_suspects = clock.now + 10, {-9}
        elif why == "low HP":
            b.p["rest_below"] = 1
            b.self_["hp"] = 49.0
        elif why == "HP to rest at":
            b.self_["hp"] = 59.0                  # over the emergency mark (50), under the one to rest at (60)
        elif why == "the box unticked":
            b.p["shoot_while_walking"] = False
        elif why == "the server's no":
            b.free_walk = as_kind(freewalk.FreeWalk, SimpleNamespace(on=False))
        elif why == "a boss":
            monkeypatch.setattr(fighting.bosses, "coming", yes)
        elif why == "a danger zone":
            monkeypatch.setattr(fighting.hazards, "must_leave", yes)
        elif why == "a channel":
            w.sb.better = True
            w.sb.last = -10.0
        else:
            b.clear_shot = lambda me, mob, mid=None: False
    if why == "a wall between":
        began = clock.now
        w.each = lambda: change() if clock.now - began > 0.5 else None
        over, _f = w.go()
        assert over and b.lost_walking is not None      # no shot from here: the farm loop walks up to it again
        return
    stands(w, change)


def test_in_a_dungeon_only_the_emergency_mark_counts(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    # (the farm never rests there: a walk that waited for the rest mark would only stand and shoot)
    for hp, walks in ((59.0, 1), (49.0, 0)):
        w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=700, maxhp=700), monster(-2, x=130.0))
        w.b.in_instance, w.b.move_shots, w.b.self_["hp"] = True, True, hp
        w.go()
        assert len(w.walks) == walks


def test_monsters_in_reach_on_the_way_are_walked_past(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    # the fight goes on towards the first one that isn't in reach yet: the others are shot after this one
    w = Field(clock, monkeypatch, monster(-1, x=109.0, y=104.0, hp=700, maxhp=700), monster(-2, x=108.0, y=101.0),
              monster(-3, x=109.0, y=99.0), monster(-4, x=132.0))
    w.go()
    assert w.walks == [(132.0, 100.0)] and w.mobs[-1]["hp"] == 0


def test_a_monster_that_strikes_us_or_our_pet_does_not_stop_the_walk(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    # it comes along and is taken next: stopping for each, a strong character on a crowded farm hardly walked on
    w = Field(clock, monkeypatch, monster(-1, x=109.0, y=104.0, hp=700, maxhp=700), monster(-2, x=108.0, y=101.0),
              monster(-4, x=132.0))
    w.b.attackers, w.b.pet_attackers = lambda: {-2}, lambda: {-2}
    w.go()
    assert w.walks == [(132.0, 100.0)] and w.mobs[-1]["hp"] == 0


def test_a_boss_zone_that_shuts_ends_the_walk_into_it(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    # (a third one, outside the zone: the walk set out again towards it, through the zone maybe)
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=90000, maxhp=90000), monster(-2, x=141.0),
              monster(-3, x=145.0, y=115.0))
    began, avoid = clock.now, list[tuple[float, float, float, float]]()

    def look(_snap: dict[str, Any]) -> bool:
        """The farm's boss zone: a boss comes in sight half a second into the walk."""
        if avoid or clock.now - began <= 0.5:
            return False
        avoid.append((140, 90, 160, 110))
        return True                               # (said once, as BossZone.look does)
    w.b.boss_zone = as_kind(BossZone, SimpleNamespace(look=look))
    w.b.walk_on_to = lambda snap: w.b.targets(snap, None, "", "", avoid)
    over, f = w.go()
    assert not over and f.seen is not None and len(w.walks) == 1
    assert w.b.self_["x"] < 104.0                 # half a second's steps, and no more


def test_the_monster_itself_striking_us_ends_nothing(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=700, maxhp=700), monster(-2, x=130.0))
    w.b.attackers = lambda: {-1}
    w.go()
    assert w.mobs[-1]["hp"] == 0 and len(w.sb.moving) == 4


def test_casts_the_game_will_not_make_end_it(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=700, maxhp=700), monster(-2, x=150.0))
    w.sb.takes = False
    over, f = w.go()
    assert not over and w.sb.refused == ["Arcane Shot"] * fighting._OnTheWay.REFUSED
    assert f.refused_run == 0       # the standing fight has its own tries, not what the walk had left of them
    # pressed again and again until then, never faster than the walk can bear
    assert 10 <= len(w.b.keys_pressed) <= 2 * combat.BURST_MAX / fighting._OnTheWay.PRESS_AGAIN + 2


@pytest.mark.parametrize("takes", [False, True])
def test_the_box_to_press_again_and_again_counts_on_the_way_too(clock: Clock, monkeypatch: pytest.MonkeyPatch,
                                                                takes: bool) -> None:
    # unticked: one press a pick, as a standing fight sends it, and nothing is put aside as refused
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=700, maxhp=700), monster(-2, x=150.0))
    w.b.p["press_burst"], w.sb.takes = False, takes
    w.go()
    assert len(w.b.keys_pressed) == len(w.sb.moving) > 1 and w.sb.refused == []
    rec = w.b.field_record
    assert rec is not None and (rec["moving_shots"] >= 3 if takes else rec["moving_shots"] == 0)


def test_a_channel_a_combo_freed_is_pressed_until_cast_on_the_way(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    # as in a fight we stand in: pressed again for free_burst_time, and given back when nothing cast it
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=700, maxhp=700), monster(-2, x=150.0))
    w.sb.cls, w.sb._pick, w.sb.takes = "Elf", ("j", "Pyroblast"), False
    w.go()
    assert len(w.b.keys_pressed) > len(w.sb.moving) >= 1
    assert w.sb.restored and set(w.sb.restored) == {"Pyroblast"}


def test_a_channel_a_combo_freed_and_cast_on_the_way_is_not_given_back(clock: Clock,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=700, maxhp=700), monster(-2, x=150.0))
    w.sb.cls, w.sb._pick = "Elf", ("j", "Pyroblast")
    w.go()
    assert w.sb.moving and w.sb.restored == []


def test_a_walk_that_stops_mid_press_gives_the_freed_channel_back(clock: Clock,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    # the monster slips out of reach while the press waits for its cast: the walk ends, not the channel
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=90000, maxhp=90000), monster(-2, x=150.0))
    w.sb.cls, w.sb._pick, w.sb.takes = "Elf", ("j", "Pyroblast"), False

    def slips() -> None:
        if w.sb.moving:
            w.mobs[-1]["x"] = 60.0
    w.each = slips
    w.go()
    assert len(w.sb.moving) == 1 and w.sb.restored == ["Pyroblast"] and w.sb.refused == []


def test_unticked_press_burst_presses_once_on_the_way(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=700, maxhp=700), monster(-2, x=150.0))
    w.b.p["press_burst"] = False
    w.sb.takes = False
    w.go()
    assert len(w.b.keys_pressed) == len(w.sb.moving)


def test_a_pet_heal_due_on_the_way_lets_go_of_the_keys_first(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    # the heal's presses hold the loop up to 1.2 s: sent with the walking keys held, we walked on blind
    real = fighting.pets.heal_in_fight
    pet = monster(50, x=100.0, y=101.0, name="Fang belongs to Hero", hp=100, maxhp=1000, kind="player", side=-1)
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=90000, maxhp=90000), monster(-2, x=150.0), pet)
    monkeypatch.setattr(fighting.pets, "heal_in_fight", real)
    b = w.b
    b.self_["name"], b.p["pets"] = "Hero", [{"name": "Fang", "use": True}]
    w.sb.__dict__.update(healer=returning({"name": "Heal"}), ready=returning(True), own_heal_mark=returning(None))
    healed: list[tuple[bool, int]] = []                    # (on a walk's leg?, how many legs so far)

    def cast_on(*_args: Any) -> bool:
        healed.append((b.look_early is not None, len(w.walks)))
        clock.advance(1.0)                                  # the heal's presses, until the game casts it
        return True
    monkeypatch.setattr(fighting.pets.teamheal, "cast_on", cast_on)
    w.go()
    assert healed and not any(on_the_walk for on_the_walk, _legs in healed)
    assert healed[0][1] == 1 and len(w.walks) >= 2          # the keys let go for it, then the walk went on
    assert b.walk_heal is None and b.self_["x"] > 104.0


@pytest.mark.parametrize("diagonal", [False, True])
def test_a_fight_carried_on_goes_on_pressing_through_a_stun(monkeypatch: pytest.MonkeyPatch, diagonal: bool) -> None:
    c = WalkClock()
    monkeypatch.setattr(CLOCK, "time", c.time)
    monkeypatch.setattr(applog, "field", nothing)
    looks = [(x, x) for x, _y in walk_steps()] if diagonal else walk_steps()

    def stunned_looks(carried_on: bool, stop: bool = False) -> tuple[str, list[float]]:
        began = c.now
        w = StunWalker(c, list(looks), stun=(began + 0.5, began + 3.5))
        w.look_early = (lambda: False) if carried_on else None
        seen: list[float] = []

        def near(_me: dict[str, Any]) -> bool:
            seen.append(c.now - began)
            return stop and seen[-1] > 1.5
        got = w.walk_diag((10.0, 10.0), near=near) if diagonal else w.walk_axis(0, 10.0, near=near)
        return got, [t for t in seen if 1.0 < t < 3.4]
    got, during = stunned_looks(True)
    assert got == "arrived" and len(during) >= 5            # skills are cast while stunned: it goes on
    assert stunned_looks(True, stop=True)[0] == "near"      # ... and what ends the walk still does
    assert stunned_looks(False) == ("arrived", [])          # an ordinary walk waits the stun out, as before


def test_a_refusal_for_the_distance_ends_the_fight_too(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=700, maxhp=700), monster(-2, x=150.0))
    monkeypatch.setattr(fighting.refusals, "heard", yes)
    monkeypatch.setattr(fighting.refusals, "note", nothing)
    assert w.go()[0] is True and -1 in w.b.skip   # left alone a moment, as standing


def test_nothing_instant_to_press_is_for_the_standing_fight(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=700, maxhp=700), monster(-2, x=150.0))
    w.sb._pick = None
    assert w.go()[0] is False and w.b.keys_pressed == []


def test_the_next_one_gone_another_is_walked_to(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=700, maxhp=700), monster(-2, x=135.0), monster(-3, x=145.0))
    began = clock.now

    def taken() -> None:
        if clock.now - began > 0.5:
            w.mobs.pop(-2, None)
    w.each = taken
    w.go()
    assert w.walks == [(135.0, 100.0), (145.0, 100.0)] and w.mobs[-1]["hp"] == 0


def test_one_reported_dead_but_still_shown_is_not_walked_to_again_and_again(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=700, maxhp=700), monster(-2, x=135.0))
    w.sb.downed[-2] = clock.now + 10
    assert w.go()[0] is False and w.walks == []


def test_one_doomed_by_the_straight_line_only_is_not_picked_and_dropped_for_ever(clock: Clock,
                                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    # targets() judges it by the walk's steps (shorter, say, to the safe ground next to it) and keeps
    # it; the walk's own look judged it by the straight line and dropped it: picked again, every look
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=700, maxhp=700), monster(-2, x=135.0), monster(-3, x=145.0))
    w.b.doomed = lambda e, me, steps=None, rng=None: e["id"] == -2 and steps is None
    w.go()
    assert w.walks == [(145.0, 100.0)] and w.mobs[-1]["hp"] == 0


def test_one_the_walk_cannot_get_any_nearer_is_walked_to_once(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    # deep in a rock, say: we already stand where the walk to it ends, and it is still not in reach
    w = Field(clock, monkeypatch, monster(-1, x=109.0), monster(-2, x=130.0))

    def there(cell: tuple[float, float], map_change: bool = False, near: Any = None) -> str:
        w.walks.append(cell)
        assert len(w.walks) < 5, "walked to the same one again and again"
        return "arrived"
    w.b.walk_to = there
    assert w.go()[0] is False and w.walks == [(130.0, 100.0)]


def test_a_channel_worth_standing_for_is_seen_before_the_first_step(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Field(clock, monkeypatch, monster(-1, x=109.0), monster(-2, x=130.0))
    w.sb.better = True
    over, f = w.go()
    assert not over and w.walks == [] and f.checked > 0          # and the look just made is not made again
    w.sb.better = False
    w.b.self_["hp"] = 1.0
    assert w.go()[1].checked == 0.0               # but what may end the fight gets a full look at once


@pytest.mark.parametrize("outcome", ["stuck", "map", "no way"])
def test_a_walk_that_fails_leaves_a_standing_fight(clock: Clock, monkeypatch: pytest.MonkeyPatch, outcome: str) -> None:
    w = Field(clock, monkeypatch, monster(-1, x=109.0), monster(-2, x=130.0))
    w.outcome = outcome
    if outcome == "no way":
        def no_way(cell: tuple[float, float], map_change: bool = False, near: Any = None) -> str:
            raise NoWay("no way")
        w.b.walk_to = no_way
    assert w.go()[0] is False
    rec = w.b.field_record
    assert (-2 in w.b.skip) is (outcome == "stuck") and -1 not in w.b.skip
    assert rec is not None and "why" not in rec   # the picked monster's own record isn't ended by it
    assert w.b.look_early is None


def test_a_stop_in_the_middle_of_it_leaves_nothing_set(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Field(clock, monkeypatch, monster(-1, x=109.0), monster(-2, x=130.0))

    def stopped() -> None:
        raise fighting.Stopped("stopped by you")
    w.each = stopped
    with pytest.raises(fighting.Stopped):
        w.go()
    assert w.b.look_early is None and not w.sb.__dict__.get("on_the_move")


# ------------------------------------------------------------------ the skill book's part
def real_book(clock: Clock, skills: list[str], profile: dict[str, Any] | None = None) -> combat.SkillBook:
    from conftest import Bot as BookBot
    from conftest import Clock as BookClock
    from conftest import Game, as_parts
    c = BookClock()
    c.now = clock.now
    return combat.SkillBook(as_parts(BookBot(Game(c, skills), profile)))


def looked_at(*mobs: dict[str, Any]) -> dict[str, Any]:
    return {"map": {"id": 5121}, "self": {"id": 1, "x": 100.0, "y": 100.0, "hp": 5000, "maxhp": 5000}, "entities": list(mobs)}


def test_a_channel_that_does_more_is_worth_standing_for(clock: Clock) -> None:
    small, big = monster(-1, x=105.0, hp=4000, maxhp=4000), monster(-1, x=105.0, hp=900000, maxhp=900000)
    assert not real_book(clock, ["Arcane Shot", "Aimed Shot"]).better_standing(looked_at(small), small)     # no channel at all
    elf = real_book(clock, ["Fireball", "Sear"])
    assert not elf.better_standing(looked_at(small), small)          # a debuff is no use on a short fight
    assert elf.better_standing(looked_at(big), big)                  # on a long one it is
    far = monster(-1, x=140.0, hp=900000, maxhp=900000)
    assert not elf.better_standing(looked_at(far), far)              # not from there
    never = real_book(clock, ["Fireball", "Sear"], {"skill_use": {"Sear": "never"}})
    assert not never.better_standing(looked_at(big), big)
    mine = real_book(clock, ["Magic Sphere", "Ice Arrow"], {"skill_use": {"Ice Arrow": "ready"}})
    assert mine.better_standing(looked_at(small), small) is (
        any(s["name"] == "Ice Arrow" for s in mine._usable(mine.page(), False, clock.now)[1]))    # the player's own choice
    # it presses and turns nothing
    assert elf.press_confirmed and not elf.pending


def test_a_fight_on_the_way_puts_its_instant_class_buffs_up_too(clock: Clock) -> None:
    sb = real_book(clock, ["Fireball", "Critical Blaze"])
    me = looked_at()["self"]
    sb.on_the_move = True
    assert sb.class_press(me, clock.now, (False, 1)) is None         # a single shot on the way leaves them alone
    sb.moving_fight = True
    assert sb.class_press(me, clock.now, (False, 1)) == ("u", "Critical Blaze")


# ------------------------------------------------------------------ a whole run, simulated
def ranged_farm(sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch, minutes: int, *, on: bool = True,
                strict: bool = False) -> tuple[simgame.SimGame, simgame.Soak]:
    monkeypatch.setattr(simgame, "SKILLS", [("Arcane Shot", 0.0, 9000, 20.0), ("Aimed Shot", 6.0, 18000, 20.0)])
    settings.save_profile(simgame.NAME, dict(settings.PROFILE_DEFAULTS, attack_range=19.5, shoot_while_walking=on))
    game = sim_env(monsters=30)
    game.version = 91
    w = game.world
    w.cast_pause, w.select_reach, w.free_walk, w.strict = 0.45, 20.0, set(), strict
    s = simgame.Soak(game, "end_at here\nfarm minutes=%d" % minutes, watchdog=200).go()
    assert s.reason == "finished" and not s.timed_out and not game.errors, list(s.lines)[-10:]
    assert game.closed_holding == [] and simgame.errors_logged() == ""
    return game, s


@pytest.mark.slow
def test_a_run_asks_once_and_it_ends_with_its_connection(sim_env: Callable[..., simgame.SimGame],
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    fields: list[dict[str, Any]] = []
    monkeypatch.setattr(applog, "field", fields.append)
    game, s = ranged_farm(sim_env, monkeypatch, 5)
    assert [x for x in game.free_walk_asked if x] == ["on"]
    assert game.world.free_walk == set()          # nobody said off: the connection closed
    assert game.world.walked["ended"] > 50 and game.world.truth["kills"] >= 20
    assert any(r.get("moving_shots") for r in fields if r["kind"] == "fight")
    assert [r["on"] for r in fields if r["kind"] == "walk"] == [True]
    assert s.said("is off until") == []


@pytest.mark.slow
def test_a_server_that_puts_us_back_ends_it_and_the_farm_goes_on(sim_env: Callable[..., simgame.SimGame],
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    game, s = ranged_farm(sim_env, monkeypatch, 5, strict=True)
    assert len(s.said(NEXT_LOGIN)) == 1
    assert game.world.walked["back"] == 5 and game.world.truth["kills"] >= 15


@pytest.mark.slow
def test_unticked_nothing_is_asked(sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch) -> None:
    game, _s = ranged_farm(sim_env, monkeypatch, 3, on=False)
    assert game.free_walk_asked == [] and game.world.walked["ended"] == 0      # not even the counts are read


@pytest.mark.slow
@pytest.mark.parametrize("taken", [True, False])
def test_one_that_fights_from_close_by_is_not_told_it_is_on_right_after_off(
        sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch, taken: bool) -> None:
    settings.save_profile(simgame.NAME, dict(settings.PROFILE_DEFAULTS, shoot_while_walking=True))
    game = sim_env(monsters=10)
    game.version = 91
    game.world.free_walk = set()
    if not taken:
        game.world.walked["back"] = 5             # the server's no, from before this run
    s = simgame.Soak(game, "end_at here\nfarm minutes=1", watchdog=200).go()
    assert s.reason == "finished" and not game.errors, list(s.lines)[-10:]
    assert len(s.said("fights from close by")) == (1 if taken else 0)
    assert len(s.said(NEXT_LOGIN)) == (0 if taken else 1)


class Early(Book):
    """As the real book: a press repeated until cast (burst) may go BURST_EARLY before the cooldown ends."""

    def __init__(self, clock: Clock, hit: Callable[[int], None]) -> None:
        super().__init__(clock, hit)
        self.bursts: list[bool] = []

    def ready_in(self, now: float, *, burst: bool = False) -> float:
        wait = super().ready_in(now)
        return max(0.0, wait - (combat.BURST_EARLY if burst else 0.0))

    def pick(self, snap: dict[str, Any], target: dict[str, Any], *,
             target_check: Callable[[combat.Skill], bool] | None = None, burst: bool = False) -> Any:
        if self.ready_in(self.clock.now, burst=burst) > 0:
            return "wait"
        self.bursts.append(burst)
        self.press_confirmed, self.at, self.target = False, self.clock.now, target["id"]
        return ("j", "Arcane Shot")


def walking_fight(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> tuple[Field, fighting._OnTheWay]:
    w = Field(clock, monkeypatch, monster(-1, x=109.0, hp=90000, maxhp=90000), monster(-2, x=150.0))
    f = fighting._Fight(w.b, w.mobs[-1])
    w.b.fight_position(f, w.b.snap())
    return w, fighting._OnTheWay(w.b, f)


def test_a_press_on_the_way_goes_early_as_one_in_a_standing_fight_does(clock: Clock,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    w, on = walking_fight(clock, monkeypatch)
    book = Early(clock, w.hit)
    on.f.sb = as_kind(combat.SkillBook, book)
    book.last = clock.now - 1.0 + combat.BURST_EARLY - 0.01        # a second's cooldown, 0.14 s left
    on.looked, w.b.walk_heal = clock.now - 1.0, False
    assert on.due()                                                # looked at now, not when it ends
    on.press(clock.now)
    assert w.b.keys_pressed == ["j"] and book.bursts == [True]


def test_what_ends_the_walk_is_looked_at_before_a_press_that_goes_early(clock: Clock,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    w, on = walking_fight(clock, monkeypatch)
    book = Early(clock, w.hit)
    on.f.sb = as_kind(combat.SkillBook, book)
    book.last = clock.now - 1.0 + combat.BURST_EARLY - 0.01
    book.better, w.b.walk_heal = True, False                       # a channel that does more is ready
    on.press(clock.now)
    assert on.stand and w.b.keys_pressed == []


def test_a_cast_reported_late_on_the_way_is_counted_once_and_not_refused(clock: Clock,
                                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    w, on = walking_fight(clock, monkeypatch)
    w.sb.cls, w.sb.press_confirmed, w.sb.at = "Elf", False, clock.now - 1.0
    on.f.refused_run = 1
    on.trying = ("j", "Pyroblast", clock.now - 1.0)
    real_read = w.sb.read_casts
    reads: list[float] = []

    def read_casts(me: Any) -> None:
        reads.append(clock.now)
        if len(reads) > 1:                    # the report turns up between the two looks at it
            real_read(me)
    w.sb.read_casts = read_casts                                  # type: ignore[method-assign]
    on.press_again(as_kind(combat.SkillBook, w.sb), "j", "Pyroblast", clock.now - 1.0, clock.now)
    assert on.shots == 1 and on.trying is None
    assert w.sb.refused == [] and w.sb.restored == [] and on.f.refused_run == 0


@pytest.mark.parametrize("reach, keys", [(20, ["j"]), (5, [])])
def test_a_freed_channel_is_pressed_again_on_the_way_only_within_its_range(
        clock: Clock, monkeypatch: pytest.MonkeyPatch, reach: int, keys: list[str]) -> None:
    # freed of its channel it has no channel to wait for, and the range it always has: 9 tiles off
    w, on = walking_fight(clock, monkeypatch)
    w.sb.cls, w.sb.takes, w.sb.press_confirmed = "Elf", False, False
    w.sb.info = {"Pyroblast": {"name": "Pyroblast", "range": reach, "cast": 2.0}}
    on.trying, on.pressed_at = ("j", "Pyroblast", clock.now), clock.now - 1.0
    on.press_again(as_kind(combat.SkillBook, w.sb), "j", "Pyroblast", clock.now, clock.now)
    assert w.b.keys_pressed == keys and not on.over
