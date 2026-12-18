"""Keep protects: whatever the bag manager shows under Keep is never sold to a collection buyer, with or
without a choice; only a listed Sell goes. Two supply rows for one item make one top-up. Replace in a list
copy sends an item only here back to Keep."""

from __future__ import annotations

from typing import Any

from conftest import as_bot
from test_town import TownBot
from unclefarmer.engine import bagcopy, bagrules, town

ROWS = [(10, "Milkfish", 0), (6, "Blue Crab", 0), (4, "Lobster", 0), (3, "Strange Bark", 0)]


def test_an_item_with_no_choice_is_shown_under_keep_and_not_sold() -> None:
    assert bagrules.rule({}, "Milkfish")["action"] == "keep" and not bagrules.rule({}, "Milkfish")["chosen"]
    assert town.collection_left({}, ROWS) == []
    assert town.collection_left({"bag_rules": {}}, ROWS) == []


def test_a_chosen_keep_is_not_sold_either() -> None:
    p: dict[str, Any] = {"bag_rules": {"milkfish": {"action": "keep", "keep": 3}}}
    assert town.collection_left(p, ROWS[:1]) == []


def test_only_a_listed_sell_goes_and_never_below_what_is_left_in_the_bag() -> None:
    p: dict[str, Any] = {"bag_rules": {"milkfish": {"action": "sell", "keep": 4}, "lobster": {"action": "sell", "keep": 0},
                                       "blue crab": {"action": "sell", "keep": 6}}}
    assert town.collection_left(p, ROWS[:3]) == [("Milkfish", 6), ("Lobster", 4)]


def test_a_name_in_any_case_and_an_empty_row_list() -> None:
    p: dict[str, Any] = {"bag_rules": {"milkfish": {"action": "sell", "keep": 0}}}
    assert town.collection_left(p, [(2, "MILKFISH", 0)]) == [("MILKFISH", 2)]
    assert town.collection_left(p, []) == []


def test_a_bare_sale_with_nothing_listed_goes_nowhere() -> None:
    b = TownBot(bag=[{"name": "Milkfish", "count": 4}, {"name": "Arnebia", "count": 1}])
    assert town._collection_kinds(as_bot(b)) == ()         # pyright: ignore[reportPrivateUsage]
    assert town.sell_collection(as_bot(b), None) == 0


def test_the_plan_of_a_bag_trip_never_touches_keep() -> None:
    p: dict[str, Any] = {"bag_rules": {"milkfish": {"action": "keep", "keep": 0}}}
    assert bagrules.plan(p, {"Milkfish": 9, "Lobster": 3}) == []


def test_two_rows_for_one_item_top_up_once_and_the_first_rules() -> None:
    b = TownBot(bag=[{"name": "Large Red Potion", "count": 10}])
    one = {"item": "Large Red Potion", "min": 30, "stock": 200, "source": "storage", "on": True}
    two = {"item": "large red potion ", "min": 30, "stock": 50, "source": "tell", "on": True}
    got = town.needs(as_bot(b), [one, two])
    assert [(r["source"], w) for r, _h, w in got] == [("storage", 200)]
    got = town.needs(as_bot(b), [one, two], True)
    assert len(got) == 1


def test_an_off_first_row_does_not_hide_the_second() -> None:
    b = TownBot(bag=[{"name": "Large Red Potion", "count": 10}])
    off = {"item": "Large Red Potion", "min": 30, "stock": 200, "source": "storage", "on": False}
    on = {"item": "Large Red Potion", "min": 30, "stock": 50, "source": "buy", "on": True}
    assert [w for _r, _h, w in town.needs(as_bot(b), [off, on])] == [50]


def test_replace_sends_an_item_only_here_back_to_keep_and_never_removes_a_keep() -> None:
    mine = {"milkfish": {"action": "sell", "keep": 0}, "stone": {"action": "keep", "keep": 0}}
    out, _added, _same = bagcopy.copy_rules(mine, {"lobster": {"action": "sell", "keep": 0}}, ["sell"], replace=True)
    assert "milkfish" not in out and bagrules.rule({"bag_rules": out}, "milkfish")["action"] == "keep"
    assert out["stone"] == {"action": "keep", "keep": 0}
