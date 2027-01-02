"""A chest is raced for: still there after "Open the chest", it is chosen again at once, three
times in all; then, or when it can't be talked to, left only 20 seconds and tried again for as long
as it is there. A fight, a boss or chests turned off come first, one gone before the choice is
someone else's, and why a chest didn't open is not said aloud again at every new try."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from conftest import JsonOnly, as_bot
from test_chests import Bot, chest, go, wolf

from unclefarmer.engine import chests
from unclefarmer.engine.botparts.dialogs import DialogsMixin

MAP = 5281


class Racer(Bot):
    """A chest that is still there after the first `stays` choices; talk() and choose() say aloud
    what failed as the real ones do (say_trouble), and every look notes the chests, as the real
    snap."""

    trouble_heard: set[str] | None = None
    talk_tend: Callable[[], bool] | None = None

    def __init__(self, entities: list[dict[str, Any]] | None = None, p: dict[str, Any] | None = None,
                 stays: int = 99) -> None:
        super().__init__([chest(x=110, y=104)] if entities is None else entities, p)
        self.stays = stays
        self.ways: list[bool] = []              # keys or not, choice by choice
        self.at: tuple[float, float] | None = None     # the chest talked to last
        self.stuck_in_a_row = 0
        self.on_choice: list[Any] = []          # what happens after the n-th choice
        self.on_talk: list[Any] = []            # ... at the n-th talk, before it answers
        self.on_menu: list[Any] = []            # ... and once the n-th menu is up

    def snap(self) -> dict[str, Any]:
        s = super().snap()
        self.chests.note(s, self.clock.time())
        return s

    def take(self) -> None:
        """Someone opens every chest."""
        self.entities = [e for e in self.entities if not chests.is_chest(e)]

    def trouble(self, line: str) -> None:
        DialogsMixin.say_trouble(as_bot(self), line)

    def talk(self, name: str, at: Any = None, stand: Any = None) -> bool:
        self.talks.append((name, at))
        self.at = at
        if self.on_talk:
            self.on_talk.pop(0)(self)
        if not self.answers or not any(chests.is_chest(e) and (e["x"], e["y"]) == at for e in self.entities):
            self.trouble("Chest didn't answer")
            return False
        if self.on_menu:
            self.on_menu.pop(0)(self)
        return True

    def choose(self, pattern: str, row: str | None = None, keys: bool = False,
               still: Any = None) -> dict[str, Any] | None:
        if still is not None and not still():
            return None
        self.ways.append(keys)
        if not self.menu_has_open:
            self.trouble("the menu has no entry like \"open the chest\"")
            return None
        if len(self.ways) > self.stays:
            self.entities = [e for e in self.entities if not (chests.is_chest(e) and (e["x"], e["y"]) == self.at)]
        if self.on_choice:
            self.on_choice.pop(0)(self)
        return {"options": ["Open the chest"]}

    def spoken(self, part: str) -> int:
        return sum(1 for line, speak in self.lines if speak and part in line)

    def logged(self, part: str) -> int:
        return sum(1 for line, _speak in self.lines if part in line)


def rounds(b: Racer, n: int) -> None:
    """n times the farm loop's look: go, then past the pause."""
    for _i in range(n):
        assert go(b)
        b.clock.advance(chests.PAUSE + 0.1)


# ---------------------------------------------------------------- again at once
def test_a_chest_that_stays_is_chosen_again_at_once() -> None:
    b = Racer(stays=2)
    start = b.clock.time()
    assert go(b)
    assert b.ways == [False, False, False] and len(b.talks) == 3
    assert b.chests.opened == 1 and b.chests.skip == {} and b.chests.failed == {} and b.chests.said == {}
    assert b.clock.time() - start < 3 * chests.GONE_WAIT + 1          # no wait between the tries
    assert b.spoken("opened a chest") == 1


def test_with_the_box_ticked_the_tries_after_the_first_use_the_keys() -> None:
    b = Racer(p={"menu_keys_retry": True})
    assert go(b)
    assert b.ways == [False, True, True]
    assert b.logged("once more with the keys") == 2 and b.chests.opened == 0


def test_after_three_tries_it_is_left_a_short_moment_and_tried_again_for_as_long_as_it_is_there() -> None:
    b = Racer()
    assert go(b)
    assert len(b.talks) == 3
    assert b.chests.skip == {-129: b.clock.time() + chests.PAUSE}
    assert chests.pick(as_bot(b), b.snap()) is None and not chests.stops_walk(as_bot(b), b.snap())
    b.clock.advance(chests.PAUSE + 0.1)
    assert chests.stops_walk(as_bot(b), b.snap())              # a patrol walk ends for it again
    rounds(b, 20)                                              # ten minutes: long past the old give up
    assert len(b.talks) == 3 + 20 * 3 and b.chests.opened == 0
    assert b.ways == [False] * len(b.talks)                    # box unticked: never the keys


