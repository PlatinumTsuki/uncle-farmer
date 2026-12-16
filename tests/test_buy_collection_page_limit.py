"""Tools, Buy collection items: reaching the most pages read in one run is not the end of the list."""

from __future__ import annotations

from typing import Any

from test_buy_collection import cfg, lot, world  # noqa: F401  # pyright: ignore[reportUnusedImport]
from conftest import as_bot

from unclefarmer.engine import buycollection as bc


def test_the_page_limit_is_said_as_such_not_as_the_end_of_the_list(world: Any) -> None:  # noqa: F811
    pages = [[lot(i, "Bigmouth Fish", 5, 20)] for i in range(1, bc.MOST_PAGES + 6)]
    b, _m, _sales = world(pages)
    assert bc.run(as_bot(b), cfg()) == 0
    said = [line for line in b.lines if line.startswith("collection:")]
    assert said and "no more lots on the list" not in said[-1]
    assert str(bc.MOST_PAGES) in said[-1]


def test_the_last_page_is_still_the_end_of_the_list(world: Any) -> None:  # noqa: F811
    b, _m, _sales = world([[lot(i, "Bigmouth Fish", 5, 20)] for i in range(1, bc.MOST_PAGES + 1)])
    bc.run(as_bot(b), cfg())
    assert any("no more lots on the list" in line for line in b.lines)
    b, _m, _sales = world([[lot(1, "Milkfish", 2, 10)], [lot(2, "Bigmouth Fish", 5, 20)]])
    assert bc.run(as_bot(b), cfg()) == 2
    assert any("no more lots on the list" in line for line in b.lines)
