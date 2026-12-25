# pyright: reportPrivateUsage=false
"""A chest in a danger zone being farmed (engine/chests): opened like any other while the character is
protected there; a reason to leave comes first - none is started then, and one under way stops, to be
tried later. Run on the real maps of the pretend game, and piece by piece."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from typing import Any

import pytest

import simgame
from conftest import as_bot, returning
from test_zone_walk import FIERCE, LAVA, SWAMP, Walker, _every, _game, _lines, _once_inside, _spoken
from unclefarmer import atlas, dangerzones
from unclefarmer.engine import chests, hazards


class Picker(Walker):
    def __init__(self, *walks: Callable[[Walker], str]) -> None:
        super().__init__(*walks)
        self.in_instance, self.chests = False, chests.Chests()
        self.pos = (40.0, 83.0)

    def snap(self) -> dict[str, Any]:
        return {"self": self.me(), "map": {"id": LAVA},
                "entities": [{"id": -900, "kind": "monster", "name": "Chest", "x": 48.0, "y": 92.0,
                              "hp": 19998239, "maxhp": 20000000}]}

    def walk_dist(self, snap: dict[str, Any], e: dict[str, Any], limit: float | None = None) -> float:
        return 12.0

    def farming(self) -> None:
        st = self.zone
        st.state, st.how, st.mid, st.kind, st.name = hazards.IN, "beast", LAVA, dangerzones.FIRE, "lava lake"
        st.entered_at = self.clock.time()


@pytest.mark.parametrize("due", ["", "power", "beast", "idle"])
def test_a_chest_in_the_zone_is_picked_unless_a_leave_is_due(due: str) -> None:
    b = Picker()
    assert chests.pick(as_bot(b), b.snap()) is not None          # farming outside: as ever
    b.farming()
    b.zone.due = due
    assert (chests.pick(as_bot(b), b.snap()) is None) is bool(due)


def test_an_errand_inside_stops_for_a_walk_out() -> None:
    b = Picker()
    with hazards.errand(b):
        assert not hazards.errand_over(b)                        # farming outside: nothing to stop
    b.farming()
    with hazards.errand(b):
        assert not hazards.errand_over(b)
        b.zone.due = "power"
        assert hazards.errand_over(b)
        b.zone.due = ""
        b.zone.end_visit()                                       # walked out meanwhile
        assert hazards.errand_over(b)
    assert b.zone.errand is None and not hazards.errand_over(b)


def test_a_leave_due_on_a_poisoned_map_stops_a_chest_too() -> None:
    b = Picker()
    v = b.zone.poison
    v.state, v.farm, v.entered_at = hazards.IN, LAVA, b.clock.time()     # (the pieces: any map's id)
    with hazards.errand(b):
        assert not hazards.errand_over(b) and not hazards.leave_due(b)
        v.due = "beast"
        assert hazards.errand_over(b) and hazards.leave_due(b)
    assert b.zone.errand is None and chests.pick(as_bot(b), b.snap()) is None


class Remembering(Picker):
    """The chest seen earlier, out of sight now."""

    def snap(self) -> dict[str, Any]:
        return {"self": self.me(), "map": {"id": LAVA}, "entities": []}

    def timed(self, phase: str) -> AbstractContextManager[None]:
        return nullcontext()


def test_a_leave_due_on_the_way_back_to_a_chest_keeps_it_for_later(monkeypatch: pytest.MonkeyPatch) -> None:
    def due(b: Walker) -> str:
        b.zone.due = "beast"
        return "near"
    b = Remembering(due)
    b.farming()
    monkeypatch.setattr(chests, "_bag", returning(None))
    b.chests.seen[-900] = (LAVA, 48.0, 92.0, b.clock.time())
    assert chests.open_nearby(as_bot(b), b.snap())
    assert b.open_at_walk and -900 in b.chests.seen and -900 not in b.chests.skip
    assert not [line for line, _s in b.lines if "gone" in line]


class Talker(Picker):
    """A talk cut short: a reason to leave comes on the way to the chest, and it stays in sight."""

    def timed(self, phase: str) -> AbstractContextManager[None]:
        return nullcontext()

    def talk(self, name: str, at: tuple[float, float] | None = None, stand: tuple[float, float] | None = None) -> bool:
        self.zone.due = "beast"
        return False

    def close_dialogs(self) -> bool:
        return True

    def set_modes(self) -> None:
        pass


def test_a_talk_cut_short_by_a_walk_out_is_no_failure_of_the_chest_s(monkeypatch: pytest.MonkeyPatch) -> None:
    b = Talker()
    b.farming()
    monkeypatch.setattr(chests, "_bag", returning(None))
    for _ in range(chests.TRIES + 1):
        assert chests.open_nearby(as_bot(b), b.snap())
        assert not b.chests.unanswered and not b.chests.failed and not b.chests.skip and b.chests.opened == 0
        b.zone.due = ""                                          # back to farming the zone
    assert not [line for line, _s in b.lines if "gone" in line]


def _chest_deep(w: simgame.World, deep: int = 5) -> None:
    """A chest in the lava a few cells from where the character stands, the monsters gone (with them
    about, the farm never gets a quiet moment for it)."""
    w.monsters.clear()
    w.want_monsters = 0
    m = atlas.model(LAVA)
    x, y = hazards.cell_of({"x": w.x, "y": w.y})
    cells = [(x + dx, y + dy) for dx in range(-9, 10) for dy in range(-9, 10) if max(abs(dx), abs(dy)) >= deep]
    w.add_chest(*next(c for c in cells if m.zone[c[1], c[0]] and w.model.route((x, y), c) is not None))


def test_a_chest_deep_in_a_zone_farmed_on_a_beast_is_opened(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, LAVA, (40.0, 83.0), beast=FIERCE, monsters=25, fight_beast=FIERCE)
    w = game.world
    _once_inside(game, lambda: _chest_deep(w))
    bot.farm(LAVA, minutes=4)
    assert w.truth.get("chests") == 1 and not w.chests, [line for line, _s in said]
    assert _spoken(said, "opened a chest (1 this run)")
    assert w.truth["zone_hits"] == 0 and w.truth["deaths"] == 0 and w.truth["bare_longest"] <= 3, w.truth


def test_a_chest_deep_in_the_swamp_is_opened_with_the_talent(sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, SWAMP, (56.0, 212.0), beast=None, talents=("Poison Immunity",))
    w = game.world
    w.add_chest(30, 212)
    bot.farm(SWAMP, minutes=3)
    assert w.truth.get("chests") == 1 and w.truth["zone_hits"] == 0, ([line for line, _s in said], w.truth)
    assert _spoken(said, "opened a chest (1 this run)")


def test_a_leave_due_on_the_way_to_a_chest_stops_it_and_it_is_tried_later(
        sim_env: Callable[..., simgame.SimGame]) -> None:
    game, bot, said = _game(sim_env, SWAMP, (56.0, 212.0), beast=None, talents=("Poison Immunity",))
    w = game.world
    w.add_chest(24, 212)
    lost: list[float] = []
    opened_at_loss: list[int] = []

    def lose() -> None:                             # the talent off on the way to the chest, back later
        if not lost and _lines(said, "a chest in sight") and w.in_zone():
            w.talents.clear()
            lost.append(game.clock.time())
            opened_at_loss.append(w.truth.get("chests", 0))
        elif lost and not w.in_zone() and game.clock.time() - lost[0] > 30:
            w.talents[:] = ["Poison Immunity"]
    _every(game, 0.25, lose)
    bot.farm(SWAMP, minutes=4)
    assert lost and opened_at_loss == [0] and _lines(said, "Poison Immunity can't be confirmed: leaving"), said
    assert not _lines(said, "couldn't get to") and not _lines(said, "can't get next to")
    assert not _lines(said, "Chest didn't answer") and not _lines(said, "can't find Chest")
    assert not _lines(said, "the chest is gone") and w.truth["deaths"] == 0, (said, w.truth)
    tries = _lines(said, "a chest in sight") + _lines(said, "going back to the chest seen")
    assert w.truth.get("chests") == 1 and len(tries) == 2, [line for line, _s in said]
    assert _spoken(said, "opened a chest (1 this run)") and not bot.chests.skip
