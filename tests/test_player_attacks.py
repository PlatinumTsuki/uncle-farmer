"""A player (or a player's pet) striking us: said once a minute each (say_player_attacks), and left for
town when the character's settings say so (leave_on_player_attack), the way a lost fight is. Both off
unless ticked, then nothing reads or does anything. A heal or a buff is no strike, monsters and guards
are no players, and the bot never leaves a dungeon or a wedding hall."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import Clock, as_bot, returning
from test_flee import Fleer
from test_health import H
from unclefarmer import settings
from unclefarmer.clock import CLOCK
from unclefarmer.engine import players
from unclefarmer.engine.botparts.base import LosingFight, Stopped
from unclefarmer.engine.botparts.health import HealthMixin

ME, BOB, PET, MONSTER = 100, 7, 8, -5
HIT, DODGE, CRIT, HEAL, HOT, DOT = 0, 2, 5, 6, 16, 8
SEEN = [{"id": BOB, "kind": "player", "name": "Bob"},
        {"id": PET, "kind": "player", "name": "Tiger Rex belongs to  Bob"}]
BOTH = {"say_player_attacks": True, "leave_on_player_attack": True}


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock()
    monkeypatch.setattr(CLOCK, "time", c)
    return c


def cast(caster: int, result: int = HIT, amount: int = 40, target: int = ME, t: float = 1000.0) -> dict[str, Any]:
    return {"t": t * 1000, "caster": caster, "skill": "Level 2 Fireball", "hits": [[target, result, amount]]}


class Struck(Fleer):
    """A farm that a player's casts reach: attackers() reads them as the real one does."""

    may_leave = HealthMixin.may_leave

    def __init__(self, profile: dict[str, Any] | None = None) -> None:
        super().__init__([100], {**BOTH, **(profile or {})})
        self.casts: list[dict[str, Any]] = []
        self.reads = 0
        self.seen = SEEN

    def attackers(self) -> set[int]:
        self.reads += 1
        players.note(as_bot(self), self.casts, ME, {55}, self.seen)
        return set()

    def hazard_free(self) -> None:
        pass


def said(b: Struck) -> list[str]:
    return [line for line in b.spoken if "attacking you" in line]


def check(b: Struck) -> None:
    players.check(as_bot(b))


def test_both_boxes_are_off_for_a_new_character_and_then_nothing_happens() -> None:
    assert settings.PROFILE_DEFAULTS["say_player_attacks"] is False
    assert settings.PROFILE_DEFAULTS["leave_on_player_attack"] is False
    b = Struck({"say_player_attacks": False, "leave_on_player_attack": False})
    b.casts = [cast(BOB)]
    check(b)
    assert b.reads == 0 and not said(b)


@pytest.mark.parametrize(("result", "amount", "strikes"), [
    (HIT, 40, True), (CRIT, 90, True), (DODGE, 0, True), (DOT, 12, True),
    (HEAL, 300, False), (HOT, 20, False), (HEAL | HOT, 20, False), (HIT, 0, False)])
def test_damage_and_dodges_are_strikes_heals_and_buffs_are_not(result: int, amount: int, strikes: bool) -> None:
    assert players.strikes_us(result, amount) is strikes
    assert bool(players.struck_by([cast(BOB, result, amount)], ME, set())) is strikes


@pytest.mark.parametrize("row", [cast(MONSTER), cast(ME), cast(55), cast(BOB, target=BOB), {"caster": BOB},
                                 {"caster": BOB, "hits": [[ME]]}, {"hits": [[ME, 0, 4]]}])
def test_monsters_our_own_casts_our_pets_and_blows_at_others_are_no_players_strike(row: dict[str, Any]) -> None:
    assert players.struck_by([row], ME, {55}) == []


def test_a_strike_is_said_once_a_minute_for_each_attacker(clock: Clock) -> None:
    b = Struck({"leave_on_player_attack": False})
    b.casts = [cast(BOB), cast(PET), cast(9)]
    check(b)
    assert said(b) == ["Bob is attacking you", "a player is attacking you"]      # the pet is Bob's; 9 unknown
    clock.advance(30)
    check(b)
    assert len(said(b)) == 2
    clock.advance(31)
    check(b)
    assert len(said(b)) == 4


def test_a_player_out_of_sight_keeps_the_name_seen_before(clock: Clock) -> None:
    b = Struck({"leave_on_player_attack": False})
    b.casts = [cast(BOB)]
    check(b)
    b.seen = []
    clock.advance(70)
    check(b)
    assert said(b) == ["Bob is attacking you"] * 2


