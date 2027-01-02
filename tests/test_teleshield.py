# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
"""A Mage's or an Elf's teleport among monsters (engine/teleshield.py): the class's shield first;
with none, or the cast broken off all the same, on foot to a map without monsters, where the skill is
weighed again. Where there are no monsters the skill is cast at once, as before."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from conftest import as_bot, Clock, failing, ME, returning, stand_in
from unclefarmer import atlas, dangerzones, gamekeys, settings, travel
from unclefarmer.engine import beasts, combat, teleshield, teleskill, town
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
            slot = gamekeys.attack_key_list().index(k) + 10 * self.game.page
            name = self.game.skills[slot] if slot < len(self.game.skills) else k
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
    assert any("Ice Shield can't be cast - Teleportation is cast only from a map" in line for line in b.said), b.said


def test_a_shield_still_up_for_the_whole_cast_is_not_cast_again(clock: Clock) -> None:
    b = mage(clock, ICE)                                  # it lasts 30 s: 5 s old covers the 10 s cast
    b.game.casts.append({"t": int((clock.now - 5) * 1000), "caster": ME, "seq": 1, "skill": "Level 3 " + ICE})
    assert b.cast_teleport(dict(LEG)) is True and b.names() == ["Teleportation"]


def test_a_mage_shield_that_makes_no_sound_was_not_cast(clock: Clock) -> None:
    b = mage(clock, ICE, casts=False)
    assert b.cast_teleport(dict(LEG)) == teleshield.WALK and b.names() == [ICE]


def test_a_mage_shield_whose_sound_can_t_be_heard_is_taken_as_cast(clock: Clock) -> None:
    b = mage(clock, ICE, casts=False)
    b.game.hears = False                                  # an older agent: nothing says it was cast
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
    assert "Teleportation is cast again only from a map without monsters, if that is still shorter" in b.said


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
    """A Mage whose plan is the skill when it is cast from here, else `walk`."""
    def plan(*_a: Any, spells: Any = (), cast_from: Any = None, **_k: Any) -> Any:
        return [dict(LEG)] if spells and cast_from is None else walk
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


# ---------------------------------------------------------------- cast from a map without monsters
UNDERGROUND = 1042          # beside Giant Rock City: no monsters
MARGE = 1102                # rolling mountain: monsters at its edge (65, 11)
HOLY_SQUARE = 1121
MAGE_PLACES = [("Teleportation", place) for place in travel.SPELLS["Teleportation"]]


def way(cast_from: frozenset[int] | None, spells: Any = MAGE_PLACES, goal: int = HOLY_SQUARE) -> list[dict[str, Any]]:
    legs = travel.plan_for_profile(dict(settings.PROFILE_DEFAULTS), GIANT_ROCK, (134.0, 200.0), goal, None,
                                   spells=spells, cast_from=cast_from)
    assert legs is not None
    return legs


def test_the_maps_without_monsters_are_the_open_ones_with_no_spawn_area_of_their_own() -> None:
    quiet = teleshield.quiet_maps()
    assert UNDERGROUND in quiet
    assert GIANT_ROCK not in quiet and MARGE not in quiet                    # monsters spawn there
    assert all(travel.is_instance(m) is False and not atlas.lasting_zones(m) and not atlas.is_ride(m) for m in quiet)


def test_going_to_a_map_without_monsters_to_teleport_is_taken_when_shorter() -> None:
    legs = way(teleshield.quiet_maps() - {GIANT_ROCK})
    assert [leg["do"] for leg in legs] == ["exit", "skill"] and legs[0]["dest"] == UNDERGROUND
    assert way(None)[0]["do"] == "skill"                                     # (cast here, when it may be)
    walked = way(None, spells=())
    assert walked[0]["do"] == "exit" and "skill" not in [leg["do"] for leg in walked] and len(walked) > 2


def test_walking_straight_is_taken_when_it_is_the_shorter_or_no_quiet_map_is_to_be_had() -> None:
    walk = way(None, spells=())
    assert way(frozenset()) == walk                              # none to cast from: on foot all the way
    next_door = way(teleshield.quiet_maps(), goal=UNDERGROUND)
    assert next_door == way(None, spells=(), goal=UNDERGROUND)
    assert way(frozenset({GIANT_ROCK}))[0]["do"] != "skill"      # never from where we stand


def test_the_trip_given_up_among_monsters_teleports_from_the_quiet_map(clock: Clock) -> None:
    b = mage(clock, monsters=False)
    b._me = {"x": 134.0, "y": 200.0, "hp": 100, "id": ME}
    avoid: set[Any] = set()
    teleshield.go_on_foot(avoid, GIANT_ROCK)
    legs = b._plan_legs(GIANT_ROCK, HOLY_SQUARE, None, avoid)
    assert [leg["do"] for leg in legs][:2] == ["exit", "skill"] and legs[0]["dest"] == UNDERGROUND
    b._map = UNDERGROUND                                     # ... and there, the skill from where we stand
    port = travel._ports(UNDERGROUND)[0]
    b._me = {"x": port["x"], "y": port["y"], "hp": 100, "id": ME}
    assert b._plan_legs(UNDERGROUND, HOLY_SQUARE, None, avoid)[0]["do"] == "skill" and avoid == set()


def test_a_map_given_up_on_is_no_map_to_cast_from(clock: Clock) -> None:
    b = mage(clock, monsters=False)
    avoid: set[Any] = set()
    teleshield.go_on_foot(avoid, UNDERGROUND)
    teleshield.go_on_foot(avoid, GIANT_ROCK)
    cast_from = teleshield.cast_from(as_bot(b), GIANT_ROCK, avoid)
    assert cast_from is not None and UNDERGROUND not in cast_from and GIANT_ROCK not in cast_from
    assert teleshield.cast_from(as_bot(b), GIANT_ROCK, set()) is None


# ---------------------------------------------------------------- the errand's choice
def shopper(clock: Clock, use: dict[str, str] | None = None) -> Traveller:
    """A Mage on rolling mountain's monster ground, Ice Shield on a key."""
    b = mage(clock, ICE, monsters=False)
    b._map, b._me = MARGE, {"x": 65.0, "y": 11.0, "hp": 100, "id": ME}
    b.p["skill_use"] = use or {}
    b.__dict__["teleport_skills"] = ["Teleportation"]
    b.bag_rows = list                                     # pyright: ignore[reportAttributeAccessIssue]
    return b


