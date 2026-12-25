# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
"""Items with no rule: touch only what this run picked up (the profile's only_this_run).

What the run picked up is told by the game's item numbers (`type`, `mem bagfull`), never by names:
the bag when the run began is the start, and an item the player set no rule for is sold, stored or
thrown only as far as the bag now holds more of it than at the start - by gathering's sales and its
storehouse mode (a rule the player chose is never cut, and a sale asked for by hand is the whole
bag). What the run bought or took out of the storehouse is the player's. A run carried on after a
cut keeps its start.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import as_bot, returning, stand_in

from test_gathering import Game, buyer, own
from unclefarmer import errors, paths, settings
from unclefarmer.engine import bagcopy, bagrules, chain, gathering, profilecopy, resume, script as S, town
from unclefarmer.engine.botparts.base import LosingFight, Respawned, Stopped
from unclefarmer.engine.botparts.bag import BagMixin
from unclefarmer.engine.runner import Run
from unclefarmer.link import AgentError
from unclefarmer.stats import IN

ERROR = {"ok": False, "error": "noworld: the connection is closed"}
MILKFISH, GRASS_CARP, SILVER_ORE, WOLF_FUR = 101, 102, 201, 401
NUMBERS = {"Milkfish": MILKFISH, "Grass carp": GRASS_CARP, "Silver ore": SILVER_ORE, "Arnebia": 1, "Wolf Fur": WOLF_FUR}


def row(number: int, name: str, count: int) -> dict[str, Any]:
    """A row of `mem bagfull`: the stack's own uid, the item's number, its name, how many."""
    return {"uid": number * 1000 + count, "type": number, "name": name, "count": count}


class Bag:
    """The least of a bot the start and the gains need: a bag read through bag_items. The box is
    ticked unless a test gives its own profile."""

    def __init__(self, rows: list[dict[str, Any]], p: dict[str, Any] | None = None, agent: int = 88) -> None:
        self.rows = rows
        self.p: dict[str, Any] = dict({"only_this_run": True} if p is None else p)
        self.agent_version = agent
        self.bag_start: dict[int | str, int] | None = None
        self.bag_unread = False
        self.errors = 0                  # readings the game answers with an error
        self.reads = 0
        self.lines: list[str] = []
        self.spoken: list[str] = []
        self.slept: list[float] = []
        self.kills = 0

    def bag_items(self) -> list[dict[str, Any]]:
        self.reads += 1
        self.bag_unread = self.errors > 0
        if self.errors:
            self.errors -= 1
            return []
        return [dict(r) for r in self.rows]

    def log(self, text: str, speak: bool = False) -> None:
        self.lines.append(text)
        if speak:
            self.spoken.append(text)

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)


def started(rows: list[dict[str, Any]], **kw: Any) -> Bag:
    """A bot whose run has noted its bag (as the first farm or gathering does)."""
    b = Bag(rows, **kw)
    town.note_bag_start(as_bot(b))
    return b


# ================================================================ the key of an item: its number
def test_an_item_already_in_the_bag_is_not_the_runs_and_one_picked_up_is() -> None:
    b = started([row(MILKFISH, "Milkfish", 40)])
    assert town.run_gains(as_bot(b)) == {}
    b.rows = [row(MILKFISH, "Milkfish", 40), row(GRASS_CARP, "Grass carp", 6)]
    assert town.run_gains(as_bot(b)) == {"grass carp": 6}


def test_a_stack_that_grows_gives_only_the_new_part() -> None:
    b = started([row(MILKFISH, "Milkfish", 40)])
    b.rows = [row(MILKFISH, "Milkfish", 55)]
    assert town.run_gains(as_bot(b)) == {"milkfish": 15}


def test_gains_follow_the_bag_as_sales_empty_it_again() -> None:
    """The start never moves: a sale that takes the fish to the start (or under) leaves nothing that
    is the run's, and what comes after counts from the start again."""
    b = started([row(MILKFISH, "Milkfish", 40)])
    seen: list[dict[str, int] | None] = []
    for held in (55, 40, 20, 70):
        b.rows = [row(MILKFISH, "Milkfish", held)]
        seen.append(town.run_gains(as_bot(b)))
    assert seen == [{"milkfish": 15}, {}, {}, {"milkfish": 30}]


def test_a_row_at_zero_at_the_start_is_not_in_the_start() -> None:
    b = started([row(MILKFISH, "Milkfish", 0)])
    assert b.bag_start == {}                      # a bag read: a start, empty
    assert not getattr(b, "bag_start_unknown", False)
    b.rows = [row(MILKFISH, "Milkfish", 4)]
    assert town.run_gains(as_bot(b)) == {"milkfish": 4}


def test_an_empty_bag_at_the_start_makes_everything_after_it_the_runs() -> None:
    b = started([])
    assert b.bag_start == {} and not getattr(b, "bag_start_unknown", False) and b.lines == []
    b.rows = [row(MILKFISH, "Milkfish", 3)]
    assert town.run_gains(as_bot(b)) == {"milkfish": 3}


def test_a_stack_used_up_then_refilled_counts_nothing_until_it_passes_the_start() -> None:
    """The cautious side: the player's own five, used and picked up again, are not touched."""
    b = started([row(WOLF_FUR, "Wolf Fur", 5)])
    seen: list[dict[str, int] | None] = []
    for held in (0, 3, 9):
        b.rows = [row(WOLF_FUR, "Wolf Fur", held)] if held else []
        seen.append(town.run_gains(as_bot(b)))
    assert seen == [{}, {}, {"wolf fur": 4}]


def test_two_items_of_one_name_are_told_apart_by_their_numbers() -> None:
    b = started([row(WOLF_FUR, "Wolf Fur", 10), row(WOLF_FUR + 1, "Wolf Fur", 4)])
    assert b.bag_start == {WOLF_FUR: 10, WOLF_FUR + 1: 4}
    b.rows = [row(WOLF_FUR + 1, "Wolf Fur", 11)]       # the first used up: it can't hide what the second gained
    assert town.run_gains(as_bot(b)) == {"wolf fur": 7}
    b.rows = [row(WOLF_FUR, "Wolf Fur", 3), row(WOLF_FUR + 1, "Wolf Fur", 4)]   # the first refilled, still under its start
    assert town.run_gains(as_bot(b)) == {}


def test_two_rows_of_one_number_are_one_item() -> None:
    """One item can fill two rows (restricted from trading, and not): they add up, and so does a stack
    past the game's own limit."""
    b = started([row(MILKFISH, "Milkfish", 30), dict(row(MILKFISH, "Milkfish", 10), uid=7)])
    assert b.bag_start == {MILKFISH: 40}
    b.rows = [row(MILKFISH, "Milkfish", 30), dict(row(MILKFISH, "Milkfish", 25), uid=7)]
    assert town.run_gains(as_bot(b)) == {"milkfish": 15}


def test_a_name_that_changes_does_not_change_the_item() -> None:
    """The game words its items by its language: the number is what stays."""
    b = started([row(MILKFISH, "Milkfish", 40)])
    b.rows = [row(MILKFISH, "Pez de leche", 55)]
    assert town.run_gains(as_bot(b)) == {"pez de leche": 15}


@pytest.mark.parametrize("bad", [None, 0, -5, True, "101", 1.5])
def test_a_row_without_a_valid_number_is_never_counted_as_picked_up(bad: Any) -> None:
    """The run follows items by number only: a row it can't number is neither in the start nor the run's."""
    mystery = {"uid": 9, "type": bad, "name": "Mystery", "count": 9}
    b = started([row(MILKFISH, "Milkfish", 40), mystery])
    assert b.bag_start == {MILKFISH: 40}
    b.rows = [row(MILKFISH, "Milkfish", 41), dict(mystery, count=20)]
    assert town.run_gains(as_bot(b)) == {"milkfish": 1}
    assert town.item_key({"name": "Mystery"}, True) is None          # not even a `type` at all


def test_an_agent_without_numbers_goes_by_name_lower_case_and_trimmed() -> None:
    """Agents older than 9 send no numbers: the name is all there is (and the same all run long)."""
    b = started([{"name": "  Wolf FUR ", "count": 10}, {"name": "", "count": 4}], agent=5)
    assert b.bag_start == {"wolf fur": 10}
    b.rows = [{"name": "Wolf Fur", "count": 13}, {"name": "", "count": 9}]
    assert town.run_gains(as_bot(b)) == {"wolf fur": 3}
    assert town.numbered(as_bot(b)) is False and town.numbered(as_bot(Bag([], agent=9))) is True


