"""The game's follow key walked with the movement keys (engine/pfollow.py), on a pretend game."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest
from conftest import Clock, HostStub, returning

from unclefarmer import settings
from unclefarmer.engine import pfollow
from unclefarmer.gui.mainparts import runs, talk
from unclefarmer.link import AgentError

KEYS = {"up": "w", "down": "s", "left": "a", "right": "d"}
MOVES = {"a": (0, -1), "d": (0, 1), "w": (1, -1), "s": (1, 1)}      # key -> (axis, the way it goes)
MAP = 5121                  # open ground round (22..48, 20)
SPEED = 6.0                 # tiles a second


class Game:
    """A game as the follow key sees it: where we and Bob stand, what is held, the agent's answers."""

    def __init__(self) -> None:
        self.me = [22.0, 20.0]
        self.bob = [30.0, 20.0]
        self.entities = [{"id": 7, "kind": "player", "name": "Bob", "hp": 1, "maxhp": 1}]
        self.selected = 7
        self.mid = MAP
        self.menu = 0
        self.typing = False
        self.hp = 100
        self.presses = 0
        self.two = False
        self.held: set[str] = set()
        self.guard = False
        self.back = False           # the follow key is held back
        self.sent: list[str] = []
        self.refuse = False
        self.frozen = False
        self.found = True           # the agent found the game's follow method
        self.closed = False

    def press(self, twice: bool = False) -> None:
        self.presses += 1
        self.two = twice

    def move(self, seconds: float) -> None:
        if not self.frozen:
            for key in self.held:
                axis, way = MOVES[key]
                self.me[axis] += way * SPEED * seconds

    def send(self, line: str) -> str:
        self.sent.append(line)
        verb, _, arg = line.partition(" ")
        if verb == "keydown":
            if self.refuse:
                return "refused: no"
            self.held.add(arg)
            return "down"
        if verb == "keyup":
            self.held.discard(arg)
            return "up"
        if verb == "guardmods":
            self.guard = arg == "on"
            return arg
        return {"ping": "pong", "arm": "armed", "version": "mwagent %d" % pfollow.AGENT}[verb]

    def json(self, line: str) -> Any:
        self.sent.append(line)
        if line == "mem state":
            others = [dict(e, x=self.bob[0], y=self.bob[1]) if e["id"] == 7 else e for e in self.entities]
            return {"ok": True, "map": {"id": self.mid}, "entities": others,
                    "self": {"id": 1001, "x": self.me[0], "y": self.me[1], "hp": self.hp, "speed": 1}}
        if line == "mem ui":
            return {"target": self.selected}
        if line == "dialog":
            return {"ok": True, "open": self.menu}
        if line == "input":
            return {"ok": True, "open": self.typing}
        assert line.startswith("pfollow"), line
        if not self.found:
            return {"ok": False, "why": "the game's follow key wasn't found"}
        if line == "pfollow on":
            self.back = True
        if line == "pfollow off":
            self.back = False
        return {"ok": True, "on": self.back, "count": self.presses, "two": self.two}

    def close(self) -> None:
        self.closed = True


class Host(HostStub):
    def __init__(self) -> None:
        self.run: object | None = None
        self.said: list[str] = []

    def run_for(self, pid: int) -> Any:
        return self.run

    def character(self, pid: int) -> str | None:
        return "Hero"

    def log(self, line: str, speak: bool = False, who: str | None = None, private: bool = False) -> None:
        self.said.append(line)


class Setup:
    def __init__(self) -> None:
        self.game, self.host, self.clock = Game(), Host(), Clock()
        self.keeper = pfollow.Keeper(1, self.host, clock=self.clock)
        self.keeper.wanted = {"move_keys": KEYS, "diagonal": True}

    def turns(self, n: int) -> None:
        for _ in range(n):
            before = self.clock.now
            self.keeper.round(self.game)
            self.game.move(self.clock.now - before)

    def gap(self) -> float:
        return max(abs(self.game.bob[0] - self.game.me[0]), abs(self.game.bob[1] - self.game.me[1]))


@pytest.fixture
def s() -> Setup:
    made = Setup()
    made.turns(1)               # the key held back
    return made


def follow(s: Setup) -> None:
    s.game.press()
    s.game.press(twice=True)
    s.turns(3)


def test_one_press_walks_up_to_the_target_and_stops(s: Setup) -> None:
    assert s.game.back
    s.game.press()
    s.turns(3)
    assert s.game.held == {"d"} and s.game.guard
    s.turns(60)
    assert s.gap() <= pfollow.Walk.NEAR and not s.game.held and not s.game.guard
    assert s.keeper.walk is None and s.host.said == []


