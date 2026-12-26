"""Reproduction tests: a potion chosen by name runs out, and a restock row that brings nothing
keeps "Stop when the potions run out" from stopping.

The real Bot (and, for the end-to-end ones, the real Run) against the pretend game of
tests/simgame.py, over a real AgentLink: only the game is faked. Invented names only.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from typing import Any

import pytest

import simgame
from unclefarmer import paths, settings
from unclefarmer.engine import dungeon, pets
from unclefarmer.engine.bot import Bot
from unclefarmer.engine.botparts.base import Stopped
from unclefarmer.link import AgentLink

LARGE, MEDIUM, BLUE = "Large Red Potion", "Medium Red Potion", "Large Blue Potion"
PET_LARGE, PET_MEDIUM = "Pet Large Red Potion", "Pet Medium Red Potion"

SimEnv = Callable[..., simgame.SimGame]


def as_the_game_keeps_slots(game: simgame.SimGame) -> None:
    """The client keeps a hotkey's [item type, bag uid] when the stack is used up (game.i: d(II)
    removes the bag row, nothing touches the slot map aj): pressing it then sends nothing."""
    w = game.world

    def slots() -> dict[str, list[int]]:
        return {k: [w.type_of(n), 900000 + w.type_of(n)] for k, n in w.hotkeys.items()}
    w.slots = slots  # type: ignore[method-assign]


def real_bot(game: simgame.SimGame, **profile: Any) -> tuple[Bot, list[str]]:
    as_the_game_keeps_slots(game)
    lines: list[str] = []
    link = AgentLink(pid=os.getpid(), run_dir=paths.AGENT_RUN)
    p = dict(settings.PROFILE_DEFAULTS, **profile)

    def log(line: str, speak: bool = False, **_kw: object) -> None:
        lines.append(line)
    bot = Bot(link, p, log, threading.Event(), clock=game.clock)
    return bot, lines


def farming(bot: Bot) -> None:
    bot.farm_filter = (None, "", "", [])


def hurt(game: simgame.SimGame, share: float = 0.3) -> None:
    game.world.hp = game.world.maxhp * share


def watch_twice(bot: Bot, game: simgame.SimGame) -> None:
    """What two looks a few seconds apart do: the potions read, then watched."""
    for _i in range(2):
        bot.potion("hp")
        bot.watch_potions(game.clock.time())
        game.clock.advance(4)


# ---- the chosen potion runs out
def test_chosen_chosen_red_runs_out_no_other_red_on_a_hotkey_is_drunk(sim_env: SimEnv) -> None:
    game = sim_env(monsters=0)
    w = game.world
    w.hotkeys.update({"4": MEDIUM})
    w.bag = {MEDIUM: 100, BLUE: 100}                     # the Large Red is used up, its hotkey stays
    bot, lines = real_bot(game, hp_potion=LARGE)
    hurt(game)
    bot.look_after()
    assert w.bag[MEDIUM] == 100, "another potion was drunk in the chosen one's place"
    assert said(lines, "Large Red Potion is used up") == 1


def test_chosen_chosen_red_runs_out_no_other_red_in_the_bag_is_drunk(sim_env: SimEnv) -> None:
    game = sim_env(monsters=0)
    w = game.world
    w.bag = {MEDIUM: 100, BLUE: 100}
    bot, _lines = real_bot(game, hp_potion=LARGE)
    bot.agent_act = True                                 # agent 40: `use <uid>`
    hurt(game)
    bot.look_after()
    assert w.bag[MEDIUM] == 100


def test_chosen_chosen_blue_runs_out_no_other_blue_is_drunk(sim_env: SimEnv) -> None:
    game = sim_env(monsters=0)
    w = game.world
    w.hotkeys.update({"4": "Medium Blue Potion"})
    w.bag = {LARGE: 100, "Medium Blue Potion": 100}
    bot, lines = real_bot(game, mp_potion=BLUE)
    game.clock.advance(100)
    bot._mp_potion({"sheet": {"mp": 4000, "maxmp": 40000, "age": 0}}, game.clock.time())  # pyright: ignore[reportPrivateUsage]
    assert w.bag["Medium Blue Potion"] == 100
    assert said(lines, "Large Blue Potion is used up") == 1


def test_chosen_chosen_pet_red_runs_out_the_pet_gets_no_other(sim_env: SimEnv) -> None:
    game = sim_env(monsters=0)
    w = game.world
    w.with_pet()
    w.hotkeys["3"] = PET_LARGE
    w.hotkeys["4"] = PET_MEDIUM
    w.bag = {PET_MEDIUM: 50, LARGE: 100, BLUE: 100}
    w.use = lambda item: bool(w.bag.__setitem__(item, w.bag[item] - 1) or True) if w.bag.get(item) else False  # type: ignore[method-assign]
    bot, _lines = real_bot(game, pet_hp_potion=PET_LARGE)
    game.clock.advance(100)
    assert not pets._drink(bot, "pet_hp", 30.0, 120000, "HP")  # pyright: ignore[reportPrivateUsage]
    assert w.bag[PET_MEDIUM] == 50


def test_chosen_used_up_since_the_last_reading_is_noticed_in_seconds(sim_env: SimEnv) -> None:
    """The bag is read once a minute: a chosen potion that runs out right after a reading is
    drunk until it is gone, then nothing else is drunk in its place."""
    game = sim_env(monsters=0)
    w = game.world
    w.hotkeys.update({"4": MEDIUM})
    w.bag = {LARGE: 2, MEDIUM: 100, BLUE: 100}
    bot, _lines = real_bot(game, hp_potion=LARGE, hp_below=80, hp_cooldown=10)
    for _i in range(4):                                  # 30 seconds of being hurt
        hurt(game)
        bot.look_after()
        game.clock.advance(10)
    assert w.bag[LARGE] == 0 and w.bag[MEDIUM] == 100


def test_chosen_end_to_end_a_farm_drinks_nothing_else_after_the_chosen_potion(sim_env: SimEnv) -> None:
    settings.save_profile(simgame.NAME, dict(settings.PROFILE_DEFAULTS, hp_potion=LARGE))
    game = sim_env()
    w = game.world
    as_the_game_keeps_slots(game)
    w.hotkeys.update({"4": MEDIUM})
    w.bag = {LARGE: 1, MEDIUM: 300, BLUE: 400, "Arnebia": 5000}
    s = simgame.Soak(game, "end_at here\nfarm minutes=4", watchdog=120)
    for half in range(1, 8):
        s.mark(half / 2.0, lambda: hurt(game))
    s.go()
    assert w.bag[LARGE] == 0
    assert w.bag[MEDIUM] == 300, (s.reason, list(s.lines)[-15:])


def test_chosen_dungeon_supplies_still_name_the_chosen_potion(sim_env: SimEnv) -> None:
    """The dungeon's supply rows top up the potion the profile names, run out or not - never the one
    drunk meanwhile."""
    game = sim_env(monsters=0)
    game.world.bag = {MEDIUM: 100, BLUE: 100}
    bot, _lines = real_bot(game, hp_potion=LARGE)
    assert dungeon.supply_item(bot, "hp", dungeon.config(bot.p)) == LARGE


def test_old_profile_with_a_typed_key_whose_potion_ran_out(sim_env: SimEnv) -> None:
    """A typed key with nothing on it does nothing in the game: the best other one is drunk, said once."""
    game = sim_env(monsters=0)
    w = game.world
    w.hotkeys.update({"4": MEDIUM})
    w.bag = {MEDIUM: 100, BLUE: 100}                     # hotkey 1 still points at the used-up Large Red
    bot, lines = real_bot(game, hp_key="1")
    assert bot.potion("hp") == ("4", MEDIUM)
    hurt(game)
    bot.look_after()
    assert w.bag[MEDIUM] == 99
    bot.potion("hp")
    assert said(lines, "nothing is left on key 1") == 1


def test_an_empty_typed_key_never_replaces_a_potion_chosen_by_name(sim_env: SimEnv) -> None:
    game = sim_env(monsters=0)
    w = game.world
    w.hotkeys.update({"4": MEDIUM})
    w.bag = {MEDIUM: 100, BLUE: 100}
    bot, _lines = real_bot(game, hp_key="1", hp_potion=LARGE)
    assert bot.potion("hp") == (None, None)
    w.bag[LARGE] = 5
    bot.potion_slots = None
    assert bot.potion("hp") == ("1", LARGE)               # the slot keeps its potion's kind: on the key again


def test_a_potion_of_ours_is_never_taken_for_the_pet_s(sim_env: SimEnv) -> None:
    """`use` picked the pet's potion when ours of the same name was gone (its name contains ours)."""
    game = sim_env(monsters=0)
    w = game.world
    w.bag = {PET_LARGE: 50}
    bot, _lines = real_bot(game)
    bot.agent_act = True
    assert bot.use_item(LARGE) is False
    assert w.bag[PET_LARGE] == 50


