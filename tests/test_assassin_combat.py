# pyright: reportPrivateUsage=false
"""The Assassin, played from its skill and talent texts and a player's logs (engine/assassin.py):
Kidney Strike and Leap Gouge double the critical hit stat for ten seconds (never every hit),
Rapid Sting goes when it is up with combos to spare and Relentless Slash (8 combos back on a
critical hit) otherwise, packs get Blade Fury Dance or Fan of Knives, combos are saved for
Piercing Shriek while it is down, Shadow Steps starts a long walk to a monster and Leap Gouge
teleports to one 15-20 yards off. Every cast goes to the field log.
Before: Blade Strike had no range (pressed from anywhere), Kidney Strike and Leap Gouge were never
used, and the two of them didn't even share their cooldown."""
from __future__ import annotations

from typing import Any

import pytest
from conftest import ME, Bot, Clock, Game, as_kind, as_parts
from test_fighting import Bot as FightBot
from test_fighting import monster, straight_walk

from unclefarmer.engine import assassin, combat
from unclefarmer.engine.botparts import fighting

KIT = ["Blade Strike", "Kidney Strike", "Relentless Slash", "Rapid Sting", "Fan of Knives"]


def no_beasts(bot: Any) -> list[dict[str, Any]]:
    return []


def on_a_beast(bot: Any) -> list[dict[str, Any]]:
    return [{"active": True}]


def book(clock: Clock, skills: list[str], *, points: int | None = None, talents: tuple[str, ...] = (),
         profile: dict[str, Any] | None = None) -> tuple[Bot, combat.SkillBook]:
    """An Assassin's book; points: a fresh T-key reading of that many combos (None: no T key)."""
    b = Bot(Game(clock, skills, list(talents)), dict(profile or {}, points_key="t" if points is not None else ""))
    sb = combat.SkillBook(as_parts(b))
    if points is not None:
        sb.pts, sb.pts_at, sb.pts_delta = points, clock.now, 0
    return b, sb


def snap(pack: int = 1, dist: float = 4.0, hp: int = 50000, maxhp: int = 50000) -> tuple[dict[str, Any], dict[str, Any]]:
    me = {"id": ME, "x": 50.0, "y": 50.0, "hp": 100000, "maxhp": 100000}
    mobs = [{"id": -5 - i, "x": 50 + dist, "y": 50 + i * 0.5, "hp": hp, "maxhp": maxhp, "name": "Wolf",
             "kind": "monster", "side": 1} for i in range(pack)]
    return {"self": me, "entities": [me] + mobs}, mobs[0]


def again(sb: combat.SkillBook) -> None:
    """The last press was cast and its global cooldown is over: the next pick is a fresh one."""
    sb.pending.clear()
    sb.press_confirmed = True


def picked(sb: combat.SkillBook, pack: int = 1, **kw: Any) -> str | None:
    s, target = snap(pack, **kw)
    r = sb.pick(s, target)
    return r[1] if isinstance(r, tuple) else None


# ---------------------------------------------------------------- the data
def test_every_base_attack_has_its_range() -> None:
    for cls, skills in combat.knowledge().items():
        for s in skills:
            if s.get("role") == "base_attack":
                assert s.get("range"), (cls, s["name"])
    blade = next(s for s in combat.knowledge()["Assassin"] if s["name"] == "Blade Strike")
    assert blade["range"] == 5.0          # "5 yards and 180 degrees of effective range"


def test_kidney_strike_and_leap_gouge_share_one_cooldown() -> None:
    info = {x["name"]: x for cls in combat.knowledge().values() for x in cls}
    group = combat.SkillBook.cd_group
    assert group(info["Kidney Strike"]) == group(info["Leap Gouge"])
    # one-way texts keep their group as before
    assert group(info["Adder Sting"]) == group(info["Scorpion Sting"]) == group(info["Viper Sting"]) == "Viper Sting"
    assert group(info["Furious Recovery"]) == "Ignore the Pain"
    assert group(info["Rapid Sting"]) == "Rapid Sting"


def test_a_kidney_strike_cast_puts_leap_gouge_on_cooldown(clock: Clock) -> None:
    _b, sb = book(clock, KIT + ["Leap Gouge"])
    sb.used[sb.cd_group(sb.skill("Kidney Strike") or {})] = clock.now
    assert not sb.ready(sb.skill("Leap Gouge") or {}, clock.now + 5)
    assert sb.ready(sb.skill("Leap Gouge") or {}, clock.now + 31)


