"""Watching over a secret room visit, and practising there when the potions run out."""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
import test_chores

from conftest import Clock, as_bot, returning
from test_chores import Game, cfg, room_game, trip_bot
from test_corpses import Game as CorpseGame, theirs
from test_fighting import Bot as Fighter, profile

from unclefarmer import atlas, stats
from unclefarmer.engine import beasts, chores, corpses, secretroom, town
from unclefarmer.engine.botparts.base import DayOver, GameBroken, GameLost, Respawned, Stopped, WrongCharacter
from unclefarmer.engine.botparts.farming import FarmingMixin
from unclefarmer.engine.botparts.health import HealthMixin
from unclefarmer.engine.botparts.reading import ReadingMixin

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


@pytest.mark.parametrize("killed, said", [(1, "killed 1 monster"), (2, "killed 2 monsters"), (0, "killed 0 monsters")])
def test_the_kill_count_is_said_in_the_right_number(killed: int, said: str) -> None:
    b, visit = Bag(), secretroom.Visit()
    visit.note("The assistant has killed 0 monsters for you", 0.0)
    visit.note("The assistant has killed %d monsters for you" % killed, 1.0)
    secretroom.report(as_bot(b), visit)
    assert b.lines[-1].endswith(said)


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


def test_in_a_room_a_corpse_further_off_is_walked_to_as_any_walk() -> None:
    g = CorpseGame()
    g.spot_no_go = [(115.0, 100.0, 5.0)]  # type: ignore[attr-defined]  # a farm spot's circle: it has no map
    theirs(g, -40, x=115.0)
    modes: list[bool] = []
    g.on_walk = lambda: modes.append(getattr(g, "walk_only", False))
    assert corpses.harvest(as_bot(g), g.snap(), room=True)
    # (never walk_only: that is the walking assistant, which puts a Swift beast on, and then no skill goes off)
    assert g.walks == [(115.0, 100.0)] and modes == [False]
    assert g.casts_sent() == ["cast 21 -40"]


def test_the_farm_after_a_room_keeps_its_own_rules() -> None:
    g = CorpseGame()
    theirs(g, -40)
    assert corpses.harvest(as_bot(g), g.snap(), room=True)
    theirs(g, -41, x=115.0)                                # another player's, further than a farm goes for
    assert corpses.harvest(as_bot(g), g.snap()) is False and not corpses.state(as_bot(g)).room


def test_a_message_waits_while_a_corpse_is_walked_to() -> None:
    """A `come` or `home` half way to a corpse would make its trip with the room's flags on."""
    g: Any = CorpseGame()
    g.requests, g.doing_request, g.held, g.skills_blocked = queue.Queue(), False, set(), False
    done: list[str] = []
    held: list[bool] = []

    def come(_b: object) -> None:
        done.append("come")

    def walking_there() -> None:
        held.append(g.skills_blocked)
        g.requests.put(come)
        ReadingMixin.run_requests(as_bot(g))               # (a walk looks at the messages as it goes)
    g.on_walk = walking_there
    theirs(g, -40, x=115.0)
    theirs(g, -41, x=116.0)
    secretroom.harvest(as_bot(g))
    assert done == [] and held == [True] and len(g.walks) == 1         # not mid-walk
    assert g.casts_sent() == ["cast 21 -40"]                            # the next corpse, in reach, waits too
    assert g.skills_blocked is False and g.doing_request is False       # ... and both are put back
    ReadingMixin.run_requests(as_bot(g))
    assert done == ["come"]


# ------------------------------------------------------------------------------- nothing is fought in a room
WOLF = {"id": -1, "name": "Wolf", "kind": "monster", "x": 101.0, "y": 100.0, "hp": 50.0, "maxhp": 50.0}


def fighter(map_id: int = 205) -> tuple[Any, list[Any]]:
    """The real fighting and walking code, a monster right against us; what it fights is kept."""
    b: Any = Fighter(prof=profile(fight_back=True, stuck_limit=3), map_id=map_id, entities=[dict(WOLF)])
    fought: list[Any] = []
    def got_unstuck(_at: str) -> bool:
        fought.append("got unstuck")
        return True
    b.stuck_in_a_row = 0
    b.check_game = returning(None)
    b.world_frozen = returning(False)
    b.move_key = str
    b.attackers = returning({-1})
    b.fight = fought.append
    b.targets = returning([dict(WOLF)])
    b.get_unstuck = got_unstuck
    return b, fought