def test_names_are_matched_lower_case_and_trimmed_by_the_limit() -> None:
    """The gains' keys are trimmed, lower case; the item asked about is read the same way."""
    p: dict[str, Any] = {"only_this_run": True}
    r = bagrules.rule(p, "Wolf Fur ")
    assert bagrules.in_run(p, r, " Wolf FUR", 9, {"wolf fur": 4}) == 4


# ================================================================ when nothing is limited
def test_a_tool_has_no_start_and_the_whole_bag_counts() -> None:
    b = Bag([row(MILKFISH, "Milkfish", 40)])
    assert town.run_gains(as_bot(b)) is None and b.reads == 0
    todo, held, readable = town.cut_to_run(as_bot(b), [("Milkfish", 40)])
    assert (todo, held, readable) == ([("Milkfish", 40)], [], True)


def test_with_the_box_off_the_whole_bag_counts_and_the_bag_is_not_read() -> None:
    b = started([row(MILKFISH, "Milkfish", 40)], p={"only_this_run": False})
    reads = b.reads
    assert town.cut_to_run(as_bot(b), [("Milkfish", 40)]) == ([("Milkfish", 40)], [], True)
    assert b.reads == reads


def test_a_rule_of_the_player_is_never_cut() -> None:
    p: dict[str, Any] = {"only_this_run": True, "bag_rules": {"milkfish": {"action": "sell", "keep": 3},
                                                              "grass carp": {"action": "keep", "keep": 0}}}
    mine = bagrules.rule(p, "Milkfish")
    assert mine["chosen"] and bagrules.in_run(p, mine, "Milkfish", 37, {}) == 37        # nothing gained: still all of it
    none = bagrules.rule(p, "Wolf Fur")
    assert not none["chosen"] and bagrules.in_run(p, none, "Wolf Fur", 9, {}) == 0
    assert bagrules.in_run(p, none, "Wolf Fur", 9, None) == 9                           # no run: all
    assert bagrules.in_run(dict(p, only_this_run=False), none, "Wolf Fur", 9, {}) == 9  # the box off: all
    b = started([row(MILKFISH, "Milkfish", 40), row(WOLF_FUR, "Wolf Fur", 9)], p=p)
    todo, held, readable = town.cut_to_run(as_bot(b), [("Milkfish", 37), ("Wolf Fur", 9)])
    assert readable and todo == [("Milkfish", 37)] and held == [("Wolf Fur", 9)]


def test_the_planner_gets_the_gains_only_when_an_item_with_no_rule_asks(monkeypatch: pytest.MonkeyPatch) -> None:
    p: dict[str, Any] = {"only_this_run": True, "bag_rules": {"milkfish": {"action": "sell", "keep": 0}}}
    asked: list[int] = []

    def gains() -> dict[str, int]:
        asked.append(1)
        return {"wolf fur": 2}
    assert bagrules.plan(p, {"Milkfish": 5}, (), gains) == [("Milkfish", "sell", 5)]
    assert asked == []                          # a chosen rule needs no gains: no reading of the bag
    assert bagrules.plan(p, {"Milkfish": 5, "Wolf Fur": 9}, (), gains) == [("Milkfish", "sell", 5)]
    assert asked == []                          # (the bot's own suggestion is "keep": nothing to limit)
    monkeypatch.setattr(bagrules, "suggest", stand_in(bagrules.suggest, lambda name, hotkey=False: ("sell", 0)))
    assert bagrules.plan(p, {"Wolf Fur": 9, "Rock": 3}, (), gains) == [("Wolf Fur", "sell", 2)]
    assert asked == [1]                         # asked once, however many items have no rule
    assert bagrules.plan(p, {"Wolf Fur": 9}, (), {"wolf fur": 5}) == [("Wolf Fur", "sell", 5)]   # a plain mapping, as before
    assert bagrules.plan(p, {"Wolf Fur": 9}) == [("Wolf Fur", "sell", 9)]                       # no run: all of it


# ================================================================ a bag the game doesn't send
def test_a_bag_that_cannot_be_read_now_gives_no_gains_after_a_few_tries() -> None:
    b = started([row(MILKFISH, "Milkfish", 40)])
    b.rows = [row(MILKFISH, "Milkfish", 55)]
    b.errors = 99
    assert town.run_gains(as_bot(b)) == {}                  # never taken for an empty bag, or for the run's
    assert b.reads == 1 + 3                                 # the start, then BEGIN_TRIES readings
    assert town.cut_to_run(as_bot(b), [("Milkfish", 55)]) == ([], [], False)


def test_one_failed_reading_in_the_middle_of_a_sale_is_read_again() -> None:
    b = started([row(MILKFISH, "Milkfish", 40)])
    b.rows = [row(MILKFISH, "Milkfish", 55)]
    b.errors = 1
    assert town.cut_to_run(as_bot(b), [("Milkfish", 55)]) == ([("Milkfish", 15)], [("Milkfish", 40)], True)


CHOSEN: dict[str, Any] = {"only_this_run": True, "bag_rules": {"milkfish": {"action": "sell", "keep": 0}}}


def test_items_with_a_rule_you_chose_need_no_reading_of_the_bag() -> None:
    b = started([row(MILKFISH, "Milkfish", 40)], p=dict(CHOSEN))
    b.rows = [row(MILKFISH, "Milkfish", 55)]
    b.errors = 99                                            # the game sends no bag now
    reads = b.reads
    assert town.cut_to_run(as_bot(b), [("Milkfish", 55)]) == ([("Milkfish", 55)], [], True)
    assert b.reads == reads and b.slept == []                 # nothing read, nothing waited for
    assert town.cut_to_run(as_bot(b), []) == ([], [], True) and b.reads == reads


def test_an_unread_bag_lets_the_chosen_rules_through_whole_and_leaves_the_rest() -> None:
    b = started([row(MILKFISH, "Milkfish", 40), row(WOLF_FUR, "Wolf Fur", 9)], p=dict(CHOSEN))
    b.rows = [row(MILKFISH, "Milkfish", 55), row(WOLF_FUR, "Wolf Fur", 12)]
    b.errors = 99
    assert town.cut_to_run(as_bot(b), [("Wolf Fur", 12), ("Milkfish", 55)]) == ([("Milkfish", 55)], [], False)
    b.errors = 0
    assert town.cut_to_run(as_bot(b), [("Wolf Fur", 12), ("Milkfish", 55)]) == (
        [("Wolf Fur", 3), ("Milkfish", 55)], [("Wolf Fur", 9)], True)           # the same list, once the game sends it


def test_a_start_never_read_is_read_once_more_while_the_run_has_picked_up_nothing() -> None:
    b = Bag([row(MILKFISH, "Milkfish", 40)])
    b.errors = town.START_TRIES                              # the game still loading when the run began
    town.note_bag_start(as_bot(b))
    assert getattr(b, "bag_start_unknown", False) and b.bag_start == {}
    assert any("couldn't read the bag before farming" in line for line in b.spoken)
    b.rows = [row(MILKFISH, "Milkfish", 40), row(GRASS_CARP, "Grass carp", 6)]
    assert town.run_gains(as_bot(b)) == {}                  # the game answers now: the start is the bag as it is
    assert b.bag_start == {MILKFISH: 40, GRASS_CARP: 6} and not getattr(b, "bag_start_unknown", True)
    b.rows = [row(MILKFISH, "Milkfish", 43), row(GRASS_CARP, "Grass carp", 6)]
    assert town.run_gains(as_bot(b)) == {"milkfish": 3}     # and the run limits itself as any other


def test_a_start_never_read_is_not_read_again_after_a_kill_or_twice() -> None:
    b = Bag([row(MILKFISH, "Milkfish", 40)])
    b.errors = town.START_TRIES
    town.note_bag_start(as_bot(b))
    b.kills = 1                                              # something was picked up: the bag now is not the start
    assert town.run_gains(as_bot(b)) == {} and b.bag_start == {}
    twice = Bag([row(MILKFISH, "Milkfish", 40)])
    twice.errors = town.START_TRIES + town.START_TRIES
    town.note_bag_start(as_bot(twice))
    assert town.run_gains(as_bot(twice)) == {}               # the second try failed too
    reads = twice.reads
    twice.rows = [row(MILKFISH, "Milkfish", 41)]
    assert town.run_gains(as_bot(twice)) == {} and twice.reads == reads     # and is not tried a third time


