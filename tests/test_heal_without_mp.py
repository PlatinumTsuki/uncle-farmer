# pyright: reportPrivateUsage=false
"""A healer with no magic left doesn't count on its heal skill. The red potions were kept for under
heal_potion_below (50%) as long as the skill was on a key, so a Priest or Sorceress with no MP and no
blue potion waited for half its HP before drinking one."""
from __future__ import annotations

from typing import Any

import pytest
from conftest import Bot as GameBot
from conftest import Clock, Game, as_bot, as_kind, as_parts, returning, stand_in
from test_health_extra import H, FakeBook
from test_pet_heal import Healer as PetOwner
from test_pets import PET_ID
from test_team_heal import LEADER, player, snap
from test_team_heal import Healer as TeamHealer

from unclefarmer import atlas, gamekeys
from unclefarmer.clock import CLOCK
from unclefarmer.engine import beasts, pets, teamheal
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


@pytest.mark.parametrize("mp,coming", [(500, True), (5, False)])
def test_the_pets_potion_isnt_held_back_for_a_heal_there_is_no_magic_for(
        mp: int, coming: bool, clock: Clock) -> None:
    """With MP potions unticked there is no mp_share to go by: the look-after step's own answer counts."""
    h = healer({"mp_use": False, "pet_heal_with_skill": True})
    h.agent_act = True                                  # type: ignore[attr-defined]
    red_drunk(h, at(mp), clock)
    assert h.heal_lacks_mp is not coming
    assert pets.heal_coming(h, 80.0, clock.now) is coming         # type: ignore[arg-type]


def test_the_heal_is_counted_on_again_once_the_magic_is_back(clock: Clock) -> None:
    h = healer()
    for mp, lacking in ((500, False), (5, True), (0, True), (20, False)):
        red_drunk(h, at(mp), clock)
        assert h.heal_lacks_mp is lacking, mp
    h.skillbook = as_kind(SkillBook, Book(ok=False, heal=HEAL))     # the keys not read: nothing said by them
    red_drunk(h, at(0), clock)
    assert h.heal_lacks_mp is False


def test_an_own_heal_that_is_off_still_reads_the_magic_for_the_pets_and_teammates(clock: Clock) -> None:
    h = healer({"mp_use": False, "heal_with_skill": False})
    red_drunk(h, at(5), clock)
    assert "r" in h.keys_pressed and h.heal_lacks_mp


@pytest.mark.parametrize("hp,asks", [(600, True), (900, False)])
def test_between_fights_the_magic_is_read_while_a_heal_waits_for_it(
        hp: int, asks: bool, clock: Clock) -> None:
    """With "only at the start and in combat", a heal of ours waiting for magic is still a reason to ask:
    it is pressed again as soon as the magic is back. Nothing hurt, nothing asked."""
    h = healer({"mp_use": False, "health_only_in_combat": True})
    h._init_health_done = True
    red_drunk(h, at(5, hp=hp), clock)                   # the reading so far: no magic
    h.keys_pressed.clear()
    red_drunk(h, at(5, hp=hp), clock)
    assert ("r" in h.keys_pressed) is asks


@pytest.mark.parametrize("extra,asks", [
    ({"following": "Leader"}, True),                                # a teammate may need the heal
    ({"following": "Leader", "profile": {"team_heal": False}}, False),
    ({"following": "Leader", "profile": {"follow_role": "attack"}}, False),
    ({"pet_out": {"id": PET_ID}}, True),                            # the pet out may need it
    ({"pet_out": {"id": PET_ID}, "profile": {"pet_heal_with_skill": False}}, False),
])
def test_between_fights_the_magic_is_read_while_a_heal_we_give_others_waits_for_it(
        extra: dict[str, Any], asks: bool, clock: Clock) -> None:
    """Unhurt ourselves, the pet's and a teammate's heal still wait for the magic: it must be read."""
    h = healer(dict({"mp_use": False, "health_only_in_combat": True}, **extra.get("profile", {})))
    h._init_health_done = True
    for name in ("following", "pet_out"):
        if name in extra:
            setattr(h, name, extra[name])
    red_drunk(h, at(5, hp=900), clock)
    h.keys_pressed.clear()
    red_drunk(h, at(5, hp=900), clock)
    assert ("r" in h.keys_pressed) is asks