# ---------------------------------------------------------------- the attack style
def test_an_assassin_walks_up_itself_and_the_other_melee_classes_still_follow(clock: Clock) -> None:
    _b, sb = book(clock, KIT)
    assert sb.cls == "Assassin" and not sb.want_follow
    _b, warrior = book(clock, ["Bash", "Cleave"])
    assert warrior.cls == "Warrior" and warrior.want_follow
    _b, chosen = book(clock, KIT, profile={"attack_style": "follow"})
    assert chosen.want_follow                      # the player's own choice still counts


def test_only_an_assassin_gets_its_play(clock: Clock) -> None:
    _b, sb = book(clock, KIT)
    assert sb.play is not None and sb.play.most == 20
    _b, sb = book(clock, KIT, talents=("Assassin's Determination",))
    assert sb.play is not None and sb.play.most == 22
    _b, warrior = book(clock, ["Bash", "Cleave"])
    assert warrior.play is None
    _b, off = book(clock, KIT, profile={"use_combos": False})
    assert off.play is not None and off.combos is None   # the talents' combos off: the Assassin's own order stays


def test_the_assassins_window_still_opens_with_the_talent_combos_off(clock: Clock) -> None:
    _b, sb = book(clock, KIT, points=8, profile={"use_combos": False})
    assert picked(sb) == "Kidney Strike"


# ---------------------------------------------------------------- the order
def test_kidney_strike_opens_a_window_with_combos_to_spend(clock: Clock) -> None:
    _b, sb = book(clock, KIT, points=8)
    assert picked(sb) == "Kidney Strike"


def test_no_window_without_combos_to_spend_in_it(clock: Clock) -> None:
    assert assassin.KIDNEY_COMBOS == 3                               # Rapid Sting's least (classplay)
    _b, sb = book(clock, KIT, points=assassin.KIDNEY_COMBOS - 1)
    assert picked(sb) not in ("Kidney Strike", "Relentless Slash", "Rapid Sting")
    _b, sb = book(clock, KIT, points=assassin.KIDNEY_COMBOS)
    assert picked(sb) == "Kidney Strike"                             # Rapid Sting's 3: the window pays


def test_no_window_on_a_monster_about_to_die(clock: Clock) -> None:
    _b, sb = book(clock, KIT, points=8)
    assert picked(sb, hp=10000, maxhp=50000) != "Kidney Strike"        # 20% left


def test_a_window_doubles_the_critical_hits_and_forces_nothing(clock: Clock) -> None:
    """The window multiplies the critical hit stat (a player's log: 49% of the Relentless Slashes
    in it crit): it no longer makes Relentless Slash the only skill pressed."""
    _b, sb = book(clock, KIT, points=16)
    assert sb.play is not None
    sb.play.cast("Kidney Strike", clock.now, False)
    sb.used[sb.cd_group(sb.skill("Kidney Strike") or {})] = clock.now
    assert sb.play.in_window(clock.now)
    assert picked(sb) == "Rapid Sting"                               # combos to spare: it goes when up
    assert any("critical hits doubled for 10 s" in line for line in _b.lines)


def test_rapid_sting_whenever_it_can_go_else_relentless_slash(clock: Clock) -> None:
    # Combos come back by themselves (~1 a second, measured) and a night's bar was full a quarter of the
    # time: Rapid Sting goes from 3 (tried in game: about as hard as with 8), no longer kept for 16
    kit = ["Blade Strike", "Relentless Slash", "Rapid Sting"]
    _b, sb = book(clock, kit, points=8)
    assert picked(sb) == "Rapid Sting"                               # 8: it goes first
    _b, sb = book(clock, kit, points=12)
    assert picked(sb) == "Rapid Sting"                               # (16 were kept before)
    _b, sb = book(clock, kit, points=3)
    assert picked(sb) == "Rapid Sting"                               # 3: it goes (Relentless Slash can't)
    _b, sb = book(clock, kit, points=2)
    assert picked(sb) == "Blade Strike"                              # 2: neither spender can go
    _b, sb = book(clock, kit, points=20)
    sb.used["Rapid Sting"] = clock.now                               # on its 6 s cooldown
    assert picked(sb) == "Relentless Slash"
    _b, sb = book(clock, kit)                                        # no T key: Rapid Sting when it is up
    assert picked(sb) == "Rapid Sting"