# ---------------------------------------------------------------- what comes first
def test_attacked_between_tries_it_stops_and_comes_back_at_once() -> None:
    b = Racer(p={"menu_keys_retry": True})

    def hit(bot: Racer) -> None:
        bot.hitting = {-1}
    b.on_choice = [hit]
    assert go(b)
    assert len(b.talks) == 1 and b.chests.skip == {} and b.chests.failed == {-129: 1}
    assert not go(b)                                           # the fight first
    b.hitting = set()
    assert go(b)                                               # at once: no pause
    assert b.ways == [False, True, True]                       # counted across the two rounds
    assert -129 in b.chests.skip


def test_a_boss_come_between_tries_stops_them(monkeypatch: pytest.MonkeyPatch) -> None:
    boss = dict(wolf(112, 100), id=-50, name="King beetle", hp=79730, maxhp=79730)
    monkeypatch.setattr(chests.bosses, "names", lambda: {"king beetle"})
    b = Racer()

    def arrives(bot: Racer) -> None:
        bot.entities.append(boss)
    b.on_choice = [arrives]
    assert go(b)
    assert len(b.talks) == 1 and b.chests.skip == {}
    assert not go(b)                                           # keep_away's business now
    b.entities.remove(boss)
    assert go(b) and len(b.talks) == 3


def test_chests_turned_off_between_tries_stops_them() -> None:
    b = Racer()

    def off(bot: Racer) -> None:
        bot.p["open_chests"] = False
    b.on_choice = [off]
    assert go(b)
    assert len(b.talks) == 1 and b.chests.skip == {} and not go(b)


def test_talk_failing_while_attacked_leaves_no_pause() -> None:
    b = Racer()
    b.answers = False

    def hit(bot: Racer) -> None:
        bot.hitting = {-1}
    b.on_talk = [hit]
    assert go(b)
    assert b.chests.skip == {} and len(b.talks) == 1


def test_one_we_cannot_talk_to_while_attacked_every_time_is_left_after_three_talks() -> None:
    # a map where something casts at us during every talk: without a count it was gone back to
    # after every lull, with no pause ever
    b = Racer()
    b.answers = False

    def hit(bot: Racer) -> None:
        bot.hitting = {-1}
    b.on_talk = [hit] * 6
    for _i in range(chests.TRIES - 1):
        assert go(b)
        assert b.chests.skip == {}
        b.hitting = set()                                       # the fight is over
    assert go(b)
    assert b.chests.skip == {-129: b.clock.time() + chests.PAUSE} and b.chests.unanswered == {}
    b.hitting = set()
    assert not go(b)                                            # the pause, lull or not
    b.clock.advance(chests.PAUSE + 0.1)
    for _i in range(chests.TRIES - 1):                          # counted afresh after it
        assert go(b)
        assert b.chests.skip.get(-129, 0) <= b.clock.time()
        b.hitting = set()
    assert go(b)
    assert b.chests.skip[-129] > b.clock.time() and len(b.talks) == 2 * chests.TRIES


# ---------------------------------------------------------------- someone else's
@pytest.mark.parametrize("keys", [False, True])
def test_one_gone_once_the_menu_is_up_is_not_chosen_nor_counted(keys: bool) -> None:
    b = Racer(p={"menu_keys_retry": keys}, stays=0)             # choosing would "open" it
    b.on_menu = [Racer.take]
    assert go(b)
    assert b.ways == [] and b.chests.opened == 0 and b.chests.skip == {} and b.chests.seen == {}
    assert b.logged("someone else opened it") == 1 and not go(b)
def test_taken_by_someone_between_two_tries_is_not_counted() -> None:
    def still_there(bot: Racer) -> None:
        pass

    b = Racer()
    b.on_talk = [still_there, Racer.take]                      # gone as we talk the second time
    assert go(b)
    assert b.chests.opened == 0 and b.chests.skip == {} and b.chests.seen == {} and b.chests.failed == {}
    assert b.logged("someone else opened it") == 1 and not go(b)


def test_taken_as_we_choose_again_after_a_menu_without_the_entry() -> None:
    b = Racer()
    asked: list[str] = []

    def choose(pattern: str, row: str | None = None, keys: bool = False,
               still: Any = None) -> dict[str, Any] | None:
        asked.append(pattern)
        if len(asked) == 2:
            b.take()                                            # as the second menu is read
        return None
    b.choose = choose
    assert go(b)
    assert len(asked) == 2 and len(b.talks) == 2
    assert b.chests.opened == 0 and b.chests.skip == {} and b.logged("someone else opened it") == 1


@pytest.mark.parametrize("nth", [1, 2])
@pytest.mark.parametrize(("after", "ours"), [(chests.GONE_WAIT, True), (chests.GONE_WAIT + 0.1, False)])
def test_with_no_bag_to_read_a_slow_game_counts_within_the_wait_only(after: float, ours: bool, nth: int) -> None:
    class Slow(Racer):
        gone_at = float("inf")

        def sleep(self, seconds: float) -> None:
            super().sleep(seconds)
            if self.clock.time() >= self.gone_at:
                self.take()

        def close_dialogs(self) -> None:
            super().close_dialogs()
            if self.gone_at < float("inf"):
                self.take()                                    # just after the wait: not ours

    b = Slow()

    def later(bot: Slow) -> None:
        bot.gone_at = bot.clock.time() + after

    def nothing(bot: Slow) -> None:
        pass
    b.on_choice = [nothing] * (nth - 1) + [later]
    assert go(b)
    assert b.chests.opened == int(ours) and len(b.ways) == nth
    assert b.logged("someone else opened it") == int(not ours)


