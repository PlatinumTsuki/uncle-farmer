"""A follower that only heals reads its skills itself: a follow asked by private message (and any run that
placed no keys) starts without a skill book, and the team heal used to find none - the follower healed
nobody until it was hurt itself, and said it had no team heal."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import Clock, as_bot, stand_in

from test_team_heal import LEADER, Book, Healer, player, snap
from unclefarmer.engine import follow, teamheal


class Reads:
    """Stands in for combat.SkillBook: counts how often the skills were read."""

    made = 0
    ok = True

    def __init__(self, bot: Any) -> None:
        type(self).made += 1
        self.book = Book()

    def healer(self) -> Any:
        return self.book.healer()

    def own_heal_mark(self) -> float | None:
        return self.book.own_heal_mark()

    def gcd_wait(self, now: float) -> bool:
        return False

    def ready(self, x: Any, now: float) -> bool:
        return True

    def press_support(self, x: Any, now: float) -> Any:
        return self.book.press_support(x, now)


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> type[Reads]:
    Reads.made = 0
    monkeypatch.setattr(teamheal.combat, "SkillBook", Reads)
    return Reads


def bare(clock: Clock) -> Healer:
    b = Healer(clock)
    b.skillbook = None                       # no run placed keys: nothing read yet
    b.p["smart_skills"] = True
    return b


def test_a_follower_without_a_book_reads_its_skills_and_heals(clock: Clock, reads: type[Reads]) -> None:
    b = bare(clock)
    assert teamheal.look_after(as_bot(b), snap(player(LEADER, "Leader", 5000)))
    assert b.pressed == ["alt+3"] and reads.made == 1


def test_the_heal_reach_is_known_before_anyone_is_hurt(clock: Clock, reads: type[Reads]) -> None:
    b = bare(clock)
    assert teamheal.heal_reach(as_bot(b)) == 12
    assert teamheal.heal_reach(as_bot(b)) == 12 and reads.made == 1      # read once, not at every look


def test_a_heal_only_follow_does_not_say_it_has_no_team_heal(clock: Clock, reads: type[Reads],
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    b = bare(clock)
    b.p["follow_role"] = "heal"  # pyright: ignore[reportArgumentType]
    monkeypatch.setattr(follow, "_follow", stand_in(follow._follow, lambda bot, name: None))   # pyright: ignore[reportPrivateUsage]
    follow.follow(as_bot(b), "Leader", {"role": "heal"})
    assert not any("no team heal" in line for line in b.lines)


def test_smart_skills_off_reads_nothing(clock: Clock, reads: type[Reads]) -> None:
    b = bare(clock)
    b.p["smart_skills"] = False
    assert teamheal.heal_reach(as_bot(b)) is None and reads.made == 0
    assert not teamheal.look_after(as_bot(b), snap(player(LEADER, "Leader", 5000)))


def test_a_swift_beast_reads_nothing(clock: Clock, reads: type[Reads]) -> None:
    b = bare(clock)
    b.walk_only = True
    assert teamheal.heal_reach(as_bot(b)) is None and reads.made == 0


def test_a_book_that_is_there_is_never_read_again(clock: Clock, reads: type[Reads]) -> None:
    b = Healer(clock)
    assert teamheal.look_after(as_bot(b), snap(player(LEADER, "Leader", 5000)))
    assert reads.made == 0


def test_a_class_without_a_heal_still_has_none(clock: Clock, reads: type[Reads], monkeypatch: pytest.MonkeyPatch) -> None:
    b = bare(clock)
    monkeypatch.setattr(Reads, "healer", lambda self: None)  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    assert teamheal.heal_reach(as_bot(b)) is None
    assert not teamheal.look_after(as_bot(b), snap(player(LEADER, "Leader", 5000)))
