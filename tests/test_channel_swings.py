# pyright: reportPrivateUsage=false
"""Channels between monsters' swings (Phase 1b item 1): a hit on us always breaks a channel, and a
monster swings at us on a fixed clock, so a channel goes only when it ends before the next swing."""
from __future__ import annotations

from typing import Any

import pytest
from conftest import ME, Clock, as_parts, fight
from test_classplay import SoundGame, StruckBot
from test_fighting import Bot as FightBot
from test_fighting import Link, monster
from test_fighting import profile as fight_profile

from unclefarmer import applog
from unclefarmer.engine import combat
from unclefarmer.engine.botparts import fighting

MAGIC_SHIELD_SOUND = 12678


def swing(t: float, caster: int = -9, result: int = 3) -> dict[str, Any]:
    """A monster's cast report naming us among whom it hit (result 3 a hit, 2 a dodge)."""
    return {"t": int(t * 1000), "caster": caster, "skill": "Bite", "hits": [[ME, result, 500]],
            "targets": [[ME, 90000]]}


def book(clock: Clock) -> combat.SkillBook:
    """A Priest's: the rule every class but the Mage goes by (the Mage's: test_mage_shield.py)."""
    _g, _b, sb = fight(clock, ["Retribution", "Divine Fire"], [], 0.1)
    sb.swings.clear()
    return sb


ARROW = {"name": "Ice Arrow", "cast": 1.5}       # (any channel of 1.5 s)


def test_a_channel_right_after_a_swing_is_safe_but_not_halfway_to_the_next(clock: Clock) -> None:
    sb = book(clock)
    now = clock.now
    sb._note_swing(swing(now - 2.02), ME)
    sb._note_swing(swing(now), ME)
    # next swing at now + 2.02: a 1.5 s channel starting at now + 0.15 ends at 1.65
    assert sb.channel_safe(ARROW, now)
    assert sb.channel_safe(ARROW, now + 0.3)
    assert not sb.channel_safe(ARROW, now + 0.5)
    assert not sb.channel_safe(ARROW, now + 1.5)
    assert sb.channel_safe({"name": "Magic Sphere"}, now + 1.0)    # no channel: always safe


def test_the_gap_is_the_monster_s_own_and_a_missed_swing_rolls_on(clock: Clock) -> None:
    sb = book(clock)
    t0 = clock.now
    for k in range(4):                                  # a slow monster: one swing every 3 s
        sb._note_swing(swing(t0 + 3.0 * k), ME)
    last = t0 + 9.0
    assert sb.channel_safe(ARROW, last + 1.0)           # next at last + 3: 1.15 + 1.5 < 3
    assert not sb.channel_safe(ARROW, last + 1.6)
    # past its next swing with no report of it: the swing after that counts
    assert sb.channel_safe(ARROW, last + 3.1)


def test_a_dodge_is_a_swing_and_others_casts_are_not(clock: Clock) -> None:
    sb = book(clock)
    now = clock.now
    sb._note_swing(swing(now - 1.0, result=2), ME)
    assert not sb.channel_safe(ARROW, now)
    sb.swings.clear()
    other = {"t": int((now - 1.0) * 1000), "caster": -9, "skill": "Bite", "hits": [[12345, 3, 500]]}
    sb._note_swing(other, ME)                            # it bit someone else
    sb._note_swing(dict(swing(now - 1.0), caster=777), ME)   # a player, not a monster
    assert sb.channel_safe(ARROW, now)


def test_an_old_swing_or_a_dead_monster_no_longer_counts(clock: Clock) -> None:
    sb = book(clock)
    now = clock.now
    sb._note_swing(swing(now - combat.SWING_SEEN - 0.1), ME)
    assert sb.channel_safe(ARROW, now)
    sb._note_swing(swing(now - 1.0, caster=-10), ME)
    assert not sb.channel_safe(ARROW, now)
    sb._note_downed([[-10, 0]], now - 0.5)
    assert sb.channel_safe(ARROW, now)


