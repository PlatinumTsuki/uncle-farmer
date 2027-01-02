"""`read_menu` in a script: a line of the open menu read without choosing it, with a number from it."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from conftest import Clock, as_bot

from test_script import FakeBot
from unclefarmer.engine import readouts, script


def entry(*options: str, **more: Any) -> dict[str, Any]:
    """A menu entry as the game sends most of them: no text of its own, its words in options."""
    return {"flags": 0, "raw": None, "text": None, "options": list(options), **more}


def menu(*rows: list[dict[str, Any] | None], instance: int = 1) -> dict[str, Any]:
    return {"instance": instance, "rows": list(rows)}


class Bot(FakeBot):
    """A script bot with a menu up; `later` are the menus the game puts up after each sleep."""

    def __init__(self, top: dict[str, Any] | None, later: list[dict[str, Any] | None] | None = None) -> None:
        super().__init__()
        self.clock = Clock()
        self.top = top
        self.later = list(later or [])
        self.noted: list[str] = []
        self.keys: list[str] = []

    def dialog(self) -> dict[str, Any]:
        return {"ok": True, "open": 1 if self.top else 0, "top": copy.deepcopy(self.top)}

    def sleep(self, seconds: float) -> None:
        self.clock.advance(seconds)
        if self.later:
            self.top = self.later.pop(0)

    def note_dialog(self, d: dict[str, Any], why: str, on_map: int | None = None) -> None:
        self.noted.append(why)

    def key(self, k: str, ms: int = 60) -> None:
        self.keys.append(k)


def run(b: Bot, text: str) -> script.Runner:
    r = script.Runner(as_bot(b), text)
    r.run()
    return r


def got(r: script.Runner) -> tuple[bool, str, Any]:
    return r.vars["line_found"], r.vars["line_text"], r.vars["line_number"]


POINTS = menu([entry("Buy potions")], [entry("Contribution: 1,234 points")], [entry("Contribution left 7")])


def test_the_line_is_read_and_nothing_is_chosen() -> None:
    b = Bot(POINTS)
    assert got(run(b, 'read_menu "contribution"')) == (True, "Contribution: 1,234 points", 1234)   # the first of two
    assert b.keys == [] and b.noted == []


def test_a_line_that_is_not_there_does_not_end_the_run_and_clears_the_last_reading() -> None:
    b = Bot(POINTS)
    r = run(b, 'read_menu potions\nset before = line_found\nread_menu diamonds\nset after = "went on"')
    assert got(r) == (False, "", -1) and r.vars["before"] is True and r.vars["after"] == "went on"
    assert any("no menu line like" in line and "diamonds" in line for line, _said in b.logs)
    assert b.noted == ["reading /diamonds/"]          # what the menu held goes to dialogs.log


def test_no_menu_at_all() -> None:
    assert got(run(Bot(None), "read_menu anything")) == (False, "", -1)


def test_a_menu_still_filling_is_waited_for() -> None:
    empty = menu([None], instance=1)
    b = Bot(empty, [empty, menu([entry("Price: 500 arnebia")], instance=2)])
    assert got(run(b, "read_menu price")) == (True, "Price: 500 arnebia", 500)


def test_a_filled_menu_replaced_by_another_is_not_read() -> None:
    b = Bot(menu([entry("Buy")]), [menu([entry("Price 9")], instance=2)])
    assert got(run(b, "read_menu price")) == (False, "", -1)


def test_a_menu_closed_while_waiting() -> None:
    assert got(run(Bot(menu([entry("Buy")]), [None]), "read_menu price")) == (False, "", -1)


def test_a_line_of_several_entries() -> None:
    b = Bot(menu([entry("Large Red Potion"), None, entry("costs 500 arnebia")], [entry("Confirm")]))
    assert got(run(b, "read_menu red potion")) == (True, "Large Red Potion; costs 500 arnebia", 500)
    assert got(run(Bot(b.top), "read_menu /^confirm$/"))[:2] == (True, "Confirm")
    # a pattern held to one entry of the line still gives the whole line
    assert got(run(Bot(b.top), "read_menu /^costs/")) == (True, "Large Red Potion; costs 500 arnebia", 500)


@pytest.mark.parametrize("pattern, number", [
    ("/costs ([0-9]+) arnebia/", 200),
    ("/Level ([0-9]+)/", 3),
    ("/(Level) ([0-9]+)/", 3),            # a group without a digit is passed over
    ("/(Ruby) Shard/", -1),               # no group holds a number
    ("ruby", 3),                          # no group: the first number of the line
    ("/, (\\d[0-9 ]+) pieces/", 12000),   # spaces inside a group
    ("/(?:Level) \\d+/", 3),
])
def test_the_number_can_be_chosen_with_a_group(pattern: str, number: int) -> None:
    line = "Level 3 Ruby Shard costs 200 arnebia, 12 000 pieces"
    assert got(run(Bot(menu([entry(line)])), "read_menu " + pattern)) == (True, line, number)


@pytest.mark.parametrize("line, number", [
    ("Contribution 1,234,567", 1234567),
    ("Fusion power 99.8", 99.8),
    ("Level 3 500 arnebia", 3),           # a space never joins two numbers
    ("now it will take {3,1} points", -1),            # a placeholder the game fills is no number
    ("Nothing here", -1),
    ("Load 2000/4000", 2000),
    ("Cell 3,15", 3),
])
def test_numbers_as_menus_write_them(line: str, number: float) -> None:
    assert got(run(Bot(menu([entry(line)])), 'read_menu "%s"' % line[:4]))[2] == number


def test_the_numbers_and_the_label_the_game_puts_in_an_entry() -> None:
    e = entry("You have {0,0} points", "disband", cmd=[250, 7], i="lzs0lzs2250lzs1lzsGang")
    assert readouts.words(e) == "Gang; You have 250 points; disband"          # the colour marks are no number
    assert got(run(Bot(menu([e])), "read_menu points")) == (True, "Gang; You have 250 points; disband", 250)
    # an entry with a menu of its own shows the one option it stands on (cmd's last number), or its label
    sub = entry("Invite friends", "Inviting Gang Members", flags=2060, i="invite", cmd=[1, 13, 1])
    assert readouts.words(sub) == "invite; Inviting Gang Members"
    assert readouts.words(dict(sub, cmd=[1, 13, -1])) == "invite"
    assert readouts.words({"flags": 0, "text": "A window's own words", "raw": None}) == "A window's own words"
    assert readouts.filled("{0,5} left", [1]) == "{0,5} left"


def test_it_is_checked_like_choose() -> None:
    assert "read_menu what?" in (script.check("read_menu") or "")
    assert script.check("read_menu /[/") is not None
    assert script.check('read_menu "Contribution"\nif line_found\n  say {line_number} {line_text}\nend') is None


@pytest.mark.parametrize("line", ["read_menu /Rank #([0-9]+)/", "read_menu /Rank", "read_menu /", "read_menu //"])
def test_a_pattern_the_line_cut_short_is_refused(line: str) -> None:
    assert "closing /" in (script.check(line) or "")


def test_a_slash_in_quotes_is_words_and_choose_is_as_it_was() -> None:
    assert script.parse('read_menu "/ 500"')[0][0].opts["pattern"] == r"/\ 500"
    assert script.parse(r"read_menu /Rank \x23([0-9]+)/")[0][0].opts["pattern"] == r"Rank \x23([0-9]+)"
    assert script.check("choose /Rank") is None


def test_an_older_scripts_own_line_values_still_work() -> None:
    r = run(Bot(None), "set line_number = 3\nset line_text = \"mine\"\nset v = line_number + 1\nsay {line_text}")
    assert r.vars["v"] == 4 and r.vars["line_text"] == "mine"


def test_reading_a_menu_moves_nobody() -> None:
    assert "read_menu" in script.MOVE_NOBODY
