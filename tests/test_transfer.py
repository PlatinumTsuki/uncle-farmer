"""Tools, Arnebia transfer (engine/transfer.py) against a pretend Giant Rock City (tests/transferworld.py)
shaped like the menus read in the game on 2026-11-28."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from conftest import as_bot, stand_in
from transferworld import BONES, MAIN, PAYER, SCEPTER, Character, World, visits
from unclefarmer.engine import chores, crafting, gembreak, town, transfer
from unclefarmer.engine.botparts.base import Stopped

SHARD = "Weapon Enhance Crystal Shard"
EVE = "Eve\x1fS2\x1f300"             # a character of the other server


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    """The city, the transfer set up for Hero (payer) and Bob (main), and the bot's own tested
    Gem Craftsman and Shard Broker code stood in by the numbers read in the game."""
    w = World()
    monkeypatch.setattr(town, "visit", visits(w))

    def open_craftsman(b: Any, role: str, where: str) -> str:
        assert role == "forger", role
        w.screen = ("forger",)
        return "city"

    def buy_shards(b: Any, shard: str, n: int, max_price: int = 0, check_only: bool = False, owed: float = 0,
                   keep_fees: bool = True) -> int:
        spare = w.bag["Arnebia"] - int(b.p.get("gem_keep_arnebia", 20000))
        n = max(0, min(n, spare // 4000))
        w.bag["Arnebia"] -= 4000 * n
        w.bag[shard] = w.bag.get(shard, 0) + n
        return n

    def make_crystals(b: Any, kind: str, level: int, n: int, where: str) -> int:
        per, fee = {1: (1, 160), 2: (4, 640)}[level]
        b.p.setdefault("crystal_recipes", {})["%s %d" % (kind.lower(), level)] = {"shards": per, "fee": fee}
        spare = w.bag["Arnebia"] - int(b.p.get("gem_keep_arnebia", 20000))
        k = max(0, min(n, w.bag.get(SHARD, 0) // per, spare // fee))
        w.bag[SHARD] = w.bag.get(SHARD, 0) - k * per
        w.bag["Arnebia"] -= k * fee
        name = "Level %d %s Enhance Crystal" % (level, kind)
        w.bag[name] = w.bag.get(name, 0) + k
        return k

    def break_some(b: Any, where: str, item: gembreak.Item, n: int) -> int:
        name = next(k for k in w.bag if k.lower() == item.name)
        n = min(n, w.bag[name])
        gives, fee = {1: (1, 80), 2: (4, 320)}[item.level]
        w.bag[name] -= n
        w.bag["Arnebia"] -= n * fee
        w.bag[SHARD] = w.bag.get(SHARD, 0) + n * gives
        return n

    def sell_shards(b: Any, names: Any, at_most: dict[str, int] | None = None) -> int:
        for name in names:
            n = min(w.bag.get(name, 0), (at_most or {}).get(name.lower(), w.bag.get(name, 0)))
            w.bag[name] = w.bag.get(name, 0) - n
            w.bag["Arnebia"] += 3800 * n
        return 1
    monkeypatch.setattr(crafting, "open_craftsman", stand_in(crafting.open_craftsman, open_craftsman))
    monkeypatch.setattr(crafting, "buy_shards", stand_in(crafting.buy_shards, buy_shards))
    monkeypatch.setattr(crafting, "make_crystals", stand_in(crafting.make_crystals, make_crystals))
    monkeypatch.setattr(gembreak, "_break", stand_in(gembreak._break, break_some))  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(town, "sell_shards", stand_in(town.sell_shards, sell_shards))
    monkeypatch.setattr(chores, "char_level", stand_in(chores.char_level, lambda b: 85))
    transfer.save_settings({**transfer.DEFAULTS, "payer": PAYER, "receiver": MAIN, "per_lap": 2, "target": 3})
    return w


def payer(w: World) -> Character:
    return Character(w, PAYER)


def main(w: World) -> Character:
    return Character(w, MAIN, scan={"class": "Priest", "level": 100})


# ---------------------------------------------------------------- two servers
@pytest.mark.parametrize("side", ["give", "take"])
def test_a_half_refuses_two_characters_of_different_servers(world: World, side: str) -> None:
    transfer.save_settings({**transfer.load_settings(), "receiver": EVE})      # the payer is on S1
    b = payer(world) if side == "give" else Character(world, EVE, scan={"class": "Priest", "level": 100})
    with pytest.raises(Stopped, match="two different servers, which don't share the Soul Storehouse"):
        transfer.run(as_bot(b), side)
    assert world.purchases == 0 and world.bag["Arnebia"] == 1_000_000


def test_the_server_the_game_shows_counts_when_the_saved_character_has_none(world: World) -> None:
    transfer.save_settings({**transfer.load_settings(), "payer": "Hero\x1f100", "receiver": EVE})
    with pytest.raises(Stopped, match="two different servers"):
        transfer._lap(as_bot(payer(world)), "give")  # pyright: ignore[reportPrivateUsage]


def test_a_server_nobody_knows_changes_nothing(world: World) -> None:
    transfer.save_settings({**transfer.load_settings(), "payer": "Hero\x1f100", "receiver": EVE})
    lap = transfer._lap(as_bot(Character(world, "Hero\x1f100")), "give")  # pyright: ignore[reportPrivateUsage]
    assert lap.g.type == BONES
    assert transfer.two_servers("Hero\x1f100", EVE) is None and transfer.two_servers(PAYER, "Bob\x1f200") is None
    assert transfer.two_servers(PAYER, MAIN) is None


def state() -> transfer.State:
    return transfer.load_state(transfer.pair_key(PAYER, MAIN))


# ---------------------------------------------------------------- the pieces and the money (pure)
def test_the_two_merchants_lists_are_known_by_type() -> None:
    every = transfer.catalog()
    assert len(every) == 74 and sum(1 for g in every if g.merchant == "weapon_merchant") == 14
    bones = transfer.gear(BONES)
    assert bones is not None and (bones.name, bones.price, bones.level, bones.classes) == (
        "Scepter of Bones", 20000, 30, ("witcher",))
    assert bones.crystal() == "Level 2 Weapon Enhance Crystal" and bones.shard() == SHARD
    helmet = next(g for g in every if g.name == "bronze helmet")
    assert helmet.kind == "Equipment" and helmet.crystal() == "Level 1 Equipment Enhance Crystal"


def test_the_default_is_the_highest_weapon_the_payer_can_use() -> None:
    best = transfer.best("Witcher", 85)
    assert best is not None and best.type == BONES
    low = transfer.best("witcher", 20)
    assert low is not None and low.type == SCEPTER                 # level 30 is too high yet
    assert transfer.best("Witcher", 10) is None
    assert all("witcher" in g.classes for g in transfer.choices("Witcher", 85))
    assert transfer.choices("Witcher", 85)[0].merchant == "weapon_merchant"


def test_the_expected_tries_count_the_levels_a_failure_takes_away() -> None:
    assert transfer.tries_to(0, 2) == pytest.approx(2.0)
    assert transfer.tries_to(0, 3) == pytest.approx(2 + 1 / 0.9)
    t3 = (1 + 0.25 * (1 / 0.9)) / 0.75
    t4 = (1 + 0.4 * t3) / 0.6
    assert transfer.tries_to(0, 5) == pytest.approx(2 + 1 / 0.9 + t3 + t4)
    assert transfer.tries_to(3, 5) == pytest.approx(t3 + t4)
    assert transfer.tries_to(5, 5) == 0 and transfer.tries_to(4, 2) == 0


def test_the_money_kept_back_counts_the_crystals_and_shards_in_the_bag() -> None:
    c = transfer.Costs(fee=3200, per_crystal=4, craft_fee=640, shard_price=4000)
    bare = transfer.money_needed([0], 2, c, crystals=0, shards=0)
    tries = 2 * transfer.SAFETY
    assert bare == int(-(-tries * 3200 // 1)) + 3 * 640 + 3 * 4 * 4000
    assert transfer.money_needed([0], 2, c, crystals=3, shards=0) < bare
    assert transfer.money_needed([0], 2, c, crystals=0, shards=12) == bare - 12 * 4000
    assert transfer.money_needed([2], 2, c, 0, 0) == 0


def test_costs_are_read_ones_first_then_the_ones_seen_in_the_game() -> None:
    bones = transfer.gear(BONES)
    assert bones is not None
    assert transfer.costs(bones, {}) == transfer.Costs(3200, 4, 640, 4000)
    assert transfer.costs(bones, {"weapon 2": {"forge_fee": 2900, "shard_price": 3950}}).fee == 2900
    assert transfer.costs(bones, {"weapon 2": {"forge_fee": True, "shard_price": -3}}) == transfer.Costs(3200, 4, 640, 4000)


# ---------------------------------------------------------------- settings and state
def test_settings_live_in_the_profiles_folder_and_an_old_file_is_read(tmp_path: Any) -> None:
    import os

    from unclefarmer import jsonio, paths
    assert os.path.dirname(transfer.settings_path()) == paths.PROFILES
    jsonio.save(os.path.join(os.path.dirname(paths.SETTINGS), "transfer.json"), {"payer": PAYER, "per_lap": 3})
    assert transfer.load_settings()["payer"] == PAYER and transfer.load_settings()["per_lap"] == 3
    transfer.save_settings({**transfer.DEFAULTS, "payer": MAIN})
    assert transfer.load_settings()["payer"] == MAIN       # the new file from then on


def test_settings_are_kept_within_bounds() -> None:
    transfer.save_settings({"payer": PAYER, "receiver": MAIN, "target": 9, "per_lap": 0, "reserve": -5, "gear": "x"})
    cfg = transfer.load_settings()
    assert (cfg["target"], cfg["per_lap"], cfg["reserve"], cfg["gear"]) == (5, 1, 0, 0)


def test_the_state_survives_its_file_and_bad_values_are_dropped() -> None:
    st = transfer.State(gear=BONES, bought=[1, 2], stored=[717150], crystals={"Level 2 Weapon Enhance Crystal": 3},
                        spent=5, learned={"weapon 2": {"forge_fee": 3200}})
    transfer.save_state("a>b", st)
    again = transfer.load_state("a>b")
    assert again.bought == [1, 2] and again.stored == [717150] and again.gear == BONES
    assert again.crystals == {"Level 2 Weapon Enhance Crystal": 3} and again.learned["weapon 2"]["forge_fee"] == 3200
    odd = transfer.State.from_json({"bought": [1, True, "x"], "crystals": {"a": -1, "b": 2}, "spent": "lots"})
    assert odd.bought == [1] and odd.crystals == {"b": 2} and odd.spent == 0


def test_who_goes_next() -> None:
    assert transfer.next_side(transfer.State()) == "give"
    assert transfer.next_side(transfer.State(stored=[1])) == "take"
    assert transfer.next_side(transfer.State(shards={SHARD: 4}, over=True)) == "take"
    assert transfer.next_side(transfer.State(over=True)) is None


def test_starting_again_keeps_what_is_in_hand() -> None:
    pair = transfer.pair_key(PAYER, MAIN)
    transfer.save_state(pair, transfer.State(gear=BONES, stored=[9], spent=100, received=50, over=True))
    transfer.fresh_start(pair)
    st = transfer.load_state(pair)
    assert st.stored == [9] and st.gear == BONES and st.spent == 0 and st.received == 0 and not st.over


# ---------------------------------------------------------------- a whole lap
def test_a_lap_hands_the_pieces_over_and_only_ours_come_out(world: World) -> None:
    w = world
    note = transfer.give(as_bot(payer(w)))
    st = state()
    assert "2 pieces" in note and st.laps == 1 and st.bought == []
    mine = [n for n in w.soul if n not in (322907, 337641)]
    assert sorted(st.stored) == sorted(mine) and len(mine) == 2
    assert all(r["p"] == 3 for _w, r in (w.soul[n] for n in mine))
    spent = st.spent
    assert spent == 1_000_000 - w.bag["Arnebia"]
    # the main character's own crystals and shards are never broken or sold
    w.bag.update({"Level 2 Weapon Enhance Crystal": 10, SHARD: 50})
    before = w.bag["Arnebia"]
    transfer.take(as_bot(main(w)))
    st = state()
    assert 322907 in w.soul and 337641 in w.soul and len(w.soul) == 2      # the player's own stay
    assert w.bag["Level 2 Weapon Enhance Crystal"] == 10 and w.bag[SHARD] == 50
    assert st.received == w.bag["Arnebia"] - before == 2 * 3 * 4 * 3800 - 2 * 3 * 320
    assert st.pieces == 2 and not st.receiving() and transfer.next_side(st) == "give"
    assert st.gear == 0                                   # nothing in hand: the next lap takes the setting's piece


def test_a_repair_on_the_way_is_not_counted_as_money_given_or_received(
        world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    real, due = town.visit, list[Character]()

    def visit(b: Any, *args: Any, **kwargs: Any) -> Any:
        if due and b is due[0]:                           # the blacksmith, on the way to this NPC
            due.clear()
            w.bag["Arnebia"] -= 1000
            b.gear.spent += 1000
        return real(b, *args, **kwargs)
    monkeypatch.setattr(town, "visit", visit)
    giver = payer(w)
    giver.gear = SimpleNamespace(spent=0)  # type: ignore[attr-defined]
    due.append(giver)
    transfer.give(as_bot(giver))
    assert not due and state().spent == 1_000_000 - w.bag["Arnebia"] - 1000
    w.bag.update({"Level 2 Weapon Enhance Crystal": 10, SHARD: 50})
    taker = main(w)
    taker.gear = SimpleNamespace(spent=0)  # type: ignore[attr-defined]
    due.append(taker)
    before = w.bag["Arnebia"]
    transfer.take(as_bot(taker))
    assert not due and state().received == w.bag["Arnebia"] - before + 1000


def test_a_purchase_is_checked_by_the_bag_and_the_list_stays_open(world: World) -> None:
    w = world
    transfer.give(as_bot(payer(w)))
    purchases = [c for c in w.chosen if c == (1, BONES)]
    assert len(purchases) == 2 and w.chosen.count((1,)) >= 2   # the list was reused: one Purchase per visit
    assert w.purchases == 2


def test_a_failure_from_plus_three_on_is_climbed_again(world: World) -> None:
    w = world
    transfer.save_settings({**transfer.load_settings(), "per_lap": 1, "target": 5})
    w.odds = [True, True, True, False, True, True, False, True]   # +3, fail to +2, +3, +4, fail to +3, +4 ...
    transfer.give(as_bot(payer(w)))
    st = state()
    assert len(st.stored) == 1
    assert w.soul[st.stored[0]][1]["p"] == 5


def test_a_rune_the_page_shows_ticked_is_taken_off_before_forging(world: World) -> None:
    w = world
    w.runes_ticked = True
    w.bag["Weapon Enhance Boost Rune"] = 3
    transfer.give(as_bot(payer(w)))
    assert w.bag["Weapon Enhance Boost Rune"] == 3 and (2, 1) in w.chosen


def test_only_as_many_pieces_as_the_money_finishes_are_bought(world: World) -> None:
    w = world
    w.bag["Arnebia"] = 20000 + 110_000                    # the Gem Maker's reserve is not the transfer's
    transfer.save_settings({**transfer.load_settings(), "per_lap": 5, "target": 3})
    transfer.give(as_bot(payer(w)))
    assert w.purchases == 1


def test_no_money_for_a_piece_ends_the_transfer(world: World) -> None:
    w = world
    w.bag["Arnebia"] = 15000
    note = transfer.give(as_bot(payer(w)))
    st = state()
    assert w.purchases == 0 and st.over and transfer.next_side(st) is None
    assert "can't pay" in note


def test_the_reserve_is_kept(world: World) -> None:
    w = world
    transfer.save_settings({**transfer.load_settings(), "reserve": 990_000})
    transfer.give(as_bot(payer(w)))
    assert w.purchases == 0 and w.bag["Arnebia"] == 1_000_000


def test_arnebia_running_out_mid_way_hands_over_what_has_a_level(world: World,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    transfer.save_settings({**transfer.load_settings(), "per_lap": 3, "target": 3})
    # the budget lets three through, but the arnebia left pays for four tries only
    def nothing(levels: Any, target: int, c: transfer.Costs, crystals: int, shards: int) -> int:
        return 0
    monkeypatch.setattr(transfer, "money_needed", stand_in(transfer.money_needed, nothing))
    w.bag["Arnebia"] = 3 * 20000 + 4 * (4 * 4000 + 640 + 3200)
    transfer.give(as_bot(payer(w)))
    st = state()
    levels = sorted(r["p"] for _wd, r in (w.soul[n] for n in st.stored))
    assert levels and all(lv >= 1 for lv in levels)       # nothing at +0 went in
    zero = [u for u, r in w.gear.items() if r["p"] == 0]
    assert zero and sorted(st.bought) == sorted(zero)    # those at +0 stay with the payer, to finish later
    assert w.recycled == [] and st.over and "can't pay" in st.note
    assert transfer.next_side(st) == "take"              # what went in is still taken out first


def test_the_merchant_s_limit_ends_the_buying_not_the_lap(world: World) -> None:
    w = world
    w.limit = 1
    transfer.give(as_bot(payer(w)))
    st = state()
    assert w.purchases == 1 and len(st.stored) == 1


def test_the_merchant_s_limit_with_nothing_in_hand_waits_half_an_hour(world: World) -> None:
    import time
    w = world
    w.limit = 0
    note = transfer.give(as_bot(payer(w)))
    st = state()
    assert "30 minutes" in note and not st.over and st.waits == 1
    assert st.resume_at == pytest.approx(time.time() + transfer.LIMIT_WAIT, abs=5)
    assert transfer.next_side(st) == "give"


def test_the_merchant_refusing_again_and_again_ends_it(world: World) -> None:
    w = world
    w.limit = 0
    for _round in range(transfer.LIMIT_WAITS_MOST):
        transfer.give(as_bot(payer(w)))
    assert state().waits == transfer.LIMIT_WAITS_MOST and not state().over
    note = transfer.give(as_bot(payer(w)))
    assert state().over and "later" in note


def test_a_lap_that_buys_again_forgets_the_waits(world: World) -> None:
    w = world
    w.limit = 0
    transfer.give(as_bot(payer(w)))
    w.limit = None
    transfer.give(as_bot(payer(w)))
    st = state()
    assert st.waits == 0 and st.resume_at == 0.0 and st.stored


def test_a_full_soul_storehouse_keeps_the_rest_for_the_next_lap(world: World) -> None:
    w = world
    w.capacity = 3                                        # the player's two pieces and one place
    b = payer(w)
    transfer.give(as_bot(b))
    st = state()
    assert len(st.stored) == 1 and len(st.bought) == 1 and not st.over
    assert st.learned["soul"]["capacity"] == 3
    assert any("Soul Storehouse is full" in line and "1 pieces wait" in line for line in b.logged)


def test_a_known_size_keeps_a_lap_to_what_goes_in(world: World) -> None:
    w = world
    w.capacity = 4                                        # two places for the transfer
    transfer.save_settings({**transfer.load_settings(), "per_lap": 4})
    transfer.give(as_bot(payer(w)))                       # learns the size: 2 in, 2 waiting
    assert w.purchases == 4 and len(state().stored) == 2
    transfer.take(as_bot(main(w)))
    transfer.give(as_bot(payer(w)))                       # the 2 waiting go in; none bought for no place
    st = state()
    assert w.purchases == 4 and len(st.stored) == 2 and st.bought == []
    transfer.take(as_bot(main(w)))
    transfer.give(as_bot(payer(w)))                       # 2 places: 2 bought, not 4
    assert w.purchases == 6 and len(state().stored) == 2


def test_a_storehouse_with_no_place_left_ends_with_its_reason(world: World) -> None:
    w = world
    pair = transfer.pair_key(PAYER, MAIN)
    transfer.save_state(pair, transfer.State(learned={"soul": {"capacity": 2}}, proven=[BONES]))
    note = transfer.give(as_bot(payer(w)))
    assert w.purchases == 0 and state().over and "free some places" in note


def test_the_wrong_class_stops_and_ends_the_transfer(world: World) -> None:
    w = world
    w.class_ok = False
    with pytest.raises(Stopped):
        transfer.give(as_bot(payer(w)))
    st = state()
    assert st.over and "class" in st.note


def test_a_piece_not_for_the_payer_is_never_bought(world: World) -> None:
    w = world
    transfer.save_settings({**transfer.load_settings(), "gear": 8317})      # the Ivy Staff: mage and elf
    with pytest.raises(Stopped, match="class"):
        transfer.give(as_bot(payer(w)))
    assert w.purchases == 0


def test_only_the_payer_gives_and_only_the_main_character_takes(world: World) -> None:
    w = world
    with pytest.raises(Stopped, match="logged in"):
        transfer.give(as_bot(main(w)))
    with pytest.raises(Stopped, match="logged in"):
        transfer.take(as_bot(payer(w)))
    assert w.chosen == []


def test_an_older_agent_is_refused_before_anything(world: World) -> None:
    w = world
    b = payer(w)
    b.agent_version = 50
    with pytest.raises(Stopped, match="newer agent"):
        transfer.give(as_bot(b))
    assert w.chosen == []


def test_nothing_set_up_is_refused() -> None:
    transfer.save_settings(transfer.DEFAULTS)
    with pytest.raises(Stopped, match="set the arnebia transfer up"):
        transfer.give(as_bot(payer(World())))


# ---------------------------------------------------------------- carrying on
def test_pieces_left_at_plus_zero_are_finished_at_the_next_start(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    pair = transfer.pair_key(PAYER, MAIN)
    transfer.save_settings({**transfer.load_settings(), "per_lap": 1})
    w.gear[555] = {"type": BONES, "p": 0, "n": 0}
    transfer.save_state(pair, transfer.State(gear=BONES, bought=[555], over=False))
    transfer.give(as_bot(payer(w)))
    st = state()
    assert w.purchases == 0 and st.bought == [] and len(st.stored) == 1   # finished, not bought again


def test_a_lap_stopped_half_way_carries_on_without_buying_twice(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    real = transfer.forge

    def stop_at_first(b: Any, lap: transfer.Lap, uid: int) -> transfer.Try:
        raise Stopped("stopped by you")
    monkeypatch.setattr(transfer, "forge", stand_in(transfer.forge, stop_at_first))
    with pytest.raises(Stopped):
        transfer.give(as_bot(payer(w)))
    st = state()
    # one bought: the rest waits until the Forger has taken this piece from this payer once
    assert len(st.bought) == 1 and st.stored == [] and st.spent >= 20000
    monkeypatch.setattr(transfer, "forge", real)
    transfer.give(as_bot(payer(w)))
    st = state()
    assert w.purchases == 2 and len(st.stored) == 2 and st.bought == []


def test_pieces_in_hand_keep_their_type_when_the_setting_changes(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    monkeypatch.setattr(transfer, "enhance", stand_in(transfer.enhance, lambda b, lap: "money"))
    monkeypatch.setattr(transfer, "deposit", stand_in(transfer.deposit, lambda b, lap, uids: ""))
    transfer.give(as_bot(payer(w)))
    assert state().gear == BONES and state().bought
    transfer.save_settings({**transfer.load_settings(), "gear": SCEPTER})
    lap = transfer._lap(as_bot(payer(w)), "give")  # pyright: ignore[reportPrivateUsage]
    assert lap.g.type == BONES


def test_a_piece_sold_by_hand_meanwhile_is_forgotten(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    pair = transfer.pair_key(PAYER, MAIN)
    transfer.save_state(pair, transfer.State(gear=BONES, bought=[424242]))
    transfer.save_settings({**transfer.load_settings(), "per_lap": 1})
    b = payer(w)
    transfer.give(as_bot(b))
    assert any("aren't in the bag any more" in line for line in b.logged)
    assert 424242 not in state().bought and w.purchases == 1


def test_a_stored_piece_taken_out_by_hand_is_forgotten(world: World) -> None:
    w = world
    pair = transfer.pair_key(PAYER, MAIN)
    transfer.save_state(pair, transfer.State(gear=BONES, stored=[999]))
    b = main(w)
    transfer.take(as_bot(b))
    assert state().stored == [] and any("isn't there any more" in line for line in b.logged)
    assert len(w.soul) == 2


def test_a_bag_too_heavy_to_take_everything_out_goes_round_again(world: World) -> None:
    w = world
    transfer.save_settings({**transfer.load_settings(), "per_lap": 3})
    transfer.give(as_bot(payer(w)))
    assert len(state().stored) == 3
    w.overweight_after = 1
    transfer.take(as_bot(main(w)))
    st = state()
    assert st.pieces == 3 and st.stored == [] and not st.receiving()


def test_crystals_and_shards_left_from_a_stopped_take_are_finished_first(world: World) -> None:
    w = world
    pair = transfer.pair_key(PAYER, MAIN)
    w.bag.update({"Level 2 Weapon Enhance Crystal": 5, SHARD: 7})
    transfer.save_state(pair, transfer.State(gear=BONES, crystals={"Level 2 Weapon Enhance Crystal": 2},
                                             shards={SHARD: 3}))
    transfer.take(as_bot(main(w)))
    # 2 broken into 8 shards; the 3 left to sell and those 8 sold: the player's own 4 stay
    assert w.bag["Level 2 Weapon Enhance Crystal"] == 3 and w.bag[SHARD] == 4
    assert not state().receiving()


def test_a_menu_without_the_piece_chooses_nothing(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    transfer.save_settings({**transfer.load_settings(), "gear": transfer.gear(BONES).type + 0})  # type: ignore[union-attr]
    real_top = w.top

    def no_bones() -> dict[str, Any] | None:
        top = real_top()
        if top and w.screen == ("buy_list",):
            top["rows"] = [r for r in top["rows"] if r[0].get("cmd") != [1, BONES]]
        return top
    monkeypatch.setattr(w, "top", no_bones)
    with pytest.raises(Stopped, match="doesn't sell"):
        transfer.give(as_bot(payer(w)))
    assert w.purchases == 0


# ---------------------------------------------------------------- a stop at the worst moment
class Once:
    """Raise Stopped the first time, as a Stop or a lost game does, then do the real thing."""

    def __init__(self, real: Any) -> None:
        self.real, self.done = real, False

    def __call__(self, *a: Any, **k: Any) -> Any:
        if not self.done:
            self.done = True
            raise Stopped("stopped by you")
        return self.real(*a, **k)


def test_a_stop_right_after_a_purchase_keeps_the_piece_the_transfer_s(world: World,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    monkeypatch.setattr(transfer, "_new_piece", Once(transfer._new_piece))  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(Stopped):
        transfer.give(as_bot(payer(w)))
    assert w.purchases == 1 and state().pending["kind"] == "buy" and state().bought == []
    assert transfer.next_side(state()) == "give"
    transfer.give(as_bot(payer(w)))
    st = state()
    assert w.purchases == 2 and len(st.stored) == 2 and st.pending == {}     # adopted, then the second one


def test_a_stop_right_after_a_deposit_still_notes_its_storage_number(world: World,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    monkeypatch.setattr(transfer, "said_after", Once(transfer.said_after))
    with pytest.raises(Stopped):
        transfer.give(as_bot(payer(w)))
    st = state()
    assert st.pending["kind"] == "deposit" and len(w.soul) == 3
    transfer.give(as_bot(payer(w)))
    st = state()
    mine = [n for n in w.soul if n not in (322907, 337641)]
    # the stopped deposit's number noted, the lap made up to its two pieces in hand meanwhile
    assert sorted(st.stored) == sorted(mine) and len(mine) == 3 and st.pending == {}


def test_a_stop_right_after_a_take_out_still_breaks_that_piece(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    transfer.give(as_bot(payer(w)))
    monkeypatch.setattr(transfer, "_new_piece", Once(transfer._new_piece))  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(Stopped):
        transfer.take(as_bot(main(w)))
    assert state().pending["kind"] == "take" and transfer.next_side(state()) == "take"
    transfer.take(as_bot(main(w)))
    st = state()
    assert st.pieces == 2 and not st.receiving() and len(w.soul) == 2


def test_a_stop_right_after_a_breakdown_still_counts_its_crystals(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    transfer.give(as_bot(payer(w)))
    left = w.bag.get("Level 2 Weapon Enhance Crystal", 0)  # the payer's own crystal left from its stock (one bag here)
    monkeypatch.setattr(transfer, "_arrived", Once(transfer._arrived))  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(Stopped):
        transfer.take(as_bot(main(w)))
    assert state().pending["kind"] == "breakdown"
    transfer.take(as_bot(main(w)))
    st = state()
    assert st.pieces == 2 and not st.receiving()
    assert w.bag.get("Level 2 Weapon Enhance Crystal", 0) == left and w.bag.get(SHARD, 0) == 0   # ours all sold


def test_an_unread_storage_list_is_never_taken_for_an_empty_one(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    real = w.top

    def slow() -> dict[str, Any] | None:
        return None if w.screen == ("soul_take",) else real()
    monkeypatch.setattr(w, "top", slow)
    with pytest.raises(Stopped, match="list didn't open"):
        transfer.give(as_bot(payer(w)))
    assert len(w.soul) == 2                                 # nothing went in on a guess
    st = state()
    assert st.stored == [] and len(st.bought) == 2           # the pieces are still the payer's
    pair = transfer.pair_key(PAYER, MAIN)
    transfer.save_state(pair, transfer.State(gear=BONES, stored=[337641]))
    with pytest.raises(Stopped, match="list didn't open"):
        transfer.take(as_bot(main(w)))
    assert state().stored == [337641] and 337641 in w.soul  # kept, never dropped for a slow answer


def test_an_empty_storage_is_read_as_empty(world: World) -> None:
    w = world
    w.soul.clear()
    transfer.give(as_bot(payer(w)))
    assert len(state().stored) == 2


def test_two_new_pieces_of_that_name_and_none_is_taken_for_ours(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    transfer.save_settings({**transfer.load_settings(), "per_lap": 1})
    real = w._deposit  # pyright: ignore[reportPrivateUsage]

    def with_the_player_s(u: int) -> None:
        real(u)
        w.soul[999999] = ("Ivy Scepter of yours;common ; bound", {"type": BONES, "p": 9})   # put in by hand meanwhile
        w.soul[999998] = ("Scepter of Bones;common ; bound", {"type": BONES, "p": 9})
    monkeypatch.setattr(w, "_deposit", with_the_player_s)
    b = payer(w)
    transfer.give(as_bot(b))
    assert state().stored == [] and any("take it out by hand" in line for line in b.logged)


def test_the_main_character_s_own_reserve_doesn_t_hold_the_crystals_back(world: World) -> None:
    w = world
    transfer.give(as_bot(payer(w)))
    w.bag["Arnebia"] = 500                                   # the main character is poor
    m = main(w)
    m.p["gem_keep_arnebia"] = 50000
    seen: list[int] = []
    real = gembreak._break  # pyright: ignore[reportPrivateUsage]

    def spy(b: Any, where: str, item: gembreak.Item, n: int) -> int:
        seen.append(crafting.spare_arnebia(b))
        return real(b, where, item, n)
    import unclefarmer.engine.gembreak as gb
    gb._break = spy  # type: ignore[assignment]  # pyright: ignore[reportPrivateUsage]
    try:
        transfer.take(as_bot(m))
    finally:
        gb._break = real  # pyright: ignore[reportPrivateUsage]
    assert seen and seen[0] == 500 and state().pieces == 2


def test_a_half_s_reserve_is_put_back_when_the_half_ends(world: World) -> None:
    """The payer's give and the main character's take set the reserve for their own half only: what a script's
    restock reads after them is the character's own number (the supply restock reads it too)."""
    w = world
    p = payer(w)
    p.p["gem_keep_arnebia"] = 31000
    transfer.give(as_bot(p))
    assert p.p["gem_keep_arnebia"] == 31000
    m = main(w)
    m.p["gem_keep_arnebia"] = 50000
    transfer.take(as_bot(m))
    assert m.p["gem_keep_arnebia"] == 50000