def test_taken_during_the_pause_is_not_walked_after_for_long() -> None:
    b = Racer()
    assert go(b)
    b.take()
    b.clock.advance(chests.PAUSE + 0.1)
    b.snap()
    assert go(b)                                               # back to its place: empty
    assert len(b.talks) == 3 and b.chests.seen == {} and b.chests.opened == 0
    assert b.logged("someone else opened it") == 1 and not go(b)


# ---------------------------------------------------------------- never the same sentence in a loop
def test_a_chest_that_never_answers_is_spoken_of_once() -> None:
    b = Racer()
    b.answers = False
    rounds(b, 6)
    assert len(b.talks) == 6                                   # one talk a round: no rush at once
    assert b.spoken("didn't answer") == 1 and b.logged("didn't answer") == 6


def test_a_menu_without_the_entry_is_asked_again_and_spoken_of_once() -> None:
    b = Racer()
    b.menu_has_open = False
    rounds(b, 3)
    assert len(b.ways) == 9 and b.chests.opened == 0
    assert b.spoken("no entry like") == 1 and b.logged("no entry like") == 9
    assert b.logged("still there") == 0                        # nothing was chosen


def test_another_chest_under_the_same_id_is_spoken_of_again() -> None:
    b = Racer()
    b.answers = False
    assert go(b)
    b.chests.forget(MAP)                                       # the game announced it opened
    b.clock.advance(chests.PAUSE + 0.1)
    assert go(b)
    assert b.spoken("didn't answer") == 2


def test_a_warning_on_the_way_is_said_at_every_try() -> None:
    # the walk inside talk() warns of its own things (potions, stuck, repairs): only why the chest
    # didn't open is said once
    class Warned(Racer):
        def talk(self, name: str, at: Any = None, stand: Any = None) -> bool:
            self.log("no blue potions left", speak=True)
            return super().talk(name, at, stand)

    b = Warned()
    b.answers = False
    rounds(b, 3)
    assert b.spoken("no blue potions left") == 3 and b.spoken("didn't answer") == 1


def test_trouble_is_said_as_before_once_the_try_is_over_even_after_an_error() -> None:
    b = Racer()

    def broken(bot: Racer) -> None:
        raise RuntimeError("the game is gone")
    b.on_talk = [broken]
    with pytest.raises(RuntimeError):
        go(b)
    assert b.closed == 1 and b.modes_set == 1 and b.trouble_heard is None
    b.trouble("Chest didn't answer")
    b.trouble("Chest didn't answer")
    assert b.spoken("didn't answer") == 2


# ---------------------------------------------------------------- what the game says, several chests
def test_what_the_game_said_is_logged_once_the_tries_are_over() -> None:
    class Full(Racer):
        def __init__(self) -> None:
            super().__init__()
            self.a = JsonOnly(lambda line: {"now": 7, "said": [{"text": "Your bag is full"}]})

    b = Full()
    assert go(b)
    assert [speak for line, speak in b.lines if "the game said: Your bag is full" in line] == [False]
    assert b.chests.opened == 0 and len(b.talks) == 3


def test_another_chest_is_opened_while_the_first_one_waits() -> None:
    near, far = chest(-5, 110, 100), chest(-6, 130, 100)
    b = Racer([near, far], stays=3)
    assert go(b)
    assert [at for _name, at in b.talks] == [(110, 100)] * 3 and list(b.chests.skip) == [-5]
    assert go(b)
    assert b.talks[-1][1] == (130, 100) and b.chests.opened == 1
    b.clock.advance(chests.PAUSE + 0.1)
    assert go(b)
    assert b.talks[-1][1] == (110, 100) and b.chests.opened == 2


# ---------------------------------------------------------------- one out of sight
def remembered_far(b: Racer) -> None:
    """A chest seen 100 steps away, out of sight now."""
    b.snap()
    b.entities = []


def test_a_remembered_chest_we_never_got_to_is_kept_and_tried_again() -> None:
    b = Racer([chest(x=200.0, y=100.0)])
    remembered_far(b)
    assert go(b)
    assert b.chests.skip == {-129: b.clock.time() + chests.PAUSE}
    assert -129 in b.chests.seen and b.logged("someone else opened it") == 0
    b.clock.advance(chests.PAUSE + 0.1)
    assert go(b) and len(b.talks) == 2
    assert b.spoken("didn't answer") == 1


def test_a_stuck_walk_back_to_a_chest_is_no_step_toward_a_lost_bot() -> None:
    class Stuck(Racer):
        def walk_to(self, cell: tuple[float, float], near: Any = None) -> str:
            self.stuck_in_a_row = 4
            return "stuck"

    b = Stuck([chest(x=200.0, y=100.0)])
    remembered_far(b)
    assert go(b)
    assert b.stuck_in_a_row == 0
