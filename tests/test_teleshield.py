# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
"""A Mage's or an Elf's teleport among monsters (engine/teleshield.py): the class's shield first;
with none, or the cast broken off all the same, on foot to a map without monsters, where the skill is
weighed again. Where there are no monsters the skill is cast at once, as before."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from conftest import as_bot, Clock, ME, returning, stand_in
from unclefarmer import atlas, settings, travel
from unclefarmer.engine import beasts, teleshield, teleskill
from unclefarmer.engine.botparts.base import Stopped

from test_classplay import SHIELD, SoundGame
from test_teleskill import Caster, LEG

ICE, MAGIC = "Ice Shield", "Magic Shield"
GIANT_ROCK = 1041                       # a city's map: west of the town nothing spawns all year
WOLF = {"kind": "monster", "hp": 500, "x": 140.0, "y": 200.0, "id": -7}


class Game(SoundGame):
    """The pretend game, whose page key turns the skill page."""

    page = 0

    def send(self, line: str) -> str:
        if line.startswith("key "):
            self.page = 1 - self.page
        return super().send(line)


class Traveller(Caster):
    """test_teleskill's Caster with a real skill book: Teleportation (or Elven Teleportation) on a
    key, the shields as the test puts them. A shield pressed is cast (reported, or - the Elf's -
    heard), unless `casts` is off."""

    def __init__(self, clock: Clock, keys: list[str], learned: list[str] | None = None, casts: bool = True,
                 monsters: bool = True) -> None:
        super().__init__()
        self.test_clock = self.clock = clock
        self.game = Game(clock, keys, learned=learned)
        self.a: Any = self.game
        self.p = dict(settings.PROFILE_DEFAULTS, hearthstone_item="Hearthstone", points_key="")
        self.skillbook = None
        self.casts = casts
        self._me = {"x": 134.0, "y": 200.0, "hp": 100, "id": ME}
        self.entities = [dict(WOLF)] if monsters else []
        self.panel, self.cursor = 2, 0
        self.pressed: list[tuple[str, str, float]] = []      # (skill, key, time) as the game took them
        self.said: list[str] = []
        self.follow_buffs, self.following, self.retreating, self.resting = False, None, False, False

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)
        if speak:
            self.said.append(line)

    def ui(self) -> dict[str, Any]:
        return {"panel": self.panel, "cursor": self.cursor, "attack_page": self.game.page}

    def panel_cursor(self, panel: int, row: int, size: int) -> bool:
        self.panel, self.cursor = panel, row
        return True

    def goto_panel(self, panel: int) -> None:
        self.panel = panel

    def wait_keys_free(self) -> None:
        pass

    def note_page_turn(self) -> None:
        pass

    def key(self, k: str, ms: int | None = None) -> None:
        super().key(k, ms)
        rows = self.game.json("mem skills")["combat"]
        if k == "space":
            name = rows[self.cursor]["name"]
        else:
            sb = self.skillbook
            assert sb is not None
            found = [x for x in sb.slots.get(self.game.page, []) if k in (x["key"], x.get("still"))]
            name = found[0]["name"] if found else k
        self.pressed.append((name, k, self.clock.time()))
        if self.casts and name == ICE:
            self.game.press(ICE)
        elif self.casts and name == MAGIC:
            self.game.sound(self.clock.time() + 0.1, SHIELD)

    def names(self) -> list[str]:
        return [name for name, _key, _at in self.pressed]


@pytest.fixture(autouse=True)
def quiet(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(teleskill.paths, "PROFILES", str(tmp_path))
    monkeypatch.setattr(beasts, "off", stand_in(beasts.off, lambda b: None))


def mage(clock: Clock, *extra: str, **kw: Any) -> Traveller:
    return Traveller(clock, ["Teleportation", *extra], **kw)


def elf_leg(b: Traveller) -> dict[str, Any]:
    b.menu, b.lands_on = ["mist gods ruins"], 1561
    return dict(LEG, skill="Elven Teleportation", place="mist gods ruins", dest=1561,
                choose=[travel.spell_choice("mist gods ruins")])


# ---------------------------------------------------------------- where monsters are
def test_a_city_s_ducks_and_event_beasts_are_no_spawn_area_but_a_field_s_monsters_are(clock: Clock) -> None:
    assert atlas.zones(GIANT_ROCK)                        # the atlas lists them...
    assert not atlas.spawn_near(GIANT_ROCK, 134, 200, teleshield.MARGIN)      # ...they are not counted
    mid = 1503                                            # Spider cave
    x1, y1, x2, y2 = atlas.zones(mid)[0]["rect"]
    assert atlas.spawn_near(mid, (x1 + x2) / 2, (y1 + y2) / 2, 0)
    assert atlas.spawn_near(mid, x1 - 5, y1, teleshield.MARGIN)


def test_a_living_monster_near_or_a_spawn_area_counts(clock: Clock) -> None:
    b = mage(clock, monsters=False)
    assert not teleshield.monsters_about(as_bot(b))
    b.entities = [dict(WOLF, hp=0), dict(WOLF, x=170.0), dict(WOLF, kind="npc"), dict(WOLF, hp=None)]
    assert not teleshield.monsters_about(as_bot(b))       # dead, far, a townsman, a thing on the ground
    b.entities = [dict(WOLF)]
    assert teleshield.monsters_about(as_bot(b))


# ---------------------------------------------------------------- the shield
def test_among_monsters_the_shield_goes_up_first(clock: Clock) -> None:
    b = mage(clock, ICE)
    assert b.cast_teleport(dict(LEG)) is True
    assert b.names() == [ICE, "Teleportation"]
    assert b.pressed[1][2] - b.pressed[0][2] >= teleshield.GCD     # past the global cooldown
    assert any("Ice Shield up first" in line for line in b.lines)


def test_with_no_monsters_the_skill_is_cast_at_once(clock: Clock) -> None:
    b = mage(clock, ICE, monsters=False)
    assert b.cast_teleport(dict(LEG)) is True and b.names() == ["Teleportation"]


def test_a_shield_on_no_key_is_cast_from_the_skills_panel(clock: Clock) -> None:
    b = mage(clock, learned=[ICE])
    assert b.cast_teleport(dict(LEG)) is True
    assert b.names() == [ICE, "Teleportation"] and b.pressed[0][1] == "space" and b.panel == 2


def test_a_shield_on_page_two_is_cast_there_and_the_page_turned_back(clock: Clock) -> None:
    filler = ["Fireball"] * 9
    b = mage(clock, *filler, ICE)                         # the eleventh key: page two
    assert b.cast_teleport(dict(LEG)) is True
    assert b.names() == [ICE, "Teleportation"] and b.game.page == 0


@pytest.mark.parametrize("why", ["not learned", "never", "emergency", "cooling down"])
def test_with_no_shield_to_raise_the_trip_goes_on_foot(clock: Clock, why: str) -> None:
    b = mage(clock, *([] if why == "not learned" else [ICE]))
    if why in ("never", "emergency"):
        b.p["skill_use"] = {ICE: why}
    if why == "cooling down":
        b.game.casts.append({"t": int((clock.now - 25) * 1000), "caster": ME, "seq": 1, "skill": "Level 3 " + ICE})
    avoid: set[Any] = set()
    failed: dict[Any, int] = {}
    b._take_spell(dict(LEG), avoid, failed)
    assert b.names() == [] and b.map_id() == GIANT_ROCK
    assert avoid == {(teleshield.ON_FOOT, GIANT_ROCK)} and failed == {}
    assert any("Ice Shield can't be cast - walking on" in line for line in b.said), b.said


def test_a_shield_still_up_for_the_whole_cast_is_not_cast_again(clock: Clock) -> None:
    b = mage(clock, ICE)                                  # it lasts 30 s: 5 s old covers the 10 s cast
    b.game.casts.append({"t": int((clock.now - 5) * 1000), "caster": ME, "seq": 1, "skill": "Level 3 " + ICE})
    assert b.cast_teleport(dict(LEG)) is True and b.names() == ["Teleportation"]


def test_a_mage_shield_the_game_does_not_report_is_taken_as_cast(clock: Clock) -> None:
    b = mage(clock, ICE, casts=False)                     # not watched in the game: it may say nothing
    assert b.cast_teleport(dict(LEG)) is True and b.names() == [ICE, "Teleportation"]
    assert b.skillbook is not None and not b.skillbook.ready(b.skillbook.skill(ICE) or {}, clock.now)


def test_the_elf_s_shield_is_heard(clock: Clock) -> None:
    b = Traveller(clock, ["Elven Teleportation", MAGIC])
    leg = elf_leg(b)
    assert b.cast_teleport(leg) is True
    assert b.names() == [MAGIC, "Elven Teleportation"]


def test_an_elf_shield_that_makes_no_sound_was_not_cast(clock: Clock) -> None:
    b = Traveller(clock, ["Elven Teleportation", MAGIC], casts=False)
    leg = elf_leg(b)
    assert b.cast_teleport(leg) == teleshield.WALK
    assert b.names() == [MAGIC]


def test_an_elf_shield_on_no_key_cannot_be_heard_and_is_taken_as_cast(clock: Clock) -> None:
    b = Traveller(clock, ["Elven Teleportation"], learned=[MAGIC], casts=False)
    leg = elf_leg(b)
    assert b.cast_teleport(leg) is True
    assert b.names() == [MAGIC, "Elven Teleportation"]


def test_a_cast_broken_off_behind_the_shield_goes_on_foot(clock: Clock) -> None:
    b = mage(clock, ICE)
    b.lands_on = None                                     # the map never changes
    avoid: set[Any] = set()
    failed: dict[Any, int] = {}
    b._take_spell(dict(LEG), avoid, failed)
    assert "fight_back" in b.lines
    assert avoid == {(teleshield.ON_FOOT, GIANT_ROCK)} and failed == {}
    assert "walking on to a map without monsters before casting Teleportation again" in b.said


def test_a_cast_broken_off_where_no_monsters_are_is_tried_again_as_before(clock: Clock) -> None:
    b = mage(clock, ICE, monsters=False)
    b.lands_on = None
    avoid: set[Any] = set()
    failed: dict[Any, int] = {}
    b._take_spell(dict(LEG), avoid, failed)
    assert avoid == set() and failed == {("skill", "Teleportation"): 1}


def test_when_nothing_but_the_skill_gets_there_it_is_cast_without_a_shield(clock: Clock) -> None:
    avoid: set[Any] = {teleshield.NO_OTHER_WAY}
    b = mage(clock)                                       # no shield learned
    b._take_spell(dict(LEG), avoid, {})
    assert b.names() == ["Teleportation"] and b.map_id() == 1121 and avoid == {teleshield.NO_OTHER_WAY}
    b = mage(clock, ICE)
    b.lands_on = None
    failed: dict[Any, int] = {}
    b._take_spell(dict(LEG), avoid, failed)               # broken off: another try, counted as before
    assert failed == {("skill", "Teleportation"): 1} and avoid == {teleshield.NO_OTHER_WAY}


def test_a_stop_while_the_shield_is_awaited_leaves_the_page_and_the_panel(
        clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    for b in (mage(clock, *["Fireball"] * 9, ICE, casts=False), mage(clock, learned=[ICE], casts=False)):
        def stop(_seconds: float, pressed: list[Any] = b.pressed) -> None:
            if pressed:                       # the wait for the game's word, after the press
                raise Stopped("stopped")

        monkeypatch.setattr(b, "sleep", stop)
        with pytest.raises(Stopped):
            b.cast_teleport(dict(LEG))
        assert b.names() == [ICE] and b.game.page == 0 and b.panel == 2


def test_the_shield_s_mana_is_counted_before_the_cast(clock: Clock) -> None:
    b = mage(clock, ICE)
    b.mp, b.potions_give = (310.0, 1000.0), 400.0         # enough for the teleport, not for both
    assert b.cast_teleport(dict(LEG)) is True
    assert b.topped == [pytest.approx(teleskill.MANA + teleskill.SHIELD_MANA)]


# ---------------------------------------------------------------- on foot, and back to the skill
def test_on_foot_until_another_map_without_monsters(clock: Clock) -> None:
    b = mage(clock, monsters=False)
    avoid: set[Any] = set()
    assert not teleshield.on_foot(as_bot(b), GIANT_ROCK, avoid)
    teleshield.go_on_foot(avoid, GIANT_ROCK)
    assert teleshield.on_foot(as_bot(b), GIANT_ROCK, avoid)          # where it was given up
    assert teleshield.on_foot(as_bot(b), 1503, avoid) and avoid      # monsters there too
    transit = 1042                                                  # Underground of Giant Rock City
    assert not atlas.zones(transit)
    assert not teleshield.on_foot(as_bot(b), transit, avoid) and avoid == set()


def test_in_a_town_the_skill_is_weighed_again(clock: Clock) -> None:
    b = mage(clock, monsters=False)
    b._me = {"x": 200.0, "y": 205.0}                                 # Giant Rock City's streets
    assert atlas.in_town(GIANT_ROCK, 200, 205)
    avoid: set[Any] = {(teleshield.ON_FOOT, 1503)}
    assert not teleshield.on_foot(as_bot(b), GIANT_ROCK, avoid) and avoid == set()


def planner(monkeypatch: pytest.MonkeyPatch, walk: list[dict[str, Any]] | None) -> Caster:
    """A Mage whose plan is the skill when skills are weighed, else `walk`."""
    def plan(*_a: Any, spells: Any = (), **_k: Any) -> Any:
        return [dict(LEG)] if spells else walk
    monkeypatch.setattr(travel, "plan_for_profile", plan)
    monkeypatch.setattr(travel, "walking_first", returning(None))       # (the walk is never the way here)
    b = Caster()
    b.__dict__["teleport_skills"] = ["Teleportation"]
    return b


def test_the_plan_on_foot_leaves_the_skill_out(monkeypatch: pytest.MonkeyPatch) -> None:
    walk = [{"do": "exit", "map": GIANT_ROCK, "exit": 0, "dest": 1121, "cell": [1, 1]}]
    b = planner(monkeypatch, walk)
    assert b._plan_legs(GIANT_ROCK, 1121, None, set())[0]["do"] == "skill"
    assert b._plan_legs(GIANT_ROCK, 1121, None, {(teleshield.ON_FOOT, GIANT_ROCK)})[0]["do"] == "exit"


def test_a_way_only_the_skill_gets_there_is_cast_after_all(monkeypatch: pytest.MonkeyPatch) -> None:
    b = planner(monkeypatch, None)
    said: list[str] = []

    def log(line: str, speak: bool = False) -> None:
        if speak:
            said.append(line)

    monkeypatch.setattr(b, "log", log)
    avoid: set[Any] = {(teleshield.ON_FOOT, GIANT_ROCK)}
    assert b._plan_legs(GIANT_ROCK, 1121, None, avoid)[0]["do"] == "skill"
    assert avoid == {teleshield.NO_OTHER_WAY}
    assert said == ["no way there on foot - the teleport is cast even without its shield"]
