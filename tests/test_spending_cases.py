"""The "what if" cases of the fixes of the three spending defects. """

from __future__ import annotations

from typing import Any

import pytest

from spending_world import FEE, World, real_bot
from test_spending_repro import SPARE, WORN, enhancer, piece, script_buy, walk_to
from unclefarmer import gamelang, jsonio
from unclefarmer.engine import bagrules, crafting, market, potionmaker as pm, script
from unclefarmer.engine.bot import Stopped


# ---------------------------------------------------------------- Potion Maker
def brew(monkeypatch: pytest.MonkeyPatch, tmp_path: Any, w: World, fees: dict[str, int],
         **over: Any) -> list[str]:
    weight_file = tmp_path / "item_weights.json"
    jsonio.save(str(weight_file), dict(w.weights))
    monkeypatch.setattr(bagrules, "WEIGHTS", str(weight_file))
    monkeypatch.setattr(market, "folder", lambda: str(tmp_path))
    b, lines = real_bot(w, potion_fees={"gang": fees})
    walk_to(monkeypatch, w, b)
    pm.run(b, pm.config({"potion_maker": {"supply": "buy", **over}}))
    return lines


def materials(start: int = 9001) -> dict[int, list[dict[str, Any]]]:
    return {100: [{"id": start, "name": "Lesser Blood", "qty": 1000, "price": 10},
                  {"id": start + 1, "name": "Lesser Pelt", "qty": 1000, "price": 10}]}


def test_a_recipe_the_plan_does_not_name_gets_no_batch() -> None:
    p = pm.plan({}, pm.config({"potion_maker": {"targets": {"Small Red Potion": 100, "Small Blue Potion": 100}}}),
                most_batches={"Small Red Potion": 1})
    assert p.batches == {"Small Red Potion": 1} and p.materials == {"Lesser Blood": 2}