@pytest.mark.parametrize("role", ["grocer", "storehouse"])
def test_an_errand_s_npc_is_chosen_without_the_skill_when_no_shield_can_be_raised(clock: Clock, role: str) -> None:
    shielded = town.nearest(as_bot(shopper(clock)), role)
    assert shielded is not None and shielded[0] != 1101          # the teleport makes a city as near as any
    for use in ("never", "emergency"):
        bare = town.nearest(as_bot(shopper(clock, {ICE: use})), role)
        assert bare is not None and bare[0] == 1101, bare         # the next map's, on foot
    b = shopper(clock)                                            # ... and so while it cools down
    b.game.casts.append({"t": int((clock.now - 25) * 1000), "caster": ME, "seq": 1, "skill": "Level 3 " + ICE})
    cooling = town.nearest(as_bot(b), role)
    assert cooling is not None and cooling[0] == 1101
    assert b.names() == []                                        # nothing is pressed to choose


def test_choosing_for_another_class_asks_the_game_nothing_more(clock: Clock) -> None:
    b = mage(clock)
    from_there = teleshield.for_choosing(as_bot(b), [("Some other skill", "a place")])
    b.snap = failing("no look at the game")               # pyright: ignore[reportAttributeAccessIssue]
    b.map_id = failing("no look at the game")             # pyright: ignore[reportAttributeAccessIssue]
    assert from_there(MARGE, (65.0, 11.0)) is None