def test_a_long_fight_gets_puncture_and_slit_throat(clock: Clock) -> None:
    _b, sb = book(clock, KIT + ["Puncture", "Slit Throat"], points=20)
    big = 1_000_000                                                   # past LONG_FIGHT_HP x our HP
    sb.used[sb.cd_group(sb.skill("Kidney Strike") or {})] = clock.now      # no window to open
    assert picked(sb, hp=big, maxhp=big) == "Puncture"
    sb.landed[("Puncture", -5)] = clock.now
    again(sb)
    assert picked(sb, hp=big, maxhp=big) == "Slit Throat"


def test_blade_fury_dance_on_three_or_more(clock: Clock) -> None:
    kit = ["Blade Strike", "Blade Fury Dance", "Relentless Slash", "Fan of Knives"]
    _b, sb = book(clock, kit, points=20)
    assert picked(sb, pack=3, dist=2.0) == "Blade Fury Dance"
    _b, sb = book(clock, kit, points=20)
    assert picked(sb, pack=2, dist=2.0) == "Fan of Knives"            # two: the free sweep


def test_a_pack_gets_its_sweep_inside_a_window_too(clock: Clock) -> None:
    _b, sb = book(clock, KIT + ["Blade Fury Dance"], points=20)
    assert sb.play is not None
    sb.play.cast("Kidney Strike", clock.now, False)
    sb.used[sb.cd_group(sb.skill("Kidney Strike") or {})] = clock.now
    assert picked(sb, pack=3, dist=2.0) == "Blade Fury Dance"
    _b, sb = book(clock, KIT, points=20)
    assert sb.play is not None
    sb.play.cast("Kidney Strike", clock.now, False)
    sb.used[sb.cd_group(sb.skill("Kidney Strike") or {})] = clock.now
    assert picked(sb, pack=2, dist=2.0) == "Fan of Knives"


def test_the_player_s_whenever_ready_skill_still_goes_first(clock: Clock) -> None:
    _b, sb = book(clock, KIT, points=16, profile={"skill_use": {"Rapid Sting": "ready"}})
    assert sb.play is not None
    sb.play.cast("Kidney Strike", clock.now, False)
    assert picked(sb) == "Rapid Sting"


def test_never_keeps_a_skill_out_of_the_order(clock: Clock) -> None:
    _b, sb = book(clock, KIT, points=8, profile={"skill_use": {"Kidney Strike": "never"}})
    assert picked(sb) in ("Rapid Sting", "Relentless Slash")


def test_without_the_t_key_the_window_still_opens(clock: Clock) -> None:
    _b, sb = book(clock, KIT)
    assert picked(sb) == "Kidney Strike"


# ---------------------------------------------------------------- combos for Piercing Shriek
SHRIEK_KIT = KIT + ["Piercing Shriek"]


def test_combos_are_kept_for_piercing_shriek_while_it_is_down(clock: Clock) -> None:
    _b, sb = book(clock, SHRIEK_KIT, points=12)
    sb.used[sb.cd_group(sb.skill("Kidney Strike") or {})] = clock.now
    assert picked(sb) in ("Fan of Knives", "Blade Strike")     # 12 combos: no spender, they wait for 20
    _b, sb = book(clock, SHRIEK_KIT, points=20)
    assert picked(sb) == "Piercing Shriek"


def test_nothing_is_kept_once_it_is_up(clock: Clock) -> None:
    _b, sb = book(clock, SHRIEK_KIT, points=12)
    sb.used["Piercing Shriek"] = clock.now - 10
    sb.used[sb.cd_group(sb.skill("Kidney Strike") or {})] = clock.now
    assert picked(sb) in ("Rapid Sting", "Relentless Slash")


@pytest.mark.parametrize("profile", [{"skill_use": {"Piercing Shriek": "never"}},
                                     {"skill_use": {"Piercing Shriek": "emergency"}},
                                     {"use_buffs": False}])
def test_nothing_is_kept_for_a_shriek_the_bot_may_not_press(clock: Clock, profile: dict[str, Any]) -> None:
    _b, sb = book(clock, SHRIEK_KIT, points=12, profile=profile)
    sb.used[sb.cd_group(sb.skill("Kidney Strike") or {})] = clock.now
    assert picked(sb) in ("Rapid Sting", "Relentless Slash")


