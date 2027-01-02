# pyright: reportPrivateUsage=false
"""The Elf's class profile (classplay) and its free channel: what Blazing Combo frees is chosen,
pressed and kept the same way whatever the rest of the skill book does."""
from __future__ import annotations

from typing import Any

import pytest
from conftest import ME, Clock, Game, as_kind, as_parts, elf_fire
from conftest import Bot as PickerBot
from test_fighting import Bot, FakeTracker, monster, profile

from unclefarmer.engine import classplay, combat, elf_combos
from unclefarmer.engine.botparts import fighting
from unclefarmer.engine.kills import KillTracker


def elf(clock: Clock, skills: list[str], **prof: Any) -> tuple[combat.SkillBook, Game, dict[str, Any], dict[str, Any]]:
    """An Elf's book with Blazing Combo, and one Wolf four tiles off."""
    game = Game(clock, skills, ["Blazing Combo"])
    sb = combat.SkillBook(as_parts(PickerBot(game, prof)))
    mob = {"id": -5, "x": 54, "y": 50, "hp": 50000, "maxhp": 50000, "name": "Wolf", "kind": "monster", "side": 1}
    me = {"id": ME, "x": 50, "y": 50, "hp": 100000, "maxhp": 100000}
    return sb, game, {"self": me, "entities": [me, mob]}, mob


def name_of(picked: combat.Press | str | None) -> str | None:
    return picked[1] if isinstance(picked, tuple) else picked


def test_the_free_channel_is_the_elf_s_alone() -> None:
    assert classplay.of("Elf").fire is elf_combos.ElfFire
    assert all(classplay.of(name).fire is None for name in classplay.PLAYS if name != "Elf")
    assert classplay.UNKNOWN.fire is None


@pytest.mark.parametrize("use", ["auto", "ready"])
def test_the_channel_not_called_for_stays_out_of_a_freed_pick(clock: Clock, use: str) -> None:
    # one monster calls for Pyroblast, which is on no key: Blazing Storm, free too, hits harder, and is
    # still not picked, not even when set to Whenever it's ready - an ordinary attack goes instead
    sb, _game, snap, mob = elf(clock, ["Fireball", "Fire Impact", "Blazing Storm"],
                               skill_use={"Blazing Storm": use})
    elf_fire(sb).available_to_channel_without_penalty = True
    assert name_of(sb.pick(snap, mob)) == "Fire Impact"


def test_the_fallback_presses_no_channel_but_the_one_called_for(clock: Clock) -> None:
    sb, _game, _snap, _mob = elf(clock, ["Fireball", "Pyroblast", "Blazing Storm"])
    elf_fire(sb).available_to_channel_without_penalty = True
    assert sb.fallback(clock.now) is None        # (Blazing Storm, the hardest hitter, on one monster)


@pytest.mark.parametrize("still_valid", [False, True])
def test_ignition_on_the_other_page_checks_the_target_again(clock: Clock, monkeypatch: pytest.MonkeyPatch,
                                                           still_valid: bool) -> None:
    sb, _game, _snap, _mob = elf(clock, ["Fireball", "Pyroblast", "Ignition"])
    assert sb.combos is not None
    elf_fire(sb).available_to_channel_without_penalty = True
    sb.combos.built = 5
    def turns(page: int) -> bool:
        return True

    monkeypatch.setattr(sb, "bring", turns)
    storm, ignition = sb.skill("Pyroblast"), sb.skill("Ignition")
    assert storm and ignition
    answers = iter([True, still_valid])         # the turn takes a moment: the monster may be gone
    picked = sb._press_pick(dict(storm, page=0), [], 0, clock.now, lambda s: True,
                            release=dict(ignition, page=1), target_check=lambda s: next(answers))
    assert name_of(picked) == ("Ignition" if still_valid else None)


@pytest.mark.parametrize(("pending", "expected"), [(True, "Fire Impact"), (False, "Fire Surge")])
def test_the_fire_impact_follow_up_goes_before_a_skill_set_to_ready(clock: Clock, pending: bool,
                                                                   expected: str) -> None:
    sb, _game, snap, mob = elf(clock, ["Fireball", "Fire Impact", "Fire Surge", "Pyroblast"],
                               skill_use={"Fire Surge": "ready"})
    elf_fire(sb).pending_channelling = pending          # one critical hit landed: Fire Impact for the second
    assert name_of(sb.pick(snap, mob)) == expected


