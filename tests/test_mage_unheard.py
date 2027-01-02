# pyright: reportPrivateUsage=false
"""The Mage's skills with no cast report where their sounds can't be heard either (classplay unheard:
an agent with no sound hook): pressed once, then left to their cooldown, whether the game says anything
or not. Where the sounds are heard: test_mage_shield.py."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest
import test_fighting
from conftest import ME, Bot, Clock, Game, as_bot, as_kind, as_parts

from unclefarmer.engine import classplay, combat, teleshield
from unclefarmer.engine.botparts import fighting

SILENT = ("Ice Shield", "Ice Barrier", "Cold Winter")        # (Winter Horn sends its report)
KEYS = ["Magic Sphere", "Ice Shield", "Cold Winter", "Winter Horn"]


class Silent(Game):
    """A game that casts these without a cast report, and counts every press of them."""

    def __init__(self, *a: Any, **k: Any) -> None:
        super().__init__(*a, **k)
        self.tried: dict[str, int] = {}

    def press(self, name: str) -> bool:
        if name in SILENT:
            self.tried[name] = self.tried.get(name, 0) + 1
        cast = super().press(name)
        if cast and name in SILENT:
            self.casts.pop()
        return cast


def build(clock: Clock, keys: list[str] = KEYS, gcd: float = 1.2) -> tuple[Silent, Bot, combat.SkillBook]:
    g = Silent(clock, keys, gcd=gcd)
    b = Bot(g)
    b.attackers = lambda: {-5}                         # type: ignore[method-assign]
    return g, b, combat.SkillBook(as_parts(b))


def run(clock: Clock, g: Silent, sb: combat.SkillBook, seconds: float, hp: int = 100000) -> None:
    """A fight on one monster, pressing as the bot's burst does: until the game reports the cast, or, for
    a press taken as cast, until its cooldown is over."""
    me = {"id": ME, "x": 50, "y": 50, "hp": hp, "maxhp": 100000}
    mob = {"id": -5, "x": 54.0, "y": 50.0, "hp": 10**8, "maxhp": 10**8, "name": "Wolf", "kind": "monster", "side": 1}
    snap = {"self": me, "entities": [me, mob]}
    end = clock.now + seconds
    while clock.now < end:
        r = sb.pick(snap, mob, burst=True)
        if isinstance(r, tuple):
            until = sb.press_until(r[1])
            began = clock.now
            if until is not None:
                while True:
                    last = clock.now >= until
                    g.press(r[1])
                    if last:
                        break
                    clock.advance(0.05)
            else:
                while clock.now - began < sb.burst_time(r[1]):
                    if g.press(r[1]):
                        break
                    clock.advance(0.05)
                else:
                    sb.refuse(r[1], clock.now)
                while g.casts and clock.now * 1000 < g.casts[-1]["t"]:
                    clock.advance(0.05)
            sb.read_casts(ME)
        clock.advance(0.05)


def test_the_mage_s_possibly_silent_buffs(clock: Clock) -> None:
    play = classplay.of("Mage")
    assert play.unheard == ("Ice Shield", "Ice Barrier", "Cold Winter", "Blizzard")
    assert set(play.unheard) <= set(play.sounds)
    assert "Winter Horn" not in play.unheard and "Winter Horn" not in play.sounds
    assert all(classplay.of(n).unheard == () for n in classplay.PLAYS if n != "Mage")


@pytest.mark.parametrize("hp, shields", [(100000, 2), (30000, 2)])
def test_a_silent_buff_is_pressed_once_a_cooldown(clock: Clock, hp: int, shields: int) -> None:
    """A minute of a fight: not one burst after another for a report that never comes (under 50% HP it
    was Ice Shield's every 5 s, 12 bursts a minute), and Cold Winter every 30 s, not every 20."""
    g, _b, sb = build(clock)
    run(clock, g, sb, 59.0, hp)
    assert g.log.count("Ice Shield") == shields and g.log.count("Cold Winter") == 2, g.log
    assert g.log.count("Winter Horn") == 1
    # (a few more presses than casts: those made just before the global cooldown ended)
    assert g.tried.get("Ice Shield", 0) <= shields * 12 and g.tried["Cold Winter"] == 2
    assert not sb.refused
    # and they cost no attack their turn
    assert g.log.count("Magic Sphere") >= 36, g.log        # (one global cooldown of about 1.4 s each)


@pytest.mark.parametrize("gcd", [1.0, 1.2, 1.5])
def test_the_silent_shield_goes_off_though_picked_a_moment_early(clock: Clock, gcd: float) -> None:
    g, _b, sb = build(clock, ["Magic Sphere", "Ice Shield"], gcd)
    run(clock, g, sb, 8.0, 100000)          # (the global cooldown is measured)
    sb.used.pop("Ice Shield", None)
    g.last.pop("Ice Shield", None)
    before = g.log.count("Ice Shield")
    run(clock, g, sb, 6.0, 30000)
    assert g.log.count("Ice Shield") == before + 1, g.log


def test_a_report_after_all_is_taken_as_any_cast(clock: Clock) -> None:
    g, _b, sb = build(clock, ["Magic Sphere", "Cold Winter"])
    g.press("Cold Winter")                  # (the game reports this one: plain Game.press)
    g.casts.append({"t": int((clock.now + 0.2) * 1000), "caster": ME, "skill": "Level 1 Cold Winter", "hits": []})
    sb.pressed(sb.skill("Cold Winter") or {}, clock.now)
    assert "Cold Winter" not in sb.pending and sb.used["Cold Winter"] == clock.now
    clock.advance(1.0)
    sb.read_casts(ME)
    assert sb.used["Cold Winter"] > clock.now - 1.0


@pytest.mark.parametrize("left, presses", [(0.0, 1), (0.4, 9)])
def test_the_burst_of_a_trusted_press_ends_with_the_global_cooldown(clock: Clock, left: float,
                                                                   presses: int) -> None:
    """Never a burst waiting for a report: one press, or as many as fill what is left of the cooldown."""
    b = test_fighting.Bot()
    sb = test_fighting.Pick()
    until = clock.now + left
    sb.press_until = lambda name: until                 # type: ignore[attr-defined]
    b.skillbook = as_kind(combat.SkillBook, sb)
    b.stop_event = test_fighting.WaitEvent(cast(Any, clock))
    b.burst_skill = "Ice Shield"
    assert b.burst("j", ME, longest=1.2) is True
    assert presses - 1 <= len(b.link.sent) <= presses + 1 and clock.now >= until


@pytest.mark.parametrize("left, later", [(0.0, 1), (0.4, 2)])
def test_a_shot_on_the_way_presses_a_trusted_shield_on_until_its_cooldown_ends(clock: Clock, left: float,
                                                                              later: int) -> None:
    _g, _b, sb = build(clock)
    sb.trusted = ("Ice Shield", clock.now + left)
    b = test_fighting.Bot()
    walk: Any = fighting._OnTheWay.__new__(fighting._OnTheWay)
    walk.b, walk.f = b, SimpleNamespace(snap={"self": {"id": ME}}, refused_run=0)
    walk.trying, walk.pressed_at = ("j", "Ice Shield", clock.now), clock.now
    for _look in range(20):
        if not walk.trying:
            break
        clock.advance(0.25)
        walk.press_again(sb, *walk.trying, clock.now)
    assert not walk.trying and len(b.keys_pressed) == later and not sb.refused


def test_an_old_agent_keeps_pressing_as_before(clock: Clock) -> None:
    g = Silent(clock, KEYS, version=8)
    b = Bot(g)
    sb = combat.SkillBook(as_parts(b))
    assert not sb.unheard("Ice Shield")


class Refusing(Silent):
    """Refuses every skill while we are stunned (speed 0), and the Mage's shield while we are silenced."""

    stunned_until = 0.0
    silenced_until = 0.0
    hp = 40000

    def __init__(self, *a: Any, **k: Any) -> None:
        super().__init__(*a, **k)
        self.shield_at: list[float] = []

    def press(self, name: str) -> bool:
        now = self.clock.now
        if now < self.stunned_until or (name == "Ice Shield" and now < self.silenced_until):
            return False
        cast_now = super().press(name)
        if cast_now and name == "Ice Shield":
            self.shield_at.append(now)
        return cast_now

    def me(self) -> dict[str, Any]:
        return {"id": ME, "x": 50, "y": 50, "hp": self.hp, "maxhp": 100000,
                "speed": 0 if self.clock.now < self.stunned_until else 3960}


def refusing(clock: Clock, keys: list[str] | None = None, hp: int = 40000) -> tuple[Refusing, Bot, combat.SkillBook]:
    g = Refusing(clock, keys or ["Magic Sphere", "Ice Shield"], gcd=1.2)
    g.hp = hp
    b = Bot(g)
    b.attackers = lambda: {-5}                         # type: ignore[method-assign]
    b.me = g.me                                        # type: ignore[attr-defined]
    return g, b, combat.SkillBook(as_parts(b))


@pytest.mark.parametrize("hp", [40000, 100000])
def test_a_shield_pressed_while_stunned_is_not_taken_as_cast(clock: Clock, hp: int) -> None:
    """The game refuses a stunned character's skill and says nothing: it goes up soon after the stun,
    not a whole cooldown later."""
    g, _b, sb = refusing(clock, hp=hp)
    start = clock.now
    g.stunned_until = start + 3.0
    run(clock, g, sb, 12.0, hp)
    assert g.shield_at and g.shield_at[0] - start < 7.0, (g.shield_at, start)


def test_a_shield_refused_without_a_word_goes_again_while_our_hp_falls(clock: Clock) -> None:
    g, _b, sb = refusing(clock)                        # (silenced: our speed says nothing)
    start = clock.now
    g.silenced_until = start + 3.0
    run(clock, g, sb, 4.0, 40000)
    assert not g.shield_at and sb.used["Ice Shield"] > 0
    g.hp = 30000
    run(clock, g, sb, 4.0, 30000)
    assert g.shield_at and g.shield_at[0] - start < 7.0, (g.shield_at, start)


def test_a_shield_on_us_is_not_pressed_again_while_our_hp_holds(clock: Clock) -> None:
    g, _b, sb = refusing(clock)
    run(clock, g, sb, 20.0, 40000)
    assert len(g.shield_at) == 1 and g.tried["Ice Shield"] <= 12, (g.shield_at, g.tried)


def test_before_a_teleport_a_shield_never_heard_of_is_pressed_again(clock: Clock) -> None:
    g, b, sb = refusing(clock, ["Magic Sphere", "Ice Shield"])
    clock.advance(30.0)
    sb.pressed(sb.skill("Ice Shield") or {}, clock.now)
    assert teleshield._shield(as_bot(b), sb, "Ice Shield")[0] == teleshield.UP
    clock.advance(combat.TRUST_RETRY)
    assert teleshield._shield(as_bot(b), sb, "Ice Shield")[0] == teleshield.READY
    g.casts.append({"t": int(clock.now * 1000), "caster": ME, "skill": "Level 3 Ice Shield", "hits": []})
    assert teleshield._shield(as_bot(b), sb, "Ice Shield")[0] == teleshield.UP     # it does say it


def test_a_shield_in_doubt_does_not_hold_back_the_last_one(clock: Clock) -> None:
    """Under 25% HP Ice Barrier, surely ready, goes before an Ice Shield that is probably still cooling."""
    g, _b, sb = refusing(clock, ["Magic Sphere", "Ice Shield", "Ice Barrier"])
    clock.advance(30.0)
    sb.pressed(sb.skill("Ice Shield") or {}, clock.now, repeated=True)
    clock.advance(combat.TRUST_RETRY)
    g.hp = 20000
    got = sb.emergency(g.me(), clock.now, fighting=True)
    assert got is not None and got[1] == "Ice Barrier"


def test_a_silent_barrier_is_pressed_once_in_its_30_seconds(clock: Clock) -> None:
    g, _b, sb = refusing(clock, ["Magic Sphere", "Ice Barrier"], hp=20000)
    run(clock, g, sb, 28.0, 20000)
    # (the presses, not the casts: the game refuses every one more in its 30 seconds)
    assert g.log.count("Ice Barrier") == 1 and g.tried["Ice Barrier"] == 1, (g.tried, g.log)


def test_once_the_game_reports_a_cast_it_is_waited_for_as_any(clock: Clock) -> None:
    _g, _b, sb = refusing(clock)
    clock.advance(30.0)
    shield = sb.skill("Ice Shield") or {}
    sb._fold_cast({"t": int(clock.now * 1000) - 60000, "caster": ME, "skill": "Level 3 Ice Shield", "hits": []}, ME)
    assert not sb.unheard("Ice Shield")
    sb.used.pop("Ice Shield")
    sb.pressed(shield, clock.now, repeated=True)
    assert "Ice Shield" in sb.pending and "Ice Shield" not in sb.used and sb.press_until("Ice Shield") is None


def test_a_single_press_waits_for_the_global_cooldown_to_be_surely_over(clock: Clock) -> None:
    """Not yet measured, it may be the longest one: one press sent at 1.1 s would be refused unheard."""
    g, _b, sb = refusing(clock, hp=20000)
    clock.advance(30.0)
    sb.last_cast, sb.press_confirmed = clock.now - 1.1, True
    me = g.me()
    assert not sb.gcd_wait(clock.now)
    assert sb.emergency(me, clock.now, fighting=True) is None
    assert sb.class_press(me, clock.now, (True, 0)) is None and not sb.buff_tried
    clock.advance(0.4)
    got = sb.emergency(me, clock.now, fighting=True)
    assert got is not None and got[1] == "Ice Shield" and sb.used["Ice Shield"] == clock.now


def test_without_the_magic_for_it_a_press_is_not_taken_as_cast(clock: Clock) -> None:
    _g, b, sb = refusing(clock)
    clock.advance(30.0)
    b.heal_magic = (100.0, 20000.0)                    # type: ignore[attr-defined]  # (the shield costs 2%: 400)
    sb.pressed(sb.skill("Ice Shield") or {}, clock.now, repeated=True)
    assert "Ice Shield" in sb.pending and "Ice Shield" not in sb.used