def test_nothing_is_kept_without_a_fresh_reading_or_after_a_refusal(clock: Clock) -> None:
    b, sb = book(clock, SHRIEK_KIT, points=12)
    assert sb.play is not None
    x = sb.skill("Rapid Sting") or {}
    assert sb.play.holds(x, clock.now)
    assert not sb.play.holds(x, clock.now + combat.POINTS_FRESH + 1)     # the reading is too old
    sb.buff_tried["Piercing Shriek"] = clock.now                          # pressed, never cast
    assert not sb.play.holds(x, clock.now + 1)
    assert sb.play.holds(x, clock.now + combat.BUFF_RETRY + 1) is False   # (old reading by then)
    b.following, b.follow_buffs = "Bob", False                            # buffs wait for the leader
    sb.buff_tried.clear()
    assert not sb.play.holds(x, clock.now)


def test_combos_are_kept_for_shriek_in_a_critical_window_too(clock: Clock) -> None:
    _b, sb = book(clock, SHRIEK_KIT, points=12)
    assert sb.play is not None
    sb.play.cast("Kidney Strike", clock.now, False)
    sb.used[sb.cd_group(sb.skill("Kidney Strike") or {})] = clock.now
    assert sb.play.holds(sb.skill("Relentless Slash") or {}, clock.now)    # half its casts don't crit
    assert picked(sb) not in ("Relentless Slash", "Rapid Sting")


def test_shriek_itself_and_free_skills_are_never_held(clock: Clock) -> None:
    _b, sb = book(clock, SHRIEK_KIT, points=12)
    assert sb.play is not None
    assert not sb.play.holds(sb.skill("Piercing Shriek") or {}, clock.now)
    assert not sb.play.holds(sb.skill("Kidney Strike") or {}, clock.now)


# ---------------------------------------------------------------- combos counted between readings
def test_a_critical_relentless_slash_keeps_its_combos() -> None:
    play = assassin.Play(as_kind(combat.SkillBook, object()), ())
    assert play.combos_after("Relentless Slash", True, 8) == 0
    assert play.combos_after("Relentless Slash", False, 8) == -8
    assert play.combos_after("Rapid Sting", True, 8) == -8
    seal = assassin.Play(as_kind(combat.SkillBook, object()), ("Seal Fate",))
    assert seal.combos_after("Rapid Sting", True, 8) == -7
    assert seal.combos_after("Blade Strike", True, 0) == 1


def test_a_cast_report_moves_the_combos_the_right_way(clock: Clock) -> None:
    _b, sb = book(clock, KIT, points=16)
    sb.pts_at = clock.now - 1
    sb._count_points("Relentless Slash", clock.now, sb.skill("Relentless Slash") or {}, 1, True)
    assert sb.points(clock.now) == 16
    sb._count_points("Relentless Slash", clock.now, sb.skill("Relentless Slash") or {}, 1, False)
    assert sb.points(clock.now) == 8


def test_the_window_and_the_streak_follow_the_game_s_cast_reports(clock: Clock) -> None:
    g = Game(clock, KIT, crit=lambda name, n: name == "Relentless Slash")
    b = Bot(g, {"points_key": ""})
    sb = combat.SkillBook(as_parts(b))
    assert sb.play is not None
    assert g.press("Kidney Strike")
    clock.advance(0.3)
    sb.read_casts(ME)
    assert sb.play.in_window(clock.now) and not sb.ready(sb.skill("Kidney Strike") or {}, clock.now)
    clock.advance(1.5)
    assert g.press("Relentless Slash")
    clock.advance(0.3)
    sb.read_casts(ME)
    assert sb.play.streaking(clock.now) == 1
    clock.advance(assassin.CRIT_WINDOW)
    assert not sb.play.in_window(clock.now)


# ---------------------------------------------------------------- Leap Gouge
def test_leap_gouge_is_a_channelled_leap_used_only_when_calm(clock: Clock) -> None:
    info = {x["name"]: x for cls in combat.knowledge().values() for x in cls}
    assert combat.SkillBook.gouge_skill(info["Leap Gouge"]) and not combat.SkillBook.gouge_skill(info["Leap Slash"])
    b, sb = book(clock, KIT + ["Leap Gouge"])
    got = sb.leap_for(15.0, clock.now)
    assert got is not None and got["name"] == "Leap Gouge"
    assert sb.leap_for(6.0, clock.now) is None                      # walking is as quick from here
    assert sb.leap_for(19.8, clock.now) is None                     # past 20 less the margin
    b.attackers = lambda: {-9}                                       # something is hitting us
    assert sb.leap_for(15.0, clock.now) is None
    b.attackers = lambda: set()
    sb.on_the_move = True
    assert sb.leap_for(15.0, clock.now) is None
    sb.on_the_move = False
    sb.used[sb.cd_group(sb.skill("Kidney Strike") or {})] = clock.now
    assert sb.leap_for(15.0, clock.now + 5) is None                 # Kidney Strike's cooldown is its own


