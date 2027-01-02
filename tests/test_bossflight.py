# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
"""The class's own skills while walking off from a boss (engine/bossflight): shields at once, Divine
Protection when held, Shadow Cloak when struck, the Escape back from a boss it selects, and the Elf's
Invisibility once well away, with nothing done until it ends.

The ground is test_boss_range's open field; the skills go through a real SkillBook and the pretend
game, which plays a sound for the silent ones and reports the others."""

from __future__ import annotations

import contextlib
import math
from collections.abc import Callable, Generator, Sequence
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from conftest import ME, Clock, as_bot, as_parts, returning
from test_boss_range import MID, boss, field
from test_classplay import SoundGame, StruckBot

from unclefarmer.atlaslib import MapModel
from unclefarmer.clock import CLOCK
from unclefarmer.engine import bosses, bossflight, classplay, combat, hunter
from unclefarmer.engine.botparts.walking import WalkingMixin

ELF = ["Fireball", "Magic Shield", "Invisibility"]
PRIEST = ["Retribution", "Concentrated Will", "Divine Protection"]
HUNTER = ["Arcane Shot", "Escape"]
ASSASSIN = ["Blade Strike", "Shadow Steps", "Shadow Cloak"]
SILENT = {name: n for name, n in classplay.all_sounds().items()}
WALK = 4.0               # tiles a second of the pretend walk


class Fleer(StruckBot):
    """The skill book's stand-in bot, which also walks (straight to the cell, asking near() every quarter
    second), drinks on look_after and selects targets."""

    def __init__(self, clock: Clock, skills: list[str], me: tuple[float, float] = (45.0, 50.0),
                 boss_at: tuple[float, float] | None = (50.0, 50.0), **prof: Any) -> None:
        self.game = FleeGame(clock, skills, self)
        p: dict[str, Any] = {"boss_distance": 40, "boss_leave": False}
        p.update(prof)
        super().__init__(self.game, p)
        self.clock = clock
        self.x, self.y = me
        self.speed: float = 3960
        self.debuffs = 0
        self.vitals_age = 0.0
        self.hp = 100000
        self.bosses = [boss(*boss_at)] if boss_at is not None else []
        self.others: list[dict[str, Any]] = []
        self.hitting: set[int] = set()
        self.events: list[str] = []         # keys, looks after and walks, in order
        self.said: list[str] = []
        self.target: int | None = None
        self.agent_act = True
        self.in_fight = False
        self.in_instance = False
        self.look_early: Callable[[], bool] | None = None
        self.spot_no_go: list[tuple[float, float, float]] = []
        self.dialog_open = False
        self.goal = (10, 50)
        self.walks: list[tuple[int, int]] = []
        self.on_step: Callable[[], None] | None = None
        self.skillbook = combat.SkillBook(as_parts(self))

    # ------------------------------------------------------------ the world
    def me(self) -> dict[str, Any]:
        return {"id": ME, "x": self.x, "y": self.y, "hp": self.hp, "maxhp": 100000, "speed": self.speed,
                "vitals": {"debuffs": self.debuffs, "age_ms": self.vitals_age}}

    def snap(self) -> dict[str, Any]:
        me = self.me()
        return {"self": me, "entities": [me, *self.bosses, *self.others], "map": {"id": MID}}

    def attackers(self) -> set[int]:
        return self.hitting

    def ui(self) -> dict[str, Any]:
        return {"attack_page": 0, "target": self.target}

    def dialog(self) -> dict[str, Any]:
        return {"open": self.dialog_open}

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)
        if speak:
            self.said.append(line)

    def sleep(self, seconds: float) -> None:
        assert self.clock is not None
        self.clock.advance(seconds)

    def look_after(self, me: dict[str, Any] | None = None) -> dict[str, Any]:
        self.events.append("look after")      # (a potion, if one is needed)
        return self.me()

    def select_target(self, mob: dict[str, Any], by_keys: bool = False) -> bool:
        self.events.append("select %d" % mob["id"])
        self.target = mob["id"]
        return True

    def count_kills(self, snap: dict[str, Any] | None = None) -> list[int]:
        return []

    def key(self, k: str, ms: int = 60) -> None:
        sb = self.skillbook
        assert sb is not None
        name = next(x["name"] for row in sb.slots.values() for x in row if k in (x["key"], x.get("still")))
        self.events.append(name)
        self.game.cast(name)

    def walk_to(self, cell: tuple[float, float], map_change: bool = False,
                near: Callable[[dict[str, Any]], bool] | None = None) -> str:
        assert self.clock is not None
        self.walks.append((int(cell[0]), int(cell[1])))
        for _step in range(400):
            if near is not None and near(self.me()):
                self.events.append("stop")
                return "near"
            dx, dy = cell[0] - self.x, cell[1] - self.y
            d = math.hypot(dx, dy)
            if d < 0.5:
                return "arrived"
            step = min(d, WALK * 0.25)
            if self.speed:
                self.x, self.y = self.x + dx / d * step, self.y + dy / d * step
            self.clock.advance(0.25)
            if self.on_step is not None:
                self.on_step()
        return "stuck"

    def random_cell(self, map_id: int, area: Sequence[float] | None, me: dict[str, Any], radius: int = 40,
                    **_kw: Any) -> tuple[int, int] | None:
        return self.goal

    @contextlib.contextmanager
    def timed(self, phase: str) -> Generator[None]:
        yield

    # ------------------------------------------------------------ helpers
    def far(self) -> float:
        return math.hypot(self.x - self.bosses[0]["x"], self.y - self.bosses[0]["y"])

    def pressed(self) -> list[str]:
        return [e for e in self.events if e not in ("look after", "stop") and not e.startswith("select")]

    def run(self) -> bool:
        return bosses.keep_away(as_bot(self), self.snap(), MID, None, leave=False)