def test_a_critical_hit_that_frees_a_channel_starts_its_tries_again(clock: Clock) -> None:
    sb, game, _snap, _mob = elf(clock, ["Fireball", "Fire Impact", "Pyroblast"])

    def crit(name: str) -> None:
        clock.advance(1.5)
        game.casts.append({"t": int(clock.now * 1000), "caster": ME, "skill": name, "hits": [[-5, 5, 100]]})
        sb.read_casts(ME)

    crit("Fireball")
    elf_fire(sb).channel_retries, elf_fire(sb).channel_due = 2, clock.now + 100
    crit("Fire Impact")
    assert elf_fire(sb).available_to_channel_without_penalty
    assert elf_fire(sb).channel_retries == 0 and not elf_fire(sb).channel_due


def test_combos_unticked_forget_a_freed_channel(clock: Clock) -> None:
    sb, _game, _snap, _mob = elf(clock, ["Fireball", "Pyroblast"])
    elf_fire(sb).available_to_channel_without_penalty = True
    elf_fire(sb).pending_channelling = True
    elf_fire(sb).channel_due = clock.now + 100
    sb.b.p["use_combos"] = False
    sb._take_combos({"Blazing Combo"}, True)
    assert elf_fire(sb).chain is None and not elf_fire(sb).available_to_channel_without_penalty and not elf_fire(sb).pending_channelling
    assert not elf_fire(sb).channel_due
    clock.advance(200)
    sb.read_casts(ME)
    assert not elf_fire(sb).available_to_channel_without_penalty


def others_hitting(clock: Clock) -> tuple[Bot, Any, combat.SkillBook, combat.Skill]:
    """A fight with a freed Pyroblast at a monster others are hitting: dead within FIRST_HIT + 2 s, so
    an instant cast lands before that and a 4.5 s one wouldn't."""
    game = Game(clock, ["Fireball", "Pyroblast"], ["Blazing Combo"])
    book = combat.SkillBook(as_parts(PickerBot(game)))
    pyroblast = book.skill("Pyroblast")
    assert pyroblast and pyroblast["cast"] > 2.0
    mob = monster(-5, x=103.0, hp=900)
    b = Bot(prof=profile())
    b.skillbook = book
    b.clear_shot = lambda *a, **k: True  # type: ignore[method-assign]
    b.entities = [mob]
    f = fighting._Fight(b, mob)
    b.fight_position(f, b.snap())
    tracker = FakeTracker()
    tracker.struck[mob["id"]] = [(int(clock.now * 1000), mob["hp"])]
    tracker.struck_rate = lambda mid: mob["hp"] / (b.FIRST_HIT + 2.0)  # type: ignore[attr-defined]
    b.kill_tracker = as_kind(KillTracker, tracker)
    elf_fire(book).available_to_channel_without_penalty = True
    return b, f, book, pyroblast


@pytest.mark.parametrize("freed", [True, False])
def test_a_freed_channel_is_instant_for_a_monster_others_are_killing(clock: Clock, freed: bool) -> None:
    b, f, book, pyroblast = others_hitting(clock)
    elf_fire(book).available_to_channel_without_penalty = freed
    assert b._fight_foreign_finish(f, pyroblast, clock.now) is (not freed)


def test_the_walk_judges_a_freed_channel_as_instant_between_its_presses(clock: Clock) -> None:
    b, f, book, pyroblast = others_hitting(clock)
    book.pressed(pyroblast, clock.now)          # (the press takes the permission from the book)
    walk = fighting._OnTheWay(b, f)
    walk.trying = (pyroblast["key"], "Pyroblast", clock.now)
    walk.press_again(book, pyroblast["key"], "Pyroblast", clock.now, clock.now)
    assert b.keys_pressed == [pyroblast["key"]] and not walk.over


