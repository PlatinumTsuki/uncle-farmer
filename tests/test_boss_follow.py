""""Keep my distance while fighting a boss" while following a player (engine/bossrange by_player,
engine/follow): a healer only too, and between the fights of one that attacks. A boss the team is on
is never walked up to, not even to the player beside it, and our spot stays within the heals' reach
of the player where one is.

The bot is test_boss_range's, on its open field, its walks planned for real."""

from __future__ import annotations

import math
from typing import Any

import pytest
from conftest import as_bot, returning, stand_in
from test_boss_range import MID, Clock, Hunter, boss, field
from test_walk_obstacles import cells_walked

from unclefarmer import atlas
from unclefarmer.atlaslib import MapModel
from unclefarmer.clock import CLOCK
from unclefarmer.engine import bossrange, follow, teamheal, zonewalk

REACH = 15.0                       # the heals' reach (teamheal.REACH, no heal in these)


def player(x: float, y: float) -> dict[str, Any]:
    return {"id": 50, "kind": "player", "side": -1, "name": "Bob", "x": x, "y": y, "hp": 100, "maxhp": 100}


def worm(x: float, y: float, hp: int = 5000, i: int = -1, name: str = "Death Worm") -> dict[str, Any]:
    """A boss the team is on (hurt)."""
    return boss(x, y, hp=hp, i=i, name=name)


class Follower(Hunter):
    """A character following Bob, a healer only unless said otherwise."""

    def __init__(self, entities: list[dict[str, Any]], me: tuple[float, float] = (40.0, 50.0), **prof: Any) -> None:
        super().__init__(entities, me, **dict({"follow_role": "heal", "boss_distance": 40,
                                               "smart_skills": False}, **prof))
        self.following: str | None = "Bob"
        self.follow_opts: dict[str, Any] = {}
        self.fights: list[int] = []
        self.look_early = None
        self.walk_heal = None

    def fight(self, mob: dict[str, Any]) -> None:
        self.fights.append(mob["id"])

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)

    def keep_up(self) -> None:
        """One look of the follow with Bob in view."""
        snap = self.snap()
        p = follow.find_player(snap, "Bob")
        assert p is not None
        follow._keep_up(as_bot(self), "Bob", snap, snap["self"], p)      # pyright: ignore[reportPrivateUsage]

    def at(self) -> tuple[float, float]:
        return self.self_["x"], self.self_["y"]


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock()
    monkeypatch.setattr(CLOCK, "time", c.time)
    return c


@pytest.fixture
def ground(monkeypatch: pytest.MonkeyPatch) -> MapModel:
    return field(monkeypatch)


@pytest.fixture(autouse=True)
def quiet_team(monkeypatch: pytest.MonkeyPatch) -> None:
    """No team heal goes off in these."""
    monkeypatch.setattr(teamheal, "look_after", returning(False))


