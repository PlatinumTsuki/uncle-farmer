"""The skill keys and talents are read again after a pause. The book was read at the first fight and
never again: a skill moved, or a talent changed, while the run was paused left the bot pressing the old
keys. The cooldowns under way and what the casts had set up stay, nothing already said is said again,
and a reading that fails or comes back empty changes nothing."""
from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

import pytest
from conftest import ME, Bot, Clock, Game, as_parts, elf_fire
from test_classplay import SoundGame

from unclefarmer.engine import combat, elf_combos
from unclefarmer.engine.botparts.reading import ReadingMixin
from unclefarmer.link import AgentError

ORC = ["Valiant Strike", "Ignore the Pain", "Bloodthirsty"]
ELF = ["Fireball", "Fire Impact", "Pyroblast"]


class Changing(Game):
    """conftest's game, whose answers about the skills and the modes a test can take over."""

    skills_answer: Any = None       # what `mem skills` says instead of the keys as they are
    modes_answer: Any = None

    def json(self, line: str) -> Any:
        if line == "mem skills" and self.skills_answer is not None:
            if isinstance(self.skills_answer, Exception):
                raise self.skills_answer
            return self.skills_answer
        if line == "mem modes" and self.modes_answer is not None:
            return self.modes_answer
        return super().json(line)


def book(clock: Clock, skills: list[str], talents: list[str] | None = None,
         profile: dict[str, Any] | None = None) -> tuple[Changing, Bot, combat.SkillBook]:
    g = Changing(clock, skills, talents or [])
    b = Bot(g, profile)
    return g, b, combat.SkillBook(as_parts(b))


def got(sb: combat.SkillBook, name: str) -> dict[str, Any]:
    x = sb.skill(name)
    assert x is not None
    return x


def keys(sb: combat.SkillBook) -> dict[str, str]:
    return {x["name"]: x["key"] for row in sb.slots.values() for x in row}


def said(b: Bot) -> list[str]:
    """The lines logged since the last look."""
    out, b.lines = b.lines, []
    return out


# ---------------------------------------------------------------- the pause itself
class PausedBot(ReadingMixin):
    """The bot's own check() round a pause: the player changes things, then presses Pause again."""

    def __init__(self, game: Changing, clock: Clock, while_paused: Callable[[], None]) -> None:
        stand_in = Bot(game)
        self.a, self.p, self.lines = game, stand_in.p, stand_in.lines
        self.ui, self.attackers, self.wait_keys_free = stand_in.ui, stand_in.attackers, stand_in.wait_keys_free
        self.following, self.follow_buffs, self.resting = None, False, False
        self.stop_event = threading.Event()
        self.paused = threading.Event()
        self.daily_stop_at, self.daily_done = 0.0, False
        self.held: set[str] = set()
        bot = self

        class Player(Clock):
            def time(self) -> float:
                return clock.now

            def wait(self, event: Any, timeout: float | None = None) -> bool:
                clock.now += 60
                while_paused()
                bot.paused.clear()
                return False

        self.clock = Player()

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)

    def let_go(self, k: str | None = None) -> None:
        pass


def paused_run(clock: Clock, change: Callable[[Changing], None]) -> tuple[Changing, PausedBot, combat.SkillBook]:
    g = Changing(clock, ORC)
    b = PausedBot(g, clock, lambda: change(g))
    b.skillbook = combat.SkillBook(as_parts(b))
    return g, b, b.skillbook


def test_a_skill_moved_while_paused_is_pressed_on_its_new_key(clock: Clock) -> None:
    def move(g: Changing) -> None:
        g.skills = ["Bloodthirsty", "Ignore the Pain", "Valiant Strike"]

    _g, b, sb = paused_run(clock, move)
    before = keys(sb)
    b.paused.set()
    b.check()
    assert b.skillbook is sb                       # a fight under way holds on to it
    assert keys(sb)["Bloodthirsty"] == before["Valiant Strike"]
    assert keys(sb)["Valiant Strike"] == before["Bloodthirsty"]


def test_a_book_not_read_yet_is_not_read_by_a_pause(clock: Clock) -> None:
    g = Changing(clock, ORC)
    b = PausedBot(g, clock, lambda: None)
    b.skillbook = None
    g.skills_answer = AssertionError("not asked")
    b.paused.set()
    b.check()
    assert b.skillbook is None


