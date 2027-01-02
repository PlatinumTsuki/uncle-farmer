# pyright: reportPrivateUsage=false
"""The Mage's class profile (classplay) and its ice (engine/mage.py): its own rules live there, and no
other class meets them."""
from __future__ import annotations

from typing import Any

import pytest
from conftest import ME, Clock, fight

from unclefarmer.engine import bosses, classplay, combat, combos, mage, xpcard

OTHERS = [name for name in classplay.PLAYS if name != "Mage"]


def test_the_mage_profile_names_every_skill_it_has() -> None:
    assert set(classplay.of("Mage").uses) == {s["name"] for s in combat.knowledge()["Mage"]}


def test_the_ice_is_the_mage_s_alone() -> None:
    assert classplay.of("Mage").ice is mage.MageIce
    assert all(classplay.of(name).ice is None for name in OTHERS)
    assert classplay.UNKNOWN.ice is None


def test_the_mage_s_combos_come_from_its_profile() -> None:
    mine = {s["name"] for s in combat.knowledge()["Mage"]}
    talents = {"Ice Finger", "Freezing Cold", "Crisp Wisdom"}
    assert classplay.of("Mage").combos == mage.MAGE_RULES
    own = combos.rules_for(talents, mine, "Mage")
    assert [{k: v for k, v in r.items() if k != "kind"} for r in own] == list(mage.MAGE_RULES)
    assert not [r for r in combos.RULES if any(n in mine for n in combos._names(r[next(
        k for k in combos.KINDS if k in r)]))]
    # a book that couldn't tell its class still gets every class's rules
    assert all(r in combos.rules_for(talents, mine) for r in own)


def test_no_other_class_meets_a_mage_rule() -> None:
    know = combat.knowledge()
    every_talent = {r["talent"] for r in [*combos.RULES, *classplay.all_combos()] if r["talent"]}
    for name in OTHERS:
        keys = {s["name"] for s in know[name]}
        got = [{k: v for k, v in r.items() if k != "kind"} for r in combos.rules_for(every_talent, keys, name)]
        assert not [r for r in got if r in mage.MAGE_RULES], name


def test_only_the_mage_has_a_skill_that_freezes() -> None:
    """The freeze is all the ice tracks: no other class's cast could ever have marked a monster."""
    freezing = {cls for cls, skills in combat.knowledge().items()
                if any("freeze" in (s.get("effects") or ()) for s in skills)}
    assert freezing == {"Mage"}


def swing(t: float, caster: int) -> dict[str, Any]:
    """A monster's cast report naming us among whom it hit."""
    return {"t": int(t * 1000), "caster": caster, "skill": "Bite", "hits": [[ME, 3, 500]], "targets": [[ME, 90000]]}


def ours(t: float, skill: str, struck: list[int]) -> dict[str, Any]:
    return {"t": int(t * 1000), "caster": ME, "skill": skill, "hits": [[m, 3, 900] for m in struck],
            "targets": [[m, 40000] for m in struck]}


def test_only_frost_nova_freezes() -> None:
    """Ice Lance's text speaks of frozen targets (3x damage on them); it freezes nothing."""
    assert [s["name"] for s in combat.knowledge()["Mage"] if "freeze" in (s.get("effects") or ())] == ["Frost Nova"]


def test_an_ice_lance_holds_no_channel_back_less(clock: Clock) -> None:
    _g, _b, sb = fight(clock, ["Magic Sphere", "Ice Lance", "Frost Nova", "Ice Arrow"], [], 0.1)
    now = clock.now + 30
    sb.swings.clear()
    sb._note_swing(swing(now - 1.0, -5), ME)                    # its next swing: in 1 s
    sb._fold_cast(ours(now - 0.5, "Ice Lance", [-5]), ME)
    assert sb.ice is not None and not sb.ice.frozen
    assert not sb.channel_safe({"cast": 1.5}, now)
    # nor does it hold a frozen one: it is damage, which breaks the freeze
    sb._fold_cast(ours(now - 0.4, "Frost Nova", [-5]), ME)
    assert sb.channel_safe({"cast": 1.5}, now)
    sb._fold_cast(ours(now - 0.3, "Ice Lance", [-5]), ME)
    assert not sb.channel_safe({"cast": 1.5}, now)


