# pyright: reportPrivateUsage=false
"""`key page2+j` in a script: the skill on that key of the second page, the page that was up left as
it was - its slot 11-20 where the agent takes them (agent 92), else the page turned and turned back.
Nothing is pressed when the page won't turn or the key is no skill key."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import Clock, as_bot

from test_page_two_slots import KEYS, Paged, Presser
from unclefarmer import gamekeys
from unclefarmer.engine import script
from unclefarmer.engine.bot import Stopped
from unclefarmer.engine.botparts.keys import KeysMixin


@pytest.fixture(autouse=True)
def shipped_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gamekeys, "attack_key_list", lambda: list(KEYS))
    monkeypatch.setattr(gamekeys, "page_turn_key", lambda: gamekeys.PAGE_TURN_DEFAULT)


class Keys(Presser):
    page_two_key = KeysMixin.page_two_key
    _turn_page_back = KeysMixin._turn_page_back


def setup(clock: Clock, *, page_slots: bool = True, by_slot: bool = True, up: int = 0,
          **kw: Any) -> tuple[Paged, Keys]:
    game = Paged(clock, {4: "Sear", 14: "Fireball"}, **kw)
    game.up = up
    bot = Keys(game)
    bot.agent_page_slots, bot.agent_slots = page_slots, by_slot
    return game, bot


def runner_less(bot: Keys, line: str) -> None:
    """The key line's own method, without the rest of a run (the pretend bot has no run to speak of)."""
    r = script.Runner(as_bot(bot), line)
    node = r.main[0]
    r._do_key(node, as_bot(bot), node.opts)


@pytest.mark.parametrize("line, sent", [("key page2+j", "slot 14"), ("key PAGE2+J", "slot 14"),
                                        ("key alt+page2+j", "slot 14 sustain"), ("key page2+alt+j", "slot 14 sustain"),
                                        ("key lctrl+page2+j", "slot 14 lock")])
def test_agent_92_presses_the_slot_with_no_page_turn(clock: Clock, line: str, sent: str) -> None:
    game, bot = setup(clock)
    runner_less(bot, line)
    assert game.keys_sent() == [sent] and game.up == 0


@pytest.mark.parametrize("kw", [{"page_slots": False, "version": 91},      # an older agent: no slot 11-20 asked
                                {"by_slot": False}])                        # the profile presses skills by keys
def test_else_the_page_is_turned_and_turned_back(clock: Clock, kw: dict[str, Any]) -> None:
    game, bot = setup(clock, **kw)
    runner_less(bot, "key page2+j 120")
    assert game.keys_sent() == ["key capslock 60", "key j 120", "key capslock 60"] and game.up == 0
    assert bot.agent_slots is kw.get("by_slot", True)          # an older agent is never asked a slot it refuses


def test_shift_goes_by_the_keyboard_and_turns_back(clock: Clock) -> None:
    game, bot = setup(clock)
    runner_less(bot, "key page2+shift+j")
    assert game.keys_sent() == ["key capslock 60", "key shift+j 60", "key capslock 60"] and game.up == 0


def test_with_page_two_already_up_nothing_turns(clock: Clock) -> None:
    game, bot = setup(clock, by_slot=False, up=1)
    runner_less(bot, "key page2+j")
    assert game.keys_sent() == ["key j 60"] and game.up == 1


def test_a_refused_slot_goes_by_the_keys(clock: Clock) -> None:
    game, bot = setup(clock, answer="error: nope")
    runner_less(bot, "key page2+j")
    assert game.keys_sent() == ["slot 14", "key capslock 60", "key j 60", "key capslock 60"] and game.up == 0


def test_a_page_that_wont_turn_presses_nothing_and_stops(clock: Clock) -> None:
    game, bot = setup(clock, by_slot=False, turns=False)
    with pytest.raises(Stopped, match="won't turn"):
        runner_less(bot, "key page2+j")
    assert "key j 60" not in game.sent


def test_a_key_that_is_no_skill_key_stops_before_anything(clock: Clock) -> None:
    game, bot = setup(clock)
    with pytest.raises(Stopped, match="is no skill key"):
        runner_less(bot, "key page2+w")
    assert game.sent == []


def test_the_page_turns_back_when_the_key_fails(clock: Clock) -> None:
    game, bot = setup(clock, by_slot=False)
    real = game.send

    def send(line: str) -> str:
        real(line)
        return "error: no" if line.startswith("key j") else "tapped"
    game.send = send                                         # type: ignore[method-assign]
    with pytest.raises(Stopped):
        runner_less(bot, "key page2+j")
    assert game.up == 0


def test_stop_during_the_turn_to_page_two_turns_it_back(clock: Clock) -> None:
    game, bot = setup(clock, by_slot=False)
    real = bot.sleep

    def sleep(seconds: float) -> None:
        if game.up == 1:                                    # the pause right after Caps Lock
            raise Stopped("stopped", final=True)
        real(seconds)
    bot.sleep = sleep                                       # type: ignore[method-assign]
    with pytest.raises(Stopped, match="stopped"):
        runner_less(bot, "key page2+j")
    assert game.keys_sent() == ["key capslock 60", "key capslock 60"] and game.up == 0


def test_stop_while_waiting_to_press_turns_the_page_back(clock: Clock) -> None:
    game, bot = setup(clock, by_slot=False)

    def switch_wait(k: str) -> None:
        raise Stopped("stopped", final=True)
    bot.switch_wait = switch_wait                           # type: ignore[method-assign]
    with pytest.raises(Stopped):
        runner_less(bot, "key page2+j")
    assert game.up == 0 and "key j 60" not in game.sent


def test_a_page_that_wont_turn_back_is_said(clock: Clock) -> None:
    game, bot = setup(clock, by_slot=False)
    real = game.send

    def send(line: str) -> str:
        if line == "key capslock 60" and game.up == 1:
            game.sent.append(line)
            return "error: no"
        return real(line)
    game.send = send                                        # type: ignore[method-assign]
    runner_less(bot, "key page2+j")
    assert game.up == 1 and any("page 2 may still be up" in line for line in bot.lines)


def test_nothing_is_said_when_the_page_never_turned(clock: Clock) -> None:
    game, bot = setup(clock, by_slot=False, turns=False)
    with pytest.raises(Stopped):
        runner_less(bot, "key page2+j")
    assert not any("may still be up" in line for line in bot.lines)


@pytest.mark.parametrize("line", ["key page2", "key page2+", "key page2+page2+j", "key j+page2", "key page2+alt",
                                  "key page2+ctrl+j", "key page2+rctrl+j", "key page2+banana", "hold page2+j 2"])
def test_a_wrong_second_page_key_is_said_when_the_script_is_read(line: str) -> None:
    assert script.check(line) is not None


def test_a_plain_key_is_as_before() -> None:
    nodes = script.parse("key j\nkey lctrl+alt+down 200\nkey shift+page2+j")[0]
    assert [(n.opts["key"], n.opts["ms"]) for n in nodes] == [("j", 60), ("lctrl+alt+down", 200), ("shift+page2+j", 60)]