def test_a_half_that_stops_puts_the_reserve_back_too(world: World) -> None:
    w = world
    w.class_ok = False
    p = payer(w)
    p.p["gem_keep_arnebia"] = 31000
    with pytest.raises(Stopped):
        transfer.give(as_bot(p))
    assert p.p["gem_keep_arnebia"] == 31000


def test_a_half_s_reserve_leaves_no_trace_in_a_saved_profile(world: World) -> None:
    from unclefarmer import settings
    w = world
    p = payer(w)
    p.p = settings.Saved(dict(settings.PROFILE_DEFAULTS, gem_keep_arnebia=31000, scan={"class": "Witcher", "level": 85}))
    transfer.give(as_bot(p))
    assert p.p["gem_keep_arnebia"] == 31000
    assert p.p.base["gem_keep_arnebia"] == 31000


def test_a_payer_whose_class_isn_t_known_buys_nothing(world: World) -> None:
    w = world
    b = Character(w, PAYER, scan={"level": 85})
    with pytest.raises(Stopped, match="scan the payer"):
        transfer.give(as_bot(b))
    assert w.purchases == 0


def test_the_first_piece_proves_the_forger_takes_it_before_the_rest_is_bought(world: World) -> None:
    w = world
    w.class_ok = False
    transfer.save_settings({**transfer.load_settings(), "per_lap": 5})
    with pytest.raises(Stopped, match="class"):
        transfer.give(as_bot(payer(w)))
    assert w.purchases == 1                                  # one piece at stake, not five