# ---- a row that brings nothing
NOTHING_COMES = {
    "unticked": [{"item": LARGE, "min": 30, "stock": 200, "source": "buy", "on": False}],
    "just tell me": [{"item": LARGE, "min": 30, "stock": 200, "source": "tell", "on": True}],
    "never refilled (fewer than 0)": [{"item": LARGE, "min": 0, "stock": 200, "source": "buy", "on": True}],
    "filled up to 0": [{"item": LARGE, "min": 30, "stock": 0, "source": "buy", "on": True}],
}


@pytest.mark.parametrize("row", list(NOTHING_COMES))
def test_stop_end_to_end_a_farm_stops_when_the_row_brings_nothing(sim_env: SimEnv, row: str) -> None:
    settings.save_profile(simgame.NAME, dict(settings.PROFILE_DEFAULTS, restock=NOTHING_COMES[row]))
    game = sim_env()
    w = game.world
    w.bag[LARGE] = 40
    s = simgame.Soak(game, "end_at here\nfarm minutes=4", watchdog=120)
    s.mark(1.0, lambda: w.bag.__setitem__(LARGE, 0))
    s.go()
    assert s.reason == "out of red potions - stopping", (s.reason, list(s.lines)[-15:])


def test_stop_end_to_end_practice_wanted_but_out_of_reach_still_ends_as_a_potion_stop(sim_env: SimEnv) -> None:
    """"Practise in the secret room instead": from a map no instructor can be reached from, the
    run tries, says why it couldn't and ends for want of potions, never farming on."""
    settings.save_profile(simgame.NAME, dict(settings.PROFILE_DEFAULTS, restock=NOTHING_COMES["unticked"],
                                             practise_when_out_of_potions=True))
    game = sim_env()
    w = game.world
    w.bag[LARGE] = 40
    s = simgame.Soak(game, "end_at here\nfarm minutes=4", watchdog=120)
    s.mark(1.0, lambda: w.bag.__setitem__(LARGE, 0))
    s.go()
    lines = list(s.lines)
    assert not s.timed_out and s.reason == "out of red potions - stopping", (s.reason, lines[-20:])
    assert any("practising in the secret room instead" in line for line in lines), lines[-20:]
    assert any("couldn't practise in the secret room" in line for line in lines), lines[-20:]
    assert not any("finished farming" in line for line in lines)


