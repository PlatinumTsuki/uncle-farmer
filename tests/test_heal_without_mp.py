# pyright: reportPrivateUsage=false
"""A healer with no magic left doesn't count on its heal skill. The red potions were kept for under
heal_potion_below (50%) as long as the skill was on a key, so a Priest or Sorceress with no MP and no
blue potion waited for half its HP before drinking one."""
from __future__ import annotations

from typing import Any

import pytest
from conftest import Clock, as_kind, returning, stand_in
from test_health_extra import H, FakeBook

from unclefarmer import atlas, gamekeys
from unclefarmer.clock import CLOCK
from unclefarmer.engine import beasts, pets
from unclefarmer.engine.botparts import farming, health
from unclefarmer.engine.botparts.base import Stopped
from unclefarmer.engine.botparts.farming import FarmingMixin
from unclefarmer.engine.combat import SkillBook

HEAL: dict[str, Any] = {"name": "Heal", "mana_pct": 2}


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock()
    monkeypatch.setattr(CLOCK, "time", c)
    monkeypatch.setattr(health.repair, "check", stand_in(health.repair.check, returning(False)))
    monkeypatch.setattr(gamekeys, "slot_key_list",
                        stand_in(gamekeys.slot_key_list, lambda: ["1", "2", "3", "4", "5", "6"]))
    return c


class Town(H, FarmingMixin):
    """H, with the farm's healing up after a flee."""


class Book(FakeBook):
    """FakeBook with the heal's record as the data gives it, and its support skills (no dispel here),
    which the MP requests ask a book for."""

    def __init__(self, heal: dict[str, Any] | None = None, ok: bool = True) -> None:
        super().__init__(ok=ok)
        self._heal = heal

    def support_skills(self) -> list[dict[str, Any]]:
        return []


def healer(profile: dict[str, Any] | None = None, heal: dict[str, Any] | None = None, kind: type[H] = H) -> H:
    """A healer on a farm: red potions on a key and drunk under 70%, under 50% while the heal counts."""
    h = kind(dict({"hp_key": "auto", "hp_potion": "auto", "hp_below": 70, "heal_potion_below": 50,
                   "vitals_key": "r", "use_dispel": False}, **(profile or {})))
    h.link.slots = {"1": [10, 1]}
    h.link.bagfull = [{"uid": 1, "name": "Large Red Potion", "count": 50, "type": 10}]
    h.skillbook = as_kind(SkillBook, Book(heal=heal or HEAL))
    return h


def at(mp: int | None, hp: int = 600) -> dict[str, Any]:
    """60% HP; mp of 1,000 as the own-HP key's answer and the sheet give it (None: not read)."""
    me: dict[str, Any] = {"hp": hp, "maxhp": 1000, "x": 1.0, "y": 1.0}
    if mp is not None:
        me["vitals"] = {"mp": mp, "age_ms": 0}
        me["sheet"] = {"mp": mp, "maxmp": 1000, "age": 0}
    return me


def red_drunk(h: H, me: dict[str, Any], clock: Clock) -> bool:
    before = h.keys_pressed.count("1")
    clock.advance(30)
    h._me = me
    h.look_after(me)
    return h.keys_pressed.count("1") > before


def test_without_the_magic_for_the_heal_red_potions_go_at_their_usual_mark(clock: Clock) -> None:
    h = healer()
    assert not red_drunk(h, at(500), clock)        # the heal does the rest
    assert red_drunk(h, at(19), clock)             # 2% of 1,000 is 20: not even one heal
    assert red_drunk(h, at(0), clock)
    assert not red_drunk(h, at(20), clock)         # enough for one heal: counted on again


def test_an_mp_not_read_changes_nothing(clock: Clock) -> None:
    h = healer()
    assert not red_drunk(h, at(None), clock)
    assert red_drunk(h, at(None, hp=400), clock)   # under the heal's own mark, as before


def test_the_cost_is_the_skills_own(clock: Clock) -> None:
    assert not red_drunk(healer(), at(25), clock)
    assert red_drunk(healer(heal={"name": "Recover", "mana_pct": 3}), at(25), clock)
    assert red_drunk(healer(heal={"name": "Heal"}), at(99), clock)        # no cost in the data: 10%
    assert not red_drunk(healer(heal={"name": "Heal"}), at(100), clock)


def test_with_mp_potions_unticked_the_magic_is_read_all_the_same(clock: Clock) -> None:
    h = healer({"mp_use": False})
    assert not red_drunk(h, at(500), clock)
    assert "r" in h.keys_pressed                   # MP asked for, with the own-HP key here
    assert red_drunk(h, at(5), clock)
    assert h.mp_share is None                      # what the pet's heal and the fights go by: as before


def test_mp_potions_unticked_and_no_heal_asks_for_nothing(clock: Clock) -> None:
    h = healer({"mp_use": False})
    h.skillbook = as_kind(SkillBook, Book(heal=None))
    assert red_drunk(h, at(5), clock)
    assert "r" not in h.keys_pressed


