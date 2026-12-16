"""Restocking: two supply lines for one item never buy it twice."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import as_bot, stand_in

from test_town import MAGNUS, TownBot
from unclefarmer.engine import town


def _shop(monkeypatch: pytest.MonkeyPatch, b: TownBot) -> list[int]:
    bought: list[int] = []
    held = b

    def buy(b: Any, item: str, n: int, **_kw: Any) -> int:
        bought.append(n)
        held.add(item, n)
        return n
    monkeypatch.setattr(town, "shops_for", stand_in(town.shops_for, lambda item: [MAGNUS]))
    monkeypatch.setattr(town, "buy", stand_in(town.buy, buy))
    return bought


def _rule(**kw: Any) -> dict[str, Any]:
    return dict({"item": "Potion", "min": 5, "stock": 10, "source": "buy", "on": True}, **kw)


def test_two_lines_of_one_item_fill_it_once_during_a_farm(monkeypatch: pytest.MonkeyPatch) -> None:
    b = TownBot(bag=[{"name": "Potion", "count": 0}])
    bought = _shop(monkeypatch, b)
    assert town.restock(as_bot(b), [_rule(), _rule()]) is True
    assert sum(bought) == 10 and town.counts(as_bot(b))["potion"] == 10


def test_two_lines_of_one_item_fill_it_once_when_asked_to(monkeypatch: pytest.MonkeyPatch) -> None:
    b = TownBot(bag=[{"name": "Potion", "count": 0}])
    bought = _shop(monkeypatch, b)
    assert town.restock(as_bot(b), [_rule(), _rule()], start=True) is True
    assert sum(bought) == 10


def test_each_line_fills_to_its_own_stock_but_the_item_is_never_bought_past_the_larger(monkeypatch: pytest.MonkeyPatch) -> None:
    b = TownBot(bag=[{"name": "Potion", "count": 0}])
    bought = _shop(monkeypatch, b)
    town.restock(as_bot(b), [_rule(stock=10), _rule(stock=25, min=3)])
    assert sum(bought) == 25


def test_one_line_still_buys_what_it_always_did(monkeypatch: pytest.MonkeyPatch) -> None:
    b = TownBot(bag=[{"name": "Potion", "count": 3}, {"name": "Other", "count": 0}])
    bought = _shop(monkeypatch, b)
    town.restock(as_bot(b), [_rule(), _rule(item="Other", stock=4)])
    assert bought == [7, 4]
