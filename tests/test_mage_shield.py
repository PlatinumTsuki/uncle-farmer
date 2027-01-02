# pyright: reportPrivateUsage=false
"""The Mage as measured in game: the skills heard by their sounds, Ice Shield raised at the first strike
so that Ice Arrow goes under the blows, Ice Barrier's 30 seconds, the arrow that opens on an untouched
monster, the spikes an Ice Lance uses up, Blizzard's range and what its ice does to a freeze."""
from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import pytest
from conftest import ME, Clock, as_parts, fight
from test_classplay import SoundGame, StruckBot
from test_fighting import Bot as FightBot
from test_fighting import Link, monster
from test_fighting import profile as fight_profile

from unclefarmer.engine import classplay, combat, xpcard
from unclefarmer.engine.botparts import fighting

COLD, BARRIER, SHIELD, RETRACT, BLIZZARD = 12530, 12531, 12532, 12550, 12481
SOUNDS = {"Cold Winter": COLD, "Ice Barrier": BARRIER, "Ice Shield": SHIELD, "Retract the Barrier": RETRACT,
          "Blizzard": BLIZZARD}


class MageGame(SoundGame):
    """The pretend game, whose silent skills play their sound and send no report: ours at no place,
    Blizzard's where it lands."""

    def __init__(self, clock: Clock, skills: list[str], talents: Sequence[str] = (), hears: bool = True) -> None:
        super().__init__(clock, skills, hears=hears)
        self.talents = list(talents)
        self.muted = False                  # the game casts, and no sound reaches us

    def press(self, name: str) -> bool:
        cast = super().press(name)
        if cast and name in SOUNDS:
            self.casts.pop()
            if not self.muted:
                x, y = (62.0, 50.0) if name == "Blizzard" else (0.0, 0.0)
                self.sound(self.last[name], SOUNDS[name], x, y)
        return cast


class MageBot(StruckBot):
    """The stand-in bot with an HP of its own."""

    hp = 100000

    def me(self) -> dict[str, Any]:
        return {"id": ME, "x": 50.0, "y": 50.0, "hp": self.hp, "maxhp": 100000}


def book(clock: Clock, keys: list[str], talents: Sequence[str] = (), profile: dict[str, Any] | None = None,
         striking: int = 0, hears: bool = True) -> tuple[MageGame, MageBot, combat.SkillBook]:
    g = MageGame(clock, keys, talents, hears=hears)
    b = MageBot(g, profile, striking)
    return g, b, combat.SkillBook(as_parts(b))


def cast(clock: Clock, g: MageGame, sb: combat.SkillBook, name: str, *, refused: bool = False) -> None:
    """The bot presses name and hears of it."""
    sb.pressed(sb.skill(name) or {}, clock.now, repeated=True)
    if not refused:
        assert g.press(name), name
    clock.advance(0.5)
    sb.read_casts(ME)


def swing(t: float, caster: int = -9) -> dict[str, Any]:
    return {"t": int(t * 1000), "caster": caster, "skill": "Bite", "hits": [[ME, 3, 500]], "targets": [[ME, 90000]]}


def ours(t: float, skill: str, struck: list[int], result: int = 3) -> dict[str, Any]:
    return {"t": int(t * 1000), "caster": ME, "skill": skill, "hits": [[m, result, 900] for m in struck],
            "targets": [[m, 40000] for m in struck]}


def usable(clock: Clock, sb: combat.SkillBook) -> set[str]:
    return {s["name"] for s in sb._usable(sb.page(), False, clock.now)[0]}


def mob(dist: float = 12.0, hp: int = 70000, top: int = 70000, mid: int = -5) -> dict[str, Any]:
    return {"id": mid, "x": 50.0 + dist, "y": 50.0, "hp": hp, "maxhp": top, "name": "Wolf", "kind": "monster",
            "side": 1}


def picked(sb: combat.SkillBook, b: MageBot, target: dict[str, Any], *others: dict[str, Any]) -> str | None:
    got = sb.pick({"self": b.me(), "entities": [b.me(), target, *others]}, target, burst=True)
    return got[1] if isinstance(got, tuple) else None


