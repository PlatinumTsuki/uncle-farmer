# pyright: reportPrivateUsage=false
"""The zone of a map where its boss may appear (engine/bosszone.py): farmed while no boss is around,
kept out of from the moment one is seen until the game says it is dead or it stays unseen for a while."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import Clock, as_bot

from unclefarmer import atlas
from unclefarmer.engine import bosses, bosszone, plan
from unclefarmer.engine import script as S

CASTLE = 5382                       # blood red castle: a boss zone across its middle
ZONE = atlas.zones(CASTLE, ("boss",))[0]["rect"]
BOSS = "vampire lord dracula"
OTHER = "death worm"


class News:
    """The agent's chat: the lines after a number, and the last number."""

    def __init__(self) -> None:
        self.lines: list[dict[str, Any]] = []

    def json(self, line: str) -> dict[str, Any]:
        after = int(line.split()[1])
        return {"last": len(self.lines), "chat": self.lines[after:]}

    def dies(self, boss: str) -> None:
        self.lines.append({"channel": bosses.DEATH_CHANNEL, "text": spoken_death(boss)})


def spoken_death(boss: str) -> str:
    """A line the bot takes for this boss's death: its own last words, a player's name in them."""
    table, _faults = bosses._death_table()
    assert boss in table
    raw: dict[str, Any] = bosses.jsonio.read(bosses.FILE)["deaths"]
    text = str(raw[boss]).replace("{c}", "Hero").replace("{s}", "Hero")
    assert table[boss].search(text), text
    return text


class Farmer:
    def __init__(self) -> None:
        self.clock, self.a = Clock(), News()
        self.lines: list[str] = []

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)


def sees(*names: str, mid: int = CASTLE, hp: int = 9000) -> dict[str, Any]:
    return {"map": {"id": mid}, "self": {"id": 1, "x": 30, "y": 60},
            "entities": [{"id": -i, "kind": "monster", "name": n, "x": 70, "y": 75, "hp": hp}
                         for i, n in enumerate(names, 1)]}


def zone(bot: Farmer, always: bool = False, avoid: list[Any] | None = None) -> bosszone.BossZone:
    return bosszone.BossZone(as_bot(bot), CASTLE, [] if avoid is None else avoid, always)


# ---------------------------------------------------------------- open, shut, open again
def test_the_zone_is_open_until_a_boss_is_seen() -> None:
    bot = Farmer()
    z = zone(bot)
    z.look(sees("vampire boy"))
    assert z.avoid == [] and not bot.lines
    z.look(sees("vampire boy", BOSS))
    assert z.avoid == [ZONE]
    z.look(sees(BOSS))
    assert z.avoid == [ZONE]                 # put in once
    assert bot.lines == ["keeping out of the boss zone while %s is around" % BOSS]


def test_it_opens_again_as_soon_as_the_game_says_the_boss_is_dead() -> None:
    bot = Farmer()
    z = zone(bot)
    z.look(sees(BOSS))
    bot.a.dies(BOSS)
    bot.clock.advance(bosses.NEWS_EVERY)
    z.look(sees())
    assert z.avoid == []
    assert bot.lines[-1] == "%s is dead - farming the boss zone again" % BOSS


def test_a_death_said_before_the_boss_was_seen_does_not_count() -> None:
    bot = Farmer()
    bot.a.dies(BOSS)
    z = zone(bot)
    z.look(sees(BOSS))
    bot.clock.advance(bosses.NEWS_EVERY)
    z.look(sees())
    assert z.avoid == [ZONE]


def test_the_same_boss_dead_elsewhere_does_not_open_it_while_this_one_is_in_sight() -> None:
    bot = Farmer()
    z = zone(bot)
    z.look(sees(BOSS))
    bot.a.dies(BOSS)
    for _again in range(4):
        bot.clock.advance(bosses.NEWS_EVERY)
        z.look(sees(BOSS))
        assert z.avoid == [ZONE]
    assert len(bot.lines) == 1               # nor says so again and again
    bot.a.dies(BOSS)                         # and its own death is still heard
    bot.clock.advance(bosses.NEWS_EVERY)
    z.look(sees())
    assert z.avoid == []


def test_another_boss_s_death_changes_nothing() -> None:
    bot = Farmer()
    z = zone(bot)
    z.look(sees(BOSS))
    bot.a.dies(OTHER)
    bot.clock.advance(bosses.NEWS_EVERY)
    z.look(sees())
    assert z.avoid == [ZONE]


def test_it_opens_again_when_the_boss_stays_unseen() -> None:
    bot = Farmer()
    z = zone(bot)
    z.look(sees(BOSS))
    bot.clock.advance(bosszone.SHUT_FOR - 1)
    z.look(sees())
    assert z.avoid == [ZONE]
    z.look(sees(BOSS))                       # seen again: the wait starts over
    bot.clock.advance(bosszone.SHUT_FOR - 1)
    z.look(sees())
    assert z.avoid == [ZONE]
    bot.clock.advance(2)
    z.look(sees())
    assert z.avoid == [] and bot.lines[-1] == "%s not seen for 5 min - farming the boss zone again" % BOSS


