# pyright: reportPrivateUsage=false
# White-box tests: they check the bot's internal helpers (leading-underscore names) directly.
"""Skills of the second page pressed as their own slots (11-20), with no page turn (agent 92 `slot`).
An older agent, or skills by keys, turns the page as before; a Shift cast on ourselves goes by the
keyboard, so its page is turned whatever the agent."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from conftest import Bot as PickerBot, Clock, Game, as_bot, as_parts
from test_fighting import ME, WaitEvent, slot_bot
from test_runner import make

from unclefarmer import gamekeys
from unclefarmer.engine import bossrange, combat
from unclefarmer.engine.botparts.fighting import FightingMixin
from unclefarmer.engine.botparts.keys import KeysMixin

KEYS = gamekeys.ATTACK_DEFAULTS          # attack keys 1-10 as the game ships: slot 14 is key 4 on page 2


@pytest.fixture(autouse=True)
def shipped_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gamekeys, "attack_key_list", lambda: list(KEYS))
    monkeypatch.setattr(gamekeys, "page_turn_key", lambda: gamekeys.PAGE_TURN_DEFAULT)


class Paged(Game):
    """conftest's Game with the skills on named slots, a page key that turns the page, and its own
    answer to each slot command."""

    def __init__(self, clock: Clock, slots: dict[int, str], version: int = 92, answer: str = "pressed",
                 turns: bool = True) -> None:
        super().__init__(clock, list(slots.values()), version=version)
        self.slots, self.answer, self.turns = slots, answer, turns
        self.up = 0
        self.sent: list[str] = []

    def send(self, line: str) -> str:
        if line == "version":
            return super().send(line)
        self.sent.append(line)
        if line == "key %s 60" % gamekeys.PAGE_TURN_DEFAULT:
            if not self.turns:
                return "error: unknown key"
            self.up = 1 - self.up
        return self.answer if line.startswith("slot ") else "tapped"

    def json(self, line: str) -> Any:
        if line == "mem skills":
            return {"combat": [{"id": i + 1, "name": n} for i, n in enumerate(self.skills)],
                    "attack_keys": {str(slot): i + 1 for i, slot in enumerate(self.slots)}, "talents": []}
        return super().json(line)

    def keys_sent(self) -> list[str]:
        return [x for x in self.sent if x.startswith(("key ", "slot "))]


class Presser(PickerBot):
    """The pretend bot pressing with the real key methods."""

    agent_slots = agent_page_slots = True
    last_attack: tuple[str, float] | None = None
    _link = KeysMixin._link
    attack_slot = KeysMixin.attack_slot
    switch_wait = KeysMixin.switch_wait
    note_page_turn = KeysMixin.note_page_turn
    slot_command = KeysMixin.slot_command
    press_slot = KeysMixin.press_slot
    tap_key = KeysMixin.tap_key
    key = KeysMixin.key

    def __init__(self, game: Paged, profile: dict[str, Any] | None = None) -> None:
        super().__init__(game, profile)
        self.page_game = game
        self.slept: list[float] = []
        self.skillbook: combat.SkillBook | None = None

    def ui(self) -> dict[str, Any]:
        return {"attack_page": self.page_game.up}

    def check(self) -> None:
        pass

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        if self.clock is not None:
            self.clock.advance(seconds)


def book(clock: Clock, slots: dict[int, str], profile: dict[str, Any] | None = None, *, page_slots: bool = True,
         by_slot: bool = True, **kw: Any) -> tuple[Paged, Presser, combat.SkillBook]:
    game = Paged(clock, slots, **kw)
    bot = Presser(game, profile)
    bot.agent_page_slots, bot.agent_slots = page_slots, by_slot
    sb = combat.SkillBook(as_parts(bot))
    bot.skillbook = sb
    return game, bot, sb


def entry(sb: combat.SkillBook, name: str) -> dict[str, Any]:
    return next(dict(x, page=pg) for pg, row in sb.slots.items() for x in row if x["name"] == name)


# ---------------------------------------------------------------- the slot command
def test_a_second_page_key_is_its_slot_11_to_20() -> None:
    b = slot_bot()
    b._attack_keys = list(KEYS)
    assert b.slot_command("page2+j") == "slot 14"
    assert b.slot_command("alt+page2+j") == "slot 14 sustain"
    assert b.slot_command("lctrl+page2+/") == "slot 20 lock"
    assert b.slot_command("page2+r") is None                  # not an attack key
    assert b.slot_command("shift+j") is None
    b.agent_slots = False
    assert b.slot_command("page2+j") is None                  # by keys: the page is turned instead


def test_a_second_page_slot_is_another_slot_to_the_switch_wait(clock: Clock) -> None:
    """The game drops a press within 80-90 ms of one on another slot: slot 4 and slot 14 are two."""
    b = slot_bot()
    b._attack_keys = list(KEYS)
    assert b.attack_slot("page2+j") != b.attack_slot("j")
    assert b.attack_slot("alt+page2+j") == b.attack_slot("page2+j")
    clock.now = 10.0
    b.press_slot("j")
    b.press_slot("page2+j")
    assert b.slept == [pytest.approx(0.15)]


# ---------------------------------------------------------------- the skill book
def test_a_second_page_skill_is_pressed_by_its_slot_with_no_page_turn(clock: Clock) -> None:
    game, bot, sb = book(clock, {14: "Fireball"})
    assert entry(sb, "Fireball")["key"] == "page2+j"
    me = {"id": ME, "x": 50, "y": 50, "hp": 1000, "maxhp": 1000}
    mob = {"id": -5, "x": 54, "y": 50, "hp": 5000, "maxhp": 5000, "name": "Wolf", "kind": "monster", "side": 1}
    press = sb.pick({"self": me, "entities": [me, mob]}, mob)
    assert isinstance(press, tuple) and press[1] == "Fireball"
    bot.key(press[0])
    assert game.keys_sent() == ["slot 14"] and game.up == 0
    assert "the skill page turns" not in " ".join(bot.lines)


def test_an_older_agent_turns_the_page_as_before(clock: Clock) -> None:
    game, bot, sb = book(clock, {14: "Fireball"}, page_slots=False, version=91)
    assert entry(sb, "Fireball")["key"] == "j"
    press = sb.press_support(entry(sb, "Fireball"), clock.now)
    assert press is not None and game.up == 1
    bot.key(press[0])
    assert game.keys_sent() == ["key capslock 60", "slot 4"]       # the agent adds 10 with page 2 up


def test_skills_by_keys_turn_the_page_as_before(clock: Clock) -> None:
    game, bot, sb = book(clock, {14: "Fireball"}, by_slot=False)
    assert entry(sb, "Fireball")["key"] == "j"
    press = sb.press_support(entry(sb, "Fireball"), clock.now)
    assert press is not None
    bot.key(press[0])
    assert game.keys_sent() == ["key capslock 60", "key j 60"]


def test_a_page_one_skill_with_page_two_up_still_turns_back(clock: Clock) -> None:
    game, _bot, sb = book(clock, {4: "Fireball", 14: "Sear"})
    game.up = 1
    press = sb.press_support(entry(sb, "Fireball"), clock.now)
    assert press == ("j", "Fireball") and game.up == 0


def test_a_page_that_cant_be_turned_still_has_its_second_page_skills(clock: Clock) -> None:
    game, _bot, sb = book(clock, {14: "Fireball"}, turns=False)
    sb.can_flip = False
    assert [s["name"] for s in sb._usable(0, False, clock.now)[0]] == ["Fireball"]
    assert sb.press_support(entry(sb, "Fireball"), clock.now) == ("page2+j", "Fireball")
    assert game.keys_sent() == []


def test_the_follow_key_of_a_second_page_base_attack(clock: Clock) -> None:
    _game, bot, sb = book(clock, {4: "Sear", 14: "Fireball"})
    assert sb.follow_key() == "page2+j"
    bot.agent_page_slots = False
    assert sb.follow_key() is None                              # only a page that is up then


def test_a_dispel_on_the_second_page_turns_it_for_its_shift_key(clock: Clock) -> None:
    """Shift + key casts on ourselves by the keyboard, which casts what the page up holds."""
    game, bot, sb = book(clock, {14: "Holy Light"})
    me = {"id": ME, "x": 50, "y": 50, "hp": 1000, "maxhp": 1000, "vitals": {"debuffs": 1, "age_ms": 0}}
    press = sb.dispel_now(me, clock.now)
    assert press == ("shift+j", "Holy Light") and game.up == 1
    assert press is not None
    bot.key(press[0])
    assert game.keys_sent() == ["key capslock 60", "key shift+j 60"]


# ---------------------------------------------------------------- a slot press that didn't go
def test_a_refused_second_page_slot_is_pressed_by_its_key_with_the_page_turned(clock: Clock) -> None:
    game, bot, _sb = book(clock, {14: "Fireball"}, answer="error: nowin: no game.Win frame")
    bot.key("page2+j")
    assert game.keys_sent() == ["slot 14", "key capslock 60", "key j 60"] and game.up == 1
    assert 0.15 in [pytest.approx(s) for s in bot.slept]          # the switch gap after the turn


def test_a_second_page_key_by_the_keyboard_waits_for_the_page_turn_alone(clock: Clock) -> None:
    """Slots lost mid-run, the skill book still marked: with page 2 up the plain key is slot 14, the one
    the mark names. Counted as another key, each press waited the switch gap twice."""
    game, bot, _sb = book(clock, {14: "Fireball"})
    bot.agent_slots = False
    bot.key("page2+j")                   # turns the page: the one press that waits
    bot.slept.clear()
    for _i in range(3):
        bot.key("page2+j")
    assert bot.slept == [] and game.keys_sent()[-3:] == ["key j 60"] * 3


def test_a_second_page_burst_by_the_keyboard_keeps_a_keys_pace(clock: Clock) -> None:
    b = slot_bot(send="tapped")
    b.agent_slots = False
    b._attack_keys = list(KEYS)
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        clock.advance(seconds)
    b.__dict__["sleep"] = sleep
    b.skillbook = SimpleNamespace(page=lambda: 1, read_casts=lambda me: None,     # type: ignore[assignment]
                                  pending={}, press_confirmed=False)
    b.stop_event = WaitEvent(clock)  # type: ignore[arg-type]
    assert b.burst("page2+j", ME, longest=1.0) is False
    assert slept == [] and b.link.sent == ["key j 30"] * len(b.link.sent)
    assert len(b.link.sent) >= 1.0 / combat.BURST_GAP - 1


def test_nothing_is_pressed_when_the_second_page_wont_turn(clock: Clock) -> None:
    """The plain key would cast whatever page 1 holds on it."""
    game, bot, _sb = book(clock, {14: "Fireball"}, answer="error: busy", turns=False)
    bot.key("page2+j")
    assert game.keys_sent() == ["slot 14", "key capslock 60"]


def test_a_refused_second_page_slot_in_a_burst_goes_by_key(clock: Clock) -> None:
    b = slot_bot(send=lambda line: "error: busy" if line.startswith("slot") else "tapped")
    b._attack_keys = list(KEYS)
    up = [0]

    class Turns:
        pending: dict[str, float] = {}

        def page(self) -> int:
            return up[0]

        def flip_to(self, want: int) -> bool:
            up[0] = want
            return True

        def read_casts(self, me: int) -> None:
            self.press_confirmed = True
        press_confirmed = False
    b.skillbook = Turns()  # type: ignore[assignment]
    b.stop_event = WaitEvent(clock)  # type: ignore[arg-type]
    assert b.burst("page2+j", ME, longest=1.2) is True
    assert b.link.sent[:2] == ["slot 14", "key j 30"] and up == [1]


# ---------------------------------------------------------------- standing still
def test_a_standing_press_finds_a_second_page_skill_with_page_one_up() -> None:
    """Near a danger zone or a boss the press is its stationary key, though its page isn't up."""
    sb = SimpleNamespace(page=lambda: 0, slots={
        0: [{"name": "Bash", "key": "y", "still": "alt+y"}],
        1: [{"name": "Leap Slash", "key": "page2+y", "still": "alt+page2+y"}]})
    press = ("page2+y", "Leap Slash")
    assert FightingMixin._standing_press(sb, press, True) == ("alt+page2+y", "Leap Slash")  # type: ignore[arg-type]
    walking = SimpleNamespace(keys_walk=lambda: True)
    assert bossrange._still(as_bot(walking), sb, press) == "alt+page2+y"  # type: ignore[arg-type]


# ---------------------------------------------------------------- the run
@pytest.mark.parametrize("agent,second_page", [(91, False), (92, True)])
def test_the_run_takes_second_page_slots_from_agent_92(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                       agent: int, second_page: bool) -> None:
    run, _links, _lines, done = make(monkeypatch, tmp_path, agent=agent, walk=True)
    run.run()
    assert done == ["arrived"] and run.bot is not None
    assert run.bot.agent_slots is True and run.bot.agent_page_slots is second_page
