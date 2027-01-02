# pyright: reportPrivateUsage=false
"""The Hunter's class profile (engine/classplay.py, study reponses 2026-12-09-etude-hunter): its area
attacks kept for packs, its shots at the marked targets only on sure marks, its traps, its silent skills
(measured in game), and the player's "emergency" choice for a control skill."""

from __future__ import annotations

from typing import Any

import pytest

from conftest import Clock, as_parts, hunt_of, skill_info
from test_classplay import SoundGame, StruckBot, me

from unclefarmer.engine import classplay, combat, combos, hazards, hunter
from unclefarmer.engine.combat import SkillBook

HUNTER_KEYS = ["Arcane Shot", "Aimed Shot", "Multi Shot", "Rapid Arrows", "Marked Shot", "Burst Shot",
               "Vine Trap", "Tar Trap", "Concussive Shot", "Throw Hunting Net"]
VINE, TAR, BULLS_EYE, TURTLE = 12277, 12275, 12268, 12279


def book(clock: Clock, skills: list[str] | None = None, profile: dict[str, Any] | None = None,
         striking: int = 0) -> tuple[SoundGame, StruckBot, SkillBook]:
    g = SoundGame(clock, skills or HUNTER_KEYS)
    b = StruckBot(g, profile, striking)
    sb = SkillBook(as_parts(b))
    return g, b, sb


def mob(i: int, dist: float, dy: float = 0.0, hp: int = 50000) -> dict[str, Any]:
    return {"id": -5 - i, "x": 50 + dist, "y": 50 + dy, "hp": hp, "maxhp": hp, "name": "Wolf", "kind": "monster",
            "side": 1}


def name_of(x: dict[str, Any] | None) -> str:
    assert x is not None
    return str(x["name"])


def view(sb: SkillBook, mobs: list[dict[str, Any]], hp: int = 100000, big: bool = False) -> combat._PickView:
    snap = {"self": me(hp), "entities": [me(hp)] + mobs}
    now = combat.clock_for(sb.b).time()                  # (a look of this very moment)
    sb.last_look, sb.last_target, sb.last_look_at = snap, mobs[0], now
    sb.target_id = mobs[0]["id"]                         # (the game aims at it: as pick notes it)
    up = sb.page()
    v = combat._PickView(sb, snap, mobs[0], sb._usable(up, False, now)[0], up, now)
    v.big = big
    return v


# ---------------------------------------------------------------- the table
def test_the_hunter_names_every_skill_it_has() -> None:
    know = combat.knowledge()
    assert set(classplay.of("Hunter").uses) == {s["name"] for s in know["Hunter"]}


def test_the_hunter_rules_the_player_agreed_to() -> None:
    h = classplay.of("Hunter")
    assert h.use("Multi Shot") == h.use("Rapid Arrows") == classplay.PACK_ONLY
    for name in ("Concussive Shot", "Throw Hunting Net", "Tar Trap"):
        assert h.use(name) == classplay.NEVER_FARM, name
    assert h.use("Vine Trap") == classplay.struck_near(80)
    assert h.sounds == {"Vine Trap": VINE, "Tar Trap": TAR, "Bull's Eye": BULLS_EYE, "Turtle Guardian": TURTLE}
    assert h.mark_shots == ("Marked Shot", "Burst Shot") and h.resource == "marks"
    assert all(classplay.of(c).mark_shots == () for c in classplay.PLAYS if c != "Hunter")


def test_the_hunter_combos_moved_into_its_profile() -> None:
    assert not any(r["talent"] in ("Call of the Wilderness", "Steady Hands") for r in combos.RULES)
    on = {"Arcane Shot", "Rapid Arrows", "Aimed Shot", "Burst Shot"}
    kinds = {r["kind"] for r in combos.rules_for({"Call of the Wilderness", "Steady Hands"}, on, "Hunter")}
    assert kinds == {"reset", "before"}
    assert combos.rules_for({"Steady Hands"}, on, "Elf") == []        # another class: not its rules


def test_the_net_has_its_15_yards_now() -> None:
    assert skill_info()["Throw Hunting Net"]["range"] == 15.0