def test_every_attacker_must_be_clear(clock: Clock) -> None:
    sb = book(clock)
    now = clock.now
    sb._note_swing(swing(now - 0.05, caster=-9), ME)     # just swung: clear for 2 s
    assert sb.channel_safe(ARROW, now)
    sb._note_swing(swing(now - 1.0, caster=-10), ME)     # swings again in 1 s
    assert not sb.channel_safe(ARROW, now)


def test_the_map_change_forgets_the_swings(clock: Clock) -> None:
    sb = book(clock)
    sb._note_swing(swing(clock.now - 1.0), ME)
    sb.forget_the_map()
    assert sb.channel_safe(ARROW, clock.now)


def test_read_casts_notes_monsters_swinging_at_us(clock: Clock) -> None:
    g, _b, sb = fight(clock, ["Magic Sphere", "Ice Arrow"], [], 0.1)
    sb.swings.clear()
    clock.advance(0.5)
    g.casts.append(swing(clock.now))                     # reports read since the last one
    sb.read_casts(ME)
    assert sb.swings.get(-9)
    assert not sb.channel_safe(ARROW, clock.now + 1.0)


def test_the_mage_casts_magic_sphere_while_a_monster_strikes_it(clock: Clock) -> None:
    _g, _b, sb = fight(clock, ["Magic Sphere", "Ice Arrow"], [], 0.1)
    now = clock.now + 30
    sb.swings.clear()
    sb._note_swing(swing(now - 1.0), ME)
    names = {s["name"] for s in sb._usable(sb.page(), False, now)[0]}
    assert "Ice Arrow" not in names and "Magic Sphere" in names
    sb.swings.clear()
    sb._note_swing(swing(now - 0.05), ME)                # just swung: still no arrow without its shield
    names = {s["name"] for s in sb._usable(sb.page(), False, now)[0]}
    assert "Ice Arrow" not in names
    sb.swings.clear()
    names = {s["name"] for s in sb._usable(sb.page(), False, now)[0]}
    assert "Ice Arrow" in names


def test_the_fallback_holds_back_a_channel_a_swing_would_break(clock: Clock) -> None:
    _g, _b, sb = fight(clock, ["Ice Arrow"], [], 0.1)
    now = clock.now + 30
    sb.swings.clear()
    sb._note_swing(swing(now - 1.0), ME)
    assert sb.fallback(now) is None
    sb.swings.clear()
    r = sb.fallback(now)
    assert r is not None and r[1] == "Ice Arrow"


@pytest.mark.parametrize("cls_channel", ["Pyroblast"])
def test_the_elf_s_combo_channels_keep_their_own_rules(clock: Clock, cls_channel: str) -> None:
    _g, _b, sb = fight(clock, ["Fireball", cls_channel], [], 0.1)
    sb.swings.clear()
    sb._note_swing(swing(clock.now - 1.0), ME)
    pyro = sb.skill(cls_channel)
    assert pyro is not None and pyro.get("cast")
    assert sb.cls == "Elf" and not sb._swing_breaks(pyro, clock.now)


# ---------------------------------------------------------------- a channel a blow broke isn't pressed again
class HurtBot(StruckBot):
    """The stand-in bot with an HP and a place of its own."""

    hp = 100000
    x = 50.0

    def me(self) -> dict[str, Any]:
        return {"id": ME, "x": self.x, "y": 50.0, "hp": self.hp, "maxhp": 100000}


ELF_KEYS = ["Fireball", "Sear", "Magic Shield"]
PRIEST_KEYS = ["Retribution", "Divine Fire", "Healing Prayers"]


def channel_book(clock: Clock, keys: list[str], hears: bool = True,
                 profile: dict[str, Any] | None = None) -> tuple[SoundGame, HurtBot, combat.SkillBook]:
    g = SoundGame(clock, keys, hears=hears)
    b = HurtBot(g, profile)
    sb = combat.SkillBook(as_parts(b))
    clock.advance(30.0)
    return g, b, sb