BUY = [{"item": LARGE, "min": 30, "stock": 200, "source": "buy", "on": True}]
STORE = [{"item": LARGE, "min": 30, "stock": 200, "source": "storage", "on": True}]


def out_of_red(sim_env: SimEnv, rules: list[dict[str, Any]], **bag: int) -> tuple[Bot, simgame.SimGame]:
    """A farm that had red potions and has none left."""
    game = sim_env(monsters=0)
    w = game.world
    w.bag = dict({LARGE: 5, BLUE: 100, "Arnebia": 5000}, **bag)
    bot, _lines = real_bot(game, restock=rules, gem_keep_arnebia=0)      # (the reserve has its own tests)
    farming(bot)
    watch_twice(bot, game)
    w.bag[LARGE] = 0
    bot.potion_slots = None
    return bot, game


def stops(bot: Bot, game: simgame.SimGame) -> bool:
    try:
        watch_twice(bot, game)
    except Stopped as e:
        assert str(e) == "out of red potions - stopping"
        return True
    return False


def test_stop_control_a_rule_that_can_bring_more_does_not_stop(sim_env: SimEnv) -> None:
    bot, game = out_of_red(sim_env, BUY)
    assert not stops(bot, game)


def out_of_red_with_the_reserve(sim_env: SimEnv, arnebia: int, **profile: Any) -> tuple[Bot, simgame.SimGame, list[str]]:
    """out_of_red with the profile's own reserve (20 000) and the lines the bot wrote."""
    game = sim_env(monsters=0)
    w = game.world
    w.bag = {LARGE: 5, BLUE: 100, "Arnebia": arnebia}
    bot, lines = real_bot(game, restock=BUY, **profile)
    farming(bot)
    watch_twice(bot, game)
    w.bag[LARGE] = 0
    bot.potion_slots = None
    return bot, game, lines