def test_leaving_raises_as_a_lost_fight_does_once_for_one_strike(clock: Clock) -> None:
    b = Struck()
    b.casts = [cast(BOB)]
    with pytest.raises(LosingFight):
        check(b)
    assert b.__dict__["fled_from"] == "Bob"
    check(b)                                     # the same casts read again: no second departure
    clock.advance(70)
    check(b)
    b.casts = [cast(BOB, t=1100.0)]
    with pytest.raises(LosingFight):
        check(b)


@pytest.mark.parametrize("why", ["dungeon", "wedding hall", "in instance", "trip", "in town", "no hearthstone",
                                 "not farming", "stone failed"])
def test_it_never_leaves_where_a_lost_fight_would_not(why: str, clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    b = Struck()
    b.casts = [cast(BOB)]
    if why == "dungeon":
        monkeypatch.setattr(players.dungeonhold, "kept", returning("dungeon"))
    elif why == "wedding hall":
        monkeypatch.setattr(players.dungeonhold, "kept", returning("wedding"))
    elif why == "in instance":
        b.in_instance = True
    elif why == "trip":
        b.traveling = True
    elif why == "in town":
        b.map = 1081
    elif why == "no hearthstone":
        b.hearthstone = False
    elif why == "not farming":
        b.farming_on = None
    else:
        b.flee_wait_until = clock.now + 30
    check(b)
    assert said(b) == ["Bob is attacking you"] and "fled_from" not in b.__dict__
    check(b)                                     # nothing kept for later
    monkeypatch.setattr(players.dungeonhold, "kept", returning(None))
    b.in_instance, b.traveling, b.map, b.hearthstone, b.farming_on, b.flee_wait_until = (False, False, 5281, True,
                                                                                         5281, 0.0)
    check(b)


def test_a_teammate_is_said_but_sends_nobody_away() -> None:
    b = Struck()
    b.team_names = {"bob"}
    b.casts = [cast(BOB)]
    check(b)
    assert said(b) == ["Bob is attacking you"]


def test_a_strike_older_than_a_moment_is_no_reason_to_leave(clock: Clock) -> None:
    b = Struck()
    b.casts = [cast(BOB)]
    players.note(as_bot(b), b.casts, ME, set(), b.seen)      # read during a walk
    clock.advance(players.LEAVE_WITHIN + 1)
    check(b)                                                  # no raise


def test_without_our_own_id_nothing_is_judged() -> None:
    b = Struck()
    players.note(as_bot(b), [cast(BOB)], None, set(), b.seen)
    assert not said(b) and players.state(as_bot(b)).leave is None


def test_the_flight_says_who_and_goes_back_without_the_too_hard_words(clock: Clock) -> None:
    b = Struck()
    b.__dict__["fled_from"] = "Bob"
    b._flee(5281)                                              # pyright: ignore[reportPrivateUsage]
    assert b.go_home_calls == [3] and b.travels == [(5281, None)]
    assert "Bob is attacking you - leaving: hearthstone to town" in b.spoken
    assert not any("HP stayed under" in line for line in b.spoken) and "fled_from" not in b.__dict__


def test_three_departures_for_players_end_the_run_in_town(clock: Clock) -> None:
    b = Struck()
    for _turn in range(2):
        b.__dict__["fled_from"] = "Bob"
        b.hp = [100]
        b.map = 5281
        b._flee(5281)                                          # pyright: ignore[reportPrivateUsage]
        clock.advance(60)
    b.__dict__["fled_from"] = "Bob"
    b.map = 5281
    with pytest.raises(Stopped) as stop:
        b._flee(5281)                                          # pyright: ignore[reportPrivateUsage]
    assert str(stop.value) == "players attacked too often" and stop.value.stay
    assert "left for town 3 times in 30 minutes - stopping here" in b.spoken


@pytest.mark.parametrize("ticked", [False, True])
def test_the_bots_own_look_after_leaves_only_for_who_ticked_it(ticked: bool) -> None:
    """look_after raises the LosingFight the farm loop answers with the flight to town."""
    class Looking(H):
        may_leave = HealthMixin.may_leave
        in_instance = False
        farming_on = 5281

        def attackers(self) -> set[int]:
            players.note(as_bot(self), [cast(BOB)], ME, set(), SEEN)
            return set()

        def map_id(self) -> int:
            return 5281

        def has_hearthstone(self) -> bool:
            return True

    h = Looking({"leave_on_player_attack": ticked, "repair_with": "off"})
    h.held = set()
    h._me = {"hp": 1000, "maxhp": 1000}
    if ticked:
        with pytest.raises(LosingFight):
            h.look_after()
    else:
        h.look_after()
        assert "player_attacks" not in h.__dict__