def test_fusing_still_goes_on_when_nothing_can_be_made(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    w = World({"Arnebia": 0, "Small Red Potion": 25}, materials())
    w.maxload = 1000
    fused: list[tuple[str, int]] = []

    def fuse(b: Any, where: str, name: str, n: int) -> int:
        fused.append((name, n))
        return 0

    monkeypatch.setattr(pm, "fuse", fuse)
    brew(monkeypatch, tmp_path, w, {"Small Red Potion": FEE}, targets={"Medium Red Potion": 20})
    assert w.market.bought == [] and fused == [("Medium Red Potion", 5)]


def test_no_materials_for_a_recipe_whose_page_does_not_come(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    w = World({"Arnebia": 10 ** 6}, materials())
    w.maxload = 100000

    def no_page(b: Any, where: str, name: str) -> None:
        return None

    monkeypatch.setattr(pm, "read_page", no_page)
    brew(monkeypatch, tmp_path, w, {}, targets={"Small Red Potion": 100})
    assert w.market.bought == []


def test_with_no_load_on_the_sheet_the_arnebia_cap_holds(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    w = World({"Arnebia": 0}, materials())
    brew(monkeypatch, tmp_path, w, {"Small Red Potion": FEE}, targets={"Small Red Potion": 100})
    assert w.market.bought == []


# ---------------------------------------------------------------- the script's market buy
@pytest.mark.parametrize("line", [
    'market buy item="Lesser Blood" count=0 max=5',
    'market buy item="" count=5 max=5', 'market buy item="|" count=5 max=5', "market buy max=10",
    "market buy count=5 max=10", "market buy cap=100", "market buy category=materials", "market buy cheapest"])
def test_incomplete_buys_are_refused_when_read(line: str) -> None:
    with pytest.raises(script.ScriptError):
        script.parse(line)


@pytest.mark.parametrize("line", [
    "market buy", "market buy check", 'market buy item="Lesser Blood" count=20 max=10',
    'market buy item="Lesser Blood" count=20 max=10 cap=150 check', "market search max=100",
    'market search item="Bow" cheapest'])
def test_the_documented_forms_still_read(line: str) -> None:
    script.parse(line)


def lot(name: str, equip: bool = False, quality: str = "") -> market.Lot:
    return market.Lot(1, 100, name, 1, 1, equip=equip, quality=quality)


def test_what_counts_as_the_item_named(monkeypatch: pytest.MonkeyPatch) -> None:
    assert market.is_named(lot("Lesser Blood"), ["lesser  blood"])
    assert not market.is_named(lot("Lesser Bloodstone"), ["Lesser Blood"])
    assert not market.is_named(lot("Pet Small Red Potion"), ["Small Red Potion"])
    bow = lot("Bow of chaser", True, "rare")
    assert market.is_named(bow, ["Bow of chaser"]) and market.is_named(bow, ["Bow of chaser (rare)"])
    assert not market.is_named(bow, ["Bow of chaser (common)"]) and not market.is_named(bow, ["Bow"])
    assert not market.is_named(lot("Great Sniper Belt", True), ["Sniper Belt"])
    assert market.is_named(lot("lzs0lzs2243lzs1lzsdiamond wedding ring", True), ["diamond wedding ring"])

    def shown(name: str) -> str:
        return {"Lesser Blood": "Sang inferieur"}.get(name, name)

    monkeypatch.setattr(gamelang, "shown", shown)
    assert market.is_named(lot("Lesser Blood"), ["Sang inferieur"])


def test_nothing_named_exactly_buys_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    w = script_buy(monkeypatch, tmp_path, 'market buy item="Potion" count=5 max=20000')
    assert w.market.bought == []


def test_two_items_are_both_exact(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    w = script_buy(monkeypatch, tmp_path,
                   'market buy item="Small Red Potion | Pet Small Red Potion" count=8 max=20000')
    assert sorted(w.market.bought) == [(499, 3), (500, 5)] or sorted(w.market.bought) == [(500, 8)]


# ---------------------------------------------------------------- the Equipment Enhancer
def test_the_piece_is_followed_when_its_menu_name_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    w, lines = enhancer(monkeypatch, [piece(SPARE, "Sniper Belt", 4, 0), piece(WORN, "Sniper Belt", 6, 1)], up_to=9)
    assert w.forged == [SPARE] * 5 and w.gear[0]["p"] == 9 and w.gear[1]["p"] == 6, lines   # +4 -> Refined -> Great


def test_a_broken_piece_is_never_the_one(monkeypatch: pytest.MonkeyPatch) -> None:
    w, lines = enhancer(monkeypatch, [piece(SPARE, "Sniper Belt", 3, 0), piece(WORN, "Sniper Belt", 5, -1)])
    assert set(w.forged) == {SPARE}, lines


def test_a_single_piece_in_the_bag_is_enhanced(monkeypatch: pytest.MonkeyPatch) -> None:
    w, lines = enhancer(monkeypatch, [piece(SPARE, "sniper  belt", 5, 0)])
    assert w.forged == [SPARE], lines


@pytest.mark.parametrize("gear", [[], [{"uid": 5, "name": "Bark Belt", "equipped": 1, "p": 0}],
                                  [{"name": "Sniper Belt", "equipped": 1, "p": 0}]])
def test_a_piece_not_owned_is_said_and_left(monkeypatch: pytest.MonkeyPatch, gear: list[dict[str, Any]]) -> None:
    w, lines = enhancer(monkeypatch, gear)
    assert w.forged == [] and any("no equipment named exactly Sniper Belt" in s for s in lines)


def test_an_unread_equipment_list_stops_before_the_forger(monkeypatch: pytest.MonkeyPatch) -> None:
    w = World({"Arnebia": 10 ** 6})
    b, _lines = real_bot(w)
    walk_to(monkeypatch, w, b)
    real = b.a.json

    def busy(line: str) -> Any:
        return {"error": "busy: the game"} if line == "mem equipment" else real(line)

    monkeypatch.setattr(b.a, "json", busy)
    with pytest.raises(Stopped):
        crafting.enhance(b, {"items": ["Sniper Belt"], "where": "city"})
    assert w.screen is None and w.forged == []


def test_two_rows_that_read_the_same_are_not_guessed_by_the_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    w = World({"Arnebia": 10 ** 6, "Level 5 Equipment Enhance Crystal": 5})
    w.gear = [piece(SPARE, "Sniper Belt", 5, 0), piece(WORN, "Sniper Belt", 5, 1)]
    b, lines = real_bot(w)
    b.agent_version = 86
    choose = w.choose

    def refuse(r: int, c: int, sig: int) -> str:
        return "refused: not in place" if w.screen and w.screen[0] == "forge_list" else choose(r, c, sig)

    w.choose = refuse                          # the game won't choose a row in place: only by its words
    walk_to(monkeypatch, w, b)
    crafting.enhance(b, {"items": ["Sniper Belt"], "where": "city", "up_to": 6, "make_crystals": False,
                         "protect": "never"})
    assert w.forged == []
    assert any("read the same" in s for s in lines), lines


def test_check_only_reports_the_piece_in_the_bag(monkeypatch: pytest.MonkeyPatch) -> None:
    w = World({"Arnebia": 10 ** 6})
    w.gear = [piece(SPARE, "Sniper Belt", 2, 0), piece(WORN, "Sniper Belt", 5, 1)]
    b, lines = real_bot(w)
    walk_to(monkeypatch, w, b)
    crafting.enhance(b, {"items": ["Sniper Belt"], "where": "city", "up_to": 12, "make_crystals": False}, True)
    assert any("Sniper Belt: +2 to +3" in s for s in lines) and w.forged == []


# ---------------------------------------------------------------- no price limit, partial names (written out)
def test_a_written_max_of_zero_is_a_choice_of_no_limit(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    main, _subs, _stop = script.parse('market buy item="Small Red Potion" count=5 max=0')
    assert main[0].opts["max_price"] == 0
    w = script_buy(monkeypatch, tmp_path, 'market buy item="Small Red Potion" count=5 max=0')
    assert sum(n for _i, n in w.market.bought) == 5               # 12000 a unit: no limit, so it is bought


def test_no_max_at_all_is_still_refused_when_read_and_when_run(monkeypatch: pytest.MonkeyPatch,
                                                              tmp_path: Any) -> None:
    with pytest.raises(script.ScriptError, match="max=0 for no limit"):
        script.parse('market buy item="Small Red Potion" count=5')
    w = World({"Arnebia": 0}, {101: []})
    monkeypatch.setattr(market, "folder", lambda: str(tmp_path))
    b, _lines = real_bot(w)
    with pytest.raises(Stopped):
        market.run(b, "buy", {"names": ["Small Red Potion"], "count": 5})


def test_the_word_partial_buys_lots_that_only_hold_the_words(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    w = script_buy(monkeypatch, tmp_path, 'market buy item="Potion" count=5 max=20000 partial')
    assert sum(n for _i, n in w.market.bought) == 5               # the same line without it buys nothing


def test_partial_is_only_for_buying_with_an_item() -> None:
    for line in ('market buy partial', 'market buy check partial', 'market search item="A" partial'):
        with pytest.raises(script.ScriptError):
            script.parse(line)
    assert script.parse('market buy item="A" count=1 max=0 partial check')[0][0].opts["partial"] is True