ROOM_KEYS = ["Magic Sphere", "Ice Lance", "Ice Arrow", "Frost Nova"]


def surrounded(clock: Clock, keys: list[str] = ROOM_KEYS, profile: dict[str, Any] | None = None,
               name: str = "Wolf", lance_ago: float | None = 3.0) -> tuple[combat.SkillBook, dict[str, Any],
                                                                           dict[str, Any], float]:
    """A target 19 tiles off and two monsters 4 tiles from us that just struck: an arrow would break.
    Ice Lance went lance_ago seconds ago (3: ready again in 3.3 s, in time for an arrow after a freeze)."""
    _g, _b, sb = fight(clock, keys, [], 0.1, profile=profile)
    clock.advance(30.0)
    if lance_ago is not None:
        sb.used["Ice Lance"] = clock.now - lance_ago
    me = {"id": ME, "x": 50.0, "y": 50.0, "hp": 100000, "maxhp": 100000}
    mobs = [{"id": -5 - i, "x": x, "y": 50.0 + i * 0.5, "hp": 90000, "maxhp": 90000, "name": name,
             "kind": "monster", "side": 1} for i, x in enumerate((69.0, 54.0, 46.0))]
    sb.swings.clear()
    sb._note_swing(swing(clock.now - 1.0, -6), ME)
    sb._note_swing(swing(clock.now - 0.9, -7), ME)
    return sb, {"self": me, "entities": [me] + mobs}, mobs[0], 19.0


def picked(sb: combat.SkillBook, snap: dict[str, Any], target: dict[str, Any], dist: float) -> str | None:
    """One pick, checked against the target's distance as a fight's press is (fight_can_press)."""
    got = sb.pick(snap, target, target_check=lambda s: sb.reaches(s, dist), burst=True)
    return got[1] if isinstance(got, tuple) else None


def test_frost_nova_makes_room_for_the_arrow_the_swings_hold_back(clock: Clock) -> None:
    sb, snap, target, dist = surrounded(clock)
    assert "Ice Arrow" not in {s["name"] for s in sb._usable(sb.page(), False, clock.now)[0]}
    assert picked(sb, snap, target, dist) == "Frost Nova"
    nova = sb.skill("Frost Nova") or {}
    assert sb.reaches(nova, dist)            # the press and its burst go, the target 19 tiles off
    picked(sb, snap, target, dist)           # the next pick: it is pressed already
    assert not sb.reaches(nova, dist)


@pytest.mark.parametrize("keys, profile", [
    (["Magic Sphere", "Ice Lance", "Frost Nova"], None),                       # no arrow to protect
    (ROOM_KEYS, {"skill_use": {"Ice Arrow": "never"}}),
    (ROOM_KEYS, {"use_combos": False}),                                        # nothing starts the arrow
])
def test_no_room_without_a_channel_the_bot_would_start(clock: Clock, keys: list[str],
                                                       profile: dict[str, Any] | None) -> None:
    sb, snap, target, dist = surrounded(clock, keys, profile)
    assert picked(sb, snap, target, dist) != "Frost Nova"


def test_no_room_when_ice_lance_would_go_before_the_arrow(clock: Clock) -> None:
    sb, snap, target, dist = surrounded(clock, lance_ago=None)
    assert picked(sb, snap, target, dist) == "Ice Lance"


def test_no_room_when_no_arrow_would_follow_the_lance_just_cast(clock: Clock) -> None:
    """Ice Lance gone a moment ago: the arrow wouldn't go for seconds, so the pack gets Ice Storm."""
    sb, snap, target, dist = surrounded(clock, [*ROOM_KEYS, "Ice Storm"], lance_ago=0.5)
    sb.used.pop("Ice Storm", None)
    snap["entities"] += [dict(target, id=-20 - i, x=69.0, y=51.0 + i) for i in range(3)]     # a pack on the target
    assert picked(sb, snap, target, dist) == "Ice Storm"


def test_the_arrow_follows_the_frost_nova_that_made_room_for_it(clock: Clock) -> None:
    sb, snap, target, dist = surrounded(clock)
    assert picked(sb, snap, target, dist) == "Frost Nova"
    sb._fold_cast(ours(clock.now, "Frost Nova", [-6, -7]), ME)
    clock.advance(1.3)                               # its global cooldown is over
    assert picked(sb, snap, target, dist) == "Ice Arrow"