def test_the_magic_a_blue_potion_gave_back_counts(clock: Clock) -> None:
    h = healer()
    h.mp_seen = clock.now + 30          # the reading the potion was drunk after
    h.mp_added = 300.0
    assert not red_drunk(h, at(5), clock)


def test_a_heal_the_player_keeps_off_stays_off(clock: Clock) -> None:
    for profile in ({"heal_with_skill": False}, {"smart_skills": False}):
        assert red_drunk(healer(profile), at(500), clock)


def test_no_book_no_heal_or_a_book_not_read_says_nothing_about_mp(clock: Clock) -> None:
    h = healer()
    h.skillbook = None
    assert not h.no_mp_for_heal(at(0), clock.now)
    h.skillbook = as_kind(SkillBook, Book(ok=False, heal=HEAL))
    assert not h.no_mp_for_heal(at(0), clock.now)
    h.skillbook = as_kind(SkillBook, Book(heal=None))
    assert not h.no_mp_for_heal(at(0), clock.now)


def test_the_pets_heal_is_judged_as_before(clock: Clock) -> None:
    """The pet's and a teammate's heals go by their own rules: only our own red potions changed."""
    h = healer({"mp_use": False, "pet_heal_with_skill": True})
    h.agent_act = True                                  # type: ignore[attr-defined]
    red_drunk(h, at(5), clock)
    assert pets.heal_coming(h, 80.0, clock.now)         # type: ignore[arg-type]  # MP unknown to it, as before


@pytest.mark.parametrize("mp,walks", [(500, [(30.0, 30.0)]), (5, [])])
def test_no_walk_out_of_town_to_heal_with_no_magic(mp: int, walks: list[tuple[float, float]], clock: Clock,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """In the safe zone at (1, 1), with a spot to cast from at (30, 30)."""
    monkeypatch.setattr(beasts, "owned", returning([]))

    def cast_spot(_mid: int, _cell: object) -> tuple[int, tuple[int, int]]:
        return 10, (30, 30)

    def in_safe_zone(_mid: int, x: float, _y: float) -> bool:
        return x < 30
    monkeypatch.setattr(farming.travel, "cast_spot", cast_spot)
    monkeypatch.setattr(atlas, "in_safe_zone", in_safe_zone)
    h = healer(kind=Town)
    assert isinstance(h, Town)
    h.skillbook.own_heal_mark = returning(85.0)         # type: ignore[union-attr]
    h.sleep = clock.advance                             # type: ignore[method-assign, assignment]
    h._danger_near = returning(False)                   # type: ignore[method-assign]
    h._me = at(mp)
    walked: list[tuple[float, float]] = []
    h.walk_to = walked.append                           # type: ignore[method-assign, assignment]
    h.set_modes = returning(None)                       # type: ignore[method-assign]
    assert FarmingMixin._heal_outside(h) is False       # pyright: ignore[reportPrivateUsage]
    assert walked == walks                              # (the walk here goes nowhere: still in town)


def reds_gone(heal: dict[str, Any] | None, clock: Clock) -> H:
    """A healer that has counted on its heal, then has no red potion left (seen twice, 4 s apart)."""
    h = healer()
    assert not red_drunk(h, at(500), clock)        # the heal is on a key, and counted on
    h.skillbook = as_kind(SkillBook, Book(heal=heal))     # the keys, as read again after a pause
    h.potion_stock = returning(0)                  # type: ignore[method-assign]
    h._restock_brings = returning(False)           # type: ignore[method-assign]
    h._reserve_blocks = returning(False)           # type: ignore[method-assign]
    h.watch_potions(clock.now)
    clock.advance(4)
    return h


def test_a_heal_taken_off_the_keys_is_no_longer_counted_on(clock: Clock) -> None:
    """With the heal gone, running out of red potions stops the run as for any other class."""
    h = reds_gone(None, clock)
    with pytest.raises(Stopped, match="out of red potions"):
        h.watch_potions(clock.now)


def test_with_the_heal_still_there_no_red_potions_left_is_only_said(clock: Clock) -> None:
    h = reds_gone(HEAL, clock)
    h.watch_potions(clock.now)
    assert any("healing with skills only" in line for line in h.lines)


@pytest.mark.parametrize("fighting,every", [(True, health.ASK_EVERY), (False, health.ASK_QUIET)])
def test_in_a_fight_the_magic_is_read_often_while_the_heal_holds_the_red_potions_back(
        fighting: bool, every: float, clock: Clock) -> None:
    h = healer({"mp_use": False, "vitals_key": ""})
    asked: list[float] = []

    def ask(_what: str) -> bool:
        asked.append(clock.now)
        return True
    h.ask_vitals = ask                             # type: ignore[method-assign]
    h.agent_ask, h._heals, h.in_fight, h.mp_share = True, True, fighting, None
    start = clock.now
    for _second in range(int(health.ASK_QUIET) * 2 + 1):
        h.check_mp(clock.now, at(500))
        clock.advance(1.0)
    assert [t - start for t in asked[:2]] == [0.0, every]
