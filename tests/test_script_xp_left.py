"""`xp_left` in a script: the experience the next level still needs, from the character sheet. An old
reading (or none) is asked for again, at most once a minute, shared with drop_left; a script that
already used the name for its own value keeps it."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import Clock, as_bot

from test_script import FakeBot
from unclefarmer.engine import script


class Bot(FakeBot):
    def __init__(self, sheet: dict[str, Any] | None, answers: list[Any] | None = None) -> None:
        super().__init__()
        self.clock = Clock()
        self.mev = dict(self.mev)
        if sheet is None:
            del self.mev["sheet"]
        else:
            self.mev["sheet"] = sheet
        self.answers = list(answers or [])
        self.asked = 0

    def ask_sheet(self, force: bool = False) -> Any:
        self.asked += 1
        got = self.answers.pop(0) if self.answers else False
        if isinstance(got, dict):
            self.mev["sheet"] = got           # the game's answer is what `mem self` now holds
        return got


def sheet(need: Any = 5000, age: int = 0, **more: Any) -> dict[str, Any]:
    return {"level": 69, "xp_needed": need, "age": age, **more}


def read(b: Bot, text: str = "set v = xp_left") -> Any:
    r = script.Runner(as_bot(b), text)
    r.run()
    return r.vars["v"]


def test_a_fresh_sheet_says_it_without_asking() -> None:
    b = Bot(sheet(5000, age=100))
    assert read(b) == 5000 and b.asked == 0


@pytest.mark.parametrize("have", [None, sheet(9000, age=121)])
def test_an_old_or_missing_reading_is_asked_for(have: dict[str, Any] | None) -> None:
    b = Bot(have, [sheet(4000)])
    assert read(b) == 4000 and b.asked == 1


def test_the_top_level_and_an_unknown_sheet_are_minus_one() -> None:
    b = Bot(sheet(-1))
    assert read(b) == -1 and b.asked == 0       # a fresh sheet of the top level: nothing to ask
    b = Bot(None)                                # no sheet, and the agent can't ask for one
    assert read(b) == -1 and b.asked == 1
    assert read(Bot(sheet("many"))) == -1 and read(Bot(sheet(True))) == -1


def test_asked_at_most_once_a_minute_and_the_old_reading_stands() -> None:
    b = Bot(sheet(9000, age=500), [False, sheet(100)])
    r = script.Runner(as_bot(b), "set v = xp_left\nset w = xp_left")
    r.run()
    assert (r.vars["v"], r.vars["w"], b.asked) == (9000, 9000, 1)     # not -1: -1 would pass "< 100000"
    b.clock.advance(61)
    r.main = script.parse("set v = xp_left")[0]
    r.run()
    assert (r.vars["v"], b.asked) == (100, 2)


def test_drop_left_and_xp_left_share_one_asking() -> None:
    b = Bot(sheet(9000, age=500), [sheet(4000, drop_seconds=600)])
    r = script.Runner(as_bot(b), "set a = xp_left\nset c = drop_left")
    r.run()
    assert (r.vars["a"], r.vars["c"], b.asked) == (4000, 10, 1)
    b = Bot(sheet(9000, age=500), [sheet(4000, drop_seconds=600)])
    r = script.Runner(as_bot(b), "set c = drop_left\nset a = xp_left")
    r.run()
    assert (r.vars["a"], r.vars["c"], b.asked) == (4000, 10, 1)


def test_a_condition_reads_it_once() -> None:
    b = Bot(sheet(5000))
    r = script.Runner(as_bot(b), 'set hit = 0\nif xp_left >= 0 and xp_left < 100000 and 100000 > xp_left\n'
                                 '  set hit = 1\nend\nsay {xp_left} left')
    r.run()
    assert r.vars["hit"] == 1 and ("5000 left", True) in b.logs


def test_an_older_scripts_own_xp_left_still_wins() -> None:
    b = Bot(None)
    r = script.Runner(as_bot(b), "set xp_left = 3\nset xp_left = xp_left + 1\nset v = xp_left")
    r.run()
    assert r.vars["v"] == 4 and b.asked == 0


def test_the_name_is_known_and_can_be_set() -> None:
    assert script.check("stop_when xp_left >= 0 and xp_left < 5") is None
    assert script.check("set xp_left = 1") is None
    assert script.check("say {XP_LEFT}") is not None