class FleeGame(SoundGame):
    """The pretend game: a silent skill plays its sound, Invisibility gives nothing at all (no report, no
    sound measured), the Escape jumps us away from the target, the others report their cast."""

    def __init__(self, clock: Clock, skills: list[str], bot: Fleer) -> None:
        super().__init__(clock, skills)
        self.bot = bot

    def cast(self, name: str) -> None:
        now = self.clock.now
        if name in SILENT:
            self.sound(now + 0.17, SILENT[name])
        elif name == "Escape":
            self.press(name)
            b = next(x for x in self.bot.bosses if x["id"] == self.bot.target)
            d = math.hypot(self.bot.x - b["x"], self.bot.y - b["y"])
            self.bot.x += (self.bot.x - b["x"]) / d * hunter.JUMP_BACK
            self.bot.y += (self.bot.y - b["y"]) / d * hunter.JUMP_BACK
        elif name != "Invisibility":
            self.press(name)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock()
    monkeypatch.setattr(CLOCK, "time", c.time)
    monkeypatch.setattr(CLOCK, "sleep", c.sleep)
    monkeypatch.setattr(CLOCK, "wait", c.wait)
    return c


@pytest.fixture
def ground(monkeypatch: pytest.MonkeyPatch) -> MapModel:
    return field(monkeypatch)


def flight_of(b: Fleer) -> bossflight.Flight:
    f = bossflight.start(as_bot(b), b.bosses[0])
    assert f is not None
    return f


def look(b: Fleer, f: bossflight.Flight) -> bool:
    return f.near()(b.me())


# ------------------------------------------------------------------ the table
def test_each_class_raises_only_its_own_skills() -> None:
    know = combat.knowledge()
    for cls, play in classplay.PLAYS.items():
        own = {s["name"] for s in know[cls]}
        for name, when in play.flight:
            assert name in own and when in classplay.FLIGHT_KINDS, (cls, name, when)
    got = {cls: play.flight for cls, play in classplay.PLAYS.items() if play.flight}
    assert got == {
        "Elf": (("Magic Shield", "at_once"), ("Invisibility", "hide")),
        "Priest": (("Concentrated Will", "at_once"), ("Divine Protection", "held")),
        "Witcher": (("Undying Resolve", "at_once"),),
        "Hunter": (("Escape", "jump"),),
        "Assassin": (("Shadow Steps", "at_once"), ("Shadow Cloak", "struck")),
        "Mage": (("Ice Shield", "at_once"),),
    }