def test_stop_the_reserve_keeps_the_shop_from_refilling(sim_env: SimEnv) -> None:
    """The arnebia is there for a potion (5 000) but not above the reserve: the restock row brings nothing, the
    run stops as ever and the player is told why, once, before the stop."""
    bot, game, lines = out_of_red_with_the_reserve(sim_env, 5000)
    assert stops(bot, game)
    assert said(lines, "red potions can't be refilled: the arnebia reserve would be used") == 1


def test_stop_the_option_decides_and_off_there_is_no_stop(sim_env: SimEnv) -> None:
    bot, game, lines = out_of_red_with_the_reserve(sim_env, 5000, stop_when_out_of_potions=False)
    assert not stops(bot, game)
    assert said(lines, "can't be refilled") == 0


def test_stop_with_the_arnebia_above_the_reserve_a_restock_can_still_bring_more(sim_env: SimEnv) -> None:
    bot, game, lines = out_of_red_with_the_reserve(sim_env, 21000)
    assert not stops(bot, game) and said(lines, "can't be refilled") == 0


def test_stop_a_reserve_of_0_is_the_old_behaviour(sim_env: SimEnv) -> None:
    bot, game, lines = out_of_red_with_the_reserve(sim_env, 5000, gem_keep_arnebia=0)
    assert not stops(bot, game) and said(lines, "can't be refilled") == 0


def test_stop_no_arnebia_to_buy_stops(sim_env: SimEnv) -> None:
    bot, game = out_of_red(sim_env, BUY, Arnebia=1)
    assert stops(bot, game)


def test_stop_storehouse_known_empty_stops(sim_env: SimEnv) -> None:
    bot, game = out_of_red(sim_env, STORE)
    bot.storehouse_lacks = {LARGE.lower()}
    assert stops(bot, game)


def test_stop_a_trip_that_just_got_none_stops(sim_env: SimEnv) -> None:
    bot, game = out_of_red(sim_env, BUY)
    bot.restock_failed = {LARGE.lower(): (game.clock.time(), 5000)}
    assert stops(bot, game)


def test_stop_in_a_dungeon_no_trip_brings_any_so_it_stops(sim_env: SimEnv) -> None:
    bot, game = out_of_red(sim_env, BUY)
    bot.in_instance = True
    assert stops(bot, game)


def test_stop_a_follower_never_restocks_so_it_stops(sim_env: SimEnv) -> None:
    bot, game = out_of_red(sim_env, BUY)
    bot.farm_filter = None
    bot.following = "Bob"
    assert stops(bot, game)


def test_stop_a_pet_potion_row_never_counts_for_us(sim_env: SimEnv) -> None:
    bot, game = out_of_red(sim_env, [dict(BUY[0], item=PET_LARGE)])
    assert stops(bot, game)


# ------------------------------------------------------------------ what if
def said(lines: list[str], text: str) -> int:
    return sum(text in line for line in lines)


def hurt_look(bot: Bot, game: simgame.SimGame, times: int = 3) -> None:
    for _i in range(times):
        hurt(game)
        bot.look_after()
        game.clock.advance(30)


def test_what_if_the_chosen_potion_comes_back_and_runs_out_again(sim_env: SimEnv) -> None:
    game = sim_env(monsters=0)
    w = game.world
    w.hotkeys.update({"4": MEDIUM})
    w.bag = {MEDIUM: 100, BLUE: 100}
    bot, lines = real_bot(game, hp_potion=LARGE)
    hurt_look(bot, game)
    assert said(lines, "Large Red Potion is used up") == 1                 # said once, not at each look
    assert w.bag[MEDIUM] == 100
    w.bag[LARGE] = 50
    game.clock.advance(100)
    hurt_look(bot, game, 2)
    assert w.bag[LARGE] == 48 and w.bag[MEDIUM] == 100                     # the chosen one again
    w.bag[LARGE] = 0
    game.clock.advance(100)
    hurt_look(bot, game, 2)
    assert said(lines, "Large Red Potion is used up") == 2                 # said again after it came back


