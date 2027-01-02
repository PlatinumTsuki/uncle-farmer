"""`card_bonus`, `card_paused` and `card_seconds` in a script, and `read_item`, which reads a worn
piece's description without wearing or taking off anything."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import Clock, as_bot

from test_script import FakeBot, FakeLink
from unclefarmer.engine import readouts, script, xpcard
from unclefarmer.engine.bot import Stopped


def sheet(bonus: int = 30, paused: bool = False, seconds: int = 600, age: int = 0) -> dict[str, Any]:
    return {"level": 69, "exp_bonus": bonus, "exp_paused": paused, "exp_seconds": seconds, "age": age}


class Game(FakeLink):
    """`mem equipment`, `gearinfo` and `said` as the agent answers them."""

    def __init__(self) -> None:
        super().__init__()
        self.pieces: Any = []
        self.answers: dict[int, str] = {}       # what the game says of a piece asked about
        self.said: list[tuple[int, str]] = []
        self.sent: list[str] = []
        self.t = 100

    def wear(self, uid: int, name: str, equipped: int = 1, said: str | None = None) -> None:
        self.pieces.append({"uid": uid, "name": name, "equipped": equipped})
        self.answers[uid] = "%s; durability 3.0 of 5.0; level %d" % (name, uid) if said is None else said

    def json(self, line: str) -> Any:
        word, _sp, after = line.partition(" ")
        if line == "mem equipment":
            return self.pieces
        if word == "said":
            return {"now": self.t, "said": [{"t": t, "text": x} for t, x in self.said if t > int(after)]}
        return super().json(line)

    def send(self, line: str) -> str:
        self.sent.append(line)
        answer = self.answers.get(int(line.split()[1]), "")
        if answer:
            self.t += 1
            self.said.append((self.t, answer))
        return "asked %s" % line.split()[1]


class Bot(FakeBot):
    def __init__(self, mine: dict[str, Any] | None = None, answers: list[Any] | None = None) -> None:
        super().__init__()
        self.clock = Clock()
        self.a = Game()
        self.mev = dict(self.mev)
        if mine is not None:
            self.mev["sheet"] = mine
        self.answers = list(answers or [])
        self.asked = 0
        self.map = 5121
        self.agent_version = 92
        self.in_instance = False

    def map_id(self) -> int:
        return self.map

    def ask_sheet(self, force: bool = False) -> Any:
        self.asked += 1
        got: Any = self.answers.pop(0) if self.answers else False
        if got:
            self.mev["sheet"] = got
        return got

    def sleep(self, seconds: float) -> None:
        self.clock.advance(seconds)


def run(b: Bot, text: str) -> script.Runner:
    r = script.Runner(as_bot(b), text)
    r.run()
    return r


CARD = "set a = card_bonus\nset b = card_paused\nset c = card_seconds"


def card(b: Bot) -> tuple[Any, Any, Any]:
    r = run(b, CARD)
    return r.vars["a"], r.vars["b"], r.vars["c"]


# ---------------------------------------------------------------- the experience card
def told(*answers: Any) -> Bot:
    """A bot whose game answers each asking for the sheet with the next of these."""
    return Bot(answers=list(answers))


def test_a_running_card_and_a_paused_one() -> None:
    b = told(sheet(30, False, 600))
    assert card(b) == (30, False, 600) and b.asked == 1          # once for the three
    assert card(told(sheet(100, True, 600))) == (100, True, 600)


def test_no_card() -> None:
    assert card(told(sheet(0, False, -1))) == (0, False, 0)


@pytest.mark.parametrize("have", [None, {"level": 3, "age": 0}])
def test_a_sheet_that_says_nothing_of_the_card_is_unknown(have: dict[str, Any] | None) -> None:
    b = told(have)
    assert card(b) == (-1, False, -1) and b.asked == 1      # once for the three


@pytest.mark.parametrize("age", [11, 40, 121, 500])
def test_an_older_sheet_is_never_the_card_and_is_asked_for_again(age: int) -> None:
    b = Bot(sheet(0, False, -1, age=age), [sheet(50, False, 1000)])
    r = run(b, 'if card_bonus == 50 and card_seconds == 1000 and not card_paused\n  set ok = 1\nend')
    assert r.vars["ok"] == 1 and b.asked == 1
    b = Bot(sheet(30, False, 600, age=age))             # the game doesn't answer: unknown, not the old one
    assert card(b) == (-1, False, -1) and b.asked == 1


def again(r: script.Runner) -> tuple[Any, Any, Any]:
    """The same run reading the three once more."""
    r.main = script.parse(CARD)[0]
    r.run()
    return r.vars["a"], r.vars["b"], r.vars["c"]


def test_the_old_sheet_given_back_when_the_game_doesnt_answer_is_not_the_card() -> None:
    b = told(sheet(0, False, -1, age=2))
    waited = b.ask_sheet

    def slow(force: bool = False) -> Any:
        b.clock.advance(2)                                  # ask_sheet's wait for an answer
        return waited(force)
    b.ask_sheet = slow                                      # type: ignore[method-assign]
    assert card(b) == (-1, False, -1)


def test_the_sheet_is_asked_for_at_most_every_ten_seconds() -> None:
    b = told(sheet(30, False, 600), sheet(30, False, 580))
    r = run(b, CARD)
    assert (r.vars["c"], b.asked) == (600, 1)
    b.clock.advance(9)
    b.mev["sheet"] = sheet(30, False, 600, age=9)       # the same reading, grown older
    assert again(r) == (30, False, 591) and b.asked == 1
    b.clock.advance(1)
    assert again(r) == (30, False, 580) and b.asked == 2


def test_another_map_asks_again() -> None:
    """Just out of a dungeon: the sheet read inside it showed no card while one ran."""
    b = told(sheet(0, False, -1))
    b.in_instance = True
    r = run(b, CARD)
    assert again(r) == (-1, False, -1)
    b.in_instance, b.map = False, 5122
    assert again(r) == (-1, False, -1) and b.asked == 2         # no answer: still unknown
    b.answers.append(sheet(30, False, 900))
    b.clock.advance(10)
    assert again(r) == (30, False, 900)


def test_no_card_inside_a_dungeon_is_not_believed() -> None:
    b = told(sheet(0, False, -1))
    b.in_instance = True
    assert card(b) == (-1, False, -1)
    b = told(sheet(30, False, 100))
    b.in_instance = True
    assert card(b) == (30, False, 100)                      # a card it shows is


def test_no_card_after_one_the_bot_used_and_never_saw() -> None:
    b = told(sheet(0, False, -1))
    xpcard.state(as_bot(b)).blind_until = b.clock.time() + 100
    assert card(b) == (-1, False, -1)


USE_ONE = "repeat 4\n  if card_bonus == 0\n    use 2x experience acceleration card\n    wait 20\n  end\nend"


class Spender(Bot):
    def __init__(self, *answers: Any) -> None:
        super().__init__(answers=list(answers))
        self.used: list[str] = []

    def use_item(self, name: str) -> bool:
        self.used.append(name)
        return True


def test_a_card_used_is_not_used_again_while_the_sheet_shows_none() -> None:
    b = Spender(*[sheet(0, False, -1)] * 6)
    run(b, USE_ONE)
    assert b.used == ["2x experience acceleration card"]


def test_after_a_use_the_card_is_read_anew_and_once_seen_it_may_run_out() -> None:
    b = Spender(sheet(0, False, -1), sheet(100, False, 1800), sheet(0, False, -1))
    r = run(b, "set a = card_bonus\nuse 2x experience acceleration card\nset b = card_bonus\n"
               "wait 20\nset c = card_bonus")
    assert (r.vars["a"], r.vars["b"], r.vars["c"]) == (0, 100, 0)       # the sheet saw it: none is none


def test_the_blind_for_a_used_card_ends_with_the_cards_half_hour() -> None:
    b = Spender(*[sheet(0, False, -1)] * 3)
    r = run(b, "use 2x experience\nset a = card_bonus\nwait 1801\nset b = card_bonus")
    assert (r.vars["a"], r.vars["b"]) == (-1, 0)


@pytest.mark.parametrize("line", ["use red potion", "key 5"])
def test_another_use_or_a_key_asks_again_and_blocks_nothing(line: str) -> None:
    b = Spender(sheet(0, False, -1), sheet(0, False, -1))
    b.key = lambda k, ms=60: None                           # type: ignore[attr-defined]
    r = run(b, "set a = card_bonus\n%s\nset b = card_bonus" % line)
    assert (r.vars["a"], r.vars["b"], b.asked) == (0, 0, 2)


def test_a_use_that_failed_blocks_nothing() -> None:
    b = Spender(sheet(0, False, -1))
    b.use_item = lambda name: False                         # type: ignore[method-assign]
    r = run(b, "use 2x experience acceleration card\nset a = card_bonus")
    assert r.vars["a"] == 0 and not r.vars["used"]


@pytest.mark.parametrize("item, is_card", [
    ("2x experience acceleration card", True), ("1.3X Experience Acceleration Card", True),
    ("experience acceleration", True), ("card", True), ("red potion", False), ("", False),
    ("experience pill", False)])
def test_which_items_may_be_a_card(item: str, is_card: bool) -> None:
    assert readouts.names_card(item) is is_card


def test_an_older_scripts_own_card_values_still_win() -> None:
    b = Bot(None)
    r = run(b, "set card_seconds = 5\nset card_bonus = card_seconds + 1\nset v = card_bonus")
    assert r.vars["v"] == 6 and b.asked == 0


# ---------------------------------------------------------------- read_item
def item(r: script.Runner) -> tuple[bool, str]:
    return r.vars["item_found"], r.vars["item_text"]


def test_a_worn_piece_is_read_and_nothing_else_is_done() -> None:
    b = Bot()
    b.a.wear(1, "Sunfire boots", equipped=0)            # in the bag: not looked at
    b.a.wear(2, "lzs0lzs2250lzs1lzsSunfire boots", said="Great  Sunfire boots; durability 1.0 of 5.0; "
                                                        ">||<plus: attack 3>||<; level 2")
    r = run(b, 'read_item "sunfire BOOTS"')
    assert item(r) == (True, "Great Sunfire boots; durability 1.0 of 5.0; plus: attack 3 ; level 2")
    assert b.a.sent == ["gearinfo 2"]


def test_the_whole_name_wins_over_a_part_and_the_first_of_two_alike() -> None:
    b = Bot()
    b.a.wear(1, "Wolf Ring of Haste")
    b.a.wear(2, "Wolf Ring")
    b.a.wear(3, "Wolf Ring", equipped=-1)                # broken: still worn
    run(b, "read_item Wolf Ring")
    assert b.a.sent == ["gearinfo 2"]
    run(b, "read_item haste")
    assert b.a.sent[-1] == "gearinfo 1"
    b.a.pieces = [p for p in b.a.pieces if p["uid"] == 3]
    run(b, "read_item Wolf Ring")
    assert b.a.sent[-1] == "gearinfo 3"


def test_a_piece_not_worn_and_the_last_reading_cleared() -> None:
    b = Bot()
    b.a.wear(1, "Sunfire boots")
    b.a.wear(2, "Moon hat", equipped=0)
    r = run(b, "read_item Sunfire boots\nread_item Moon hat")
    assert item(r) == (False, "")
    assert any("no worn piece like" in line and "Moon hat" in line for line, _said in b.logs)


def test_no_description_in_time() -> None:
    b = Bot()
    b.a.wear(1, "Sunfire boots", said="")
    b.a.said.append((50, "Sunfire boots; an old line"))          # said before the command
    assert item(run(b, "read_item Sunfire boots")) == (True, "")
    assert any("gave no description" in line for line, _said in b.logs)
    b.a.answers[1] = "Sunfire boots is broken"                  # a warning is no description
    assert item(run(b, "read_item Sunfire boots")) == (True, "")


def test_the_equipment_not_told() -> None:
    b = Bot()
    b.a.pieces = {"error": "noequipment"}
    assert item(run(b, "read_item Sunfire boots")) == (False, "")
    assert any("didn't say what you are wearing" in line for line, _said in b.logs) and b.a.sent == []


def test_an_old_agent_ends_the_run() -> None:
    b = Bot()
    b.agent_version = 78
    with pytest.raises(Stopped) as stop:
        run(b, "read_item Sunfire boots")
    assert stop.value.final and "restart the game" in str(stop.value) and b.a.sent == []
    b.agent_version = 0                                 # a version not read: tried
    assert readouts.can_describe(as_bot(b))


def test_it_is_checked() -> None:
    assert "read_item what?" in (script.check("read_item") or "")
    assert script.check("read_item Dragon's Ring\nif item_found\n  say {item_text}\nend") is None
    assert script.check("set item_text = 1") is None and script.check("set card_paused = 1") is None
    assert "read_item" in script.MOVE_NOBODY
