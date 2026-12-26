"""Watching over a secret room visit, and practising there when the potions run out."""

from __future__ import annotations

import threading
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
import test_chores

from conftest import Clock, as_bot, returning
from test_chores import Game, cfg, room_game
from test_corpses import Game as CorpseGame, theirs

from unclefarmer import atlas, stats
from unclefarmer.engine import chores, corpses, secretroom, town
from unclefarmer.engine.botparts.base import DayOver, GameBroken, GameLost, Respawned, Stopped, WrongCharacter
from unclefarmer.engine.botparts.farming import FarmingMixin
from unclefarmer.engine.botparts.health import HealthMixin

HALF = 1800.0
world = test_chores.world      # the pretend town, instructor and room (a fixture)


class Bag:
    """What a look at the bag in a room asks of the bot; thrown/stored say what each takes off."""

    def __init__(self, load: int = 100, **profile: Any) -> None:
        self.clock = Clock()
        self.p: dict[str, Any] = {"bag_full_at": 100, "when_bag_full": "stop", **profile}
        self.load, self.thrown, self.stored = load, 0, 0
        self.last_sheet = 0.0
        self.load_share = 0.0
        self.load_seen: list[Any] = ["the farm's own"]
        self.lines: list[str] = []
        self.trips = 0

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)

    def refresh_sheet(self, force: bool = False) -> dict[str, Any]:
        self.last_sheet = self.clock.time()
        return {"load": self.load, "maxload": 100}

    def lighten_bag(self, sheet: dict[str, Any], full: float) -> tuple[dict[str, Any], float, bool]:
        self.load -= self.thrown
        return {"load": self.load, "maxload": 100}, float(self.load), bool(self.thrown)

    def settle_load(self, sheet: dict[str, Any], full: float) -> tuple[dict[str, Any], float]:
        return {"load": self.load, "maxload": 100}, float(self.load)