@pytest.mark.parametrize("what", ["refused", "no magic"])
def test_no_arrow_for_an_ice_lance_that_cannot_go(clock: Clock, what: str) -> None:
    _g, b, sb = fight(clock, ARROW_KEYS, [], 0.1)
    assert sb.ice is not None
    now = clock.now + 30
    arrow = sb.skill("Ice Arrow") or {}
    assert sb.ice.filler_worth(arrow, now)
    if what == "refused":
        sb.refuse("Ice Lance", now)
    else:
        b.heal_magic = (1000.0, 20000.0)             # type: ignore[attr-defined]  # (Ice Lance costs 3000)
    assert not sb.ice.filler_worth(arrow, now)


def test_room_for_the_arrow_the_player_wants_whenever_ready(clock: Clock) -> None:
    sb, snap, target, dist = surrounded(clock, profile={"use_combos": False, "skill_use": {"Ice Arrow": "ready"}})
    assert picked(sb, snap, target, dist) == "Frost Nova"


def is_lord(e: dict[str, Any]) -> bool:
    return e.get("name") == "Lord"


def test_no_room_against_a_boss_which_a_freeze_does_not_hold(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bosses, "is_boss", is_lord)
    sb, snap, target, dist = surrounded(clock, name="Lord")
    assert picked(sb, snap, target, dist) != "Frost Nova"


def test_no_room_while_walking(clock: Clock) -> None:
    sb, snap, target, dist = surrounded(clock)
    sb.on_the_move = True
    assert picked(sb, snap, target, dist) != "Frost Nova"


ARROW_KEYS = ["Magic Sphere", "Ice Lance", "Ice Arrow"]


def test_the_arrow_goes_only_to_build_a_spike_for_the_next_lance(clock: Clock) -> None:
    g, _b, _sb = fight(clock, ARROW_KEYS, [], 40, mob_hp=10_000_000)
    xs = [n.rstrip("*") for n in g.log]
    assert xs.count("Magic Sphere") > xs.count("Ice Arrow") >= 3, xs
    # (but for the first pick, every arrow is the one before an Ice Lance)
    assert all(xs[i + 1] == "Ice Lance" for i, n in enumerate(xs[:-1]) if n == "Ice Arrow"), xs


@pytest.mark.parametrize("keys, profile", [
    (["Magic Sphere", "Ice Arrow"], None),                                # no Ice Lance on a key
    (ARROW_KEYS, {"skill_use": {"Ice Lance": "never"}}),
    (ARROW_KEYS, {"skill_use": {"Ice Lance": "emergency"}}),
    (ARROW_KEYS, {"use_combos": False}),
])
def test_no_arrow_without_an_ice_lance_to_spend_its_spike(clock: Clock, keys: list[str],
                                                          profile: dict[str, Any] | None) -> None:
    g, _b, sb = fight(clock, keys, [], 30, mob_hp=10_000_000, profile=profile)
    assert "Ice Arrow" not in {n.rstrip("*") for n in g.log}, g.log
    assert not sb.uses_points()


@pytest.mark.parametrize("talents, spikes, worth", [
    ([], None, True), ([], 4, True), ([], 5, False), (["Ice Finger"], 5, True),
])
def test_no_arrow_at_five_spikes_unless_it_condenses(clock: Clock, talents: list[str], spikes: int | None,
                                                     worth: bool) -> None:
    _g, _b, sb = fight(clock, ARROW_KEYS, talents, 0.1)
    assert sb.ice is not None
    now = clock.now + 30
    sb.ice.read(0)
    if spikes is not None:
        sb.note_points_read(spikes, now)              # the T key's answer
    assert sb.ice.filler_worth(sb.skill("Ice Arrow") or {}, now) is worth


def test_no_arrow_while_an_ice_lance_is_on_its_way(clock: Clock) -> None:
    _g, _b, sb = fight(clock, ARROW_KEYS, [], 0.1)
    assert sb.ice is not None
    now = clock.now + 30
    arrow = sb.skill("Ice Arrow") or {}
    assert sb.ice.filler_worth(arrow, now)
    sb.pending["Ice Lance"] = now - 0.2
    assert not sb.ice.filler_worth(arrow, now)
    assert sb.ice.filler_worth(arrow, now + mage.PRESSED_FOR)      # (never reported: not held for ever)