def test_never_farm_and_the_trap_rule_reach_the_book(clock: Clock) -> None:
    _g, _b, sb = book(clock)
    for name in ("Concussive Shot", "Throw Hunting Net", "Tar Trap"):
        assert (sb.skill(name) or {})["use"] == "never", name
    vine = sb.skill("Vine Trap") or {}
    assert vine["use"] == "auto" and vine["rule"] == classplay.struck_near(80)


# ---------------------------------------------------------------- P1: area attacks kept for packs
def test_rapid_arrows_and_multi_shot_wait_for_two_monsters(clock: Clock) -> None:
    _g, _b, sb = book(clock)
    one = view(sb, [mob(0, 10)])
    assert name_of(sb._damage_choice(one, 3)) == "Aimed Shot"         # alone: no area attack, even Rapid Arrows
    two = view(sb, [mob(0, 10), mob(1, 10, dy=1)])
    got = name_of(sb._damage_choice(two, 3))
    assert got in ("Multi Shot", "Rapid Arrows") and two.counted[got] == 2


def test_a_long_fight_or_a_boss_alone_still_gets_them(clock: Clock) -> None:
    _g, _b, sb = book(clock)
    got = name_of(sb._damage_choice(view(sb, [mob(0, 10)], big=True), 3))
    assert got == "Rapid Arrows"                              # the hardest hit, kept for long fights


def test_the_players_whenever_ready_wins_over_the_pack_rule(clock: Clock) -> None:
    _g, _b, sb = book(clock, profile={"skill_use": {"Rapid Arrows": "ready"}})
    rapid = sb.skill("Rapid Arrows") or {}
    assert rapid["use"] == "ready" and "rule" not in rapid


