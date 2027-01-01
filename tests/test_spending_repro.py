"""Reproductions of three spending defects, through the real tools and the real Bot (spending_world.py).
Each test asserts what must happen."""

from __future__ import annotations

from typing import Any

import pytest

from spending_world import FEE, World, real_bot
from unclefarmer import jsonio
from unclefarmer.engine import bagrules, crafting, market, potionmaker as pm, script, town


def walk_to(monkeypatch: pytest.MonkeyPatch, w: World, b: Any) -> None:
    """Going to an NPC, stood in: its menu comes on the screen."""
    def visit(bot: Any, role: str | None, name: str | None = None, candidates: Any = None, back_to: Any = None) -> str:
        if role == "forger":
            w.screen = ("forger",)
        else:
            w.screen = ("market",)
            w.market.screen = ("home",)
        return str(role)

    def enter_gang(bot: Any, gang: str | None = None, role: str = "") -> bool:
        return True

    def talk(name: str, at: Any = None, stand: Any = None) -> bool:
        w.screen = ("pharmacist",)
        return True

    monkeypatch.setattr(town, "visit", visit)
    monkeypatch.setattr(crafting, "enter_gang", enter_gang)
    b.talk = talk


# ---------------------------------------------------------------- the Potion Maker
def lots(name: str, start: int, price: int = 10) -> list[dict[str, Any]]:
    return [{"id": start, "name": name, "qty": 1000, "price": price}]


def potion_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Any, bag: dict[str, int], fees: dict[str, int],
               weights: dict[str, float] | None = None, maxload: int = 100000) -> tuple[World, list[str]]:
    w = World(bag, {100: lots("Lesser Blood", 9001) + lots("Lesser Pelt", 9002)})
    w.weights, w.maxload = weights or {}, maxload
    weight_file = tmp_path / "item_weights.json"
    jsonio.save(str(weight_file), dict(w.weights))
    monkeypatch.setattr(bagrules, "WEIGHTS", str(weight_file))
    monkeypatch.setattr(market, "folder", lambda: str(tmp_path))
    b, lines = real_bot(w, potion_fees={"gang": fees})
    walk_to(monkeypatch, w, b)
    cfg = pm.config({"potion_maker": {"targets": {"Small Red Potion": 100, "Small Blue Potion": 100},
                                      "supply": "buy"}})
    pm.run(b, cfg)
    return w, lines


def bought(w: World) -> dict[str, int]:
    return {n: k for n, k in w.bag.items() if n in ("Lesser Blood", "Lesser Pelt") and k} | {
        "lots": len(w.market.bought)}


FEES = {"Small Red Potion": FEE, "Small Blue Potion": FEE}