def test_the_t_key_is_read_only_once_five_spikes_may_be_there(clock: Clock) -> None:
    """The game reads every answer of T out: not before enough arrows have hit to build all five."""
    _g, _b, sb = fight(clock, ARROW_KEYS, [], 0.1)
    assert sb.class_play.resource == "spikes" and not sb.uses_points()
    t = clock.now + 30
    for n in range(4):
        sb._fold_cast(ours(t + n, "Ice Arrow", [-5]), ME)
    assert not sb.uses_points()
    sb._fold_cast(ours(t + 4, "Ice Arrow", [-5]), ME)
    assert sb.uses_points()
    sb.take_points({"points": {"n": 2, "age_ms": 0}})          # two of them left: three more arrows first
    assert not sb.uses_points()
    for n in range(3):
        sb._fold_cast(ours(t + 5 + n, "Ice Arrow", [-5]), ME)
    assert sb.uses_points()
    _g, _b, sb = fight(clock, ARROW_KEYS, ["Ice Finger"], 0.1)    # an arrow is of use at five too
    for n in range(8):
        sb._fold_cast(ours(t + n, "Ice Arrow", [-5]), ME)
    assert not sb.uses_points()


def test_the_player_s_whenever_ready_arrow_goes_without_an_ice_lance(clock: Clock) -> None:
    g, _b, _sb = fight(clock, ["Magic Sphere", "Ice Arrow"], [], 10, profile={"skill_use": {"Ice Arrow": "ready"}})
    assert "Ice Arrow" in {n.rstrip("*") for n in g.log}


HURT = {"id": ME, "x": 50.0, "y": 50.0, "hp": 20000, "maxhp": 100000}


def struck_book(clock: Clock, keys: list[str], profile: dict[str, Any] | None = None) -> combat.SkillBook:
    """A Mage's book with a monster striking at it, every cooldown of the short first fight over."""
    _g, b, sb = fight(clock, keys, [], 0.1, profile=profile)
    b.attackers = lambda: {-5}                         # type: ignore[method-assign]
    clock.advance(40.0)
    return sb


def test_ice_barrier_is_only_the_very_last_thing(clock: Clock) -> None:
    """The general rule: under 25% HP, and never raised walking off from a boss."""
    sb = struck_book(clock, ["Magic Sphere", "Ice Barrier"])
    assert sb.emergency(dict(HURT, hp=30000), clock.now, fighting=True) is None
    assert sb.stand_shield(HURT, clock.now) is None
    assert "Ice Barrier" not in {name for name, _when in sb.class_play.flight}
    got = sb.emergency(HURT, clock.now, fighting=True)
    assert got is not None and got[1] == "Ice Barrier"


def test_the_player_s_never_keeps_ice_barrier_down(clock: Clock) -> None:
    sb = struck_book(clock, ["Magic Sphere", "Ice Barrier"], {"skill_use": {"Ice Barrier": "never"}})
    assert sb.emergency(HURT, clock.now, fighting=True) is None


SHIELD_KEYS = ["Magic Sphere", "Ice Shield", "Ice Barrier"]
FINE = {"id": ME, "x": 50.0, "y": 50.0, "hp": 100000, "maxhp": 100000}


def test_ice_shield_goes_up_at_the_first_strike_and_again_off_cooldown_while_struck(clock: Clock) -> None:
    assert classplay.of("Mage").use("Ice Shield") == classplay.STRUCK
    _g, b, sb = fight(clock, SHIELD_KEYS, [], 0.1)       # nothing strikes at us
    clock.advance(40.0)
    assert sb.class_press(FINE, clock.now, (False, 1)) is None      # a fight starting is no reason
    b.attackers = lambda: {-5}                         # type: ignore[method-assign]  # the first strike
    got = sb.class_press(FINE, clock.now, (False, 1))
    assert got is not None and got[1] == "Ice Shield"
    clock.advance(10.0)                          # still on us: not again
    assert sb.class_press(FINE, clock.now, (False, 1)) is None
    clock.advance(21.0)
    b.attackers = lambda: set[int]()             # type: ignore[method-assign]  # ready, but nothing strikes
    assert sb.class_press(FINE, clock.now, (False, 1)) is None
    b.attackers = lambda: {-5}                         # type: ignore[method-assign]
    got = sb.class_press(FINE, clock.now, (False, 1))
    assert got is not None and got[1] == "Ice Shield"