def test_the_start_is_read_again_until_the_game_sends_the_bag() -> None:
    b = Bag([row(MILKFISH, "Milkfish", 40)])
    b.errors = 2
    town.note_bag_start(as_bot(b))
    assert b.bag_start == {MILKFISH: 40} and b.slept == [town.START_WAIT, town.START_WAIT] and b.lines == []


@pytest.mark.parametrize("p", [{"only_this_run": False}, {}])      # unticked, or a profile that doesn't say
def test_the_warning_for_a_start_never_read_is_not_said_with_the_box_off(p: dict[str, Any]) -> None:
    b = Bag([], p=p)
    b.errors = 99
    town.note_bag_start(as_bot(b))
    assert getattr(b, "bag_start_unknown", False) and b.lines == []


def test_a_profile_that_does_not_say_has_the_box_off() -> None:
    b = started([row(MILKFISH, "Milkfish", 40)], p={})
    reads = b.reads
    assert town.cut_to_run(as_bot(b), [("Milkfish", 40)]) == ([("Milkfish", 40)], [], True) and b.reads == reads
    assert bagrules.in_run({}, bagrules.rule({}, "Wolf Fur"), "Wolf Fur", 9, {}) == 9


def test_a_stop_while_the_start_is_read_leaves_it_unnoted() -> None:
    b = Bag([row(MILKFISH, "Milkfish", 40)])
    b.errors = 1

    def stop(_seconds: float) -> None:
        raise Stopped("stopped by you")
    b.sleep = stop                     # type: ignore[method-assign]
    with pytest.raises(Stopped):
        town.note_bag_start(as_bot(b))
    assert b.bag_start is None         # the next farm reads it again


# ================================================================ reading the bag with numbers
class Link:
    """The agent: `mem bagfull` with numbers (agent 9 and later) or only `mem bag` (older)."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.asked: list[str] = []

    def json(self, line: str) -> Any:
        self.asked.append(line)
        if line == "mem bagfull":
            return [dict(r) for r in self.rows]
        if line == "mem bag":
            return [{"name": r["name"], "count": r["count"]} for r in self.rows]
        return ERROR


class Reader:
    bag_unread = False
    bag_rows = BagMixin.bag_rows
    bag_items = BagMixin.bag_items

    def __init__(self, agent: int, rows: list[dict[str, Any]]) -> None:
        self.agent_version = agent
        self.a = Link(rows)


@pytest.mark.parametrize(("agent", "asked", "numbered"), [(5, "mem bag", False), (8, "mem bag", False),
                                                          (9, "mem bagfull", True), (88, "mem bagfull", True)])
def test_the_bag_is_read_with_numbers_by_the_agents_that_send_them(agent: int, asked: str, numbered: bool) -> None:
    reader = Reader(agent, [row(MILKFISH, "Milkfish", 40)])
    rows = BagMixin.bag_items(as_bot(reader))
    assert reader.a.asked == [asked] and (rows[0].get("type") == MILKFISH) is numbered


def test_an_error_reply_to_the_numbered_bag_is_no_bag() -> None:
    reader = Reader(88, [])
    reader.a.json = lambda line: ERROR           # type: ignore[method-assign]
    assert BagMixin.bag_items(as_bot(reader)) == [] and reader.bag_unread
    reader.a.json = lambda line: []              # type: ignore[method-assign]
    assert BagMixin.bag_items(as_bot(reader)) == [] and not reader.bag_unread     # a bag that really is empty


def test_the_old_agents_are_followed_by_name_all_the_way_through_a_sale() -> None:
    """An agent older than 9 sends no item numbers: the run still sells only what it gathered, by name."""
    b = started([{"name": "Milkfish", "count": 40}], agent=6)
    b.rows = [{"name": "Milkfish", "count": 55}]
    assert town.cut_to_run(as_bot(b), [("Milkfish", 55)]) == ([("Milkfish", 15)], [("Milkfish", 40)], True)


# ================================================================ what was bought or taken out is the player's
def test_what_was_taken_out_of_the_storehouse_stays_the_players() -> None:
    b = started([row(MILKFISH, "Milkfish", 5)])
    b.rows = [row(MILKFISH, "Milkfish", 25)]                        # twenty taken out
    town.took_in(as_bot(b), "Milkfish", 20)
    assert b.bag_start == {MILKFISH: 25} and town.run_gains(as_bot(b)) == {}
    b.rows = [row(MILKFISH, "Milkfish", 28)]
    assert town.run_gains(as_bot(b)) == {"milkfish": 3}             # what is picked up after is the run's


def test_what_was_bought_with_a_part_picked_up_before_keeps_only_the_bought_part() -> None:
    b = started([])
    b.rows = [row(MILKFISH, "Milkfish", 10)]                        # ten gathered ...
    b.rows = [row(MILKFISH, "Milkfish", 15)]                        # ... and five bought
    town.took_in(as_bot(b), "Milkfish", 5)
    assert b.bag_start == {MILKFISH: 5} and town.run_gains(as_bot(b)) == {"milkfish": 10}


def test_a_purchase_is_taken_in_at_most_as_far_as_the_bag_shows_it() -> None:
    b = started([row(MILKFISH, "Milkfish", 5)])
    town.took_in(as_bot(b), "Milkfish", 20)                         # the bag has not changed: nothing to protect
    assert b.bag_start == {MILKFISH: 5}
    assert b.slept == [town.TOOK_WAIT] * (town.TOOK_TRIES - 1)      # it waited for the bag to catch up


def test_a_purchase_the_bag_shows_late_is_still_taken_in() -> None:
    b = started([row(MILKFISH, "Milkfish", 5)])
    calls = iter([[row(MILKFISH, "Milkfish", 5)], [row(MILKFISH, "Milkfish", 25)]])
    reader = b.bag_items

    def late() -> list[dict[str, Any]]:
        b.rows = next(calls)
        return reader()
    b.bag_items = late                   # type: ignore[method-assign]
    town.took_in(as_bot(b), "Milkfish", 20)
    assert b.bag_start == {MILKFISH: 25}


def test_two_numbers_of_one_name_share_what_was_bought() -> None:
    b = started([row(WOLF_FUR, "Wolf Fur", 10), row(WOLF_FUR + 1, "Wolf Fur", 4)])
    b.rows = [row(WOLF_FUR, "Wolf Fur", 10), row(WOLF_FUR + 1, "Wolf Fur", 9)]      # five of the second bought
    town.took_in(as_bot(b), "wolf fur", 5)
    assert b.bag_start == {WOLF_FUR: 10, WOLF_FUR + 1: 9} and town.run_gains(as_bot(b)) == {}


def test_a_purchase_the_bag_cannot_confirm_does_not_stop_the_run() -> None:
    b = started([row(MILKFISH, "Milkfish", 5)])
    b.errors = 99
    town.took_in(as_bot(b), "Milkfish", 20)
    assert b.bag_start == {MILKFISH: 5}                              # unprotected, and no failure


@pytest.mark.parametrize("item", ["Milkfish ", " MILKFISH", "milkfish"])
def test_a_name_in_another_case_or_with_spaces_is_the_same_item_when_taken_in(item: str) -> None:
    b = started([row(MILKFISH, "Milkfish ", 5)])
    b.rows = [row(MILKFISH, "Milkfish ", 9)]
    town.took_in(as_bot(b), item, 4)
    assert b.bag_start == {MILKFISH: 9}


@pytest.mark.parametrize("item", ["Unlisted Thing", "", "  "])
def test_a_purchase_whose_item_the_bag_does_not_show_changes_nothing(item: str) -> None:
    b = started([row(MILKFISH, "Milkfish", 5)])
    town.took_in(as_bot(b), item, 3)
    assert b.bag_start == {MILKFISH: 5}


def test_nothing_is_taken_in_with_no_start_or_an_unknown_one_or_none_bought() -> None:
    none = Bag([row(MILKFISH, "Milkfish", 9)])
    town.took_in(as_bot(none), "Milkfish", 4)
    assert none.bag_start is None and none.reads == 0                # a tool: no start, no reading
    unknown = Bag([row(MILKFISH, "Milkfish", 9)])
    unknown.errors = 99
    town.note_bag_start(as_bot(unknown))
    reads = unknown.reads
    town.took_in(as_bot(unknown), "Milkfish", 4)
    assert unknown.reads == reads
    b = started([row(MILKFISH, "Milkfish", 9)])
    reads = b.reads
    town.took_in(as_bot(b), "Milkfish", 0)
    assert b.reads == reads


def test_took_in_replaces_the_start_instead_of_changing_it() -> None:
    """The thread that keeps the run's place reads the start while the run goes on."""
    b = started([row(MILKFISH, "Milkfish", 5)])
    before = b.bag_start
    b.rows = [row(MILKFISH, "Milkfish", 9)]
    town.took_in(as_bot(b), "Milkfish", 4)
    assert before == {MILKFISH: 5} and b.bag_start == {MILKFISH: 9} and b.bag_start is not before