@pytest.mark.parametrize("error", [AgentError("bad reply"), OSError("input.ini")])
def test_a_reading_that_raises_keeps_what_was_known_and_the_run_goes_on(clock: Clock, allow_ignored_failures: None,
                                                                       error: Exception) -> None:
    def fail(g: Changing) -> None:
        g.skills_answer = error

    _g, b, sb = paused_run(clock, fail)
    before = keys(sb)
    b.paused.set()
    b.check()
    assert keys(sb) == before and sb.ok


# ---------------------------------------------------------------- what is kept
def test_a_cooldown_under_way_stays_wherever_the_skill_went(clock: Clock) -> None:
    g, _b, sb = book(clock, ORC)
    sb.used["Ignore the Pain"] = clock.now
    sb.refused["Bloodthirsty"] = clock.now + 100
    sb.buff_tried["Valiant Strike"] = clock.now
    g.skills = ["Ignore the Pain", "Valiant Strike", "Bloodthirsty"]
    clock.advance(20)
    sb.reread()
    assert not sb.ready(got(sb, "Ignore the Pain"), clock.now)
    assert not sb.ready(got(sb, "Bloodthirsty"), clock.now)
    assert sb.buff_tried == {"Valiant Strike": clock.now - 20}
    clock.advance(100)
    assert sb.ready(got(sb, "Ignore the Pain"), clock.now)


def test_nothing_already_said_is_said_again(clock: Clock) -> None:
    g, b, sb = book(clock, ORC)
    first = said(b)
    on_keys = next(x for x in first if "skills on keys" in x)
    sb.reread()
    assert said(b) == []                              # nothing moved: nothing to say
    g.skills = ["Bloodthirsty", "Ignore the Pain", "Valiant Strike"]
    sb.reread()
    moved = said(b)
    assert len(moved) == 1 and "skills on keys" in moved[0] and moved[0] != on_keys
    g.skills = list(ORC)
    sb.reread()
    assert said(b) == [on_keys]                       # moved back: that is news again


def test_a_skill_taken_off_the_keys_is_said_once(clock: Clock) -> None:
    g, b, sb = book(clock, ["Fireball", "Lava Armor"])
    said(b)
    g.skills = ["Fireball"]
    everything = {"combat": [{"id": 1, "name": "Fireball"}, {"id": 2, "name": "Lava Armor"}],
                  "talents": [], "attack_keys": {"1": 1}}
    g.skills_answer = everything
    sb.reread()
    assert any("learned but on no skill key" in x and "Lava Armor" in x for x in said(b))
    sb.reread()
    assert said(b) == []
    assert sb.skill("Lava Armor") is None


@pytest.mark.parametrize("answer", [
    {"error": "busy: a list changed under the reader"},
    {"error": "noplayer: not logged in"},
    {},
    [],
    {"combat": [], "talents": [], "attack_keys": {}},
    {"combat": [{"id": 1, "name": "Valiant Strike"}], "talents": [], "attack_keys": {}},
    {"combat": [{"id": 1, "name": "Valiant Strike"}], "talents": [], "attack_keys": {"1": 0, "2": 99}},
    {"combat": [{"id": 1, "name": "Valiant Strike"}], "attack_keys": {"1": 1}},
])
def test_an_unreadable_or_empty_reading_changes_nothing(clock: Clock, answer: Any) -> None:
    g, b, sb = book(clock, ORC)
    said(b)
    before, cls, talents = keys(sb), sb.cls, sb.talents
    g.skills_answer = answer
    sb.reread()
    assert (keys(sb), sb.cls, sb.talents, sb.ok) == (before, cls, talents, True)
    assert said(b) == []


def test_modes_the_game_cant_say_keep_the_swap_last_read(clock: Clock) -> None:
    g, _b, sb = book(clock, ORC)          # an Orc follows: with the swap on, Alt + key walks up
    before = keys(sb)
    assert all(k.startswith("alt+") for k in before.values())
    g.modes_answer = {"error": "busy"}
    sb.reread()
    assert keys(sb) == before
    g.modes_answer = {"swap_attack": False}
    sb.reread()
    assert not any(k.startswith("alt+") for k in keys(sb).values())


def test_the_heal_and_the_points_are_worked_out_again(clock: Clock) -> None:
    g, _b, sb = book(clock, ["Retribution"])
    assert sb.healer() is None and not sb.uses_points()
    g.skills = ["Retribution", "Heal"]
    sb.reread()
    assert (sb.healer() or {}).get("name") == "Heal"
    g.skills = ["Retribution"]
    sb.reread()
    assert sb.healer() is None
    orc, _b, sb = book(clock, ["Valiant Strike"])
    assert not sb.uses_points()
    orc.skills = ["Valiant Strike", "Flesh Cleave", "Rampage Hack"]
    sb.reread()
    assert sb.uses_points() == any(sb.cost(x) for row in sb.slots.values() for x in row) is True


