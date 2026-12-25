# pyright: reportPrivateUsage=false
"""The supply restock keeps the arnebia reserve (profile gem_keep_arnebia, the number the tools read).

What a potion purchase may spend is the arnebia above the reserve: the trip is made only when that pays
for one piece, the number bought is cut to what it pays for (a partial purchase, never all or nothing),
and when the reserve is what stops a purchase the bot says so - aloud, once a run for an item (every
time for an explicit "Restock now"), and in the log. Whether the run then stops for lack of potions is
the existing "Stop when the potions run out" option's decision. Food, toolboxes, pliers and the
Hearthstone are not potions: they are bought as before (town.reserve_covers is the one place that says).

The prices are the game data's (a Large Red or Blue Potion 450 arnebia, a Pet Small Red Potion 120);
the shop is a stand-in that takes the arnebia and hands the potions over."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import pytest
from conftest import as_bot, returning, stand_in

from test_health import H
from test_town import TownBot
from unclefarmer import knowledge, settings, stats
from unclefarmer.engine import bagrules, dungeon, script, town
from unclefarmer.engine.bot import Bot, Stopped
from unclefarmer.engine.transactions import InventoryTransaction

LARGE, BLUE, PET_SMALL = "Large Red Potion", "Large Blue Potion", "Pet Small Red Potion"
PRICE = {LARGE: 450, BLUE: 450, PET_SMALL: 120}
SHOP = (1041, "Apothecary", 180.0, 220.0)
RESERVE = 20000

# "fill up to 200 when 200 or fewer": the one row of a trip that buys the whole difference
FULL = {"item": LARGE, "min": 200, "stock": 200, "source": "buy", "on": True}
# the farm's own: a trip when down to 30, filled to 200
RULE = {"item": LARGE, "min": 30, "stock": 200, "source": "buy", "on": True}


class Shopper(TownBot):
    """A character in a town with one potion shop. What it buys comes out of its arnebia."""
    restocking = False

    def __init__(self, arnebia: int | None, potions: int = 10, reserve: int = RESERVE, **profile: Any) -> None:
        bag: list[dict[str, Any]] = [{"name": LARGE, "count": potions}]
        if arnebia is not None:
            bag.append({"name": "Arnebia", "count": arnebia})
        super().__init__(bag=bag, profile={"gem_keep_arnebia": reserve, **profile})
        self.shops: list[town.Npc] = [SHOP]
        self.orders: list[tuple[str, int]] = []         # what the shop was asked for
        self.visits: list[Any] = []                     # the walks to a shop
        self.fares: list[int] = []                      # what the k-th walk costs on the way
        self.silent: set[int] = set()                   # the walks (0, 1, ...) whose NPC doesn't answer
        self.price = dict(PRICE)
        self.storehouse: dict[str, int] = {}
        self.unreadable = 0                             # the next reads of the bag that are errors

    def bag_rows(self) -> list[dict[str, Any]]:
        if self.unreadable > 0:
            self.unreadable -= 1
            self.bag_unread = True
            return []
        self.bag_unread = False
        return super().bag_rows()

    def restock_now(self, start: bool = False) -> bool:
        return Bot.restock_now(as_bot(self), start)

    def arnebia(self) -> int:
        return town.counts(as_bot(self)).get("arnebia", 0)

    def potions(self) -> int:
        return town.counts(as_bot(self)).get(LARGE.lower(), 0)

    # ---- the stand-ins town.py talks to
    def visit(self, b: Any, role: str | None, name: str | None = None,
              candidates: Sequence[town.Npc] | None = None) -> str:
        k = len(self.visits)
        self.visits.append(candidates)
        if k < len(self.fares):
            self.remove("Arnebia", self.fares[k])
        if self.stop_event.is_set() or k in self.silent:
            raise Stopped("no answer", final=False)
        return "Apothecary"

    def purchase(self, b: Any, pattern: str, quantity: int | None = None) -> bool:
        assert quantity is not None
        item = next(i for i in self.price if town.item_pattern(i) == pattern)
        self.orders.append((item, quantity))
        self.add(item, quantity)
        self.remove("Arnebia", quantity * self.price[item])
        return True

    def withdraw(self, b: Any, item: str, n: int, *, stock: int | None = None) -> int:
        took = min(n, self.storehouse.get(item, 0))
        self.storehouse[item] = self.storehouse.get(item, 0) - took
        self.add(item, took)
        return took


def stage(monkeypatch: pytest.MonkeyPatch, shopper: Shopper) -> Shopper:
    """The shop, its menu and the storehouse of a town, all stood in."""
    def nearest(b: Bot, role: str | None, candidates: Sequence[town.Npc] | None = None,
                back_to: town.Place | None = None) -> town.Npc | None:
        return candidates[0] if candidates else None

    def menu(b: Bot, item: str) -> str:
        return town.LISTED
    monkeypatch.setattr(town, "shops_for", stand_in(town.shops_for, lambda item: list(shopper.shops)))
    monkeypatch.setattr(town, "nearest", stand_in(town.nearest, nearest))
    monkeypatch.setattr(town, "visit", stand_in(town.visit, shopper.visit))
    monkeypatch.setattr(town.menus, "pick", stand_in(town.menus.pick, returning(None)))
    monkeypatch.setattr(town, "_buy_menu", stand_in(town._buy_menu, menu))
    monkeypatch.setattr(town, "pick", stand_in(town.pick, shopper.purchase))
    monkeypatch.setattr(town, "withdraw", stand_in(town.withdraw, shopper.withdraw))
    monkeypatch.setattr(town, "restock_town", stand_in(town.restock_town, returning(1041)))
    return shopper


def reserve_lines(lines: list[str]) -> list[str]:
    return [line for line in lines if "reserve" in line]


def said(b: TownBot, text: str) -> int:
    return sum(text in line for line in b.spoken)


def logged(b: TownBot, text: str) -> int:
    return sum(text in line for line in b.lines)


@pytest.fixture
def shop(monkeypatch: pytest.MonkeyPatch) -> Callable[..., Shopper]:
    def make(arnebia: int | None, **kw: Any) -> Shopper:
        return stage(monkeypatch, Shopper(arnebia, **kw))
    return make


# ====================================================================================== the arithmetic
def test_a_reserve_of_0_changes_nothing(shop: Callable[..., Shopper]) -> None:
    """The player who sets it to 0 buys as before: the trip when the arnebia pays for a piece, the
    quantity capped by the arnebia alone, the same messages."""
    b = shop(450, reserve=0)
    assert town.possible(as_bot(b), RULE, []) is True
    assert town.restock(as_bot(b), [FULL]) is True
    assert b.orders == [(LARGE, 1)] and b.arnebia() == 0
    assert logged(b, "that is what 450 arnebia pays for at 450 each") == 1
    assert not reserve_lines(b.lines)


def test_the_spare_pays_exactly_for_what_is_asked(shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 450 * 190)
    assert town.restock(as_bot(b), [FULL]) is True
    assert b.orders == [(LARGE, 190)] and b.arnebia() == RESERVE
    assert not reserve_lines(b.lines)


def test_one_short_buys_one_less_says_it_in_the_log_and_gives_the_cause_in_the_short_line(
        shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 450 * 190 - 1)
    town.restock(as_bot(b), [FULL])
    assert b.orders == [(LARGE, 189)] and b.arnebia() == RESERVE + 449
    assert logged(b, "buying 189 Large Red Potion, not 190: the rest would use the arnebia reserve (20000 kept)") == 1
    assert said(b, "the rest would use") == 0                         # (the cut itself is for the log)
    # what a player hears next carries the cause
    assert said(b, "still short after restocking: Large Red Potion 199 (the arnebia reserve limited the purchase)") == 1


def test_not_enough_spare_buys_nothing_makes_no_trip_and_says_so(shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 449)                       # the arnebia for a piece, but not above the reserve
    assert town.restock(as_bot(b), [RULE]) is False
    assert b.visits == [] and b.orders == []
    assert said(b, "not restocking Large Red Potion: the arnebia reserve would be used "
                   "(20449 arnebia in the bag, 20000 kept, 450 each)") == 1
    assert b.__dict__.get("restock_failed") in ({}, None)             # nothing was tried: nothing to be blocked


def test_a_reserve_above_the_balance_makes_no_trip_and_says_so_once(shop: Callable[..., Shopper]) -> None:
    b = shop(5000, reserve=100000)
    for _look in range(5):                        # the farm loop's looks, 30 seconds apart
        assert town.restock(as_bot(b), [RULE]) is False
        b.clock.advance(30)
    assert b.visits == [] and b.orders == []
    assert said(b, "not restocking") == 1 and logged(b, "not restocking") == 1


def test_money_under_one_price_keeps_its_own_message(shop: Callable[..., Shopper]) -> None:
    b = shop(100)
    why: list[str] = []
    assert town.possible(as_bot(b), RULE, why) is False
    assert not isinstance(why[0], town.ReserveWhy)
    town.restock(as_bot(b), [RULE])
    assert said(b, "not enough arnebia to buy Large Red Potion: 450 each, 100 in the bag") == 1
    assert not reserve_lines(b.spoken)            # not the reserve's doing: no word of it, no hint


# ================================================================== unknown, unreadable, no arnebia row
def test_a_bag_with_no_arnebia_row_is_not_known_to_be_broke_at_either_gate(shop: Callable[..., Shopper]) -> None:
    """The reserve changes nothing there: the trip is made as before and the shop takes no order from
    a character with no money. (One rule for both gates; the same as the tools' 'not known to be broke'.)"""
    b = shop(None)
    assert town.possible(as_bot(b), RULE, []) is True
    assert town._affordable_quantity(as_bot(b), LARGE, 10, {}, RESERVE) == 10
    assert town.restock(as_bot(b), [FULL], start=True) is True
    assert b.visits and not reserve_lines(b.lines)


def test_a_bag_read_with_a_failed_first_try_is_read_again(shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 450 * 3)
    b.unreadable = 1                              # the game sends no bag once, then does
    assert town.buy(as_bot(b), LARGE, 190, keep=RESERVE) == 3
    assert b.orders == [(LARGE, 3)]


def test_an_unreadable_bag_buys_nothing_and_the_next_try_is_not_blocked(
        monkeypatch: pytest.MonkeyPatch, shop: Callable[..., Shopper]) -> None:
    """The reserve can't be kept without knowing the arnebia: no purchase, said, no walk. And a bag the game
    didn't send is no trip that was of no use: the item is not blocked (restock_failed) afterwards."""
    b = shop(RESERVE + 450 * 3)
    real = InventoryTransaction.begin

    def nothing_sent(cls: Any, bot: Any) -> InventoryTransaction:
        return InventoryTransaction({}, unread=True)
    monkeypatch.setattr(InventoryTransaction, "begin", classmethod(nothing_sent))
    assert town.restock(as_bot(b), [RULE]) is True
    assert b.orders == [] and b.visits == []
    assert said(b, "Large Red Potion not bought: your arnebia couldn't be read, so the reserve can't be kept") == 1
    assert b.__dict__.get("restock_failed") in ({}, None) and b.__dict__["restock_unread"] is False
    monkeypatch.setattr(InventoryTransaction, "begin", real)
    b.clock.advance(30)
    assert town.restock(as_bot(b), [RULE]) is True and b.orders == [(LARGE, 3)]


def test_an_unreadable_bag_at_the_shop_says_unreadable_not_no_arnebia(
        monkeypatch: pytest.MonkeyPatch, shop: Callable[..., Shopper]) -> None:
    """Restock now: the bag read before the walk is fine, the one at the shop is not (three tries), and the
    count that follows reads fine again. The message is about the reading, not '0 arnebia in the bag'."""
    b = shop(RESERVE + 450 * 3)
    real = InventoryTransaction.begin
    calls: list[int] = []

    def flaky(cls: Any, bot: Any) -> InventoryTransaction:
        calls.append(1)
        return InventoryTransaction({}, unread=True) if len(calls) == 2 else real(bot)
    monkeypatch.setattr(InventoryTransaction, "begin", classmethod(flaky))
    assert town.restock(as_bot(b), [FULL], start=True) is True
    assert len(b.visits) == 1 and b.orders == []
    assert said(b, "your arnebia couldn't be read") == 1 and not said(b, "0 arnebia in the bag")
    assert b.__dict__.get("restock_failed") in ({}, None)


def test_an_unread_bag_makes_no_trip_for_a_shop_that_keeps_the_reserve_and_says_so_once(
        shop: Callable[..., Shopper]) -> None:
    """The game sends no bag at the farm loop's look: what is above the reserve is unknown, so no trip is made
    (not an empty trip said aloud every 30 seconds), and the item is not blocked: the next look reads again."""
    b = shop(RESERVE + 450 * 3)
    b.unreadable = 10_000
    why: list[str] = []
    assert town.possible(as_bot(b), RULE, why) is False
    assert isinstance(why[0], town.UnreadWhy) and not isinstance(why[0], town.ReserveWhy)
    for _look in range(3):
        assert town.restock(as_bot(b), [RULE]) is False
        b.clock.advance(30)
    assert b.visits == [] and b.orders == []
    assert said(b, "not restocking Large Red Potion: your arnebia couldn't be read, so the reserve can't be kept") == 1
    assert logged(b, "your arnebia couldn't be read") == 1
    assert b.__dict__.get("restock_failed") in ({}, None) and not said(b, "still short")
    b.unreadable = 0                                # the game sends the bag again
    assert town.restock(as_bot(b), [RULE]) is True and b.orders == [(LARGE, 3)]
    assert b.arnebia() == RESERVE


def test_an_unread_bag_says_it_every_time_for_restock_now(shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 450 * 3)
    b.unreadable = 10_000
    for _i in range(2):
        assert town.restock(as_bot(b), [FULL], start=True) is False
    assert said(b, "not restocking Large Red Potion: your arnebia couldn't be read") == 2
    assert said(b, "Restock now: no supplies could be restocked.") == 2
    assert b.visits == [] and b.orders == []


@pytest.mark.parametrize(("row", "reserve"), [
    (dict(FULL, source="both"), RESERVE),        # the storehouse may have some: a trip, and the shop is told at the shop
    (dict(FULL, source="storage"), RESERVE),
    ({"item": "Small Toolbox", "min": 1, "stock": 2, "source": "buy", "on": True}, RESERVE),
    (dict(FULL), 0),                             # no reserve: the unread bag changes nothing, as before
])
def test_an_unread_bag_holds_back_only_the_shop_of_a_potion_that_has_a_reserve(
        shop: Callable[..., Shopper], row: dict[str, Any], reserve: int) -> None:
    b = shop(RESERVE + 450 * 3, reserve=reserve)
    b.unreadable = 10_000
    why: list[str] = []
    assert town.possible(as_bot(b), row, why) is True and why == []


def test_a_bag_the_game_did_not_send_is_no_reason_to_count_the_potions_as_out() -> None:
    """The potion watch stops the run when a restock can't bring potions: a bag that wasn't sent says nothing of that."""
    class Unread(Watcher):
        def bag_rows(self) -> list[dict[str, Any]]:
            self.bag_unread = True
            return []
    h = Unread(RESERVE + 100)
    assert town.brings_potions(as_bot(h), "hp") is True
    h.look(3)
    assert h._potions_stopped is False and h.spoken == []
    assert town.brings_potions(as_bot(Watcher(RESERVE + 100)), "hp") is False       # the same bag, read: held back


def test_an_item_with_no_known_price_is_refused_at_or_under_the_reserve_and_bought_as_asked_above(
        monkeypatch: pytest.MonkeyPatch, shop: Callable[..., Shopper]) -> None:
    """Without a price the number can't be capped: the one thing known is whether anything is above the reserve."""
    b = shop(RESERVE)
    monkeypatch.setattr(knowledge, "unit_price", stand_in(knowledge.unit_price, returning(None)))
    assert town._affordable_quantity(as_bot(b), "Mystery Potion", 10, {"arnebia": RESERVE}, RESERVE) == 0
    assert said(b, "Mystery Potion not bought: the arnebia reserve would be used (20000 arnebia in the bag") == 1
    assert town._affordable_quantity(as_bot(b), "Mystery Potion", 10, {"arnebia": RESERVE + 1}, RESERVE) == 10


@pytest.mark.parametrize(("value", "read"), [
    (20000, 20000), (0, 0), (35000, 35000), ("5000", 5000), (-5, 0), (2.9, 2), (None, RESERVE), ("many", RESERVE),
    (True, RESERVE), (False, RESERVE), (float("inf"), RESERVE), (float("nan"), RESERVE), ([], RESERVE),
])
def test_the_reserve_is_read_safely(value: Any, read: int) -> None:
    """A hand-edited or damaged value is the default (or 0 for a negative), never an error in the farm loop."""
    b = TownBot(profile={"gem_keep_arnebia": value})
    assert town.arnebia_reserve(as_bot(b)) == read


def test_a_missing_value_and_a_bot_without_a_profile_read_the_default() -> None:
    b = TownBot()
    del b.p["gem_keep_arnebia"]
    assert town.arnebia_reserve(as_bot(b)) == RESERVE
    assert town.arnebia_reserve(as_bot(object())) == RESERVE


def test_the_reserve_is_read_at_each_look_not_remembered(shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 450)
    assert town.possible(as_bot(b), RULE, []) is True
    b.p["gem_keep_arnebia"] = RESERVE + 1                       # a run's own override, such as the transfer's
    assert town.possible(as_bot(b), RULE, []) is False
    b.p["gem_keep_arnebia"] = 0
    assert town.possible(as_bot(b), RULE, []) is True


# ================================================================= several lines, several shops, sources
def test_two_rules_share_one_reserve_and_the_one_about_to_run_out_is_served_first(
        shop: Callable[..., Shopper]) -> None:
    """The pet's potion (a top-up, listed first) must not spend what the red potion at its minimum needs."""
    b = shop(RESERVE + 450 + 240, potions=30)
    b.add(PET_SMALL, 50)
    pet = {"item": PET_SMALL, "min": 5, "stock": 100, "source": "buy", "on": True}
    assert town.restock(as_bot(b), [pet, RULE]) is True
    assert b.orders == [(LARGE, 1), (PET_SMALL, 2)]
    assert b.arnebia() == RESERVE and not reserve_lines(b.spoken)


def test_two_lines_of_one_item_keep_the_reserve_once(shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 450 * 5, potions=195)
    assert town.restock(as_bot(b), [dict(FULL), dict(FULL)]) is True
    assert b.orders == [(LARGE, 5)] and b.arnebia() == RESERVE


def test_a_storehouse_only_line_ignores_the_reserve(shop: Callable[..., Shopper]) -> None:
    b = shop(100)
    b.storehouse[LARGE] = 500
    assert town.possible(as_bot(b), dict(FULL, source="storage"), []) is True
    assert town.restock(as_bot(b), [dict(FULL, source="storage")]) is True
    assert b.potions() == 200 and not reserve_lines(b.lines)


def test_both_sources_withdraws_then_buys_what_the_reserve_allows(shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 450 * 100)
    b.storehouse[LARGE] = 4
    assert town.restock(as_bot(b), [dict(FULL, source="both")]) is True
    assert b.potions() == 10 + 4 + 100 and b.orders == [(LARGE, 100)] and b.arnebia() == RESERVE
    assert logged(b, "buying 100 Large Red Potion, not 186: the rest would use the arnebia reserve") == 1
    assert said(b, "(the arnebia reserve limited the purchase)") == 1


def test_a_both_line_whose_storehouse_is_known_empty_is_held_by_the_reserve(shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 100)
    b.__dict__["storehouse_lacks"] = {LARGE.lower()}
    why: list[str] = []
    assert town.possible(as_bot(b), dict(FULL, source="both"), why) is False
    assert isinstance(why[0], town.ReserveWhy)


@pytest.mark.parametrize("line", [{"source": "tell"}, {"on": False}])
def test_a_just_tell_me_line_and_an_unticked_one_say_nothing_of_the_reserve(
        shop: Callable[..., Shopper], line: dict[str, Any]) -> None:
    b = shop(RESERVE + 100)
    assert town.restock(as_bot(b), [dict(FULL, **line)]) is False
    assert b.visits == [] and not reserve_lines(b.lines)


def test_a_blocked_purchase_does_not_go_on_to_the_next_shop(shop: Callable[..., Shopper]) -> None:
    """The first shop doesn't answer, and the fare took what was above the reserve: the second shop
    sees the bag as it is, says why it buys nothing, and no third shop is walked to."""
    b = shop(RESERVE + 450 * 3)
    b.shops = [SHOP, (1041, "Second", 1.0, 1.0), (1041, "Third", 2.0, 2.0)]
    b.fares, b.silent = [1500], {0}
    assert town.buy(as_bot(b), LARGE, 190, keep=RESERVE) == 0
    assert len(b.visits) == 2 and b.orders == []
    assert said(b, "Large Red Potion not bought: the arnebia reserve would be used (19850 arnebia in the bag, 20000 kept)") == 1


def test_the_money_is_read_again_at_the_shop(shop: Callable[..., Shopper]) -> None:
    """The farm loop's trip: what the fare cost on the way is not part of what the walk was planned with."""
    b = shop(RESERVE + 450 * 3)
    b.fares = [450]
    assert town.buy(as_bot(b), LARGE, 190, keep=RESERVE) == 2
    assert b.orders == [(LARGE, 2)] and b.arnebia() == RESERVE + 450 * 3 - 450 - 900


def test_a_fare_that_takes_the_spare_ends_in_a_said_refusal_not_a_purchase(shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 1000 + 449)                # Restock now: enough above the reserve when the walk starts
    b.fares = [1000]
    assert town.restock(as_bot(b), [FULL], start=True) is True
    assert b.orders == [] and len(b.visits) == 1
    assert said(b, "Large Red Potion not bought: the arnebia reserve would be used (20449 arnebia in the bag, 20000 kept)") == 1


def test_a_line_whose_spare_an_earlier_line_used_makes_no_walk(shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 450, potions=30)
    b.add(PET_SMALL, 50)
    pet = {"item": PET_SMALL, "min": 5, "stock": 100, "source": "buy", "on": True}
    assert town.restock(as_bot(b), [pet, RULE], start=True) is True
    assert b.orders == [(LARGE, 1)]               # the potion about to run out has the spare, the pet's potion none
    assert len(b.visits) == 1                     # and no walk was made for the pet's
    assert said(b, "Pet Small Red Potion not bought: the arnebia reserve would be used") == 1


# ================================================================================== how often it is said
def test_restock_now_says_why_every_time(shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 100)
    for _i in range(2):
        assert town.restock(as_bot(b), [FULL], start=True) is False
    assert said(b, "not restocking Large Red Potion: the arnebia reserve would be used") == 2
    assert said(b, "Restock now: no supplies could be restocked.") == 2
    assert said(b, "is set in Bag and supplies") == 1                  # where the reserve is set: once a run


def test_the_automatic_restock_says_it_once_and_the_log_keeps_the_later_times(shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 100)
    assert town.restock(as_bot(b), [RULE]) is False
    b.clock.advance(30)
    assert town.restock(as_bot(b), [RULE]) is False
    assert said(b, "not restocking") == 1 and logged(b, "not restocking") == 1      # said once, not at each loop
    b.add("Arnebia", 10000)                                      # the money came: a trip, the line is armed again
    assert town.restock(as_bot(b), [RULE]) is True
    b.remove("Arnebia", b.arnebia() - (RESERVE + 100))           # spent on something else; the potions run down again
    b.remove(LARGE, b.potions() - 20)
    b.clock.advance(town.RESTOCK_RETRY + 1)
    assert town.restock(as_bot(b), [RULE]) is False
    assert logged(b, "not restocking") == 2 and said(b, "not restocking") == 1      # in the log again, not aloud again
    assert said(b, "is set in Bag and supplies") == 1


def test_several_lines_held_by_the_same_reserve_are_one_spoken_line(shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 100)
    rows = [dict(FULL, item=item) for item in (LARGE, BLUE, PET_SMALL)]
    b.add(BLUE, 10)
    b.add(PET_SMALL, 10)
    assert town.restock(as_bot(b), rows, start=True) is False
    grouped = [line for line in b.spoken if line.startswith("not restocking Large Red Potion, Large Blue Potion")]
    assert grouped == ["not restocking Large Red Potion, Large Blue Potion, Pet Small Red Potion: "
                       "the arnebia reserve would be used (20100 arnebia in the bag, 20000 kept)"]
    assert logged(b, "not restocking Large Red Potion: the arnebia reserve would be used") == 1     # each in the log
    assert said(b, "not restocking Large Red Potion: the arnebia reserve") == 0


def test_two_rows_of_one_potion_held_by_the_reserve_are_named_once(shop: Callable[..., Shopper]) -> None:
    """A hand-edited profile (or a dungeon's rules) can list a potion twice, spelt as it likes: one item to say."""
    b = shop(RESERVE + 100)
    assert town.restock(as_bot(b), [dict(FULL), dict(FULL, item="large red potion")], start=True) is False
    assert b.spoken.count("not restocking Large Red Potion: the arnebia reserve would be used "
                          "(20100 arnebia in the bag, 20000 kept, 450 each)") == 1
    assert not [line for line in b.lines if "Large Red Potion, " in line or "potion, " in line]
    assert logged(b, "not restocking") == 1
    assert town._told(as_bot(b)) >= {LARGE.lower()}


def test_a_potion_listed_twice_among_others_is_named_once_in_the_one_spoken_line(shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 100)
    b.add(BLUE, 10)
    b.add(PET_SMALL, 10)
    rows = [dict(FULL), dict(FULL, item=BLUE), dict(FULL, item="LARGE RED POTION"), dict(FULL, item=PET_SMALL)]
    assert town.restock(as_bot(b), rows, start=True) is False
    grouped = [line for line in b.spoken if line.startswith("not restocking Large Red Potion, Large Blue Potion")]
    assert grouped == ["not restocking Large Red Potion, Large Blue Potion, Pet Small Red Potion: "
                       "the arnebia reserve would be used (20100 arnebia in the bag, 20000 kept)"]
    assert logged(b, "not restocking Large Red Potion: the arnebia reserve would be used") == 1     # one each in the log
    assert logged(b, "not restocking Large Blue Potion: the arnebia reserve would be used") == 1


def test_the_urgent_first_order_is_for_a_reserve_the_rows_share_not_for_every_restock(
        shop: Callable[..., Shopper]) -> None:
    """With the reserve at 0 the restock buys as before, in the order of the player's list."""
    pet = {"item": PET_SMALL, "min": 5, "stock": 100, "source": "buy", "on": True}
    for reserve, order in ((RESERVE, [LARGE, PET_SMALL]), (0, [PET_SMALL, LARGE])):
        b = shop(1_000_000, potions=30, reserve=reserve)
        b.add(PET_SMALL, 50)
        assert town.restock(as_bot(b), [pet, RULE]) is True
        assert [item for item, _n in b.orders] == order, reserve


def test_a_trip_for_each_450_earned_is_what_a_character_at_its_reserve_makes(shop: Callable[..., Shopper]) -> None:
    """DOCUMENTED, not decided: no smallest purchase is asked of a trip, so a character that holds its arnebia
    at the reserve goes for one potion each time it has earned the price of one. The alert is not repeated aloud
    at each of these (once a run); it is in the log each time."""
    b = shop(RESERVE + 450, potions=30)
    for _cycle in range(5):
        assert town.restock(as_bot(b), [RULE]) is True              # the arnebia above the reserve: one potion
        b.remove(LARGE, 2)                                          # two drunk: down to the minimum again
        assert town.restock(as_bot(b), [RULE]) is False             # nothing above the reserve yet
        b.add("Arnebia", 450)                                       # earned the price of one more
        b.clock.advance(30)
    assert b.orders == [(LARGE, 1)] * 5
    assert len(b.visits) == 5
    assert said(b, "not restocking") == 1 and logged(b, "not restocking") == 5


# ====================================================================================== what is covered
@pytest.mark.parametrize("item", ["Large Red Potion", "large blue potion", "Pet Large Red Potion", "Super Potion"])
def test_a_potion_keeps_the_reserve(item: str) -> None:
    assert town.reserve_covers(item) is True


@pytest.mark.parametrize("item", ["Pet Rice Roll", "Hearthstone", "Small Toolbox", "Large Plier", "", "Level 1 Topaz Shard"])
def test_the_rest_of_the_restock_is_bought_as_before(item: str) -> None:
    assert town.reserve_covers(item) is False


def test_a_toolbox_and_a_hearthstone_line_are_not_held_by_the_reserve(
        monkeypatch: pytest.MonkeyPatch, shop: Callable[..., Shopper]) -> None:
    b = shop(25000)
    for item in ("Small Toolbox", "Hearthstone"):
        row = {"item": item, "min": 1, "stock": 2, "source": "buy", "on": True}
        assert town.possible(as_bot(b), row, []) is True            # 25 000 pays for one piece: the trip is made
    seen: list[dict[str, Any]] = []

    def buy(b: Bot, item: str, n: int, *, stock: int | None = None, keep: int = 0) -> int:
        seen.append(dict({"keep": keep} if keep else {}, item=item))
        return 0
    monkeypatch.setattr(town, "buy", stand_in(town.buy, buy))
    town._fill(as_bot(b), {"item": "Small Toolbox", "min": 1, "stock": 2, "source": "buy"}, 2)
    town._fill(as_bot(b), {"item": LARGE, "min": 1, "stock": 2, "source": "buy"}, 2)
    assert seen == [{"item": "Small Toolbox"}, {"item": LARGE, "keep": RESERVE}]


# ============================================================ who runs it: scripts, dungeons, the transfer
def test_the_script_buy_command_is_still_an_order_and_its_restock_keeps_the_reserve(
        shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 450 * 3, potions=100)
    script.Runner(as_bot(b), "buy 6 Large Red Potion\n").run()
    assert b.orders == [(LARGE, 6)] and b.arnebia() == RESERVE + 450 * 3 - 2700       # below the reserve: asked for
    b.orders.clear()
    b.p["restock"] = [dict(RULE, min=200, stock=300)]
    script.Runner(as_bot(b), "restock\n").run()
    assert b.orders == [] and said(b, "the arnebia reserve would be used") == 1


class DungeonShopper(Shopper):
    """What a dungeon run's supplies look at."""

    def potion(self, kind: str) -> tuple[str | None, str | None]:
        return {"hp": ("1", LARGE)}.get(kind, (None, None))


def dungeon_cfg(when_short: str, source: str = "buy") -> dict[str, Any]:
    none = {"item": "", "min": 0}
    return dungeon.config({"dungeon": {"when_short": when_short, "source": source, "supplies": {
        "pet_mp": dict(none), "pet_food": dict(none), "mp": dict(none), "hp": {"item": LARGE, "min": 30}}}})


@pytest.mark.parametrize(("source", "alert"), [
    ("buy", "not restocking Large Red Potion: the arnebia reserve would be used"),
    # the storehouse may have some, so a trip is made; the shop is where the reserve says no
    ("both", "Large Red Potion not bought: the arnebia reserve would be used"),
])
def test_a_dungeons_supplies_keep_the_reserve_and_a_short_one_stops_unless_told_to_go(
        monkeypatch: pytest.MonkeyPatch, source: str, alert: str) -> None:
    b = stage(monkeypatch, DungeonShopper(RESERVE + 100, potions=5, mp_use=False, pets=[]))
    with pytest.raises(Stopped, match="not enough supplies for the dungeon"):
        dungeon.get_supplies(as_bot(b), dungeon_cfg("stop", source))
    assert b.orders == [] and said(b, alert) == 1
    assert said(b, "short of supplies for the dungeon: Large Red Potion 5/30") == 1
    assert dungeon.get_supplies(as_bot(b), dungeon_cfg("go", source)) == ["Large Red Potion 5/30"]       # goes anyway
    assert said(b, alert) == 2                                                 # (asked again: said again)
    b.add("Arnebia", 450 * 40)                                                 # with the arnebia for them
    assert dungeon.get_supplies(as_bot(b), dungeon_cfg("stop", source)) == [] and b.potions() == 30


def test_the_dungeon_check_only_never_restocks_so_never_speaks_of_the_reserve(monkeypatch: pytest.MonkeyPatch) -> None:
    b = stage(monkeypatch, DungeonShopper(RESERVE + 100, potions=5, mp_use=False, pets=[]))
    assert dungeon.get_supplies(as_bot(b), dungeon_cfg("stop"), check_only=True) == ["Large Red Potion 5/30"]
    assert b.visits == [] and not reserve_lines(b.lines)


# ============================================================== results: purchases only, only what arrived
def test_the_results_count_only_what_arrived(monkeypatch: pytest.MonkeyPatch, shop: Callable[..., Shopper]) -> None:
    moved: list[tuple[str, str, int]] = []

    def record(bot: Any, how: str, item: str, n: int) -> None:
        moved.append((how, item, n))
    monkeypatch.setattr(stats, "moved", stand_in(stats.moved, record))
    b = shop(RESERVE + 450 * 3 + 20)
    assert town.buy(as_bot(b), LARGE, 190, keep=RESERVE) == 3
    assert moved == [("bought", LARGE, 3)]
    moved.clear()
    b2 = shop(RESERVE + 449)
    assert town.buy(as_bot(b2), LARGE, 190, keep=RESERVE) == 0
    assert moved == []                                     # a refusal buys nothing and counts nothing


def test_a_purchase_that_cost_more_than_the_table_says_is_said(shop: Callable[..., Shopper]) -> None:
    """The reserve was worked out from a table price; the shop's was dearer: said, once, after the purchase."""
    b = shop(RESERVE + 450 * 3)
    b.price[LARGE] = 600
    assert town.buy(as_bot(b), LARGE, 190, keep=RESERVE) == 3
    assert b.arnebia() == RESERVE + 450 * 3 - 1800 < RESERVE
    assert said(b, "Large Red Potion cost more than expected: the arnebia reserve was used (19550 arnebia left, 20000 kept)") == 1


# ============================================================================== stops, room, refusals
def test_a_stop_in_the_middle_is_not_a_reserve_problem(shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 450 * 3)
    b.stop_event.set()
    with pytest.raises(Stopped):
        town.restock(as_bot(b), [RULE])
    assert not reserve_lines(b.spoken) and b.__dict__["restock_unread"] is False and b.__dict__["restock_town"] is None


def test_no_room_says_nothing_about_the_reserve(monkeypatch: pytest.MonkeyPatch, shop: Callable[..., Shopper]) -> None:
    b = shop(RESERVE + 450 * 3)
    assert town._affordable_quantity(as_bot(b), LARGE, 0, {"arnebia": 5}, RESERVE) == 0
    monkeypatch.setattr(town, "_restock_quantity", stand_in(town._restock_quantity, returning(0)))
    assert town.buy(as_bot(b), LARGE, 5, stock=200, keep=RESERVE) == 0
    assert b.orders == [] and not reserve_lines(b.lines)


def test_a_shop_that_takes_no_order_still_leaves_the_next_to_try_with_the_cut_number(
        monkeypatch: pytest.MonkeyPatch, shop: Callable[..., Shopper]) -> None:
    shopper = shop(RESERVE + 450 * 3)
    shopper.shops = [SHOP, (1041, "Second", 1.0, 1.0)]
    answers = iter([town.UNCONFIRMED, town.LISTED])
    seen: list[int] = []

    def order(b: Bot, shop: town.Npc, item: str, n: int) -> str:
        seen.append(n)
        found = next(answers)
        if found == town.LISTED:
            shopper.purchase(b, town.item_pattern(item), n)
        return found
    monkeypatch.setattr(town, "_order", stand_in(town._order, order))
    assert town.buy(as_bot(shopper), LARGE, 190, keep=RESERVE) == 3
    assert seen == [3, 3]


# ================================================================ the transfer's reserve stays its own
def test_the_transfers_reserve_is_a_run_override_that_is_put_back(shop: Callable[..., Shopper]) -> None:
    """settings.set_for_now: what a half of the transfer sets is gone when the half ends (see test_transfer.py)."""
    b = shop(RESERVE)
    back = settings.set_for_now(b.p, {"gem_keep_arnebia": 0})
    assert town.arnebia_reserve(as_bot(b)) == 0
    back()
    assert town.arnebia_reserve(as_bot(b)) == RESERVE


def test_a_reserve_changed_in_the_window_counts_from_the_next_run(shop: Callable[..., Shopper]) -> None:
    """A run keeps the profile it was started with: what the player types in Bag and supplies while it goes
    is saved, and read by the next run (the alert and the field's title say so)."""
    settings.save_profile("Hero", dict(OLD, gem_keep_arnebia=35000))
    running = settings.load_profile("Hero")
    b = shop(RESERVE + 450)
    b.p = running
    editing = settings.load_profile("Hero")           # the window's copy
    editing["gem_keep_arnebia"] = 0
    settings.save_profile("Hero", editing)
    assert town.arnebia_reserve(as_bot(b)) == 35000   # this run
    assert settings.load_profile("Hero")["gem_keep_arnebia"] == 0     # the next one


# ============================================================ a profile written before, saved again
OLD = {"restock": [{"item": LARGE, "min": 30, "stock": 200, "storage_first": True, "buy": True}], "discard_key": "ctrl+x",
       "unknown_key_of_a_newer_version": {"keep": [1, 2]}}


def test_an_old_profile_without_the_key_reads_the_default_and_survives_a_save_unchanged() -> None:
    settings.save_profile("Hero", dict(OLD))                       # (a plain dict: the file as written)
    p = settings.load_profile("Hero")
    assert p["gem_keep_arnebia"] == RESERVE
    before = settings.load_profile("Hero")
    keys_before = list(before)
    settings.save_profile("Hero", p)                               # saved again, nothing changed
    after = settings.load_profile("Hero")
    assert list(after) == keys_before                              # nothing removed, renamed or reordered
    assert after["gem_keep_arnebia"] == RESERVE and after["unknown_key_of_a_newer_version"] == OLD["unknown_key_of_a_newer_version"]
    assert after["restock"] == OLD["restock"] and after["discard_key"] == "ctrl+x"


def test_a_restock_run_on_a_loaded_profile_writes_nothing_of_its_own(shop: Callable[..., Shopper]) -> None:
    settings.save_profile("Hero", dict(OLD, gem_keep_arnebia=35000))
    p = settings.load_profile("Hero")
    b = shop(RESERVE + 450 * 3)
    b.p = p
    assert town.restock(as_bot(b), [dict(FULL)]) is False          # 35 000 kept: held
    assert p["gem_keep_arnebia"] == 35000
    settings.save_profile("Hero", p)
    assert settings.load_profile("Hero")["gem_keep_arnebia"] == 35000


# ================================================================== the run stops for lack of potions
class Watcher(H):
    """The health mixin's stand-in, with the lines that were spoken and a bag."""

    def __init__(self, arnebia: int, profile: dict[str, Any] | None = None) -> None:
        super().__init__({"restock": [dict(RULE)], "mp_use": False, **(profile or {})})
        self.spoken: list[str] = []
        self.rows: list[dict[str, Any]] = [{"name": "Arnebia", "count": arnebia}]
        self.potion_slots = (0.0, {}, {}, {"large red potion": 0, "large blue potion": 0})
        self._potions_had["hp"] = True
        self._potions_had["mp"] = True

    def log(self, line: str, speak: bool = False) -> None:
        super().log(line, speak)
        if speak:
            self.spoken.append(line)

    def bag_rows(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.rows]

    def look(self, times: int = 2) -> None:
        """What the farm loop's two looks, a few seconds apart, do."""
        now = 100.0
        for _i in range(times):
            self.potion_slots = (0.0, {}, {}, {"large red potion": 0, "large blue potion": 0})
            self.watch_potions(now)
            now += 4


CANT = "red potions can't be refilled: the arnebia reserve would be used"


def test_stop_the_reserve_keeps_the_shop_from_refilling_says_so_once_and_stops_as_before() -> None:
    h = Watcher(RESERVE + 100)
    with pytest.raises(Stopped, match="out of red potions - stopping"):
        h.look()
    assert h.spoken == [CANT] and h._potions_stopped is True      # the cause, once, before the stop


def test_the_stop_option_decides_when_it_is_off_nothing_stops_and_the_restock_says_why(
        shop: Callable[..., Shopper]) -> None:
    h = Watcher(RESERVE + 100, {"stop_when_out_of_potions": False})
    h.look(3)
    assert h._potions_stopped is False and not reserve_lines(h.lines)
    b = shop(RESERVE + 100, potions=0)               # the restock itself is where the alert is
    assert town.restock(as_bot(b), [RULE]) is False
    assert said(b, "not restocking Large Red Potion: the arnebia reserve would be used") == 1


def test_a_partial_spare_still_brings_potions_and_does_not_stop() -> None:
    h = Watcher(RESERVE + 450)
    h.look(3)
    assert h._potions_stopped is False and h.spoken == []


def test_blue_potions_blocked_by_the_reserve_say_blue() -> None:
    h = Watcher(RESERVE + 100, {"restock": [dict(RULE, item=BLUE)], "mp_use": True})
    now = 100.0
    with pytest.raises(Stopped, match="out of blue potions - stopping"):
        for _i in range(2):
            h.potion_slots = (0.0, {}, {}, {"large red potion": 100, "large blue potion": 0})
            h.watch_potions(now)
            now += 4
    assert h.spoken == ["blue potions can't be refilled: the arnebia reserve would be used"]


def test_in_a_dungeon_no_restock_could_help_so_the_reserve_is_not_blamed() -> None:
    h = Watcher(RESERVE + 100)
    h.in_instance = True  # type: ignore[attr-defined]
    with pytest.raises(Stopped, match="out of red potions - stopping"):
        h.look()
    assert h.spoken == []


def test_a_follower_has_no_restock_so_the_reserve_is_not_blamed() -> None:
    h = Watcher(RESERVE + 100)
    h.farm_filter = None
    h.following = "Bob"  # type: ignore[attr-defined]
    with pytest.raises(Stopped, match="out of red potions - stopping"):
        h.look()
    assert h.spoken == []


def test_a_trip_the_reserve_refused_does_not_hide_the_reserve_as_the_cause() -> None:
    """After a refusal the guard 'the last trip got none' holds the line back: the cause is still the reserve."""
    h = Watcher(RESERVE + 100)
    h.__dict__["restock_failed"] = {LARGE.lower(): (town.clock_for(h).time(), RESERVE + 100)}
    with pytest.raises(Stopped, match="out of red potions - stopping"):
        h.look()
    assert h.spoken == [CANT]


def test_no_reserve_line_when_something_else_is_why_there_is_no_refill() -> None:
    h = Watcher(100)                                  # not even the price of one: the money's own message, not the reserve
    with pytest.raises(Stopped):
        h.look()
    assert h.spoken == []
    h = Watcher(RESERVE + 100, {"restock": [dict(RULE, source="tell")]})        # a line that only tells
    with pytest.raises(Stopped):
        h.look()
    assert h.spoken == []


def test_the_potion_rows_of_the_pet_never_count_for_us() -> None:
    h = Watcher(RESERVE + 100, {"restock": [dict(RULE, item="Pet Large Red Potion")]})
    with pytest.raises(Stopped, match="out of red potions - stopping"):
        h.look()
    assert h.spoken == []


def test_the_reserve_is_part_of_the_bags_view_of_the_rules() -> None:
    """bagrules' reading of a row is unchanged by the reserve (an old row keeps its meaning)."""
    assert bagrules.supply_rule({"item": LARGE, "storage_first": True, "buy": True}) == "both"
