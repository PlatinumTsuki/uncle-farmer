# pyright: reportPrivateUsage=false
"""Class profiles (engine/classplay.py): the table itself, the class's own presses, the attacks it
keeps for long fights, and the skills the game casts silently, confirmed by their sound."""

from __future__ import annotations

import json
import os
from types import SimpleNamespace
from typing import Any

import pytest

from conftest import as_kind, as_parts, Bot, Clock, elf_fire, fight, Game, ME, skill_info

from unclefarmer import paths
from unclefarmer.engine import assassin, classplay, combat, combos, elf_combos, hunter, witcher
from unclefarmer.engine.combat import SkillBook
from unclefarmer.stats import CombatStats

import test_fighting

SCORCH, LAVA, SHIELD = 12675, 12674, 12678


class WaitEvent:
    """A stop_event whose wait() moves the clock, never set."""

    def __init__(self, clock: Clock) -> None:
        self.clock = clock

    def wait(self, timeout: float | None = None) -> bool:
        self.clock.advance(timeout or 0.0)
        return False

    def is_set(self) -> bool:
        return False

    def set(self) -> None:
        pass
ELF_KEYS = ["Fireball", "Fire Impact", "Critical Blaze", "Lava Armor", "Magic Shield", "Scorch", "Invisibility"]


class SoundGame(Game):
    """The pretend game with the agent's sound observer: `soundlisten` hooks it (unless hears is
    False: an agent with no sound hook) and `sounds <seq>` gives the sounds the test made it play."""

    def __init__(self, clock: Clock, skills: list[str], learned: list[str] | None = None, hears: bool = True) -> None:
        super().__init__(clock, skills, version=86)
        self.played: list[dict[str, Any]] = []
        self.asked: list[str] = []
        self.listening = ""
        self.hears = hears
        self.learned = learned or []     # learned, but on no key

    def sound(self, at: float, sound: int, x: float = 0.0, y: float = 0.0) -> None:
        self.played.append({"seq": len(self.played) + 1, "id": sound, "x": x, "y": y, "t": int(at * 1000),
                            "muted": False})

    def json(self, line: str) -> Any:
        if line.startswith("soundlisten") and self.hears:
            self.listening = line.split(" ", 1)[1]
            return {"hooked": True, "reason": "sound requests connected", "watch": "off", "mute": "off",
                    "observed": 0, "dropped": 0, "live_muted": 0, "unsupported": 0}
        if line.startswith("sounds ") and self.hears:
            self.asked.append(line)
            after = int(line.split()[1])
            heard = [e for e in self.played if e["t"] <= self.clock.now * 1000]
            return {"now": max([after] + [e["seq"] for e in heard]), "lost": False,
                    "events": [e for e in heard if e["seq"] > after]}
        r = super().json(line)
        if line == "mem skills" and self.learned:
            n = len(r["combat"])
            r["combat"] += [{"id": n + 1 + i, "name": name} for i, name in enumerate(self.learned)]
        return r


class StruckBot(Bot):
    """conftest's Bot with monsters striking at us."""

    def __init__(self, game: Game, profile: dict[str, Any] | None = None, striking: int = 0) -> None:
        super().__init__(game, profile)
        self.striking = striking

    def attackers(self) -> set[int]:
        return {-5 - i for i in range(self.striking)}


def book(clock: Clock, skills: list[str], profile: dict[str, Any] | None = None, striking: int = 0,
         hears: bool = True, learned: list[str] | None = None) -> tuple[SoundGame, StruckBot, SkillBook]:
    g = SoundGame(clock, skills, learned=learned, hears=hears)
    b = StruckBot(g, profile, striking)
    sb = SkillBook(as_parts(b))
    g.asked.clear()                  # (the book's own first look, for its cursor)
    return g, b, sb


def me(hp: int = 100000) -> dict[str, Any]:
    return {"id": ME, "x": 50, "y": 50, "hp": hp, "maxhp": 100000}


# ---------------------------------------------------------------- the table
def test_every_class_has_a_profile_and_names_only_its_own_skills() -> None:
    know = combat.knowledge()
    assert set(know) == set(classplay.PLAYS)
    for cls, play in classplay.PLAYS.items():
        own = {s["name"] for s in know[cls]}
        named = set(play.uses) | set(play.sounds) | {w for w, _needs in play.wants_on_keys}
        named |= {n for _w, needs in play.wants_on_keys for n in needs}
        assert named <= own, (cls, named - own)
        assert play.style in ("melee", "ranged"), cls
        assert play.resource is None or play.resource in classplay.RESOURCES, cls
        for use in play.uses.values():
            assert use.kind in classplay.USE_KINDS, (cls, use)
            if use.kind == "struck_hurt":
                assert 0 < use.below <= 100 and use.pack >= 1, (cls, use)
        assert all(isinstance(n, int) and n > 0 for n in play.sounds.values()), cls
        for r in play.combos:
            assert sum(k in r for k in combos.KINDS) == 1, r


def test_the_elf_and_the_priest_name_every_skill_they_have() -> None:
    know = combat.knowledge()
    for cls in ("Elf", "Priest", "Witcher"):
        assert set(classplay.of(cls).uses) == {s["name"] for s in know[cls]}, cls


def test_the_elf_rules_the_player_agreed_to() -> None:
    elf = classplay.of("Elf")
    assert elf.use("Critical Blaze") == classplay.EVERY_FIGHT
    assert elf.use("Lava Armor") == classplay.STRUCK
    assert elf.use("Magic Shield") == classplay.struck_hurt(70, 3)
    assert elf.use("Invisibility") == classplay.NEVER_FARM
    assert elf.sounds == {"Scorch": SCORCH, "Lava Armor": LAVA, "Magic Shield": SHIELD, "Ignition": 12677}
    priest = classplay.of("Priest")
    assert priest.use("Divine Fire") == priest.use("Mind Whip") == classplay.LONG_FIGHT_ONLY
    assert priest.use("Spiral Blast") == classplay.NEVER_FARM


