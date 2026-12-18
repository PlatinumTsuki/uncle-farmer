"""A typed potion key (an old profile's): pressed while a potion is on it, stood in for when it is
empty, and the change is said once."""

from __future__ import annotations

from test_potions_run_out import BLUE, LARGE, MEDIUM, SimEnv, hurt, real_bot


def test_a_typed_key_holding_a_second_copy_is_still_pressed(sim_env: SimEnv) -> None:
    """Two hotkeys hold the same potion: the second one, typed in the profile, is not empty."""
    game = sim_env(monsters=0)
    w = game.world
    w.hotkeys.clear()
    w.hotkeys.update({"1": LARGE, "2": MEDIUM, "4": MEDIUM})
    w.bag = {LARGE: 100, MEDIUM: 100, BLUE: 100}
    bot, _lines = real_bot(game, hp_key="4")
    assert bot.potion("hp") == ("4", None)
    hurt(game)
    bot.look_after()
    assert w.bag[MEDIUM] == 99 and w.bag[LARGE] == 100


def test_a_typed_key_left_empty_is_said_once_and_stood_in_for(sim_env: SimEnv) -> None:
    """Key 1 held the potion that ran out, the profile still types it: the best other red is
    drunk, and the change is announced the first time only."""
    game = sim_env(monsters=0)
    w = game.world
    w.hotkeys.clear()
    w.hotkeys.update({"4": MEDIUM})
    w.bag = {MEDIUM: 100, BLUE: 100}
    bot, lines = real_bot(game, hp_key="1")
    assert bot.potion("hp")[0] == "4"
    assert bot.potion("hp")[0] == "4"
    said = [line for line in lines if "nothing is left on key 1" in line]
    assert len(said) == 1, lines


def test_a_low_stack_is_read_again_in_seconds_and_a_full_one_once_a_minute(sim_env: SimEnv) -> None:
    game = sim_env(monsters=0)
    w = game.world
    w.hotkeys.clear()
    w.hotkeys.update({"1": MEDIUM})
    w.bag = {MEDIUM: 100, BLUE: 100}
    bot, _lines = real_bot(game)
    bot.potion("hp")
    first = bot.potion_slots
    game.clock.advance(10)
    bot.potion("hp")
    assert bot.potion_slots is first                        # plenty left: the reading stands for a minute
    w.bag[MEDIUM] = bot.POTIONS_LOW
    game.clock.advance(60)
    bot.potion("hp")                                        # the stack is down to the warning: read again
    low = bot.potion_slots
    assert low is not first
    game.clock.advance(bot.POTIONS_READ_LOW + 1)
    bot.potion("hp")
    assert bot.potion_slots is not low                      # and again a few seconds later