def test_while_the_heal_waits_for_magic_it_is_read_often(clock: Clock) -> None:
    h = healer({"mp_use": False, "vitals_key": ""})
    asked: list[float] = []

    def ask(_what: str) -> bool:
        asked.append(clock.now)
        return True
    h.ask_vitals = ask                             # type: ignore[method-assign]
    h.agent_ask, h.heal_lacks_mp, h.mp_share = True, True, None
    start = clock.now
    for _second in range(int(health.ASK_QUIET) + 1):
        h.check_mp(clock.now, at(5))
        clock.advance(1.0)
    assert [t - start for t in asked[:2]] == [0.0, health.ASK_EVERY]


# ---------------------------------------------------------------- the skill book presses no heal it can't pay for
KEYS = ["Heal", "Holy Light", "Light of Miracles"]     # a Priest's quick heal, dispel and big heal
NONE = (0.0, 100000.0)                                 # (MP, max MP): no magic at all
FULL = (100000.0, 100000.0)


def priest(profile: dict[str, Any] | None = None, keys: list[str] = KEYS) -> tuple[GameBot, SkillBook]:
    b = GameBot(Game(Clock(), keys), profile)
    return b, SkillBook(as_parts(b))


def named(sb: SkillBook, name: str) -> dict[str, Any]:
    x = sb.skill(name)
    assert x is not None, name
    return x


def magic(b: GameBot, left: tuple[float, float] | None) -> None:
    b.heal_magic = left                                     # type: ignore[attr-defined]


def test_only_heal_skills_wait_for_magic(clock: Clock) -> None:
    b, sb = priest()
    assert (sb.healer() or {}).get("name") == "Heal"
    magic(b, NONE)
    assert [sb.ready(named(sb, x), clock.now) for x in KEYS] == [False, True, False]
    magic(b, FULL)
    assert [sb.ready(named(sb, x), clock.now) for x in KEYS] == [True, True, True]
    magic(b, None)                                          # no MP read yet: nothing is held
    assert [sb.ready(named(sb, x), clock.now) for x in KEYS] == [True, True, True]


@pytest.mark.parametrize("keys,mp,ready", [
    (["Heal", "Light of Miracles"], 1999, [False, False]),          # Heal costs 2%, Light of Miracles 4%
    (["Heal", "Light of Miracles"], 2000, [True, False]),
    (["Heal", "Light of Miracles"], 3999, [True, False]),
    (["Heal", "Light of Miracles"], 4000, [True, True]),
    (["Healing Wave", "Healing Fountain Totem", "Healing Tide Totem"], 7999, [True, False, False]),
    (["Healing Wave", "Healing Fountain Totem", "Healing Tide Totem"], 8000, [True, True, False]),
    (["Healing Wave", "Healing Fountain Totem", "Healing Tide Totem"], 16000, [True, True, True]),
])
def test_each_heal_waits_for_its_own_cost(keys: list[str], mp: int, ready: list[bool], clock: Clock) -> None:
    b, sb = priest(keys=keys)
    magic(b, (float(mp), 100000.0))
    assert [sb.ready(named(sb, x), clock.now) for x in keys] == ready


def hurt(hp: int = 20000) -> dict[str, Any]:
    return {"id": 1, "x": 5.0, "y": 5.0, "hp": hp, "maxhp": 100000}


@pytest.mark.parametrize("keys,big", [
    (["Heal", "Light of Miracles"], "Light of Miracles"),
    (["Healing Wave", "Healing Fountain Totem"], "Healing Fountain Totem"),
])
def test_a_bad_moment_casts_no_big_heal_without_the_magic_and_one_as_soon_as_there_is(
        keys: list[str], big: str, clock: Clock) -> None:
    b, sb = priest(keys=keys)
    magic(b, (0.0, 100000.0))
    assert sb.emergency(hurt(), clock.now, fighting=True) is None
    magic(b, (50000.0, 100000.0))
    press = sb.emergency(hurt(), clock.now, fighting=True)
    assert press is not None and press[1] == big


def test_a_shield_still_goes_when_the_big_heal_waits_for_magic(clock: Clock) -> None:
    b, sb = priest(keys=["Healing Wave", "Healing Fountain Totem", "Summon Spirit"])
    magic(b, (5000.0, 100000.0))
    press = sb.emergency(hurt(), clock.now, fighting=True)
    assert press is not None and press[1] == "Summon Spirit"


def test_a_channelled_heal_set_to_whenever_ready_waits_for_its_own_cost(clock: Clock) -> None:
    b, sb = priest({"skill_use": {"Divine Anthem": "ready"}}, keys=["Heal", "Divine Anthem"])
    magic(b, (15999.0, 100000.0))                           # 16%
    assert "Divine Anthem" not in [x["name"] for x in sb._usable(0, False, clock.now)[1]]
    magic(b, (16000.0, 100000.0))
    assert "Divine Anthem" in [x["name"] for x in sb._usable(0, False, clock.now)[1]]