def test_a_failure_inside_took_in_is_carried_on_from_but_a_stop_goes_through(
        monkeypatch: pytest.MonkeyPatch) -> None:
    b = started([row(MILKFISH, "Milkfish", 5)])

    def broken() -> list[dict[str, Any]]:
        raise KeyError("type")
    b.bag_items = broken                  # type: ignore[method-assign]
    with pytest.raises(KeyError):         # (in the tests carry_on raises: that is how a hidden bug shows)
        town.took_in(as_bot(b), "Milkfish", 1)
    monkeypatch.delenv(errors.TESTING_ENV)      # as the player runs it
    town.took_in(as_bot(b), "Milkfish", 1)      # carried on from: the run goes on
    b.bag_items = lambda: (_ for _ in ()).throw(Stopped("stopped by you"))     # type: ignore[method-assign]
    with pytest.raises(Stopped):
        town.took_in(as_bot(b), "Milkfish", 1)


@pytest.mark.parametrize("stop", [Stopped("stopped by you"), Respawned(), LosingFight(), AgentError("the game is gone")])
def test_a_stop_a_death_or_a_lost_game_is_never_carried_on_from_when_taking_in(
        stop: BaseException, monkeypatch: pytest.MonkeyPatch) -> None:
    """The run's own errors (base.STOPPING) go through took_in as the player runs it, not only in the tests."""
    b = started([row(MILKFISH, "Milkfish", 5)])
    monkeypatch.delenv(errors.TESTING_ENV)

    def lost() -> list[dict[str, Any]]:
        raise stop
    b.bag_items = lost                    # type: ignore[method-assign]
    with pytest.raises(type(stop)):
        town.took_in(as_bot(b), "Milkfish", 1)
    assert b.bag_start == {MILKFISH: 5}


def test_the_results_own_word_for_what_comes_in_is_the_one_the_start_takes_in() -> None:
    """Bought and withdrawn are what stats.IN calls things that came into the bag without being picked up."""
    assert IN == ("bought", "withdrawn")


# ================================================================ cutting a sale
def test_the_allowance_is_shared_by_the_rows_of_one_item() -> None:
    b = started([row(MILKFISH, "Milkfish", 40)])
    b.rows = [row(MILKFISH, "Milkfish", 80)]
    todo, held, readable = town.cut_to_run(as_bot(b), [("Milkfish", 30), ("milkfish", 30), ("Milkfish", 20)])
    assert readable and todo == [("Milkfish", 30), ("milkfish", 10)]       # 40 gained, never more
    assert held == [("milkfish", 20), ("Milkfish", 20)]


def test_loot_that_comes_during_a_sale_is_read_at_each_round() -> None:
    b = started([row(MILKFISH, "Milkfish", 40)])
    b.rows = [row(MILKFISH, "Milkfish", 50)]
    assert town.cut_to_run(as_bot(b), [("Milkfish", 50)])[0] == [("Milkfish", 10)]
    b.rows = [row(MILKFISH, "Milkfish", 53)]          # three more arrived while it was selling
    assert town.cut_to_run(as_bot(b), [("Milkfish", 53)])[0] == [("Milkfish", 13)]


def test_with_no_start_known_everything_is_held_back_and_said() -> None:
    b = Bag([row(MILKFISH, "Milkfish", 40)])
    b.errors = 99
    town.note_bag_start(as_bot(b))
    b.errors = 0
    b.kills = 1
    assert town.cut_to_run(as_bot(b), [("Milkfish", 40)]) == ([], [("Milkfish", 40)], True)


# ================================================================ what the player hears
def test_the_kept_line_is_said_once_per_item_and_the_advice_once() -> None:
    b = Bag([])
    town.kept_in_bag(as_bot(b), [("Milkfish", 40), ("Grass carp", 12)])
    assert len(b.lines) == 2 and len(b.spoken) == 1
    assert "40 Milkfish, 12 Grass carp" in b.lines[0] and b.spoken == [b.lines[0]]
    assert "Items with no rule: touch only what this run picked up" in b.lines[1]       # the box's own label, no `&`
    assert "&" not in b.lines[1] and "Advanced" not in b.lines[1]                       # and no path that can move
    assert '"Sell list"' in b.lines[1] and '"Storehouse list"' in b.lines[1]            # the two ways to give an item a rule
    town.kept_in_bag(as_bot(b), [("Milkfish", 41), ("Grass carp", 12)])                # nothing new: silent
    assert len(b.lines) == 2
    town.kept_in_bag(as_bot(b), [("Lobster", 3)])                                       # a new kind: written, not spoken
    assert len(b.lines) == 3 and len(b.spoken) == 1 and "3 Lobster" in b.lines[2]
    town.kept_in_bag(as_bot(b), [])
    assert len(b.lines) == 3


def test_the_kept_line_names_a_few_kinds_and_counts_the_rest() -> None:
    b = Bag([])
    held = [("Fish %d" % i, i + 1) for i in range(town.KEPT_SHOWN + 3)]
    town.kept_in_bag(as_bot(b), held)
    assert "Fish %d" % (town.KEPT_SHOWN - 1) in b.lines[0] and "Fish %d" % town.KEPT_SHOWN not in b.lines[0]
    assert "and 3 more" in b.lines[0]


def test_the_box_s_label_in_the_advice_is_the_one_on_the_page() -> None:
    """The advice quotes the box by its own words: if the page's label changes, so must this line."""
    page = (Path(__file__).resolve().parent.parent / "unclefarmer" / "gui" / "profile.py").read_text(encoding="utf-8")
    assert '"Items with no rule: touch &only what this run picked up"' in page


# ================================================================ gathering, with the game's numbers
class Numbered(Game):
    """The gathering game with an agent that numbers the items (`mem bagfull`)."""

    def __init__(self, *args: Any, **kw: Any) -> None:
        super().__init__(*args, **kw)
        self.agent_version = 88
        self.bag_unread = False
        self.unreadable = 0               # the next readings the game answers with an error

    def bag_rows(self) -> list[dict[str, Any]]:
        self.bag_unread = False
        return super().bag_rows()

    def bag_items(self) -> list[dict[str, Any]]:
        if self.unreadable:
            self.unreadable -= 1
            self.bag_unread = True
            return []
        self.bag_unread = False
        return [{"uid": i, "type": NUMBERS[name], "name": name, "count": n}
                for i, (name, n) in enumerate(self.bag.items(), 1) if n > 0]


@pytest.fixture
def shop(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int]]:
    """The fish buyer: sells what the run asks of it; the list is what it was asked for."""
    sold: list[tuple[str, int]] = []

    def visit(b: Game, role: str | None, name: str | None = None, candidates: object = None) -> str:
        b.page = "Aquaculture Buyer"
        return "Aquaculture Buyer"

    def pick(b: Game, pattern: str, quantity: int | None = None) -> bool:
        item = next(i for i in b.prices if re.search(pattern, "%d %s; Unit price" % (b.bag.get(i, 0), i)))
        n = min(quantity or 0, b.bag[item])
        sold.append((item, n))
        b.bag[item] -= n
        b.bag["Arnebia"] += n * b.prices[item]
        b.page = None
        return True
    monkeypatch.setattr(town, "visit", visit)
    monkeypatch.setattr(town, "pick", pick)
    monkeypatch.setattr(town.knowledge, "service_npcs",
                        stand_in(town.knowledge.service_npcs, lambda role: [(1041, "Aquaculture Buyer", 151, 192)]))
    monkeypatch.setattr(town.stats, "moved", stand_in(town.stats.moved, lambda bot, how, item, n: None))
    return sold


