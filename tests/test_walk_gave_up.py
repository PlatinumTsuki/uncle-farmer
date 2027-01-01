# pyright: reportPrivateUsage=false
"""A walk that gave up is said as such, never "arrived": the script's walk, go and travel, the Walk to
window, the dungeon entrances, a message's home and come, and the way to the end place."""

from __future__ import annotations

import contextlib
import os
import queue
import random
import threading
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import simgame
from conftest import Clock, as_bot, as_kind, returning, stand_in
from test_dialogs import SearchBot, _patch_model, _search_data
from test_follow import WalkingBot, friend
from test_messages_extra import FakeHost
from test_messages_extra import make as make_messenger
from test_runner import FakeRunner, bot_of, make
from test_script import FakeBot
from test_travel_part import Bot as TravelBot
from unclefarmer import atlas, dungeons, paths, settings
from unclefarmer.engine import beasts, follow, hazards, poisonmap, script, zonewalk
from unclefarmer.engine.bot import Bot
from unclefarmer.engine.botparts.base import Stopped
from unclefarmer.engine.botparts.farming import FarmingMixin
from unclefarmer.link import AgentLink

PLAINS = 1041
Said = list[tuple[str, bool]]


@pytest.fixture(autouse=True)
def quiet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(beasts, "owned", stand_in(beasts.owned, lambda b: [{"kind": "swift"}]))
    monkeypatch.setattr(beasts, "ensure", stand_in(beasts.ensure, lambda b, purpose: None))


def _spoken(said: Said, start: str) -> list[str]:
    return [line for line, speak in said if speak and line.startswith(start)]


def _lines(said: Said, start: str) -> list[str]:
    return [line for line, _speak in said if line.startswith(start)]


# ------------------------------------------------------------- a real walk that gives up, end to end

def _stuck_game(sim_env: Callable[..., simgame.SimGame], monkeypatch: pytest.MonkeyPatch) -> tuple[Bot, Said, Any]:
    """A real bot on a pretend game whose character never moves (a wall the map doesn't know)."""
    random.seed(3)
    game = sim_env(map_id=PLAINS, monsters=0, seed=3)
    world = game.world
    monkeypatch.setattr(world, "_walk", returning(None))
    said: Said = []

    def log(line: str, speak: bool = False) -> None:
        said.append((line, speak))
    bot = Bot(AgentLink(pid=os.getpid(), run_dir=paths.AGENT_RUN), dict(settings.PROFILE_DEFAULTS), log,
              threading.Event(), clock=game.clock)
    bot.agent_version, bot.agent_act = 99, True
    return bot, said, world


def _open_cell_near(world: Any) -> tuple[int, int]:
    m = atlas.model(PLAINS)
    x, y = int(world.x), int(world.y)
    cell = next(c for c in ((x + 12, y), (x - 12, y), (x, y + 12), (x, y - 12)) if m.ok(*c) and m.route((x, y), c))
    return cell