def test_melee_followers_and_unknown_classes_are_as_before() -> None:
    assert combat.MELEE == {"Warrior", "Orc", "Assassin"}
    assert combat.FOLLOWERS == {"Warrior", "Orc"}
    for cls in (None, "", "Sorcerer"):
        play = classplay.of(cls)
        assert play.style == "" and not play.uses and not play.sounds and not play.combos


def test_each_resource_has_a_name_for_the_t_key() -> None:
    for play in classplay.PLAYS.values():
        if play.resource:
            assert play.resource in test_fighting.fighting.FightingMixin.POINTS_NAMES


def test_class_combos_come_from_the_profile_and_only_for_that_class() -> None:
    on = {"Fireball", "Fire Impact", "Pyroblast", "Ignition", "Divine Nova", "Divine Fire"}
    talents = {"Flame Combo", "Blazing Combo"}
    elf = combos.rules_for(talents, on, "Elf")
    assert {r["kind"] for r in elf} == {"release", "reset", "streak"}
    assert all(r in classplay.of("Elf").combos for r in [dict((k, v) for k, v in r.items() if k != "kind") for r in elf])
    priest = combos.rules_for(talents, on, "Priest")
    assert [r["reset"] for r in priest] == [("Divine Nova", "Divine Fire")]
    # no class (a book that couldn't tell): every class's own rules, as before
    assert len(combos.rules_for(talents, on)) == len(elf) + len(priest)


# ---------------------------------------------------------------- the player's choice wins
def test_a_never_farm_skill_left_to_the_bot_is_never_pressed(clock: Clock) -> None:
    _g, _b, sb = book(clock, ELF_KEYS)
    assert (sb.skill("Invisibility") or {})["use"] == "never"
    assert "rule" not in (sb.skill("Invisibility") or {})


def test_the_players_own_choice_beats_the_class_rule(clock: Clock) -> None:
    _g, _b, sb = book(clock, ELF_KEYS, {"skill_use": {"Invisibility": "emergency", "Critical Blaze": "never"}})
    inv, blaze = sb.skill("Invisibility") or {}, sb.skill("Critical Blaze") or {}
    assert inv["use"] == "emergency" and "rule" not in inv
    assert blaze["use"] == "never" and "rule" not in blaze
    assert sb.class_press(me(), clock.now, (False, 1)) is None