def gathering_game(stock: dict[str, int], **kw: Any) -> Numbered:
    """A fisher in a city with `stock` already in the bag, who gathers where there is a catch, with the
    box ticked (it is off until the player ticks it)."""
    g = Numbered(map_id=1041, **kw)
    g.p["only_this_run"] = True
    g.bag.update(stock)
    buyer(g, [("Milkfish", 670), ("Grass carp", 300)])
    return g


def spoken_lines(g: Game) -> list[str]:
    """The lines the game's log is asked to say aloud, as they come (the gathering game keeps every line)."""
    spoken: list[str] = []
    real = g.log

    def log(line: str, speak: bool = False) -> None:
        real(line)
        if speak:
            spoken.append(line)
    g.log = log                       # type: ignore[method-assign]
    return spoken


def fish_cfg(**over: Any) -> dict[str, Any]:
    return dict(gathering.DEFAULTS, gang=False, known_places=False, places=[own()], **over)


def catches(g: Game, monkeypatch: pytest.MonkeyPatch, **found: int) -> None:
    """The run's gathering outside: what it catches there goes into the bag."""
    def gather(b: town.Bot, cfg: dict[str, Any], skill: str, place: dict[str, Any] | None,
               end_at: float | None) -> str:
        for name, n in found.items():
            g.bag[name] = g.bag.get(name, 0) + n
        g.casts.append({"t": g.ms(), "caster": 1234, "seq": len(g.casts), "skill": "Fishing"})
        b.gather_casts = getattr(b, "gather_casts", 0) + 1
        return "time"
    monkeypatch.setattr(gathering, "gather_here", stand_in(gathering.gather_here, gather))


def test_gathering_sells_only_what_it_gathered(shop: list[tuple[str, int]], monkeypatch: pytest.MonkeyPatch) -> None:
    g = gathering_game({"Milkfish": 40})                    # the player's own, before the run
    catches(g, monkeypatch, **{"Milkfish": 15, "Grass carp": 6})
    gathering.run(as_bot(g), fish_cfg(sell=True))
    assert shop == [("Milkfish", 15), ("Grass carp", 6)]
    assert g.bag["Milkfish"] == 40 and g.bag["Grass carp"] == 0
    assert g.bag["Arnebia"] == 50000 + 15 * 670 + 6 * 300
    kept = [line for line in g.lines if line.startswith("kept in the bag")]
    assert len(kept) == 1 and "40 Milkfish" in kept[0]


def test_with_the_box_off_gathering_sells_the_whole_bag_as_before(
        shop: list[tuple[str, int]], monkeypatch: pytest.MonkeyPatch) -> None:
    g = gathering_game({"Milkfish": 40})
    g.p["only_this_run"] = False
    catches(g, monkeypatch, Milkfish=15)
    gathering.run(as_bot(g), fish_cfg(sell=True))
    assert shop == [("Milkfish", 55)] and not [line for line in g.lines if line.startswith("kept in the bag")]


def test_a_sale_of_a_stock_the_player_chose_a_rule_for_is_never_cut(
        shop: list[tuple[str, int]], monkeypatch: pytest.MonkeyPatch) -> None:
    g = gathering_game({"Milkfish": 40})
    g.p["bag_rules"] = {"milkfish": {"action": "sell", "keep": 10}}
    catches(g, monkeypatch, Milkfish=15)
    gathering.run(as_bot(g), fish_cfg(sell=True))
    assert shop == [("Milkfish", 45)] and g.bag["Milkfish"] == 10


def test_gathering_stores_only_what_it_gathered(monkeypatch: pytest.MonkeyPatch) -> None:
    g = gathering_game({"Milkfish": 40})
    deposits: list[tuple[str, int | None]] = []

    def deposit(b: Game, item: str, n: int | None = None) -> int:
        deposits.append((item, n))
        g.bag[item] -= n or 0
        return n or 0
    monkeypatch.setattr(town, "deposit", deposit)
    catches(g, monkeypatch, **{"Milkfish": 15, "Grass carp": 6})
    gathering.run(as_bot(g), fish_cfg(store=True))
    assert deposits == [("Milkfish", 15), ("Grass carp", 6)] and g.bag["Milkfish"] == 40
    assert any(line.startswith("kept in the bag") for line in g.lines)


def test_a_protected_stock_does_not_stop_the_clear_bag_check(
        shop: list[tuple[str, int]], monkeypatch: pytest.MonkeyPatch) -> None:
    """"Always sell the gathering before going outside" wants the bag clear of what the run may sell: the
    player's stock is not that, so the run goes out and does not fail on "gathering items remain unsold"."""
    g = gathering_game({"Milkfish": 40})
    catches(g, monkeypatch)
    notes = gathering.run(as_bot(g), fish_cfg(sell=False, sell_before_outside=True))
    assert shop == [] and g.travelled and not any("Going outside was stopped" in n for n in notes)


def test_the_clear_bag_check_still_sells_what_the_run_gathered(
        shop: list[tuple[str, int]], monkeypatch: pytest.MonkeyPatch) -> None:
    g = gathering_game({"Milkfish": 40})
    g.bag_start = {MILKFISH: 25}                           # the run began with 25: fifteen of these are its own
    catches(g, monkeypatch)
    gathering.run(as_bot(g), fish_cfg(sell=False, sell_before_outside=True))
    assert shop == [("Milkfish", 15)] and g.bag["Milkfish"] == 25


def test_holding_ignores_a_protected_stock(shop: list[tuple[str, int]]) -> None:
    g = gathering_game({"Milkfish": 40})
    town.note_bag_start(as_bot(g))
    assert gathering._holding(as_bot(g), "Fishing") is False       # no trip to the buyer for nothing
    g.bag["Milkfish"] = 41
    assert gathering._holding(as_bot(g), "Fishing") is True
    assert shop == []


def test_a_bag_full_of_protected_stock_ends_the_run_once_and_says_why(
        shop: list[tuple[str, int]], monkeypatch: pytest.MonkeyPatch) -> None:
    g = gathering_game({"Milkfish": 40})
    g.load = 9800                                            # the bag has less than free_load left
    catches(g, monkeypatch)
    notes = gathering.run(as_bot(g), fish_cfg(sell=True))
    assert shop == [] and not g.travelled
    assert any("the bag is full" in n for n in notes)
    assert len([line for line in g.lines if line.startswith("kept in the bag")]) == 1
    assert any("untick" in line for line in g.lines)


def test_explicit_sale_commands_sell_the_whole_bag(shop: list[tuple[str, int]]) -> None:
    """Tools, a trigger list, a script's sell_collection, Buy collection: "the bag as it is"."""
    g = gathering_game({"Milkfish": 40})
    g.bag_start = {MILKFISH: 40}
    assert town.sell_collection(as_bot(g), ("fish",)) == 40 * 670
    assert shop == [("Milkfish", 40)]


def test_a_refusing_buyer_changes_nothing_in_the_start(shop: list[tuple[str, int]], monkeypatch: pytest.MonkeyPatch) -> None:
    g = gathering_game({"Milkfish": 40})
    town.note_bag_start(as_bot(g))
    g.bag["Milkfish"] = 55
    monkeypatch.setattr(town, "pick", stand_in(town.pick, returning(False)))
    assert town.sell_collection(as_bot(g), ("fish",), run_only=True) == 0
    assert g.bag_start == {MILKFISH: 40, NUMBERS["Arnebia"]: 50000}
    assert any("didn't take Milkfish" in line for line in g.lines)


def test_a_check_only_run_reads_no_start() -> None:
    g = gathering_game({"Milkfish": 40})
    reads: list[int] = []
    real = g.bag_items
    g.bag_items = lambda: reads.append(1) or real()          # type: ignore[method-assign]
    gathering.run(as_bot(g), fish_cfg(), check_only=True)
    assert g.bag_start is None and reads == []                 # looking only: nothing is sold, so no start of the bag


