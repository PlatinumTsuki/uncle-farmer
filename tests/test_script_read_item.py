"""`card_bonus`, `card_paused` and `card_seconds` in a script, and `read_item`, which reads a worn
piece's description without wearing or taking off anything."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import Clock, as_bot

from test_script import FakeBot, FakeLink
from unclefarmer.engine import readouts, script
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
def test_a_running_card_and_a_paused_one() -> None:
    b = Bot(sheet(30, False, 600, age=40))
    assert card(b) == (30, False, 560) and b.asked == 0          # its time went on since the sheet
    assert card(Bot(sheet(100, True, 600, age=40))) == (100, True, 600)


def test_no_card() -> None:
    assert card(Bot(sheet(0, False, -1))) == (0, False, 0)


@pytest.mark.parametrize("have", [None, {"level": 3, "age": 0}])
def test_a_sheet_that_says_nothing_of_the_card_is_unknown(have: dict[str, Any] | None) -> None:
    b = Bot(have)
    assert card(b) == (-1, False, -1) and b.asked == 1      # once for the three


def test_an_old_reading_is_asked_for_again_once_for_the_three() -> None:
    b = Bot(sheet(30, False, 600, age=500), [sheet(50, False, 1000)])
    r = run(b, 'if card_bonus == 50 and card_seconds == 1000 and not card_paused\n  set ok = 1\nend')
    assert r.vars["ok"] == 1 and b.asked == 1


def test_no_card_inside_a_dungeon_is_not_believed() -> None:
    b = Bot(sheet(0, False, -1))
    b.in_instance = True
    assert card(b) == (-1, False, -1)
    b = Bot(sheet(30, False, 100))
    b.in_instance = True
    assert card(b) == (30, False, 100)                      # a card it shows is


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