def test_nothing_to_raise_gives_no_flight(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, ["Bash", "Formless"])                          # a Warrior
    assert bossflight.start(as_bot(b), b.bosses[0]) is None
    b = Fleer(clock, ELF, smart_skills=False)                       # a player who presses the keys in turn
    assert bossflight.start(as_bot(b), b.bosses[0]) is None


def deaf(b: Fleer) -> None:
    """The same bot with an agent that can't hear sounds: its skill book read again."""
    b.game.hears = False
    b.skillbook = combat.SkillBook(as_parts(b))


# ------------------------------------------------------------------ the Elf
def test_the_elf_shields_then_hides_once_well_away_and_does_nothing(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, ELF)
    hidden_at: list[float] = []
    real_cast = b.game.cast

    def cast(name: str) -> None:
        if name == "Invisibility":
            hidden_at.append(b.far())
        real_cast(name)
    b.game.cast = cast                                              # type: ignore[method-assign]
    assert b.run()
    assert b.pressed() == ["Magic Shield", "Invisibility"]
    at = b.events.index("Invisibility")
    assert b.events[at - 2:at] == ["stop", "look after"]            # stopped, a potion first, then hidden
    assert 20 <= hidden_at[0] < 24, hidden_at                       # hidden once well away, not at 40
    assert any("standing still so that Death Worm loses us" in line for line in b.said)
    sb = b.skillbook
    assert sb is not None and sb.used["Invisibility"] > 0


@pytest.mark.parametrize("heard", [True, False])
def test_the_mage_raises_ice_shield_once_walking_off(clock: Clock, ground: MapModel, heard: bool) -> None:
    """Heard by its sound, or where sounds can't be heard (an older agent): once, then left to its
    cooldown."""
    b = Fleer(clock, ["Magic Sphere", "Ice Shield", "Ice Barrier"])
    if not heard:
        deaf(b)
    assert b.run()
    assert b.pressed() == ["Ice Shield"], b.events


def test_the_mage_s_ice_shield_waits_for_the_global_cooldown_to_be_surely_over(clock: Clock,
                                                                              ground: MapModel) -> None:
    """One press, which nothing may report (no sounds heard): not while the longest global cooldown may
    still run."""
    b = Fleer(clock, ["Magic Sphere", "Ice Shield"])
    deaf(b)
    sb = b.skillbook
    assert sb is not None
    clock.advance(30.0)
    sb.last_cast, sb.press_confirmed = clock.now - 1.1, True
    f = flight_of(b)
    assert not look(b, f) and b.pressed() == []
    clock.advance(0.5)
    assert not look(b, f) and b.pressed() == ["Ice Shield"]


def test_nothing_is_done_while_hidden_then_we_walk_on(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, ELF)
    stood: list[tuple[float, tuple[float, float]]] = []
    real_sleep = b.sleep

    def sleep(seconds: float) -> None:
        real_sleep(seconds)
        if "Invisibility" in b.events:
            stood.append((clock.now, (b.x, b.y)))
    b.sleep = sleep                                                    # type: ignore[method-assign]
    assert b.run()
    assert len({p for _t, p in stood}) == 1                              # not a step
    assert stood[-1][0] - stood[0][0] >= 9.5                             # the whole of it
    after = b.events[b.events.index("Invisibility") + 1:]
    assert after == ["stop"], after                       # no key, no potion: only the next walk's end
    # the walk-off's own rule goes on: the boss is still within 40 steps, so on again
    assert len(b.walks) == 2 and b.far() >= 40


