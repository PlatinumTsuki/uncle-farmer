# pyright: reportPrivateUsage=false
"""The zone of a map where its boss may appear (engine/bosszone.py): farmed while no boss is around,
kept out of from the moment one is seen until the game says it is dead or it stays unseen for a while."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest
from conftest import Clock, as_bot

from unclefarmer import atlas
from unclefarmer.engine import bosses, bosszone, plan
from unclefarmer.engine import script as S
from unclefarmer.engine.botparts.farming import FarmingMixin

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


def patrols(bot: Farmer, z: bosszone.BossZone, seconds: float, *names: str) -> None:
    """The farm goes on for that long, looking every 10 seconds."""
    for _look in range(int(seconds // 10)):
        bot.clock.advance(10)
        z.look(sees(*names))


# ---------------------------------------------------------------- open, shut, open again
def test_the_zone_is_open_until_a_boss_is_seen() -> None:
    bot = Farmer()
    z = zone(bot)
    assert z.look(sees("vampire boy")) is False
    assert z.avoid == [] and not bot.lines
    assert z.look(sees("vampire boy", BOSS)) is True         # a walk under way stops for it
    assert z.avoid == [ZONE]
    assert z.look(sees(BOSS)) is False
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
    for _again in range(6):
        bot.clock.advance(bosses.NEWS_EVERY)
        z.look(sees(BOSS))
        assert z.avoid == [ZONE]
    assert len(bot.lines) == 1               # nor says so again and again
    z.look(sees())
    assert z.avoid == [ZONE]                 # out of sight only
    bot.a.dies(BOSS)                         # and its own death is still heard
    bot.clock.advance(bosses.NEWS_EVERY)
    z.look(sees())
    assert z.avoid == []


def test_its_death_heard_a_moment_before_the_game_shows_it_counts() -> None:
    bot = Farmer()
    z = zone(bot)
    z.look(sees(BOSS))
    bot.a.dies(BOSS)
    bot.clock.advance(bosses.NEWS_EVERY)
    z.look(sees(BOSS))                       # its last words are out, it still stands
    bot.clock.advance(1)
    z.look(sees(BOSS, hp=0))
    assert z.avoid == [] and bot.lines[-1] == "%s is dead - farming the boss zone again" % BOSS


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
    patrols(bot, z, bosszone.SHUT_FOR)
    assert z.avoid == [ZONE]
    z.look(sees(BOSS))                       # seen again: the wait starts over
    patrols(bot, z, bosszone.SHUT_FOR)
    assert z.avoid == [ZONE]
    patrols(bot, z, 10)
    assert z.avoid == [] and bot.lines[-1] == "%s not seen for 5 min - farming the boss zone again" % BOSS


def test_the_time_away_from_the_map_is_no_time_without_the_boss() -> None:
    # back from a long trip to town, nobody had looked: the first look said "not seen for 5 min"
    bot = Farmer()
    z = zone(bot)
    z.look(sees(BOSS))
    bot.clock.advance(3600)
    z.look(sees())
    assert z.avoid == [ZONE]
    z.look(sees(mid=1121))
    bot.clock.advance(3600)
    z.look(sees(mid=1121))
    z.look(sees())
    assert z.avoid == [ZONE] and len(bot.lines) == 1
    patrols(bot, z, bosszone.SHUT_FOR)
    assert z.avoid == []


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
    patrols(bot, z, bosszone.SHUT_FOR + 10)
    assert z.avoid == []


# ---------------------------------------------------------------- the farm's own list, and its next farm
def test_the_elite_zones_the_farm_keeps_out_of_stay() -> None:
    bot = Farmer()
    elite = (8.0, 18.0, 153.0, 106.0)
    avoid: list[Any] = [elite]
    z = zone(bot, avoid=avoid)
    z.look(sees(BOSS))
    assert avoid == [elite, ZONE]
    patrols(bot, z, bosszone.SHUT_FOR + 10)
    assert avoid == [elite]


def test_a_zone_the_farm_keeps_out_of_for_its_elites_too_stays() -> None:
    bot = Farmer()
    avoid: list[Any] = [ZONE]
    z = zone(bot, avoid=avoid)
    z.look(sees(BOSS))
    patrols(bot, z, bosszone.SHUT_FOR + 10)
    assert avoid == [ZONE]


def test_out_of_elite_zones_also_means_the_ones_a_boss_shares_with_elites() -> None:
    # labelled for both, they count as boss zones: always shut before, opened now, whatever the plan said
    avoid: Any = FarmingMixin._farm_avoid
    shared = [m for m in atlas.maps() if atlas.kind(m) == "field"
              and any(bosszone.ELITES in z["label"] for z in atlas.zones(m, ("boss",)))]
    assert len(shared) > 5
    for mid in shared:
        rects = avoid(mid, True)
        assert all(z["rect"] in rects for z in atlas.zones(mid, ("elite",)))
        assert all(z["rect"] in rects for z in atlas.zones(mid, ("boss",)) if bosszone.ELITES in z["label"])
        assert avoid(mid, False) == []


def test_a_zone_outside_the_area_farmed_is_nothing_to_speak_of() -> None:
    bot = Farmer()
    z = bosszone.BossZone(as_bot(bot), CASTLE, [], False, area=(2, 12, 50, 112))
    z.look(sees(BOSS))
    assert z.avoid == [] and not bot.lines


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


def test_a_farm_started_again_long_after_looks_for_itself_first() -> None:
    bot = Farmer()
    zone(bot).look(sees(BOSS))
    bot.clock.advance(3600)                  # another map of the plan meanwhile
    again = zone(bot)
    assert again.avoid == [ZONE]
    patrols(bot, again, bosszone.SHUT_FOR)
    assert again.avoid == [ZONE]
    patrols(bot, again, 20)
    assert again.avoid == []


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
    patrols(bot, z, bosszone.SHUT_FOR + 10)
    assert z.avoid == [ZONE] and not bot.lines


@pytest.mark.parametrize(("mid", "asked", "instance", "shut"), [
    (CASTLE, False, False, False), (CASTLE, True, False, True), (CASTLE, False, True, True)])
def test_where_it_is_shut_all_along(mid: int, asked: bool, instance: bool, shut: bool) -> None:
    assert bosszone.always_shut(mid, asked, instance) is shut


def test_only_ordinary_fields_are_ever_opened() -> None:
    others = [m for m in atlas.maps() if atlas.zones(m, ("boss",)) and atlas.kind(m) != "field"]
    assert others and all(bosszone.always_shut(m, False, False) for m in others)


# ---------------------------------------------------------------- the patrol while it is shut
class Patroller:
    """A stand-in with the farm's own choice of a patrol cell, on the real map data."""
    random_cell = FarmingMixin.random_cell

    def __init__(self) -> None:
        self.clock, self.p, self.spot_no_go = Clock(), {"boss_distance": 40, "boss_leave": False}, []

    def goes(self, mid: int, at: tuple[int, int], loop: Any = None, boss: tuple[int, int] | None = None) -> Any:
        avoid = [z["rect"] for z in atlas.zones(mid, ("boss",))]
        entities = [{"id": -1, "kind": "monster", "name": BOSS, "x": boss[0], "y": boss[1], "hp": 9}] if boss else []
        shot = {"map": {"id": mid}, "self": {"id": 1, "x": at[0], "y": at[1]}, "entities": entities}
        cell: Any
        patrol: Any = FarmingMixin._patrol_cell
        cell, _next, left = patrol(self, shot, mid, atlas.monster_area(mid), avoid, loop, 0 if loop else None,
                                   lambda: False)
        assert not left
        return cell