def shield_up(clock: Clock, g: SoundGame, sb: combat.SkillBook) -> None:
    """Magic Shield pressed and heard go up (its sound: the game sends no report for it)."""
    sb.pressed(sb.skill("Magic Shield") or {}, clock.now, repeated=True)
    g.sound(clock.now + 0.17, MAGIC_SHIELD_SOUND)
    clock.advance(0.5)
    sb.read_casts(ME)


def burst_of(clock: Clock, g: SoundGame, b: HurtBot, sb: combat.SkillBook, name: str, blow: str = "",
             blow_at: float = 0.5, report: bool = True) -> tuple[list[float], Any, bool]:
    """A fight's burst of name at a wolf. `blow` lands `blow_at` s in: a "hit" (a swing, HP lost), a
    "dodge" (a swing, no HP lost), a "shielded" hit (a swing our shield takes) or a "player"'s (HP lost,
    no swing). The report comes as the channel ends. The times of the presses, the fight, its answer."""
    skill = sb.skill(name) or {}
    wolf = monster(-5, x=102.0, hp=900)                  # (within reach)
    sent = clock.now
    presses: list[float] = []
    happened: set[str] = set()

    def game_takes(_line: str) -> str:
        after = clock.now - sent
        presses.append(after)
        if blow and after >= blow_at and "blow" not in happened:
            happened.add("blow")
            if blow in ("hit", "player"):
                b.hp -= 500
            if blow != "player":
                g.casts.append(swing(clock.now, result=2 if blow == "dodge" else 3))
        if report and after >= float(skill.get("cast") or 0) and "report" not in happened:
            happened.add("report")
            g.casts.append({"t": int(clock.now * 1000), "caster": ME, "skill": name, "hits": [[-5, 3, 900]],
                            "targets": [[-5, 40000]]})
        return "tapped"

    fb = FightBot(link=Link(send=game_takes), prof=fight_profile())
    fb.skillbook = sb
    fb.clear_shot = lambda *a, **k: True                 # type: ignore[method-assign]
    fb.entities = [wolf]
    f = fighting._Fight(fb, wolf)
    fb.fight_position(f, fb.snap())
    sb.pressed(skill, clock.now, repeated=True)
    done = fb._fight_burst(f, sb, (skill["key"], name))
    return presses, f, done


@pytest.mark.parametrize("keys, channel", [(ELF_KEYS, "Sear"), (PRIEST_KEYS, "Divine Fire")])
@pytest.mark.parametrize("blow", ["hit", "dodge", "player"])
def test_a_channel_a_blow_broke_is_not_pressed_again(clock: Clock, keys: list[str], channel: str,
                                                     blow: str) -> None:
    g, b, sb = channel_book(clock, keys)
    presses, f, done = burst_of(clock, g, b, sb, channel, blow)
    assert presses[-1] < 0.8 and not done
    assert f.press_block == "again" and f.refused_run == 0 and channel not in sb.refused


@pytest.mark.parametrize("channel, keys", [("Sear", ELF_KEYS), ("Divine Fire", PRIEST_KEYS)])
def test_a_channel_with_no_blow_is_pressed_until_cast(clock: Clock, keys: list[str], channel: str) -> None:
    g, b, sb = channel_book(clock, keys)
    presses, f, _done = burst_of(clock, g, b, sb, channel)
    assert presses[-1] >= 1.4 and f.press_block is None and sb.press_confirmed


def test_an_instant_attack_is_pressed_on_through_the_blows(clock: Clock) -> None:
    g, b, sb = channel_book(clock, ELF_KEYS)
    presses, f, _done = burst_of(clock, g, b, sb, "Fireball", "hit", blow_at=0.0, report=False)
    assert presses[-1] > 0.8 and f.press_block is None       # (pressed for BURST_MAX, as ever)
    assert not sb.channel_left(clock.now)


def test_a_heal_cut_short_keeps_its_presses(clock: Clock) -> None:
    g, b, sb = channel_book(clock, PRIEST_KEYS)
    presses, f, _done = burst_of(clock, g, b, sb, "Healing Prayers", "hit")
    assert presses[-1] >= 1.9 and f.press_block is None and sb.press_confirmed
    assert not sb.channel_broken(sb.skill("Healing Prayers") or {}, clock.now)


