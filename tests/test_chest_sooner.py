"""Chests noticed and dropped sooner: a patrol walk ends for a chest in view or just announced, and a
chest whose place is seen empty is not walked back to - without forgetting one merely too far to see,
or stopping a walk again and again for a chest we can't go to."""

from __future__ import annotations

import math
from typing import Any

import pytest

from conftest import as_bot
from test_chest_hunt import APPEARS, OPENED, Hunter
from test_chests import chest

from unclefarmer.engine import chesthunt, chests

MAP = 5281


def look(seen: chests.Chests, now: float, me: tuple[float, float], entities: list[dict[str, Any]],
         mid: int = MAP) -> None:
    seen.note({"self": {"x": me[0], "y": me[1]}, "map": {"id": mid}, "entities": entities}, now)


def remembered() -> chests.Chests:
    seen = chests.Chests()
    look(seen, 0.0, (100.0, 100.0), [chest(x=200.0, y=100.0)])     # seen 100 steps away
    return seen


def test_an_empty_place_in_view_is_forgotten_only_after_a_moment() -> None:
    seen = remembered()
    look(seen, 10.0, (180.0, 100.0), [])
    look(seen, 10.0 + chests.EMPTY_FOR - 0.1, (180.0, 100.0), [])
    assert -129 in seen.seen
    look(seen, 10.0 + chests.EMPTY_FOR, (180.0, 100.0), [])
    assert seen.seen == {} and seen.empty == {}


def test_a_place_too_far_to_be_sure_of_is_kept() -> None:
    seen = remembered()
    for now in (10.0, 20.0, 30.0):
        look(seen, now, (200.0 - chests.SPOT_SEEN - 1, 100.0), [])
    assert -129 in seen.seen


def test_leaving_and_coming_back_starts_the_moment_again() -> None:
    seen = remembered()
    look(seen, 10.0, (180.0, 100.0), [])
    look(seen, 11.0, (100.0, 100.0), [])                 # away again
    look(seen, 30.0, (180.0, 100.0), [])                 # first empty look of this visit
    assert -129 in seen.seen


def test_a_chest_showing_again_is_kept() -> None:
    seen = remembered()
    look(seen, 10.0, (180.0, 100.0), [])
    look(seen, 10.5, (180.0, 100.0), [chest(x=200.0, y=100.0)])
    look(seen, 30.0, (180.0, 100.0), [])
    assert -129 in seen.seen


def test_another_map_or_a_reading_without_entities_forgets_nothing() -> None:
    seen = remembered()
    for now in (10.0, 20.0):
        look(seen, now, (200.0, 100.0), [], mid=5000)
        seen.note({"self": {"x": 200.0, "y": 100.0}, "map": {"id": MAP}}, now)
        seen.note({"map": {"id": MAP}, "entities": []}, now)
    assert -129 in seen.seen


class Walker(Hunter):
    """As the real bot: every look notes the chests; a walk goes in steps and near() may end it."""

    def __init__(self, entities: list[dict[str, Any]] | None = None, **p: Any) -> None:
        super().__init__(entities, **p)
        self.appears_at: float | None = None      # x from which the chest is in view
        self.quick = False                        # the walk is over before the place was looked at long

    def snap(self) -> dict[str, Any]:
        s = super().snap()
        self.chests.note(s, self.clock.time())
        return s

    def walk_to(self, cell: tuple[float, float], near: Any = None) -> str:
        self.walks.append(cell)
        if self.quick:
            self.at = cell
            return "arrived"
        while math.dist(self.at, cell) > 1:
            self.at = (min(cell[0], self.at[0] + 10), cell[1])
            self.clock.advance(1.0)
            if self.appears_at is not None and self.at[0] >= self.appears_at:
                self.entities = [chest(x=cell[0], y=cell[1])]
            if near is not None and near({}):
                return "near"
        return "arrived"


def gone_far() -> Walker:
    b = Walker([chest(x=200.0, y=100.0)])
    b.snap()                       # seen
    b.entities = []                # and then out of sight (or opened: we can't tell from here)
    return b


@pytest.mark.parametrize("quick", [False, True])
def test_going_back_to_an_opened_chest_ends_once_its_place_is_seen_empty(quick: bool) -> None:
    b = gone_far()
    b.quick = quick
    assert chests.open_nearby(as_bot(b), b.snap())
    assert b.talks == [] and b.chests.seen == {} and b.chests.skip == {}
    assert b.lines[-1][0] == "the chest is gone: someone else opened it"
    if not quick:
        assert b.at[0] < 200          # turned round before getting there


def test_a_chest_that_shows_again_on_the_way_is_opened() -> None:
    b = gone_far()
    b.appears_at = 150.0
    assert chests.open_nearby(as_bot(b), b.snap())
    assert b.talks == [("Chest", (200.0, 100.0))] and b.chests.opened == 1


# ---------------------------------------------------------------- the patrol walk
def test_a_chest_coming_into_view_ends_the_walk() -> None:
    b = Walker([chest(x=130.0, y=100.0)])
    assert chests.stops_walk(as_bot(b), b.snap())


@pytest.mark.parametrize("why", ["nothing", "attacked", "off", "too far", "given up", "only remembered"])
def test_a_walk_goes_on_when_we_would_not_go(why: str) -> None:
    b = Walker([] if why == "nothing" else [chest(x=900.0 if why == "too far" else 130.0, y=100.0)],
               open_chests=why != "off")
    if why == "attacked":
        b.hitting = {-1}
    if why == "given up":
        b.chests.skip[-129] = b.clock.time() + 60
    if why == "only remembered":
        b.snap()
        b.entities = []
    assert not chests.stops_walk(as_bot(b), b.snap())


def listening(**p: Any) -> Walker:
    b = Walker(**p)
    chesthunt.listen(as_bot(b), MAP)          # marks where the chat is
    b.clock.advance(chesthunt.LISTEN_EVERY)
    return b


def test_an_announcement_heard_on_the_way_ends_the_walk_once() -> None:
    b = listening()
    assert not chesthunt.stops_walk(as_bot(b), MAP)
    b.a.say(APPEARS)
    b.clock.advance(chesthunt.LISTEN_EVERY)
    assert chesthunt.stops_walk(as_bot(b), MAP)
    b.clock.advance(chesthunt.LISTEN_EVERY)
    assert not chesthunt.stops_walk(as_bot(b), MAP)      # never a walk ended again and again


@pytest.mark.parametrize("p", [{"chest_hunt_minutes": 0}, {"open_chests": False}])
def test_no_walk_ends_for_an_announcement_when_we_do_not_look(p: dict[str, Any]) -> None:
    b = listening(**p)
    b.a.say(APPEARS)
    b.clock.advance(chesthunt.LISTEN_EVERY)
    assert not chesthunt.stops_walk(as_bot(b), MAP)


def test_an_opening_heard_on_the_way_forgets_the_chest() -> None:
    b = listening()
    b.entities = [chest(x=200.0, y=100.0)]
    b.snap()
    b.entities = []
    b.a.say(OPENED)
    b.clock.advance(chesthunt.LISTEN_EVERY)
    assert not chesthunt.stops_walk(as_bot(b), MAP) and b.chests.seen == {}
