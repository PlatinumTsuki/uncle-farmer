"""With "With no pet ticked, take out my highest pet": the pet list has no level, so each pet's
description is read once (the panel's cursor onto it) and the highest one comes out."""

from __future__ import annotations

from typing import Any

import pytest

from conftest import as_bot, Clock, stand_in

from unclefarmer import settings
from unclefarmer.engine import dungeon, pets


def pet(pid: int, name: str, usable_at: float = 0.0) -> dict[str, Any]:
    return {"id": pid, "name": name, "usable_at": usable_at}


class Agent:
    def __init__(self, bot: Bot) -> None:
        self.b = bot

    def json(self, line: str) -> Any:
        if line == "mem pets":
            return [dict(r) for r in self.b.rows]
        verb, _sp, rest = line.partition(" ")
        if verb == "said":
            since = int(rest or 0)
            return {"now": int(self.b.clock.time() * 1000),
                    "said": [{"t": t, "text": s} for t, s in self.b.said if t > since]}
        return {"error": "unknown"}


class Bot:
    """What pets.keep_out uses. The game answers a pet's description when the panel's cursor lands on
    it, and summons (or recalls) it on the use key."""

    def __init__(self, rows: list[dict[str, Any]], levels: dict[int, int], p: dict[str, Any] | None = None) -> None:
        self.clock = Clock()
        self.p = {**settings.PROFILE_DEFAULTS, "pet_best": True, "use_key": "enter", "bag_down": "down", **(p or {})}
        self.rows = rows
        self.levels = levels                       # pet id -> the level its description says
        self.said: list[tuple[int, str]] = []
        self.a = Agent(self)
        self.pets_refused: dict[int, float] = {}
        self.in_fight = False
        self.hitting: set[int] = set()
        self.menu = False
        self.panel = 0
        self.cursor = 0
        self.read: list[int] = []                  # pet ids whose description was asked for
        self.lines: list[tuple[str, bool]] = []
        self.takes = True                          # False: the game doesn't summon
        self.after_read: Any = None

    def sleep(self, s: float) -> None:
        self.clock.advance(s)

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append((line, speak))

    def attackers(self) -> set[int]:
        return self.hitting

    def dialog(self) -> dict[str, Any]:
        return {"open": self.menu}

    def goto_panel(self, panel: int) -> dict[str, Any]:
        self.panel = panel
        return {"panel": panel, "cursor": self.cursor}

    def panel_cursor(self, panel: int, index: int, size: int) -> bool:
        self.panel = panel
        if self.cursor != index:
            self.cursor = index
            self._land()
        return True

    def _land(self) -> None:
        r = self.rows[self.cursor]
        self.read.append(r["id"])
        self.clock.advance(0.05)
        level = self.levels.get(r["id"])
        if level is not None:
            kind_name = r["name"].replace(">><<", "")
            self.said.append((int(self.clock.time() * 1000),
                              "%s, level %d, male, amiability 90.0, HP 100/100, MP 50/50, skill: bite" % (kind_name, level)))
        if self.after_read is not None:
            self.after_read(self)

    def key(self, k: str, ms: int | None = None) -> None:
        if k == "down":
            self.cursor = (self.cursor + 1) % len(self.rows)
            self._land()
        elif k == "enter" and self.takes:
            r = self.rows[self.cursor]
            r["usable_at"] = -1 if r["usable_at"] >= 0 else self.clock.time() + 120

    def out(self) -> int | None:
        return next((r["id"] for r in self.rows if r["usable_at"] < 0), None)

    def text(self) -> str:
        return "\n".join(line for line, _s in self.lines)


@pytest.fixture(autouse=True)
def no_beast(monkeypatch: pytest.MonkeyPatch) -> None:
    def nothing(b: Any, purpose: Any) -> bool:
        return False
    monkeypatch.setattr(pets.beasts, "ensure", stand_in(pets.beasts.ensure, nothing))


def three() -> list[dict[str, Any]]:
    return [pet(11, "Cat>><< Mittens"), pet(12, "Hound>><< Rex"), pet(13, "Frog>><< Hop")]


def keep(b: Bot, after: float = pets.CHECK_EVERY + 0.1) -> None:
    b.clock.advance(after)
    pets.keep_out(as_bot(b))


def test_the_highest_pet_comes_out() -> None:
    b = Bot(three(), {11: 20, 12: 63, 13: 40})
    keep(b)
    assert b.out() == 12
    assert set(b.read) >= {11, 12, 13}
    assert b.p["pets"] == []                       # the player's ticks are never written
    assert pets.chosen(as_bot(b)) == ["Hound>><< Rex", "Frog>><< Hop", "Cat>><< Mittens"]


def test_each_level_is_read_once_a_run() -> None:
    b = Bot(three(), {11: 20, 12: 63, 13: 40})
    keep(b)
    b.read.clear()
    keep(b)
    keep(b)
    assert b.read == []


def test_off_nothing_is_read_or_taken() -> None:
    b = Bot(three(), {11: 20, 12: 63, 13: 40}, {"pet_best": False})
    keep(b)
    assert b.out() is None and b.read == [] and b.lines == []


def test_a_ticked_pet_goes_first() -> None:
    b = Bot(three(), {11: 20, 12: 63, 13: 40}, {"pets": [{"name": "Cat>><< Mittens", "use": True}]})
    keep(b)
    assert b.out() == 11
    assert 12 not in b.read and 13 not in b.read