# ---------------------------------------------------------------- combos, the Elf's chain, the Assassin
def test_what_the_elfs_casts_set_up_stays(clock: Clock) -> None:
    g, b, sb = book(clock, ELF, ["Blazing Combo"])
    combos, chain = sb.combos, elf_fire(sb).chain
    assert combos is not None and chain is not None
    elf_fire(sb).available_to_channel_without_penalty = True
    combos.primed["Pyroblast"] = float("inf")
    combos.built, combos.streak = 4, 2
    said(b)
    g.skills = ["Pyroblast", "Fireball", "Fire Impact"]
    sb.reread()
    assert sb.combos is combos and elf_fire(sb).chain is chain
    assert elf_fire(sb).available_to_channel_without_penalty and combos.primed == {"Pyroblast": float("inf")}
    assert (combos.built, combos.streak) == (4, 2)


def test_blazing_combo_taken_off_frees_no_channel(clock: Clock) -> None:
    g, _b, sb = book(clock, ELF, ["Blazing Combo"])
    combos = sb.combos
    assert combos is not None
    elf_fire(sb).available_to_channel_without_penalty = True
    combos.primed["Pyroblast"] = float("inf")
    g.talents = []
    sb.reread()
    assert sb.talents == frozenset()
    assert not elf_fire(sb).available_to_channel_without_penalty and not combos.primed
    assert not any(r["talent"] == elf_combos.BLAZING_COMBO for r in combos.rules)


def test_the_combos_switched_off_leave_no_freed_channel(clock: Clock) -> None:
    _g, b, sb = book(clock, ELF, ["Blazing Combo"])
    elf_fire(sb).restore_channel("Pyroblast")
    b.p["use_combos"] = False
    sb.reread()
    assert sb.combos is None and not elf_fire(sb).available_to_channel_without_penalty


@pytest.mark.parametrize("keyed", [["Retribution", "Divine Nova"],                  # no combos at all before
                                   ["Retribution", "Divine Nova", "Divine Fire"]])  # one without a talent
def test_a_talent_put_on_while_paused_brings_its_combo(clock: Clock, keyed: list[str]) -> None:
    g, b, sb = book(clock, keyed)
    said(b)
    g.talents = ["Wisdom"]
    sb.reread()
    assert sb.combos is not None and any(r["talent"] == "Wisdom" for r in sb.combos.rules)
    assert [x for x in said(b) if "combos:" in x]


def test_the_assassins_window_and_saving_stay_and_the_combo_bar_follows(clock: Clock) -> None:
    g, _b, sb = book(clock, ["Blade Strike", "Kidney Strike", "Relentless Slash"])
    play = sb.play
    assert play is not None and play.most == 20 and not play.seal_fate
    play.cast("Kidney Strike", clock.now, False)
    play.hold_since = clock.now
    g.talents = ["Assassin's Determination", "Seal Fate"]
    sb.reread()
    assert sb.play is play and play.in_window(clock.now + 1) and play.hold_since == clock.now
    assert play.most == 22 and play.seal_fate


# ---------------------------------------------------------------- silent skills
def test_a_silent_skill_put_on_a_key_while_paused_is_listened_for(clock: Clock) -> None:
    g = SoundGame(clock, ["Fireball"])
    b = Bot(g)
    sb = combat.SkillBook(as_parts(b))
    assert not sb.hearing and not g.listening
    g.skills = ["Fireball", "Scorch"]
    sb.reread()
    assert sb.silent("Scorch") and g.listening
    g.listening = ""
    sb.reread()
    assert sb.hearing and not g.listening          # the same skills: listened for already


# ---------------------------------------------------------------- every page
def test_all_skills_moved_to_the_page_left_alone_leave_none_to_press(clock: Clock) -> None:
    """A reading that does find skills on keys is taken, even when the player's "page 1 only" leaves
    the bot none of them: the old keys hold something else now."""
    g, b, sb = book(clock, ORC, profile={"skill_page_one": True})
    said(b)
    g.skills_answer = {"combat": [{"id": 1, "name": "Valiant Strike"}], "talents": [], "attack_keys": {"11": 1}}
    sb.reread()
    assert not sb.ok and sb.page_two == ["Valiant Strike"]
    assert sb.pick({"self": {"id": ME}, "entities": []}, {"id": -5}) is None
    assert any("left alone" in x for x in said(b))