def inside(mid: int, cell: tuple[int, int]) -> bool:
    return any(r[0] <= cell[0] <= r[2] and r[1] <= cell[1] <= r[3]
               for r in (z["rect"] for z in atlas.zones(mid, ("boss",))))


def middle(mid: int) -> tuple[int, int]:
    x1, y1, x2, y2 = atlas.zones(mid, ("boss",))[0]["rect"]
    at: Any = atlas.model(mid).nearest_walkable(int(x1 + x2) // 2, int(y1 + y2) // 2, 30)
    return int(at[0]), int(at[1])


@pytest.mark.parametrize("mid", [CASTLE, 5042, 5303])
def test_standing_in_the_zone_as_it_shuts_the_patrol_goes_out_of_it(mid: int) -> None:
    # (Pull Cave, turkey mountain: no cell out of the zone within a patrol's reach of its middle)
    for _try in range(10):
        assert not inside(mid, Patroller().goes(mid, middle(mid)))


def test_on_a_map_that_is_all_zone_it_stays_clear_of_the_boss_at_least() -> None:
    mid = 5843                               # Blackfall Palace
    at = middle(mid)
    boss = (at[0] + 25, at[1])
    for _try in range(20):
        cell = Patroller().goes(mid, at, boss=boss)
        assert math.hypot(cell[0] - boss[0], cell[1] - boss[1]) >= 40


def test_a_patrol_loop_passes_over_its_points_in_the_zone() -> None:
    loop = [(70, 60), (80, 60), (120, 60), (30, 60)]
    assert Patroller().goes(CASTLE, (55, 60), loop=loop) == (120, 60)
    assert Patroller().goes(CASTLE, (55, 60), loop=loop[:2]) == (70, 60)        # none out of it: as before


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


def test_the_plan_s_choice_survives_an_export(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(plan.paths, "PLANS", str(tmp_path))
    plan.save({"name": "Night", "spots": [dict(plan.STEP_DEFAULTS, map=CASTLE, bosses="avoid")]})
    target = tmp_path / "out.json"
    plan.export("Night", str(target))
    assert plan.read_import(str(target))["spots"][0]["bosses"] == "avoid"


def test_the_script_s_option() -> None:
    assert farm_line("farm map=5382 bosses=Avoid")["bosses"] == "avoid"
    assert farm_line("farm map=5382 bosses=seen")["bosses"] == "seen"
    with pytest.raises(S.ScriptError, match="bosses is seen or avoid"):
        S.parse("farm map=5382 bosses=fight")