def named_red_gone(sim_env: SimEnv, rules: list[dict[str, Any]]) -> tuple[Bot, simgame.SimGame]:
    """A farm whose player named the Large Red Potion: it ran out, but the bag still holds Medium ones."""
    game = sim_env(monsters=0)
    w = game.world
    w.bag = {LARGE: 5, MEDIUM: 9, BLUE: 100, "Arnebia": 50000}        # (well above the arnebia reserve)
    bot, _lines = real_bot(game, restock=rules, hp_potion=LARGE)
    farming(bot)
    watch_twice(bot, game)
    w.bag[LARGE] = 0
    bot.potion_slots = None
    return bot, game


def test_what_if_the_named_potion_is_gone_but_others_of_the_kind_remain_it_stops(sim_env: SimEnv) -> None:
    bot, game = named_red_gone(sim_env, [])
    assert stops(bot, game)


def test_what_if_the_named_potion_is_gone_a_restock_that_can_bring_it_does_not_stop(sim_env: SimEnv) -> None:
    bot, game = named_red_gone(sim_env, BUY)
    assert not stops(bot, game)


def test_what_if_the_named_potion_is_gone_and_only_another_size_is_restocked_it_stops(sim_env: SimEnv) -> None:
    """The other size is never drunk in the named one's place, so its row can't keep the run going."""
    bot, game = named_red_gone(sim_env, [dict(BUY[0], item=MEDIUM)])
    assert stops(bot, game)


def test_what_if_the_named_potion_is_in_the_bag_in_another_case_it_is_counted(sim_env: SimEnv) -> None:
    game = sim_env(monsters=0)
    game.world.bag = {LARGE: 4, MEDIUM: 9, BLUE: 100}
    bot, _lines = real_bot(game, hp_potion=LARGE.upper())
    farming(bot)
    watch_twice(bot, game)
    assert bot.potion_stock("hp") == 4


def test_what_if_no_red_potion_at_all_is_left(sim_env: SimEnv) -> None:
    bot, game = out_of_red(sim_env, [])
    bot.p["hp_potion"] = LARGE
    assert bot.potion("hp") == (None, None)
    assert stops(bot, game)


def test_what_if_only_the_pet_has_red_potions_left(sim_env: SimEnv) -> None:
    game = sim_env(monsters=0)
    game.world.bag = {PET_LARGE: 100, BLUE: 100}
    game.world.hotkeys["4"] = PET_LARGE
    bot, _lines = real_bot(game, hp_potion=LARGE)
    assert bot.potion("hp") == (None, None)


def test_what_if_the_bag_can_t_be_read(sim_env: SimEnv) -> None:
    game = sim_env(monsters=0)
    bot, lines = real_bot(game, hp_potion=LARGE)
    game.world.bag_full_rows = lambda: {"error": "nolist"}  # type: ignore[assignment,return-value]
    assert bot.potion("hp") == (None, None)
    assert said(lines, "used up") == 0                   # an unreadable bag is not "used up"


def test_what_if_the_name_is_written_in_another_case_and_in_two_rows(sim_env: SimEnv) -> None:
    game = sim_env(monsters=0)
    w = game.world
    w.bag = {LARGE: 3, BLUE: 100}
    rows = w.bag_full_rows
    w.bag_full_rows = lambda: rows() + [dict(rows()[0], uid=1, count=4)]  # type: ignore[method-assign]
    bot, lines = real_bot(game, hp_potion="large red potion")
    assert bot.potion("hp") == ("1", "large red potion")
    assert said(lines, "used up") == 0 and bot.potion_stock("hp") == 7


def test_what_if_a_stand_in_would_sit_in_the_bag_during_a_fight(sim_env: SimEnv) -> None:
    game = sim_env(monsters=0)
    w = game.world
    w.bag = {MEDIUM: 100, BLUE: 100}
    bot, _lines = real_bot(game, hp_potion=LARGE)
    bot.in_fight = True
    hurt(game)
    bot.look_after()
    assert w.bag[MEDIUM] == 100 and bot.last_hp_key == 0.0


def test_what_if_the_keys_are_refilled_after_the_chosen_potion(sim_env: SimEnv) -> None:
    """keyslots.wanted_items: no stand-in is put on a hotkey for the chosen potion that ran out."""
    from unclefarmer.engine import keyslots
    game = sim_env(monsters=0)
    game.world.bag = {MEDIUM: 100, BLUE: 100}
    bot, _lines = real_bot(game, hp_potion=LARGE)
    assert MEDIUM not in keyslots.wanted_items(bot)


