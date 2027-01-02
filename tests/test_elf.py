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