def test_no_ice_shield_with_nothing_to_fight(clock: Clock) -> None:
    sb = struck_book(clock, SHIELD_KEYS)
    assert sb.class_press(FINE, clock.now, None) is None
    assert sb.buff_now(FINE, clock.now, None) is None
    assert sb.support(FINE, clock.now) is None


def test_ice_shield_goes_before_winter_horn_whatever_their_keys(clock: Clock) -> None:
    sb = struck_book(clock, ["Magic Sphere", "Winter Horn", "Ice Shield"])
    clock.advance(110.0)                         # (Winter Horn's 2 minutes since that short fight)
    got = sb.class_press(FINE, clock.now, (False, 1))
    assert got is not None and got[1] == "Ice Shield"


def test_ice_shield_goes_up_walking_off_from_a_boss(clock: Clock) -> None:
    sb = struck_book(clock, SHIELD_KEYS)
    assert sb.class_play.flight == (("Ice Shield", classplay.AT_ONCE),)
    got = sb.stand_shield(FINE, clock.now)
    assert got is not None and got["name"] == "Ice Shield"
    assert (sb.move_guard(FINE, clock.now) or ("", ""))[1] == "Ice Shield"


def test_the_player_s_never_keeps_ice_shield_down(clock: Clock) -> None:
    sb = struck_book(clock, SHIELD_KEYS, {"skill_use": {"Ice Shield": "never"}})
    assert sb.class_press(FINE, clock.now, (False, 1)) is None and sb.stand_shield(FINE, clock.now) is None


def test_winter_horn_goes_in_every_fight_not_only_hard_ones(clock: Clock) -> None:
    _g, _b, sb = fight(clock, ["Magic Sphere", "Winter Horn"], [], 0.1)
    clock.advance(150.0)                         # (its 2 minutes of cooldown since that short fight)
    got = sb.class_press(FINE, clock.now, (False, 1))       # one small monster
    assert got is not None and got[1] == "Winter Horn"


@pytest.mark.parametrize("where", ["a dungeon run", "a dungeon's map"])
def test_in_a_dungeon_winter_horn_waits_for_a_hard_fight(clock: Clock, monkeypatch: pytest.MonkeyPatch,
                                                         where: str) -> None:
    """Two minutes of cooldown: spent on the first monster, it would be missing at the boss."""
    _g, b, sb = fight(clock, ["Magic Sphere", "Winter Horn"], [], 0.1)
    clock.advance(150.0)
    if where == "a dungeon run":
        b.in_instance = True                                    # type: ignore[attr-defined]
    else:
        b.map_id = lambda: 5000                                 # type: ignore[attr-defined]

        def this_dungeon(mid: int | None) -> bool:
            return mid == 5000
        monkeypatch.setattr(xpcard, "dungeon_map", this_dungeon)
    assert sb.class_press(FINE, clock.now, (False, 1)) is None
    assert sb.buff_now(FINE, clock.now, (False, 1)) is None      # one small monster
    got = sb.support(FINE, clock.now, (True, 1))                 # a boss
    assert isinstance(got, tuple) and got[1] == "Winter Horn"


def test_winter_horn_on_no_key_is_named(clock: Clock) -> None:
    _g, b, sb = fight(clock, ["Magic Sphere"], [], 0.1)
    b.lines.clear()
    sb.told_before = frozenset()
    sb.tell_missing({"Magic Sphere", "Winter Horn"})
    assert any("Winter Horn" in line for line in b.lines), b.lines


def test_the_ice_is_made_with_the_book_and_kept_when_the_skills_are_read_again(clock: Clock) -> None:
    _g, _b, sb = fight(clock, ["Magic Sphere", "Frost Nova"], [], 0.1)
    ice = sb.ice
    assert ice is not None and ice.book is sb
    ice.frozen[-5] = clock.now + 5
    sb.reread()
    assert sb.ice is ice and ice.frozen
    sb.forget_the_map()
    assert not ice.frozen
    _g, _b, other = fight(clock, ["Fireball"], [], 0.1)
    assert other.ice is None
