"""Tools, XP loser: what a save of the profile writes while it runs.

The real xploss.run, the real settings files and the real TravelMixin.learn_hearth_home; only the
game is pretend (test_xploss.Game). The hearthstone takes the character to Tulip Square on the way
to a guard, which is the one place a run saves the profile while dying on purpose.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from unclefarmer import settings, travel
from unclefarmer.engine import xploss
from unclefarmer.engine.botparts.travel import TravelMixin
from conftest import as_bot, returning
from test_xploss import Game, guard

TULIP = travel.SQUARES["tulip square"]
AWAY = 1041        # where the run starts; the guard spot is on the Tulip map


class Hearth(Game):
    """A Game whose trip to the guard goes by hearthstone, as TravelMixin._item_leg does it."""

    def __init__(self) -> None:
        super().__init__(xp=1000, loss=500)
        self.entities = []                              # no guard here: it has to travel
        self.save_profile: Callable[[dict[str, Any]], None] | None = None
        self.on_the_way: Callable[[], None] = lambda: None

    def travel(self, dst: int, cell: Any = None) -> None:
        self.on_the_way()
        self.mid, self.x, self.y = TULIP[0], float(TULIP[1]), float(TULIP[2])   # the stone lands
        TravelMixin.learn_hearth_home(as_bot(self))      # the real code, the real save
        self.mid = dst
        if cell is not None:
            self.x, self.y = float(cell[0]), float(cell[1])
        self.entities = [guard()]


def game_on_a_saved_profile() -> Hearth:
    """A character with its own choices saved in its file, loaded as a run loads it."""
    p = settings.load_profile("Hero")
    p.update(fight_back=True, smart_skills=True, pk_mode=1, stop_on_deaths=True,
             stop_when_out_of_potions=True, chase_range=12, attack_keys=["j"], points_key="t",
             xp_loser={"mode": "until", "until_needed": 1500, "where": "guard"})
    settings.save_profile("Hero", p)
    g = Hearth()
    g.p = settings.load_profile("Hero")
    g.save_profile = lambda data: settings.save_profile("Hero", data)   # as runner._make_bot does
    return g


def first_candidate(_b: object, _role: object, candidates: list[Any] | None = None) -> Any:
    return candidates[0] if candidates else None


@pytest.fixture(autouse=True)
def pretend_world(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(xploss.pets, "recall", returning(None))
    monkeypatch.setattr(xploss.beasts, "off", returning(None))
    monkeypatch.setattr(xploss, "spots", returning([(1081, "Guard", 110.0, 100.0)]))
    monkeypatch.setattr(xploss.town, "nearest", first_candidate)
    monkeypatch.setattr(xploss.atlas, "safe_zones", returning([]))
    monkeypatch.setattr(xploss.atlas, "in_safe_zone", returning(False))
    monkeypatch.setattr(xploss.atlas, "safe_zone_rows", returning([]))
    monkeypatch.setattr(xploss, "attack_key", returning(("j", None, None)))


def run(g: Hearth) -> str:
    return xploss.run(as_bot(g), xploss.config(g.p))


def test_the_dying_settings_never_reach_the_file() -> None:
    g = game_on_a_saved_profile()
    assert run(g) == "done"
    after = settings.load_profile("Hero")
    assert after["hearth_home"] == "tulip square"        # what the run learnt is kept...
    got = {k: after[k] for k in ("fight_back", "smart_skills", "pk_mode", "stop_on_deaths",
                                 "stop_when_out_of_potions")}
    assert got == {"fight_back": True, "smart_skills": True, "pk_mode": 1, "stop_on_deaths": True,
                   "stop_when_out_of_potions": True}     # ...and nothing of the run's own overrides


def test_a_change_saved_by_the_window_during_the_run_survives() -> None:
    g = game_on_a_saved_profile()

    def player_edits() -> None:
        p = settings.load_profile("Hero")
        p["chase_range"] = 25
        settings.save_profile("Hero", p)
    g.on_the_way = player_edits
    run(g)
    assert settings.load_profile("Hero")["chase_range"] == 25


def test_a_runs_own_override_stays_out_of_the_file() -> None:
    """runner._arm: an older agent's keys are off for this run only (settings.set_not_saved)."""
    g = game_on_a_saved_profile()
    before = settings.load_profile("Hero")["points_key"]
    assert before                                        # a real key to lose
    settings.set_not_saved(g.p, "points_key", "")
    run(g)
    assert settings.load_profile("Hero")["points_key"] == before


def test_the_run_still_knows_its_hearthstone_square_afterwards() -> None:
    g = game_on_a_saved_profile()
    run(g)
    assert g.p["hearth_home"] == "tulip square"          # the trip home after the run plans with it
    assert g.p["fight_back"] is True and g.p["pk_mode"] == 1