def test_with_two_bosses_it_waits_for_both() -> None:
    bot = Farmer()
    z = zone(bot)
    z.look(sees(BOSS, OTHER))
    bot.a.dies(BOSS)
    bot.clock.advance(bosses.NEWS_EVERY)
    z.look(sees())
    assert z.avoid == [ZONE]
    bot.a.dies(OTHER)
    bot.clock.advance(bosses.NEWS_EVERY)
    z.look(sees())
    assert z.avoid == []


def test_a_boss_just_killed_in_front_of_us_does_not_hold_it() -> None:
    bot = Farmer()
    z = zone(bot)
    z.look(sees(BOSS))
    bot.a.dies(BOSS)
    bot.clock.advance(bosses.NEWS_EVERY)
    z.look(sees(BOSS, hp=0))                 # its body
    assert z.avoid == []


def test_an_agent_without_the_chat_only_leaves_the_wait() -> None:
    bot = Farmer()
    del bot.a
    z = zone(bot)
    z.look(sees(BOSS))
    bot.clock.advance(bosszone.SHUT_FOR + 1)
    z.look(sees())
    assert z.avoid == []


# ---------------------------------------------------------------- the farm's own list, and its next farm
def test_the_elite_zones_the_farm_keeps_out_of_stay() -> None:
    bot = Farmer()
    elite = (8.0, 18.0, 153.0, 106.0)
    avoid: list[Any] = [elite]
    z = zone(bot, avoid=avoid)
    z.look(sees(BOSS))
    assert avoid == [elite, ZONE]
    bot.clock.advance(bosszone.SHUT_FOR + 1)
    z.look(sees())
    assert avoid == [elite]


def test_a_farm_started_again_soon_after_remembers_the_boss() -> None:
    bot = Farmer()
    zone(bot).look(sees(BOSS))
    bot.clock.advance(60)                   # the plan's next turn on the same map
    again = zone(bot)
    assert again.avoid == [ZONE]
    bot.a.dies(BOSS)
    bot.clock.advance(bosses.NEWS_EVERY)
    again.look(sees())
    assert again.avoid == []


def test_a_farm_started_again_long_after_does_not() -> None:
    bot = Farmer()
    zone(bot).look(sees(BOSS))
    bot.clock.advance(bosszone.SHUT_FOR + 1)
    again = zone(bot)
    assert again.avoid == []
    again.look(sees())
    assert again.avoid == [] and len(bot.lines) == 1        # opened already: nothing more to say


def test_a_boss_of_another_map_does_not_count() -> None:
    bot = Farmer()
    z = zone(bot)
    z.look(sees(BOSS, mid=5381))             # the wait away, a trip to town
    assert z.avoid == []


# ---------------------------------------------------------------- shut all along
def test_shut_all_along_when_asked() -> None:
    bot = Farmer()
    z = zone(bot, always=True)
    assert z.avoid == [ZONE]
    z.look(sees(BOSS))
    bot.a.dies(BOSS)
    bot.clock.advance(bosszone.SHUT_FOR + 1)
    z.look(sees())
    assert z.avoid == [ZONE] and not bot.lines


@pytest.mark.parametrize(("mid", "asked", "instance", "shut"), [
    (CASTLE, False, False, False), (CASTLE, True, False, True), (CASTLE, False, True, True)])
def test_where_it_is_shut_all_along(mid: int, asked: bool, instance: bool, shut: bool) -> None:
    assert bosszone.always_shut(mid, asked, instance) is shut


def test_only_ordinary_fields_are_ever_opened() -> None:
    others = [m for m in atlas.maps() if atlas.zones(m, ("boss",)) and atlas.kind(m) != "field"]
    assert others and all(bosszone.always_shut(m, False, False) for m in others)


# ---------------------------------------------------------------- the plan and the script
def farm_line(line: str) -> dict[str, Any]:
    return S.parse(line)[0][0].opts


def test_the_plan_s_choice_reaches_the_farm_line() -> None:
    spot = dict(plan.STEP_DEFAULTS, map=CASTLE)
    assert "bosses" not in plan.to_script({"spots": [spot], "end": {"how": "start"}})
    assert "bosses=avoid" in plan.to_script({"spots": [dict(spot, bosses="avoid")], "end": {"how": "start"}})


def test_a_plan_saved_before_the_choice_farms_the_zone() -> None:
    old = {k: v for k, v in plan.STEP_DEFAULTS.items() if k != "bosses"}
    assert plan.Spot.model_validate(old).bosses == "seen"


def test_the_script_s_option() -> None:
    assert farm_line("farm map=5382 bosses=Avoid")["bosses"] == "avoid"
    assert farm_line("farm map=5382 bosses=seen")["bosses"] == "seen"
    with pytest.raises(S.ScriptError, match="bosses is seen or avoid"):
        S.parse("farm map=5382 bosses=fight")
