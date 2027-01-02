"""A card a script's `use` spent and the farm's experience cards: the farm must not spend a second one while
the sheet it reads is from before the use, or shows the card late."""

from __future__ import annotations

from typing import Any

from conftest import as_bot
from test_script_read_item import Bot, run, sheet
from unclefarmer.engine import xpcard

CARD_NAME = "2x experience acceleration card"


class Farmer(Bot):
    """A bot whose bag holds cards and whose sheet is the one the test last put there."""

    def __init__(self) -> None:
        super().__init__()
        self.used: list[str] = []
        self.p["xp_cards"] = [2.0]
        self.shown = sheet(0, False, -1)
        self.read_at = self.clock.time()

    def use_item(self, name: str) -> bool:
        self.used.append(name)
        return True

    def bag_rows(self) -> list[dict[str, Any]]:
        return [{"name": CARD_NAME, "count": 3}]

    def read_sheet(self, bonus: int, seconds: int = -1) -> None:
        """A new sheet read now."""
        self.shown, self.read_at = sheet(bonus, False, seconds), self.clock.time()

    def refresh_sheet(self, force: bool = False) -> dict[str, Any]:
        if force:
            self.read_at = self.clock.time()
        return {**self.shown, "age": int(self.clock.time() - self.read_at)}


def farm_look(b: Farmer) -> None:
    b.clock.advance(xpcard.LOOK_EVERY)
    xpcard.on_farm(as_bot(b))


def test_the_farm_does_not_spend_a_second_card_on_a_sheet_from_before_the_scripts_use() -> None:
    b = Farmer()
    run(b, "use %s" % CARD_NAME)
    farm_look(b)                       # the sheet is still the one from before the use: no card on it
    assert b.used == [CARD_NAME]
    b.read_sheet(0)                    # a new one the game is late to show the card on
    farm_look(b)
    assert b.used == [CARD_NAME]


def test_once_the_card_is_seen_the_farm_follows_the_sheet_again() -> None:
    b = Farmer()
    run(b, "use %s" % CARD_NAME)
    b.clock.advance(2)
    b.read_sheet(100, 1800)
    farm_look(b)
    assert b.used == [CARD_NAME]
    b.clock.advance(5)
    b.read_sheet(0)                    # a later sheet without it: the card is over, the farm takes the next
    farm_look(b)
    assert b.used == [CARD_NAME, CARD_NAME]


def test_an_older_card_on_the_sheet_from_before_the_use_does_not_end_the_wait() -> None:
    b = Farmer()
    b.read_sheet(100, 30)
    b.clock.advance(2)
    run(b, "use %s" % CARD_NAME)
    farm_look(b)                       # the sheet from before the use still shows the old card
    b.read_sheet(0)
    farm_look(b)
    assert b.used == [CARD_NAME]


def test_the_wait_ends_with_the_cards_half_hour() -> None:
    b = Farmer()
    run(b, "use %s" % CARD_NAME)
    b.clock.advance(xpcard.CARD_SECONDS)
    b.read_sheet(0)
    farm_look(b)
    assert b.used == [CARD_NAME, CARD_NAME]


def test_another_item_or_a_use_that_failed_holds_no_card_back() -> None:
    for text, works in (("use red potion", True), ("use %s" % CARD_NAME, False)):
        b = Farmer()
        if not works:
            b.use_item = lambda name: False                 # type: ignore[method-assign]
        run(b, text)
        b.use_item = lambda name, b=b: not b.used.append(name)      # type: ignore[method-assign]
        farm_look(b)
        assert b.used[-1] == CARD_NAME