# ---------------------------------------------------------------- the sounds
def test_the_mage_s_silent_skills_are_heard_and_winter_horn_is_not_one() -> None:
    play = classplay.of("Mage")
    assert play.sounds == SOUNDS and play.placed == ("Blizzard",) and "Winter Horn" not in play.sounds
    assert all(classplay.of(n).placed == () for n in classplay.PLAYS if n != "Mage")


@pytest.mark.parametrize("name", ["Cold Winter", "Ice Barrier", "Ice Shield", "Blizzard"])
def test_a_silent_skill_is_confirmed_by_its_sound(clock: Clock, name: str) -> None:
    g, _b, sb = book(clock, ["Magic Sphere", name])
    assert sb.silent(name) and not sb.unheard(name)
    sb.pressed(sb.skill(name) or {}, clock.now)
    assert name in sb.pending and name not in sb.used          # not taken on trust: its sound tells
    assert g.press(name)
    clock.advance(0.5)
    sb.read_casts(ME)
    assert name not in sb.pending and sb.cast_since(name, clock.now - 1.0)


@pytest.mark.parametrize("name", ["Ice Shield", "Cold Winter", "Blizzard"])
def test_a_sound_not_heard_confirms_nothing(clock: Clock, name: str) -> None:
    g, _b, sb = book(clock, ["Magic Sphere", name])
    g.muted = True
    cast(clock, g, sb, name)
    assert name not in sb.used and sb.ice is not None and not sb.ice.shielded(clock.now)


def test_another_mage_s_shield_is_played_where_they_stand_and_is_not_ours(clock: Clock) -> None:
    g, _b, sb = book(clock, ["Magic Sphere", "Ice Shield"])
    sb.pressed(sb.skill("Ice Shield") or {}, clock.now)
    g.sound(clock.now + 0.1, SHIELD, 53.0, 48.0)                # theirs, beside us
    clock.advance(0.5)
    sb.read_casts(ME)
    assert "Ice Shield" in sb.pending and sb.ice is not None and not sb.ice.shielded(clock.now)


def test_a_sound_with_no_press_of_ours_is_nothing(clock: Clock) -> None:
    g, _b, sb = book(clock, ["Magic Sphere", "Ice Shield", "Blizzard"])
    g.sound(clock.now + 0.1, SHIELD)
    g.sound(clock.now + 0.1, BLIZZARD, 62.0, 50.0)
    clock.advance(0.5)
    sb.read_casts(ME)
    assert "Ice Shield" not in sb.used and "Blizzard" not in sb.used
    assert sb.ice is not None and not sb.ice.shielded(clock.now) and sb.ice.rain_until == 0.0