@pytest.mark.parametrize("why", ["close", "cast"])
def test_a_boss_close_again_or_casting_at_us_ends_the_hide(clock: Clock, ground: MapModel, why: str) -> None:
    b = Fleer(clock, ELF)
    real_sleep = b.sleep
    hidden_at: list[float] = []

    def sleep(seconds: float) -> None:
        real_sleep(seconds)
        if "Invisibility" in b.events:
            if not hidden_at:
                hidden_at.append(clock.now)
            elif clock.now - hidden_at[0] > 2.0:
                if why == "close":
                    b.bosses[0]["x"] = b.x + 10               # it came after us
                else:
                    b.game.casts.append({"t": int(clock.now * 1000), "caster": b.bosses[0]["id"],
                                         "skill": "Bite", "hits": [[ME, 3, 500]]})
    b.sleep = sleep                                              # type: ignore[method-assign]
    assert b.run()
    assert clock.now - hidden_at[0] < 20
    assert any("is close again - moving on" in line for line in b.lines)
    assert len(b.walks) == 2


def test_another_monster_s_cast_does_not_end_the_hide(clock: Clock, ground: MapModel) -> None:
    """The hide is there to make the boss lose us: only the boss coming close, or casting at us, ends it."""
    b = Fleer(clock, ELF)
    real_sleep = b.sleep
    hidden_at: list[float] = []

    def sleep(seconds: float) -> None:
        real_sleep(seconds)
        if "Invisibility" in b.events and not hidden_at:
            hidden_at.append(clock.now)
            b.game.casts.append({"t": int((clock.now + 1) * 1000), "caster": -9, "skill": "Bite",
                                 "hits": [[ME, 3, 500]]})
    b.sleep = sleep                                                  # type: ignore[method-assign]
    assert b.run()
    assert not any("is close again" in line for line in b.lines), b.lines


def test_the_shield_goes_up_before_the_hide_when_both_are_due(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, ELF)
    b.x = 25.0                                             # well away at once
    sb = b.skillbook
    assert sb is not None
    sb.press_confirmed, sb.last_cast = True, clock.now     # the global cooldown runs: the shield waits
    f = flight_of(b)
    assert not look(b, f) and f.pending is None and b.pressed() == []
    clock.advance(2.0)
    assert not look(b, f) and b.pressed() == ["Magic Shield"]


def test_no_hide_into_an_open_window(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, ELF)
    b.x = 25.0
    f = flight_of(b)
    look(b, f)                                             # the shield
    clock.advance(2.0)
    assert look(b, f) and f.pending is not None
    b.dialog_open = True                                   # a window opened as the walk stopped
    assert f.act() and "Invisibility" not in b.events


def test_a_hide_no_longer_possible_ends_walking_on_past_the_boss_distance(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, ELF)
    f = flight_of(b)
    look(b, f)                                             # a boss 5 steps off, a hide ready
    assert f.short_of_hide
    b.hp = 0                                               # no skill is taken now
    look(b, f)
    assert not f.short_of_hide


def test_a_skill_on_both_pages_is_pressed_on_the_page_that_is_up(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, ELF)
    f = flight_of(b)
    sb = b.skillbook
    assert sb is not None
    shield = sb.skill("Magic Shield") or {}
    sb.slots = {0: [dict(shield, key="2")], 1: [dict(shield, key="8")]}
    b.ui = lambda: {"attack_page": 1, "target": b.target}          # type: ignore[method-assign]
    clock.advance(1.0)
    found = f._ready("Magic Shield", b.me(), clock.now)
    assert found is not None and (found["page"], found["key"]) == (1, "8")