@pytest.mark.parametrize("walk_only", [False, True])
def test_a_stuck_walk_in_a_room_fights_nothing_and_is_left(walk_only: bool) -> None:
    b, fought = fighter()
    b.walk_only = walk_only
    out = [b._walk_stuck((120, 100)) for _n in range(3)]  # pyright: ignore[reportPrivateUsage]
    assert out == [False, False, True] and fought == []    # two steps aside, then the walk is left
    assert len(b.keys_pressed) == 2 and b.stuck_in_a_row == 0
    assert any("leaving that walk" in ln for ln in b.lines)


def test_a_stuck_walk_outside_a_room_still_clears_the_way() -> None:
    b, fought = fighter(map_id=5281)
    b.walk_only = True
    b._walk_stuck((120, 100))  # pyright: ignore[reportPrivateUsage]
    assert fought


def test_a_frozen_game_is_still_told_from_a_room() -> None:
    b, _fought = fighter()
    b.stuck_in_a_row = 2
    b.world_frozen = returning(True)
    with pytest.raises(GameLost):
        b._walk_stuck((120, 100))  # pyright: ignore[reportPrivateUsage]


def test_in_a_room_nothing_is_fought_whatever_hits() -> None:
    b, fought = fighter()
    b.last_hp = 100.0
    assert b.hit({"hp": 40.0}) is False                    # no walk is broken off
    b.traveling = True                                     # (the walk to the storehouse is a trip)
    assert b.attacked_on_the_way() is False
    b.fight_back()
    b.clear_way((120, 100))
    assert fought == []
    assert b._must_stay(205) is True                       # pyright: ignore[reportPrivateUsage]


def test_standing_guard_in_a_room_fights_nothing(clock: Clock) -> None:
    b, fought = fighter()
    hits = iter([{-1}])
    b.attackers = lambda: next(hits, set[int]())
    b.sleep = clock.advance
    b.defend(quiet=1.0, limit=100.0)
    assert fought == []


# ------------------------------------------------------------------------------- the run's own end
def home() -> Stopped:
    stop = Stopped("went home as Bob asked", final=True)
    stop.asked = True
    return stop


def broken_gear() -> Stopped:
    stop = Stopped("gear broken, no toolbox")
    stop.gear_broken = True
    return stop


@pytest.mark.parametrize("own", [home(), broken_gear(), Stopped("stopped by you", final=True)])
def test_a_share_while_practising_never_swallows_the_runs_own_end(
        monkeypatch: pytest.MonkeyPatch, own: Stopped) -> None:
    def shared(*_a: Any) -> int:
        raise own
    monkeypatch.setattr(chores, "_share_here", shared)
    b: Any = Bag()
    b.stop_event = threading.Event()
    visit = secretroom.Visit(left=3600.0)
    visit.begin(b.clock.time())                            # an hour of practice still to do
    with pytest.raises(Stopped) as e:
        chores._share_while(as_bot(b), {}, visit)  # pyright: ignore[reportPrivateUsage]
    assert e.value is own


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
        self.clock = Clock()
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


@pytest.mark.parametrize("own", [Stopped("day over", final=True), stuck_in_a_zone(), broken_gear()])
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


@pytest.mark.parametrize("restart, left, why", [(5000.0, 100.0, "restarts"), (None, 0.0, "drop time")])
def test_no_practice_for_potions_with_a_restart_near_or_no_drop_time(
        world: type[Game], monkeypatch: pytest.MonkeyPatch, restart: float | None, left: float, why: str) -> None:
    from unclefarmer.engine import restarts
    g, _state = room_game(world)
    monkeypatch.setattr(restarts, "holding", returning(restart))
    g.drop_to_farm = lambda sheet: (600.0, left)  # type: ignore[method-assign]
    with pytest.raises(Stopped, match=why):
        chores.practise_for_potions(as_bot(g))
    assert g.talked == []                                           # nowhere walked to
    assert not any("town" in ln for ln in g.lines)                  # no word of a town trip


def near_level(g: Game, after: float = 0.0) -> None:
    """"Stop before the next level" at 100000, reached once the clock is past `after`."""
    g.level_goal = lambda: 100000  # type: ignore[method-assign]
    g.refresh_sheet = lambda force=False: {"xp_needed": 50000 if g.clock.now >= after else 500000}  # type: ignore


def test_practice_leaves_the_room_before_the_next_level(world: type[Game]) -> None:
    g, c = waiting(world)
    near_level(g, after=1000 * HALF + 200)
    chores.share_visit(as_bot(g), c, practise=60)
    assert g.left is True and g.clock.now < 1000 * HALF + 300
    assert any("needs only 50000" in ln and "leaving" in ln for ln in g.lines)