def test_heals_are_pressed_without_magic_while_soul_of_redemption_runs(clock: Clock) -> None:
    """Its text: the Priest casts healing skills without costing mana, for 10 seconds."""
    keys = ["Heal", "Light of Miracles", "Soul of Redemption"]
    b, sb = priest(keys=keys)
    magic(b, NONE)
    t = clock.now
    assert [sb.ready(named(sb, x), t) for x in keys[:2]] == [False, False]
    sb.used["Soul of Redemption"] = t
    assert [sb.ready(named(sb, x), t + 9) for x in keys[:2]] == [True, True]
    assert [sb.ready(named(sb, x), t + 10) for x in keys[:2]] == [False, False]


@pytest.mark.parametrize("fight", [None, (False, 1)])
def test_our_heal_isnt_pressed_without_the_magic_and_is_as_soon_as_there_is(
        fight: tuple[bool, int] | None, clock: Clock) -> None:
    b, sb = priest()
    me: dict[str, Any] = {"id": 1, "x": 5.0, "y": 5.0, "hp": 60000, "maxhp": 100000}
    magic(b, NONE)
    assert sb.heal_now(me, clock.now) is None and sb.support(me, clock.now, fight=fight) is None
    magic(b, FULL)
    press = sb.support(me, clock.now, fight=fight)
    assert isinstance(press, tuple) and press[1] == "Heal"


def test_a_dispel_still_goes_without_the_magic_for_the_heal(clock: Clock) -> None:
    """The dispel waits for its own cost (Holy Light 1%), not for the heal's (Heal 2%)."""
    b, sb = priest()
    magic(b, (1500.0, 100000.0))
    me: dict[str, Any] = {"id": 1, "x": 5.0, "y": 5.0, "hp": 60000, "maxhp": 100000,
                          "vitals": {"debuffs": 1, "age_ms": 0}}
    press = sb.support(me, clock.now)
    assert isinstance(press, tuple) and press[1] == "Holy Light"


def test_a_heal_set_to_whenever_ready_waits_for_the_magic_too(clock: Clock) -> None:
    b, sb = priest({"skill_use": {"Heal": "ready"}})
    magic(b, NONE)
    assert "Heal" not in [x["name"] for x in sb._usable(0, False, clock.now)[1]]
    magic(b, FULL)
    assert "Heal" in [x["name"] for x in sb._usable(0, False, clock.now)[1]]


def test_a_teammates_heal_waits_for_the_magic(clock: Clock) -> None:
    b, sb = priest()
    follower = TeamHealer(clock)
    follower.skillbook = sb                                 # type: ignore[assignment]
    seen = snap(player(LEADER, "Leader", 5000))
    magic(b, NONE)
    assert not teamheal.look_after(as_bot(follower), seen)
    assert follower.a.sent == [] and follower.pressed == []
    magic(b, FULL)
    assert teamheal.look_after(as_bot(follower), seen)
    assert follower.pressed


def test_the_pets_heal_waits_for_the_magic(clock: Clock) -> None:
    b, sb = priest()
    owner = PetOwner(clock, hotkeys={"Pet Large Red Potion": "5"})
    owner.skillbook = sb                                    # type: ignore[assignment]
    pet: dict[str, Any] = {"id": PET_ID, "name": "Bo", "hp": 60000, "maxhp": 120000}
    magic(b, NONE)
    assert not pets.heal(as_bot(owner), pet, 50.0, clock.now)
    assert owner.a.sent == [] and owner.pressed == []
    magic(b, FULL)
    assert pets.heal(as_bot(owner), pet, 50.0, clock.now)
    assert owner.pressed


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


def reds_gone(heal: dict[str, Any] | None, clock: Clock, blue: int = 30,
              profile: dict[str, Any] | None = None) -> H:
    """A healer that has counted on its heal, then has no red potion left (seen twice, 4 s apart), with
    `blue` blue potions in the bag."""
    h = healer(profile)
    assert not red_drunk(h, at(500), clock)        # the heal is on a key, and counted on
    h.skillbook = as_kind(SkillBook, Book(heal=heal))     # the keys, as read again after a pause

    def stock(kind: str) -> int:
        return blue if kind == "mp" else 0
    h.potion_stock = stock                         # type: ignore[method-assign]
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


def seen_again(h: H, clock: Clock) -> None:
    """The next looks at the potions, as a farm makes them."""
    for _look in range(3):
        h.watch_potions(clock.now)
        clock.advance(4)