def test_two_presses_follow_the_target_and_rest_beside_it(s: Setup) -> None:
    follow(s)
    s.turns(60)
    assert s.gap() <= pfollow.Walk.NEAR and not s.game.held and s.keeper.walk is not None
    s.game.bob = [40.0, 23.0]
    s.turns(80)
    assert s.gap() <= pfollow.Walk.NEAR and not s.game.held
    assert s.host.said == ["following Bob"]


def test_a_movement_key_of_the_player_ends_a_resting_follow(s: Setup) -> None:
    follow(s)
    s.turns(60)
    s.game.me[0] -= 1.0         # one step the player took themselves
    s.turns(1)
    assert s.keeper.walk is None and s.host.said == ["following Bob", "no longer following Bob"]


def test_a_movement_key_against_ours_ends_the_walk(s: Setup) -> None:
    s.game.press()
    s.turns(4)
    s.game.me[1] += 2.0         # we hold no key that goes south
    s.turns(1)
    assert s.keeper.walk is None and not s.game.held and s.host.said == []


@pytest.mark.parametrize("window", ["menu", "typing"])
def test_it_waits_while_a_menu_or_the_text_box_is_up(s: Setup, window: str) -> None:
    follow(s)
    setattr(s.game, window, 1)
    s.clock.advance(0.3)
    s.turns(10)
    assert not s.game.held and not s.game.guard and s.keeper.walk is not None
    setattr(s.game, window, 0)
    s.clock.advance(0.3)
    s.turns(60)
    assert s.gap() <= pfollow.Walk.NEAR


@pytest.mark.parametrize("change", ["map", "dead"])
def test_a_new_map_or_a_death_ends_it(s: Setup, change: str) -> None:
    follow(s)
    if change == "map":
        s.game.mid = 1041
    else:
        s.game.hp = 0
    s.turns(1)
    assert s.keeper.walk is None and not s.game.held and s.host.said[-1] == "no longer following Bob"


def test_a_target_out_of_sight_for_a_while_ends_the_follow(s: Setup) -> None:
    follow(s)
    s.game.entities = []
    s.turns(10)
    assert s.keeper.walk is not None and not s.game.held
    s.turns(60)
    assert s.keeper.walk is None and s.host.said[-1] == "no longer following Bob"


def test_one_press_while_following_stops_following_and_walks_there(s: Setup) -> None:
    follow(s)
    s.game.bob = [45.0, 20.0]
    s.game.press()
    s.turns(120)
    assert s.host.said == ["following Bob", "no longer following Bob"]
    assert s.keeper.walk is None and s.gap() <= pfollow.Walk.NEAR


def test_the_second_press_of_a_double_says_following_again_not_stopped(s: Setup) -> None:
    follow(s)
    s.game.bob = [45.0, 20.0]
    s.game.press()
    s.turns(2)
    s.game.press(twice=True)
    s.turns(20)
    assert s.host.said == ["following Bob", "following Bob"]


@pytest.mark.parametrize("selected", [0, 1001, 99])
def test_a_press_with_nobody_to_walk_to_does_nothing(s: Setup, selected: int) -> None:
    s.game.selected = selected
    s.game.press()
    s.turns(3)
    assert s.keeper.walk is None and not s.game.held and s.host.said == []


def test_a_key_the_game_refuses_is_said(s: Setup) -> None:
    s.game.refuse = True
    s.game.press()
    s.turns(2)
    assert s.keeper.walk is None and s.host.said == ["key d didn't work: refused: no"]


def test_a_character_that_cannot_move_gives_up(s: Setup) -> None:
    s.game.frozen = True
    s.game.press()
    s.turns(300)
    assert s.keeper.walk is None and not s.game.held and not s.game.guard
    assert s.host.said == ["can't get to Bob"]


def test_someone_standing_in_the_way_is_walked_round(s: Setup) -> None:
    s.game.entities.append({"id": -5, "kind": "npc", "name": "Smith", "x": 26, "y": 20, "maxhp": pfollow.NPC_HP})
    s.game.press()
    seen: set[tuple[int, int]] = set()
    for _ in range(80):
        s.turns(1)
        seen.add((int(s.game.me[0] + 0.5), int(s.game.me[1] + 0.5)))
    assert (26, 20) not in seen and s.gap() <= pfollow.Walk.NEAR


def test_one_axis_at_a_time_for_a_character_that_does_not_walk_diagonally(s: Setup) -> None:
    s.keeper.wanted = {"move_keys": KEYS, "diagonal": False}
    s.game.bob = [30.0, 25.0]
    s.game.press()
    for _ in range(80):
        s.turns(1)
        assert len(s.game.held) <= 1
    assert s.gap() <= pfollow.Walk.NEAR