def far(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def test_the_healer_moves_off_the_boss_and_stays_within_reach_of_the_player(clock: Clock, ground: MapModel) -> None:
    b = Follower([player(50, 50), worm(48, 50)], me=(46.0, 50.0))
    b.keep_up()
    [(here, hops)] = b.plans
    assert 18 <= far(b.at(), (48, 50)) <= 22.5 and far(b.at(), (50, 50)) <= REACH + 6
    assert min(far(c, (48, 50)) for c in cells_walked(ground, here, hops)) >= 1.5
    assert any("moving to keep 19 steps from it" in line and "while we fight" not in line for line in b.said)


def test_with_the_player_between_the_healer_stays_in_reach(clock: Clock, ground: MapModel) -> None:
    b = Follower([player(58, 50), worm(48, 50)], me=(52.0, 50.0))
    b.keep_up()
    assert far(b.at(), (48, 50)) >= 18 and far(b.at(), (58, 50)) <= REACH


def test_off_the_boss_and_in_reach_it_stays(clock: Clock, ground: MapModel) -> None:
    b = Follower([player(55, 50), worm(48, 50)], me=(68.0, 50.0))
    for _i in range(3):
        b.keep_up()
        clock.advance(5.0)
    assert b.walked == [] and b.slept


def test_out_of_reach_of_the_player_it_comes_back_into_it(clock: Clock, ground: MapModel) -> None:
    b = Follower([player(58, 50), worm(48, 50)], me=(88.0, 50.0))
    b.keep_up()
    assert far(b.at(), (48, 50)) >= 18 and far(b.at(), (58, 50)) <= REACH and len(b.walked) == 1
    clock.advance(1.0)
    b.keep_up()
    assert len(b.walked) == 1


def test_where_no_spot_is_in_reach_the_distance_comes_first(clock: Clock, ground: MapModel,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """Bob right on the boss and a heal of 12 yards: 19 steps from it, as near him as that lets us."""
    monkeypatch.setattr(teamheal, "heal_reach", returning(12.0))
    b = Follower([player(49, 50), worm(48, 50)], me=(75.0, 50.0))
    b.keep_up()
    assert 18 <= far(b.at(), (48, 50)) <= 19.5 and far(b.at(), (49, 50)) <= 21


def test_the_box_unticked_follows_as_before(clock: Clock, ground: MapModel) -> None:
    b = Follower([player(50, 50), worm(48, 50)], me=(30.0, 50.0), boss_fight_keep=False)
    b.keep_up()
    assert far(b.at(), (50, 50)) <= 4 and not b.said


def test_a_character_that_fights_from_close_by_follows_as_before(clock: Clock, ground: MapModel,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(follow, "help_target", returning(None))
    b = Follower([player(50, 50), worm(48, 50)], me=(30.0, 50.0), attack_range=4.0, follow_role="both")
    b.keep_up()
    assert far(b.at(), (50, 50)) <= 4


def test_a_boss_nobody_is_on_is_followed_past(clock: Clock, ground: MapModel) -> None:
    b = Follower([player(50, 50), worm(48, 50, hp=900000)], me=(30.0, 50.0))
    b.keep_up()
    assert far(b.at(), (50, 50)) <= 4
    b.self_["x"] = 30.0
    b.hitting = {-1}                                           # it strikes us: the team is on it
    b.keep_up()
    assert far(b.at(), (48, 50)) >= 17


def test_the_player_well_away_is_followed_round_the_boss(clock: Clock, ground: MapModel) -> None:
    b = Follower([player(85, 50), worm(48, 50)], me=(12.0, 50.0))
    b.keep_up()
    [(here, hops)] = b.plans
    assert far(b.at(), (85, 50)) <= 4
    assert min(far(c, (48, 50)) for c in cells_walked(ground, here, hops)) >= 17


def test_an_attacker_keeps_its_distance_between_fights_and_still_helps(
        clock: Clock, ground: MapModel, monkeypatch: pytest.MonkeyPatch) -> None:
    wolf_ = {"id": -9, "kind": "monster", "name": "Wolf", "x": 70.0, "y": 50.0, "hp": 5, "maxhp": 10}
    b = Follower([player(50, 50), worm(48, 50), wolf_], me=(68.0, 50.0), follow_role="both")
    helping: list[dict[str, Any] | None] = [wolf_, None]
    monkeypatch.setattr(follow, "help_target", stand_in(follow.help_target, lambda bot, snap, p: helping.pop(0)))
    b.keep_up()
    assert b.fights == [-9] and b.walked == []
    b.keep_up()
    assert b.fights == [-9] and b.walked == []                 # off the boss already: not walked up to Bob


def test_steps_beyond_the_attack_are_kept_by_the_healer_only(clock: Clock, ground: MapModel) -> None:
    b = Follower([], boss_fight_steps=30)
    assert bossrange.follow_kept(as_bot(b)) == 30.0
    b.p["follow_role"] = "attack"
    assert bossrange.follow_kept(as_bot(b)) == 19.0
    b.following = None
    assert bossrange.follow_kept(as_bot(b)) is None


def test_a_field_boss_counts_while_following_whatever_keep_away_says(clock: Clock, ground: MapModel) -> None:
    b = Follower([worm(48, 50)], follow_role="both")
    snap = b.snap()
    assert bossrange.fought(as_bot(b), snap, -3) is not None          # hurt, in sight, the team on it
    b.following = None
    assert bossrange.fought(as_bot(b), snap, -3) is None              # farming: walked away from instead


def test_once_the_team_is_on_it_a_wall_between_changes_nothing(monkeypatch: pytest.MonkeyPatch,
                                                               clock: Clock) -> None:
    field(monkeypatch)
    b = Follower([worm(48, 50)], me=(70.0, 50.0))
    assert bossrange._team_boss(as_bot(b), b.snap()) is not None      # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(b, "clear_shot", returning(False))             # it went behind a wall
    assert bossrange._team_boss(as_bot(b), b.snap()) is not None      # pyright: ignore[reportPrivateUsage]
    b.entities[0]["hp"] = 900000                                       # whole again: nobody is on it
    assert bossrange._team_boss(as_bot(b), b.snap()) is None          # pyright: ignore[reportPrivateUsage]


def test_caught_up_the_healer_stays_and_says_so(clock: Clock, ground: MapModel) -> None:
    b = Follower([player(50, 50), worm(48, 50)], me=(46.0, 50.0))
    b.__dict__.update(boss_range_arrived=clock.now, boss_range_caught=bossrange.CAUGHT_MOST - 1)
    b.keep_up()
    assert b.walked == [] and b.slept
    assert "Death Worm keeps up with us - staying where we are for a while" in b.said


def test_out_of_view_the_boss_is_moved_off_before_looking_for_the_player(clock: Clock, ground: MapModel) -> None:
    b = Follower([worm(48, 50)], me=(44.0, 50.0))
    assert bossrange.by_player(as_bot(b), b.snap(), None, 0)
    assert far(b.at(), (48, 50)) >= 18
    assert not bossrange.by_player(as_bot(b), b.snap(), None, 0)       # far enough: on to the player


def test_the_walks_of_a_follow_go_round_the_team_s_boss(clock: Clock, ground: MapModel) -> None:
    b = Follower([worm(48, 50)], me=(20.0, 50.0))
    with bossrange.round_bosses(as_bot(b), b.snap()):
        b.walk_to((80, 50))
    [(here, hops)] = b.plans
    assert min(far(c, (48, 50)) for c in cells_walked(ground, here, hops)) >= 17
    assert b.__dict__.get("walk_keep_off") is None


def test_the_follow_loop_looks_for_the_boss_before_its_walks(
        monkeypatch: pytest.MonkeyPatch, clock: Clock, ground: MapModel) -> None:
    """Bob out of view: a boss come close is moved off first, then the walk to where he is."""
    b = Follower([worm(48, 50)], me=(44.0, 50.0))
    order: list[str] = []
    looks = iter(range(3))

    class Over(Exception):
        pass

    def check() -> None:
        if next(looks, None) is None:
            raise Over

    def where_known(bot: Any, name: str, here: int, me: dict[str, Any]) -> bool:
        order.append("after Bob %s" % (bot.__dict__.get("walk_keep_off") is not None))
        return True
    b.check = check                                                  # type: ignore[method-assign]
    b.day_gate = lambda: None                                        # type: ignore[attr-defined]
    monkeypatch.setattr(follow.hazards, "guard", returning(False))
    monkeypatch.setattr(follow.poisonmap, "follow_round", returning(False))
    monkeypatch.setattr(follow, "_to_the_blacksmith", returning(False))
    monkeypatch.setattr(follow, "_follow_where_known", stand_in(follow._follow_where_known, where_known))  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(Over):
        follow._follow(as_bot(b), "Bob")                             # pyright: ignore[reportPrivateUsage]
    assert len(b.walked) == 1 and order == ["after Bob True", "after Bob True"]
    assert far(b.at(), (48, 50)) >= 18
    assert MID == b.map_id()


# ------------------------------------------------------------ the walks that end by a boss we keep off
class Stepper(Follower):
    """A Follower whose walks go cell by cell, each looked at, as the real ones do."""

    def walk_to(self, cell: tuple[float, float], map_change: bool = False, near: Any = None) -> str:
        goal = (int(cell[0]), int(cell[1]))
        here = (int(self.self_["x"]), int(self.self_["y"]))
        hops = self._walk_plan_off(atlas.model(MID), MID, here, goal, True, False, replan=False) or []
        self.plans.append((here, hops))
        at = here
        for hop in hops:
            for _a, c in atlas.model(MID).diag_steps(at, hop):
                self.self_["x"], self.self_["y"] = float(c[0]), float(c[1])
                if near is not None and near(self.self_):
                    self.walked.append(c)
                    return "near"
            at = hop
        self.self_["x"], self.self_["y"] = float(goal[0]), float(goal[1])
        self.walked.append(goal)
        return "arrived"


class Over(Exception):
    pass


def loop(b: Follower, monkeypatch: pytest.MonkeyPatch, clock: Clock, looks: int) -> list[str]:
    """The follow loop for so many looks: the waits for the team leader it came to."""
    left = iter(range(looks))

    def check() -> None:
        if next(left, None) is None:
            raise Over

    def sleep(seconds: float) -> None:
        b.slept.append(seconds)
        clock.advance(seconds)
    waited: list[str] = []

    def wait(bot: Any, name: str, why: str) -> None:
        waited.append(why)
        raise Over
    b.check = check                                                  # type: ignore[method-assign]
    b.sleep = sleep                                                  # type: ignore[method-assign]
    b.day_gate = lambda: None                                        # type: ignore[attr-defined]
    monkeypatch.setattr(follow.hazards, "guard", returning(False))
    monkeypatch.setattr(follow.poisonmap, "follow_round", returning(False))
    monkeypatch.setattr(follow, "_to_the_blacksmith", returning(False))
    monkeypatch.setattr(follow, "_wait_for_leader", stand_in(follow._wait_for_leader, wait))  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(Over):
        follow._follow(as_bot(b), "Bob")                             # pyright: ignore[reportPrivateUsage]
    return waited


def test_a_player_gone_from_view_by_the_boss_is_not_walked_back_to(
        clock: Clock, ground: MapModel, monkeypatch: pytest.MonkeyPatch) -> None:
    """Bob, beside a boss, is put out of view (a death, a stone): the follower keeps its distance and
    waits for him, never back and forth between the two for ever."""
    b = Stepper([player(50, 50), worm(48, 50)], me=(68.0, 50.0))
    seen_him: list[bool] = []

    def gone(snap: Any = None) -> list[Any]:
        if seen_him:
            b.entities[:] = [e for e in b.entities if e["kind"] != "player"]
        seen_him.append(True)
        return []
    b.count_kills = gone                                             # type: ignore[method-assign]
    b.keep_up()                                                      # (he is there: the distance kept)
    b.entities[:] = [e for e in b.entities if e["kind"] != "player"]
    b.self_.update(x=40.0, y=50.0)                                   # too close to it, as a move may leave us

    real = follow._follow_where_known                                # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(follow, "_follow_where_known", stand_in(real, lambda bot, name, here, me: None))  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(follow, "_last_seen", returning((MID, 50.0, 50.0, 1.0)))
    b.walked.clear()
    waited = loop(b, monkeypatch, clock, 400)
    assert waited == ["lost sight of Bob"]
    assert len(b.walked) <= 3 and far(b.at(), (48, 50)) >= 17
    assert all(far(w, (48, 50)) >= 17 for w in b.walked)


def test_seen_standing_by_the_boss_then_gone_the_follower_waits(
        clock: Clock, ground: MapModel, monkeypatch: pytest.MonkeyPatch) -> None:
    """The same, Bob's last place learnt by the loop itself (in view once, then gone)."""
    b = Stepper([player(50, 50), worm(48, 50)], me=(68.0, 50.0))
    looks: list[int] = []
    real_snap = b.snap

    def snap() -> dict[str, Any]:
        looks.append(1)
        if len(looks) > 3:
            b.entities[:] = [e for e in b.entities if e["kind"] != "player"]
        return real_snap()
    b.snap = snap                                                    # type: ignore[method-assign]
    waited = loop(b, monkeypatch, clock, 400)
    assert waited == ["lost sight of Bob"] and len(b.walked) <= 2
    assert all(far(w, (48, 50)) >= 17 for w in b.walked)


def test_a_player_out_of_view_by_the_boss_is_come_to_only_up_to_the_steps_kept(
        clock: Clock, ground: MapModel, monkeypatch: pytest.MonkeyPatch) -> None:
    """Bob, known from one of our games, stands beside the boss: the walk to him ends at the steps kept,
    and no walk after that brings us closer."""
    b = Stepper([worm(48, 50)], me=(95.0, 50.0))
    b.locate = lambda name: (MID, 50, 50)                            # type: ignore[attr-defined]
    me = b.snap()["self"]
    for _i in range(4):
        assert follow._follow_where_known(as_bot(b), "Bob", MID, me)  # pyright: ignore[reportPrivateUsage]
        clock.advance(1.0)
    assert 18 <= far(b.at(), (48, 50)) <= 21.5
    assert len(b.walked) == 1 and len(b.slept) >= 3                  # (no busy loop meanwhile)
    b.self_.update(x=95.0, y=50.0)
    follow._look_for(as_bot(b), "Bob", (MID, 50.0, 50.0, 1.0))       # pyright: ignore[reportPrivateUsage]
    assert 18 <= far(b.at(), (48, 50)) <= 21.5
    walks = len(b.walked)
    follow._look_for(as_bot(b), "Bob", (MID, 50.0, 50.0, 1.0))       # pyright: ignore[reportPrivateUsage]
    assert len(b.walked) == walks


def test_a_teammate_s_position_by_the_boss_is_come_to_only_up_to_the_steps_kept(
        clock: Clock, ground: MapModel, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(follow, "teammate_position", returning((50, 50)))
    b = Stepper([worm(48, 50)], me=(95.0, 50.0))
    follow._follow_where_known(as_bot(b), "Bob", MID, b.snap()["self"])  # pyright: ignore[reportPrivateUsage]
    assert 18 <= far(b.at(), (48, 50)) <= 21.5


def test_asked_to_come_we_walk_right_up_even_by_a_boss(clock: Clock, ground: MapModel) -> None:
    b = Stepper([worm(48, 50)], me=(95.0, 50.0))
    b.coming = True                                                  # a `come` while following
    b.locate = lambda name: (MID, 52, 50)                            # type: ignore[attr-defined]
    follow._follow_where_known(as_bot(b), "Bob", MID, b.snap()["self"])  # pyright: ignore[reportPrivateUsage]
    assert far(b.at(), (52, 50)) <= 4
    assert bossrange.walk_stop(as_bot(b), (52.0, 50.0)) is None


def test_the_walk_from_another_map_stops_at_the_steps_kept(clock: Clock, ground: MapModel) -> None:
    b = Stepper([worm(48, 50)], me=(95.0, 50.0))
    assert zonewalk.last_stretch(as_bot(b), {"do": "walk", "map": MID, "cell": [50, 50]}) == "near"
    assert 18 <= far(b.at(), (48, 50)) <= 21.5
    b.following = None                                               # any other walk: as ever
    assert zonewalk.last_stretch(as_bot(b), {"do": "walk", "map": MID, "cell": [50, 50]}) == "arrived"


def test_in_a_fight_the_move_off_the_boss_stays_in_the_heals_reach_of_the_player(
        clock: Clock, ground: MapModel) -> None:
    b = Follower([player(62, 50), worm(48, 50)], me=(44.0, 50.0), follow_role="both")
    snap = b.snap()
    got = bossrange.fought(as_bot(b), snap, -1)
    assert got is not None and bossrange.step(as_bot(b), snap, -1, got, 19.0)
    assert 17 <= far(b.at(), (48, 50)) <= 19.5 and far(b.at(), (62, 50)) <= REACH


def test_the_healer_keeps_the_team_in_reach_too(clock: Clock, ground: MapModel,
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(teamheal, "heal_reach", returning(20.0))
    ann = dict(player(48, 68), id=51, name="Ann")
    b = Follower([player(66, 50), ann, worm(48, 50)], me=(82.0, 50.0))
    b.team_names = {"ann"}                                           # type: ignore[attr-defined]
    b.keep_up()
    assert far(b.at(), (48, 50)) >= 18 and far(b.at(), (66, 50)) <= 20 and far(b.at(), (48, 68)) <= 20


def test_in_reach_of_the_player_but_not_of_a_teammate_it_moves_to_both(
        clock: Clock, ground: MapModel, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(teamheal, "heal_reach", returning(20.0))
    ann = dict(player(48, 68), id=51, name="Ann")
    b = Follower([player(66, 50), ann, worm(48, 50)], me=(68.0, 50.0))
    b.team_names = {"ann"}                                           # type: ignore[attr-defined]
    b.keep_up()
    assert len(b.walked) == 1 and far(b.at(), (66, 50)) <= 20 and far(b.at(), (48, 68)) <= 20
    clock.advance(5.0)
    b.keep_up()
    assert len(b.walked) == 1                                        # both in reach: it stays


def test_a_healer_with_no_attack_on_its_keys_keeps_the_distance_too(clock: Clock, ground: MapModel) -> None:
    b = Follower([player(50, 50), worm(48, 50)], me=(46.0, 50.0), attack_range="auto")
    assert bossrange.follow_kept(as_bot(b)) == 19.0
    b.keep_up()
    assert far(b.at(), (48, 50)) >= 18
    b.p["follow_role"] = "both"                                      # it attacks from close by: as before
    assert bossrange.follow_kept(as_bot(b)) is None


def test_waiting_for_the_leader_a_boss_come_close_is_moved_off(
        clock: Clock, ground: MapModel, monkeypatch: pytest.MonkeyPatch) -> None:
    b = Follower([worm(48, 50)], me=(44.0, 50.0))
    looks = iter(range(1))

    def check() -> None:
        if next(looks, None) is None:
            raise Over
    b.check = check                                                  # type: ignore[method-assign]
    monkeypatch.setattr(follow.poisonmap, "follow_round", returning(False))
    monkeypatch.setattr(follow, "_to_the_blacksmith", returning(False))
    monkeypatch.setattr(follow, "teleport", returning(False))
    with pytest.raises(Over):
        follow._wait_for_leader(as_bot(b), "Bob", "lost sight of Bob")   # pyright: ignore[reportPrivateUsage]
    assert far(b.at(), (48, 50)) >= 18


def test_the_walk_to_where_they_were_goes_round_the_boss(
        clock: Clock, ground: MapModel, monkeypatch: pytest.MonkeyPatch) -> None:
    b = Follower([worm(48, 50)], me=(20.0, 50.0))
    planned: list[bool] = []

    def after(bot: Any, name: str, here: int, me: dict[str, Any], seen: Any) -> str:
        planned.append(bot.__dict__.get("walk_keep_off") is not None)
        return "walked"
    monkeypatch.setattr(follow, "_after_them", stand_in(follow._after_them, after))  # pyright: ignore[reportPrivateUsage]
    where = iter([(MID, 80.0, 50.0)])                                # the team phrase, once
    monkeypatch.setattr(follow, "_follow_where_known",
                        stand_in(follow._follow_where_known, lambda bot, name, here, me: next(where, None)))  # pyright: ignore[reportPrivateUsage]
    loop(b, monkeypatch, clock, 3)
    assert planned and all(planned)


def test_a_healer_s_walk_round_the_boss_leaves_the_pet_alone(
        clock: Clock, ground: MapModel, monkeypatch: pytest.MonkeyPatch) -> None:
    kept_pets: list[str] = []
    monkeypatch.setattr(bossrange.pets, "look_after",
                        stand_in(bossrange.pets.look_after, lambda b, snap: kept_pets.append("pet")))
    b = Follower([player(50, 50), worm(48, 50)], me=(46.0, 50.0))
    b.keep_up()
    assert b.walked and b.near_said and kept_pets == []
    b = Follower([player(50, 50), worm(48, 50)], me=(46.0, 50.0), follow_role="attack")
    monkeypatch.setattr(follow, "help_target", returning(None))
    b.keep_up()
    assert b.walked and kept_pets                                    # one that fights looks after it
