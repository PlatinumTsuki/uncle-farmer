"""A boss that caught up three moves in a row is fought where we stand (engine/bossrange): the class's
shield goes up at that moment.

The bot is test_bossflight's, on test_boss_range's open field: a real SkillBook and the pretend game,
which plays a sound for the silent skills and reports the others."""

from __future__ import annotations

import math
from typing import Any

import pytest
from conftest import Clock, as_bot
from test_boss_range import field
from test_bossflight import Fleer

from unclefarmer.atlaslib import MapModel
from unclefarmer.clock import CLOCK
from unclefarmer.engine import bossrange


class Stander(Fleer):
    """Fleer with the fight's burst: one press, then the reports read."""

    def __init__(self, clock: Clock, skills: list[str], **prof: Any) -> None:
        super().__init__(clock, skills)
        self.p.update({"boss_fight_keep": True, "boss_distance": 0}, **prof)
        sb = self.skillbook
        assert sb is not None
        sb.load()                                  # (the keys as the profile's choices leave them)
        self.burst_skill: str | None = None
        self.bursts: list[str | None] = []

    def burst(self, key: str, me_id: int | None, longest: float = 1.2) -> bool:
        self.bursts.append(self.burst_skill)
        self.key(key)
        sb = self.skillbook
        assert sb is not None
        sb.read_casts(me_id)
        return True

    def reach(self) -> float:
        return 19.5

    def clear_shot(self, me: dict[str, Any], mob: dict[str, Any], mid: int | None = None) -> bool:
        return True

    def stand(self) -> bool:
        """The third move in a row the boss has caught up with us."""
        assert self.clock is not None
        self.__dict__.update(boss_range_arrived=self.clock.now, boss_range_caught=bossrange.CAUGHT_MOST - 1,
                             boss_range_next=0.0)
        return bossrange.step(as_bot(self), self.snap(), -1, self.bosses[0], 19.0)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock()
    monkeypatch.setattr(CLOCK, "time", c.time)
    monkeypatch.setattr(CLOCK, "sleep", c.sleep)
    monkeypatch.setattr(CLOCK, "wait", c.wait)
    return c


@pytest.fixture
def ground(monkeypatch: pytest.MonkeyPatch) -> MapModel:
    return field(monkeypatch)


def shields(b: Stander) -> list[str]:
    return b.pressed()


@pytest.mark.parametrize("skills, shield", [
    (["Fireball", "Lava Armor", "Magic Shield"], "Magic Shield"),
    (["Retribution", "Concentrated Will", "Soul of Redemption"], "Concentrated Will"),
    (["Shadow Arrow", "Summon Spirit", "Undying Resolve"], "Undying Resolve"),
    (["Magic Sphere", "Ice Shield", "Ice Barrier"], "Ice Shield"),
])
def test_stopping_to_stand_raises_the_class_shield(clock: Clock, ground: MapModel, skills: list[str],
                                                   shield: str) -> None:
    b = Stander(clock, skills)
    assert not b.stand() and b.walks == []                         # fought where we stand
    assert shields(b) == [shield] and b.bursts == [shield]         # pressed until cast, heard when silent
    assert b.burst_skill is None
    assert any("as we stop to stand against Death Worm" in line for line in b.lines)
    assert "Death Worm keeps up with us - fighting it where we stand for a while" in b.said


def test_the_global_cooldown_is_waited_out_first(clock: Clock, ground: MapModel) -> None:
    b = Stander(clock, ["Shadow Arrow", "Undying Resolve"])
    sb = b.skillbook
    assert sb is not None
    sb.press_confirmed, sb.last_cast = True, clock.now
    began = clock.now
    b.stand()
    assert shields(b) == ["Undying Resolve"] and clock.now - began >= sb.gcd() - 0.5


def test_a_shield_on_us_already_raises_no_other(clock: Clock, ground: MapModel) -> None:
    b = Stander(clock, ["Fireball", "Lava Armor", "Magic Shield"])
    sb = b.skillbook
    assert sb is not None
    sb.used["Magic Shield"] = clock.now - 3.0                      # up for 10 s
    b.stand()
    assert shields(b) == []
    clock.advance(30.0)                                            # down, and still cooling down: the next
    b.stand()
    assert shields(b) == ["Lava Armor"]


def test_a_shield_pressed_a_moment_ago_raises_no_other(clock: Clock, ground: MapModel) -> None:
    b = Stander(clock, ["Fireball", "Lava Armor", "Magic Shield"])
    sb = b.skillbook
    assert sb is not None
    sb.pending["Magic Shield"] = clock.now                         # the fight's own press, on its way
    b.stand()
    assert shields(b) == []


@pytest.mark.parametrize("use, hp, want", [("never", 100000, ["Lava Armor"]), ("emergency", 100000, ["Lava Armor"]),
                                            ("emergency", 30000, ["Magic Shield"])])
def test_the_player_s_choice_for_a_shield_is_kept(clock: Clock, ground: MapModel, use: str, hp: int,
                                                  want: list[str]) -> None:
    b = Stander(clock, ["Fireball", "Lava Armor", "Magic Shield"], skill_use={"Magic Shield": use})
    b.hp = hp
    b.stand()
    assert shields(b) == want


def test_raised_with_the_class_buffs_box_unticked(clock: Clock, ground: MapModel) -> None:
    b = Stander(clock, ["Fireball", "Magic Shield"], use_buffs=False)
    b.stand()
    assert shields(b) == ["Magic Shield"]


@pytest.mark.parametrize("skills", [["Arcane Shot", "Turtle Guardian"], ["Fireball"]])
def test_no_shield_that_would_stop_us_attacking_and_none_without_one(clock: Clock, ground: MapModel,
                                                                     skills: list[str]) -> None:
    b = Stander(clock, skills)
    assert not b.stand()
    assert shields(b) == []


def test_no_shield_without_a_skill_book_or_with_a_window_open(clock: Clock, ground: MapModel) -> None:
    b = Stander(clock, ["Fireball", "Magic Shield"])
    b.dialog_open = True
    b.stand()
    assert shields(b) == []
    b.dialog_open = False
    b.p["smart_skills"] = False                                     # even with a book about (a dungeon's)
    b.stand()
    assert shields(b) == []
    b.p["smart_skills"] = True
    b.__dict__["skillbook"] = None
    b.stand()
    assert shields(b) == []


def test_a_boss_that_dies_while_the_cooldown_runs_is_not_shielded_from(clock: Clock, ground: MapModel) -> None:
    b = Stander(clock, ["Shadow Arrow", "Undying Resolve"])
    sb = b.skillbook
    assert sb is not None
    sb.press_confirmed, sb.last_cast = True, clock.now
    real = b.sleep

    def sleep(seconds: float) -> None:
        real(seconds)
        sb.downed[b.bosses[0]["id"]] = clock.now
    b.sleep = sleep                                                   # type: ignore[method-assign]
    b.stand()
    assert shields(b) == []


def test_only_the_third_catch_raises_it(clock: Clock, ground: MapModel) -> None:
    b = Stander(clock, ["Fireball", "Magic Shield"])
    b.look_early, b.walk_heal = None, None                                 # type: ignore[attr-defined]
    b.__dict__.update(boss_range_arrived=-math.inf, boss_range_caught=0, boss_range_next=0.0)
    assert bossrange.step(as_bot(b), b.snap(), -1, b.bosses[0], 19.0)      # a move, not a stand
    assert b.walks and "Magic Shield" not in b.events[:1]
    assert not any("as we stop to stand" in line for line in b.lines)