@pytest.mark.parametrize("name", ["Pyroblast", "Fireball"])
def test_the_walk_presses_a_freed_channel_for_less_than_a_global_cooldown(clock: Clock, name: str) -> None:
    b, f, book, _pyroblast = others_hitting(clock)
    b.kill_tracker = as_kind(KillTracker, FakeTracker())        # (nobody else hits it here)
    skill = book.skill(name)
    assert skill
    book.pressed(skill, clock.now)
    short = elf_fire(book).free_burst_time()
    assert short < combat.BURST_MAX
    walk = fighting._OnTheWay(b, f)
    since = clock.now
    walk.trying = (skill["key"], name, since)
    clock.advance(short)
    walk.press_again(book, skill["key"], name, since, clock.now)
    if name == "Pyroblast":                     # given up, and ours again once no report can come
        assert walk.trying is None and b.keys_pressed == [] and name in book.refused and f.refused_run == 1
        assert elf_fire(book).channel_retries == 1 and elf_fire(book).channel_due
    else:                                       # any other press goes on until BURST_MAX
        assert walk.trying and b.keys_pressed == [skill["key"]] and name not in book.refused
        clock.advance(combat.BURST_MAX - short)
        walk.press_again(book, skill["key"], name, since, clock.now)
        assert walk.trying is None and name in book.refused
        assert elf_fire(book).channel_retries == 0 and not elf_fire(book).channel_due


def test_a_walk_that_stops_trying_gives_back_only_a_freed_channel(clock: Clock) -> None:
    b, f, book, pyroblast = others_hitting(clock)
    walk = fighting._OnTheWay(b, f)
    fireball = book.skill("Fireball")
    assert fireball
    walk.trying = (fireball["key"], "Fireball", clock.now)
    assert not walk.give_back_channel() and walk.trying and walk.shots == 0
    book.pressed(pyroblast, clock.now)
    walk.trying = (pyroblast["key"], "Pyroblast", clock.now)
    assert not walk.give_back_channel() and walk.trying is None and walk.shots == 0
    assert not elf_fire(book).available_to_channel_without_penalty      # (a late report may still come)
    clock.advance(combat.PENDING_CAST_WINDOW)
    book.read_casts(ME)
    assert elf_fire(book).available_to_channel_without_penalty


def report(clock: Clock, skill: str, struck: list[int]) -> dict[str, Any]:
    return {"t": int(clock.now * 1000), "caster": ME, "skill": skill, "hits": [[m, 3, 900] for m in struck],
            "targets": [[m, 40000] for m in struck]}


def test_the_dispel_s_report_is_ours_in_the_game_s_own_spelling(clock: Clock) -> None:
    # the skill list says "Purification", the cast report the game sends says "Purifiscation"
    sb, _game, _snap, _mob = elf(clock, ["Fireball", "Purification"])
    clock.advance(30.0)
    sb.pressed(sb.skill("Purification") or {}, clock.now)
    assert "Purification" in sb.pending
    clock.advance(0.3)
    sb._fold_cast(report(clock, "Purifiscation", []), ME)
    assert "Purification" not in sb.pending and sb.press_confirmed


# ---------------------------------------------------------------- without Blazing Combo, on request
PLAIN = {"elf_plain_channels": True}
CHANNELS = ["Fireball", "Pyroblast", "Blazing Storm", "Magic Shield"]


def plain_elf(clock: Clock, talents: tuple[str, ...] = (), pack: int = 1,
              **prof: Any) -> tuple[combat.SkillBook, dict[str, Any], dict[str, Any]]:
    """An Elf without Blazing Combo (unless given), her box ticked, with `pack` Wolves in front."""
    game = Game(clock, CHANNELS, list(talents))
    sb = combat.SkillBook(as_parts(PickerBot(game, {**PLAIN, **prof})))
    me = {"id": ME, "x": 50, "y": 50, "hp": 100000, "maxhp": 100000}
    mobs = [{"id": -5 - i, "x": 54, "y": 50 + i, "hp": 500000, "maxhp": 500000, "name": "Wolf", "kind": "monster",
             "side": 1} for i in range(pack)]
    clock.advance(30.0)
    return sb, {"self": me, "entities": [me, *mobs]}, mobs[0]


def struck_by(clock: Clock, sb: combat.SkillBook) -> None:
    sb._note_swing({"t": int(clock.now * 1000), "caster": -9, "hits": [[ME, 3, 500]]}, ME)


@pytest.mark.parametrize("pack, expected", [(1, "Pyroblast"), (2, "Blazing Storm"), (4, "Blazing Storm")])
def test_ticked_without_blazing_combo_the_channel_the_pack_calls_for_is_cast(clock: Clock, pack: int,
                                                                             expected: str) -> None:
    sb, snap, mob = plain_elf(clock, pack=pack)
    assert name_of(sb.pick(snap, mob)) == expected