def test_a_go_that_gets_nowhere_says_where_it_stopped(sim_env: Callable[..., simgame.SimGame],
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    bot, said, world = _stuck_game(sim_env, monkeypatch)
    cell = _open_cell_near(world)
    bot.go(PLAINS, cell)
    want = "couldn't get to %d,%d on %s - stuck at %d,%d" % (*cell, atlas.label(PLAINS), int(world.x), int(world.y))
    assert _spoken(said, "couldn't get to") == [want] and bot.short_walk == want
    assert not _lines(said, "arrived")


def test_the_walk_to_window_says_it_once_at_the_end(sim_env: Callable[..., simgame.SimGame],
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """A walk-only run: go keeps the line for the run's end, which says it (not twice)."""
    bot, said, world = _stuck_game(sim_env, monkeypatch)
    bot.player_here = True
    bot.go(PLAINS, _open_cell_near(world))
    assert bot.short_walk.startswith("couldn't get to") and not _spoken(said, "couldn't get to")
    assert len(_lines(said, "couldn't get to")) == 1 and not _lines(said, "arrived")


# ------------------------------------------------------------- the run's end

class GaveUp(FakeRunner):
    def run(self) -> None:
        super().run()
        self.bot.short_walk = "couldn't get to 5,6 on the plains - stuck at 1,2"   # type: ignore[attr-defined]


class GaveUpAnswered(GaveUp):
    def run(self) -> None:
        super().run()
        self.bot.__dict__["short_told"] = True


@pytest.mark.parametrize("runner,tells", [(GaveUp, 1), (GaveUpAnswered, 0)])
def test_a_walk_only_run_never_ends_arrived(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                            runner: type[FakeRunner], tells: int) -> None:
    run, _links, logs, done = make(monkeypatch, tmp_path, walk=True, runner=runner)
    told: list[str] = []
    run.tell = told.append
    run.run()
    assert done == ["couldn't get to 5,6 on the plains - stuck at 1,2"] and bot_of(run).ran
    assert _spoken(logs, done[0]) == [] and any(line.endswith("stopped: " + done[0]) and speak for line, speak in logs)
    assert told == ["Stopped: " + done[0]] * tells


# ------------------------------------------------------------- script lines

@pytest.mark.parametrize("walked,said", [("arrived", False), ("near", False), ("map", False), ("stuck", True)])
def test_a_script_walk_says_when_it_gave_up(walked: str, said: bool) -> None:
    bot = FakeBot()
    bot.walk_to = returning(walked)                                   # type: ignore[method-assign]
    gave: list[str] = []
    bot.walk_gave_up = gave.append                                    # type: ignore[attr-defined]
    bot.short_walk_line = lambda mid, cell: "line %s %s,%s" % (mid, *cell)   # type: ignore[attr-defined]
    script.Runner(as_bot(bot), "walk 12 34\nsay on").run()
    assert gave == (["line 5121 12,34"] if said else [])
    assert ("on", True) in bot.logs                                   # the script goes on as before


def test_a_script_travel_says_when_its_last_walk_gave_up() -> None:
    bot = FakeBot()
    flags: list[bool] = []

    def travel(mid: int, cell: tuple[float, float] | None = None) -> str:
        flags.append(bot.__dict__.pop("trip_said_by_caller", False))
        return "short of it" if cell else ""
    bot.travel = travel                                               # type: ignore[method-assign]
    gave: list[str] = []
    bot.walk_gave_up = gave.append                                    # type: ignore[attr-defined]
    script.Runner(as_bot(bot), "travel 1041 at 5,6\ntravel 1041").run()
    assert flags == [True, True] and gave == ["short of it"]


# ------------------------------------------------------------- a trip

@pytest.fixture
def short_names(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(atlas, "label", stand_in(atlas.label, lambda mid: "map%d" % int(mid)))


@pytest.mark.parametrize("walked", ["arrived", "near", "stuck"])
@pytest.mark.parametrize("assistant", [False, True])
def test_travel_tells_its_caller_the_last_walk_gave_up(short_names: None, walked: str, assistant: bool) -> None:
    b = TravelBot()
    b.walk_result, b.walk_only = walked, assistant
    b._map = 1041
    got = b.travel(1041, (5, 6))
    want = "couldn't get to 5,6 on map1041 - stuck at 0,0" if walked == "stuck" else None
    assert got == want and b.walked == [(5, 6)]
    # a farm's or a follow's own trip writes it down; the assistant's caller says it itself
    assert b.lines.count("couldn't get to 5,6 on map1041 - stuck at 0,0") == (1 if want and not assistant else 0)


def test_travel_with_the_caller_saying_it_writes_nothing(short_names: None) -> None:
    b = TravelBot()
    b.walk_result = "stuck"
    b._map = 1041
    b.__dict__["trip_said_by_caller"] = True
    assert b.travel(1041, (5, 6)) and not [line for line in b.lines if line.startswith("couldn't get to")]
    assert "trip_said_by_caller" not in b.__dict__          # used once
    assert b.travel(1041, (5, 6)) in b.lines


def test_the_line_names_the_map_we_ended_up_on(short_names: None) -> None:
    """A way out of a stuck walk can leave the map: the line says where we are now."""
    b = TravelBot()
    b._map = 1001
    assert b.short_walk_line(1041, (5.9, 6.2)) == "couldn't get to 5,6 on map1041 - stuck at 0,0 (map1001)"


def test_a_go_with_a_zone_s_line_says_both(monkeypatch: pytest.MonkeyPatch) -> None:
    b = TravelBot()
    b.walk_gave_up = as_kind(type(b.walk_gave_up), b.walk_gave_up)
    said: list[tuple[str, bool]] = []
    b.log = lambda line, speak=False: said.append((line, speak))      # type: ignore[method-assign]
    b.travel = lambda dst, cell=None: "gave up"                       # type: ignore[method-assign]

    class Way:
        line = "in the zone at 1,2"
    monkeypatch.setattr(zonewalk, "aim", returning(__import__("contextlib").nullcontext(Way())))
    b.go(1041, (5, 6))
    assert said == [("in the zone at 1,2", True), ("gave up", True)] and b.short_walk == "gave up"


# ------------------------------------------------------------- up to an NPC

def _npc_bot(x: float) -> TravelBot:
    b = TravelBot()
    b.travel = lambda dst, cell=None: ""                              # type: ignore[method-assign]
    b.approach_value = {"name": "Guard", "x": x, "y": 0.0}
    return b


def test_a_go_to_an_npc_its_walk_gave_up_short_of_is_not_arrived() -> None:
    b = _npc_bot(9.0)
    b.go(1041, (9, 0), npc="Guard")
    assert "couldn't get to Guard - stuck at 0,0" in b.lines and not _has(b, "arrived next to")
    assert b.short_walk == "couldn't get to Guard - stuck at 0,0"


def test_a_go_to_an_npc_within_reach_is_arrived() -> None:
    b = _npc_bot(5.0)
    b.go(1041, (9, 0), npc="Guard")
    assert "arrived next to Guard" in b.lines and not _has(b, "couldn't get to")


def test_a_go_whose_talk_walks_the_rest_of_the_way_is_arrived() -> None:
    b = _npc_bot(9.0)
    b.go(1041, (9, 0), npc="Guard", talk=True)
    assert b.lines.count("arrived next to Guard") == 1 and not _has(b, "couldn't get to")


def test_a_go_that_cannot_talk_from_where_it_gave_up_stops() -> None:
    b = _npc_bot(9.0)
    b.talk_value = False
    with pytest.raises(Stopped, match="couldn't talk to Guard"):
        b.go(1041, (9, 0), npc="Guard", talk=True)
    assert not _has(b, "arrived next to")


def _has(b: TravelBot, start: str) -> bool:
    return any(line.startswith(start) for line in b.lines)


# ------------------------------------------------------------- dungeon entrances

class _Flat:
    def ok(self, x: int, y: int) -> bool:
        return True

    def nearest_walkable(self, x: int, y: int, r: int, comp: int | None = None) -> tuple[int, int]:
        return x, y


@pytest.mark.parametrize("walked", ["arrived", "stuck"])
def test_an_entrance_never_reached_is_not_called_the_wrong_circle(monkeypatch: pytest.MonkeyPatch,
                                                                   walked: str) -> None:
    b = TravelBot()
    b._map = 5
    b.walk_result = walked
    b.travel = lambda dst, cell=None: ""                              # type: ignore[method-assign]
    monkeypatch.setattr(atlas, "label", stand_in(atlas.label, lambda mid: "map%d" % int(mid)))
    monkeypatch.setattr(atlas, "model", stand_in(atlas.model, lambda mid: _Flat()))   # type: ignore[arg-type,return-value]
    monkeypatch.setattr(dungeons, "is_entrance", stand_in(dungeons.is_entrance, lambda e, name: False))
    with pytest.raises(Stopped) as stop:
        b.go_dungeon({"name": "Cave", "map": 5, "spots": [[31, 31]]})
    want = ("couldn't get to 31,31 on map5 - stuck at 0,0" if walked == "stuck"
            else "none of the entrances marked on map5 is the Cave circle")
    assert str(stop.value) == want


# ------------------------------------------------------------- the end place

class _Ending(FarmingMixin):
    def __init__(self, short: str) -> None:
        self.end_place = ("place", 1041, [5.0, 6.0])
        self.short, self.gave, self.flags = short, list[str](), list[bool]()

    def _out_of_the_dungeon_first(self) -> None:
        pass

    def _mend_before_the_end(self, stay: bool) -> None:
        pass

    def _finish_off(self) -> None:
        pass

    def map_id(self) -> int:
        return 1041

    def me(self) -> dict[str, Any]:
        return {"x": 50.0, "y": 50.0}

    def log(self, line: str, speak: bool = False) -> None:
        pass

    def travel(self, dst: int | str, cell: tuple[float, float] | None = None) -> str | None:
        self.flags.append(self.__dict__.pop("trip_said_by_caller", False))
        return self.short or None

    def walk_gave_up(self, line: str) -> None:
        self.gave.append(line)


@pytest.mark.parametrize("short", ["", "short of the end place"])
def test_the_way_to_the_end_place_says_when_it_gave_up(monkeypatch: pytest.MonkeyPatch, short: str) -> None:
    from unclefarmer.engine import poisonmap
    monkeypatch.setattr(poisonmap, "stays_out", returning(False))
    b = _Ending(short)
    b._finish_at()
    assert b.flags == [True] and b.gave == ([short] if short else [])


# ------------------------------------------------------------- come

class _Wall(WalkingBot):
    """Every walk gives up where it stands."""

    def walk_to(self, cell: tuple[float, float], map_change: bool = False,
                near: Callable[[dict[str, Any]], bool] | None = None) -> str:
        self.walks.append(cell)
        return "stuck"


STUCK = "I couldn't get to you: I'm stuck at 1, 1 on "


@pytest.mark.parametrize("known", ["in view", "one of our games", "said", "last seen"])
def test_come_never_says_here_after_a_walk_that_gave_up(monkeypatch: pytest.MonkeyPatch, clock: Clock,
                                                         known: str) -> None:
    monkeypatch.setattr(atlas, "model", stand_in(atlas.model, lambda mid: _Flat()))   # type: ignore[arg-type,return-value]
    w: dict[str, Any] = {"map": PLAINS, "me": {"x": 1.0, "y": 1.0},
                         "ents": [friend(20.0, 1.0)] if known == "in view" else []}
    b = _Wall(w)
    cell = None
    if known == "one of our games":
        b.locate = lambda name: (PLAINS, 60.0, 1.0)
    elif known == "said":
        cell = (60, 1)
    elif known == "last seen":
        b.last_seen = lambda name: (PLAINS, 60.0, 1.0, 20.0)
    answer = follow.come_to(as_bot(b), "Friend", PLAINS if cell else None, cell)
    assert answer.startswith(STUCK) and b.walks and getattr(b, "come_short", False)


def test_come_that_gets_there_says_so_and_clears_the_mark(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    monkeypatch.setattr(atlas, "model", stand_in(atlas.model, lambda mid: _Flat()))   # type: ignore[arg-type,return-value]
    b = WalkingBot({"map": PLAINS, "me": {"x": 1.0, "y": 1.0}, "ents": [friend(10.0, 1.0)]})
    b.__dict__["come_short"] = True
    assert follow.come_to(as_bot(b), "Friend") == "Here, next to you." and not b.__dict__["come_short"]


@pytest.mark.parametrize("short", [False, True])
def test_a_script_come_that_gave_up_says_so_and_tells_them_once(monkeypatch: pytest.MonkeyPatch, short: bool) -> None:
    def come_to(bot: Any, name: str, map_id: int | None = None, cell: tuple[int, int] | None = None) -> str:
        bot.__dict__["come_short"] = short
        return "answer"
    monkeypatch.setattr(follow, "come_to", stand_in(follow.come_to, come_to))
    bot = FakeBot()
    gave: list[str] = []
    told: list[str] = []
    bot.walk_gave_up = gave.append                                    # type: ignore[attr-defined]
    bot.tell = told.append                                            # type: ignore[attr-defined]
    script.Runner(as_bot(bot), 'come "Bob"').run()
    assert told == ["answer"] and gave == (["couldn't get to Bob"] if short else [])
    assert bot.__dict__.get("short_told") is short


# ------------------------------------------------------------- the edge of a zone

@pytest.mark.parametrize("walked,line", [("arrived", True), ("stuck", False), ("map", False)])
def test_a_walk_to_a_zone_s_edge_that_gave_up_says_nothing_of_the_edge(monkeypatch: pytest.MonkeyPatch,
                                                                       walked: str, line: bool) -> None:
    monkeypatch.setattr(atlas, "model", stand_in(atlas.model, lambda mid: _Flat()))   # type: ignore[arg-type,return-value]
    monkeypatch.setattr(atlas, "label", stand_in(atlas.label, lambda mid: "map%d" % int(mid)))
    bot = TravelBot()
    bot.walk_result = walked

    class Zone:
        name = "lava"
    way = zonewalk.Aim(5, (3.0, 4.0), Zone())                         # type: ignore[arg-type]
    assert zonewalk._to_edge(as_bot(bot), way, "why") == walked
    assert bool(way.line) is line


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    from unclefarmer.clock import CLOCK
    c = Clock()
    monkeypatch.setattr(CLOCK, "time", c.time)
    return c


# ------------------------------------------------------------- come's answer follows the last walk

def _flat(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(atlas, "model", stand_in(atlas.model, lambda mid: _Flat()))   # type: ignore[arg-type,return-value]


class _Scripted(WalkingBot):
    """Each walk plays the next step: its answer, and who is in view after it."""

    def __init__(self, world: dict[str, Any], *steps: tuple[str, list[dict[str, Any]]]) -> None:
        super().__init__(world)
        self.steps = list(steps)

    def walk_to(self, cell: tuple[float, float], map_change: bool = False,
                near: Callable[[dict[str, Any]], bool] | None = None) -> str:
        self.walks.append(cell)
        answer, self.w["ents"] = self.steps.pop(0)
        return answer


def test_come_forgets_an_old_stuck_once_a_later_walk_went_well(monkeypatch: pytest.MonkeyPatch,
                                                                clock: Clock) -> None:
    """The walk to the told cell gave up, then they came into view, were walked up to and went off again."""
    _flat(monkeypatch)
    b = _Scripted({"map": PLAINS, "me": {"x": 1.0, "y": 1.0}, "ents": []},
                  ("stuck", [friend(20.0, 1.0)]), ("near", []))
    answer = follow.come_to(as_bot(b), "Friend", PLAINS, (10, 1))
    assert "where you said" in answer and not b.__dict__["come_short"]


def test_come_remembers_a_stuck_on_the_way_to_one_who_goes_out_of_view(monkeypatch: pytest.MonkeyPatch,
                                                                       clock: Clock) -> None:
    _flat(monkeypatch)
    b = _Scripted({"map": PLAINS, "me": {"x": 1.0, "y": 1.0}, "ents": [friend(20.0, 1.0)]}, ("stuck", []))
    answer = follow.come_to(as_bot(b), "Friend")
    assert answer.startswith(STUCK) and b.__dict__["come_short"]


@pytest.mark.parametrize("walked,stuck", [("stuck", True), ("arrived", False)])
def test_come_to_a_zone_s_edge_it_never_reached_says_it_is_stuck(monkeypatch: pytest.MonkeyPatch, clock: Clock,
                                                                 walked: str, stuck: bool) -> None:
    _flat(monkeypatch)
    monkeypatch.setattr(hazards, "zone_of", stand_in(hazards.zone_of, lambda bot, x, y, mid=None: "lava"))
    monkeypatch.setattr(hazards, "safe_spot", stand_in(hazards.safe_spot, lambda bot, x, y, mid=None: (40.0, 1.0)))
    seen = [friend(20.0, 1.0)]
    b = _Scripted({"map": PLAINS, "me": {"x": 1.0, "y": 1.0}, "ents": seen}, *[(walked, seen)] * 8)
    answer = follow.come_to(as_bot(b), "Friend")
    assert answer.startswith(STUCK) is stuck and b.__dict__["come_short"] is stuck
    assert stuck or answer == "I can't come any closer: you are in lava."


# ------------------------------------------------------------- a message's home at a poisoned map's door

@pytest.mark.parametrize("walked,gave", [("arrived", []), ("", []), ("stuck", ["door line"])])
def test_home_at_the_door_speaks_of_the_last_walk_only(monkeypatch: pytest.MonkeyPatch, walked: str,
                                                       gave: list[str]) -> None:
    """The trip's last walk gave up, and the walk up to the door then got there (or we stood there)."""
    door = {"do": "exit", "map": PLAINS, "stand": [1, 1], "rect": [1, 1, 1, 1], "dest": 5141}
    for name, value in (("require_out", None), ("_door_to", door), ("_state", None), ("_spot", (5.0, 6.0)),
                        ("_walk_to_door", walked), ("_keeping_out", contextlib.nullcontext())):
        monkeypatch.setattr(poisonmap, name, returning(value))
    at = [1]
    said: list[str] = []
    told: list[str] = []

    def travel(mid: int, cell: tuple[float, float] | None = None) -> str:
        at[0] = mid
        return "trip line"
    bot = SimpleNamespace(map_id=lambda: at[0], travel=travel, log=returning(None),
                          short_walk_line=returning("door line"), walk_gave_up=said.append, tell=told.append)
    poisonmap.home_at_the_door(as_bot(bot))
    assert said == gave and told


# ------------------------------------------------------------- an NPC looked for in vain

@pytest.mark.parametrize("walked,line", [("stuck", "couldn't get to Baker - stuck at 0,0"),
                                         ("arrived", "can't find Baker here")])
def test_an_npc_whose_places_were_not_all_reached_is_not_called_missing(monkeypatch: pytest.MonkeyPatch,
                                                                        walked: str, line: str) -> None:
    _search_data(monkeypatch, [{"map": 1, "name": "Baker", "x": 5, "y": 5}])
    b = SearchBot()
    _patch_model(monkeypatch, b)
    b.walk_to = returning(walked)                                     # type: ignore[method-assign]
    trouble: list[str] = []
    b.say_trouble = trouble.append                                    # type: ignore[attr-defined]
    b._on_the_way = contextlib.nullcontext                            # type: ignore[attr-defined]
    monkeypatch.setattr(hazards, "errand_over", returning(False))
    assert b.approach("Baker") is None
    assert trouble == [line]


# ------------------------------------------------------------- `home` to a running farm

@pytest.mark.parametrize("short", ["", "short of the end place"])
def test_the_one_who_sent_home_hears_when_the_way_back_gave_up(monkeypatch: pytest.MonkeyPatch,
                                                               short: str) -> None:
    monkeypatch.setattr(poisonmap, "stays_out", returning(False))
    b = _Ending(short)
    heard: list[str] = []
    b.__dict__["home_asker"] = heard.append
    b._finish_at()
    assert heard == ([short] if short else []) and "home_asker" not in b.__dict__


def test_home_by_message_asks_to_hear_of_a_way_back_that_gave_up() -> None:
    bot = SimpleNamespace(requests=queue.Queue(), start_place=(1503, 40, 60), end_place=None)
    m = make_messenger(FakeHost(run=SimpleNamespace(bot=bot, walk=False)))
    m.cmd_home(1, "Ann", "")
    with pytest.raises(Stopped):
        bot.requests.get_nowait()(bot)
    bot.__dict__["home_asker"]("couldn't get to 5,6")
    assert [line for _to, _name, line, _when in m.outbox] == ["Stopped: couldn't get to 5,6"]