def test_a_next_level_already_near_means_a_share_only(world: type[Game]) -> None:
    g, state = room_game(world)
    g.clock.now = 1000 * HALF + 300
    near_level(g)
    chores.share_visit(as_bot(g), cfg(secret_room=True), practise=60)
    assert len(state.shared) == 1 and g.left is True and g.clock.now < 1000 * HALF + 400
    assert any("no practice" in ln for ln in g.lines)


def test_no_practice_for_potions_next_to_a_level(world: type[Game]) -> None:
    g, _state = room_game(world)
    near_level(g)
    with pytest.raises(Stopped, match="next level"):
        chores.practise_for_potions(as_bot(g))
    assert g.talked == []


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
        assert len(trips) <= 3, "a town trip made over and over"      # (else the visit goes round for ever)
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


# ---------------------------------------------------------------------------------------- what a share came to
def answering(world: type[Game], answer: str | None, menu: str = "Choose a player; %d/5") -> tuple[Game, Any]:
    """A room whose game says answer (None: nothing) when a player is chosen for a share."""
    g, state = room_game(world)
    g.clock.now = 1000 * HALF + 300                  # far from the next half hour: one try
    g.say("Welcome")                                 # the agent's clock is running, as in the game

    def pick(_g: Game) -> None:
        state.shared.append("Ally")
        if answer:
            _g.say(answer)
    g.pages["players"] = [("Ally; Sorceress; female ; level 79", pick)]
    counted = 1 if answer and "You got" in answer else 0             # the game counts what it confirmed
    g.pages["share"] = lambda _g: [("Share arnebia with other players.", None),
                                   (menu % (len(state.shared) * counted), "players")]
    return g, state


ANSWERS: list[tuple[str | None, int, list[int]]] = [
    ("You got 36323 Arnebia for Ally and yourself.", 1, [1000]),
    ("Action cooldown", 0, []),              # reopened too fast, or too soon: not counted, tried again
    (None, 0, []),                           # the game didn't say: not counted, tried again
]


@pytest.mark.parametrize("answer, made, used", ANSWERS)
def test_a_share_is_counted_when_the_game_says_so(world: type[Game], answer: str | None, made: int,
                                                  used: list[int]) -> None:
    g, _state = answering(world, answer)
    chores.share_visit(as_bot(g), cfg(secret_room=True))
    assert chores.shares("Hero") == (made, set(used)) and g.left is True


def test_a_cooldown_in_the_menu_chooses_nobody(world: type[Game]) -> None:
    g, state = answering(world, None, menu="Choose a player; %d/5; CD 26 minutes 6 seconds  remaining")
    chores.share_visit(as_bot(g), cfg(secret_room=True))
    assert state.shared == [] and chores.shares("Hero") == (0, {1000})


