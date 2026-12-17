"""Shared reconciliation for a sequence of menu actions that changes the bag.

The game can accept an action before its bag snapshot catches up.  A transaction records every
requested change and waits once for the final snapshot, avoiding a bag request after each action
without treating a local menu transition as proof that a sale succeeded.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..clock import clock_for
from ..i18n import _

if TYPE_CHECKING:
    from .bot import Bot


SETTLE_SECONDS = 3.0
SETTLE_POLL = 0.05
MONEY_STEADY = 0.5      # seconds the bag's arnebia must stay the same before a sale's money is all in
ARNEBIA = "arnebia"
BEGIN_TRIES = 3         # readings of the bag a transaction starts with before it gives up on a base
BEGIN_WAIT = 0.2


def _int_dict() -> dict[str, int]:
    return {}


def _str_dict() -> dict[str, str]:
    return {}


def counts_of(rows: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """The item counts of bag rows, combined by case-insensitive name."""
    out: dict[str, int] = {}
    for row in rows:
        name = (row.get("name") or "").strip().lower()
        out[name] = out.get(name, 0) + int(row.get("count") or 0)
    return out


def spellings_of(rows: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """{lower-case name: the name as the game spells it} of bag rows, the first one seen."""
    out: dict[str, str] = {}
    for row in rows:
        name = (row.get("name") or "").strip()
        out.setdefault(name.lower(), name)
    return out


def counts(b: Bot) -> dict[str, int]:
    """The bag's item counts, combined by case-insensitive name."""
    return counts_of(b.bag_rows())


def read(b: Bot) -> dict[str, int] | None:
    """The bag's item counts, or None when the game sent an error and not the bag (a busy game, a
    lost connection): bag_rows reads that as an empty bag, and an empty "before" or "after" made
    a sale count everything as sold and a chest everything as gained."""
    got = counts(b)
    return None if getattr(b, "bag_unread", False) else got


@dataclass
class InventoryTransaction:
    """The bag before a sequential operation and its expected signed deltas. `unread` says the
    base or the final reading could not be had: nothing is then counted as moved (a sale that
    cannot be checked is not reported as made, and an empty base is not a bag that gained all)."""

    before: dict[str, int]
    expected: dict[str, int] = field(default_factory=_int_dict)
    labels: dict[str, str] = field(default_factory=_str_dict)
    unread: bool = False

    @classmethod
    def begin(cls, b: Bot) -> InventoryTransaction:
        """Take the bag as the base, a few readings if the game sends none. Call it once the
        character has reached the NPC: a base taken before the trip counts what was drunk, found
        or fought for on the way as part of the sale."""
        for i in range(BEGIN_TRIES):
            got = read(b)
            if got is not None:
                return cls(got)
            if i + 1 < BEGIN_TRIES:
                b.sleep(BEGIN_WAIT)
        return cls({}, unread=True)

    def rebase(self, b: Bot) -> None:
        """Take the base again (nothing is expected yet), after a trip made since `begin`."""
        fresh = InventoryTransaction.begin(b)
        if not fresh.unread:            # keep the first base when this reading failed
            self.before, self.unread = fresh.before, False

    def gained(self, after: Mapping[str, int], item: str) -> int:
        key = item.strip().lower()
        return 0 if self.unread else max(0, after.get(key, 0) - self.before.get(key, 0))

    def lost(self, after: Mapping[str, int], item: str) -> int:
        key = item.strip().lower()
        return 0 if self.unread else max(0, self.before.get(key, 0) - after.get(key, 0))

    def expect(self, item: str, delta: int) -> None:
        if not delta:
            return
        key = item.strip().lower()
        self.expected[key] = self.expected.get(key, 0) + delta
        self.labels.setdefault(key, item)

    def settle(self, b: Bot, seconds: float = SETTLE_SECONDS) -> dict[str, int]:
        """Return the first bag snapshot that contains every expected change, or the latest one."""
        end = clock_for(b).time() + seconds
        after: dict[str, int] | None = None
        while True:
            seen = read(b)
            if seen is not None:        # an error reply is no snapshot: keep waiting for a real one
                after = seen
                if all(after.get(item, 0) <= self.before.get(item, 0) + delta
                       if delta < 0 else after.get(item, 0) >= self.before.get(item, 0) + delta
                       for item, delta in self.expected.items()):
                    return after
            if clock_for(b).time() >= end:
                break
            b.sleep(SETTLE_POLL)
        if after is None:
            self.unread = True
            b.log(_("the game sent no bag to check the result against"))
            return dict(self.before)
        return after

    def paid(self, b: Bot, after: dict[str, int], seconds: float = SETTLE_SECONDS) -> dict[str, int]:
        """After a sale: wait for its arnebia too. The game takes the items out of the bag first
        and pays a moment later (seen live 2026-11-16: the 2,026,635 arnebia of a shard sale came
        in after the sale was over, and the results counted them in the next job). Returns the
        first bag snapshot whose arnebia has risen and then stayed the same for MONEY_STEADY
        seconds, or the latest one after `seconds`; at once when the bag has no arnebia row."""
        if self.unread or (ARNEBIA not in self.before and ARNEBIA not in after):
            return after
        clock = clock_for(b)
        end = clock.time() + seconds
        money = after.get(ARNEBIA, 0)
        since = clock.time()
        while True:
            if money > self.before.get(ARNEBIA, 0) and clock.time() - since >= MONEY_STEADY:
                return after
            if clock.time() >= end:
                return after
            b.sleep(SETTLE_POLL)
            seen = read(b)
            if seen is None:            # an error reply is not an empty bag: no money change seen
                continue
            after = seen
            if after.get(ARNEBIA, 0) != money:
                money = after.get(ARNEBIA, 0)
                since = clock.time()

    def removed(self, after: Mapping[str, int]) -> list[tuple[str, int]]:
        """The actual removals among the items this transaction requested."""
        if self.unread:
            return []
        return [(self.labels[item], amount) for item in self.expected
                if (amount := max(0, self.before.get(item, 0) - after.get(item, 0)))]
