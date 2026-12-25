"""The bag a transaction is measured against: an error reply from the game is no bag.

bag_rows reads an error reply as an empty bag (and sets bag_unread). A transaction that took that
for the bag counted a sale as made when nothing had been checked, and a chest or a purchase as
having given everything the bag held."""

from __future__ import annotations

from typing import Any

from conftest import Clock, JsonOnly, as_bot

from unclefarmer.engine import chests, transactions
from unclefarmer.engine.transactions import InventoryTransaction


class Bag:
    """A bag whose readings can be errors: `script` gives each reading (a dict, or None for an error)."""

    def __init__(self, script: list[dict[str, int] | None], then: dict[str, int] | None = None) -> None:
        self.clock = Clock()
        self.script = list(script)
        self.last = then
        self.bag_unread = False
        self.lines: list[str] = []
        self.reads = 0
        self.a = JsonOnly(lambda line: [])      # mem equipment: none (a chest's loot reads it too)

    def bag_rows(self) -> list[dict[str, Any]]:
        self.reads += 1
        got = self.script.pop(0) if self.script else self.last
        self.bag_unread = got is None
        return [] if got is None else [{"name": k, "count": v} for k, v in got.items()]

    def sleep(self, seconds: float) -> None:
        self.clock.advance(seconds)

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)


def test_read_is_none_for_an_error_reply() -> None:
    assert transactions.read(as_bot(Bag([None]))) is None
    assert transactions.read(as_bot(Bag([{"Opal": 2}]))) == {"opal": 2}


def test_begin_reads_again_after_an_error() -> None:
    b = Bag([None, {"Opal": 10}])
    t = InventoryTransaction.begin(as_bot(b))
    assert t.before == {"opal": 10} and not t.unread


def test_begin_without_any_bag_is_marked_unread() -> None:
    b = Bag([], then=None)
    t = InventoryTransaction.begin(as_bot(b))
    assert t.unread and t.before == {} and b.reads == transactions.BEGIN_TRIES
    assert t.gained({"opal": 10}, "Opal") == 0 and t.lost({"opal": 0}, "Opal") == 0


def test_settle_waits_through_error_replies_for_a_real_bag() -> None:
    b = Bag([{"Opal": 10}, None, None, {"Opal": 0}])
    t = InventoryTransaction.begin(as_bot(b))
    t.expect("Opal", -10)
    after = t.settle(as_bot(b))
    assert after == {"opal": 0}
    assert t.removed(after) == [("Opal", 10)]


def test_settle_with_only_error_replies_claims_nothing() -> None:
    """The old code read the error as an empty bag: ten Opal "removed" without anything checked."""
    b = Bag([{"Opal": 10}], then=None)
    t = InventoryTransaction.begin(as_bot(b))
    t.expect("Opal", -10)
    after = t.settle(as_bot(b))
    assert after == {"opal": 10}
    assert t.unread and t.removed(after) == []
    assert any("no bag" in line for line in b.lines)


def test_settle_keeps_the_last_real_bag_when_the_game_then_goes_silent() -> None:
    b = Bag([{"Opal": 10}, {"Opal": 7}], then=None)
    t = InventoryTransaction.begin(as_bot(b))
    t.expect("Opal", -10)
    assert t.settle(as_bot(b)) == {"opal": 7}
    assert not t.unread and t.lost({"opal": 7}, "Opal") == 3


def test_rebase_takes_the_bag_again_but_keeps_the_old_one_when_it_cannot() -> None:
    b = Bag([{"Opal": 10}, {"Opal": 8}])
    t = InventoryTransaction.begin(as_bot(b))
    t.rebase(as_bot(b))
    assert t.before == {"opal": 8}
    b.script, b.last = [], None
    t.rebase(as_bot(b))
    assert t.before == {"opal": 8} and not t.unread


def test_a_chests_money_is_waited_for_through_error_replies() -> None:
    """An error reply while the chest's arnebia comes in is not read as "no change" nor as a bag."""
    b = Bag([{"Arnebia": 100}, {"Arnebia": 100}, None, {"Arnebia": 150}], then={"Arnebia": 150})
    assert chests._gained(as_bot(b), {"arnebia": 100}) == [("Arnebia", 50)]  # pyright: ignore[reportPrivateUsage]


def test_a_chest_with_an_unreadable_bag_cannot_tell() -> None:
    """The bag before the chest could not be read: an empty base would make the whole bag its gift."""
    b = Bag([None], then={"Opal": 10})
    assert chests._bag(as_bot(b)) is None          # type: ignore[arg-type]
    assert chests._gained(as_bot(b), None) is None  # pyright: ignore[reportPrivateUsage]


def test_a_chest_with_an_unreadable_bag_after_it_cannot_tell() -> None:
    b = Bag([], then=None)
    assert chests._gained(as_bot(b), {"opal": 10}) is None  # pyright: ignore[reportPrivateUsage]


def test_a_chest_that_gave_nothing_is_told_from_a_bag_that_cannot_be_read() -> None:
    b = Bag([], then={"Opal": 10})
    start = b.clock.time()
    assert chests._gained(as_bot(b), {"opal": 10}) == []  # pyright: ignore[reportPrivateUsage]
    assert b.clock.time() - start >= chests.LOOT_WAIT          # the loot was given its time
    b = Bag([{"Opal": 10}], then=None)                         # good, then errors to the end
    assert chests._gained(as_bot(b), {"opal": 10}) is None  # pyright: ignore[reportPrivateUsage]


def test_a_chest_measures_on_the_reading_that_checked_the_bag() -> None:
    """The bag was read once and was good: a later error reply must not turn it into "nothing"."""
    b = Bag([{"Opal": 15}], then=None)
    # the first reading's spelling, the second one failed
    assert chests._gained(as_bot(b), {"opal": 10}) == [("Opal", 5)]  # pyright: ignore[reportPrivateUsage]