def test_a_forger_asking_for_other_crystals_forges_nothing(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    real = w._rows_forge_page  # pyright: ignore[reportPrivateUsage]

    def other(s: tuple[Any, ...]) -> list[list[dict[str, Any]]]:
        rows = real(s)
        rows[0][0]["raw"] = rows[0][0]["raw"].replace("Level 2 Weapon", "Level 3 Weapon")
        return rows
    monkeypatch.setattr(w, "_rows_forge_page", other)
    with pytest.raises(Stopped, match="not the ones"):
        transfer.give(as_bot(payer(w)))
    assert all(r["p"] == 0 for r in w.gear.values())


def test_a_piece_the_forger_doesn_t_list_stops_after_two_looks(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    real = w._rows_forge_list  # pyright: ignore[reportPrivateUsage]
    def other_piece(s: tuple[Any, ...]) -> list[list[dict[str, Any]]]:
        return [[{"options": ["something else"], "cmd": [2, 1, 0, 0]}]]
    monkeypatch.setattr(w, "_rows_forge_list", other_piece)
    with pytest.raises(Stopped, match="doesn't list"):
        transfer.give(as_bot(payer(w)))
    assert real is not None and w.purchases == 1



# ---------------------------------------------------------------- an unread bag, a slow one, the other side's action
def test_an_unread_equipment_list_forgets_no_piece(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    transfer.save_settings({**transfer.load_settings(), "per_lap": 1})
    pair = transfer.pair_key(PAYER, MAIN)
    w.gear[555] = {"type": BONES, "p": 2, "n": 1}
    transfer.save_state(pair, transfer.State(gear=BONES, bought=[555], spent=10))
    b = payer(w)
    real = b.a.json
    b.a.json = lambda line: {"ok": False, "error": "noworld"} if line == "mem equipment" else real(line)  # type: ignore[method-assign]
    with pytest.raises(Stopped, match="equipment the bag holds"):
        transfer.give(as_bot(b))
    st = state()
    assert st.bought == [555] and st.spent == 10 and w.purchases == 0


def test_an_unread_bag_at_the_end_never_spoils_the_totals(world: World) -> None:
    w = world
    b = payer(w)
    b.bag_unread = True                                   # the game sent no bag (a lost game, a login not done)
    with pytest.raises(Stopped):
        transfer.give(as_bot(b))
    assert state().spent == 0 and w.purchases == 0


def test_the_payer_s_unfinished_deposit_comes_before_the_main_character(world: World) -> None:
    st = transfer.State(gear=BONES, stored=[717150], pending={"kind": "deposit", "uid": 5, "before": [1]})
    assert transfer.next_side(st) == "give"
    st = transfer.State(gear=BONES, pending={"kind": "breakdown", "uid": 5, "crystal": "x", "had": 0})
    assert transfer.next_side(st) == "take"


def test_a_half_never_settles_the_other_side_s_action(world: World) -> None:
    w = world
    pair = transfer.pair_key(PAYER, MAIN)
    transfer.save_state(pair, transfer.State(gear=BONES, bought=[777], pending={"kind": "deposit", "uid": 777,
                                                                                  "before": [322907, 337641]}))
    lap = transfer._lap(as_bot(main(w)), "take")  # pyright: ignore[reportPrivateUsage]
    transfer.settle(as_bot(main(w)), lap, "take")
    st = state()
    assert st.pending["kind"] == "deposit" and st.bought == [777]   # the payer's: left for its own half


def test_a_purchase_slow_to_show_stays_in_hand_and_is_adopted(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    real = transfer._new_piece  # pyright: ignore[reportPrivateUsage]
    calls = {"n": 0}

    def slow(b: Any, g: transfer.Gear, before: Any) -> int | None:
        calls["n"] += 1
        return None if calls["n"] == 1 else real(b, g, before)     # the bag hadn't shown it yet
    monkeypatch.setattr(transfer, "_new_piece", slow)
    with pytest.raises(Stopped, match="didn't show in the bag"):
        transfer.give(as_bot(payer(w)))
    assert state().pending["kind"] == "buy" and w.purchases == 1
    transfer.give(as_bot(payer(w)))
    st = state()
    assert st.pending == {} and len(st.stored) == 2 and w.purchases == 2


def test_a_take_out_slow_to_show_is_settled_by_the_next_half(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world
    transfer.give(as_bot(payer(w)))
    real = transfer._new_piece  # pyright: ignore[reportPrivateUsage]
    calls = {"n": 0}

    def slow(b: Any, g: transfer.Gear, before: Any) -> int | None:
        calls["n"] += 1
        return None if calls["n"] == 1 else real(b, g, before)
    monkeypatch.setattr(transfer, "_new_piece", slow)
    with pytest.raises(Stopped):
        transfer.take(as_bot(main(w)))
    assert state().pending["kind"] == "take"
    transfer.take(as_bot(main(w)))
    st = state()
    assert st.pieces == 2 and not st.receiving()


# ---------------------------------------------------------------- a breakdown list without the piece
def _smith_list_misses(w: World, times: int) -> list[int]:
    """The Blacksmith's breakdown list comes up empty the first `times` times it is asked for."""
    real_rows, real_open = w._rows_smith_list, w._on_smith  # pyright: ignore[reportPrivateUsage]
    opened: list[int] = []

    def open_list(s: tuple[Any, ...], cmd: tuple[int, ...]) -> None:
        opened.append(1)
        real_open(s, cmd)

    def rows(s: tuple[Any, ...]) -> list[list[dict[str, Any]]]:
        return [[{"options": ["(nothing yet)"], "flags": 0}]] if len(opened) <= times else real_rows(s)
    w._on_smith = open_list  # pyright: ignore[reportPrivateUsage]
    w._rows_smith_list = rows  # pyright: ignore[reportPrivateUsage]
    return opened


def test_a_piece_missing_once_from_the_breakdown_list_is_asked_for_again(world: World) -> None:
    """Seen in a player's game: 16 pieces broken, then the 17th wasn't on the list in time (and
    broken at once on the next Start)."""
    w = world
    transfer.give(as_bot(payer(w)))
    _smith_list_misses(w, 1)
    b = main(w)
    transfer.take(as_bot(b))
    st = state()
    assert st.pieces == 2 and not st.receiving() and st.taken == []
    assert any("asking once more" in line for line in b.logged)
    assert any("not on the breakdown list" in why for why in b.noted)   # the menu seen, in dialogs.log


def test_a_piece_missing_twice_from_the_breakdown_list_stops_with_it_kept(world: World) -> None:
    w = world
    transfer.give(as_bot(payer(w)))
    _smith_list_misses(w, 99)
    b = main(w)
    with pytest.raises(Stopped, match="didn't list the piece"):
        transfer.take(as_bot(b))
    st = state()
    assert len(st.taken) == 2 and st.pieces == 0          # nothing lost: the next Start breaks them
    assert sum("not on the breakdown list" in why for why in b.noted) == transfer.LIST_TRIES


# ---------------------------------------------------------------- a merchant's list that doesn't open
def _merchant_list_misses(w: World, times: int) -> list[int]:
    """Purchase is chosen, and the merchant's list stays away the first `times` times."""
    real_rows, real_open = w._rows_buy_list, w._on_merchant  # pyright: ignore[reportPrivateUsage]
    opened: list[int] = []

    def open_list(s: tuple[Any, ...], cmd: tuple[int, ...]) -> None:
        if cmd == (1,):
            opened.append(1)
        real_open(s, cmd)

    def rows(s: tuple[Any, ...]) -> list[list[dict[str, Any]]]:
        return [[{"options": ["(nothing yet)"], "flags": 0}]] if len(opened) <= times else real_rows(s)
    w._on_merchant = open_list  # pyright: ignore[reportPrivateUsage]
    w._rows_buy_list = rows  # pyright: ignore[reportPrivateUsage]
    return opened


def test_a_merchant_s_list_that_didn_t_open_once_is_asked_for_again(world: World) -> None:
    """Seen in the game: Purchase chosen, no list within 3 s, on a lap where every lap before had it."""
    w = world
    opened = _merchant_list_misses(w, 1)
    b = payer(w)
    transfer.give(as_bot(b))
    assert len(opened) >= 2 and state().stored                # bought and stored after the second ask
    assert any("asking once more" in line for line in b.logged)
    assert any("the Purchase list didn't open" in why for why in b.noted)


def test_a_merchant_s_list_that_never_opens_stops_with_nothing_bought(world: World) -> None:
    w = world
    _merchant_list_misses(w, 99)
    b = payer(w)
    with pytest.raises(Stopped, match="merchant's list didn't open"):
        transfer.give(as_bot(b))
    assert state().stored == [] and state().spent == 0


def test_a_missed_menu_says_how_far_the_npc_was() -> None:
    seen = {"ok": True, "self": {"x": 10.0, "y": 10.0},
            "entities": [{"name": "Weapon Merchant", "x": 13.0, "y": 14.0}]}
    lines: list[str] = []
    noted: list[str] = []
    from types import SimpleNamespace

    def log(text: str, speak: bool = False) -> None:
        lines.append(text)

    def note(d: dict[str, Any], why: str) -> None:
        noted.append(why)

    def read(line: str) -> dict[str, Any]:
        return seen

    def closed() -> dict[str, Any]:
        return {"open": 0}
    b = SimpleNamespace(a=SimpleNamespace(json=read), log=log, note_dialog=note, dialog=closed)
    transfer._missed(as_bot(b), "Weapon Merchant", "the Purchase list didn't open")  # pyright: ignore[reportPrivateUsage]
    assert lines == ["Weapon Merchant was 5.0 yards off; menu open: none"] and noted == []
    seen["entities"] = []
    transfer._missed(as_bot(b), "Weapon Merchant", "the Purchase list didn't open")  # pyright: ignore[reportPrivateUsage]
    assert lines[-1] == "Weapon Merchant was not in sight; menu open: none"