def test_winter_horn_waits_for_its_report(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Magic Sphere", "Winter Horn"], hears=False)
    assert not sb.unheard("Winter Horn")
    sb.pressed(sb.skill("Winter Horn") or {}, clock.now, repeated=True)
    assert "Winter Horn" in sb.pending and "Winter Horn" not in sb.used


@pytest.mark.parametrize("name", ["Ice Shield", "Cold Winter", "Blizzard"])
def test_where_sounds_can_t_be_heard_a_press_is_trusted(clock: Clock, name: str) -> None:
    _g, _b, sb = book(clock, ["Magic Sphere", name], hears=False)
    assert sb.unheard(name) and not sb.unconfirmable(name)
    sb.pressed(sb.skill(name) or {}, clock.now, repeated=True)
    assert sb.used[name] == clock.now


# ---------------------------------------------------------------- Ice Shield and the arrow
ARROW_KEYS = ["Magic Sphere", "Ice Lance", "Ice Arrow", "Ice Shield"]


def shielded(clock: Clock, keys: list[str] = ARROW_KEYS, hears: bool = True) -> tuple[MageGame, MageBot,
                                                                                     combat.SkillBook]:
    """A monster that just struck us, and our shield up."""
    g, b, sb = book(clock, keys, hears=hears)
    clock.advance(30.0)
    cast(clock, g, sb, "Ice Shield")
    sb._note_swing(swing(clock.now - 0.1), ME)
    return g, b, sb


def test_the_arrow_goes_under_the_blows_only_while_the_shield_holds(clock: Clock) -> None:
    g, _b, sb = book(clock, ARROW_KEYS)
    clock.advance(30.0)
    sb._note_swing(swing(clock.now - 0.1), ME)            # it has just swung: no arrow even so
    assert "Ice Arrow" not in usable(clock, sb)
    cast(clock, g, sb, "Ice Shield")
    assert "Ice Arrow" in usable(clock, sb)
    assert sb.channel_safe({"cast": 1.5}, clock.now)


def test_hp_lost_since_the_shield_went_up_means_it_is_used_up(clock: Clock) -> None:
    _g, b, sb = shielded(clock)
    assert "Ice Arrow" in usable(clock, sb)
    b.hp = 99000
    assert "Ice Arrow" not in usable(clock, sb)
    b.hp = 100000                                          # healed: the shield doesn't come back
    assert "Ice Arrow" not in usable(clock, sb)


def test_hp_healed_and_lost_again_is_a_loss(clock: Clock) -> None:
    g, b, sb = book(clock, ARROW_KEYS)
    b.hp = 80000
    clock.advance(30.0)
    cast(clock, g, sb, "Ice Shield")
    b.hp = 100000                                          # a potion
    assert sb.ice is not None and sb.ice.shielded(clock.now)
    b.hp = 95000                                           # still over the HP it went up at
    assert not sb.ice.shielded(clock.now)


def test_every_pick_looks_at_our_hp(clock: Clock) -> None:
    _g, b, sb = shielded(clock)
    sb.swings.clear()
    b.hp = 90000
    picked(sb, b, mob())                                   # no monster swings: nothing else asks the shield
    b.hp = 100000
    assert sb.ice is not None and not sb.ice.shielded(clock.now)


def test_the_shield_is_not_counted_on_past_its_time(clock: Clock) -> None:
    _g, _b, sb = shielded(clock)
    clock.advance(29.0)                                    # it ends inside an arrow started now
    sb._note_swing(swing(clock.now - 0.1), ME)
    assert "Ice Arrow" not in usable(clock, sb)


def test_another_map_and_the_shield_is_not_counted_on(clock: Clock) -> None:
    _g, _b, sb = shielded(clock)
    sb.forget_the_map()
    sb._note_swing(swing(clock.now - 0.1), ME)
    assert "Ice Arrow" not in usable(clock, sb)


def test_a_shield_taken_on_trust_is_not_counted_on(clock: Clock) -> None:
    _g, _b, sb = book(clock, ARROW_KEYS, hears=False)
    clock.advance(30.0)
    sb.pressed(sb.skill("Ice Shield") or {}, clock.now, repeated=True)
    sb._note_swing(swing(clock.now - 0.1), ME)
    assert sb.used["Ice Shield"] == clock.now and "Ice Arrow" not in usable(clock, sb)


def test_no_shield_on_our_keys_and_never_the_arrow_under_the_blows(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Magic Sphere", "Ice Lance", "Ice Arrow"])
    clock.advance(30.0)
    sb._note_swing(swing(clock.now - 0.05), ME)
    assert "Ice Arrow" not in usable(clock, sb)
    sb.swings.clear()
    assert "Ice Arrow" in usable(clock, sb)


def test_the_player_s_never_keeps_the_shield_down(clock: Clock) -> None:
    _g, b, sb = book(clock, ARROW_KEYS, profile={"skill_use": {"Ice Shield": "never"}}, striking=1)
    clock.advance(30.0)
    assert sb.class_press(b.me(), clock.now, (False, 1)) is None


def test_the_arrow_opens_with_no_shield_and_the_first_strike_raises_it(clock: Clock) -> None:
    _g, b, sb = book(clock, ARROW_KEYS)
    clock.advance(30.0)
    assert picked(sb, b, mob()) == "Ice Arrow"             # nothing strikes us: no shield spent
    _g, b, sb = book(clock, ARROW_KEYS, striking=1)
    clock.advance(30.0)
    sb._note_swing(swing(clock.now - 0.1), ME)
    assert picked(sb, b, mob(4.0)) == "Ice Shield"


def test_a_first_strike_during_the_arrow_raises_the_shield_once_its_channel_is_over(clock: Clock) -> None:
    _g, b, sb = book(clock, ARROW_KEYS)
    clock.advance(30.0)
    assert picked(sb, b, mob()) == "Ice Arrow"
    clock.advance(0.5)
    b.striking = 1
    sb._note_swing(swing(clock.now - 0.05), ME)
    assert picked(sb, b, mob(4.0)) is None                 # no HP lost: the arrow goes on, nothing over it
    b.hp = 99000                                           # the blow broke it
    assert picked(sb, b, mob(4.0)) == "Ice Shield"


@pytest.mark.parametrize("where", ["a dungeon run", "a dungeon's map"])
def test_the_shield_goes_up_in_a_dungeon_too(clock: Clock, monkeypatch: pytest.MonkeyPatch, where: str) -> None:
    _g, b, sb = book(clock, ARROW_KEYS, striking=1)
    clock.advance(30.0)
    if where == "a dungeon run":
        b.in_instance = True                                    # type: ignore[attr-defined]
    else:
        b.map_id = lambda: 5000                                 # type: ignore[attr-defined]

        def this_dungeon(mid: int | None) -> bool:
            return mid == 5000
        monkeypatch.setattr(xpcard, "dungeon_map", this_dungeon)
    got = sb.class_press(b.me(), clock.now, (False, 1))
    assert got is not None and got[1] == "Ice Shield"


def test_ice_barrier_is_not_asked_again_in_its_30_seconds(clock: Clock) -> None:
    """Its text: Hypothermia, no Ice Barrier again for 30 seconds."""
    g, b, sb = book(clock, ["Magic Sphere", "Ice Barrier"], striking=1)
    assert (sb.skill("Ice Barrier") or {}).get("cd") == 30
    clock.advance(30.0)
    b.hp = 20000
    got = sb.emergency(b.me(), clock.now, fighting=True)
    assert got is not None and got[1] == "Ice Barrier"
    assert g.press("Ice Barrier")
    clock.advance(0.5)
    sb.read_casts(ME)
    for _look in range(5):                                 # in the barrier, then out of it, HP still low
        clock.advance(5.0)
        sb.read_casts(ME)
        assert sb.emergency(b.me(), clock.now, fighting=True) is None
    clock.advance(6.0)
    got = sb.emergency(b.me(), clock.now, fighting=True)
    assert got is not None and got[1] == "Ice Barrier"


def test_no_frost_nova_for_an_arrow_the_shield_protects(clock: Clock) -> None:
    g, b, sb = book(clock, [*ARROW_KEYS, "Frost Nova"])
    clock.advance(30.0)
    sb.used["Ice Lance"] = clock.now - 3.0
    near = [mob(4.0, mid=-6), mob(5.0, mid=-7)]
    for e in near:
        sb._note_swing(swing(clock.now - 0.1, e["id"]), ME)
    assert sb.ice is not None

    def room() -> str | None:
        v = combat._PickView(sb, {"self": b.me(), "entities": [b.me(), *near]}, near[0],
                             sb._usable(sb.page(), False, clock.now)[0], sb.page(), clock.now)
        assert sb.ice is not None
        got = sb.ice.room(v)
        return got["name"] if got else None
    assert room() == "Frost Nova"
    sb.used.pop("Ice Shield", None)
    cast(clock, g, sb, "Ice Shield")
    for e in near:
        sb._note_swing(swing(clock.now - 0.05, e["id"]), ME)
    assert room() is None


# ---------------------------------------------------------------- the opener
OPEN_KEYS = ["Magic Sphere", "Ice Lance", "Ice Arrow"]


@pytest.mark.parametrize("keys, dist", [(OPEN_KEYS, 12.0), ([*OPEN_KEYS, "Ice Storm"], 18.0)])
def test_an_untouched_monster_far_off_is_opened_with_the_arrow_then_the_lance(clock: Clock, keys: list[str],
                                                                              dist: float) -> None:
    g, _b, _sb = fight(clock, keys, [], 4.5, dist=dist)
    assert [n.rstrip("*") for n in g.log][:2] == ["Ice Arrow", "Ice Lance"], g.log


def test_the_opener_doesnt_wait_for_the_lance(clock: Clock) -> None:
    _g, b, sb = book(clock, OPEN_KEYS)
    clock.advance(30.0)
    sb.used["Ice Lance"] = clock.now - 0.5                  # 5.5 s to go
    assert picked(sb, b, mob()) == "Ice Arrow"


@pytest.mark.parametrize("what, expected", [
    ("close", "Ice Lance"), ("struck by another", "Ice Lance"), ("hurt by someone", "Ice Lance"),
    ("ours landed on it", "Ice Lance"), ("no magic for the arrow", "Magic Sphere"),
])
def test_no_opener_but_on_an_untouched_monster_far_off_in_peace(clock: Clock, what: str, expected: str) -> None:
    _g, b, sb = book(clock, OPEN_KEYS, striking=1 if what == "struck by another" else 0)
    clock.advance(30.0)
    target = mob(4.0 if what == "close" else 12.0, hp=50000 if what == "hurt by someone" else 70000)
    if what == "ours landed on it":
        sb._fold_cast(ours(clock.now - 2.0, "Magic Sphere", [-5]), ME)
    if what == "no magic for the arrow":
        sb.used["Ice Lance"] = clock.now
        b.heal_magic = (500.0, 20000.0)                     # type: ignore[attr-defined]  # (the arrow costs 800)
    assert picked(sb, b, target) == expected


def test_a_new_monster_with_a_dead_one_s_id_is_opened_on(clock: Clock) -> None:
    _g, b, sb = book(clock, OPEN_KEYS)
    clock.advance(30.0)
    sb._fold_cast(ours(clock.now - 3.0, "Magic Sphere", [-5]), ME)
    sb._note_downed([[-5, 0]], clock.now - 2.0)
    assert picked(sb, b, mob()) == "Ice Arrow"


@pytest.mark.parametrize("keys, profile", [
    (["Magic Sphere", "Ice Arrow"], None),
    (OPEN_KEYS, {"skill_use": {"Ice Arrow": "never"}}),
    (OPEN_KEYS, {"skill_use": {"Ice Lance": "never"}}),
    (OPEN_KEYS, {"use_combos": False}),
])
def test_no_opener_without_the_arrow_the_lance_or_the_combos(clock: Clock, keys: list[str],
                                                            profile: dict[str, Any] | None) -> None:
    _g, b, sb = book(clock, keys, profile=profile)
    clock.advance(30.0)
    assert picked(sb, b, mob()) != "Ice Arrow"


def test_a_pack_still_gets_the_area_skill(clock: Clock) -> None:
    _g, b, sb = book(clock, [*OPEN_KEYS, "Ice Storm"])
    clock.advance(30.0)
    assert picked(sb, b, mob(), *(mob(12.0 + i, mid=-6 - i) for i in range(3))) == "Ice Storm"


@pytest.mark.parametrize("talents, lance_ago, expected", [
    ((), None, "Ice Lance"), ((), 1.0, "Magic Sphere"),
    (("Ice Finger",), None, "Ice Lance"), (("Ice Finger",), 1.0, "Ice Arrow"),
])
def test_at_five_spikes_the_lance_opens_and_the_arrow_only_to_condense(clock: Clock, talents: tuple[str, ...],
                                                                       lance_ago: float | None,
                                                                       expected: str) -> None:
    _g, b, sb = book(clock, OPEN_KEYS, talents)
    clock.advance(30.0)
    assert sb.ice is not None
    sb.ice.read(5)
    if lance_ago is not None:
        sb.used["Ice Lance"] = clock.now - lance_ago
    assert picked(sb, b, mob()) == expected


def test_with_ice_finger_the_jet_still_goes_first(clock: Clock) -> None:
    _g, b, sb = book(clock, [*OPEN_KEYS, "Aqua Jet"], ["Ice Finger"])
    clock.advance(30.0)
    assert picked(sb, b, mob()) == "Aqua Jet"


# ---------------------------------------------------------------- the spikes
def test_an_ice_lance_uses_up_the_spikes(clock: Clock) -> None:
    _g, _b, sb = book(clock, OPEN_KEYS)
    assert sb.ice is not None
    t = clock.now
    for n in range(6):
        sb._fold_cast(ours(t + n, "Ice Arrow", [-5]), ME)
    assert sb.ice._spikes() == 5 and sb.uses_points()
    sb._fold_cast(ours(t + 7, "Ice Lance", [-5]), ME)
    assert sb.ice._spikes() == 0 and not sb.uses_points()


def test_an_arrow_dodged_builds_no_spike(clock: Clock) -> None:
    _g, _b, sb = book(clock, OPEN_KEYS)
    sb._fold_cast(ours(clock.now, "Ice Arrow", [-5], result=2), ME)
    assert sb.ice is not None and sb.ice._spikes() == 0


# ---------------------------------------------------------------- Blizzard
def test_blizzard_goes_up_to_16_yards(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Magic Sphere", "Blizzard"])
    rain = sb.skill("Blizzard") or {}
    assert sb.reaches(rain, 12.0) and sb.reaches(rain, 16.0) and not sb.reaches(rain, 16.5)
    assert "10-yard radius" in rain["text"]                    # (what it hits round its target)


@pytest.mark.parametrize("hears", [True, False])
def test_no_freeze_holds_under_our_blizzard(clock: Clock, hears: bool) -> None:
    g, _b, sb = book(clock, ["Magic Sphere", "Blizzard", "Frost Nova"], hears=hears)
    assert sb.ice is not None
    sb._fold_cast(ours(clock.now, "Frost Nova", [-5]), ME)
    assert -5 in sb.ice.frozen
    clock.advance(30.0)
    cast(clock, g, sb, "Blizzard")
    assert not sb.ice.frozen
    sb._fold_cast(ours(clock.now, "Frost Nova", [-5]), ME)
    assert not sb.ice.frozen
    clock.advance(9.0)                                         # its 8 s are over
    sb._fold_cast(ours(clock.now, "Frost Nova", [-5]), ME)
    assert -5 in sb.ice.frozen


def test_no_freeze_holds_on_a_target_our_jet_is_on(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Magic Sphere", "Aqua Jet", "Frost Nova"])
    assert sb.ice is not None
    sb._fold_cast(ours(clock.now, "Aqua Jet", [-5]), ME)
    sb._fold_cast(ours(clock.now + 1.0, "Frost Nova", [-5, -6]), ME)
    assert -5 not in sb.ice.frozen and -6 in sb.ice.frozen


# ---------------------------------------------------------------- the times
def test_another_press_waits_for_the_arrow_s_channel(clock: Clock) -> None:
    _g, _b, sb = book(clock, OPEN_KEYS, profile={"press_burst": False})
    clock.advance(30.0)
    sb.pressed(sb.skill("Ice Arrow") or {}, clock.now)
    clock.advance(1.0)
    assert sb.gcd_wait(clock.now)
    sb._fold_cast(ours(clock.now + 0.5, "Ice Arrow", [-5]), ME)
    clock.advance(0.5)
    assert sb.ready_in(clock.now) == pytest.approx(sb.gcd() - sb.lead(), abs=0.01)    # then the global cooldown


def test_a_broken_arrow_is_not_waited_for_past_its_channel(clock: Clock) -> None:
    _g, _b, sb = book(clock, OPEN_KEYS)
    clock.advance(30.0)
    sb.pressed(sb.skill("Ice Arrow") or {}, clock.now)
    clock.advance(1.9)
    assert not sb.gcd_wait(clock.now)


def arrow_burst(clock: Clock, blow: str = "", shield: bool = False) -> tuple[list[float], Any, combat.SkillBook,
                                                                              MageBot]:
    """A fight's burst of Ice Arrow at a wolf; `blow` ("hit", or "dodge": no HP lost) lands 0.5 s into the
    channel, and the arrow is reported 1.5 s after the first press. The times of the presses, the fight."""
    g, sbot, sb = book(clock, ARROW_KEYS if shield else ARROW_KEYS[:3])
    clock.advance(30.0)
    if shield:
        cast(clock, g, sb, "Ice Shield")
        clock.advance(2.0)
    wolf = monster(-5, x=110.0, hp=900)
    sent = clock.now
    presses: list[float] = []
    happened: set[str] = set()

    def game_takes(_line: str) -> str:
        after = clock.now - sent
        presses.append(after)
        if blow and after >= 0.5 and "blow" not in happened:
            happened.add("blow")
            row = swing(clock.now)
            if blow == "dodge":
                row["hits"] = [[ME, 2, 0]]
            elif not shield:
                sbot.hp -= 500                          # (a shield takes the blow: no HP lost)
            g.casts.append(row)
        if after >= 1.5 and "report" not in happened:
            happened.add("report")
            g.casts.append(ours(clock.now, "Ice Arrow", [-5]))
        return "tapped"

    b = FightBot(link=Link(send=game_takes), prof=fight_profile())
    b.skillbook = sb
    b.clear_shot = lambda *a, **k: True                 # type: ignore[method-assign]
    b.entities = [wolf]
    f = fighting._Fight(b, wolf)
    b.fight_position(f, b.snap())
    arrow = sb.skill("Ice Arrow") or {}
    sb.pressed(arrow, clock.now, repeated=True)
    assert b._fight_burst(f, sb, (arrow["key"], "Ice Arrow")) is False
    return presses, f, sb, sbot


@pytest.mark.parametrize("blow", ["hit", "dodge"])
def test_a_burst_of_the_arrow_stops_at_a_blow(clock: Clock, blow: str) -> None:
    presses, f, sb, _b = arrow_burst(clock, blow)
    assert presses[-1] < 0.8                                       # not pressed again under the blows
    assert f.press_block == "again" and f.refused_run == 0 and "Ice Arrow" not in getattr(sb, "refused", {})


def test_after_a_blow_broke_the_arrow_the_sphere_goes_at_once(clock: Clock) -> None:
    _presses, _f, sb, b = arrow_burst(clock, "hit")
    assert not sb.gcd_wait(clock.now) and picked(sb, b, mob()) == "Ice Lance"


def test_after_a_dodged_blow_the_arrow_s_channel_is_left_to_end(clock: Clock) -> None:
    _presses, _f, sb, b = arrow_burst(clock, "dodge")
    assert sb.pick({"self": b.me(), "entities": [b.me(), mob()]}, mob(), burst=True) == "wait"


@pytest.mark.parametrize("blow, shield", [("", False), ("hit", True), ("dodge", True)])
def test_the_arrow_s_burst_goes_on_with_no_blow_or_under_the_shield(clock: Clock, blow: str, shield: bool) -> None:
    presses, f, sb, _b = arrow_burst(clock, blow, shield)
    assert presses[-1] >= 1.5 and f.press_block is None and sb.press_confirmed


def channelling(clock: Clock, keys: list[str]) -> tuple[MageGame, MageBot, combat.SkillBook]:
    """Ice Arrow pressed once (the press burst off), its report still to come."""
    g, b, sb = book(clock, keys, profile={"press_burst": False})
    clock.advance(30.0)
    sb.pressed(sb.skill("Ice Arrow") or {}, clock.now)
    return g, b, sb


def answer(sb: combat.SkillBook, b: MageBot) -> str:
    got = sb.pick({"self": b.me(), "entities": [b.me(), mob()]}, mob())
    return got[1] if isinstance(got, tuple) else str(got)


def test_no_free_buff_while_the_arrow_is_channelled(clock: Clock) -> None:
    _g, b, sb = channelling(clock, [*ARROW_KEYS[:3], "Cold Winter"])
    clock.advance(0.5)
    assert answer(sb, b) == "wait"
    sb._fold_cast(ours(clock.now + 1.0, "Ice Arrow", [-5]), ME)
    clock.advance(1.1)
    assert answer(sb, b) == "Cold Winter"


@pytest.mark.parametrize("hp, expected", [(90000, "Ice Lance"), (20000, "Ice Barrier")])
def test_a_broken_arrow_holds_nothing_back(clock: Clock, hp: int, expected: str) -> None:
    _g, b, sb = channelling(clock, [*ARROW_KEYS[:3], "Ice Barrier"])
    clock.advance(0.4)                                             # (past a refused press's short retry)
    b.hp, b.striking = hp, 1
    sb._note_swing(swing(clock.now), ME)
    assert not sb.gcd_wait(clock.now) and answer(sb, b) == expected
    b.hp = 100000                                                  # (healed since: still broken)
    assert sb.ice is not None and not sb.ice.channel_left(clock.now)


def test_a_blow_the_shield_takes_breaks_no_arrow(clock: Clock) -> None:
    g, b, sb = book(clock, ARROW_KEYS, profile={"press_burst": False})
    clock.advance(30.0)
    cast(clock, g, sb, "Ice Shield")
    clock.advance(2.0)
    sb.pressed(sb.skill("Ice Arrow") or {}, clock.now)
    clock.advance(0.5)
    sb._note_swing(swing(clock.now), ME)
    assert sb.gcd_wait(clock.now) and answer(sb, b) == "wait"


@pytest.mark.parametrize("ours_goes_on", ["Blizzard", "Aqua Jet"])
def test_no_frost_nova_for_an_arrow_while_our_damage_would_break_the_freeze(clock: Clock,
                                                                            ours_goes_on: str) -> None:
    _g, b, sb = book(clock, ["Magic Sphere", "Ice Lance", "Ice Arrow", "Frost Nova"])
    clock.advance(30.0)
    near = [mob(4.0, mid=-6), mob(5.0, mid=-7)]
    assert sb.ice is not None
    if ours_goes_on == "Blizzard":
        sb.ice.rain_until = clock.now + 8.0
    else:
        sb.landed[("Aqua Jet", -7)] = clock.now                    # on one of the two: that one stays free

    def room() -> str | None:
        sb.used["Ice Lance"] = clock.now - 3.0
        for e in near:
            sb._note_swing(swing(clock.now - 0.1, e["id"]), ME)
        v = combat._PickView(sb, {"self": b.me(), "entities": [b.me(), *near]}, near[0],
                             sb._usable(sb.page(), False, clock.now)[0], sb.page(), clock.now)
        assert sb.ice is not None
        got = sb.ice.room(v)
        return got["name"] if got else None
    assert room() is None
    clock.advance(9.0)                                             # the rain, or the jet, is over
    assert room() == "Frost Nova"


def test_a_channel_made_shorter_is_no_trip_to_the_game(clock: Clock) -> None:
    """Freezing Cold casts faster: a report under a second after the press is still the channel's end."""
    _g, _b, sb = book(clock, OPEN_KEYS)
    sb.trips = []
    clock.advance(30.0)
    sb.pressed(sb.skill("Ice Arrow") or {}, clock.now)
    sb._fold_cast(ours(clock.now + 0.9, "Ice Arrow", [-5]), ME)
    assert not sb.trips and sb.lead() == combat.LEAD
    clock.advance(3.0)
    sb.pressed(sb.skill("Magic Sphere") or {}, clock.now)
    sb._fold_cast(ours(clock.now + 0.2, "Magic Sphere", [-5]), ME)
    assert sb.trips == [pytest.approx(0.2, abs=0.01)]


def test_crisp_wisdom_s_critical_hit_brings_ice_orb_back(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Magic Sphere", "Ice Orb"], ["Cold Lineage", "Crisp Wisdom"])
    clock.advance(30.0)
    sb._fold_cast(ours(clock.now, "Ice Orb", [-5]), ME)
    clock.advance(2.0)
    orb = sb.skill("Ice Orb") or {}
    assert not sb.ready(orb, clock.now)
    sb._fold_cast(ours(clock.now, "Magic Sphere", [-5], result=5), ME)
    assert sb.ready(orb, clock.now) and math.isclose(sb.combos.primed["Ice Orb"] if sb.combos else 0.0,
                                                     clock.now + 8.0, abs_tol=0.01)