@pytest.mark.parametrize("blow", ["shielded", "dodge"])
def test_under_the_elf_s_magic_shield_the_channel_goes_on(clock: Clock, blow: str) -> None:
    g, b, sb = channel_book(clock, ELF_KEYS)
    shield_up(clock, g, sb)
    assert sb.shielded(clock.now)
    presses, f, _done = burst_of(clock, g, b, sb, "Sear", blow)
    assert presses[-1] >= 1.5 and f.press_block is None and sb.press_confirmed


def test_a_magic_shield_never_heard_counts_for_nothing(clock: Clock) -> None:
    g, b, sb = channel_book(clock, ELF_KEYS, hears=False)
    shield_up(clock, g, sb)
    assert not sb.shielded(clock.now)
    presses, f, _done = burst_of(clock, g, b, sb, "Sear", "dodge")
    assert presses[-1] < 0.8 and f.press_block == "again"


def test_a_magic_shield_past_its_ten_seconds_holds_no_blow_off(clock: Clock) -> None:
    g, _b, sb = channel_book(clock, ELF_KEYS)
    shield_up(clock, g, sb)
    assert sb.shielded(clock.now, 5.0) and not sb.shielded(clock.now, 11.0)
    clock.advance(10.0)
    assert not sb.shielded(clock.now)


def test_a_blow_as_the_burst_runs_out_counts_no_refusal(clock: Clock) -> None:
    g, b, sb = channel_book(clock, ELF_KEYS)
    _presses, f, done = burst_of(clock, g, b, sb, "Sear", "hit", blow_at=2.65, report=False)
    assert not done and f.refused_run == 0 and "Sear" not in sb.refused


@pytest.mark.parametrize("keys, channel", [(ELF_KEYS, "Sear"), (PRIEST_KEYS, "Divine Fire")])
def test_sent_once_a_refused_channel_holds_no_press_back(clock: Clock, keys: list[str], channel: str) -> None:
    _g, _b, sb = channel_book(clock, keys, profile={"press_burst": False})
    sb.pressed(sb.skill(channel) or {}, clock.now)
    clock.advance(0.5)                                       # (no report: the game refused it)
    assert not sb.channel_left(clock.now) and not sb.gcd_wait(clock.now)


def test_the_channel_is_waited_for_until_a_blow_breaks_it(clock: Clock) -> None:
    _g, b, sb = channel_book(clock, ELF_KEYS)
    sb.pressed(sb.skill("Sear") or {}, clock.now)
    clock.advance(0.5)
    assert sb.ready_in(clock.now) == pytest.approx(1.5 + combat.CHANNEL_SLACK - 0.5)
    sb._note_swing(swing(clock.now, result=2), ME)            # dodged: nothing broke it
    assert sb.channel_left(clock.now)
    b.hp -= 500
    assert not sb.channel_left(clock.now) and not sb.gcd_wait(clock.now)
    b.hp += 500                                                # (healed since: still broken)
    assert not sb.channel_left(clock.now)


def test_a_step_ends_the_channel_we_would_wait_for(clock: Clock) -> None:
    _g, b, sb = channel_book(clock, ELF_KEYS)
    sb.pressed(sb.skill("Sear") or {}, clock.now)
    clock.advance(0.5)
    assert sb.channel_left(clock.now)
    b.x += 1.0                                     # walking off (a zone, a boss)
    assert not sb.channel_left(clock.now) and not sb.gcd_wait(clock.now)
    b.x -= 1.0                                     # (back where it was pressed: it stays over)
    assert not sb.channel_left(clock.now)


def test_leap_gouge_keeps_its_own_wait(clock: Clock) -> None:
    _g, _b, sb = channel_book(clock, ["Blade Strike", "Leap Gouge"])
    leap = sb.skill("Leap Gouge") or {}
    assert sb.channelled(leap)                     # a blow breaks it, as any channel
    sb.pressed(leap, clock.now)
    assert not sb.channel_left(clock.now)          # ... but its wait is the leap's (fighting._leap_in)