class GougeBook:
    """A book with one ready Leap Gouge (range 20, a 2.5 s channel)."""
    ok = True
    play = None

    def __init__(self) -> None:
        self.pressed: list[str] = []

    def leap_for(self, dist: float, now: float) -> dict[str, Any] | None:
        if self.pressed or dist > 20 - combat.LEAP_MARGIN:
            return None
        return {"name": "Leap Gouge", "key": "6", "page": 0, "cast": 2.5}

    def press_leap(self, x: dict[str, Any], now: float) -> tuple[str, str]:
        self.pressed.append(x["name"])
        return x["key"], x["name"]


def gouge_bot(monkeypatch: pytest.MonkeyPatch, clock: Any) -> FightBot:
    b = FightBot(entities=[monster(-1, x=115.0)])                    # 15 yards off
    straight_walk(b)
    b.skillbook = as_kind(combat.SkillBook, GougeBook())
    b.clear_shot = lambda me, mob, mid=None: True
    b.dialog = lambda: {}
    monkeypatch.setattr(fighting.beasts, "owned", no_beasts)

    def sleep(seconds: float) -> None:
        clock.now += seconds
    b.sleep = sleep
    return b


@pytest.mark.parametrize("player_in_path", [False, True])
def test_the_teleport_is_waited_for_through_its_channel(
    monkeypatch: pytest.MonkeyPatch, clock: Any, player_in_path: bool,
) -> None:
    b = gouge_bot(monkeypatch, clock)
    if player_in_path:
        b.entities.append({"id": 1001, "kind": "player", "x": 108.0, "y": b.self_["y"], "hp": 100})
        b.clear_shot = fighting.FightingMixin.clear_shot.__get__(b)
        b._map_id = 1041
        b.self_["y"] = b.entities[0]["y"] = b.entities[1]["y"] = 50.0
    began = clock.now

    def sleep(seconds: float) -> None:
        clock.now += seconds
        if clock.now - began >= 2.5:
            b.self_["x"] = 114.0                                     # the teleport, beside it
    b.sleep = sleep
    got = b._leap_in(b.snap()["entities"][0], 4.5)
    assert b.keys_pressed == ["6"] and got["id"] == -1 and b.self_["x"] == 114.0
    assert any("Leap Gouge to reach Wolf" in line for line in b.lines)


def test_a_hit_during_the_channel_ends_the_wait(monkeypatch: pytest.MonkeyPatch, clock: Any) -> None:
    b = gouge_bot(monkeypatch, clock)
    began = clock.now
    b.attackers = lambda: {-1} if clock.now - began > 0.5 else set()
    b._leap_in(b.snap()["entities"][0], 4.5)
    assert clock.now - began < 1.5                                   # not the whole 4 s


# ---------------------------------------------------------------- Shadow Steps
def speed_bot(monkeypatch: pytest.MonkeyPatch, clock: Clock, x: float) -> tuple[FightBot, list[str]]:
    _b, sb = book(clock, KIT + ["Shadow Steps"])
    b = FightBot(entities=[monster(-1, x=x)])
    b.skillbook = sb
    b.dialog = lambda: {}
    monkeypatch.setattr(fighting.beasts, "owned", no_beasts)
    return b, b.keys_pressed


