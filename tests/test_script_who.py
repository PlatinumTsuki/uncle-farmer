"""`my_name`, `my_class`, `in_gang` and `gang_id` in a script: who is running it."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import as_bot

from test_script import FakeBot
from unclefarmer.engine import script

WHO = "set n = my_name\nset c = my_class\nset g = in_gang\nset i = gang_id"


def bot(**me: Any) -> FakeBot:
    b = FakeBot()
    b.mev = dict(b.mev, **me)
    return b


def who(b: FakeBot, text: str = WHO) -> tuple[Any, ...]:
    r = script.Runner(as_bot(b), text)
    r.run()
    return tuple(r.vars[k] for k in "ncgi")


@pytest.mark.parametrize("number, name", list(enumerate(
    ["Warrior", "Orc", "Assassin", "Hunter", "Mage", "Elf", "Priest", "Witcher"])))
def test_every_class_by_its_english_name(number: int, name: str) -> None:
    assert who(bot(name="Hero", side=7, **{"class": number})) == ("Hero", name, True, 7)


def test_a_class_the_game_does_not_show_comes_from_the_last_scan() -> None:
    b = bot(name="Bob", side=7)
    assert who(b)[1] == ""                          # an old agent, and no scan of the character
    b.p = {"scan": {"class": "Mage"}}
    assert who(b)[1] == "Mage"
    b.mev["class"] = 12                             # a number of no class
    assert who(b)[1] == "Mage"


def test_no_gang_and_a_gang_not_told() -> None:
    assert who(bot(side=-1))[2:] == (False, 0)
    assert who(bot(side=0))[2:] == (False, 0)
    assert who(bot())[2:] == (False, -1)


def test_no_name_is_empty_text() -> None:
    assert who(bot(name=None))[0] == ""


def test_an_older_scripts_own_values_still_win() -> None:
    older = 'set my_name = "mine"\nset my_class = "pet"\nset in_gang = 5\nset gang_id = in_gang + 1\n' + WHO
    assert who(bot(name="Hero", side=7, **{"class": 0}), older) == ("mine", "pet", 5, 6)


def test_the_names_are_known_and_conditions_read_them() -> None:
    assert script.check('if my_class == "Elf" and in_gang and gang_id > 0\n  say {my_name}\nend') is None
    assert script.check("say {MY_CLASS}") is not None
    b = bot(name="Hero", side=3, **{"class": 5})
    r = script.Runner(as_bot(b), 'set hit = 0\nif my_class == "Elf"\n  set hit = 1\nend\nsay {my_name} the {my_class}')
    r.run()
    assert r.vars["hit"] == 1 and ("Hero the Elf", True) in b.logs