def test_an_npc_only_the_skill_reaches_is_chosen_last(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    skill = [dict(LEG)]

    def plan(*_a: Any, cast_from: Any = None, **_k: Any) -> Any:
        return (None, None) if cast_from is not None else (skill, 120.0)

    monkeypatch.setattr(travel, "plan_for_profile", plan)
    b = shopper(clock, {ICE: "never"})
    legs, cost = town._planner(as_bot(b))(MARGE, (65.0, 11.0), HOLY_SQUARE, None)
    assert legs == skill and cost == 120.0 + town.NOTHING_BUT_THE_SKILL


# ---------------------------------------------------------------- the Elf's shield, as long as the cast
class Watcher(Traveller):
    """Notes where the panel stood at each key, and when windows were closed."""

    def __init__(self, clock: Clock, keys: list[str], learned: list[str] | None = None, **kw: Any) -> None:
        super().__init__(clock, keys, learned=learned, **kw)
        self.at_key: list[tuple[int, int]] = []
        self.events: list[str] = []

    def key(self, k: str, ms: int | None = None) -> None:
        self.at_key.append((self.panel, self.cursor))
        super().key(k, ms)
        self.events.append(self.pressed[-1][0])

    def close_dialogs(self, tries: int = 4) -> bool:
        self.events.append("close")
        return True

    def row(self, name: str) -> int:
        return [r["name"] for r in self.game.json("mem skills")["combat"]].index(name)


def test_an_elf_teleport_on_no_key_has_its_row_ready_before_the_shield(clock: Clock) -> None:
    b = Watcher(clock, [MAGIC], learned=["Elven Teleportation"])
    leg = elf_leg(b)
    assert b.cast_teleport(leg) is True
    assert b.names() == [MAGIC, "Elven Teleportation"]
    assert b.at_key[0] == (4, b.row("Elven Teleportation"))       # there when the shield went up
    assert b.pressed[1][2] - b.pressed[0][2] <= teleshield.GCD + 0.15     # no more than the game asks
    assert b.panel == 2


def test_an_elf_with_both_on_no_key_goes_back_to_the_teleport_s_row(clock: Clock) -> None:
    b = Watcher(clock, ["Fireball"], learned=["Elven Teleportation", MAGIC])
    leg = elf_leg(b)
    assert b.cast_teleport(leg) is True
    assert b.names() == [MAGIC, "Elven Teleportation"]
    assert b.at_key == [(4, b.row(MAGIC)), (4, b.row("Elven Teleportation"))] and b.panel == 2
    assert b.pressed[1][2] - b.pressed[0][2] <= teleshield.GCD + 0.15


def test_windows_are_closed_between_the_shield_and_the_teleport_s_key(clock: Clock) -> None:
    b = Watcher(clock, ["Teleportation", ICE])
    assert b.cast_teleport(dict(LEG)) is True
    shield, teleport = b.events.index(ICE), b.events.index("Teleportation")
    assert "close" in b.events[shield + 1:teleport]


def test_a_menu_that_doesnt_come_behind_the_shield_is_asked_again_at_once(clock: Clock) -> None:
    b = mage(clock, ICE)
    real, asked = b.wait_dialog, list[float]()

    def once(seconds: float = 3.0, want_open: bool = True) -> dict[str, Any] | None:
        asked.append(seconds)
        return None if len(asked) == 1 else real(seconds, want_open)

    b.wait_dialog = once                                  # pyright: ignore[reportAttributeAccessIssue]
    assert b.cast_teleport(dict(LEG)) is True
    assert b.names() == [ICE, "Teleportation", "Teleportation"] and len(asked) == 2


def test_a_cursor_moved_while_the_shield_takes_hold_is_put_back_right_before_space(
        clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    """The global cooldown after the shield is waited out before the cursor is checked, not after: an arrow
    pressed in the game meanwhile must not make Space cast another row of the panel."""
    b = Watcher(clock, ["Fireball"], learned=["Teleportation", ICE])
    real = b.sleep

    def moved(seconds: float) -> None:
        if b.pressed and seconds > 0.5:
            b.cursor = b.row("Fireball")               # the player's arrow, during the wait
        real(seconds)

    monkeypatch.setattr(b, "sleep", moved)
    assert b.cast_teleport(dict(LEG)) is True
    assert b.at_key[-1] == (4, b.row("Teleportation"))


def test_the_second_press_from_the_panel_puts_the_cursor_back_first(clock: Clock) -> None:
    b = Watcher(clock, ["Fireball"], learned=["Teleportation", ICE])
    real, asked = b.wait_dialog, list[float]()

    def once(seconds: float = 3.0, want_open: bool = True) -> dict[str, Any] | None:
        asked.append(seconds)
        if len(asked) == 1:
            b.cursor = b.row("Fireball")
            return None
        return real(seconds, want_open)

    b.wait_dialog = once                                  # pyright: ignore[reportAttributeAccessIssue]
    assert b.cast_teleport(dict(LEG)) is True
    assert b.at_key[-2:] == [(4, b.row("Teleportation"))] * 2


def test_a_cursor_that_wont_reach_its_row_once_behind_the_shield_is_tried_again(
        clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    b = Watcher(clock, ["Fireball"], learned=["Teleportation", ICE])
    real, failed = b.panel_cursor, list[int]()

    def stuck_once(panel: int, row: int, size: int) -> bool:
        if b.pressed and row == b.row("Teleportation") and not failed:
            failed.append(row)
            return False
        return real(panel, row, size)

    monkeypatch.setattr(b, "panel_cursor", stuck_once)
    b.cursor = b.row("Fireball")
    assert b.cast_teleport(dict(LEG)) is True and failed
    assert b.names() == [ICE, "Teleportation"]


def test_a_chat_line_open_after_the_shield_is_closed_before_the_teleport_s_key(clock: Clock) -> None:
    b = Watcher(clock, ["Teleportation", ICE])
    b.close_text_box = lambda: b.events.append("text") or True    # type: ignore[method-assign, func-returns-value]
    assert b.cast_teleport(dict(LEG)) is True
    assert "text" in b.events[b.events.index(ICE) + 1:b.events.index("Teleportation")]


def test_a_shield_the_bot_raised_a_while_ago_still_cools_down_without_a_kept_book(clock: Clock) -> None:
    b = mage(clock, ICE)
    b.p["smart_skills"] = False                           # the book is read anew: it saw no cast
    b.__dict__[teleshield.RAISED] = {ICE: clock.now - 25}
    assert not teleshield.can_shield(as_bot(b), ICE)
    b.__dict__[teleshield.RAISED] = {ICE: clock.now - 61}
    assert teleshield.can_shield(as_bot(b), ICE)


def test_only_spawn_areas_that_are_always_there_keep_the_trip_on_foot(
        clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    b = mage(clock, monsters=False)                       # a map with event spawns only: cast from again
    monkeypatch.setattr(atlas, "zones", returning([{"rect": [0, 0, 10, 10]}]))
    monkeypatch.setattr(atlas, "lasting_zones", returning([]))
    avoid: set[Any] = {(teleshield.ON_FOOT, GIANT_ROCK)}
    assert not teleshield.on_foot(as_bot(b), 1503, avoid) and avoid == set()


def test_a_poisoned_map_is_never_one_to_teleport_from(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(atlas, "lasting_zones", returning([]))
    assert dangerzones.POLSON.map in travel.open_maps()
    assert dangerzones.POLSON.map not in teleshield.quiet_maps()


# ---------------------------------------------------------------- weighed before walking out of town
VALLEY = 1631               # from its town at (107, 113) the skill is cast 44 steps off, among monsters


def in_the_valley(b: Traveller) -> Traveller:
    b._map, b._me = VALLEY, {"x": 107.0, "y": 113.0, "hp": 100, "id": ME}
    b.__dict__["teleport_skills"] = ["Teleportation"]
    b.bag_rows = list                                     # pyright: ignore[reportAttributeAccessIssue]
    return b


def test_with_no_shield_the_skill_is_given_up_before_a_step_to_its_casting_spot(clock: Clock) -> None:
    b = in_the_valley(mage(clock, monsters=False))
    b.p["skill_use"] = {ICE: "never"}
    assert teleshield.monsters_at(as_bot(b), VALLEY, (107.0, 113.0))
    walked: list[Any] = []
    b.walk_to = lambda cell, *_a, **_k: walked.append(cell)       # type: ignore[method-assign, assignment]
    avoid: set[Any] = set()
    legs = b._plan_legs(VALLEY, HOLY_SQUARE, None, avoid)
    assert legs[0]["do"] == "skill"
    b._take_spell(legs[0], avoid, {})
    assert walked == [] and b.names() == [] and avoid == {(teleshield.ON_FOOT, VALLEY)}
    assert any("Ice Shield can't be cast" in line for line in b.said), b.said
    assert b._plan_legs(VALLEY, HOLY_SQUARE, None, avoid)[0]["do"] != "skill"      # on foot from there


def test_with_a_shield_to_raise_the_skill_is_still_cast_from_there(clock: Clock) -> None:
    b = in_the_valley(mage(clock, ICE, monsters=False))
    avoid: set[Any] = set()
    assert not teleshield.unshielded_here(as_bot(b), VALLEY, dict(LEG), avoid) and avoid == set()
    assert not teleshield.unshielded_here(as_bot(b), VALLEY, {"do": "item"}, avoid)


def test_a_teleport_only_it_gets_there_is_not_given_up(clock: Clock) -> None:
    b = in_the_valley(mage(clock, monsters=False))       # no shield learned
    avoid: set[Any] = {teleshield.NO_OTHER_WAY}
    assert not teleshield.unshielded_here(as_bot(b), VALLEY, dict(LEG), avoid)


def test_with_no_shield_a_menu_that_doesnt_come_is_asked_once_as_before(clock: Clock) -> None:
    b = mage(clock, monsters=False)
    b.menu = None
    assert b.cast_teleport(dict(LEG)) is None
    assert b.names() == ["Teleportation"]


def test_a_stop_in_the_wait_after_the_shield_leaves_the_page_and_the_panel(
        clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    b = mage(clock, *["Fireball"] * 9, ICE)               # the shield on page two, the teleport on page one
    other = Watcher(clock, ["Fireball"], learned=["Teleportation", ICE])
    for bot in (b, other):
        def stop(seconds: float, pressed: list[Any] = bot.pressed, real: Any = bot.sleep) -> None:
            if pressed and seconds > 0.5:                 # the global cooldown, after the shield
                raise Stopped("stopped")
            real(seconds)

        monkeypatch.setattr(bot, "sleep", stop)
        with pytest.raises(Stopped):
            bot.cast_teleport(dict(LEG))
        assert bot.names() == [ICE] and bot.game.page == 0 and bot.panel == 2


# ---------------------------------------------------------------- a book read for the shield alone
def test_a_shield_raised_a_moment_ago_is_accepted_with_smart_skills_off(clock: Clock) -> None:
    b = mage(clock, ICE)
    b.p["smart_skills"] = False                           # no book is kept between the tries
    b.menu = None
    assert b.cast_teleport(dict(LEG)) is None             # no menu: another try
    b.menu = ["holy blood square"]
    assert b.cast_teleport(dict(LEG)) is True
    assert b.names().count(ICE) == 1


def test_the_teleport_s_shield_is_never_said_to_be_never_used(clock: Clock) -> None:
    b = Traveller(clock, ["Teleportation"], learned=[ICE])
    b.p["smart_skills"] = False
    assert b.cast_teleport(dict(LEG)) is True
    assert b.names() == [ICE, "Teleportation"]
    assert not [line for line in b.lines if "never used" in line], b.lines


@pytest.mark.parametrize(("profile", "missing"), [({}, False), ({"use_teleport_skills": False}, True),
                                                  ({"skill_use": {ICE: "emergency"}}, True)])
def test_the_shield_the_teleport_casts_is_no_missing_skill(
        clock: Clock, profile: dict[str, Any], missing: bool) -> None:
    b = Traveller(clock, ["Fireball"], learned=["Teleportation", ICE])
    b.p.update(profile)
    combat.SkillBook(as_bot(b))
    assert any(ICE in line for line in b.said if "never used" in line) is missing, b.said
    # ... yet never cast in a fight from there: said too, as it is the class's main defence
    assert any(ICE in line for line in b.said if "only used before a teleport" in line) is not missing, b.said


def test_a_quiet_book_says_nothing(clock: Clock) -> None:
    b = Traveller(clock, ["Fireball"], learned=["Teleportation", ICE])
    b.p["use_teleport_skills"] = False
    combat.SkillBook(as_bot(b), quiet=True)
    assert b.lines == []