def test_shadow_steps_starts_a_walk_to_a_far_monster(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    b, keys = speed_bot(monkeypatch, clock, 120.0)                   # 20 yards
    sb = b.skillbook
    assert sb is not None
    heard: list[str] = []
    monkeypatch.setattr(sb, "hear_press", heard.append)
    b._speed_to(b.snap()["entities"][0])
    assert len(keys) == 1 and any("Shadow Steps to reach Wolf" in line for line in b.lines)
    assert heard == ["Shadow Steps"]                                 # its sound read at once, not at the next fight


def test_no_shadow_steps_near_on_a_beast_or_for_another_class(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    b, keys = speed_bot(monkeypatch, clock, 108.0)                   # 8 yards: no need
    b._speed_to(b.snap()["entities"][0])
    assert keys == []
    b, keys = speed_bot(monkeypatch, clock, 120.0)
    monkeypatch.setattr(fighting.beasts, "owned", on_a_beast)
    b._speed_to(b.snap()["entities"][0])
    assert keys == []
    _b, warrior = book(clock, ["Bash", "Wind Step"])
    w = FightBot(entities=[monster(-1, x=120.0)])
    w.skillbook = warrior
    w._speed_to(w.snap()["entities"][0])
    assert w.keys_pressed == []                                       # the Warrior's walks are as before


# ---------------------------------------------------------------- a whole fight against the pretend game
def test_a_fight_opens_with_kidney_strike_and_uses_both_spenders(clock: Clock) -> None:
    from conftest import fight
    g, _b, _sb = fight(clock, KIT, seconds=12, crit=lambda name, n: n % 2 == 0)
    names = [x.rstrip("*") for x in g.log]
    assert names[0] == "Kidney Strike"
    assert "Rapid Sting" in names and "Relentless Slash" in names


# ---------------------------------------------------------------- after the reviews
def test_saving_for_shriek_gives_up_after_a_while_and_tries_again(clock: Clock) -> None:
    _b, sb = book(clock, SHRIEK_KIT, points=12)
    assert sb.play is not None
    x = sb.skill("Rapid Sting") or {}
    assert sb.play.holds(x, clock.now)
    clock.advance(assassin.HOLD_MOST + 1)
    sb.pts_at = clock.now
    assert not sb.play.holds(x, clock.now)              # the bar never got to 20: spend
    clock.advance(assassin.HOLD_REST + 1)
    sb.pts_at = clock.now
    assert sb.play.holds(x, clock.now)                  # and save again


def test_a_full_bar_is_always_spent(clock: Clock) -> None:
    _b, sb = book(clock, SHRIEK_KIT, points=20, talents=("Assassin's Determination",))
    assert sb.play is not None and sb.play.most == 22
    assert sb.play.holds(sb.skill("Rapid Sting") or {}, clock.now)
    sb.pts = 22
    assert not sb.play.holds(sb.skill("Rapid Sting") or {}, clock.now)


def test_void_shift_doesn_t_take_shriek_s_combos_even_in_a_window(clock: Clock) -> None:
    _b, sb = book(clock, SHRIEK_KIT + ["Void Shift"], points=12)
    assert sb.play is not None
    sb.play.cast("Kidney Strike", clock.now, False)
    assert sb.play.holds(sb.skill("Void Shift") or {}, clock.now)
    assert sb.play.holds(sb.skill("Rapid Sting") or {}, clock.now)
    assert sb.play.holds(sb.skill("Relentless Slash") or {}, clock.now)


def test_leap_gouge_waits_for_combos_to_spend_in_its_window(clock: Clock) -> None:
    _b, sb = book(clock, KIT + ["Leap Gouge"], points=assassin.KIDNEY_COMBOS - 1)
    assert sb.leap_for(15.0, clock.now) is None
    sb.pts = assassin.KIDNEY_COMBOS
    got = sb.leap_for(15.0, clock.now)
    assert got is not None and got["name"] == "Leap Gouge"
    sb.pts_at = clock.now - combat.POINTS_FRESH - 1           # the T key is set but no fresh reading yet
    assert sb.leap_for(15.0, clock.now) is None


def test_a_monster_walking_up_during_the_channel_is_not_attacked_yet(monkeypatch: pytest.MonkeyPatch,
                                                                     clock: Any) -> None:
    b = gouge_bot(monkeypatch, clock)
    began = clock.now

    def sleep(seconds: float) -> None:
        clock.now += seconds
        b.entities[0]["x"] = 103.0                                   # it came to us at once
    b.sleep = sleep
    b._leap_in(b.snap()["entities"][0], 4.5)
    assert clock.now - began >= 2.5                                  # the channel was left to end


def test_fan_of_knives_goes_on_two_monsters(clock: Clock) -> None:
    _b, sb = book(clock, KIT, points=16)
    sb.used[sb.cd_group(sb.skill("Kidney Strike") or {})] = clock.now
    assert picked(sb, pack=2, dist=2.0) == "Fan of Knives"


def test_a_window_on_a_dying_monster_is_fine_when_another_is_there(clock: Clock) -> None:
    _b, sb = book(clock, KIT, points=8)
    assert picked(sb, pack=2, hp=10000, maxhp=50000) == "Kidney Strike"


def test_shriek_up_still_lets_rapid_sting_go_when_it_is_up(clock: Clock) -> None:
    _b, sb = book(clock, ["Blade Strike", "Relentless Slash", "Rapid Sting", "Piercing Shriek"], points=16)
    sb.used["Piercing Shriek"] = clock.now - 5
    assert picked(sb) == "Rapid Sting"                 # Shriek multiplies the stat: Relentless still costs


# ---------------------------------------------------------------- every cast to the field log
def field_rows(kind: str) -> list[dict[str, Any]]:
    import glob
    import json
    import os

    from unclefarmer import paths
    rows: list[dict[str, Any]] = []
    for path in glob.glob(os.path.join(paths.LOGS, "field-*.jsonl")):
        with open(path, encoding="utf-8") as f:
            rows += [r for r in map(json.loads, f) if r.get("kind") == kind]
    return rows


def test_every_cast_goes_to_the_field_log_with_its_critical_hits(clock: Clock) -> None:
    g = Game(clock, KIT, crit=lambda name, n: name == "Kidney Strike")
    b = Bot(g, {"points_key": ""})
    sb = combat.SkillBook(as_parts(b))
    assert g.press("Kidney Strike")
    clock.advance(0.3)
    sb.read_casts(ME)
    clock.advance(1.5)
    assert g.press("Relentless Slash")
    clock.advance(0.3)
    sb.read_casts(ME)
    rows = field_rows("cast")
    assert [r["skill"] for r in rows] == ["Kidney Strike", "Relentless Slash"]
    kidney, slash = rows
    assert kidney["crit"] is True and kidney["crits"] == kidney["hits"] >= 1
    assert slash["crit"] is False and slash["crits"] == 0
    assert kidney["boost"] is False and slash["boost"] is True       # Kidney Strike's 10 s were on
    assert slash["points"] is None                                   # no T key: no combos to show
    assert slash["ms"] > kidney["ms"] and "streak" in slash and "shriek" in slash


def test_a_t_key_reading_goes_to_the_field_log_and_casts_carry_the_combos(clock: Clock) -> None:
    _b, sb = book(clock, KIT)
    sb.take_points({"points": {"n": 12, "age_ms": 0}})
    sb.take_points({"points": {"n": 12, "age_ms": 0}})               # the same answer again: one row
    rows = field_rows("points")
    assert [r["n"] for r in rows] == [12]
    clock.advance(0.5)
    sb._record_cast("Rapid Sting", clock.now, [[-5, 5, 40000]], True)
    cast = field_rows("cast")[-1]
    assert cast["points"] == 12 and cast["dmg"] == 40000 and cast["crits"] == 1


def test_a_cast_read_after_a_newer_reading_has_no_combos_before_it(clock: Clock) -> None:
    """A Relentless Slash at 10.0 s, a reading of 4 at 10.3 s, the cast read at 10.4 s: the 4
    already counts it, so it isn't what the combos were before."""
    _b, sb = book(clock, KIT)
    cast_at = clock.now
    clock.advance(0.3)
    sb.take_points({"points": {"n": 4, "age_ms": 0}})
    clock.advance(0.1)
    sb._record_cast("Relentless Slash", cast_at + 0.01, [[-5, 1, 30000]], False)
    assert field_rows("cast")[-1]["points"] is None


def test_the_agent_s_backlog_of_casts_isn_t_logged_again_by_a_new_book(clock: Clock) -> None:
    _b, sb = book(clock, KIT)
    sb._record_cast("Rapid Sting", clock.now - 60, [[-5, 1, 40000]], False)    # a cast of the last run
    assert field_rows("cast") == []
    sb._record_cast("Rapid Sting", clock.now + 1, [[-5, 1, 40000]], False)
    assert len(field_rows("cast")) == 1


def test_another_class_s_casts_go_to_the_log_without_the_assassin_s_fields(clock: Clock) -> None:
    g = Game(clock, ["Shadow Arrow"], crit=lambda name, n: False)
    b = Bot(g, {"points_key": ""})
    sb = combat.SkillBook(as_parts(b))
    assert sb.play is None
    sb._record_cast("Shadow Arrow", clock.now, [[-5, 1, 9000], [-6, 2, 0]], False)
    row = field_rows("cast")[-1]
    assert row["hits"] == 2 and row["crits"] == 0 and row["dmg"] == 9000 and "boost" not in row
