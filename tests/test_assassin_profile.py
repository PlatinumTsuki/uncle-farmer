# pyright: reportPrivateUsage=false
"""The Assassin's class profile (engine/classplay.py; from a study of the class
and a night of measures) and the fixes for every class its night showed: Fan of Knives kept for packs,
the silent Shadow Steps and Shadow Cloak, Relentless Slash's 4 s, the combos the game takes a skill with, a stun
on a walk (speed 0) no longer taken for a stuck, the pet rule after a walk that stopped for a monster in reach,
and a magic-only shield last in an emergency."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from conftest import Clock, as_parts
from test_classplay import SoundGame, StruckBot, me
from test_walking import Clock as WalkClock, Walker

from unclefarmer.engine import assassin, classplay, combat, combos
from unclefarmer.engine.botparts import walking
from unclefarmer.engine.combat import SkillBook

ASSASSIN_KEYS = ["Fan of Knives", "Blade Fury Dance", "Rapid Sting", "Blade Strike", "Relentless Slash", "Leap Gouge",
               "Kidney Strike", "Shadow Steps", "Sap", "Slit Throat"]
STEPS, CLOAK = 12225, 12247


def book(clock: Clock, skills: list[str] | None = None, profile: dict[str, Any] | None = None,
         striking: int = 0) -> tuple[SoundGame, StruckBot, SkillBook]:
    g = SoundGame(clock, skills or ASSASSIN_KEYS)
    b = StruckBot(g, profile, striking)
    sb = SkillBook(as_parts(b))
    return g, b, sb


def mob(i: int, dist: float, dy: float = 0.0, hp: int = 50000) -> dict[str, Any]:
    return {"id": -5 - i, "x": 50 + dist, "y": 50 + dy, "hp": hp, "maxhp": hp, "name": "Wolf", "kind": "monster",
            "side": 1}


def view(sb: SkillBook, mobs: list[dict[str, Any]], big: bool = False) -> combat._PickView:
    snap = {"self": me(), "entities": [me()] + mobs}
    now = combat.clock_for(sb.b).time()
    up = sb.page()
    v = combat._PickView(sb, snap, mobs[0], sb._usable(up, False, now)[0], up, now)
    v.big = big
    return v


# ---------------------------------------------------------------- the table
def test_the_assassin_names_every_skill_it_has() -> None:
    know = combat.knowledge()
    assert set(classplay.of("Assassin").uses) == {s["name"] for s in know["Assassin"]}


def test_the_assassin_rules_the_player_agreed_to() -> None:
    a = classplay.of("Assassin")
    assert a.use("Fan of Knives") == classplay.PACK_ONLY
    assert a.use("Sap") == a.use("Void Shift") == classplay.NEVER_FARM
    assert a.use("Blade Fury Dance") == classplay.AUTO                    # the Assassin's order keeps it for 3
    assert a.sounds == {"Shadow Steps": STEPS, "Shadow Cloak": CLOAK}
    assert a.combo_least == {"Blade Fury Dance": 1, "Rapid Sting": 3}
    assert a.play is assassin.Play
    assert all(not p.combo_least for c, p in classplay.PLAYS.items() if c != "Assassin")


def test_shadow_of_erosion_moved_into_the_profile() -> None:
    assert not any(r["talent"] == "Shadow of Erosion" for r in combos.RULES)
    got = combos.rules_for({"Shadow of Erosion"}, {"Blade Fury Dance"}, "Assassin")
    assert [r["kind"] for r in got] == ["spend_cd"]
    assert combos.rules_for({"Shadow of Erosion"}, {"Blade Fury Dance"})             # no class: every class's


def test_relentless_slash_heals_nothing_in_the_data() -> None:
    rs = next(s for s in combat.knowledge()["Assassin"] if s["name"] == "Relentless Slash")
    assert "lifesteal_or_heal" not in rs["effects"] and "stun" in rs["effects"]


# ---------------------------------------------------------------- A1: Fan of Knives kept for packs
def test_fan_of_knives_waits_for_two_monsters(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Blade Strike", "Fan of Knives"])
    one = view(sb, [mob(0, 3)])
    sb._keep_for_packs(one)
    got = sb._damage_choice(one, 3)
    assert got is not None and got["name"] == "Blade Strike"
    two = view(sb, [mob(0, 3), mob(1, 3, dy=1)])
    sb._keep_for_packs(two)
    got = sb._damage_choice(two, 3)
    assert got is not None and got["name"] == "Fan of Knives"
    long_one = view(sb, [mob(0, 3)], big=True)
    sb._keep_for_packs(long_one)
    got = sb._damage_choice(long_one, 3)
    assert got is not None and got["name"] == "Fan of Knives"            # a long fight: still worth it


def test_sap_and_void_shift_left_to_the_bot_are_never_pressed(clock: Clock) -> None:
    _g, _b, sb = book(clock, ASSASSIN_KEYS + ["Void Shift"])
    assert (sb.skill("Sap") or {})["use"] == "never" and (sb.skill("Void Shift") or {})["use"] == "never"
    _g, _b, sb = book(clock, ASSASSIN_KEYS + ["Void Shift"], profile={"skill_use": {"Void Shift": "ready"}})
    assert (sb.skill("Void Shift") or {})["use"] == "ready"


# ---------------------------------------------------------------- A3, A4: the order's numbers, the combos taken
def test_relentless_slashs_streak_lasts_four_seconds(clock: Clock) -> None:
    assert assassin.RELENTLESS_KEEP == 4.0
    _g, _b, sb = book(clock)
    play = sb.play
    assert play is not None
    play.cast("Relentless Slash", clock.now, crit=False)
    assert play.streaking(clock.now + 4.0) == 1
    assert play.streaking(clock.now + 4.1) == 0


@pytest.mark.parametrize(("skill", "have", "ok"), [
    ("Blade Fury Dance", 5, True), ("Blade Fury Dance", 0, False),
    ("Puncture", 4, False), ("Puncture", 19, False), ("Puncture", 20, True),     # its 20: see classplay
    ("Rapid Sting", 2, False), ("Rapid Sting", 3, True), ("Rapid Sting", 8, True),   # from 3: tried in game
])
def test_a_skill_goes_with_the_combos_the_game_takes_it_with(clock: Clock, skill: str, have: int, ok: bool) -> None:
    _g, _b, sb = book(clock, ASSASSIN_KEYS + ["Puncture"], profile={"points_key": "t"})
    sb.pts, sb.pts_at, sb.pts_delta = have, clock.now, 0
    assert sb.play is not None
    sb.play.spend_until = clock.now + 999                          # (not saving for Piercing Shriek)
    assert sb.affordable(sb.skill(skill) or {"name": skill}, clock.now) is ok


# ---------------------------------------------------------------- A2: the silent Shadow Steps
def test_shadow_steps_heard_is_not_pressed_again_on_its_cooldown(clock: Clock) -> None:
    g, b, sb = book(clock)
    b.sleep = lambda s: clock.advance(s)                       # type: ignore[attr-defined]
    press = sb.speed_now(clock.now)
    assert press is not None and press[1] == "Shadow Steps"
    g.sound(clock.now + 0.17, STEPS)
    sb.hear_press("Shadow Steps")                               # (the walk reads its sound at once)
    assert sb.used.get("Shadow Steps") == pytest.approx(clock.now - combat.HEARD_WAIT + 0.17)
    clock.advance(12)                                           # past the 10 s guard, inside its 30 s cooldown
    assert sb.speed_now(clock.now) is None


def test_shadow_steps_with_no_sound_is_tried_again_after_the_guard(clock: Clock) -> None:
    _g, b, sb = book(clock)
    b.sleep = lambda s: clock.advance(s)                       # type: ignore[attr-defined]
    assert sb.speed_now(clock.now) is not None
    sb.hear_press("Shadow Steps")
    assert "Shadow Steps" not in sb.used                        # not heard: not cast
    clock.advance(combat.BUFF_RETRY / 2 + 0.5)
    assert sb.speed_now(clock.now) is not None                  # as before: again after the guard


def test_a_sound_that_came_during_the_walk_counts_at_the_next_speed_now(clock: Clock) -> None:
    g, _b, sb = book(clock)
    assert sb.speed_now(clock.now) is not None
    g.sound(clock.now + 0.17, STEPS)
    clock.advance(1.0)
    assert sb.speed_now(clock.now) is None and "Shadow Steps" in sb.used


def test_hear_press_does_nothing_for_a_skill_with_a_report(clock: Clock) -> None:
    _g, b, sb = book(clock)
    slept: list[float] = []
    b.sleep = slept.append                                      # type: ignore[attr-defined]
    sb.hear_press("Blade Strike")
    assert slept == []


# ---------------------------------------------------------------- G9: a magic-only shield last
def test_a_magic_only_shield_comes_after_the_others_and_the_big_heals() -> None:
    know = {s["name"]: s for rows in combat.knowledge().values() for s in rows}
    assert combat.SkillBook.magic_only(know["Shadow Cloak"])
    for name in ("Formless", "Ice Shield", "Magic Shield", "Summon Spirit", "Turtle Guardian"):
        assert not combat.SkillBook.magic_only(know[name]), name


def test_shadow_cloak_alone_still_goes_in_an_emergency(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Blade Strike", "Shadow Cloak"], profile={"emergency_below": 50})
    got = sb.emergency(me(30000), clock.now, fighting=True)
    assert got is not None and got[1] == "Shadow Cloak"


def test_a_general_shield_goes_before_shadow_cloak(clock: Clock) -> None:
    # (a made-up book: an Assassin has no other shield; the order is the general emergency's)
    _g, _b, sb = book(clock, ["Blade Strike", "Shadow Cloak"], profile={"emergency_below": 50})
    other = dict(sb.skill("Shadow Cloak") or {}, name="Wall", text="reduce 30% of all damage taken for 5 seconds",
                 key="z", still="z")
    sb.slots[0].append(other)
    got = sb.emergency(me(30000), clock.now, fighting=True)
    assert got is not None and got[1] == "Wall"


# ---------------------------------------------------------------- G6: a stun on a walk
class StunWalker(Walker):
    """test_walking's Walker with the game's walking speed: 0 between stun_from and stun_to (clock time)."""

    def __init__(self, clock: WalkClock, looks: list[tuple[float, float]], stun: tuple[float, float] | None,
                 speed: bool = True, dt: float = 0.25) -> None:
        super().__init__(clock, looks=looks, dt=dt)
        self.wclock, self.stun, self.speed = clock, stun, speed
        self.fields: list[dict[str, Any]] = []

    def look_after(self, me: dict[str, Any] | None = None) -> dict[str, Any]:
        now = self.wclock.now
        stunned = self.stun is not None and self.stun[0] <= now < self.stun[1]
        if self._looks and not stunned:
            self._pos = self._looks.pop(0)
        out: dict[str, Any] = {"x": self._pos[0], "y": self._pos[1], "hp": 100}
        if self.speed:
            out["speed"] = 0 if stunned else 3960
        return out


@pytest.fixture
def wclock(monkeypatch: pytest.MonkeyPatch) -> WalkClock:
    from unclefarmer.clock import CLOCK
    c = WalkClock()
    monkeypatch.setattr(CLOCK, "time", c.time)
    return c


@pytest.fixture
def fields(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    from unclefarmer import applog
    got: list[dict[str, Any]] = []
    monkeypatch.setattr(applog, "field", got.append)
    return got


def walk_steps() -> list[tuple[float, float]]:
    return [(float(x), 0.0) for x in range(0, 11)]


def test_a_three_second_stun_is_no_stuck(wclock: WalkClock, fields: list[dict[str, Any]]) -> None:
    w = StunWalker(wclock, walk_steps(), stun=(wclock.now + 0.5, wclock.now + 3.5))
    assert w.walk_axis(0, 10.0) == "arrived"                   # 3 s still: the old walk said "stuck" after 1.5
    assert [f["kind"] for f in fields] == ["stun"]              # one field line for the stun


def test_the_same_stop_without_speed_is_a_stuck_as_before(wclock: WalkClock, fields: list[dict[str, Any]]) -> None:
    w = StunWalker(wclock, walk_steps(), stun=(wclock.now + 0.5, wclock.now + 3.5), speed=False)
    assert w.walk_axis(0, 10.0) == "stuck"                     # an agent before 85: no speed to tell
    assert fields == []


def test_speed_zero_far_past_a_stun_counts_as_stuck_again(wclock: WalkClock, fields: list[dict[str, Any]]) -> None:
    w = StunWalker(wclock, walk_steps(), stun=(wclock.now + 0.5, wclock.now + 60))
    assert w.walk_axis(0, 10.0) == "stuck"                     # a real block or a long root: counted as before


def test_a_stun_on_a_slant_is_no_stuck_either(wclock: WalkClock, fields: list[dict[str, Any]]) -> None:
    looks = [(float(i), float(i)) for i in range(0, 11)]
    w = StunWalker(wclock, looks, stun=(wclock.now + 0.5, wclock.now + 3.5))
    assert w.walk_diag((10.0, 10.0)) == "arrived"


class StuckBot(walking.WalkingMixin):
    """Just what _walk_stuck asks before it steps aside."""

    def __init__(self, clock: WalkClock, speed: int | None) -> None:
        self.clock_ = clock
        self.speed = speed
        self.p = {"stuck_limit": 3, "move_keys": {"up": "w", "down": "s", "left": "a", "right": "d"}}
        self.stuck_in_a_row = 0
        self.in_fight = True
        self.walk_only = False
        self.keys: list[str] = []
        self.logs: list[str] = []

    def map_id(self) -> int:
        return 5281                        # an ordinary map, not a secret room

    def me(self) -> dict[str, Any]:
        out: dict[str, Any] = {"x": 5.0, "y": 5.0}
        if self.speed is not None:
            out["speed"] = self.speed
        return out

    def check_game(self, force: bool = False) -> None:
        pass

    def key(self, k: str, ms: int = 60) -> None:
        self.keys.append(k)

    def move_key(self, direction: str) -> str:
        return self.p["move_keys"][direction]

    def log(self, line: str, speak: bool = False) -> None:
        self.logs.append(line)


def test_walk_stuck_while_stunned_steps_nowhere(wclock: WalkClock, fields: list[dict[str, Any]]) -> None:
    b = StuckBot(wclock, speed=0)
    assert b._walk_stuck((9, 9)) is False
    assert b.keys == [] and b.stuck_in_a_row == 0 and [f["kind"] for f in fields] == ["stun"]
    b = StuckBot(wclock, speed=3960)
    assert b._walk_stuck((9, 9)) is False
    assert len(b.keys) == 1 and b.stuck_in_a_row == 1          # not stunned: the step aside as before


# ---------------------------------------------------------------- G8: the pet rule after a walk that stopped
def test_the_pet_rule_keeps_a_fight_the_walk_moved_to(monkeypatch: pytest.MonkeyPatch) -> None:
    from test_fighting import Clock as FightClock
    from test_pet_defence import bite, caster_bot, fight_on, monster, pet_entity, straight_walk
    from unclefarmer.clock import CLOCK
    clock = FightClock()
    monkeypatch.setattr(CLOCK, "time", clock.time)
    ghost, undead = monster(-45, x=103.0, hp=800, maxhp=900, name="ghost"), monster(-99, x=110.0, name="Undead")
    b = caster_bot([bite(-99)], [ghost, undead, pet_entity()])
    b.agent_version = 44
    straight_walk(b)
    b.count_kills(b.snap())
    f = fight_on(b, ghost)
    b.field_record = {"id": -99, "moved_to": -45, "stopped_for": -45}   # the farm picked the Undead; the walk
    assert b._pet_needs_us(f) is False                  # stopped for the ghost: the ghost first, the Undead next
    b.field_record = {"id": -99, "moved_to": -45}       # our hits landed on the ghost instead: it leaves us and
    assert b._pet_needs_us(f) is True                   # the pet alone, the Undead bites the pet - that one now
    b.field_record = {"id": -12, "moved_to": -45, "stopped_for": -45}   # picked another one: as before
    assert b._pet_needs_us(f) is True
    b.field_record = None
    assert b._pet_needs_us(f) is True


def test_a_stun_left_behind_by_an_ended_walk_doesnt_age_the_next_one(wclock: WalkClock,
                                                                     fields: list[dict[str, Any]]) -> None:
    w = StunWalker(wclock, walk_steps(), stun=None)
    w._stun_pause({"speed": 0}, wclock.now)                    # a walk ended during a stun...
    wclock.advance(120)                                         # ... two minutes later, another stun
    w._stun_pause({"speed": 0}, wclock.now)
    assert w._stun_pause({"speed": 0}, wclock.now + 0.25) == pytest.approx(0.25)   # a fresh one: paused
    assert len(fields) == 2                                     # two stuns, two field lines


def test_a_fury_with_fewer_combos_counts_what_it_took(clock: Clock) -> None:
    # Blade Fury Dance went with 9: all 9 went, not its 20. Shadow of Erosion (a second off its cooldown per combo
    # spent) cuts nothing on its own cast (not measured); a Relentless Slash's 8 cut 8
    _g, _b, sb = book(clock, ASSASSIN_KEYS, profile={"points_key": "t"})
    cut: list[tuple[str, float]] = []
    sb.cut_cooldown = lambda name, seconds: cut.append((name, seconds))   # type: ignore[method-assign]
    from unclefarmer.engine import combos as combo_rules
    sb.combos = combo_rules.Combos(sb, {"Shadow of Erosion"}, set(ASSASSIN_KEYS), True)
    sb.pts, sb.pts_at, sb.pts_delta = 9, clock.now - 0.5, 0
    sb._fold_cast({"t": int(clock.now * 1000), "caster": 1, "skill": "Level 3 Blade Fury Dance",
                   "hits": [[-5, 3, 30000]]}, 1)
    assert cut == []
    assert sb.points(clock.now) == 0                            # all 9 went
    sb._fold_cast({"t": int(clock.now * 1000) + 10, "caster": 1, "skill": "Level 3 Relentless Slash",
                   "hits": [[-5, 3, 30000]]}, 1)
    assert cut == [("Blade Fury Dance", 8)]


# ---------------------------------------------------------------- from the reviews
def test_another_class_still_needs_its_whole_cost(clock: Clock) -> None:
    # no combo_least for the Warrior: Execute (100 rage) waits for its 100, as before
    _g, _b, sb = book(clock, ["Bash", "Execute"], profile={"points_key": "t"})
    execute = sb.skill("Execute") or {}
    assert sb.cost(execute) == 100
    sb.pts, sb.pts_at, sb.pts_delta = 99, clock.now, 0
    assert sb.affordable(execute, clock.now) is False
    sb.pts = 100
    assert sb.affordable(execute, clock.now) is True


def test_a_big_heal_goes_before_shadow_cloak(clock: Clock) -> None:
    # (a made-up book: an Assassin has no heal; the order is the general emergency's)
    _g, _b, sb = book(clock, ["Blade Strike", "Shadow Cloak"], profile={"emergency_below": 50})
    cloak = sb.skill("Shadow Cloak") or {}
    totem = dict(cloak, name="Spring", role="heal", text="summon a healing totem for 10 seconds", targets=5,
                 key="z", still="z")
    totem.pop("cast", None)
    assert combat.SkillBook.big_heal(totem) and not combat.SkillBook.magic_only(totem)
    sb.slots[0].append(totem)
    got = sb.emergency(me(30000), clock.now, fighting=True)
    assert got is not None and got[1] == "Spring"


def test_trouble_never_picks_a_magic_only_shield(clock: Clock) -> None:
    _g, _b, sb = book(clock, ["Blade Strike", "Shadow Cloak"], profile={"defend_below": 40})
    cloak = dict(sb.skill("Shadow Cloak") or {}, role="defensive")
    wall = dict(cloak, name="Wall", text="reduce 30% of all damage taken for 5 seconds")

    class View:
        hp_share, near_me = 20.0, False

        def __init__(self, skills: list[dict[str, Any]]) -> None:
            self.skills = skills

        def first(self, role: str, cond: Callable[[dict[str, Any]], bool]) -> dict[str, Any] | None:
            return next((s for s in self.skills if s.get("role") == role and cond(s)), None)

    assert sb._trouble_choice(View([cloak])) is None            # type: ignore[arg-type]  (emergency's, last)
    got = sb._trouble_choice(View([cloak, wall]))               # type: ignore[arg-type]
    assert got is not None and got["name"] == "Wall"


class SpeedWalker(walking.WalkingMixin):
    """Just what _speed_up asks before a long walk."""

    def __init__(self, clock: Clock, sb: SkillBook) -> None:
        self.clock = clock                                      # type: ignore[assignment]
        self.skillbook = sb
        self.in_fight = self.walk_only = False
        self.pressed: list[str] = []
        self.logs: list[str] = []

    def dialog(self) -> dict[str, Any]:
        return {}

    def key(self, k: str, ms: int = 60) -> None:
        self.pressed.append(k)

    def log(self, line: str, speak: bool = False) -> None:
        self.logs.append(line)


def test_a_long_walks_shadow_steps_is_heard_at_once(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    _g, _b, sb = book(clock)
    heard: list[str] = []
    monkeypatch.setattr(sb, "hear_press", heard.append)
    def no_beasts(bot: object) -> list[dict[str, Any]]:
        return []
    monkeypatch.setattr(walking.beasts, "owned", no_beasts)
    w = SpeedWalker(clock, sb)
    w.skills_blocked = True                        # held (a walk to a corpse in a secret room): no press
    w._speed_up((0, 0), [(60, 0)])
    assert w.pressed == [] and heard == []
    w.skills_blocked = False
    w._speed_up((0, 0), [(60, 0)])
    assert len(w.pressed) == 1 and heard == ["Shadow Steps"]
    assert any("Shadow Steps for a long walk" in line for line in w.logs)


def test_walk_stuck_past_a_long_stun_counts_a_stuck(wclock: WalkClock, fields: list[dict[str, Any]]) -> None:
    b = StuckBot(wclock, speed=0)
    assert b._walk_stuck((9, 9)) is False                       # a fresh stun: no stuck
    for _ in range(9):                                          # speed 0 read every second, 9 s in a row
        wclock.advance(1.0)
        b._stun_pause({"speed": 0}, wclock.now)
    assert b._walk_stuck((9, 9)) is False                       # (returns False after its step aside)
    assert b.stuck_in_a_row == 1 and len(b.keys) == 1           # past STUN_MOST: a stuck, stepped aside
    assert [f["kind"] for f in fields] == ["stun"]              # still the one stun


def test_a_long_block_is_not_paused_again_after_a_step_aside(wclock: WalkClock,
                                                             fields: list[dict[str, Any]]) -> None:
    w = StunWalker(wclock, walk_steps(), stun=(wclock.now + 0.5, wclock.now + 600))
    assert w.walk_axis(0, 10.0) == "stuck"                      # 7 s paused, then a stuck
    wclock.advance(3.0)                                         # a fight, a step aside: still at 0
    began = wclock.now
    assert w.walk_axis(0, 10.0) == "stuck"
    assert wclock.now - began < 3.0                             # counted at once, not 7 s more
    assert len(fields) == 1                                     # no second "stun" line
    assert not w._stunned_now()


def test_an_earlier_walks_reading_adds_nothing_to_a_new_walk(wclock: WalkClock,
                                                             fields: list[dict[str, Any]]) -> None:
    w = StunWalker(wclock, walk_steps(), stun=None)
    w._stun_pause({"speed": 0}, wclock.now)                     # the last walk ended inside a stun
    began = wclock.now + 0.8                                    # the next one began 0.8 s later
    assert w._stun_pause({"speed": 0}, began + 0.04, began) == pytest.approx(0.04)   # not 0.84
    assert w._stun_pause({"speed": 0}, began + 0.08, began) == pytest.approx(0.04)
    assert w._stun_pause({"speed": 0}, began - 5.0, began) == 0.0    # never a negative pause


def test_stunned_now_follows_the_stun(wclock: WalkClock, fields: list[dict[str, Any]]) -> None:
    w = StunWalker(wclock, walk_steps(), stun=None)
    assert not w._stunned_now()
    w._stun_pause({"speed": 0}, wclock.now)
    assert w._stunned_now()                                     # walk_to: no attempt spent on it
    wclock.advance(walking.WalkingMixin.STUN_GAP + 0.1)
    assert not w._stunned_now()                                 # no reading for a while: not known stunned
    w._stun_pause({"speed": 3960}, wclock.now)
    assert not w._stunned_now()


def test_a_window_is_still_closed_while_stunned(wclock: WalkClock, fields: list[dict[str, Any]]) -> None:
    w = StunWalker(wclock, walk_steps(), stun=(wclock.now + 0.5, wclock.now + 3.5))
    during: list[float] = []

    def clear_popups(force: bool = False) -> bool:
        if w.stun is not None and w.stun[0] <= wclock.now < w.stun[1]:
            during.append(wclock.now)
        return False
    w.clear_popups = clear_popups                               # type: ignore[method-assign]
    assert w.walk_axis(0, 10.0) == "arrived"
    assert len(during) > 5                                      # every round of the stun, not after it


def test_a_stuns_field_line_names_the_cast_that_struck_us(wclock: WalkClock, fields: list[dict[str, Any]]) -> None:
    from unclefarmer.engine import fieldnotes
    w = StunWalker(wclock, walk_steps(), stun=None)
    notes = fieldnotes.Struck()
    notes.last = (wclock.now - 0.2, "Scare", "evil spirit")
    w.struck_notes = notes                                      # type: ignore[attr-defined]
    w._stun_pause({"speed": 0, "x": 4.0, "y": 7.0}, wclock.now)
    [line] = fields
    assert line["kind"] == "stun" and line["at"] == [4.0, 7.0]
    assert line["struck_skill"] == "Scare" and line["struck_by"] == "evil spirit"
    assert line["struck_ago"] == pytest.approx(0.2)