def test_invisibility_waits_for_the_shield_s_global_cooldown(clock: Clock, ground: MapModel) -> None:
    """Magic Shield is silent: its global cooldown is known once its sound is read, and Invisibility, of
    which nothing says whether it was taken, goes only after it."""
    b = Fleer(clock, ELF)
    pressed: dict[str, float] = {}
    real_cast = b.game.cast

    def cast(name: str) -> None:
        pressed[name] = clock.now
        real_cast(name)
    b.game.cast = cast                                              # type: ignore[method-assign]
    b.x = 25.0                                        # well away at once: the shield, then the hide
    b.run()
    sb = b.skillbook
    assert sb is not None
    assert pressed["Invisibility"] - pressed["Magic Shield"] >= sb.gcd(), pressed


def test_our_pet_s_cast_on_us_does_not_end_the_hide(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, ELF)
    b.kill_tracker = SimpleNamespace(own={-40})                     # type: ignore[attr-defined]
    real_sleep = b.sleep
    hidden_at: list[float] = []

    def sleep(seconds: float) -> None:
        real_sleep(seconds)
        if "Invisibility" in b.events and not hidden_at:
            hidden_at.append(clock.now)
            b.game.casts.append({"t": int((clock.now + 1) * 1000), "caster": -40, "skill": "Mend",
                                 "hits": [[ME, 6, 500]]})
    b.sleep = sleep                                                  # type: ignore[method-assign]
    assert b.run()
    assert not any("is close again" in line for line in b.lines), b.lines


def test_a_boss_come_close_while_the_cooldown_runs_is_not_hidden_from(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, ELF)
    f = flight_of(b)
    b.x = 25.0                                             # 25 steps off
    sb = b.skillbook
    assert sb is not None
    sb.pressed(sb.skill("Magic Shield") or {}, clock.now)
    real = b.look_after

    def look_after(me: dict[str, Any] | None = None) -> dict[str, Any]:
        b.bosses[0]["x"] = b.x + 12                        # it closes in while we drink
        return real(me)
    b.look_after = look_after                              # type: ignore[method-assign]
    assert look(b, f) and f.act()
    assert "Invisibility" not in b.events


def test_invisibility_is_not_cast_again_while_it_cools_down(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, ELF)
    b.run()
    b.x, b.y, b.bosses[0]["x"] = 45.0, 50.0, 50.0
    b.events.clear()
    clock.advance(30)
    b.run()
    assert "Invisibility" not in b.events and b.pressed() == []   # Magic Shield's minute runs too


@pytest.mark.parametrize("use, hp, hides", [("never", 100000, False), ("emergency", 100000, False),
                                             ("emergency", 30000, True), ("ready", 100000, True)])
def test_the_player_s_choice_for_invisibility_is_kept(clock: Clock, ground: MapModel, use: str, hp: int,
                                                      hides: bool) -> None:
    b = Fleer(clock, ELF, skill_use={"Invisibility": use})
    b.hp = hp
    b.run()
    assert ("Invisibility" in b.events) is hides
    assert "Magic Shield" in b.events


def test_the_elf_walks_on_past_a_short_boss_distance_before_hiding(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, ELF, boss_distance=10)
    b.goal = (10, 50)
    b.x = 45.0                                             # 5 steps from it
    b.run()
    assert "Invisibility" in b.events
    at = b.events.index("Invisibility")
    assert b.events[at - 2] == "stop"
    # walked past the 10 kept, to past the boss's reach
    assert 20 <= b.far()


def test_no_hide_without_a_boss_in_sight(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, ELF)
    f = flight_of(b)
    b.bosses.clear()
    look(b, f)
    assert f.pending is None and "Invisibility" not in b.events