def test_a_bag_that_cannot_be_read_mid_sale_sells_nothing_and_says_so(
        shop: list[tuple[str, int]]) -> None:
    g = gathering_game({"Milkfish": 40})
    town.note_bag_start(as_bot(g))
    g.bag["Milkfish"] = 55
    g.unreadable = 99
    assert town.sell_collection(as_bot(g), ("fish",), run_only=True) == 0
    assert shop == [] and any("couldn't read the bag just now" in line for line in g.lines)
    assert not any(line.startswith("kept in the bag") for line in g.lines)      # not claimed of a bag nobody read


def test_a_sale_of_stock_you_chose_a_rule_for_goes_on_with_a_bag_that_cannot_be_read(
        shop: list[tuple[str, int]]) -> None:
    """A rule you chose always applies: it needs no reading of the bag, so a game that sends none just now
    costs it nothing. What has no rule is left alone that time, and the player is told - aloud once."""
    g = gathering_game({"Milkfish": 40, "Grass carp": 7})
    g.p["bag_rules"] = {"milkfish": {"action": "sell", "keep": 10}}
    spoken = spoken_lines(g)
    town.note_bag_start(as_bot(g))
    g.bag["Milkfish"] = 55
    g.unreadable = 99
    assert town.sell_collection(as_bot(g), ("fish",), run_only=True) == 45 * 670
    assert shop == [("Milkfish", 45)] and g.bag["Grass carp"] == 7 and g.bag["Milkfish"] == 10
    said = [line for line in g.lines if line.startswith("couldn't read the bag just now")]
    assert len(said) >= 1 and len([line for line in spoken if line in said]) == 1


def test_a_sale_of_chosen_stock_only_never_reads_the_bag(shop: list[tuple[str, int]]) -> None:
    g = gathering_game({"Milkfish": 40})
    g.p["bag_rules"] = {"milkfish": {"action": "sell", "keep": 0}}
    town.note_bag_start(as_bot(g))
    g.bag["Milkfish"] = 55
    g.unreadable = 99
    assert town.sell_collection(as_bot(g), ("fish",), run_only=True) == 55 * 670
    assert shop == [("Milkfish", 55)]
    assert not any(line.startswith("couldn't read the bag just now") for line in g.lines)


def test_gathering_holds_and_stores_only_the_chosen_stock_when_the_bag_cannot_be_read(
        monkeypatch: pytest.MonkeyPatch) -> None:
    g = gathering_game({"Milkfish": 40, "Grass carp": 7})
    g.p["bag_rules"] = {"milkfish": {"action": "sell", "keep": 0}}
    spoken = spoken_lines(g)
    town.note_bag_start(as_bot(g))
    g.unreadable = 99
    deposits: list[tuple[str, int | None]] = []

    def deposit(b: Game, item: str, n: int | None = None) -> int:
        deposits.append((item, n))
        return n or 0
    monkeypatch.setattr(town, "deposit", deposit)
    assert gathering._holding(as_bot(g), "Fishing") is True         # Milkfish: no reading needed
    assert gathering._store(as_bot(g), "Fishing") == 40
    assert deposits == [("Milkfish", 40)]                             # never Grass carp, which only a reading could free
    said = [line for line in spoken if line.startswith("couldn't read the bag just now")]
    assert len(said) == 1                                             # twice asked, once aloud


def test_the_unread_bag_is_said_aloud_the_first_time_in_a_run_only() -> None:
    b = Bag([])
    town.bag_unread_note(as_bot(b))
    town.bag_unread_note(as_bot(b))
    town.bag_unread_note(as_bot(b))
    assert len(b.lines) == 3 and len(b.spoken) == 1
    assert b.spoken[0].startswith("couldn't read the bag just now") and b.lines[1] == b.lines[0]
    assert len(set(b.lines)) == 1


def test_loot_during_a_collection_sale_is_counted_when_it_has_come(shop: list[tuple[str, int]]) -> None:
    g = gathering_game({"Milkfish": 40, "Grass carp": 5})
    town.note_bag_start(as_bot(g))
    g.bag.update({"Milkfish": 50, "Grass carp": 9})
    town.sell_collection(as_bot(g), ("fish",), run_only=True)
    assert shop == [("Milkfish", 10), ("Grass carp", 4)]


# ================================================================ a run carried on is the same run
def quiet(*_args: object) -> None:
    pass


def a_run(kind: str = "plan", **bot: Any) -> Run:
    run = Run("farm map=5121\n", "Night", 1, quiet, quiet)
    run.kind = kind
    run.profile = "Hero--S1--1"
    run.bot = as_bot(SimpleNamespace(agent_version=88, bag_start=None, **bot))
    return run


