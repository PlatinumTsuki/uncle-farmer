"""A chest next to us opened while something hits us (profile chest_under_attack): only close,
only with HP to spare, no boss near, once per chest - then the fight comes first."""

from __future__ import annotations

from typing import Any

import pytest

from test_chest_retries import Racer
from test_chests import chest, go, wolf

from unclefarmer.engine import chests


class Hurt(Racer):
    """We stand at 100,100 with HP; something casts at us (attackers)."""

    def __init__(self, entities: list[dict[str, Any]] | None = None, p: dict[str, Any] | None = None,
                 stays: int = 0) -> None:
        super().__init__([chest(x=103, y=100)] if entities is None else entities,
                         {"chest_under_attack": True, **(p or {})}, stays)
        self.hp = 100
        self.hitting = {-1}

    def snap(self) -> dict[str, Any]:
        s = super().snap()
        s["self"] = dict(s["self"], hp=self.hp, maxhp=100)
        return s


def test_unticked_the_fight_comes_first() -> None:
    b = Hurt(p={"chest_under_attack": False})
    assert not go(b)
    assert b.talks == []


def test_next_to_us_with_hp_to_spare_it_is_opened() -> None:
    b = Hurt()
    assert go(b)
    assert len(b.talks) == 1 and b.chests.opened == 1
    assert b.logged("a chest is right here") == 1


def test_under_the_mark_it_is_not() -> None:
    b = Hurt(p={"chest_attack_hp": 70})
    b.hp = 69
    assert not go(b)
    b.hp = 70
    assert go(b)


def test_with_no_hp_known_it_is_not() -> None:
    b = Hurt()
    b.hp = 0
    assert not go(b)
    assert b.talks == []


def test_further_off_it_waits_for_the_fight() -> None:
    b = Hurt([chest(x=106, y=100)])
    assert not go(b)
    b.hitting = set()
    assert go(b)


def test_a_wall_in_between_makes_it_far() -> None:
    b = Hurt()
    b.walls = {-129}
    assert not go(b)


@pytest.mark.parametrize("keep", [40, 0])
def test_a_boss_near_keeps_us_off_even_with_the_boss_distance_off(
        keep: int, monkeypatch: pytest.MonkeyPatch) -> None:
    boss = dict(wolf(112, 100), id=-50, name="King beetle", hp=79730, maxhp=79730)
    monkeypatch.setattr(chests.bosses, "names", lambda: {"king beetle"})
    b = Hurt([chest(x=103, y=100), boss], {"boss_distance": keep})
    assert not go(b)
    assert b.talks == []


def test_a_zone_to_leave_comes_first(monkeypatch: pytest.MonkeyPatch) -> None:
    def leave(_bot: object) -> bool:
        return True
    monkeypatch.setattr(chests.hazards, "leave_due", leave)
    b = Hurt()
    assert not go(b)


def test_hp_falling_once_the_menu_is_up_chooses_nothing() -> None:
    b = Hurt()

    def struck(bot: Racer) -> None:
        assert isinstance(bot, Hurt)
        bot.hp = 30
    b.on_menu = [struck]
    assert go(b)
    assert b.ways == [] and b.chests.opened == 0 and b.chests.skip == {}
    assert b.closed == 1 and b.modes_set == 1


def test_only_one_try_while_attacked_then_the_fight() -> None:
    b = Hurt(stays=99)
    assert go(b)
    assert len(b.talks) == 1 and len(b.ways) == 1
    assert not go(b)                                   # the fight now
    b.hitting = set()
    assert go(b)                                       # after it, as before: at once, three times in all
    assert len(b.ways) == 3


def test_a_talk_that_fails_while_attacked_is_not_tried_again_before_the_fight() -> None:
    b = Hurt()
    b.answers = False
    assert go(b)
    assert not go(b)
    assert len(b.talks) == 1 and b.chests.skip == {}


def test_attacked_between_tries_it_gets_one_more_try_only() -> None:
    b = Hurt(stays=99)
    b.hitting = set()

    def hit(bot: Racer) -> None:
        bot.hitting = {-1}
    b.on_choice = [hit]
    assert go(b)
    assert len(b.ways) == 2                            # one under attack, no third
    assert not go(b)


def test_one_out_of_sight_is_not_gone_back_for_while_attacked() -> None:
    b = Hurt([chest(x=103, y=100)])
    b.hitting = set()
    b.snap()
    b.entities = []
    b.hitting = {-1}
    assert not go(b)
    assert b.talks == []


def test_a_new_chest_under_the_same_id_is_not_held_to_the_old_try() -> None:
    b = Hurt(stays=99)
    assert go(b)
    b.chests.forget(cid=-129)
    assert b.chests.dared == set()
    assert go(b)
