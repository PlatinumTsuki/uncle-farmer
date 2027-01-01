"""Skills that share a cooldown go by the longest of the group. Furious Recovery's text gives no
cooldown, only "share CD with Ignore the Pain": the bot pressed it 0.3 s after Ignore the Pain (or
after itself), into a cooldown that still ran, and insisted on a refused press instead of attacking."""
from __future__ import annotations

from typing import Any

import pytest
from conftest import ME, Bot, Clock, Game, as_parts

from unclefarmer.engine import combat

PAIN, RECOVERY = "Ignore the Pain", "Furious Recovery"
KIT = ["Valiant Strike", PAIN, RECOVERY]


class Struck(Bot):
    """A monster strikes at us: the emergency shields go up."""

    def attackers(self) -> set[int]:
        return {-5}


def book(clock: Clock, skills: list[str], version: int = 28) -> combat.SkillBook:
    return combat.SkillBook(as_parts(Struck(Game(clock, skills, version=version))))


def got(sb: combat.SkillBook, name: str) -> dict[str, Any]:
    x = sb.skill(name)
    assert x is not None
    return x


def cast(clock: Clock, sb: combat.SkillBook, name: str) -> float:
    """Press the skill and let the game report its cast; the time it was cast."""
    sb.pressed(got(sb, name), clock.now)
    t = clock.now + 0.2
    g = sb.b.a
    assert isinstance(g, Game)
    g.casts.append({"t": int(t * 1000), "caster": ME, "seq": len(g.casts) + 1, "skill": "Level 1 " + name,
                    "hits": []})
    clock.advance(0.3)
    sb.read_casts(ME)
    assert sb.cast_since(name, t - 0.01)
    return t


def test_only_furious_recovery_takes_another_skills_cooldown(clock: Clock) -> None:
    sb = book(clock, KIT)
    changed = {x["name"]: sb.full_cd(x) for row in combat.knowledge().values() for x in row
               if sb.full_cd(x) != float(x.get("cd") or 0.0)}
    assert changed == {RECOVERY: 60.0}
    assert set(combat.shared_cooldowns()) == {PAIN, "Kidney Strike", "Viper Sting"}
    assert combat.shared_cooldowns()["Kidney Strike"] == 30.0
    assert combat.shared_cooldowns()["Viper Sting"] == 120.0


@pytest.mark.parametrize("first", [PAIN, RECOVERY])
def test_after_either_of_the_two_both_wait_the_long_cooldown(clock: Clock, first: str) -> None:
    sb = book(clock, KIT)
    t = cast(clock, sb, first)
    for name in (PAIN, RECOVERY):
        assert not sb.ready(got(sb, name), t + 2)
        assert not sb.ready(got(sb, name), t + 59)
        assert not sb.ready_by(name, t + 59)
        assert sb.ready(got(sb, name), t + 61)
    assert sb.ready(got(sb, "Valiant Strike"), t + 2)


def test_furious_recovery_alone_on_the_keys_waits_it_too(clock: Clock) -> None:
    sb = book(clock, ["Valiant Strike", RECOVERY])
    t = cast(clock, sb, RECOVERY)
    assert not sb.ready(got(sb, RECOVERY), t + 30)
    assert sb.ready(got(sb, RECOVERY), t + 61)


def test_an_agent_without_cast_reports_counts_the_press(clock: Clock) -> None:
    sb = book(clock, KIT, version=8)
    assert not sb.confirm
    sb.pressed(got(sb, PAIN), clock.now)
    assert not sb.ready(got(sb, RECOVERY), clock.now + 30)
    assert sb.ready(got(sb, RECOVERY), clock.now + 61)


def test_in_trouble_the_one_in_the_others_cooldown_is_not_pressed(clock: Clock) -> None:
    sb = book(clock, KIT)
    low = {"id": ME, "x": 50, "y": 50, "hp": 30000, "maxhp": 100000}
    first = sb.emergency(low, clock.now, fighting=True)
    assert first is not None and first[1] == PAIN        # both up: the stronger one, as before
    cast(clock, sb, PAIN)
    clock.advance(3)
    assert sb.emergency(low, clock.now, fighting=True) is None
    clock.advance(60)
    again = sb.emergency(low, clock.now, fighting=True)
    assert again is not None and again[1] == PAIN


def test_a_press_the_game_never_cast_holds_neither(clock: Clock) -> None:
    """A stun or a silence: no report, so no cooldown is started for the two."""
    sb = book(clock, KIT)
    sb.pressed(got(sb, PAIN), clock.now)
    clock.advance(combat.PENDING_CAST_WINDOW + 0.1)
    sb.read_casts(ME)
    assert sb.ready(got(sb, PAIN), clock.now)
    assert sb.ready(got(sb, RECOVERY), clock.now)


def test_a_skill_of_no_shared_group_keeps_its_own_cooldown(clock: Clock) -> None:
    sb = book(clock, KIT)
    assert sb.full_cd({"name": "Bob's Strike"}) == 0.0
    assert sb.full_cd({"name": "Bob's Strike", "cd": 12}) == 12.0