def saved_row(run: Run, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """What save_place writes for this run, read back from the file."""
    run.script = S.Runner(as_bot(SimpleNamespace(kills=0)), run.text)
    where: dict[str, Any] = {"path": [{"i": 2}], "vars": {}, "minutes": 3.0, "kills": 1}
    monkeypatch.setattr(run.script, "position", returning(where))
    run.save_place()
    row = resume.get(run.profile)
    assert row is not None
    return row


def test_the_start_of_the_bag_goes_into_the_saved_place_and_comes_back(monkeypatch: pytest.MonkeyPatch) -> None:
    first = a_run()
    first.bot.bag_start = {MILKFISH: 40, WOLF_FUR + 1: 4}          # type: ignore[union-attr]
    row = saved_row(first, monkeypatch)
    assert row["bag_start"] == {"#101": 40, "#402": 4}
    again = a_run()
    again.resume_row = row
    again._take_place(S.Runner(as_bot(SimpleNamespace(kills=0)), again.text))
    assert again.bot.bag_start == {MILKFISH: 40, WOLF_FUR + 1: 4}  # type: ignore[union-attr]


def test_a_start_that_is_not_known_is_not_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    unknown = a_run(bag_start_unknown=True)
    unknown.bot.bag_start = {}                                      # type: ignore[union-attr]
    assert "bag_start" not in saved_row(unknown, monkeypatch)
    never = a_run()                                                 # no farm yet: no start
    assert "bag_start" not in saved_row(never, monkeypatch)
    assert resume.bag_row(None) is None


def test_an_edited_plan_reads_a_new_start(monkeypatch: pytest.MonkeyPatch) -> None:
    first = a_run()
    first.bot.bag_start = {MILKFISH: 40}                            # type: ignore[union-attr]
    row = saved_row(first, monkeypatch)
    edited = a_run()
    edited.resume_row = dict(row, text="another version")
    edited._take_place(S.Runner(as_bot(SimpleNamespace(kills=0)), edited.text))
    assert edited.bot.bag_start is None                             # type: ignore[union-attr]


def test_an_old_row_without_a_start_carries_on_as_before(monkeypatch: pytest.MonkeyPatch) -> None:
    first = a_run()
    row = {k: v for k, v in saved_row(first, monkeypatch).items() if k != "bag_start"}
    again = a_run()
    again.resume_row = row
    again._take_place(S.Runner(as_bot(SimpleNamespace(kills=0)), again.text))
    assert again.bot.bag_start is None and again.resume_row is row  # type: ignore[union-attr]


@pytest.mark.parametrize("damaged", [
    "text", ["#101", 40], {"101": 40}, {"#101": -1}, {"#101": True}, {"#101": 4.5}, {"#101": "40"},
    {"#101": 40, "oops": 1}, {"#0": 3}, {"#-1": 3}, {"n:": 3}, {"#101": 40, "n:wolf": None}, {"x:wolf": 3},
    {"#\u00b2": 1}, {"#\u2460": 1}, {"#\u0661\u0662": 1}, {"#12x": 1}, {"#": 1}, {"# 12": 1}, {"#1 2": 1}, {"#+5": 1},
])
def test_a_damaged_start_in_a_row_is_dropped_whole(damaged: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """One entry lost would read as "none of it at the start": the whole stock counted as picked up."""
    assert resume.bag_from_row(damaged) is None
    again = a_run()
    again.resume_row = dict(saved_row(a_run(), monkeypatch), bag_start=damaged)
    again._take_place(S.Runner(as_bot(SimpleNamespace(kills=0)), again.text))
    assert again.bot.bag_start is None                              # type: ignore[union-attr]


def test_a_start_by_name_is_taken_back_only_by_a_game_that_names(monkeypatch: pytest.MonkeyPatch) -> None:
    """The agent was changed between the two parts: names would find none of the numbers."""
    row = dict(saved_row(a_run(), monkeypatch), bag_start={"n:wolf fur": 10})
    numbered = a_run()
    numbered.resume_row = row
    numbered._take_place(S.Runner(as_bot(SimpleNamespace(kills=0)), numbered.text))
    assert numbered.bot.bag_start is None                           # type: ignore[union-attr]
    named = a_run()
    named.bot.agent_version = 6                                     # type: ignore[union-attr]
    named.resume_row = row
    named._take_place(S.Runner(as_bot(SimpleNamespace(kills=0)), named.text))
    assert named.bot.bag_start == {"wolf fur": 10}                  # type: ignore[union-attr]


def test_the_start_is_kept_only_when_the_new_run_has_none_yet(monkeypatch: pytest.MonkeyPatch) -> None:
    row = dict(saved_row(a_run(), monkeypatch), bag_start={"#101": 40})
    again = a_run()
    again.bot.bag_start = {MILKFISH: 3}                             # type: ignore[union-attr]
    again.resume_row = row
    again._take_place(S.Runner(as_bot(SimpleNamespace(kills=0)), again.text))
    assert again.bot.bag_start == {MILKFISH: 3}                     # type: ignore[union-attr]


def test_empty_start_comes_back_as_an_empty_start() -> None:
    assert resume.bag_from_row({}) == {} and resume.bag_from_row(None) is None
    assert resume.bag_from_row(resume.bag_to_row({MILKFISH: 4, "wolf fur": 2})) == {MILKFISH: 4, "wolf fur": 2}


def test_a_row_with_a_key_nobody_knows_still_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    """An older program reads only the keys it knows: a row written with this one still resumes."""
    row = saved_row(a_run(), monkeypatch)
    assert resume.item_of(row) == ("plan", "Night")
    assert resume.pending() and resume.pending()[0][1]["text"] == row["text"]


def test_a_run_lost_before_its_first_save_carries_the_start() -> None:
    pytest.importorskip("wx")
    from unclefarmer.gui.mainparts import carryon
    run = a_run()
    run.bot.bag_start = {MILKFISH: 40}                              # type: ignore[union-attr]
    row = carryon._row_of(run, "Hero--S1--1", ("plan", "Night"))
    assert row["bag_start"] == {"#101": 40}
    resume.save("Hero--S1--1", dict(row, bag_start={"#101": 1}, text=resume.fingerprint(run.text)))
    run.bot.bag_start = {MILKFISH: 40, GRASS_CARP: 2}               # type: ignore[union-attr]
    newer = carryon._row_of(run, "Hero--S1--1", ("plan", "Night"))
    assert newer["bag_start"] == {"#101": 40, "#102": 2}            # the bag the bot holds is newer than the saved one


def test_a_row_of_another_character_is_not_used() -> None:
    pytest.importorskip("wx")
    from unclefarmer.gui.mainparts import carryon
    resume.save("Bob--S1--2", {"item": "plan:Night", "text": "x", "bag_start": {"#101": 99}})
    run = a_run()                                                   # Hero's run, no start of its own yet
    row = carryon._row_of(run, "Hero--S1--1", ("plan", "Night"))
    assert "bag_start" not in row


def test_a_chain_s_gathering_keeps_its_start_through_a_lost_game() -> None:
    """A Gathering run of a character chain keeps no place - but it is carried on up to three times a
    day, and each time what it gathered before is still its own."""
    pytest.importorskip("wx")
    from unclefarmer.gui.mainparts import carryon
    lost = a_run(kind=chain.GATHERING[0])
    lost.title, lost.in_chain = chain.GATHERING[1], True
    assert lost.chain_gathering() and not lost.keeps_place()
    lost.bot.bag_start = {MILKFISH: 40}                             # type: ignore[union-attr]
    row = carryon._bag_of(lost)
    assert row == {"bag_start": {"#101": 40}}
    again = a_run(kind=chain.GATHERING[0])
    again.title, again.in_chain = chain.GATHERING[1], True
    again.resume_row = row
    again._take_place(S.Runner(as_bot(SimpleNamespace(kills=0)), again.text))
    assert again.bot.bag_start == {MILKFISH: 40}                    # type: ignore[union-attr]
    fresh = a_run(kind=chain.GATHERING[0])
    assert carryon._bag_of(fresh) == {}                             # a run that has no start gives none


def test_a_tool_that_is_not_the_chain_s_gathering_takes_no_start() -> None:
    lone = a_run(kind="tool")
    lone.title = "gather"                                           # (the Gathering window's own run: no chain)
    lone.resume_row = {"bag_start": {"#101": 40}}
    lone._take_place(S.Runner(as_bot(SimpleNamespace(kills=0)), lone.text))
    assert lone.bot.bag_start is None                               # type: ignore[union-attr]


def test_a_new_run_starts_with_no_start_and_the_leftover_is_its_own_before() -> None:
    """Several runs a day: each has its own start, so what the morning's run left unsold is "before" the evening's."""
    morning = started([row(MILKFISH, "Milkfish", 0)])
    morning.rows = [row(MILKFISH, "Milkfish", 12)]                  # twelve gathered, never sold
    assert town.run_gains(as_bot(morning)) == {"milkfish": 12}
    evening = started(morning.rows)
    assert evening.bag_start == {MILKFISH: 12} and town.run_gains(as_bot(evening)) == {}


def over_run(**bot: Any) -> Run:
    """A run whose script's own lines are over (the place is in on_stop: resume.ON_STOP): what its next save writes."""
    run = a_run(**bot)
    runner = S.Runner(as_bot(SimpleNamespace(kills=0, minutes=lambda: 0.0)), run.text)
    runner.ending, runner.ending_done = {"why": "end", "farmed": True, "upto": 1}, True
    run.script = runner
    return run


def test_a_place_kept_inside_on_stop_carries_the_start_of_the_bag() -> None:
    """Rows saved once the script's own lines are over are saved by the same save_place: they keep the start too."""
    run = over_run()
    run.bot.bag_start = {MILKFISH: 40, WOLF_FUR + 1: 4}             # type: ignore[union-attr]
    run.save_place()
    saved = resume.get(run.profile)
    assert saved is not None and resume.on_stop_cause(saved) is not None
    assert saved["bag_start"] == {"#101": 40, "#402": 4}
    again = a_run()
    again.resume_row = saved
    again._take_place(S.Runner(as_bot(SimpleNamespace(kills=0)), again.text))
    assert again.carried_in_on_stop and again.bot.bag_start == {MILKFISH: 40, WOLF_FUR + 1: 4}   # type: ignore[union-attr]


def test_a_place_kept_inside_on_stop_before_any_farm_carries_none() -> None:
    run = over_run()
    run.save_place()
    saved = resume.get(run.profile)
    assert saved is not None and resume.on_stop_cause(saved) is not None and "bag_start" not in saved


def test_a_game_lost_inside_on_stop_opens_again_with_the_marked_row_and_the_start() -> None:
    """The window's revive: the saved marked row, with the bag the run holds now (it may be newer: purchases)."""
    pytest.importorskip("wx")
    from unclefarmer.gui.mainparts import carryon
    run = over_run()
    run.bot.bag_start = {MILKFISH: 40}                              # type: ignore[union-attr]
    run.save_place()
    run.bot.bag_start = {MILKFISH: 40, GRASS_CARP: 2}               # type: ignore[union-attr]
    row = carryon._row_of(run, "Hero--S1--1", ("plan", "Night"))
    assert resume.on_stop_cause(row) is not None and row["bag_start"] == {"#101": 40, "#102": 2}


def test_a_stop_taken_for_a_lost_game_goes_back_to_the_body_place_with_the_start_known_now() -> None:
    """The body place was saved before the run's first farm told its start: the place put back has it."""
    run = a_run()
    run.script = S.Runner(as_bot(SimpleNamespace(kills=0)), run.text)
    run.script.ending = {"why": "stopped", "farmed": True}
    run.symptom = True
    run.body_row = {"item": "plan:Night", "text": resume.fingerprint(run.text), "path": [{"i": 1}], "day": "2026-12-22"}
    run.bot.bag_start = {MILKFISH: 40}                              # type: ignore[union-attr]
    run._body_place_back()
    saved = resume.get(run.profile)
    assert saved is not None and saved["path"] == [{"i": 1}] and saved["bag_start"] == {"#101": 40}
    quiet_run = a_run()                                             # no start known: nothing added, nothing lost
    quiet_run.script = run.script
    quiet_run.symptom = True
    quiet_run.body_row = {"item": "plan:Night", "text": "x", "path": [{"i": 1}], "day": "2026-12-22"}
    quiet_run._body_place_back()
    again = resume.get(quiet_run.profile)
    assert again is not None and "bag_start" not in again


# ================================================================ saved profiles: the box is off until ticked
MARK = "only_this_run_unticked"          # a profile holding it has been looked at once: its box is the player's


@pytest.fixture
def saved_profiles(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(paths, "PROFILES", str(tmp_path))
    return tmp_path


def put_file(path: Path, data: dict[str, Any]) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def on_file(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def box_of(character: str) -> bool:
    return settings.load_profile(character)["only_this_run"]


def tick(character: str, ticked: bool = True) -> None:
    """What the Advanced window and then the character window's Save do."""
    p = settings.load_profile(character)
    p["only_this_run"] = ticked
    settings.save_profile(character, p)


def test_a_new_character_has_the_box_off(saved_profiles: Path) -> None:
    assert settings.PROFILE_DEFAULTS["only_this_run"] is False and settings.Profile().only_this_run is False
    p = settings.load_profile("Hero")
    assert p["only_this_run"] is False
    settings.save_profile("Hero", p)
    assert on_file(saved_profiles / "Hero.json")["only_this_run"] is False
    assert on_file(saved_profiles / "Hero.json")[MARK] is True


@pytest.mark.parametrize("saved", [None, True, False, 1, "yes"])
def test_a_profile_saved_before_is_unticked(saved: object, saved_profiles: Path) -> None:
    """A profile holds every value it was saved with, the old default too: a ticked box in one is no
    choice of the player's (the box did nothing then), and it is unticked."""
    old: dict[str, Any] = {"chase_range": 25} if saved is None else {"chase_range": 25, "only_this_run": saved}
    path = put_file(saved_profiles / "Hero.json", old)
    p = settings.load_profile("Hero")
    assert p["only_this_run"] is False and p["chase_range"] == 25
    settings.save_profile("Hero", p)
    assert on_file(path)["only_this_run"] is False and on_file(path)[MARK] is True
    assert on_file(path)["chase_range"] == 25 and box_of("Hero") is False


def test_a_box_ticked_afterwards_stays_ticked(saved_profiles: Path) -> None:
    path = put_file(saved_profiles / "Hero.json", {"only_this_run": True})
    tick("Hero")
    for _again in range(3):
        assert box_of("Hero") is True
        settings.save_profile("Hero", settings.load_profile("Hero"))
    assert on_file(path)["only_this_run"] is True and on_file(path)[MARK] is True
    tick("Hero", False)
    assert box_of("Hero") is False and on_file(path)["only_this_run"] is False


def test_a_run_that_saves_something_else_leaves_the_tick_made_meanwhile(saved_profiles: Path) -> None:
    """A run holds the profile as it read it (the box off); the player ticks the box in the window
    while it goes on; what the run then saves (its hearthstone square) doesn't untick it."""
    path = put_file(saved_profiles / "Hero.json", {"only_this_run": True})
    run = settings.load_profile("Hero")
    tick("Hero")
    run["hearth_home"] = "Town"
    settings.save_profile("Hero", run)
    assert on_file(path)["only_this_run"] is True and on_file(path)["hearth_home"] == "Town"


def test_an_old_name_only_profile_is_unticked_for_its_character_and_left_as_it_was(saved_profiles: Path) -> None:
    legacy = put_file(saved_profiles / "Hero.json", {"only_this_run": True, "chase_range": 25})
    key = settings.character_profile("Hero", 7, "S1")
    assert box_of(key) is False
    tick(key)
    assert box_of(key) is True and settings.load_profile(key)["chase_range"] == 25
    assert on_file(legacy) == {"only_this_run": True, "chase_range": 25}


def test_an_exported_tick_is_kept_and_an_old_default_is_not(saved_profiles: Path) -> None:
    put_file(saved_profiles / "Hero.json", {"only_this_run": True})
    out = str(saved_profiles / "out" / "hero.unclefarmer-profile.json")
    os.mkdir(saved_profiles / "out")
    for ticked in (False, True):
        if ticked:
            tick("Hero")
        settings.export_profile("Hero", out)
        _name, imported = settings.read_profile_export(out)
        assert imported["only_this_run"] is ticked and imported[MARK] is True
        tick("Bob", not ticked)                             # an import replaces the destination's choice
        settings.import_profile("Bob", imported)
        assert box_of("Bob") is ticked


@pytest.mark.parametrize("envelope", [False, True])
def test_a_file_exported_before_comes_in_unticked(envelope: bool, saved_profiles: Path) -> None:
    """A profile file or an export from before holds the old default: it imports unticked, over a
    destination that had the box ticked too."""
    data: dict[str, Any] = {"attack_keys": ["j"], "hp_key": "auto", "sheet_every": 600, "only_this_run": True}
    if envelope:
        data = {"format": settings.PROFILE_EXPORT_FORMAT, "version": settings.PROFILE_EXPORT_VERSION,
                "character": "Hero", "settings": data}
    os.mkdir(saved_profiles / "in")
    path = put_file(saved_profiles / "in" / "hero.unclefarmer-profile.json", data)
    _name, imported = settings.read_profile_export(str(path))
    assert imported["only_this_run"] is False and imported[MARK] is True
    tick("Bob")
    settings.import_profile("Bob", imported)
    assert box_of("Bob") is False


def test_the_advanced_window_shows_the_box_as_the_profile_has_it(saved_profiles: Path) -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui.profile import AdvancedDialog

    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    put_file(saved_profiles / "Hero.json", {"only_this_run": True})
    try:
        for ticked in (False, True):
            if ticked:
                tick("Hero")
            dialog = AdvancedDialog(frame, "Hero", settings.load_profile("Hero"))
            try:
                assert dialog.only_this_run.GetValue() is ticked
            finally:
                dialog.Destroy()
    finally:
        frame.Destroy()
        app.Yield()


def test_copying_from_another_character_does_not_bring_its_box() -> None:
    theirs = dict(settings.PROFILE_DEFAULTS, only_this_run=True)
    for part in (bagcopy.full_settings(theirs), profilecopy.fighting(theirs, True), profilecopy.team(theirs)):
        assert part and "only_this_run" not in part


@pytest.mark.parametrize("ticked", [False, True])
def test_an_older_version_saving_the_profile_again_changes_nothing(
        ticked: bool, saved_profiles: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A published version without this step keeps the mark, as it keeps any key it doesn't know."""
    path = put_file(saved_profiles / "Hero.json", {"only_this_run": True})
    tick("Hero", ticked)

    def adds_the_mark(step: Callable[[dict[str, Any]], None]) -> bool:
        p: dict[str, Any] = {}
        step(p)
        return MARK in p
    with monkeypatch.context() as older:
        older.setattr(settings, "UPGRADES", [s for s in settings.UPGRADES if not adds_the_mark(s)])
        p = settings.load_profile("Hero")
        assert p["only_this_run"] is ticked
        p["chase_range"] = 31
        settings.save_profile("Hero", p)
    assert on_file(path)[MARK] is True and on_file(path)["only_this_run"] is ticked
    assert box_of("Hero") is ticked and settings.load_profile("Hero")["chase_range"] == 31


def test_the_planner_is_given_a_function_by_the_bag_trip_and_the_throw(monkeypatch: pytest.MonkeyPatch) -> None:
    """Neither a bag trip nor the throwing of what the player chose to throw reads the bag again
    (`mem bagfull`) for a limit that no suggestion can use."""
    got: list[Callable[[], Any]] = []

    def plan(p: dict[str, Any], bag: dict[str, int], hot: Any = (), gained: Any = None) -> list[tuple[str, str, int]]:
        got.append(gained)
        return []
    monkeypatch.setattr(bagrules, "plan", plan)
    def nothing_thrown(todo: list[tuple[str, int]]) -> list[tuple[str, int]]:
        return []
    bot = SimpleNamespace(p={"scan": {}}, bag_rows=lambda: [{"name": "Rock", "count": 2}], throw_items=nothing_thrown)
    BagMixin.throw_by_rules(as_bot(bot))
    assert len(got) == 1 and callable(got[0])