def test_mp_potions_unticked_the_run_stops_with_the_red_ones_and_says_why(clock: Clock) -> None:
    h = reds_gone(HEAL, clock, profile={"mp_use": False})       # blue potions in the bag, but none drunk
    with pytest.raises(Stopped, match="out of red potions"):
        h.watch_potions(clock.now)
    assert any("\"Use MP potions\" is unticked" in line for line in h.lines)
    assert not any("healing with skills only" in line for line in h.lines)


def test_no_blue_potion_carried_the_run_stops_with_the_red_ones_and_says_why(clock: Clock) -> None:
    h = reds_gone(HEAL, clock, blue=0)
    h.watch_potions(clock.now)                                  # no blue: looked at once more first
    assert not h._potions_stopped
    clock.advance(4)
    with pytest.raises(Stopped, match="out of red potions"):
        h.watch_potions(clock.now)
    assert any("no blue potion to drink" in line for line in h.lines)
    assert not any("healing with skills only" in line for line in h.lines)


def test_one_bad_reading_of_the_blue_potions_doesn_t_stop_the_run(clock: Clock) -> None:
    h = reds_gone(HEAL, clock)
    h.watch_potions(clock.now)                                  # healing with skills only
    stock = h.potion_stock
    h.potion_stock = returning(0)                  # type: ignore[method-assign]  # a bag that came back empty
    clock.advance(4)
    h.watch_potions(clock.now)
    h.potion_stock = stock                         # type: ignore[method-assign]
    seen_again(h, clock)
    assert not h._potions_stopped


def test_blue_potions_that_run_out_later_are_the_blue_stop_as_before(clock: Clock) -> None:
    h = reds_gone(HEAL, clock)
    h._potions_had["mp"] = True
    h.watch_potions(clock.now)
    assert not h._potions_stopped

    h.potion_stock = returning(0)                  # type: ignore[method-assign]
    with pytest.raises(Stopped, match="out of (red|blue) potions"):
        seen_again(h, clock)


def test_blue_potions_a_restock_brings_are_taken_ones(clock: Clock) -> None:
    h = reds_gone(HEAL, clock, blue=0)

    def brings(kind: str) -> bool:
        return kind == "mp"
    h._restock_brings = brings                     # type: ignore[method-assign]
    seen_again(h, clock)
    assert not h._potions_stopped
    assert any("healing with skills only" in line for line in h.lines)


def test_the_reserve_that_keeps_blue_potions_out_is_said(clock: Clock) -> None:
    h = reds_gone(HEAL, clock, blue=0)

    def blocks(kind: str) -> bool:
        return kind == "mp"
    h._reserve_blocks = blocks                     # type: ignore[method-assign]
    with pytest.raises(Stopped, match="out of red potions"):
        seen_again(h, clock)
    assert any("blue potions can't be refilled" in line for line in h.lines)


def test_with_stop_when_out_of_potions_unticked_nothing_stops(clock: Clock) -> None:
    for profile in ({"stop_when_out_of_potions": False}, {"stop_when_out_of_potions": False, "mp_use": False}):
        h = reds_gone(HEAL, clock, blue=0, profile=profile)
        seen_again(h, clock)
        assert not h._potions_stopped


def test_red_potions_back_start_the_look_at_the_blue_ones_anew(clock: Clock) -> None:
    h = reds_gone(HEAL, clock, blue=0)
    h.watch_potions(clock.now)                                  # no blue potion: noted once
    assert "heal" in h._potions_out
    h.potion_stock = returning(20)                 # type: ignore[method-assign]
    h.watch_potions(clock.now)
    assert h._potions_out == {}


def test_a_named_blue_potion_that_is_gone_counts_as_none_taken(clock: Clock) -> None:
    """Others in the bag aren't drunk in its place, so the heal skill has no magic coming."""
    h = healer({"mp_potion": "Large Blue Potion"})
    h.link.slots = {}
    h.link.bagfull = [{"uid": 2, "name": "Medium Blue Potion", "count": 40, "type": 11}]
    h._heals = True
    h._potions_had["hp"] = True
    h._restock_brings = returning(False)           # type: ignore[method-assign]
    h._reserve_blocks = returning(False)           # type: ignore[method-assign]
    h._potion_cache()
    with pytest.raises(Stopped, match="out of red potions"):
        for _look in range(4):
            h.watch_potions(clock.now)
            clock.advance(4)
            h._potion_cache()


