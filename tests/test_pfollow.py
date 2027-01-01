"""The game's follow key walked with the movement keys (engine/pfollow.py), on a pretend game."""

from __future__ import annotations

import os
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
RESTART = "the follow key can't be walked: restart the game so the new agent loads"
MODIFIER_HELD = pfollow.modifier_held      # the real one: every test else has no key held


@pytest.fixture(autouse=True)
def hands_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever the person running the tests has their fingers on."""
    monkeypatch.setattr(pfollow, "modifier_held", returning(False))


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
        self.counted: list[str] = []    # the movement keys the agent was asked to count
        self.moves = 0                  # ... and the player's own presses of them

    def press(self, twice: bool = False) -> None:
        self.presses += 1
        self.two = twice

    def tap(self, key: str) -> None:
        """The player's own press of a key: the agent sees it whether or not it moves us."""
        if key in self.counted:
            self.moves += 1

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
        if line.startswith("pfollow on"):
            self.back = True
            self.counted = line.split()[2:]
        if line == "pfollow off":
            self.back, self.counted = False, []
        return {"ok": True, "on": self.back, "count": self.presses, "two": self.two, "moves": self.moves}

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


@pytest.mark.parametrize("key", ["d", "a", "w"])        # the key we hold, the one against it, one across
def test_the_players_own_press_ends_the_follow_though_we_barely_moved(s: Setup, key: str) -> None:
    follow(s)
    assert s.game.held == {"d"} and s.game.counted == ["a", "d", "s", "w"]
    s.game.tap(key)
    s.turns(1)
    assert s.keeper.walk is None and not s.game.held and not s.game.guard
    assert s.host.said == ["following Bob", "no longer following Bob"]


def test_the_players_own_press_ends_a_resting_follow_and_one_walk(s: Setup) -> None:
    follow(s)
    s.turns(60)
    s.game.tap("w")
    s.turns(1)
    assert s.keeper.walk is None and s.host.said == ["following Bob", "no longer following Bob"]
    s.game.bob = [45.0, 20.0]
    s.game.press()
    s.turns(3)
    s.game.tap("d")
    s.turns(1)
    assert s.keeper.walk is None and not s.game.held


def test_a_movement_key_pressed_before_the_follow_key_does_not_end_the_walk(s: Setup) -> None:
    s.game.tap("d")
    s.game.press()
    s.turns(5)
    assert s.keeper.walk is not None and s.game.held == {"d"}
    s.game.tap("w")             # ... nor one before a second press of the follow key
    s.game.press(twice=True)
    s.turns(5)
    assert s.keeper.walk is not None and s.game.held == {"d"}


def test_the_keys_to_count_follow_the_settings(s: Setup) -> None:
    s.keeper.wanted = {"move_keys": {"up": "z", "down": "s", "left": "q", "right": "d"}, "diagonal": True}
    s.game.press()              # a press noted before the agent hears of the new keys is not lost
    s.turns(3)
    assert s.game.counted == ["d", "q", "s", "z"] and s.keeper.walk is not None and s.game.held == {"d"}


@pytest.mark.parametrize("window", ["menu", "typing"])
def test_keys_pressed_in_a_menu_do_not_end_the_follow(s: Setup, window: str) -> None:
    follow(s)
    setattr(s.game, window, 1)
    s.clock.advance(0.3)
    s.turns(2)
    s.game.tap("s")             # the menu's cursor
    s.turns(2)
    setattr(s.game, window, 0)
    s.clock.advance(0.3)
    s.turns(3)
    assert s.keeper.walk is not None and s.game.held == {"d"}


def test_a_key_pressed_in_a_menu_that_has_just_opened_does_not_end_the_follow(s: Setup) -> None:
    follow(s)                   # the windows were looked at a moment ago
    s.game.menu = 1
    s.game.tap("s")
    s.turns(1)
    assert s.keeper.walk is not None and not s.game.held