# ---------------------------------------------------------------- the class's own presses
def test_critical_blaze_goes_in_every_fight_not_only_hard_ones(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Fireball", "Critical Blaze"])
    assert sb.support(me(), clock.now) is None                      # between fights: not this rule
    assert sb.support(me(), clock.now, fight=(False, 1)) == ("u", "Critical Blaze")


def test_critical_blaze_waits_while_it_is_still_on_us(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Fireball", "Critical Blaze"])
    sb.used["Critical Blaze"] = clock.now - 20                  # 30 s buff, 20 s ago... its cooldown runs too
    assert sb.class_press(me(), clock.now, (False, 1)) is None
    sb.used["Critical Blaze"] = clock.now - 125
    assert sb.class_press(me(), clock.now, (False, 1)) == ("u", "Critical Blaze")
    assert sb.class_press(me(), clock.now + 1, (False, 1)) is None     # BUFF_RETRY: not cast yet, no spam


def test_lava_armor_only_once_a_monster_strikes(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Fireball", "Lava Armor"])
    assert sb.class_press(me(), clock.now, (False, 1)) is None
    _g, _b, sb = book(clock, ["Fireball", "Lava Armor"], striking=1)
    assert sb.support(me(), clock.now, fight=(False, 1)) == ("u", "Lava Armor")   # a guard alone still gets here


@pytest.mark.parametrize("hp, striking, pressed", [
    (90000, 0, False),      # nothing striking
    (90000, 2, False),      # struck, HP fine, a small pack
    (69000, 1, True),       # struck and under 70%
    (89000, 3, True),       # three striking at us, and they hurt
    (90000, 3, False),      # three striking, HP at PACK_HURT: not yet
    (99900, 3, False),      # three striking for nothing (29-33 a hit on 186,000 HP, a night): no shield
    (99900, 5, False),
    (69000, 3, True),       # under 70%: whatever the pack
])
def test_magic_shield_when_struck_and_hurt_or_by_a_pack(clock: Clock, hp: int, striking: int, pressed: bool) -> None:
    _g, _b, sb = book(clock, ["Fireball", "Magic Shield"], striking=striking)
    assert (sb.class_press(me(hp), clock.now, (False, 1)) == ("u", "Magic Shield")) is pressed


@pytest.mark.parametrize("hp, striking, pressed", [(99900, 3, False), (89000, 3, True), (69000, 1, True)])
def test_undying_resolve_follows_the_same_rule(clock: Clock, hp: int, striking: int, pressed: bool) -> None:
    _g, _b, sb = book(clock, ["Shadow Arrow", "Undying Resolve"], striking=striking)
    got = sb.class_press(me(hp), clock.now, (False, 1))
    assert (got is not None and got[1] == "Undying Resolve") is pressed


def test_class_presses_keep_the_buff_switches(clock: Clock) -> None:
    _g, b, sb = book(clock, ["Fireball", "Critical Blaze"], {"use_buffs": False})
    assert sb.class_press(me(), clock.now, (False, 1)) is None
    _g, b, sb = book(clock, ["Fireball", "Critical Blaze"])
    b.following = "Bob"                     # buffs wait for the followed player's message
    assert sb.class_press(me(), clock.now, (False, 1)) is None


# ---------------------------------------------------------------- attacks kept for long fights
PRIEST = ["Retribution", "Divine Fire", "Mind Whip"]


def test_divine_fire_and_mind_whip_wait_for_a_long_fight(clock: Clock) -> None:
    g, _b, _sb = fight(clock, PRIEST, [], 30, dist=8)
    assert set(g.log) == {"Retribution"}, g.log


def test_a_long_fight_gets_them(clock: Clock) -> None:
    g, _b, _sb = fight(clock, PRIEST, [], 30, dist=8, mob_hp=400000)
    assert "Divine Fire" in g.log and "Mind Whip" in g.log, g.log


def test_the_player_can_still_want_them_whenever_ready(clock: Clock) -> None:
    g, _b, _sb = fight(clock, PRIEST, [], 30, dist=8, profile={"skill_use": {"Divine Fire": "ready"}})
    assert "Divine Fire" in g.log and "Mind Whip" not in g.log, g.log


def test_the_divine_whip_talent_keeps_mind_whip_on_every_target(clock: Clock) -> None:
    g, _b, _sb = fight(clock, PRIEST, ["Divine Whip"], 30, dist=8)
    assert g.log[0] == "Mind Whip", g.log


def test_fallback_takes_a_long_fight_attack_last(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Retribution", "Divine Fire"])
    press = sb.fallback(clock.now)
    assert press is not None and press[1] == "Retribution"
    sb.used["Retribution"] = clock.now
    sb.slots[0] = [s for s in sb.slots[0] if s["name"] != "Retribution"]
    press = sb.fallback(clock.now)
    assert press is not None and press[1] == "Divine Fire"       # nothing else left: better than nothing


# ---------------------------------------------------------------- named when learned but on no key
def test_ignition_is_named_when_a_channel_that_builds_elements_is_on_a_key(clock: Clock) -> None:
    _g, b, _sb = book(clock, ["Fireball", "Pyroblast"], learned=["Ignition"])
    assert any("on no skill key" in line and "Ignition" in line for line in b.lines), b.lines


def test_ignition_is_not_named_without_such_a_channel_or_when_set_to_never(clock: Clock) -> None:
    _g, b, _sb = book(clock, ["Fireball", "Fire Impact"], learned=["Ignition"])
    assert not any("Ignition" in line for line in b.lines), b.lines
    _g, b, _sb = book(clock, ["Fireball", "Pyroblast"], {"skill_use": {"Ignition": "never"}}, learned=["Ignition"])
    assert not any("on no skill key" in line for line in b.lines), b.lines


# ---------------------------------------------------------------- silent skills, heard
def press(sb: SkillBook, name: str, now: float) -> None:
    sb.press_support(dict(sb.skill(name) or {}, page=0), now)


def field_casts() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name in sorted(os.listdir(paths.LOGS)):
        if name.startswith("field-"):
            with open(os.path.join(paths.LOGS, name), encoding="utf-8") as f:
                rows += [r for r in map(json.loads, f) if r.get("kind") == "cast"]
    return rows


def test_the_book_listens_for_its_silent_skills_with_the_runs_other_sounds(clock: Clock) -> None:
    g, b, sb = book(clock, ELF_KEYS)
    assert sb.hearing and g.listening == "12674-12675,12678"
    assert b.sound_wants == {"silent casts": "12674,12675,12678"}      # type: ignore[attr-defined]
    g, b, sb = book(clock, ["Fireball", "Critical Blaze"])
    assert not sb.hearing and g.listening == ""                       # none of them on its keys


def test_scorch_is_cast_when_its_sound_plays(clock: Clock) -> None:
    g, b, sb = book(clock, ELF_KEYS)
    stats = CombatStats(clock)
    b.tally = SimpleNamespace(started=clock.now - 60, combat=stats)       # type: ignore[attr-defined]
    t0 = clock.now
    press(sb, "Scorch", t0)
    g.sound(t0 + 0.2, SCORCH)
    clock.advance(0.3)
    sb.read_casts(ME)
    assert sb.used["Scorch"] == pytest.approx(t0 + 0.2) and "Scorch" not in sb.pending
    assert sb.cast_since("Scorch", t0) and not sb.ready(sb.skill("Scorch") or {}, clock.now)
    assert stats.skills["Scorch"]["uses"] == 1
    [rec] = field_casts()
    assert rec["skill"] == "Scorch" and rec["heard"] == [0.0, 0.0] and rec["hits"] == 0   # where it was played


@pytest.mark.parametrize("at, sound", [
    (-0.5, SCORCH),         # before our press
    (2.0, SCORCH),          # long after it
    (0.2, LAVA),            # another skill's sound
])
def test_a_sound_that_isnt_our_cast_confirms_nothing(clock: Clock, at: float, sound: int) -> None:
    g, _b, sb = book(clock, ELF_KEYS)
    t0 = clock.now
    press(sb, "Scorch", t0)
    g.sound(t0 + at, sound)
    clock.advance(2.5)
    sb.read_casts(ME)
    assert "Scorch" not in sb.used


def test_a_sound_played_twice_is_one_cast(clock: Clock) -> None:
    g, b, sb = book(clock, ELF_KEYS)
    stats = CombatStats(clock)
    b.tally = SimpleNamespace(started=clock.now - 60, combat=stats)       # type: ignore[attr-defined]
    t0 = clock.now
    press(sb, "Scorch", t0)
    g.sound(t0 + 0.20, SCORCH)          # measured: Scorch's sound twice, 36 ms apart
    g.sound(t0 + 0.24, SCORCH)
    clock.advance(0.3)
    sb.read_casts(ME)
    sb.read_casts(ME)
    assert stats.skills["Scorch"]["uses"] == 1


def test_two_silent_skills_each_wait_for_their_own_sound(clock: Clock) -> None:
    g, _b, sb = book(clock, ELF_KEYS)
    t0 = clock.now
    press(sb, "Scorch", t0)
    press(sb, "Lava Armor", t0 + 0.05)
    g.sound(t0 + 0.2, LAVA)
    clock.advance(0.3)
    sb.read_casts(ME)
    assert sb.cast_since("Lava Armor", t0) and "Scorch" in sb.pending
    g.sound(t0 + 0.4, SCORCH)
    clock.advance(0.2)
    sb.read_casts(ME)
    assert sb.cast_since("Scorch", t0) and not sb.pending


def test_a_heard_skill_inside_the_global_cooldown_confirms_the_press(clock: Clock) -> None:
    g, _b, sb = book(clock, ELF_KEYS)
    t0 = clock.now
    press(sb, "Lava Armor", t0)
    assert not sb.press_confirmed
    g.sound(t0 + 0.15, LAVA)
    clock.advance(0.2)
    sb.read_casts(ME)
    assert sb.press_confirmed and sb.last_cast == pytest.approx(t0 + 0.15)


def test_no_sound_is_asked_for_without_a_silent_press_waiting(clock: Clock) -> None:
    g, _b, sb = book(clock, ELF_KEYS)
    sb.read_casts(ME)
    press(sb, "Critical Blaze", clock.now)           # it has a cast report
    sb.read_casts(ME)
    assert g.asked == []


def test_with_no_sounds_to_hear_the_old_way_is_kept_and_said(clock: Clock) -> None:
    g, b, sb = book(clock, ELF_KEYS, hears=False)
    press(sb, "Scorch", clock.now)
    sb.read_casts(ME)
    assert g.asked == [] and not sb.silent("Scorch")
    assert any("no cast report for Lava Armor, Magic Shield, Scorch" in line for line in b.lines), b.lines
    _g, b, _sb = book(clock, ELF_KEYS)
    assert not any("no cast report" in line for line in b.lines)


def test_combat_stats_count_a_heard_cast_only_while_on(clock: Clock) -> None:
    stats = CombatStats(clock)
    stats.note_heard("Level 3 Scorch")
    stats.on = False
    stats.note_heard("Scorch")
    assert stats.skills == {"Scorch": {"uses": 1, "hits": 0, "misses": 0, "crits": 0, "damage": 0, "healed": 0}}


# ---------------------------------------------------------------- the burst waits for the sound
def burst_bot(clock: Clock, hears: bool = True) -> tuple[SoundGame, SkillBook, test_fighting.Bot]:
    g, _b, sb = book(clock, ELF_KEYS, hears=hears)
    fb = test_fighting.Bot()
    fb.skillbook = as_kind(SkillBook, sb)
    fb.stop_event = WaitEvent(clock)
    fb.burst_skill = "Scorch"
    press(sb, "Scorch", clock.now)
    return g, sb, fb


def test_a_silent_burst_ends_when_its_sound_comes(clock: Clock) -> None:
    g, _sb, fb = burst_bot(clock)
    g.sound(clock.now + 0.25, SCORCH)
    assert fb.burst("u", ME, longest=1.2) is True
    assert len(fb.link.sent) == 6          # a key every 0.05 s, a look every other one: heard at 0.3 s


def test_a_silent_burst_with_no_sound_is_not_taken_for_a_cast(clock: Clock) -> None:
    _g, sb, fb = burst_bot(clock)
    assert sb.press_confirmed                          # left over from before: a free press never moves it
    assert fb.burst("u", ME, longest=1.2) is False


def test_with_no_sounds_to_hear_the_burst_is_as_before(clock: Clock) -> None:
    _g, _sb, fb = burst_bot(clock, hears=False)
    assert fb.burst("u", ME, longest=1.2) is True
    assert len(fb.link.sent) == 2                      # the old way: the first look ends it


def test_skill_info_knows_the_silent_skills() -> None:
    info = skill_info()
    assert all(name in info for name in classplay.all_sounds())


# ---------------------------------------------------------------- found in review
def test_a_press_whose_sound_never_came_stops_asking(clock: Clock) -> None:
    g, _b, sb = book(clock, ELF_KEYS)
    press(sb, "Scorch", clock.now)
    clock.advance(1.0)
    sb.read_casts(ME)
    assert len(g.asked) == 1
    clock.advance(combat.SOUND_GIVE_UP)
    sb.read_casts(ME)
    sb.read_casts(ME)
    assert len(g.asked) == 1                     # not one more look per pick for a lost press


def test_with_no_sounds_to_hear_silent_skills_stay_out_of_the_class_presses(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Fireball", "Lava Armor", "Critical Blaze"], striking=1, hears=False)
    assert sb.class_press(me(), clock.now, (False, 1)) == ("h", "Critical Blaze")   # it has a cast report
    sb.buff_tried.clear()
    sb.used["Critical Blaze"] = clock.now
    assert sb.class_press(me(), clock.now, (False, 1)) is None     # Lava Armor: no way to know it went off


def test_between_fights_a_class_guard_alone_never_makes_support_wait(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Fireball", "Lava Armor"], striking=1)
    sb.press_confirmed, sb.last_cast = True, clock.now            # the global cooldown runs
    assert sb.support(me(), clock.now) is None
    assert sb.support(me(), clock.now, fight=(False, 1)) == "wait"


# ---------------------------------------------------------------- the Elf's chain, a module of the engine
def test_only_the_elf_gets_the_fire_chain(clock: Clock) -> None:
    _g, _b, sb = fight(clock, ["Fireball", "Fire Impact", "Pyroblast"], ["Blazing Combo"], 0)
    assert sb.combos is not None and elf_fire(sb).chain is sb.combos.chain and sb.combos.chain is not None
    _g, _b, sb = fight(clock, ["Bash", "Cleave", "Sweep Attack"], ["Cleave Combo"], 0)
    assert sb.combos is not None and sb.combos.chain is None and sb.fire is None
    assert not sb.channel_freed


def test_a_class_the_book_cant_tell_keeps_every_module_as_before() -> None:
    assert classplay.module_for("Elf") is not None
    assert classplay.module_for("Warrior") is None
    assert classplay.module_for(None) is classplay.module_for("Elf")


# ---------------------------------------------------------------- found in the silent-cast review
def test_a_silent_press_survives_its_monsters_death_and_a_map_change(clock: Clock) -> None:
    g, _b, sb = book(clock, ELF_KEYS)
    sb.target_id = -5
    t0 = clock.now
    press(sb, "Lava Armor", t0)
    sb.forget_target(-5)                 # the monster died during the burst
    sb.forget_the_map()                  # and we changed maps
    g.sound(t0 + 0.3, LAVA)
    clock.advance(0.4)
    sb.read_casts(ME)
    assert sb.cast_since("Lava Armor", t0)


def test_a_late_sound_does_not_confirm_the_next_attack(clock: Clock) -> None:
    g, _b, sb = book(clock, ELF_KEYS)
    t0 = clock.now
    press(sb, "Lava Armor", t0)
    clock.advance(1.25)                  # its burst gave up
    press(sb, "Fireball", clock.now)
    g.sound(clock.now + 0.1, LAVA)       # Lava Armor's sound after all, 1.35 s after its press
    clock.advance(0.2)
    sb.read_casts(ME)
    assert sb.cast_since("Lava Armor", t0) and not sb.press_confirmed


def test_the_priests_silent_guard_is_heard_too(clock: Clock) -> None:
    g, _b, sb = book(clock, ["Retribution", "Heal", "Concentrated Will", "Soul of Redemption"])
    assert g.listening == "12806,12842"
    t0 = clock.now
    press(sb, "Concentrated Will", t0)
    g.sound(t0 + 0.2, 12806)
    clock.advance(0.3)
    sb.read_casts(ME)
    assert sb.cast_since("Concentrated Will", t0)


# ---------------------------------------------------------------- found in the class-profile review
def test_divine_whip_keeps_mind_whip_even_with_combos_off(clock: Clock) -> None:
    _g, _b, sb = fight(clock, PRIEST, ["Divine Whip"], 0, profile={"use_combos": False})
    whip, fire = sb.skill("Mind Whip") or {}, sb.skill("Divine Fire") or {}
    assert sb.combos is None
    assert not sb.held_back(whip, False) and sb.held_back(fire, False)     # the talent, not the combos switch


def test_fallback_in_a_long_fight_weighs_its_attacks_as_usual(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Retribution", "Divine Fire"])
    sb._last_big = True
    press = sb.fallback(clock.now)
    assert press is not None and press[1] == "Divine Fire"      # the harder hitter, not put last


def test_ignition_is_not_asked_for_beside_channels_set_to_never(clock: Clock) -> None:
    _g, b, _sb = book(clock, ["Fireball", "Pyroblast"], {"skill_use": {"Pyroblast": "never"}}, learned=["Ignition"])
    assert not any("Ignition" in line for line in b.lines), b.lines


def test_no_class_press_on_a_shot_on_the_way(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Fireball", "Critical Blaze"])
    sb.on_the_move = True
    assert sb.class_press(me(), clock.now, (False, 1)) is None


# ---------------------------------------------------------------- every class rule in the profile (2nd pass)
def test_rules_outside_the_global_cooldown_go_in_its_wait_and_cost_no_attack(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Fireball", "Scorch"])
    assert (sb.skill("Scorch") or {}).get("rule") == classplay.EVERY_FIGHT
    assert sb.class_press(me(), clock.now, (False, 1)) is None              # not between two attacks
    assert sb.class_press(me(), clock.now, (False, 1), free=True) == ("u", "Scorch")
    assert sb.free_press(me(), clock.now) is None                           # the general rule leaves it to the profile


def test_scorch_still_goes_up_when_its_sound_cant_be_heard(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Fireball", "Scorch"], hears=False)
    assert sb.class_press(me(), clock.now, (False, 1), free=True) == ("u", "Scorch")   # as the old free buff did


def test_concentrated_will_at_the_first_strike(clock: Clock) -> None:
    keys = ["Retribution", "Concentrated Will"]
    _g, _b, sb = book(clock, keys)
    assert sb.class_press(me(), clock.now, (False, 1), free=True) is None    # nothing striking
    _g, _b, sb = book(clock, keys, striking=1)
    assert sb.class_press(me(), clock.now, (False, 1), free=True) == ("u", "Concentrated Will")   # full HP


def test_soul_of_redemption_only_as_the_last_resort(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Retribution", "Soul of Redemption"], striking=3)
    assert sb.class_press(me(30000), clock.now, (False, 1)) is None
    assert sb.class_press(me(24000), clock.now, (False, 1)) == ("u", "Soul of Redemption")


WARRIOR_KEYS = ["Bash", "Cleave", "Whirlwind Slash"]


@pytest.mark.parametrize(("pack", "mob_hp", "goes"), [
    (1, 50000, False),        # one monster: Cleave and Bash
    (2, 50000, True),         # two round us: Whirlwind Slash
    (1, 400000, True),        # a long fight, as the other classes' pack attacks
])
def test_whirlwind_slash_waits_for_a_pack(clock: Clock, pack: int, mob_hp: int, goes: bool) -> None:
    g, _b, _sb = fight(clock, WARRIOR_KEYS, [], 30, pack=pack, mob_hp=mob_hp)
    assert ("Whirlwind Slash" in g.log) is goes, g.log


def test_the_player_can_still_want_whirlwind_slash_on_one(clock: Clock) -> None:
    g, _b, _sb = fight(clock, WARRIOR_KEYS, [], 30, profile={"skill_use": {"Whirlwind Slash": "ready"}})
    assert "Whirlwind Slash" in g.log, g.log


def test_whirlwind_slash_is_the_fallback_s_last_choice_on_one(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Bash", "Whirlwind Slash"])
    press = sb.fallback(clock.now)
    assert press is not None and press[1] == "Bash"


def test_skills_nothing_can_call_for_are_never_pressed_farming(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Retribution", "Divine Protection"])
    assert (sb.skill("Divine Protection") or {})["use"] == "never"
    _g, _b, sb = book(clock, ["Fireball", "Elven Ascension"])
    assert (sb.skill("Elven Ascension") or {})["use"] == "never"


def test_a_boss_is_a_long_fight_whatever_its_hp(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import bosses
    monkeypatch.setattr(bosses, "names", lambda: {"queen of tests": 80})
    _g, _b, sb = book(clock, PRIEST)
    boss = {"id": -5, "x": 54, "y": 50, "hp": 50000, "maxhp": 50000, "name": "Queen of Tests", "kind": "monster",
            "side": 1}
    snap = {"self": me(), "entities": [me(), boss]}
    picked = sb.pick(snap, boss)
    assert isinstance(picked, tuple) and picked[1] in ("Divine Fire", "Mind Whip"), picked
    assert sb._last_big


def test_only_the_elf_has_combo_channels() -> None:
    assert classplay.of("Elf").combo_channels == ("Blazing Storm", "Pyroblast")
    assert all(not p.combo_channels for n, p in classplay.PLAYS.items() if n != "Elf")
    assert classplay.of(None).combo_channels == ()


@pytest.mark.parametrize(("needed", "fields"), [
    ("hunt", {"uses": {"Vine Trap": classplay.struck_near(80)}}),
    ("hunt", {"mark_shots": ("Burst Shot",)}),
    ("play", {"combo_least": {"Rapid Sting": 3}}),
    ("concentrated", {"combos": ({"talent": "Spiritual Concentration", "concentrate": 4.0},)}),
    ("fire", {"combos": ({"talent": None, "release": ("Ignition", ("Pyroblast",))},)}),
    ("fire", {"combo_channels": ("Pyroblast",)}),
])
def test_a_rule_only_a_class_object_acts_on_is_refused_without_it(needed: str, fields: dict[str, Any]) -> None:
    # a struck_near trap in a profile without hunt= was never put down, and nothing said why
    with pytest.raises(ValueError, match=needed + "="):
        classplay.ClassPlay("Bob", "ranged", **fields)
    given: dict[str, Any] = {"hunt": hunter.Hunt, "play": assassin.Play, "fire": elf_combos.ElfFire,
                             "concentrated": witcher.concentrated_pick}
    assert classplay.ClassPlay("Bob", "ranged", **fields, **{needed: given[needed]}).name == "Bob"


# ---------------------------------------------------------------- found by the audit and the third review
def test_magic_shield_goes_before_lava_armor_when_both_are_due(clock: Clock) -> None:
    for keys in (["Fireball", "Lava Armor", "Magic Shield"], ["Fireball", "Magic Shield", "Lava Armor"]):
        _g, _b, sb = book(clock, keys, striking=1)
        press = sb.class_press(me(60000), clock.now, (False, 1))
        assert press is not None and press[1] == "Magic Shield", keys


def test_other_classes_and_an_unknown_one_have_no_class_press(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Arcane Shot", "Aspect of the Wild"], striking=3)
    assert sb.cls == "Hunter" and sb.class_press(me(20000), clock.now, (False, 1)) is None
    assert sb.class_press(me(20000), clock.now, (False, 1), free=True) is None
    sb.cls = None
    assert sb.class_play is classplay.UNKNOWN and sb.class_press(me(20000), clock.now, (False, 1)) is None


def test_the_ranged_and_melee_classes_are_as_before() -> None:
    assert {n for n, p in classplay.PLAYS.items() if p.style == "ranged"} == {"Hunter", "Mage", "Elf", "Priest", "Witcher"}


def test_a_class_rule_skill_on_a_page_that_wont_turn_is_not_pressed(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Fireball"] + ["Fire Impact"] * 9 + ["Critical Blaze"])
    assert [x["page"] for x in sb.support_skills() if x["name"] == "Critical Blaze"] == [1]    # on page 2
    sb.can_flip = False
    assert sb.class_press(me(), clock.now, (False, 1)) is None


def test_whenever_ready_and_unaffordable_and_emergency_come_first(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    _g, _b, sb = book(clock, ["Fireball", "Critical Blaze"], {"skill_use": {"Critical Blaze": "ready"}})
    assert "rule" not in (sb.skill("Critical Blaze") or {})                  # the player's whenever-ready: no rule
    _g, _b, sb = book(clock, ["Fireball", "Critical Blaze"])
    def broke(x: dict[str, Any], now: float | None = None) -> bool:
        return False
    monkeypatch.setattr(sb, "affordable", broke)
    assert sb.class_press(me(), clock.now, (False, 1)) is None
    _g, _b, sb = book(clock, ["Fireball", "Critical Blaze"])
    def bad_moment(me: dict[str, Any], now: float, fighting: bool = False) -> tuple[str, str]:
        return ("k", "Formless")
    monkeypatch.setattr(sb, "emergency", bad_moment)
    assert sb.support(me(), clock.now, fight=(False, 1)) == ("k", "Formless")


def test_free_presses_go_on_while_following_and_on_the_way(clock: Clock) -> None:
    _g, b, sb = book(clock, ["Fireball", "Scorch", "Critical Blaze"])
    b.following = "Bob"
    assert sb.class_press(me(), clock.now, (False, 1), free=True) == ("u", "Scorch")     # as the old free buff
    assert sb.class_press(me(), clock.now, (False, 1)) is None                          # buffs wait for Bob's word
    _g, b, sb = book(clock, ["Fireball", "Scorch"])
    sb.on_the_move = True
    assert sb.class_press(me(), clock.now, (False, 1), free=True) == ("u", "Scorch")


def test_a_boss_is_a_hard_fight_for_the_short_buffs_too(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import bosses
    monkeypatch.setattr(bosses, "names", lambda: {"queen of tests": 80})
    _g, _b, sb = book(clock, ["Fireball", "Critical Blaze"], {"skill_use": {"Critical Blaze": "auto"}})
    seen: list[tuple[bool, int] | None] = []

    def support(me: dict[str, Any], now: float, fight: tuple[bool, int] | None = None) -> None:
        seen.append(fight)
    monkeypatch.setattr(sb, "support", support)
    boss = {"id": -5, "x": 54, "y": 50, "hp": 50000, "maxhp": 50000, "name": "Queen of Tests", "kind": "monster",
            "side": 1}
    sb.pick({"self": me(), "entities": [me(), boss]}, boss)
    assert seen and seen[0] is not None and seen[0][0] is True


def test_the_assassins_play_comes_from_its_profile(clock: Clock) -> None:
    from unclefarmer.engine import assassin
    assert classplay.of("Assassin").play is assassin.Play
    assert all(p.play is None for n, p in classplay.PLAYS.items() if n != "Assassin")


def test_the_release_rule_says_its_own_numbers() -> None:
    assert classplay.of("Elf").releases == ("Ignition",)
    rule = next(r for r in classplay.of("Elf").combos if "release" in r)
    assert rule["at"] == 5 and rule["cap"] == 5
    assert all(not p.releases for n, p in classplay.PLAYS.items() if n != "Elf")


# ---------------------------------------------------------------- the Witcher (the game's Sorceress)
WITCHER = ["Shadow Arrow", "Corrosion Spell", "Skeleton Explosion", "Dead Toxin", "Incessant Pain"]


def test_the_witcher_rules_the_player_agreed_to() -> None:
    w = classplay.of("Witcher")
    assert w.use("Corrosion Spell") == w.use("Incessant Pain") == classplay.LONG_FIGHT_ONLY
    assert w.use("Summon Spirit") == classplay.STRUCK
    assert w.use("Undying Resolve") == classplay.struck_hurt(70, 3)
    assert w.use("Undead Grip") == w.use("Break the Chain") == classplay.NEVER_FARM
    assert not [r for r in combos.RULES if r["talent"] in ("Enhanced Explosion", "Dead Toxin Surge")]   # moved


def test_corrosion_and_incessant_pain_wait_for_a_long_fight(clock: Clock) -> None:
    g, _b, _sb = fight(clock, WITCHER, [], 30, dist=8)
    assert "Corrosion Spell" not in g.log and "Incessant Pain" not in g.log, g.log
    g, _b, _sb = fight(clock, WITCHER, [], 30, dist=8, mob_hp=400000)
    assert "Corrosion Spell" in g.log, g.log


def test_enhanced_explosion_keeps_corrosion_on_every_target(clock: Clock) -> None:
    g, _b, _sb = fight(clock, WITCHER, ["Soul Link", "Enhanced Explosion"], 30, dist=8)
    assert "Corrosion Spell" in g.log, g.log


def test_summon_spirit_at_the_first_strike_and_undying_resolve_when_it_goes_badly(clock: Clock) -> None:
    keys = ["Shadow Arrow", "Summon Spirit", "Undying Resolve"]
    _g, _b, sb = book(clock, keys, striking=1)
    assert sb.class_press(me(), clock.now, (False, 1), free=True) == ("u", "Summon Spirit")
    assert sb.class_press(me(), clock.now, (False, 1)) is None              # HP fine, one monster
    assert sb.class_press(me(65000), clock.now, (False, 1)) == ("h", "Undying Resolve")


def test_the_witcher_never_slows_monsters_or_breaks_chains_farming(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Shadow Arrow", "Undead Grip", "Break the Chain"])
    assert (sb.skill("Undead Grip") or {})["use"] == (sb.skill("Break the Chain") or {})["use"] == "never"


def test_a_sound_played_at_a_place_is_someone_elses(clock: Clock) -> None:
    g, _b, sb = book(clock, ELF_KEYS)
    t0 = clock.now
    press(sb, "Scorch", t0)
    g.sound(t0 + 0.17, SCORCH, x=131.5, y=-111.6)     # another Elf's Scorch, near us
    clock.advance(0.3)
    sb.read_casts(ME)
    assert "Scorch" not in sb.used and "Scorch" in sb.pending
    g.sound(clock.now, SCORCH)                         # ours: at no place
    clock.advance(0.1)
    sb.read_casts(ME)
    assert sb.cast_since("Scorch", t0)


def test_the_sorceress_guard_and_totems_are_heard(clock: Clock) -> None:
    g, _b, sb = book(clock, ["Shadow Arrow", "Summon Spirit", "Healing Fountain Totem", "Undying Resolve"])
    assert g.listening == "12973,12988,12992"
    t0 = clock.now
    press(sb, "Healing Fountain Totem", t0)            # a bad moment's big heal: on the global cooldown
    g.sound(t0 + 0.17, 12973)
    clock.advance(0.3)
    sb.read_casts(ME)
    assert sb.cast_since("Healing Fountain Totem", t0) and sb.press_confirmed


def test_our_sound_a_moment_off_while_walking_still_counts_and_ensnare_waits(clock: Clock) -> None:
    g, _b, sb = book(clock, ELF_KEYS)
    t0 = clock.now
    press(sb, "Scorch", t0)
    g.sound(t0 + 0.17, SCORCH, x=0.4, y=-0.3)          # under a tile away: ours, walking
    clock.advance(0.3)
    sb.read_casts(ME)
    assert sb.cast_since("Scorch", t0)
    assert classplay.of("Witcher").use("Undead Ensnare") == classplay.NEVER_FARM     # until its sound is measured


# ---------------------------------------------------------------- Ignition, silent too (measured 2026-12-09)
def test_ignition_is_heard_and_its_fire_elements_are_spent(clock: Clock) -> None:
    g, _b, sb = book(clock, ["Fireball", "Pyroblast", "Ignition"])
    assert "12677" in g.listening
    sb.pts, sb.pts_at, sb.pts_delta = 3, clock.now - 1, 0        # the T key read 3 fire elements
    t0 = clock.now
    press(sb, "Ignition", t0)
    g.sound(t0 + 0.18, 12677)
    clock.advance(0.3)
    sb.read_casts(ME)
    assert sb.cast_since("Ignition", t0)
    assert sb.points(clock.now) == 0                              # spent: not pressed again for nothing
    assert sb.press_confirmed                                     # outside the global cooldown: left alone


# ---------------------------------------------------------------- the strikes after a dodge (use_dodge_skills)
WOLF, OTHER = -5, -6
DODGE, HIT = 2, 3
TICKED = {"use_dodge_skills": True}
DODGE_WARRIOR_KEYS = ["Bash", "Suppress"]
DODGE_ORC_KEYS = ["Valiant Strike", "Vengeance"]


def dodge_book(clock: Clock, keys: list[str], profile: dict[str, Any] | None = None) -> tuple[SoundGame, SkillBook]:
    g, _b, sb = book(clock, keys, profile)
    clock.advance(30.0)
    return g, sb


def wolf(mid: int = WOLF) -> dict[str, Any]:
    return {"id": mid, "x": 54, "y": 50, "hp": 50000, "maxhp": 50000, "name": "Wolf", "kind": "monster", "side": 1}


def pick_at(sb: SkillBook, mid: int = WOLF) -> str | None:
    got = sb.pick({"self": me(), "entities": [me(), wolf(mid)]}, wolf(mid))
    return got[1] if isinstance(got, tuple) else None


def our_hit(clock: Clock, g: SoundGame, skill: str, result: int, mid: int = WOLF) -> None:
    """Our cast at a monster, with what it did there, long enough ago for the global cooldown."""
    g.casts.append({"t": int(clock.now * 1000), "caster": ME, "skill": "Level 5 " + skill,
                    "hits": [[mid, result, 900]], "targets": [[mid, 40000]]})
    clock.advance(1.6)


def monster_swing(clock: Clock, g: SoundGame, result: int, at: int = ME) -> None:
    g.casts.append({"t": int(clock.now * 1000), "caster": -9, "skill": "Bite", "hits": [[at, result, 0]],
                    "targets": [[at, 90000]]})
    clock.advance(0.1)


def test_suppress_goes_once_right_after_the_target_dodges(clock: Clock) -> None:
    g, sb = dodge_book(clock, DODGE_WARRIOR_KEYS, TICKED)
    assert pick_at(sb) == "Bash"                       # nothing dodged yet
    our_hit(clock, g, "Bash", DODGE)
    assert pick_at(sb) == "Suppress"
    assert pick_at(sb) != "Suppress"                   # one strike for each dodge


def test_suppress_is_closed_by_our_next_attack(clock: Clock) -> None:
    g, sb = dodge_book(clock, DODGE_WARRIOR_KEYS, TICKED)
    our_hit(clock, g, "Bash", DODGE)
    our_hit(clock, g, "Bash", HIT)
    assert pick_at(sb) == "Bash"


def test_suppress_is_for_the_monster_that_dodged(clock: Clock) -> None:
    g, sb = dodge_book(clock, DODGE_WARRIOR_KEYS, TICKED)
    our_hit(clock, g, "Bash", DODGE, mid=OTHER)
    assert pick_at(sb, WOLF) == "Bash"
    clock.advance(1.6)                                 # (past that press's wait for its report)
    assert pick_at(sb, OTHER) == "Suppress"


def test_a_dead_monster_s_dodge_goes_with_it(clock: Clock) -> None:
    g, sb = dodge_book(clock, DODGE_WARRIOR_KEYS, TICKED)
    our_hit(clock, g, "Bash", DODGE)
    sb.read_casts(ME)
    sb.forget_target(WOLF)
    assert pick_at(sb) == "Bash"


def test_a_new_dodge_offers_suppress_again_after_a_refusal(clock: Clock) -> None:
    g, sb = dodge_book(clock, DODGE_WARRIOR_KEYS, TICKED)
    our_hit(clock, g, "Bash", DODGE)
    sb.read_casts(ME)
    sb.refuse("Suppress", clock.now)
    assert "Suppress" in sb.refused
    our_hit(clock, g, "Bash", DODGE)                   # dodged again
    assert pick_at(sb) == "Suppress"


def test_suppress_waits_for_its_rage(clock: Clock) -> None:
    g, sb = dodge_book(clock, DODGE_WARRIOR_KEYS, {**TICKED, "points_key": "t"})
    our_hit(clock, g, "Bash", DODGE)
    sb.read_casts(ME)
    sb.pts, sb.pts_at, sb.pts_delta = 20, clock.now, 0          # it costs 50
    assert pick_at(sb) == "Bash"
    clock.advance(1.6)
    sb.pts, sb.pts_at = 60, clock.now
    assert pick_at(sb) == "Suppress"


def test_without_the_box_a_dodge_changes_nothing(clock: Clock) -> None:
    g, sb = dodge_book(clock, DODGE_WARRIOR_KEYS)
    our_hit(clock, g, "Bash", DODGE)
    assert pick_at(sb) == "Bash"
    ready_g, ready_sb = dodge_book(clock, DODGE_WARRIOR_KEYS, {"skill_use": {"Suppress": "ready"}})
    our_hit(clock, ready_g, "Bash", HIT)
    assert pick_at(ready_sb) == "Suppress"             # "Whenever it's ready", as before


def test_ticked_whenever_ready_too_waits_for_the_dodge_and_never_stays_never(clock: Clock) -> None:
    g, sb = dodge_book(clock, DODGE_WARRIOR_KEYS, {**TICKED, "skill_use": {"Suppress": "ready"}})
    our_hit(clock, g, "Bash", HIT)
    assert pick_at(sb) == "Bash"
    our_hit(clock, g, "Bash", DODGE)
    assert pick_at(sb) == "Suppress"
    g2, never = dodge_book(clock, DODGE_WARRIOR_KEYS, {**TICKED, "skill_use": {"Suppress": "never"}})
    our_hit(clock, g2, "Bash", DODGE)
    assert pick_at(never) == "Bash"


def test_vengeance_goes_within_three_seconds_of_our_dodge(clock: Clock) -> None:
    g, sb = dodge_book(clock, DODGE_ORC_KEYS, TICKED)
    monster_swing(clock, g, DODGE)
    clock.advance(1.0)
    assert pick_at(sb) == "Vengeance"
    assert pick_at(sb) != "Vengeance"                  # once a dodge


@pytest.mark.parametrize("result, at, wait", [(DODGE, ME, 3.2), (HIT, ME, 0.5), (DODGE, 4321, 0.5)])
def test_vengeance_needs_our_own_fresh_dodge(clock: Clock, result: int, at: int, wait: float) -> None:
    g, sb = dodge_book(clock, DODGE_ORC_KEYS, TICKED)
    monster_swing(clock, g, result, at)
    clock.advance(wait)
    assert pick_at(sb) == "Valiant Strike"


def test_a_map_change_forgets_the_dodges(clock: Clock) -> None:
    g, sb = dodge_book(clock, DODGE_ORC_KEYS, TICKED)
    monster_swing(clock, g, DODGE)
    sb.read_casts(ME)
    sb.forget_the_map()
    assert pick_at(sb) == "Valiant Strike"


def test_an_agent_that_names_no_hits_never_opens_a_strike(clock: Clock) -> None:
    g, sb = dodge_book(clock, DODGE_WARRIOR_KEYS, TICKED)
    g.casts.append({"t": int(clock.now * 1000), "caster": ME, "skill": "Level 5 Bash"})
    clock.advance(1.6)
    assert pick_at(sb) == "Bash"