def test_no_hide_where_standing_would_harm(clock: Clock, ground: MapModel, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import poisonmap
    b = Fleer(clock, ELF)
    monkeypatch.setattr(poisonmap, "due_now", returning(True))
    b.run()
    assert "Invisibility" not in b.events and "Magic Shield" in b.events


# ------------------------------------------------------------------ the Priest and the Sorceress
def test_concentrated_will_goes_at_once_even_while_the_cooldown_runs(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, PRIEST)
    sb = b.skillbook
    assert sb is not None
    sb.press_confirmed, sb.last_cast = True, clock.now          # the global cooldown runs
    look(b, flight_of(b))
    assert b.pressed() == ["Concentrated Will"]


def test_divine_protection_only_once_something_holds_us(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, PRIEST)
    f = flight_of(b)
    look(b, f)
    assert b.pressed() == ["Concentrated Will"]
    b.speed = 0
    look(b, f)                                                   # the first look at speed 0: not yet
    assert b.pressed() == ["Concentrated Will"]
    clock.advance(0.3)
    look(b, f)
    assert b.pressed() == ["Concentrated Will", "Divine Protection"]


def test_a_hold_gone_before_the_next_look_is_no_hold(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, PRIEST)
    f = flight_of(b)
    for speed in (0, 3960, 0, 3960, 0):
        b.speed = speed
        clock.advance(0.3)
        look(b, f)
    assert "Divine Protection" not in b.events


def test_divine_protection_is_heard_though_kept_out_of_fights(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, PRIEST)
    sb = b.skillbook
    assert sb is not None and (sb.skill("Divine Protection") or {})["use"] == "never"     # (farming)
    assert "Divine Protection" in sb._silent_on_keys()
    b = Fleer(clock, PRIEST, skill_use={"Divine Protection": "never"})
    assert b.skillbook is not None and "Divine Protection" not in b.skillbook._silent_on_keys()


def test_undying_resolve_once_the_global_cooldown_is_over(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, ["Shadow Arrow", "Undying Resolve"])
    sb = b.skillbook
    assert sb is not None
    sb.press_confirmed, sb.last_cast = True, clock.now
    f = flight_of(b)
    look(b, f)
    assert b.pressed() == []
    clock.advance(2.0)
    look(b, f)
    look(b, f)
    assert b.pressed() == ["Undying Resolve"]                    # once: heard


def test_a_silent_skill_the_game_did_not_take_is_tried_again(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, ["Shadow Arrow", "Undying Resolve"])
    b.game.cast = lambda name: None                               # type: ignore[method-assign]
    f = flight_of(b)
    for _i in range(20):
        look(b, f)
        clock.advance(0.25)
    assert b.pressed() == ["Undying Resolve"] * 2                 # 3 s apart, not at every look


# ------------------------------------------------------------------ the Assassin
def test_shadow_steps_at_once_and_shadow_cloak_once_the_boss_strikes(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, ASSASSIN)
    f = flight_of(b)
    for _i in range(8):
        look(b, f)
        clock.advance(0.25)
    assert b.pressed() == ["Shadow Steps"]
    b.hitting = {-7}                                               # another monster: not the boss
    look(b, f)
    assert b.pressed() == ["Shadow Steps"]
    b.hitting = {b.bosses[0]["id"]}
    clock.advance(2.0)
    look(b, f)
    assert b.pressed() == ["Shadow Steps", "Shadow Cloak"]


@pytest.mark.parametrize("age, cloaked", [(0.0, True), (20000.0, False)])
def test_a_debuff_read_lately_calls_for_shadow_cloak(clock: Clock, ground: MapModel, age: float,
                                                     cloaked: bool) -> None:
    b = Fleer(clock, ["Blade Strike", "Shadow Cloak"])
    b.debuffs, b.vitals_age = 1, age
    look(b, flight_of(b))
    assert ("Shadow Cloak" in b.events) is cloaked


# ------------------------------------------------------------------ the Hunter
def test_the_escape_selects_the_boss_and_jumps_back_from_it(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, HUNTER)
    assert b.run()
    at = b.events.index("Escape")
    assert b.events[:at] == ["select -1", "stop", "select -1"] or b.events[:at] == ["select -1", "stop"]
    assert b.far() >= 40                                                          # and on, away from it
    assert len(b.walks) == 2


@pytest.mark.parametrize("away, jumps", [(19.9, True), (20.0, True), (20.1, False), (35.0, False)])
def test_the_escape_waits_for_a_boss_within_the_game_s_reach(clock: Clock, ground: MapModel, away: float,
                                                            jumps: bool) -> None:
    # the game sends no targeted skill past 20 tiles: pressed farther off, Escape only stopped the walk
    b = Fleer(clock, HUNTER, me=(45.0, 50.0), boss_at=(45.0 + away, 50.0))
    f = flight_of(b)
    assert look(b, f) is jumps
    assert (f.pending is not None) is jumps
    assert (b.events != []) is jumps, b.events          # farther: not even selected


def test_no_escape_at_a_boss_gone_out_of_reach_since_the_walk_stopped(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, HUNTER)
    f = flight_of(b)
    assert look(b, f) and f.pending is not None
    b.bosses[0]["x"] = b.x + 25.0
    assert f.act()
    assert b.pressed() == []


@pytest.mark.parametrize("block", ["wall", "door", "ledge", "circle", "boss", "npc"])
def test_no_escape_over_what_we_must_not_cross(clock: Clock, ground: MapModel, block: str) -> None:
    b = Fleer(clock, HUNTER)
    if block == "wall":
        ground.walk[50, 38] = False
    elif block == "door":
        ground.portal[50, 38] = True
    elif block == "ledge":
        ground.directional = np.zeros_like(ground.walk)
        ground.directional[50, 38] = True
    elif block == "circle":
        b.spot_no_go = [(36.0, 50.0, 2.0)]
    elif block == "boss":
        b.bosses.append(boss(28.0, 50.0, i=-2))               # the jump would land next to it
    else:
        b.others = [{"id": -30, "kind": "npc", "x": 38.0, "y": 50.0, "hp": 20000000, "maxhp": 20000000}]
    f = flight_of(b)
    look(b, f)
    assert f.pending is None and b.events == [], b.events          # nothing selected either


def test_no_escape_into_a_danger_zone(clock: Clock, ground: MapModel, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import hazards
    monkeypatch.setattr(hazards, "jumps_into_zone", returning(True))
    b = Fleer(clock, HUNTER)
    f = flight_of(b)
    look(b, f)
    assert f.pending is None and b.events == []


def test_an_escape_the_game_did_not_take_is_not_jumped_again_at_once(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, HUNTER)
    b.game.cast = lambda name: None                               # type: ignore[method-assign]
    f = flight_of(b)
    for _i in range(5):                          # past the press's own wait, not past the 3 s
        if look(b, f):
            f.act()
        clock.advance(0.4)
    assert b.pressed() == ["Escape"]


def test_no_escape_when_the_boss_cannot_be_selected(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, HUNTER)
    b.agent_act = False                          # no select by id: only a boss already selected
    f = flight_of(b)
    look(b, f)
    assert f.pending is None and b.events == []
    b.target = b.bosses[0]["id"]
    assert look(b, f) and f.pending is not None


def test_the_jump_ahead_of_a_walk_leaves_the_escape_to_the_flight(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, HUNTER)
    calls: list[str] = []

    class Walker:
        skillbook = b.skillbook
        in_fight = False
        walk_only = False
        clock = b.clock
        hops_length = staticmethod(WalkingMixin.hops_length)

        def me(self) -> dict[str, Any]:
            calls.append("me")
            return {"x": 78.0, "y": 50.0}        # too short a hop left for a jump
    w: Any = Walker()
    assert WalkingMixin._jump_ahead(w, [(80, 50)]) is False and calls == ["me"]   # (looks further)
    calls.clear()
    w.__dict__["boss_flight"] = flight_of(b)
    assert WalkingMixin._jump_ahead(w, [(80, 50)]) is False and calls == []


# ------------------------------------------------------------------ what holds every flight back
@pytest.mark.parametrize("why", ["safe zone", "menu", "swift", "fight", "dead", "walk only"])
def test_nothing_is_pressed(clock: Clock, ground: MapModel, why: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import beasts
    b = Fleer(clock, ELF)
    f = flight_of(b)
    if why == "safe zone":
        b.skills_off = lambda me: True                      # type: ignore[attr-defined]
    elif why == "menu":
        b.dialog_open = True
    elif why == "swift":
        monkeypatch.setattr(beasts, "swift_ridden", returning({"kind": "swift"}))
    elif why == "fight":
        b.in_fight = True
    elif why == "walk only":
        b.walk_only = True                                  # type: ignore[attr-defined]
    else:
        b.hp = 0
    for _i in range(8):
        look(b, f)
        clock.advance(0.25)
    assert b.pressed() == []


def test_a_walk_off_from_elites_alone_raises_nothing(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, ELF, boss_at=None, skip_demonized_elites=True)
    b.others = [boss(50.0, 50.0, name="demonized Boar", i=-3)]
    assert b.run()
    assert b.pressed() == [] and b.walks


def test_the_walk_s_looks_go_on_while_held_and_are_put_back(clock: Clock, ground: MapModel) -> None:
    b = Fleer(clock, PRIEST)
    f = flight_of(b)
    with pytest.raises(RuntimeError), bossflight.walking(as_bot(b), f):
        assert b.look_early is not None and not b.look_early()
        assert b.__dict__["boss_flight"] is f
        b.look_early = None                     # (a fight on the way)
        look(b, f)
        assert b.look_early is not None
        raise RuntimeError("the walk ended badly")
    assert b.look_early is None and b.__dict__["boss_flight"] is None


# ------------------------------------------------------------------ the walk to the door
@pytest.mark.parametrize("distance, raised", [(5.0, True), (60.0, False)])
def test_the_walk_to_the_door_raises_them_only_from_a_boss_close_by(clock: Clock, ground: MapModel,
                                                                    monkeypatch: pytest.MonkeyPatch,
                                                                    distance: float, raised: bool) -> None:
    b = Fleer(clock, ELF, boss_away_farm=False)
    b.bosses = [boss(b.x + distance, 50.0)]
    door = {"stand": (10, 50), "dest": 1042}
    monkeypatch.setattr(bosses, "way_out", returning(door))
    monkeypatch.setattr(bosses, "_stand_by", returning(None))
    monkeypatch.setattr(bosses, "_wait_for", returning(60.0))
    where = [MID]
    b.map_id = lambda: where[0]                                    # type: ignore[attr-defined]
    b.travel = lambda dst: where.__setitem__(0, dst)               # type: ignore[attr-defined]
    b.set_modes = lambda: None                                     # type: ignore[attr-defined]
    b.fight_back = lambda: None                                    # type: ignore[attr-defined]
    assert bosses.leave_for_a_while(as_bot(b), MID, b.bosses[0], 40.0)
    assert ("Magic Shield" in b.events) is raised and ("Invisibility" in b.events) is raised
    assert b.walks[0] == (10, 50)                  # then on to the door
    if raised:
        assert b.walks == [(10, 50), (10, 50)]
    assert b.__dict__.get("boss_flight") is None and b.look_early is None


def test_the_fighting_walk_to_the_door_raises_them_too(clock: Clock, ground: MapModel) -> None:
    from unclefarmer.engine.botparts.farming import FarmingMixin
    b = Fleer(clock, ELF)
    b.x = 45.0
    fights: list[int] = []

    class Walker(Fleer):
        WAY_FIGHT_FOR = 120.0
        WAY_FIGHTS = 10
        WAY_CHASE = 15
        farm_filter = None

        def targets(self, *_a: Any, **_k: Any) -> list[dict[str, Any]]:
            return []

        def fight(self, mob: dict[str, Any]) -> None:
            fights.append(mob["id"])
    b.__class__ = Walker
    with bossflight.walking(as_bot(b), flight_of(b)):
        assert FarmingMixin.leave_fighting(b, (10, 50)) == "arrived"        # type: ignore[arg-type]
    assert "Magic Shield" in b.events and "Invisibility" in b.events
    assert b.walks == [(10, 50), (10, 50)] and fights == []