def test_a_later_share_that_fails_is_not_a_visit_that_shared_nothing(world: type[Game],
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    g, state = room_game(world)
    g.clock.now = 1000 * HALF - 120
    real = chores._share  # pyright: ignore[reportPrivateUsage]

    def share(b: Any, c: dict[str, Any], visit: Any = None) -> tuple[int | None, str]:
        if state.shared:
            raise Stopped("couldn't talk to Secret room Manager")
        return real(b, c, visit)
    monkeypatch.setattr(chores, "_share", share)
    made, _where = chores.share_visit(as_bot(g), cfg(secret_room=True))
    assert made == 1 and any("couldn't share in this half hour" in ln for ln in g.lines)


# ---------------------------------------------------------------------------------------- the room and the way in
def test_the_room_can_be_named_as_the_game_writes_it() -> None:
    found = chores.rooms(test_chores.ROOM_LIST)
    for want in ("tomb shard", "tomb shard secret room", "Level 60 tomb shard secret room 1"):
        picked = chores.pick_room(found, 79, want)
        assert picked is not None and picked[1] == "tomb shard", want


def test_a_name_no_room_has_is_said(world: type[Game]) -> None:
    g, _state = room_game(world)
    with pytest.raises(Stopped, match="no free secret room called moon for this level"):
        chores.share_visit(as_bot(g), cfg(secret_room=True, room="moon"))


@pytest.mark.parametrize("check_only", [True, False])
def test_with_no_entry_left_nothing_is_promised_and_no_more_trips(world: type[Game], check_only: bool) -> None:
    g, state = room_game(world)
    g.pages["rooms"] = [("Today's secret room training time is 3 hours, and you can enter 0 more times", None)]
    c = cfg(secret_room=True, trip_lead=10)
    g.p["chores"] = c
    out = chores.run(as_bot(g), c, check_only)
    assert state.entered is None and "enter 0 more times" in out[0][1] and "would enter" not in out[0][1]
    g.clock.now = 1001 * HALF - 9 * 60
    assert chores.trip_due(as_bot(g)) is check_only          # a real try noted it for the day; a check didn't


def test_nothing_to_share_spends_no_entry(world: type[Game]) -> None:
    g, state = room_game(world)
    g.clock.now = 1000 * HALF + 300
    chores.put("Hero", "_shares", {"count": 1, "slots": [1000]})     # this half hour's is made
    out = chores.run(as_bot(g), cfg(secret_room=True))
    assert state.entered is None and "the next one in" in out[0][1]
    assert "secret_room" not in chores.done_today("Hero")
    chores.put("Hero", "_shares", {"count": 5, "slots": [1, 2, 3, 4, 5]})
    chores.run(as_bot(g), cfg(secret_room=True))
    assert state.entered is None and "secret_room" in chores.done_today("Hero")


# ---------------------------------------------------------------------------------------- in the room
def test_the_level_stop_is_heeded_while_waiting_for_a_share(world: type[Game]) -> None:
    g, state = room_game(world)
    g.clock.now = 1000 * HALF - 300
    g.level_goal = lambda: 1000  # type: ignore[method-assign]
    g.refresh_sheet = lambda force=False: {"level": 79, "xp_needed": 500}  # type: ignore[method-assign]
    chores.share_visit(as_bot(g), cfg(secret_room=True))
    assert len(state.shared) == 1 and g.left is True and g.clock.now < 1000 * HALF - 250
    assert any("needs only 500 experience - leaving" in ln for ln in g.lines)


def test_the_drop_time_kept_is_heeded_while_waiting_for_a_share(world: type[Game]) -> None:
    g, state = room_game(world)
    g.clock.now = 1000 * HALF - 300
    g.drop_to_farm = lambda sheet: (60.0, 0.0)  # type: ignore[method-assign]
    chores.share_visit(as_bot(g), cfg(secret_room=True))
    assert len(state.shared) == 1 and g.clock.now < 1000 * HALF - 250
    assert any("drop time is down to what you keep" in ln for ln in g.lines)


def test_an_assistant_that_does_not_come_is_asked_three_times_and_not_called_no_time(world: type[Game]) -> None:
    g, state = room_game(world)
    asked: list[str] = []
    state.summon = asked.append  # type: ignore[method-assign]  # the choice is lost: none comes out
    with pytest.raises(Stopped, match="summoned no assistant"):
        chores.share_visit(as_bot(g), cfg(secret_room=True))
    assert len(asked) == 3 and g.left is True and not any("used up" in ln for ln in g.lines)


def test_being_put_out_of_the_room_by_the_game_is_said(world: type[Game]) -> None:
    g, c = waiting(world)

    def ask() -> None:
        g.mid = 1041
    g.run_requests = ask  # type: ignore[method-assign]
    g.clear_popups = lambda: bool(setattr(g, "mid", 1041))  # type: ignore[method-assign]
    chores.share_visit(as_bot(g), c)
    assert g.left is False


def test_a_way_out_that_does_not_come_is_asked_three_times_and_said(world: type[Game]) -> None:
    g, c = waiting(world)
    tried: list[int] = []
    g.leave_instance = lambda: bool(tried.append(1))  # type: ignore[method-assign]
    chores.share_visit(as_bot(g), c)
    assert len(tried) == 3 and any("still inside" in ln for ln in g.lines)


def test_a_town_trip_that_takes_nothing_off_ends_the_practice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(town, "unload", returning(0))
    lines: list[str] = []
    def log(line: str, speak: bool = False) -> None:
        lines.append(line)

    def refresh_sheet(force: bool = False) -> dict[str, int]:
        return {"load": 98, "maxload": 100}
    b = SimpleNamespace(log=log, p={"bag_full_at": 100}, refresh_sheet=refresh_sheet)
    assert chores._unload_trip(as_bot(b), secretroom.Visit(left=60.0)) is False  # pyright: ignore[reportPrivateUsage]
    assert any("nothing left the bag" in ln for ln in lines)


# ---------------------------------------------------------------------------------------- a run carried on
@pytest.mark.parametrize("stock, practise, travels", [(0, True, False), (0, False, False), (4, True, True)])
def test_a_run_carried_on_out_of_potions_does_not_walk_back_to_its_farm(
        stock: int, practise: bool, travels: bool) -> None:
    went: list[str] = []

    def nothing() -> None:
        pass

    def potion_stock(kind: str) -> int:
        return stock

    def farm_over(mid: int, gone: Any) -> None:
        went.append(gone.practise)
    b = SimpleNamespace(p={"practise_when_out_of_potions": practise}, practising_without=["hp"],
                        _potions_stopped=False, _potion_cache=nothing, potion_stock=potion_stock, _farm_over=farm_over,
                        _heal_goes_on_again=lambda: False)
    check = FarmingMixin._still_out_of_potions  # pyright: ignore[reportPrivateUsage]
    if travels or practise:
        check(as_bot(b), 5302, False)  # pyright: ignore[reportArgumentType]
        assert went == ([] if travels else ["hp"])
        return
    with pytest.raises(Stopped, match="out of red potions"):
        check(as_bot(b), 5302, False)  # pyright: ignore[reportArgumentType]


# ---------------------------------------------------------------------------------------- the room's four uses
@pytest.mark.parametrize("own, use", [
    ({}, "off"),
    ({"secret_room": True}, "share"),                                        # as published versions save it
    ({"secret_room": True, "practice_minutes": 30}, "both"),
    ({"secret_room": False, "practice_minutes": 30}, "off"),
    ({"room_use": "train", "secret_room": False, "practice_minutes": 30}, "train"),
    ({"room_use": "share", "secret_room": True, "practice_minutes": 30}, "share"),   # minutes kept, not used
    ({"room_use": "share", "secret_room": False}, "off"),                    # unticked since by an older version
    ({"room_use": "train", "secret_room": True}, "share"),                   # ticked since by an older version
    ({"room_use": "both", "secret_room": True, "practice_minutes": 0}, "share"),   # an older "in, share, out"
])
def test_the_rooms_use_agrees_with_what_an_older_version_saved(own: dict[str, Any], use: str) -> None:
    assert chores.room_use(chores.config({"chores": own})) == use


@pytest.mark.parametrize("crowd, picked", [("full", 1), ("empty", 3), ("company", 2)])
def test_the_room_among_the_highest_follows_why_we_go(crowd: str, picked: int) -> None:
    found = chores.rooms(["Level 80 Orcs shard secret room %d Number of people %d/12" % (n, people)
                          for n, people in ((1, 6), (2, 1), (3, 0))]
                         + ["Level 60 tomb shard secret room 1 Number of people 11/12"])
    got = chores.pick_room(found, 89, crowd=crowd)
    assert got is not None and (got[0], got[2]) == (80, picked)


@pytest.mark.parametrize("over, crowd", [
    ({"secret_room": True}, "full"), ({"secret_room": True, "practice_minutes": 30}, "company"),
    ({"room_use": "train", "practice_minutes": 30}, "empty")])
def test_a_visit_asks_for_the_room_that_suits_it(world: type[Game], monkeypatch: pytest.MonkeyPatch,
                                                 over: dict[str, Any], crowd: str) -> None:
    asked: list[str] = []
    real = chores.pick_room

    def pick(found: Any, level: int, want: str = "", crowd: str = "empty") -> Any:
        asked.append(crowd)
        return real(found, level, want, crowd)
    monkeypatch.setattr(chores, "pick_room", pick)
    g, _state = room_game(world)
    g.clock.now = 1000 * HALF + 300
    chores.run(as_bot(g), cfg(**over))
    assert asked[:1] == [crowd]


def test_practising_alone_shares_nothing_and_is_done_for_the_day(world: type[Game]) -> None:
    g, state = room_game(world)
    g.clock.now = 1000 * HALF + 300
    out = chores.run(as_bot(g), cfg(room_use="train", practice_minutes=5))
    assert state.shared == [] and state.assistant is not None and g.left is True
    assert "practised" in out[0][1] and "secret_room" in chores.done_today("Hero")


def test_practising_with_no_minutes_goes_nowhere(world: type[Game]) -> None:
    g, state = room_game(world)
    out = chores.run(as_bot(g), cfg(room_use="train", practice_minutes=0))
    assert state.entered is None and "minutes" in out[0][1]


def test_off_is_neither_a_chore_nor_a_trip(world: type[Game]) -> None:
    g = trip_bot(world, 1000 * HALF - 9 * 60)
    g.p["chores"] = cfg(room_use="off", share_trips=True)
    assert not chores.wanted(g.p["chores"], "secret_room") and not chores.trip_due(as_bot(g))


def test_who_has_just_received_a_share_is_passed_over(world: type[Game]) -> None:
    g, state = room_game(world)
    g.clock.now = 1000 * HALF + 300
    g.say("Welcome")

    def refused(_g: Game) -> None:
        _g.say("Operation failed. The player is in the receiving cooldown.")

    def takes(_g: Game) -> None:
        state.shared.append("Ally")
        _g.say("You got 36323 Arnebia for Ally and yourself.")
    g.pages["players"] = [("Stranger; Warrior; male ; level 79", refused),
                          ("Ally; Sorceress; female ; level 79", takes)]
    chores.share_visit(as_bot(g), cfg(secret_room=True))
    assert state.shared == ["Ally"] and chores.shares("Hero") == (1, {1000})
    assert any("Stranger has just received a share" in ln for ln in g.lines)


def test_everyone_having_just_received_one_is_said_and_not_counted(world: type[Game]) -> None:
    g, _state = room_game(world)
    g.clock.now = 1000 * HALF + 300
    g.say("Welcome")
    g.pages["players"] = [("Stranger; Warrior; male ; level 79",
                           lambda _g: _g.say("Operation failed. The player is in the receiving cooldown."))]
    chores.share_visit(as_bot(g), cfg(secret_room=True))
    assert chores.shares("Hero") == (0, set())
    assert any("everyone to share with has just received a share" in ln for ln in g.lines)


def test_the_beast_is_taken_off_on_entering(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[int] = []
    def take_off(b: Any) -> None:
        seen.append(b.map_id())
    monkeypatch.setattr(chores.beasts, "take_off", take_off)
    g, _state = room_game(world)
    chores.share_visit(as_bot(g), cfg(secret_room=True))
    assert seen == [209]                                 # once, in the room


# ---------------------------------------------------------------------------------------- once a day, Stop, nobody
@pytest.mark.parametrize("done, asked", [(0, 30), (600, 20), (1795, 0), (3600, 0)])
def test_the_daily_practice_is_not_done_again(world: type[Game], monkeypatch: pytest.MonkeyPatch, done: int,
                                              asked: int) -> None:
    got: list[int] = []

    def visit(b: Any, c: dict[str, Any], practise: int = 0, back_to: Any = None, share: bool = True) -> tuple[int, str]:
        got.append(practise)
        return 1, "ocean shard 2"
    monkeypatch.setattr(chores, "share_visit", visit)
    g, _state = room_game(world)
    g.clock.now = 1000 * HALF + 300
    if done:
        chores.put("Hero", "_practised", done)
    chores.run(as_bot(g), cfg(secret_room=True, practice_minutes=30))
    assert got == [asked]


def test_what_was_practised_is_kept(world: type[Game]) -> None:
    g, _state = room_game(world)
    g.clock.now = 1000 * HALF + 300
    chores.share_visit(as_bot(g), cfg(room_use="train"), practise=5, share=False)
    assert 290 <= chores.done_today("Hero")["_practised"] <= 310


def test_practising_alone_already_done_is_done(world: type[Game]) -> None:
    g, state = room_game(world)
    chores.put("Hero", "_practised", 600)
    out = chores.run(as_bot(g), cfg(room_use="train", practice_minutes=10))
    assert state.entered is None and "is done" in out[0][1] and "secret_room" in chores.done_today("Hero")


def test_stop_in_the_room_stays_there_and_says_so(world: type[Game]) -> None:
    g, c = waiting(world)

    def ask() -> None:
        g.stop_event.set()
        raise Stopped("stopped by you", final=True)
    g.run_requests = ask  # type: ignore[method-assign]
    with pytest.raises(Stopped):
        chores.share_visit(as_bot(g), c, practise=60)
    assert g.left is False and any("still in the secret room" in ln for ln in g.lines)


def test_someone_coming_in_is_shared_with_before_the_half_hour(world: type[Game]) -> None:
    g, state = room_game(world)
    g.clock.now = 1000 * HALF - 9 * 60               # a farm's trip, nine minutes early
    g.say("Welcome")

    def takes(_g: Game) -> None:
        state.shared.append("Ally")
        _g.say("You got 36323 Arnebia for Ally and yourself.")
    there = 1000 * HALF - 5 * 60
    g.pages["players"] = lambda _g: ([("Ally; Sorceress; female ; level 79", takes)]
                                     if _g.clock.now >= there else [])
    chores.share_visit(as_bot(g), cfg(secret_room=True, trip_lead=10), back_to=(g.map_id(), (10.0, 10.0)))
    assert state.shared == ["Ally", "Ally"]          # before the half hour and after it
    assert chores.shares("Hero") == (2, {999, 1000})
    assert sum("nobody to share" in ln for ln in g.lines) >= 2       # looked again while waiting


@pytest.mark.parametrize("shared", [False, True])
def test_two_trips_that_share_nothing_pause_the_trips(world: type[Game], shared: bool) -> None:
    g = trip_bot(world, 1000 * HALF - 9 * 60)
    chores.trip_over(as_bot(g), set())                # one trip that shared nothing
    if shared:
        chores.put("Hero", "_shares", {"count": 1, "slots": [7]})
        chores.trip_over(as_bot(g), set())            # this one shared: the count starts over
    chores.trip_over(as_bot(g), chores.shares("Hero")[1])
    g.trip_checked, g.share_tried = 0.0, -1  # type: ignore[attr-defined]
    assert chores.trip_due(as_bot(g)) is shared
    assert any("two trips in a row" in ln for ln in g.lines) is not shared
    g.clock.now += 2 * 3600 + 60
    g.trip_checked = 0.0  # type: ignore[attr-defined]
    g.clock.now = (g.clock.now // HALF + 1) * HALF - 9 * 60
    assert chores.trip_due(as_bot(g))


# ---------------------------------------------------------------------------------------- nothing wasted
def test_no_beast_goes_back_on_inside_a_room(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    g, _state = room_game(world)
    asked: list[str] = []

    def ensure(b: Any, purpose: Any = None) -> None:
        asked.append(str(purpose))
    monkeypatch.setattr(beasts, "ensure", ensure)
    g.mid = 209
    beasts.keep_riding(as_bot(g), read_power=False)
    assert asked == []
    g.mid = 1041
    g.clock.now += 60
    beasts.keep_riding(as_bot(g), read_power=False)
    assert asked == [beasts.TRAVEL]


def test_being_put_out_by_the_game_is_told_as_such(world: type[Game]) -> None:
    g, _state = room_game(world)
    g.mid = 1041
    assert secretroom.tick(as_bot(g), secretroom.Visit()) == "out"
    assert any("the game moved us out" in ln for ln in g.lines)


def test_nobody_yet_far_from_the_half_hour_is_still_waited_for(world: type[Game]) -> None:
    """The entry is spent: stayed, the list read again, one last try as the next half hour starts."""
    g, state = room_game(world)
    g.clock.now = 1000 * HALF + 300
    g.pages["players"] = []
    chores.share_visit(as_bot(g), cfg(secret_room=True))
    assert state.shared == [] and g.left is True
    assert 1001 * HALF <= g.clock.now < 1001 * HALF + 90


def test_the_days_last_share_found_while_waiting_ends_the_wait(world: type[Game]) -> None:
    g, state = room_game(world)
    g.clock.now = 1000 * HALF + 300
    chores.put("Hero", "_shares", {"count": 4, "slots": [1, 2, 3, 4]})
    players: Any = g.pages["players"]
    g.pages["players"] = lambda game: players if game.clock.now >= 1000 * HALF + 400 else []
    g.pages["share"] = lambda _g: [("Choose a player; %d/5" % (4 + len(state.shared)), "players")]
    chores.share_visit(as_bot(g), cfg(secret_room=True))
    assert len(state.shared) == 1 and g.left is True and g.clock.now < 1000 * HALF + 700


def test_an_assistant_gone_does_not_count_as_the_days_practice(world: type[Game]) -> None:
    g, state = room_game(world)
    g.clock.now = 1000 * HALF + 300

    def lose() -> None:
        if g.clock.now > 1000 * HALF + 400:
            state.assistant = None
    g.run_requests = lose  # type: ignore[method-assign]
    chores.run(as_bot(g), cfg(room_use="train", practice_minutes=60))
    done = chores.done_today("Hero")
    assert "secret_room" not in done and 0 < int(done.get(chores.PRACTISED, 0)) < 1200
    assert any("assistant is gone" in ln for ln in g.lines)


def test_a_practice_past_the_games_midnight_leaves_the_new_day_due(world: type[Game],
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    g, _state = room_game(world)
    g.clock.now = 1000 * HALF + 300

    def game_day(now: Any = None) -> str:
        return "2026-01-01" if g.clock.now < 1000 * HALF + 600 else "2026-01-02"
    monkeypatch.setattr(chores.daily, "game_day", game_day)
    chores.run(as_bot(g), cfg(room_use="train", practice_minutes=30))
    assert g.left is True
    assert not {"secret_room", chores.PRACTISED} & set(chores.done_today("Hero"))


def test_with_no_share_left_a_refused_practice_spends_no_entry(world: type[Game]) -> None:
    g, state = room_game(world)
    chores.put("Hero", "_shares", {"count": 5, "slots": [1, 2, 3, 4, 5]})
    g.drop_to_farm = lambda sheet: (100.0, -5.0)  # type: ignore[method-assign]
    out = chores.run(as_bot(g), cfg(secret_room=True, room_use="both", practice_minutes=60))
    assert state.entered is None and "shared arnebia 5 of 5 times today" in out[0][1]
    assert "secret_room" in chores.done_today("Hero")


def test_only_practising_with_no_practice_time_left_enters_no_room(world: type[Game]) -> None:
    g, state = room_game(world)
    rows: Any = g.pages["rooms"]
    g.pages["rooms"] = [("Today's secret room training time is 0 seconds, and you can enter 3 more times", None),
                        *rows[1:]]
    c = cfg(room_use="train", practice_minutes=30)
    out = chores.run(as_bot(g), c)
    assert state.entered is None and "practice in the secret room is done" in out[0][1]
    assert "secret_room" in chores.done_today("Hero")


@pytest.mark.parametrize("made, crowd", [(0, "company"), (5, "empty")])
def test_with_the_days_shares_made_the_emptiest_room_is_taken(world: type[Game], monkeypatch: pytest.MonkeyPatch,
                                                             made: int, crowd: str) -> None:
    g, _state = room_game(world)
    g.clock.now = 1000 * HALF + 300
    chores.put("Hero", "_shares", {"count": made, "slots": []})
    asked: list[str] = []
    real = chores.pick_room

    def pick(found: Any, level: int, want: str, how: str = "empty") -> Any:
        asked.append(how)
        return real(found, level, want, how)
    monkeypatch.setattr(chores, "pick_room", pick)
    chores.share_visit(as_bot(g), cfg(secret_room=True), practise=1)
    assert asked == [crowd]


def test_a_level_alone_names_no_room() -> None:
    assert chores.pick_room(chores.rooms(test_chores.ROOM_LIST), 79, "Level 60") is None


@pytest.mark.parametrize("answer", ["holding", "mp off"])
def test_a_carried_on_run_waits_for_a_restart_and_minds_mp_potions_turned_off(
        monkeypatch: pytest.MonkeyPatch, answer: str) -> None:
    from unclefarmer.engine import restarts
    monkeypatch.setattr(restarts, "holding", returning(100.0 if answer == "holding" else None))
    b = SimpleNamespace(p={"mp_use": False}, practising_without=["mp"], _potions_stopped=False,
                        _potion_cache=lambda: None, potion_stock=returning(0))
    FarmingMixin._still_out_of_potions(as_bot(b), 5302, False)  # type: ignore  # pyright: ignore
    assert b._potions_stopped is False


# ---------------------------------------------------------------- started in the room (a Stop had left us there)
@pytest.mark.parametrize("own, shared, note", [
    ({"secret_room": True}, {"count": 1, "slots": [1000]}, "the next one in"),
    ({"secret_room": True}, {"count": 5, "slots": [1, 2, 3, 4, 5]}, "5 of 5"),
    ({"room_use": "train", "practice_minutes": 30}, None, "practice in the secret room is done"),
])
def test_nothing_to_do_in_the_room_means_out_of_it(world: type[Game], own: dict[str, Any],
                                                   shared: dict[str, Any] | None, note: str) -> None:
    g, _state = room_game(world)
    g.clock.now, g.mid = 1000 * HALF + 300, 209
    if shared:
        chores.put("Hero", "_shares", shared)
    else:
        chores.put("Hero", chores.PRACTISED, 1800)
    out = chores.run(as_bot(g), cfg(**own))
    assert note in out[0][1] and g.left is True and any("going out" in ln for ln in g.lines)


def test_a_check_only_run_leaves_us_in_the_room(world: type[Game]) -> None:
    g, _state = room_game(world)
    g.clock.now, g.mid = 1000 * HALF + 300, 209
    chores.put("Hero", "_shares", {"count": 5, "slots": [1, 2, 3, 4, 5]})
    chores.run(as_bot(g), cfg(secret_room=True), True)
    assert g.left is False


def test_inside_with_the_days_last_entry_used_we_still_share(world: type[Game]) -> None:
    g, state = room_game(world)
    g.clock.now, g.mid = 1000 * HALF + 300, 209
    chores.put("Hero", chores.NO_ENTRY_LEFT, True)
    chores.run(as_bot(g), cfg(secret_room=True))
    assert len(state.shared) == 1 and g.left is True and "instructor" not in g.talked


@pytest.mark.parametrize("use", ["train", "both"])
def test_in_the_room_with_practice_still_to_do_we_stay_for_it(world: type[Game], use: str) -> None:
    g, _state = room_game(world)
    g.clock.now, g.mid = 1000 * HALF + 300, 209
    chores.put("Hero", chores.PRACTISED, 600)               # a Stop cut it after 10 of 15 minutes
    start = g.clock.now
    chores.run(as_bot(g), cfg(room_use=use, secret_room=use in chores.SHARING, practice_minutes=15))
    assert g.clock.now - start >= 300 and g.left is True and not any("going out" in ln for ln in g.lines)