def test_the_fallback_takes_a_pack_attack_last_but_still_takes_it(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Arcane Shot", "Rapid Arrows"])
    sb._last_big = False
    assert sb.fallback(clock.now) == ("y", "Arcane Shot")            # Rapid Arrows hits harder, but kept for packs
    sb.used["Arcane Shot"] = clock.now                               # (no cooldown: always ready, so make it refused)
    sb.slots[0] = [s for s in sb.slots[0] if s["name"] == "Rapid Arrows"]
    assert sb.fallback(clock.now) == ("u", "Rapid Arrows")           # nothing else: it still goes


def test_the_count_behind_an_area_pick_goes_to_its_cast_record(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    _g, _b, sb = book(clock)
    written: list[dict[str, Any]] = []
    monkeypatch.setattr(combat.applog, "field", written.append)
    sb.born = 0.0
    sb.predicted["Multi Shot"] = (2, clock.now)
    sb._record_cast("Multi Shot", clock.now + 0.4, [[-5, 3, 100]], False)
    sb._record_cast("Multi Shot", clock.now + 0.4, [[-5, 3, 100]], False)
    assert written[0]["predicted"] == 2 and "predicted" not in written[1]   # one count, one cast
    sb.predicted["Multi Shot"] = (2, clock.now)
    sb._record_cast("Multi Shot", clock.now + combat.PREDICTED_FOR + 1, [[-5, 3, 100]], False)
    assert "predicted" not in written[2]                                    # an old count: another press's


# ---------------------------------------------------------------- P2: the marked targets
def test_a_mark_read_before_the_last_death_is_not_sure(clock: Clock) -> None:
    _g, _b, sb = book(clock)
    sb.pts, sb.pts_at, sb.pts_delta = 2, clock.now - 1, 0
    assert hunt_of(sb).sure_marks(clock.now) == 2
    sb.forget_target(-5)                                             # our target died after that reading
    assert hunt_of(sb).sure_marks(clock.now) == 0
    assert not sb.affordable(sb.skill("Burst Shot") or {}, clock.now)
    sb.pts_at = clock.now + 0.5                                       # a new reading after the death
    assert hunt_of(sb).sure_marks(clock.now + 1) == 2


def test_a_monster_we_hit_dying_counts_as_a_death_another_ones_doesnt(clock: Clock) -> None:
    _g, _b, sb = book(clock)
    sb.pts, sb.pts_at, sb.pts_delta = 1, clock.now - 1, 0
    sb._note_downed([[-8, 0]], clock.now)                            # another player's kill in sight
    assert hunt_of(sb).sure_marks(clock.now) == 1                              # no mark of ours went with it
    hunt_of(sb).hit_by_us[-9] = clock.now - 2                                  # an area shot of ours hit this one
    sb._note_downed([[-9, 0]], clock.now)
    assert hunt_of(sb).sure_marks(clock.now) == 0


def test_no_reading_or_no_mark_is_no_shot(clock: Clock) -> None:
    _g, _b, sb = book(clock)
    assert hunt_of(sb).sure_marks(clock.now) == 0
    sb.pts, sb.pts_at = 0, clock.now
    assert hunt_of(sb).sure_marks(clock.now) == 0


def test_marks_are_weighed_like_an_area_attack(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Arcane Shot", "Aimed Shot", "Marked Shot"])
    sb.pts, sb.pts_at, sb.pts_delta = 2, clock.now, 0                  # (a sure reading: the shot is affordable)
    v = view(sb, [mob(0, 10)])
    assert name_of(sb._damage_choice(v, 3, marks=1)) == "Aimed Shot"  # 3,900 on one mark against 4,800
    assert name_of(sb._damage_choice(v, 3, marks=2)) == "Marked Shot"  # 7,800 on two
    assert name_of(sb._damage_choice(v, 3, marks=0)) == "Aimed Shot"   # no sure mark: never


def test_a_target_past_our_reach_takes_the_longer_shot_on_a_sure_mark(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Arcane Shot", "Marked Shot"])
    sb.pts, sb.pts_at, sb.pts_delta = 1, clock.now, 0
    assert hunt_of(sb).base_range() == 20.0
    far = view(sb, [mob(0, 25)])
    assert (sb._attack_choice(far, 1) or {}).get("name") == "Marked Shot"
    assert (sb._attack_choice(far, 0) or {}).get("name") != "Marked Shot"


def test_a_drifting_target_is_kept_only_on_a_sure_mark(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Arcane Shot", "Marked Shot"])
    sb.pts, sb.pts_at, sb.pts_delta = 1, clock.now, 0
    assert sb.extended_mark_shot(25.0, clock.now + 0.1)
    sb.forget_target(-5)
    assert not sb.extended_mark_shot(25.0, clock.now + 0.2)


def test_marks_mean_nothing_to_another_class(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Fireball", "Fire Impact"])
    sb.pts, sb.pts_at = 3, clock.now
    assert sb.hunt is None and not sb.extended_mark_shot(25.0, clock.now)


# ---------------------------------------------------------------- P3: the trap at our feet
def trap_book(clock: Clock, dist: float, hp: int = 70000) -> SkillBook:
    _g, _b, sb = book(clock, striking=1)
    view(sb, [mob(0, dist)], hp=hp)
    return sb


def test_vine_trap_goes_down_when_a_striker_stands_in_it_and_we_are_hurt(clock: Clock) -> None:
    sb = trap_book(clock, 2.0)
    assert sb.class_press(me(70000), clock.now, (False, 1)) == ("i", "Vine Trap")


@pytest.mark.parametrize(("dist", "hp"), [(10.0, 70000), (3.4, 95000)])
def test_no_vine_trap_for_a_striker_out_of_it_or_while_unhurt(clock: Clock, dist: float, hp: int) -> None:
    sb = trap_book(clock, dist, hp)
    assert sb.class_press(me(hp), clock.now, (False, 1)) is None


def test_no_vine_trap_without_a_striker(clock: Clock) -> None:
    _g, _b, sb = book(clock)
    view(sb, [mob(0, 1.0)], hp=50000)
    assert sb.class_press(me(50000), clock.now, (False, 1)) is None


def test_vine_trap_is_heard_and_not_pressed_again_on_its_cooldown(clock: Clock) -> None:
    g, _b, sb = book(clock, striking=1)
    view(sb, [mob(0, 2.0)], hp=70000)
    assert sb.class_press(me(70000), clock.now, (False, 1)) == ("i", "Vine Trap")
    g.sound(clock.now + 0.17, VINE)
    clock.advance(0.3)
    sb.read_sounds()
    assert sb.used.get("Vine Trap") == pytest.approx(clock.now - 0.13)
    clock.advance(10)
    view(sb, [mob(0, 2.0)], hp=70000)                                 # a fresh look: only the cooldown stops it
    assert hunt_of(sb).strikers_within(3.5)
    assert sb.class_press(me(70000), clock.now, (False, 1)) is None   # 60 s cooldown


def test_the_fallback_never_presses_a_trap_the_profile_presses_itself(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Vine Trap"])
    sb._last_big = False
    assert sb.fallback(clock.now) is None


# ---------------------------------------------------------------- G3: the player's "emergency" control skill
def test_a_tar_trap_kept_for_emergencies_goes_down_in_one(clock: Clock) -> None:
    _g, _b, sb = book(clock, profile={"skill_use": {"Tar Trap": "emergency"}, "emergency_below": 50}, striking=1)
    view(sb, [mob(0, 2.0)], hp=30000)
    assert sb.emergency(me(30000), clock.now) == (",", "Tar Trap")


def test_no_emergency_trap_without_a_striker_near_or_above_the_mark(clock: Clock) -> None:
    _g, _b, sb = book(clock, profile={"skill_use": {"Tar Trap": "emergency"}, "emergency_below": 50}, striking=1)
    view(sb, [mob(0, 12.0)], hp=30000)
    assert sb.emergency(me(30000), clock.now) is None                 # it strikes from 12 tiles: not in the trap
    view(sb, [mob(0, 2.0)], hp=90000)
    assert sb.emergency(me(90000), clock.now) is None                 # not an emergency


def test_a_control_left_to_the_bot_is_never_an_emergency_press(clock: Clock) -> None:
    _g, _b, sb = book(clock, profile={"emergency_below": 50}, striking=1)   # Tar Trap: never (the profile)
    view(sb, [mob(0, 2.0)], hp=30000)
    assert sb.emergency(me(30000), clock.now) is None


@pytest.mark.parametrize(("dist", "pressed"), [(15.0, True), (25.0, False)])
def test_an_aimed_control_kept_for_emergencies_needs_its_range(clock: Clock, dist: float, pressed: bool) -> None:
    _g, _b, sb = book(clock, profile={"skill_use": {"Concussive Shot": "emergency"}, "emergency_below": 50},
                      striking=1)
    view(sb, [mob(0, dist)], hp=30000)
    got = sb.emergency(me(30000), clock.now)
    assert (got == (".", "Concussive Shot")) is pressed


def test_no_emergency_control_while_the_global_cooldown_runs(clock: Clock) -> None:
    _g, _b, sb = book(clock, profile={"skill_use": {"Tar Trap": "emergency"}, "emergency_below": 50}, striking=1)
    view(sb, [mob(0, 2.0)], hp=30000)
    sb.confirm, sb.press_confirmed, sb.last_cast = True, True, clock.now
    assert sb.gcd_wait(clock.now)
    assert sb.emergency(me(30000), clock.now) is None


def test_an_emergency_control_is_not_pressed_again_at_once(clock: Clock) -> None:
    _g, _b, sb = book(clock, profile={"skill_use": {"Tar Trap": "emergency"}, "emergency_below": 50}, striking=1)
    view(sb, [mob(0, 2.0)], hp=30000)
    assert sb.emergency(me(30000), clock.now) == (",", "Tar Trap")
    assert sb.emergency(me(30000), clock.now + 0.5) is None


def test_emergency_needs_a_look_first(clock: Clock) -> None:
    _g, _b, sb = book(clock, profile={"skill_use": {"Tar Trap": "emergency"}}, striking=1)
    assert sb.emergency_control(clock.now) is None                   # no pick yet: no look to go by


def test_an_old_look_puts_no_trap_down_between_fights(clock: Clock) -> None:
    """emergency() runs between fights too (support): the last fight's look, a second old or more, says
    nothing about who stands by us now."""
    _g, _b, sb = book(clock, profile={"skill_use": {"Tar Trap": "emergency"}, "emergency_below": 50}, striking=1)
    view(sb, [mob(0, 2.0)], hp=30000)
    clock.advance(combat.LOOK_FRESH + 0.5)
    assert sb.emergency(me(30000), clock.now) is None
    assert hunt_of(sb).strikers_within(5.0) == []
    _g, _b, sb = book(clock, striking=1)
    view(sb, [mob(0, 2.0)], hp=70000)
    sb.last_look_at = clock.now - combat.LOOK_FRESH - 0.5
    assert sb.class_press(me(70000), clock.now, (False, 1)) is None


def test_a_trap_whose_sound_never_came_is_tried_again_after_buff_retry(clock: Clock) -> None:
    _g, _b, sb = book(clock, striking=1)
    view(sb, [mob(0, 2.0)], hp=70000)
    t0 = clock.now
    assert sb.class_press(me(70000), clock.now, (False, 1)) == ("i", "Vine Trap")
    clock.advance(combat.BUFF_RETRY - 1)                             # no sound: not cast
    view(sb, [mob(0, 2.0)], hp=70000)
    assert sb.class_press(me(70000), clock.now, (False, 1)) is None
    clock.advance(2)
    view(sb, [mob(0, 2.0)], hp=70000)
    assert clock.now - t0 > combat.BUFF_RETRY
    assert sb.class_press(me(70000), clock.now, (False, 1)) == ("i", "Vine Trap")


def test_past_the_mark_shots_reach_no_long_shot(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Arcane Shot", "Marked Shot"])
    sb.pts, sb.pts_at, sb.pts_delta = 1, clock.now, 0
    assert (sb._attack_choice(view(sb, [mob(0, 31)]), 1) or {}).get("name") != "Marked Shot"   # it reaches 30


def test_three_sure_marks_beat_every_single_attack(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Arcane Shot", "Aimed Shot", "Marked Shot"])
    sb.pts, sb.pts_at, sb.pts_delta = 3, clock.now, 0
    v = view(sb, [mob(0, 10)])
    assert name_of(sb._damage_choice(v, 3, marks=3)) == "Marked Shot" and v.counted["Marked Shot"] == 3


def test_whenever_ready_rapid_arrows_goes_on_a_single_monster(clock: Clock) -> None:
    _g, _b, sb = book(clock, profile={"skill_use": {"Rapid Arrows": "ready"}})
    assert name_of(sb._damage_choice(view(sb, [mob(0, 10)]), 3)) == "Rapid Arrows"   # the player's choice


def test_the_pick_keeps_pack_attacks_for_packs_and_long_fights(clock: Clock) -> None:
    _g, _b, sb = book(clock)
    one = view(sb, [mob(0, 10)])
    sb._keep_for_packs(one)
    assert not {"Multi Shot", "Rapid Arrows"} & {s["name"] for s in one.skills}
    two = view(sb, [mob(0, 10), mob(1, 10, dy=1)])
    sb._keep_for_packs(two)
    assert {"Multi Shot", "Rapid Arrows"} <= {s["name"] for s in two.skills}
    big = view(sb, [mob(0, 10)], big=True)
    sb._keep_for_packs(big)
    assert {"Multi Shot", "Rapid Arrows"} <= {s["name"] for s in big.skills}


def test_vine_trap_goes_down_with_no_buff_on_the_keys(clock: Clock) -> None:
    """support() only went on to the class's own presses when a buff or dispel was on the keys: a
    Hunter with neither never put its trap down."""
    _g, _b, sb = book(clock, ["Arcane Shot", "Aimed Shot", "Vine Trap"], striking=1)
    view(sb, [mob(0, 2.0)], hp=70000)
    assert sb.support(me(70000), clock.now, fight=(False, 1)) == ("h", "Vine Trap")
    assert sb.support(me(70000), clock.now) is None                   # between fights: nothing


def test_our_casts_note_whom_they_hit(clock: Clock) -> None:
    _g, _b, sb = book(clock)
    sb.confirm = True
    sb._fold_cast({"t": int(clock.now * 1000), "caster": 1, "skill": "Multi Shot",
                   "hits": [[-5, 3, 100], [-6, 2, 0], [-7, 3, 100]]}, 1)
    assert set(hunt_of(sb).hit_by_us) == {-5, -7}                               # the dodge (2) marked nothing


def test_no_emergency_control_at_a_dead_or_another_target(clock: Clock) -> None:
    def ready() -> SkillBook:
        _g, _b, sb = book(clock, profile={"skill_use": {"Concussive Shot": "emergency"}, "emergency_below": 50},
                          striking=1)
        view(sb, [mob(0, 15.0)], hp=30000)
        return sb
    sb = ready()
    sb.forget_target(-5)                                               # it died
    assert sb.emergency(me(30000), clock.now) is None
    sb = ready()
    sb.target_id = -99                                                 # the game aims at another one now
    assert sb.emergency(me(30000), clock.now) is None
    sb = ready()
    sb._note_downed([[-5, 0]], clock.now)                              # reported dead this moment
    assert sb.emergency(me(30000), clock.now) is None
    sb = ready()
    sb.forget_the_map()
    assert sb.emergency(me(30000), clock.now) is None


def test_a_monster_near_us_under_60_percent_is_jumped_away_from(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    """With no swing seen, so not the kite: the jump of a bad moment."""
    def reach() -> float:
        return 20.0
    for hp, expected in ((50000, "Escape"), (70000, "Arcane Shot")):
        _g, b, sb = book(clock, ["Arcane Shot", "Escape"], profile={"emergency_below": 30})
        monkeypatch.setattr(b, "reach", reach, raising=False)
        mobs = [mob(0, 2.0)]
        got = sb.pick({"self": me(hp), "entities": [me(hp)] + mobs}, mobs[0])
        assert isinstance(got, tuple) and got[1] == expected, (hp, got)


def test_no_jump_when_it_would_land_in_a_danger_zone(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    _g, _b, sb = book(clock, ["Arcane Shot", "Escape"], profile={"skill_use": {"Escape": "ready"}})

    def lands(*_a: object) -> bool:
        return False
    for zone in (False, True):
        def jumps(*_a: object) -> bool:
            return zone
        monkeypatch.setattr(hazards, "lands_by_zone", lands)
        monkeypatch.setattr(hunter, "jumps_into_zone", jumps)
        skills, wanted = sb._usable(sb.page(), False, clock.now)
        skills, wanted = sb._away_from_zones(me(), mob(0, 5), skills, wanted)
        for got in (skills, wanted):
            assert ("Escape" in [x["name"] for x in got]) is not zone


def test_the_marks_memory_stays_on_a_reread_and_the_hits_go_with_the_map(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Arcane Shot", "Marked Shot"])
    sb.pts, sb.pts_at, sb.pts_delta = 1, clock.now - 1, 0
    sb._fold_cast({"t": int((clock.now - 2) * 1000), "caster": 1, "skill": "Arcane Shot", "hits": [[-9, 3, 100]]}, 1)
    sb.pts_delta = 0
    sb.forget_target(-5)                                               # our target died after that reading
    sb.reread()
    assert hunt_of(sb).sure_marks(clock.now) == 0                               # still known
    sb.pts_at = clock.now + 0.5
    sb.forget_the_map()                                                # the ids mean other monsters now
    clock.advance(1)
    sb._note_downed([[-9, 0]], clock.now)
    assert hunt_of(sb).sure_marks(clock.now) == 1                               # no monster of ours went


def test_an_emergency_trap_whose_sound_cant_be_heard_is_never_pressed(clock: Clock) -> None:
    _g, _b, sb = book(clock, profile={"skill_use": {"Tar Trap": "emergency"}, "emergency_below": 50}, striking=1)
    view(sb, [mob(0, 2.0)], hp=30000)
    sb.hearing = False                                                 # an agent with no sound hook
    assert sb.emergency(me(30000), clock.now) is None                  # never confirmed: it would come every 20 s