def test_nothing_is_bought_when_no_arnebia_pays_for_a_batch(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    w, _lines = potion_run(monkeypatch, tmp_path, {"Arnebia": 100}, FEES)
    assert w.market.bought == [], "gold coins were spent on materials for batches nothing can pay: %s" % bought(w)


def test_only_the_recipe_the_arnebia_pays_is_supplied(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    w, _lines = potion_run(monkeypatch, tmp_path, {"Arnebia": FEE * 2}, FEES)
    assert w.made == ["Small Blue Potion"] * 2                       # Smalls in name order: Blue first
    assert sum(n for i, n in w.market.bought if i == 9001) == 0, "Lesser Blood bought for batches the arnebia could not cover"


def test_only_the_recipe_that_fits_the_bag_is_supplied(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    w, _lines = potion_run(monkeypatch, tmp_path, {"Arnebia": 10 ** 6}, FEES,
                           weights={"lesser blood": 1.0, "lesser pelt": 100.0}, maxload=50)
    assert sum(n for i, n in w.market.bought if i == 9002) == 0, "Lesser Pelt bought past the bag's full mark"


# ---------------------------------------------------------------- the script's market buy
def script_buy(monkeypatch: pytest.MonkeyPatch, tmp_path: Any, line: str) -> World:
    w = World({"Arnebia": 0}, {101: [{"id": 500, "name": "Pet Small Red Potion", "qty": 50, "price": 9000},
                                     {"id": 499, "name": "Small Red Potion", "qty": 5, "price": 12000}]})
    monkeypatch.setattr(market, "folder", lambda: str(tmp_path))
    b, _lines = real_bot(w)
    walk_to(monkeypatch, w, b)
    main, _subs, _stop = script.parse(line)
    market.run(b, main[0].opts["what"], main[0].opts)        # exactly ScriptRunner._do_market's call
    return w


def test_market_buy_takes_only_the_item_named(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    w = script_buy(monkeypatch, tmp_path, 'market buy item="Small Red Potion" count=5 max=20000')
    assert "Pet Small Red Potion" not in w.bag, "another item was bought: %s" % w.bag


def test_market_buy_without_a_most_price_is_refused() -> None:
    with pytest.raises(script.ScriptError):
        script.parse('market buy item="Small Red Potion" count=5')


def test_market_buy_with_an_empty_item_does_not_buy_the_old_ticks(monkeypatch: pytest.MonkeyPatch,
                                                                 tmp_path: Any) -> None:
    jsonio.save(str(tmp_path / market.job_file(market.BUY_FILE, 4242)), {"orders": [
        {"lot": {"id": 500, "cat": 101, "name": "Pet Small Red Potion", "qty": 50, "price": 9000, "page": 1,
                 "order": 0}, "qty": 50}]})
    try:
        w = script_buy(monkeypatch, tmp_path, 'market buy item="" count=5 max=20000')
    except script.ScriptError:
        return                                               # refused when read: what is wanted
    assert w.market.bought == [], "the window's old ticked lots were bought: %s" % w.market.bought


# ---------------------------------------------------------------- the Equipment Enhancer
def enhancer(monkeypatch: pytest.MonkeyPatch, gear: list[dict[str, Any]], fail: bool = False,
             up_to: int = 6) -> tuple[World, list[str]]:
    w = World({"Arnebia": 10 ** 6, "Level 5 Equipment Enhance Crystal": 20})
    w.gear, w.fail = gear, fail
    b, lines = real_bot(w)
    walk_to(monkeypatch, w, b)
    crafting.enhance(b, {"items": ["Sniper Belt"], "where": "city", "up_to": up_to, "make_crystals": False,
                         "protect": "never", "max_fails": 1})
    return w, lines


def piece(uid: int, name: str, level: int, worn: int) -> dict[str, Any]:
    return {"uid": uid, "type": 1, "name": name, "p": level, "equipped": worn, "o": 4, "n": 1}


SPARE, WORN = 111, 222


def test_the_piece_in_the_bag_is_enhanced_not_its_worn_namesake(monkeypatch: pytest.MonkeyPatch) -> None:
    w, _lines = enhancer(monkeypatch, [piece(SPARE, "Sniper Belt", 3, 0), piece(WORN, "Sniper Belt", 5, 1)])
    assert w.forged and set(w.forged) == {SPARE}, "forged the worn piece: %s" % w.forged


def test_a_failure_never_costs_the_worn_piece_a_level(monkeypatch: pytest.MonkeyPatch) -> None:
    w, _lines = enhancer(monkeypatch, [piece(SPARE, "Sniper Belt", 4, 0), piece(WORN, "Sniper Belt", 5, 1)],
                         fail=True)
    assert [g["p"] for g in w.gear] == [3, 5], "the worn piece lost a level"


def test_a_finished_worn_namesake_does_not_hide_the_piece_in_the_bag(monkeypatch: pytest.MonkeyPatch) -> None:
    w, lines = enhancer(monkeypatch, [piece(SPARE, "Sniper Belt", 5, 0), piece(WORN, "Sniper Belt", 10, 1)])
    assert w.forged == [SPARE], lines


def test_two_namesakes_in_the_bag_and_none_worn_forges_neither(monkeypatch: pytest.MonkeyPatch) -> None:
    w, lines = enhancer(monkeypatch, [piece(SPARE, "Sniper Belt", 3, 0),
                                      dict(piece(WORN, "Sniper Belt", 5, 0), o=3)])          # of another quality
    assert w.forged == [], lines