def test_a_dead_monster_ends_the_wait_for_the_channel(clock: Clock) -> None:
    _g, _b, sb = channel_book(clock, ELF_KEYS)
    sb.target_id = -5
    sb.pressed(sb.skill("Sear") or {}, clock.now)
    assert sb.channel_left(clock.now)
    sb.forget_target(-5)
    assert not sb.channel_left(clock.now)


def test_no_free_buff_goes_while_a_channel_runs(clock: Clock) -> None:
    _g, b, sb = channel_book(clock, ["Fireball", "Sear", "Scorch"])
    sb.pressed(sb.skill("Sear") or {}, clock.now)
    clock.advance(0.3)
    me = b.me()
    assert sb.class_press(me, clock.now, (False, 0), free=True) is None     # Scorch, outside the cooldown
    b.hp -= 500                                                             # broken: it goes
    press = sb.class_press(b.me(), clock.now, (False, 0), free=True)
    assert press is not None and press[1] == "Scorch"


def test_a_freed_channel_is_no_channel_to_wait_for(clock: Clock) -> None:
    _g, _b, sb = channel_book(clock, ["Fireball", "Pyroblast"])
    assert sb.fire is not None
    sb.fire.available_to_channel_without_penalty = True
    sb.pressed(sb.skill("Pyroblast") or {}, clock.now)
    assert not sb.channel_left(clock.now)


# ---------------------------------------------------------------- the field log's "press" lines
@pytest.fixture
def presses(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The field log's lines of kind "press", as written."""
    lines: list[dict[str, Any]] = []

    def field(record: dict[str, object]) -> None:
        if record.get("kind") == "press":
            lines.append(dict(record))

    monkeypatch.setattr(applog, "field", field)
    return lines


def why(lines: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [(r["skill"], r["why"]) for r in lines]


def test_a_burst_that_casts_says_nothing(clock: Clock, presses: list[dict[str, Any]]) -> None:
    g, b, sb = channel_book(clock, ELF_KEYS)
    burst_of(clock, g, b, sb, "Sear")
    assert not presses


def test_a_burst_a_blow_broke_is_one_line(clock: Clock, presses: list[dict[str, Any]]) -> None:
    g, b, sb = channel_book(clock, ELF_KEYS)
    burst_of(clock, g, b, sb, "Sear", "hit")
    assert why(presses) == [("Sear", "cut")]


def test_a_burst_the_game_refused_is_one_line(clock: Clock, presses: list[dict[str, Any]]) -> None:
    g, b, sb = channel_book(clock, ELF_KEYS)
    burst_of(clock, g, b, sb, "Fireball", report=False)
    assert why(presses) == [("Fireball", "refused")]


def test_a_monster_dead_mid_burst_is_a_lost_target(clock: Clock, presses: list[dict[str, Any]]) -> None:
    g, b, sb = channel_book(clock, ELF_KEYS)
    sb.downed[-5] = clock.now + 10.0                    # (reported dead as the burst goes)
    burst_of(clock, g, b, sb, "Fireball", report=False)
    assert why(presses) == [("Fireball", "target")]


def test_a_page_that_would_not_turn_is_noted_not_too_often(clock: Clock, presses: list[dict[str, Any]]) -> None:
    _g, _b, sb = channel_book(clock, ELF_KEYS)
    sb.note_page("Sear")
    sb.note_page("Sear")
    assert why(presses) == [("Sear", "page")]
    clock.advance(combat.PAGE_NOTE)
    sb.note_page("Sear")
    assert len(presses) == 2


def test_a_free_cast_says_whether_it_went(clock: Clock, presses: list[dict[str, Any]]) -> None:
    g, b, sb = channel_book(clock, ["Fireball", "Scorch"])
    burst_of(clock, g, b, sb, "Scorch", report=False)
    assert [(r["skill"], r["why"], r["went"]) for r in presses] == [("Scorch", "free", False)]