@pytest.mark.parametrize("profile,blue,goes_on", [
    ({}, 30, True),
    ({"mp_use": False}, 30, False),
    ({"heal_with_skill": False}, 30, False),
    ({}, 0, False),
])
def test_a_healer_carried_on_after_practice_farms_on_once_it_takes_blue_potions_again(
        profile: dict[str, Any], blue: int, goes_on: bool, clock: Clock) -> None:
    """A run stopped for want of red potions, cut while it practised in the secret room, is carried on: before
    its first look at itself it mustn't stop a healer that has blue potions to drink again."""
    h = healer(profile, kind=Town)
    assert isinstance(h, Town)

    def stock(kind: str) -> int:
        return blue if kind == "mp" else 0
    h.potion_stock = stock                         # type: ignore[method-assign]
    h._restock_brings = returning(False)           # type: ignore[method-assign]
    h._reserve_blocks = returning(False)           # type: ignore[method-assign]
    h.practising_without = []
    h.had_potions(["hp"])
    if not goes_on:
        with pytest.raises(Stopped, match="out of red potions"):
            FarmingMixin._still_out_of_potions(as_bot(h), 5302, False)  # pyright: ignore
        return
    FarmingMixin._still_out_of_potions(as_bot(h), 5302, False)  # pyright: ignore
    assert not h._potions_stopped and h._heals
    assert any("heals with Heal" in line for line in h.lines)
    seen_again(h, clock)                           # ... nor at the farm's looks
    assert not h._potions_stopped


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


# ---------------------------------------------------------------- a big heal on the keys waits too
def big_healer(profile: dict[str, Any] | None = None, quick: bool = True,
               use: str = "auto") -> H:
    """A healer with Light of Miracles (4% of max MP) on its keys, with or without a quick heal beside it."""
    h = healer(profile)
    book = Book(heal=HEAL if quick else None)
    book.slots = {0: [{"name": "Light of Miracles", "role": "heal", "mana_pct": 4, "targets": None,     # type: ignore[attr-defined]
                       "use": use, "text": "Wide-range healing skill, heal up to 6 allies. Cost 4% mana."}]}
    h.skillbook = as_kind(SkillBook, book)
    return h


def test_the_look_after_step_notes_the_magic_the_heals_are_pressed_by(clock: Clock) -> None:
    h = big_healer()
    red_drunk(h, at(30), clock)
    assert h.heal_magic == (30, 1000) and not h.heal_lacks_mp    # Heal (2%) yes, Light of Miracles (4%) no
    assert h._heal_short()                                       # pyright: ignore[reportPrivateUsage]
    red_drunk(h, at(40), clock)
    assert h.heal_magic == (40, 1000) and not h._heal_short()    # pyright: ignore[reportPrivateUsage]
    h.skillbook = as_kind(SkillBook, Book(ok=False, heal=HEAL))  # the keys not read: nothing held by them
    red_drunk(h, at(0), clock)
    assert h.heal_magic is None


def test_the_blue_potions_drunk_since_the_reading_count_for_the_big_heals(clock: Clock) -> None:
    h = big_healer()
    h.mp_seen = clock.now + 30          # the reading the potion was drunk after
    h.mp_added = 300.0
    assert h.magic_left(at(5), clock.now + 30) == (305.0, 1000)


def test_a_big_heal_the_player_keeps_off_waits_for_nothing(clock: Clock) -> None:
    h = big_healer(use="never")
    red_drunk(h, at(30), clock)
    assert not h._heal_short()                                   # pyright: ignore[reportPrivateUsage]


def test_with_only_a_big_heal_the_magic_is_read_with_mp_potions_unticked(clock: Clock) -> None:
    """No quick heal, no dispel: without this nothing would read the MP the big heal waits for."""
    h = big_healer({"mp_use": False}, quick=False)
    red_drunk(h, at(30), clock)
    assert "r" in h.keys_pressed


@pytest.mark.parametrize("fighting,every", [(True, health.ASK_EVERY), (False, health.ASK_QUIET)])
def test_in_a_fight_the_magic_is_read_often_while_a_big_heal_waits_for_it(
        fighting: bool, every: float, clock: Clock) -> None:
    h = big_healer({"mp_use": False, "vitals_key": ""}, quick=False)
    asked: list[float] = []

    def ask(_what: str) -> bool:
        asked.append(clock.now)
        return True
    h.ask_vitals = ask                             # type: ignore[method-assign]
    h.agent_ask, h.in_fight, h.mp_share, h.heal_magic = True, fighting, None, (30.0, 1000.0)
    start = clock.now
    for _second in range(int(health.ASK_QUIET) * 2 + 1):
        h.check_mp(clock.now, at(30))
        clock.advance(1.0)
    assert [t - start for t in asked[:2]] == [0.0, every]
