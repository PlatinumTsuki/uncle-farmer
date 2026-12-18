"""Market searcher and buyer: Check only follows the spending limit the way the real purchase does, so
it never says more would be bought than the purchase would buy."""

from __future__ import annotations

from test_market import first, lots_of, shopper

from unclefarmer.engine import market
from unclefarmer.engine.market import Order


def _outcomes(done: list[tuple[Order, str, str]]) -> list[str]:
    return [outcome for _o, outcome, _w in done]


def test_check_only_stops_where_the_spending_limit_would_stop_the_purchase() -> None:
    b = shopper({100: lots_of("Lesser Blood", 5, 9000, qty=4, price=100)})
    lots = first(b, 100)
    orders = [Order(lots[0], 4), Order(lots[1], 4), Order(lots[2], 4)]
    real = _outcomes(market.buy(b, orders, cap=700))  # type: ignore[arg-type]
    assert real == [market.BOUGHT, market.CAP, market.CAP]
    b = shopper({100: lots_of("Lesser Blood", 5, 9000, qty=4, price=100)})
    lots = first(b, 100)
    orders = [Order(lots[0], 4), Order(lots[1], 4), Order(lots[2], 4)]
    check = market.buy(b, orders, cap=700, check=True)  # type: ignore[arg-type]
    assert _outcomes(check) == [market.WOULD, market.CAP, market.CAP]
    assert b.m.bought == []


def test_check_only_adds_up_what_it_would_spend_and_counts_nothing_it_held_back() -> None:
    b = shopper({100: lots_of("Lesser Blood", 5, 9000, qty=4, price=100)})
    lots = first(b, 100)
    batch = market.buy_batch(b, [Order(lots[0], 4), Order(lots[1], 3, max_price=50), Order(lots[2], 2)],  # type: ignore[arg-type]
                             cap=0, check=True)
    assert _outcomes(batch.out) == [market.WOULD, market.OVER, market.WOULD]
    assert batch.spent == 4 * lots[0].price + 2 * lots[2].price and not batch.unsure


def test_check_only_without_a_limit_is_unchanged() -> None:
    b = shopper({100: lots_of("Lesser Blood", 5, 9000)})
    lots = first(b, 100)
    done = market.buy(b, [Order(lots[0], 2), Order(lots[1], 1)], check=True)  # type: ignore[arg-type]
    assert _outcomes(done) == [market.WOULD, market.WOULD]