@pytest.fixture
def storehouse(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """The room's storehouse: each visit takes b.stored off the load."""
    seen: list[Any] = []

    def store_at(b: Bag, house: Any) -> int:
        seen.append(house)
        b.load -= b.stored
        return 1 if b.stored else 0
    monkeypatch.setattr(town, "store_at", store_at)
    monkeypatch.setattr(secretroom, "house", returning((209, secretroom.STORE, 111.0, 100.0)))
    return seen


def look(b: Bag, visit: secretroom.Visit, practising: bool = True) -> str:
    return secretroom.look_bag(as_bot(b), visit, practising)


@pytest.mark.parametrize("what, why", [("stop", "full"), ("unload", "unload"), ("nothing", "")])
def test_a_bag_that_stays_full_follows_the_players_setting(
        storehouse: list[Any], monkeypatch: pytest.MonkeyPatch, what: str, why: str) -> None:
    from unclefarmer.engine import restarts
    monkeypatch.setattr(restarts, "put_off", returning(False))
    b = Bag(when_bag_full=what)
    visit = secretroom.Visit()
    assert look(b, visit) == why and len(storehouse) == 1
    if what == "nothing":
        assert look(b, visit) == "" and sum("practising on" in ln for ln in b.lines) == 1


def test_no_town_trip_with_the_server_about_to_restart(storehouse: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import restarts
    monkeypatch.setattr(restarts, "put_off", returning(True))
    assert look(Bag(when_bag_full="unload"), secretroom.Visit()) == ""


def test_throwing_or_storing_enough_keeps_us_in_the_room(storehouse: list[Any]) -> None:
    b = Bag()
    b.thrown = 30
    assert look(b, secretroom.Visit()) == "" and storehouse == []        # thrown away: no walk to the storehouse
    b = Bag()
    b.stored = 30
    assert look(b, secretroom.Visit()) == "" and len(storehouse) == 1


def test_a_short_wait_leaves_the_setting_to_the_farm(storehouse: list[Any]) -> None:
    b = Bag(when_bag_full="stop")
    assert look(b, secretroom.Visit(), practising=False) == "" and len(storehouse) == 1


def test_an_unread_or_unknown_load_throws_and_stores_nothing(storehouse: list[Any]) -> None:
    b = Bag(load=-1)
    assert look(b, secretroom.Visit()) == "" and storehouse == []


def test_the_rooms_full_bag_readings_are_its_own(storehouse: list[Any]) -> None:
    """A hair under the mark with the assistant killing on: full after the readings span a minute.
    The farm's readings (counted with our kills) are neither used nor touched."""
    b = Bag(load=99)
    visit = secretroom.Visit()
    out: list[str] = []
    for kills in (0, 3, 9, 12):
        visit.note("The assistant has killed %d monsters for you" % kills, b.clock.time())
        out.append(look(b, visit))
        b.clock.now += 30.0
    assert out[:2] == ["", ""] and "full" in out
    assert b.load_seen == ["the farm's own"]


def test_the_kills_of_a_visit_are_the_managers_count(monkeypatch: pytest.MonkeyPatch) -> None:
    visit = secretroom.Visit(left=60.0)
    for stay, counts in enumerate(((0, 7), (2, 5))):
        visit.begin(stay * 100.0)
        for n in counts:
            visit.note("The assistant has killed %d monsters for you" % n, stay * 100.0)
        visit.leave(stay * 100.0 + 10)
    assert visit.kills() == 10 and visit.left == 40.0
    visit.begin(300.0)
    visit.note("killed", 300.0)                                      # nothing to read: nothing added
    visit.note("The assistant has killed 9 monsters for you", 300.0)
    visit.note("The assistant has killed 2 monsters for you", 300.0)     # a count that started over
    assert visit.kills() == 12


def test_a_manager_that_doesnt_answer_is_passed_over_but_a_stop_is_not() -> None:
    b = Bag()
    b.stop_event = threading.Event()  # type: ignore[attr-defined]
    stop = Stopped("couldn't talk to the Manager")

    def read(_b: Any) -> tuple[str, bool]:
        raise stop
    visit = secretroom.Visit(read=read)
    secretroom.read(as_bot(b), visit)
    assert any("didn't answer" in ln for ln in b.lines)
    stop.final = True
    with pytest.raises(Stopped):
        secretroom.read(as_bot(b), visit)


# ---------------------------------------------------------------------------------------- the visit
def waiting(world: type[Game], **over: Any) -> tuple[Game, Any]:
    """A share visit which has to wait for the next half hour in the room."""
    g, _state = room_game(world)
    g.clock.now = 1000 * HALF - 120
    return g, cfg(secret_room=True, **over)


def test_home_asked_by_private_message_is_done_while_waiting(world: type[Game]) -> None:
    g, c = waiting(world)
    home = Stopped("went home as Bob asked", final=True)
    home.asked = True

    def ask() -> None:
        raise home
    g.run_requests = ask  # type: ignore[method-assign]
    with pytest.raises(Stopped):
        chores.share_visit(as_bot(g), c)
    assert g.left is True and g.clock.now < 1000 * HALF - 100          # at once, not after the visit


@pytest.mark.parametrize("seen, left", [([{"kind": "player", "name": "Bob", "x": 1, "y": 0}], False), ([], True)])
def test_a_come_keeps_us_in_the_room_only_beside_them(world: type[Game], seen: list[Any], left: bool) -> None:
    g, c = waiting(world)
    came = Stopped("went to Bob as they asked", final=True)
    came.stay, came.friend = True, "Bob"

    def ask() -> None:
        raise came
    g.run_requests = ask  # type: ignore[method-assign]
    g.snap = lambda: {"self": {"x": 0, "y": 0}, "entities": seen}  # type: ignore[attr-defined]
    with pytest.raises(Stopped):
        chores.share_visit(as_bot(g), c)
    assert g.left is left


@pytest.mark.parametrize("gone", [GameLost("gone"), WrongCharacter("another one"), GameBroken("out of memory")])
def test_nothing_is_pressed_once_the_game_is_lost(world: type[Game], gone: Stopped) -> None:
    g, c = waiting(world)

    def lost() -> None:
        raise gone
    g.run_requests = lost  # type: ignore[method-assign]
    with pytest.raises(Stopped) as e:
        chores.share_visit(as_bot(g), c)
    assert e.value is gone and g.left is False


def test_a_call_home_is_done_while_practising_too(world: type[Game]) -> None:
    g, c = waiting(world)
    home = Stopped("went home as Bob asked", final=True)
    home.asked = True

    def ask() -> None:
        if g.clock.now > 1000 * HALF + 200:          # both shares made: the plain practice now
            raise home
    g.run_requests = ask  # type: ignore[method-assign]
    with pytest.raises(Stopped) as e:
        chores.share_visit(as_bot(g), c, practise=10)
    assert e.value is home and g.left is True and g.clock.now < 1000 * HALF + 300


def test_already_in_the_room_no_instructor_is_asked(world: type[Game]) -> None:
    g, c = waiting(world)
    g.mid = 209
    chores.share_visit(as_bot(g), c)
    assert "instructor" not in g.talked and g.left is True


def test_no_assistant_means_out_again_with_the_reason(world: type[Game]) -> None:
    g, c = waiting(world)
    g.pages[chores.MANAGER] = [("The assistants are resting", None)]
    with pytest.raises(Stopped, match="summoned no assistant"):
        chores.share_visit(as_bot(g), c, practise=60)
    assert g.left is True


def test_with_no_practice_time_left_the_room_is_not_entered_for_potions(world: type[Game]) -> None:
    g, state = room_game(world)
    rows: Any = g.pages["rooms"]
    g.pages["rooms"] = [("Today's secret room training time is 0 seconds, and you can enter 3 more times", None),
                        *rows[1:]]
    with pytest.raises(Stopped, match="training time is 0 seconds"):
        chores.practise_for_potions(as_bot(g))
    assert state.entered is None


def test_practice_stops_at_the_drop_time_kept(world: type[Game]) -> None:
    g, c = waiting(world)
    g.drop_to_farm = lambda sheet: (600.0, 100.0 if g.clock.now < 1000 * HALF - 60 else 0.0)  # type: ignore[method-assign]
    chores.share_visit(as_bot(g), c, practise=60)
    assert g.left is True and g.clock.now < 1000 * HALF
    assert any("drop time" in ln for ln in g.lines)


def test_a_drop_time_already_down_means_a_share_only(world: type[Game]) -> None:
    g, state = room_game(world)
    g.clock.now = 1000 * HALF + 300
    g.drop_to_farm = lambda sheet: (100.0, -5.0)  # type: ignore[method-assign]
    chores.share_visit(as_bot(g), cfg(secret_room=True), practise=60)
    assert len(state.shared) == 1 and g.left is True and g.clock.now < 1000 * HALF + 400


def test_the_assistants_kills_are_told_and_kept(world: type[Game]) -> None:
    g, _state = room_game(world)
    g.clock.now = 1000 * HALF + 300
    kept: list[int] = []
    g.tally = SimpleNamespace(note_assistant_kills=kept.append, update=returning(None))  # type: ignore[attr-defined]
    chores.share_visit(as_bot(g), cfg(secret_room=True), practise=1)
    assert any("the assistant killed" in ln for ln in g.lines)
    assert kept == [] or kept[0] > 0


def test_a_death_on_the_way_is_a_chore_note_not_a_crash(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    def died(*_a: Any, **_kw: Any) -> None:
        raise Respawned()
    monkeypatch.setattr(chores, "share_visit", died)
    g, _state = room_game(world)
    out = chores.run(as_bot(g), cfg(secret_room=True))
    assert "died" in out[0][1]


def test_no_entry_without_practice_time_when_only_practice_is_wanted() -> None:
    assert chores._no_time("0 seconds") and not chores._no_time("2 hours 0 minutes 5 seconds")  # pyright: ignore[reportPrivateUsage]
    assert not chores._no_time("unknown")  # pyright: ignore[reportPrivateUsage]


# ---------------------------------------------------------------------------------------- corpses
def test_in_a_room_every_fresh_corpse_is_taken_though_monsters_hit() -> None:
    g = CorpseGame()
    g.hostile = {-9}
    for mid in range(-30, -20):          # ten of them, none ours, corpse_all off, more than the farm's cap
        theirs(g, mid)
    st = corpses.state(as_bot(g))
    for _n in range(10):
        assert corpses.harvest(as_bot(g), g.snap(), room=True)
    assert len(g.casts_sent()) == 10 and st.room
    assert corpses.harvest(as_bot(g), g.snap()) is False               # back on the farm: today's rules


def test_in_a_room_a_corpse_further_off_is_walked_to_with_no_fight_back() -> None:
    g = CorpseGame()
    g.spot_no_go = [(115.0, 100.0, 5.0)]  # type: ignore[attr-defined]  # a farm spot's circle: it has no map
    theirs(g, -40, x=115.0)
    modes: list[bool] = []
    g.on_walk = lambda: modes.append(getattr(g, "walk_only", False))
    assert corpses.harvest(as_bot(g), g.snap(), room=True)
    assert g.walks == [(115.0, 100.0)] and modes == [True]
    assert g.casts_sent() == ["cast 21 -40"] and getattr(g, "walk_only", None) is False


def test_in_a_room_with_walking_off_only_the_corpses_in_reach_are_taken() -> None:
    g = CorpseGame()
    g.p["corpse_walk"] = False
    theirs(g, -40, x=115.0)
    theirs(g, -41, x=103.0)
    assert corpses.harvest(as_bot(g), g.snap(), room=True)
    assert not corpses.harvest(as_bot(g), g.snap(), room=True)
    assert g.walks == [] and g.casts_sent() == ["cast 21 -41"]


# ---------------------------------------------------------------------------------------- out of potions
@pytest.mark.parametrize("on, farming, instance, wanted", [
    (False, True, False, False), (True, True, False, True), (True, False, False, False), (True, True, True, False)])
def test_practice_is_only_for_a_farm_outside_a_dungeon_and_when_asked(
        on: bool, farming: bool, instance: bool, wanted: bool) -> None:
    b = SimpleNamespace(p={"practise_when_out_of_potions": on}, farm_filter=(None,) if farming else None,
                        in_instance=instance, _potions_stopped=False, _reserve_blocks=returning(False),
                        log=returning(None))
    with pytest.raises(Stopped) as e:
        HealthMixin._stop_out_of(as_bot(b), "hp", "red")  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    assert e.value.final and bool(getattr(e.value, "practise", "")) is wanted


class Practiser:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.practising_without: list[str] = []
        self.stop_event = threading.Event()
        self.tally = None
        self.defended = 0

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)

    def defend(self) -> None:
        self.defended += 1

    def _practise_instead(self, kind: str) -> None:
        FarmingMixin._practise_instead(as_bot(self), kind)  # pyright: ignore[reportPrivateUsage, reportArgumentType]


@pytest.mark.parametrize("failure", [Respawned(), Stopped("no free room"), None])
def test_out_of_potions_tries_the_room_and_gives_up_without_farming_on(
        monkeypatch: pytest.MonkeyPatch, failure: Exception | None) -> None:
    tries: list[int] = []

    def practise(_b: Any) -> None:
        tries.append(1)
        if failure is not None:
            raise failure
    monkeypatch.setattr(chores, "practise_for_potions", practise)
    monkeypatch.setattr(stats, "reading", returning(None))
    b = Practiser()
    gone = Stopped("out of red potions - stopping", final=True)
    gone.practise = "hp"
    with pytest.raises(Stopped) as e:
        FarmingMixin._farm_over(as_bot(b), 5302, gone)  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    assert e.value is gone and b.practising_without == ["hp"]
    assert len(tries) == (3 if isinstance(failure, Respawned) else 1)


def stuck_in_a_zone() -> Stopped:
    stop = Stopped("couldn't get out of the zone - please take over", final=True)
    stop.stay = stop.stuck_in_zone = True
    return stop


@pytest.mark.parametrize("own", [Stopped("day over", final=True), stuck_in_a_zone()])
def test_the_daily_stop_or_a_stuck_character_takes_the_potion_stops_place(
        monkeypatch: pytest.MonkeyPatch, own: Stopped) -> None:
    def practise(_b: Any) -> None:
        raise own
    monkeypatch.setattr(chores, "practise_for_potions", practise)
    b = Practiser()
    gone = Stopped("out of red potions - stopping", final=True)
    gone.practise = "hp"
    with pytest.raises(Stopped) as e:
        FarmingMixin._farm_over(as_bot(b), 5302, gone)  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    assert e.value is own


def test_a_run_cut_while_practising_stops_for_the_potions_again() -> None:
    from unclefarmer.engine.runner import Run
    had: list[list[str]] = []
    run = SimpleNamespace(bot=SimpleNamespace(had_potions=had.append))
    for row in ({"potions_out": ["hp"]}, {}, {"potions_out": "hp"}):
        Run._take_potions(run, row)  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    assert had == [["hp"]]


def test_the_room_is_known_by_its_map_kind() -> None:
    assert atlas.kind(205) == "secret_room"


# ------------------------------------------------------------------------------- stops and the way out
def day_over() -> Stopped:
    return DayOver("day over")


@pytest.mark.parametrize("stop", [Stopped("stopped by you", final=True), day_over()])
def test_stop_and_the_daily_stop_end_the_watch_and_leave_the_room(world: type[Game], stop: Stopped) -> None:
    g, c = waiting(world)

    def ask() -> None:
        raise stop
    g.run_requests = ask  # type: ignore[method-assign]
    with pytest.raises(Stopped) as e:
        chores.share_visit(as_bot(g), c, practise=60)
    assert e.value is stop and g.left is True


def test_leaving_the_room_by_hand_ends_the_visit_with_nothing_pressed(world: type[Game]) -> None:
    g, c = waiting(world)

    def walked_out() -> None:
        g.mid = 1041
    g.run_requests = walked_out  # type: ignore[method-assign]
    chores.share_visit(as_bot(g), c, practise=60)
    assert g.left is False and g.clock.now < 1000 * HALF


@pytest.mark.parametrize("says", [
    "The assistant has killed 4 monsters for you; You still have 0 seconds of practice time.",
    "Your remaining practice time for today is 0 seconds; Please select the assistant"])
def test_the_practice_ends_when_the_manager_says_the_time_is_used_up(world: type[Game], says: str) -> None:
    g, c = waiting(world)
    before: Any = g.pages[chores.MANAGER]
    rows: list[Any] = [(says, None)] + ([("Summoned ice prince", None)] if "select" in says else [])
    start = g.clock.now

    def manager(game: Game) -> list[Any]:
        return rows if game.chosen.count("Summoned snowflake prince") else before(game)
    g.pages[chores.MANAGER] = manager
    chores.share_visit(as_bot(g), c, practise=60)
    assert any("practice time is used up" in ln for ln in g.lines)
    assert g.left is True and g.clock.now < start + 60


@pytest.mark.parametrize("restart, left, why", [(True, 100.0, "restarts"), (False, 0.0, "drop time")])
def test_no_practice_for_potions_with_a_restart_near_or_no_drop_time(
        world: type[Game], monkeypatch: pytest.MonkeyPatch, restart: bool, left: float, why: str) -> None:
    from unclefarmer.engine import restarts
    g, _state = room_game(world)
    monkeypatch.setattr(restarts, "put_off", returning(restart))
    g.drop_to_farm = lambda sheet: (600.0, left)  # type: ignore[method-assign]
    with pytest.raises(Stopped, match=why):
        chores.practise_for_potions(as_bot(g))
    assert g.talked == []                                           # nowhere walked to


@pytest.mark.parametrize("ticked", [False, True])
def test_practice_for_potions_shares_only_when_that_chore_is_ticked(world: type[Game], ticked: bool) -> None:
    g, state = room_game(world)
    g.p["chores"] = {"secret_room": ticked}
    end = g.clock.now + 600
    g.drop_to_farm = lambda sheet: (600.0, end - g.clock.now)  # type: ignore[method-assign]
    chores.practise_for_potions(as_bot(g))
    assert state.assistant is not None and bool(state.shared) is ticked
    assert g.left is True and g.clock.now >= end


@pytest.mark.parametrize("hp, stock, drinks", [(500, 10, True), (1000, 10, False), (500, 0, False)])
def test_hurt_in_a_room_a_red_potion_is_drunk_when_one_is_left(hp: int, stock: int, drinks: bool) -> None:
    drunk: list[float] = []

    def drink(now_hp: float, *_rest: object) -> None:
        drunk.append(now_hp)
    b = SimpleNamespace(clock=Clock(), me=lambda: {"hp": hp, "maxhp": 1000}, potion_stock=returning(stock),
                        _hp_potion=drink, handle_death=returning(None))
    HealthMixin.heal_in_room(as_bot(b))  # pyright: ignore[reportArgumentType]
    assert bool(drunk) is drinks


def test_a_death_in_a_room_is_handled() -> None:
    def died() -> None:
        raise Respawned()
    b = SimpleNamespace(me=lambda: {"hp": 0, "maxhp": 1000}, handle_death=died)
    with pytest.raises(Respawned):
        HealthMixin.heal_in_room(as_bot(b))  # pyright: ignore[reportArgumentType]


def test_the_room_s_storehouse_is_the_one_in_sight_or_where_it_was_seen() -> None:
    seen = {"entities": [{"name": "Ansible space-time storehouse", "x": 5, "y": 6}]}
    b = SimpleNamespace(map_id=returning(205), snap=returning(seen))
    assert secretroom.house(as_bot(b)) == (205, "Ansible space-time storehouse", 5.0, 6.0)
    b.snap = returning({"entities": [{"name": "Item storage Manager", "x": 1, "y": 1}]})
    assert secretroom.house(as_bot(b)) == (205, secretroom.STORE, 111.0, 100.0)


# ------------------------------------------------------------------------------- the town trip and back
def full_bag(world: type[Game], monkeypatch: pytest.MonkeyPatch, after_town: int,
             town_trip: Callable[[Game], None] | None = None) -> tuple[Game, Any, list[int]]:
    """A visit to a room with a full bag and "go to town and come back": the trip leaves the bag
    at after_town percent."""
    from unclefarmer.engine import restarts
    g, c = waiting(world)
    load = [100]
    trips: list[int] = []
    g.p.update(when_bag_full="unload", bag_full_at=100)
    g.last_sheet = 0.0  # type: ignore[attr-defined]
    g.refresh_sheet = lambda force=False: {"level": 79, "load": load[0], "maxload": 100}  # type: ignore[method-assign]
    g.lighten_bag = lambda sheet, full: (sheet, float(load[0]), False)  # type: ignore[attr-defined]

    def unload(_b: Any) -> int:
        trips.append(1)
        load[0] = after_town
        if town_trip is not None:
            town_trip(g)
        return 1
    monkeypatch.setattr(town, "unload", unload)
    monkeypatch.setattr(town, "store_at", returning(0))
    monkeypatch.setattr(secretroom, "house", returning((209, secretroom.STORE, 111.0, 100.0)))
    monkeypatch.setattr(restarts, "put_off", returning(False))
    return g, c, trips


def test_a_town_trip_that_frees_the_bag_goes_back_and_practises_on(
        world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    g, c, trips = full_bag(world, monkeypatch, after_town=40)
    start = g.clock.now
    chores.share_visit(as_bot(g), c, practise=5)
    assert trips == [1] and g.talked.count("instructor") == 2          # out once, back once
    assert g.left is True and g.clock.now >= start + 5 * 60            # the practice asked for was done
    assert not any("no more practice" in ln or "couldn't go back" in ln for ln in g.lines)


def test_a_town_trip_that_frees_nothing_is_made_once_only(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    g, c, trips = full_bag(world, monkeypatch, after_town=100)
    chores.share_visit(as_bot(g), c, practise=60)
    assert trips == [1] and g.talked.count("instructor") == 1          # never in again
    assert any("still full after the town trip" in ln for ln in g.lines)


def test_a_room_refused_after_the_town_trip_ends_the_visit_quietly(
        world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    def closed(g: Game) -> None:
        g.pages["instructor"] = [("Young one, you must train yourself", None)]
    g, c, trips = full_bag(world, monkeypatch, after_town=40, town_trip=closed)
    chores.share_visit(as_bot(g), c, practise=60)                     # (no error: what was done stands)
    assert trips == [1] and g.talked.count("instructor") == 2
    assert any("couldn't go back to the secret room" in ln for ln in g.lines)


@pytest.mark.parametrize("before, inside", [(None, {1}), ({7}, {7})])
def test_the_gear_noted_in_a_room_is_forgotten_with_the_visit(
        world: type[Game], monkeypatch: pytest.MonkeyPatch, before: set[int] | None, inside: set[int]) -> None:
    """A farm that follows notes its own start: what the room brought is not "already there"."""
    g, c = waiting(world)
    g.gear_start = before  # type: ignore[attr-defined]

    def note(b: Any) -> None:
        if b.gear_start is None:
            b.__dict__["gear_start"] = {1}
    monkeypatch.setattr(chores.gearthrow, "note_start", note)
    seen: list[Any] = []
    g.run_requests = lambda: seen.append(g.gear_start)  # type: ignore[method-assign, attr-defined]
    chores.share_visit(as_bot(g), c)
    assert seen and all(s == inside for s in seen)
    assert g.gear_start == before  # type: ignore[attr-defined]