@pytest.mark.parametrize("why", ["unticked", "a run"])
def test_the_key_is_given_back_when_no_longer_wanted(s: Setup, why: str) -> None:
    follow(s)
    wanted = s.keeper.wanted
    if why == "a run":
        s.host.run = object()       # seen at once: nothing to wait for from the window
    else:
        s.keeper.wanted = {}
    s.turns(1)
    assert not s.game.back and not s.game.held and not s.game.guard and s.keeper.walk is None
    s.game.press()              # the game's own now
    s.host.run, s.keeper.wanted = None, wanted
    s.turns(3)
    assert s.game.back and s.keeper.walk is None and not s.game.held      # not walked afterwards


def test_blocks_of_long_ago_do_not_end_a_long_follow(s: Setup) -> None:
    follow(s)
    for x in (30.0, 40.0, 30.0, 40.0, 30.0, 40.0):
        s.game.bob = [x, 20.0]
        s.game.frozen = True
        s.turns(40)             # blocked for a while (one stuck), then free
        s.game.frozen = False
        s.turns(80)
    assert s.keeper.walk is not None and s.host.said == ["following Bob"]


def test_stop_ends_the_walk(s: Setup) -> None:
    follow(s)
    s.keeper.cancel()
    s.turns(2)
    assert s.keeper.walk is None and not s.game.held and s.host.said[-1] == "no longer following Bob"


def test_a_follow_method_not_there_is_asked_again_and_said_once() -> None:
    other = Setup()
    other.game.found = False
    other.turns(pfollow.TRIES - 1)
    assert other.host.said == []            # the game may not have loaded it yet
    other.turns(4)
    assert other.host.said == ["the follow key can't be walked: the game's follow key wasn't found"]
    other.game.found = True
    other.turns(1)
    assert other.game.back


def test_the_thread_gives_the_key_back_as_it_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    made = Setup()
    rounds: list[int] = []

    def one_round(link: Any) -> None:
        pfollow.Keeper.round(made.keeper, link)
        rounds.append(1)
        made.keeper.stop()

    monkeypatch.setattr(pfollow, "AgentLink", returning(made.game))
    monkeypatch.setattr(made.keeper, "round", one_round)
    made.keeper.run()
    assert rounds == [1] and made.game.closed and not made.game.back


def test_the_thread_leaves_an_older_agent_and_a_closed_game_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    made = Setup()
    old = Game()
    monkeypatch.setattr(old, "send", returning("mwagent %d" % (pfollow.AGENT - 1)))
    monkeypatch.setattr(pfollow, "AgentLink", returning(old))
    made.keeper.run()
    assert made.keeper.unsupported and old.closed and old.sent == []

    def gone(pid: int) -> Game:
        raise AgentError("no_game")

    monkeypatch.setattr(pfollow, "AgentLink", gone)
    Setup().keeper.run()                    # no traceback: the game closed


# ------------------------------------------------------------------ the window's side
def test_the_key_is_the_games_unless_the_box_is_ticked_and_no_bot_runs() -> None:
    window = cast(Any, SimpleNamespace(character=returning("Hero")))
    keys_for = talk.TalkMixin.follow_keys_for
    assert settings.load_profile("Hero")["follow_arrows"] is False and keys_for(window, 1) == {}
    p = settings.load_profile("Hero")
    p["follow_arrows"] = True
    settings.save_profile("Hero", p)
    assert keys_for(window, 1) == {"move_keys": p["move_keys"], "diagonal": True}
    window.character = returning(None)
    assert keys_for(window, 1) == {}


def wanted_of(pid: int) -> dict[str, Any]:
    return {"of": pid}


def test_stop_ends_the_walks_of_that_game_or_of_all() -> None:
    class Fake:
        cancelled = 0

        def cancel(self) -> None:
            self.cancelled += 1

    window = SimpleNamespace(follow_keys={1: Fake(), 2: Fake()})
    runs.cancel_follow_walks(window, 2)
    assert [k.cancelled for k in window.follow_keys.values()] == [0, 1]
    runs.cancel_follow_walks(window)
    assert [k.cancelled for k in window.follow_keys.values()] == [1, 2]
    runs.cancel_follow_walks(SimpleNamespace())      # a window without them


def test_one_keeper_per_game(monkeypatch: pytest.MonkeyPatch) -> None:
    class Fake:
        def __init__(self, pid: int, host: object, clock: object = None) -> None:
            self.pid, self.stopped, self.unsupported = pid, False, False

        def start(self) -> None:
            pass

        def stop(self) -> None:
            self.stopped = True

        def is_alive(self) -> bool:
            return not self.stopped

    monkeypatch.setattr(pfollow, "Keeper", Fake)
    window = cast(Any, SimpleNamespace(games=[(1, "A", ""), (2, "B", "")], follow_keys={}, clock=Clock(),
                                       follow_keys_for=wanted_of))
    talk.TalkMixin.keep_follow_keys(window)
    gone = window.follow_keys[2]
    assert gone.wanted == {"of": 2}
    window.games = [(1, "A", "")]
    talk.TalkMixin.keep_follow_keys(window)
    assert sorted(window.follow_keys) == [1] and gone.stopped