@pytest.mark.parametrize(("row", "stop"), [
    ({"item": LARGE, "min": 30, "stock": 200, "storage_first": True, "buy": True}, False),   # an old row
    ({"item": LARGE, "min": 30, "stock": 200, "storage_first": False, "buy": False}, True),  # old: tell
    ({"item": MEDIUM, "min": 30, "stock": 200, "source": "buy"}, False),       # another size: drunk too
    ({"item": "  large red potion ", "min": 30, "stock": 200, "source": "buy"}, False),
    ({"item": BLUE, "min": 30, "stock": 200, "source": "buy"}, True),          # the other colour
    ({"item": "", "min": 30, "stock": 200, "source": "buy"}, True),
])
def test_what_if_rows(sim_env: SimEnv, row: dict[str, Any], stop: bool) -> None:
    bot, game = out_of_red(sim_env, [row])
    assert stops(bot, game) is stop


def test_what_if_one_row_brings_nothing_and_another_does(sim_env: SimEnv) -> None:
    bot, game = out_of_red(sim_env, [dict(BUY[0], on=False), dict(BUY[0], item=MEDIUM)])
    assert not stops(bot, game)


def test_what_if_stopping_is_turned_off(sim_env: SimEnv) -> None:
    bot, game = out_of_red(sim_env, [])
    bot.p["stop_when_out_of_potions"] = False
    assert not stops(bot, game)


def test_what_if_the_trip_fails_while_waiting_for_it(sim_env: SimEnv) -> None:
    """Exempt while a trip can still be made; the look after a trip that got none stops."""
    bot, game = out_of_red(sim_env, BUY)
    assert not stops(bot, game)
    bot.restock_failed = {LARGE.lower(): (game.clock.time(), 5000)}
    assert stops(bot, game)


@pytest.mark.parametrize(("mp_use", "row", "stop"), [
    (True, {"item": BLUE, "min": 30, "stock": 200, "source": "buy", "on": False}, True),
    (True, {"item": BLUE, "min": 30, "stock": 200, "source": "tell"}, True),
    (True, {"item": BLUE, "min": 30, "stock": 200, "source": "buy"}, False),
    (False, {"item": BLUE, "min": 30, "stock": 200, "source": "tell"}, False),
])
def test_what_if_blue_potions_run_out(sim_env: SimEnv, mp_use: bool, row: dict[str, Any], stop: bool) -> None:
    game = sim_env(monsters=0)
    w = game.world
    w.bag = {LARGE: 100, BLUE: 5, "Arnebia": 5000}
    bot, _lines = real_bot(game, restock=[row], mp_use=mp_use, gem_keep_arnebia=0)
    farming(bot)
    watch_twice(bot, game)
    w.bag[BLUE] = 0
    bot.potion_slots = None
    try:
        watch_twice(bot, game)
        stopped = False
    except Stopped as e:
        stopped = str(e) == "out of blue potions - stopping"
    assert stopped is stop


def test_what_if_a_teleport_needs_mp_and_the_chosen_blue_is_gone(sim_env: SimEnv) -> None:
    game = sim_env(monsters=0)
    w = game.world
    w.hotkeys.update({"4": "Medium Blue Potion"})
    w.bag = {LARGE: 100, "Medium Blue Potion": 100}
    bot, _lines = real_bot(game, mp_potion=BLUE)
    w.mp = 4000
    w.sheet = {"mp": 4000, "maxmp": 40000}
    w.sheet_seen = game.clock.time()
    bot.mp_up_to(0.3)
    assert w.bag["Medium Blue Potion"] == 100


@pytest.mark.parametrize(("want", "name", "yes"), [
    ("large red potion", "large red potion (restricted)", True), ("red potion", "large red potion", True),
    ("large red potion", "pet large red potion", False), ("pet large red potion", "pet large red potion", True),
    ("teleportation stone", "advanced teleportation stone", True),
])
def test_what_part_of_a_name_asks_for(want: str, name: str, yes: bool) -> None:
    from unclefarmer.engine.botparts.bag import names_item
    assert names_item(want, name) is yes
