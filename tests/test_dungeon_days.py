"""The day's limits and dungeons (asked 2027-01-02): only killing monsters on public maps spends the day's drop
time, so a farm of a confirmed dungeon is held to neither the drop time nor the daily stop."""
from __future__ import annotations

import json
import os
from typing import Any

import pytest

from unclefarmer import atlas, paths
from unclefarmer.engine import dungeonhold, plan, script, triggers

SURE = 1503          # Spider cave: a dungeon by data/map_kinds.json
LISTED = 1745        # a "dungeon?" map a player confirmed (an entrance in data/dungeons.json)
GUESSED = 1048       # a "dungeon?" map nobody confirmed
FIELD = 5281         # Margit Rainforest


def test_the_confirmed_dungeon_maps() -> None:
    with open(os.path.join(paths.DATA, "dungeons.json"), encoding="utf-8") as f:
        rows: list[dict[str, Any]] = json.load(f)["entrances"]
    entrances: set[int] = set()
    for e in rows:
        maps: list[int] = e.get("dungeon_maps") or []
        entrances.update(maps)
    assert dungeonhold.CONFIRMED <= entrances
    assert all(atlas.kind(m) == "dungeon?" for m in dungeonhold.CONFIRMED)
    assert len([m for m in atlas.maps() if dungeonhold.spends_no_drop(int(m))]) == 71
    assert dungeonhold.spends_no_drop(SURE) and dungeonhold.spends_no_drop(LISTED)
    assert atlas.kind(GUESSED) == "dungeon?" and dungeonhold.kept(GUESSED) == "dungeon"
    assert not dungeonhold.spends_no_drop(GUESSED) and not dungeonhold.spends_no_drop(FIELD)


def public(text: str, here: int | None = None) -> bool:
    main, subs, _on_stop = script.parse(text)
    return triggers.farms_public(main, subs, here)


def test_what_spends_drop_time() -> None:
    assert not public("farm map=%d\ndungeon\n" % SURE)
    assert not public("repeat\n  farm map=%d minutes=10\nend\n" % LISTED)
    assert public("farm map=%d\n" % GUESSED)              # a guess: as before
    assert public("farm map=best\n", SURE) and public("follow Bob\n", SURE)
    assert public("farm\n")                               # no map and no telling where we stand
    assert public("farm\n", FIELD) and not public("farm\n", SURE)
    assert public("farm map=%d\nfarm map=%d\n" % (SURE, FIELD))


def test_a_dungeon_spot_takes_no_share_of_the_drop_time() -> None:
    p: dict[str, Any] = dict(plan.PLAN_DEFAULTS)
    p = dict(p, spots=[dict(plan.STEP_DEFAULTS, map=SURE, drop_minutes=60),
                       dict(plan.STEP_DEFAULTS, map=FIELD, drop_minutes=180),
                       dict(plan.STEP_DEFAULTS, map=FIELD)])
    farms = [line for line in plan.to_script(p).splitlines() if line.startswith("farm ")]
    assert "until=" not in farms[0]
    assert farms[1].endswith("until=drop_left >= 0 and drop_left <= %d" % (plan.DROP_DAY - 180))



def test_a_saved_plan_with_a_share_on_a_dungeon_spot_keeps_its_shape() -> None:
    """A share set on a dungeon spot alone: the plan still goes through its spots once, as it did when it was
    saved, and it is still a plan that can be saved."""
    first: dict[str, Any] = dict(plan.STEP_DEFAULTS, map=SURE, drop_minutes=60)
    only: dict[str, Any] = dict(plan.PLAN_DEFAULTS,
                                spots=[first, dict(plan.STEP_DEFAULTS, map=FIELD, minutes=30)])
    assert plan.has_drop_shares(only) and plan.endless_spot(only) is None
    text = plan.to_script(only)
    assert "repeat" not in text and "until=" not in text
    # ... and one between two public spots with shares doesn't never end
    between: dict[str, Any] = dict(plan.PLAN_DEFAULTS,
                                   spots=[dict(plan.STEP_DEFAULTS, map=FIELD, drop_minutes=60), first,
                                          dict(plan.STEP_DEFAULTS, map=FIELD, drop_minutes=60)])
    assert plan.endless_spot(between) is None


@pytest.mark.parametrize("mid, held", [(SURE, False), (FIELD, True)])
def test_the_drop_time_and_the_daily_stop_hold_no_dungeon_farm(mid: int, held: bool) -> None:
    from unclefarmer.engine.botparts.base import DayOver
    from unclefarmer.engine.botparts.farming import FarmingMixin
    from unclefarmer.engine.botparts.reading import ReadingMixin
    import threading

    from conftest import Clock

    class B:
        p: dict[str, Any] = {"stop_on_drop_time": True}
        clock = Clock()
        stop_event = threading.Event()
        paused = threading.Event()
        daily_stop_at = 1.0
        daily_done = False
        daily_reset = "00:00"
        day_pending = False
        in_instance = False
        tally = None
        drop_free = dungeonhold.spends_no_drop(mid)
        _stop = stop_event
        _pause = paused
        finished = 0

        def check_game(self) -> None:
            pass

        def _check_server(self) -> None:
            pass

        def log(self, message: str, speak: bool = False) -> None:
            pass

        def finish(self) -> None:
            self.finished += 1

        def _day_over(self) -> DayOver:
            return DayOver("over")

        def drop_to_farm(self, sheet: dict[str, Any]) -> tuple[float, float]:
            return 60.0, -60.0

    b: Any = B()
    b.clock.now = 100.0
    if held:
        with pytest.raises(DayOver):
            ReadingMixin.check(b)
        with pytest.raises(Exception, match="drop time"):
            FarmingMixin.drop_time_check(b, {})
        assert b.finished == 1
    else:
        ReadingMixin.check(b)
        FarmingMixin.drop_time_check(b, {})
        assert b.finished == 0 and not b.daily_done
        b.day_pending = True
        ReadingMixin.day_gate(b)