def test_no_new_key_goes_down_into_a_menu_that_has_just_opened(s: Setup) -> None:
    s.keeper.wanted = {"move_keys": KEYS, "diagonal": False}
    s.game.press()
    s.turns(1)                  # walking east, the windows just looked at
    assert s.game.held == {"d"}
    s.game.menu = 1
    s.game.bob = [s.game.me[0], 26.0]       # the way turns south
    s.game.sent.clear()
    s.turns(1)
    assert "keydown s" not in s.game.sent and not s.game.held and s.keeper.walk is not None


def test_small_set_backs_far_apart_are_no_key_of_the_player(s: Setup) -> None:
    follow(s)
    s.turns(60)
    for _ in range(5):
        s.game.me[0] -= 0.4     # put back a little, now and then
        s.turns(1)
        s.clock.advance(1.0)
        s.turns(10)
    assert s.keeper.walk is not None and s.host.said == ["following Bob"]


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


def test_blocks_far_apart_do_not_end_a_follow_that_never_catches_up(s: Setup) -> None:
    follow(s)
    for x in (46.0, 24.0) * 3:      # Bob keeps ahead: we never get beside him
        s.game.bob = [x, 20.0]
        s.game.frozen = True
        s.turns(40)                 # blocked once
        s.game.frozen = False
        while s.gap() > 4 and s.keeper.walk is not None:
            s.turns(1)
    assert s.keeper.walk is not None and s.host.said == ["following Bob"]


def test_stop_ends_the_walk(s: Setup) -> None:
    follow(s)
    s.keeper.cancel()
    s.turns(2)
    assert s.keeper.walk is None and not s.game.held and s.host.said[-1] == "no longer following Bob"


def test_a_stop_with_no_walk_does_not_end_the_next_one(s: Setup) -> None:
    s.keeper.cancel()           # Stop for a run that has ended, or with nothing walking
    s.game.press()
    s.turns(3)
    assert s.keeper.walk is not None and s.game.held == {"d"}