def test_a_dungeon_run_s_own_choice_is_respected() -> None:
    none = Bot(three(), {11: 20, 12: 63, 13: 40})
    none.pets_for_run = []                          # type: ignore[attr-defined]
    keep(none)
    assert none.out() is None and none.read == []
    one = Bot(three(), {11: 20, 12: 63, 13: 40})
    one.pets_for_run = ["Frog>><< Hop"]             # type: ignore[attr-defined]
    keep(one)
    assert one.out() == 13 and 12 not in one.read


def test_a_tie_goes_by_the_list_s_order() -> None:
    b = Bot(three(), {11: 40, 12: 20, 13: 40})
    keep(b)
    assert b.out() == 11


def test_the_only_pet_needs_no_reading() -> None:
    b = Bot([pet(11, "Cat>><< Mittens")], {})
    keep(b)
    assert b.out() == 11


def test_no_pet_at_all_does_nothing() -> None:
    b = Bot([], {})
    keep(b)
    assert b.read == [] and b.lines == []


def test_the_best_one_dead_the_next_comes_out_then_gives_way() -> None:
    rows = three()
    b = Bot(rows, {11: 20, 12: 63, 13: 40})
    rows[1]["usable_at"] = b.clock.time() + 600
    keep(b)
    assert b.out() == 13
    keep(b, 700)
    assert b.out() == 12


def test_two_pets_of_one_name_go_by_their_own_level() -> None:
    b = Bot([pet(11, "Cat>><< Mittens"), pet(12, "Cat>><< Mittens")], {11: 63, 12: 5})
    keep(b)
    assert b.out() == 11
    keep(b)
    assert b.out() == 11                            # the namesake is not taken for it


def test_a_description_that_never_comes_takes_no_pet_and_says_so_once() -> None:
    b = Bot(three(), {})
    keep(b)
    keep(b)
    assert b.out() is None
    assert b.text().count("couldn't read the level") == 1
    b.levels = {11: 20, 12: 63, 13: 40}
    keep(b)                                         # not before DESCRIBE_RETRY
    assert b.out() is None
    keep(b, pets.DESCRIBE_RETRY)
    assert b.out() == 12


def test_a_pet_without_a_description_is_left_out_until_it_has_one() -> None:
    b = Bot(three(), {11: 20, 13: 40})
    keep(b)
    assert b.out() == 13
    b.levels[12] = 63
    keep(b, pets.DESCRIBE_RETRY)
    assert b.out() == 12


def test_not_read_in_a_fight_under_attack_or_with_a_menu_open() -> None:
    for busy in ("in_fight", "hitting", "menu"):
        b = Bot(three(), {11: 20, 12: 63, 13: 40})
        setattr(b, busy, {-1} if busy == "hitting" else True)
        keep(b)
        assert b.read == [] and b.out() is None, busy
        setattr(b, busy, set() if busy == "hitting" else False)
        keep(b)
        assert b.out() == 12, busy


def test_an_attack_between_two_pets_stops_the_reading_which_goes_on_later() -> None:
    b = Bot(three(), {11: 20, 12: 30, 13: 63})
    b.cursor = 2

    def strike(bot: Bot) -> None:
        bot.hitting = {-1}
        bot.after_read = None
    b.after_read = strike
    keep(b)
    assert b.out() is None                          # the third wasn't looked at yet: nothing is chosen
    b.hitting = set()
    keep(b)
    assert b.out() == 13


def test_a_pet_the_game_refuses_gives_way_to_the_next() -> None:
    b = Bot(three(), {11: 20, 12: 63, 13: 40})
    b.takes = False
    keep(b)
    assert b.out() is None and 12 in b.pets_refused
    b.takes = True
    keep(b)
    assert b.out() == 13


def test_a_pet_already_out_gives_way_to_a_higher_one() -> None:
    rows = three()
    rows[0]["usable_at"] = -1
    b = Bot(rows, {11: 20, 12: 63, 13: 40})
    keep(b)
    assert b.out() == 12


def test_a_pet_out_whose_level_is_unknown_is_not_put_away_on_a_guess() -> None:
    rows = three()
    rows[1]["usable_at"] = -1
    b = Bot(rows, {11: 20, 13: 40})
    keep(b)
    assert b.out() == 12
    b.levels[12] = 5                                # read at last, and lower: it gives way now
    keep(b, pets.DESCRIBE_RETRY)
    assert b.out() == 13


def test_the_description_of_the_pet_summoned_is_asked_again_if_the_cursor_was_on_it() -> None:
    b = Bot(three(), {11: 20, 12: 30, 13: 63})       # the last one read is the one summoned
    keep(b)
    assert b.out() == 13
    assert b.pet_described == {}                     # type: ignore[attr-defined]
    b2 = Bot(three(), {11: 20, 12: 63, 13: 30})
    keep(b2)
    assert list(b2.pet_described) == [12]            # type: ignore[attr-defined]


def test_the_dungeon_door_reads_the_levels_and_takes_the_highest(monkeypatch: pytest.MonkeyPatch) -> None:
    b = Bot(three(), {11: 20, 12: 63, 13: 40})

    def nothing(b: Any) -> None:
        pass
    monkeypatch.setattr(pets, "describe", stand_in(pets.describe, nothing))
    dungeon.pet_ready(as_bot(b))
    assert b.out() == 12


def test_wants_one_only_with_a_pet_to_take() -> None:
    assert pets.wants_one(as_bot(Bot(three(), {})))
    assert not pets.wants_one(as_bot(Bot([], {})))
    assert not pets.wants_one(as_bot(Bot(three(), {}, {"pet_best": False})))