@pytest.mark.parametrize("talents, prof", [((), {"elf_plain_channels": False}), (("Blazing Combo",), {})])
def test_unticked_or_with_blazing_combo_the_channels_stay_for_the_combo(clock: Clock, talents: tuple[str, ...],
                                                                        prof: dict[str, Any]) -> None:
    sb, snap, mob = plain_elf(clock, talents, pack=2, **prof)
    assert name_of(sb.pick(snap, mob)) == "Fireball"
    storm = sb.skill("Blazing Storm")
    assert storm is not None and sb.fire is not None and sb.fire.restricted(storm)
    assert sb.fire.channel("Blazing Storm")            # the combo's free channel, as before


def test_talents_not_read_channel_nothing(clock: Clock) -> None:
    sb, snap, mob = plain_elf(clock)
    sb.talents_known = False
    assert name_of(sb.pick(snap, mob)) == "Fireball"


def test_a_plain_channel_waits_for_the_swings_unless_magic_shield_holds_them(clock: Clock) -> None:
    sb, snap, mob = plain_elf(clock)
    struck_by(clock, sb)
    assert name_of(sb.pick(snap, mob)) == "Fireball"   # 4.5 s: the next swing would break it
    sb.used["Magic Shield"] = clock.now
    clock.advance(1.6)
    struck_by(clock, sb)
    assert name_of(sb.pick(snap, mob)) == "Pyroblast"


def test_no_plain_channel_on_the_move_or_our_mp_can_t_pay(clock: Clock) -> None:
    sb, snap, mob = plain_elf(clock)
    sb.on_the_move = True
    assert name_of(sb.pick(snap, mob)) == "Fireball"
    sb.on_the_move = False
    clock.advance(1.6)
    sb.b.heal_magic = 1000.0, 100000.0
    assert name_of(sb.pick(snap, mob)) == "Fireball"
    clock.advance(1.6)
    sb.b.heal_magic = 90000.0, 100000.0
    assert name_of(sb.pick(snap, mob)) == "Pyroblast"


def test_a_plain_channel_is_an_ordinary_one_to_the_fight(clock: Clock) -> None:
    sb, snap, mob = plain_elf(clock)
    assert name_of(sb.pick(snap, mob, burst=True)) == "Pyroblast"
    assert sb.fire is not None and not sb.fire.channel("Pyroblast")     # not given back as a free one
    assert sb.channel_left(clock.now) > 4.0
    clock.advance(0.5)
    struck_by(clock, sb)                                # a blow: not pressed again (the burst's look)
    assert sb.channel_broken(sb.skill("Pyroblast") or {}, clock.now)


def test_a_plain_channel_asked_for_is_waited_for_even_sent_once(clock: Clock) -> None:
    sb, snap, mob = plain_elf(clock, press_burst=False)
    assert name_of(sb.pick(snap, mob)) == "Pyroblast"
    clock.advance(0.5)
    assert sb.channel_left(clock.now) > 3.5 and sb.gcd_wait(clock.now)


def test_a_ready_channel_is_cast_whatever_the_pack_when_ticked(clock: Clock) -> None:
    sb, snap, mob = plain_elf(clock, pack=3, skill_use={"Pyroblast": "ready"})
    assert name_of(sb.pick(snap, mob)) == "Pyroblast"   # the player's choice, with no silent turn


def test_ready_without_the_talent_is_not_said_left_out_when_ticked(clock: Clock) -> None:
    sb, _snap, _mob = plain_elf(clock, skill_use={"Pyroblast": "ready"})
    assert sb.fire is not None
    said: list[str] = []

    def say(line: str, speak: bool = False) -> None:
        said.append(line)

    sb.fire.tell_left_out(say)
    assert not said
    sb.b.p["elf_plain_channels"] = False
    sb.fire.tell_left_out(say)
    assert said                                        # unticked: said, as before


def test_a_channel_s_quick_report_still_times_the_trip_to_the_game(clock: Clock) -> None:
    # only the Mage leaves a channel's report out of the press-to-report time
    sb, _game, _snap, _mob = elf(clock, ["Fireball", "Pyroblast"])
    sb.trips = []
    clock.advance(30.0)
    sb.pressed(sb.skill("Pyroblast") or {}, clock.now)
    clock.advance(0.25)
    sb._fold_cast(report(clock, "Pyroblast", [-5]), ME)
    assert sb.trips == [pytest.approx(0.25, abs=0.01)]
