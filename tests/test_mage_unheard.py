# pyright: reportPrivateUsage=false
"""The Mage's buffs whose cast the game may not report (classplay unheard): pressed once, then left to
their cooldown, whether the game says anything or not."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest
import test_fighting
from conftest import ME, Bot, Clock, Game, as_kind, as_parts

from unclefarmer.engine import classplay, combat
from unclefarmer.engine.botparts import fighting

SILENT = ("Ice Shield", "Cold Winter", "Winter Horn")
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
    assert play.unheard == SILENT and not set(play.unheard) & set(play.sounds)
    assert all(classplay.of(n).unheard == () for n in classplay.PLAYS if n != "Mage")


@pytest.mark.parametrize("hp, shields", [(100000, 0), (30000, 2)])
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