def test_a_stop_as_the_walk_ends_by_itself_does_not_end_the_next_one(
        s: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    def arrived_as_stop_comes(moves: int) -> str:
        s.keeper.cancel()
        return "arrived"

    s.game.press()
    s.turns(1)
    monkeypatch.setattr(s.keeper.walk, "step", arrived_as_stop_comes)
    s.turns(1)
    assert s.keeper.walk is None
    s.game.press()
    s.turns(3)
    assert s.keeper.walk is not None


def test_the_box_unticked_as_a_press_arrives_does_not_kill_the_keeper(
        s: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    answers = s.game.json

    def unticked_meanwhile(line: str) -> Any:
        got = answers(line)
        if line.startswith("pfollow wait"):
            s.keeper.wanted = {}        # the window's thread, during the wait
        return got

    monkeypatch.setattr(s.game, "json", unticked_meanwhile)
    s.game.press()
    s.turns(2)
    assert not s.game.back and not s.game.held and s.keeper.walk is None


@pytest.mark.parametrize("change", ["map", "dead"])
def test_a_new_map_or_a_death_behind_a_menu_ends_it(s: Setup, change: str) -> None:
    follow(s)
    s.game.menu = 1             # the respawn menu, say
    s.clock.advance(0.3)
    s.turns(2)
    if change == "map":
        s.game.mid = 1041
    else:
        s.game.hp = 0
    s.turns(1)
    assert s.keeper.walk is None and s.host.said[-1] == "no longer following Bob"


def hold(monkeypatch: pytest.MonkeyPatch, down: bool) -> None:
    """The player's Shift, Ctrl or Alt goes down, or up."""
    monkeypatch.setattr(pfollow, "modifier_held", returning(down))


def test_while_a_modifier_is_held_the_keys_are_let_go_and_the_walk_waits(
        s: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    follow(s)
    assert s.game.held == {"d"} and s.game.guard
    hold(monkeypatch, True)
    s.game.sent.clear()
    stood = list(s.game.me)
    assert s.gap() > pfollow.Walk.NEAR + 3      # a long way still to go
    s.turns(60)                 # far longer than a stuck walk is given
    assert not s.game.held and not s.game.guard and s.keeper.walk is not None
    assert s.game.me == stood                   # it waits where it was, the whole time
    assert not any(line.startswith("keydown") for line in s.game.sent)
    hold(monkeypatch, False)
    s.turns(60)
    assert s.gap() <= pfollow.Walk.NEAR and s.host.said == ["following Bob"]


def test_a_quick_ctrl_tap_only_pauses_the_walk(s: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    s.game.press()
    s.turns(3)
    hold(monkeypatch, True)     # NVDA told to be quiet
    s.turns(1)
    assert not s.game.held
    hold(monkeypatch, False)
    s.turns(1)
    assert s.game.held == {"d"} and s.game.guard and s.host.said == []


@pytest.mark.parametrize("looked", [True, False])       # the key seen while still held, or only after
def test_a_movement_key_pressed_with_a_modifier_is_no_stop(
        s: Setup, monkeypatch: pytest.MonkeyPatch, looked: bool) -> None:
    follow(s)
    hold(monkeypatch, True)
    s.turns(1)
    s.game.tap("w")             # Ctrl and an arrow: the player's shortcut, or NVDA's reading
    if looked:
        s.turns(1)
    hold(monkeypatch, False)
    s.turns(3)
    assert s.keeper.walk is not None and s.game.held == {"d"} and s.host.said == ["following Bob"]
    s.game.tap("w")             # a movement key on its own still ends it
    s.turns(1)
    assert s.keeper.walk is None and s.host.said == ["following Bob", "no longer following Bob"]


def test_a_follow_key_pressed_with_a_modifier_down_walks_once_it_is_up(
        s: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    hold(monkeypatch, True)
    s.game.press()
    s.turns(10)
    assert s.keeper.walk is not None and not s.game.held and not s.game.guard
    hold(monkeypatch, False)
    s.turns(60)
    assert s.gap() <= pfollow.Walk.NEAR and s.keeper.walk is None


@pytest.mark.parametrize("end", ["map", "dead", "stop", "unticked"])
def test_what_ends_a_walk_ends_it_with_a_modifier_down_too(
        s: Setup, monkeypatch: pytest.MonkeyPatch, end: str) -> None:
    follow(s)
    hold(monkeypatch, True)
    s.turns(2)
    if end == "map":
        s.game.mid = 1041
    elif end == "dead":
        s.game.hp = 0
    elif end == "stop":
        s.keeper.cancel()
    else:
        s.keeper.wanted = {}
    s.turns(2)
    assert s.keeper.walk is None and not s.game.held and not s.game.guard


def test_a_shortcut_typed_between_two_steps_has_its_modifier_at_once(
        s: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    follow(s)
    assert s.game.held == {"d"} and s.game.guard
    down_at = s.clock.now + pfollow.WATCH / 2           # just after a step has looked
    monkeypatch.setattr(pfollow, "modifier_held", lambda: s.clock.now >= down_at)
    let_go: list[float] = []
    send = s.game.send

    def noted(line: str) -> str:
        if line == "guardmods off":
            let_go.append(s.clock.now)
        return send(line)

    monkeypatch.setattr(s.game, "send", noted)
    s.turns(1)
    assert not s.game.held and not s.game.guard
    assert let_go[0] - down_at <= pfollow.WATCH         # not a whole step later
    s.game.tap("w")                                     # ... and up again, with an arrow of the shortcut
    hold(monkeypatch, False)
    s.turns(2)
    assert s.keeper.walk is not None and s.game.held == {"d"} and s.host.said == ["following Bob"]


def test_a_modifier_pressed_while_the_way_is_planned_keeps_our_key_back(
        s: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    answers = s.game.json

    def ctrl_after_the_first_look(line: str) -> Any:
        if line == "dialog":                            # asked after the step's own look at the keyboard
            hold(monkeypatch, True)
        return answers(line)

    monkeypatch.setattr(s.game, "json", ctrl_after_the_first_look)
    s.game.press()
    s.turns(1)
    assert s.keeper.walk is not None and not s.game.held and not s.game.guard
    assert not any(line.startswith(("keydown", "guardmods on")) for line in s.game.sent)
    hold(monkeypatch, False)
    monkeypatch.setattr(s.game, "json", answers)
    s.turns(60)
    assert s.gap() <= pfollow.Walk.NEAR


def test_a_halt_during_the_wait_ends_it_at_once(s: Setup) -> None:
    follow(s)
    before = s.clock.now
    s.keeper.halt.set()
    assert s.keeper.walk is not None
    s.keeper.walk.rest(s.keeper.halt)
    assert s.clock.now == before


def test_the_modifiers_are_read_from_windows_own_keyboard(monkeypatch: pytest.MonkeyPatch) -> None:
    down: set[int] = set()
    asked: list[int] = []

    def state(vk: int) -> int:
        asked.append(vk)
        return -32768 if vk in down else 1      # (the low bit says "was pressed", not "is down")

    monkeypatch.setattr(pfollow, "ctypes", SimpleNamespace(windll=SimpleNamespace(
        user32=SimpleNamespace(GetAsyncKeyState=state))))
    monkeypatch.setattr(pfollow, "sys", SimpleNamespace(platform="win32"))
    assert not MODIFIER_HELD() and asked == [0x10, 0x11, 0x12]
    for vk in (0x10, 0x11, 0x12):
        down.clear()
        down.add(vk)
        assert MODIFIER_HELD()
    monkeypatch.setattr(pfollow, "sys", SimpleNamespace(platform="linux"))
    assert not MODIFIER_HELD()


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
    assert made.host.said == [RESTART]      # the box is ticked: the player is told why P is the game's

    def gone(pid: int) -> Game:
        raise AgentError("no_game")

    monkeypatch.setattr(pfollow, "AgentLink", gone)
    Setup().keeper.run()                    # no traceback: the game closed


def test_an_older_agent_is_only_spoken_of_once_the_box_is_ticked(monkeypatch: pytest.MonkeyPatch) -> None:
    made = Setup()
    made.keeper.wanted = {}
    old = Game()
    monkeypatch.setattr(old, "send", returning("mwagent %d" % (pfollow.AGENT - 1)))
    monkeypatch.setattr(pfollow, "AgentLink", returning(old))
    waits: list[float | None] = []

    def ticked_while_waiting(event: Any, timeout: float | None = None) -> bool:
        assert made.host.said == []         # nothing to say while nobody wants the key walked
        waits.append(timeout)
        if len(waits) == 3:
            made.keeper.wanted = {"move_keys": KEYS}
        return False

    monkeypatch.setattr(made.clock, "wait", ticked_while_waiting)
    made.keeper.run()
    assert waits == [pfollow.IDLE] * 3 and made.host.said == [RESTART] and old.closed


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


def test_a_profile_held_for_a_moment_keeps_the_follow_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Another program holds the character's file: the defaults (box unticked) are not the player's choice."""
    window = cast(Any, SimpleNamespace(character=returning("Hero")))
    keys_for = talk.TalkMixin.follow_keys_for
    p = settings.load_profile("Hero")
    p["follow_arrows"] = True
    settings.save_profile("Hero", p)
    mine = keys_for(window, 1)
    assert mine

    def held(character: str) -> dict[str, Any]:
        raise OSError("held by another program")
    monkeypatch.setattr(settings, "load_profile_strict", held)
    os.utime(settings.profile_path("Hero"), ns=(1, 1))       # saved again, and not readable just now
    assert keys_for(window, 1) == mine
    assert keys_for(window, 2) == {}                          # never read for that game: the key stays the game's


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
