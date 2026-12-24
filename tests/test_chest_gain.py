"""A chest is ours when the bag gained something from it: arnebia or any item since just before our
first "Open the chest". One that leaves with nothing gained was someone else's, or we are too high
in level for the area. When the bag can't tell (unread, or filled meanwhile by something else), a
chest gone right after our choice still counts, and any other was someone else's."""

from __future__ import annotations

from typing import Any

import pytest

from conftest import as_bot, Clock, JsonOnly
from test_chest_hunt import APPEARS, OPENED, Hunter, Link
from test_chest_retries import Racer
from test_chests import chest, go

from unclefarmer import stats
from unclefarmer.engine import chesthunt, chests

NOTHING = "the chest gave nothing: someone else opened it, or your level is too high for this area"
ELSE = "the chest is gone: someone else opened it"
ARNEBIA = {"arnebia": 9190}
SHARDS = {"Level 1 Obsidian Shard": 24}


class Looter(Racer):
    """A Racer with a bag: a chest our own choice takes away fills it with `loot`."""

    def __init__(self, entities: list[dict[str, Any]] | None = None, p: dict[str, Any] | None = None,
                 stays: int = 0, loot: dict[str, int] | None = None) -> None:
        super().__init__(entities, p, stays)
        self.bag: dict[str, int] = {"arnebia": 1000, "Small Fish": 2}
        self.loot: dict[str, int] = dict(ARNEBIA if loot is None else loot)
        self.unreadable = False            # every reading is an error reply
        self.bag_unread = False
        self.kills = 0
        self.harvests = 0
        self.pieces: list[dict[str, Any]] = [{"name": "Old Boots", "uid": 1, "equipped": 1}]
        self.pieces_unread = False
        self.a = JsonOnly(self.answer)

    def answer(self, line: str) -> Any:
        assert line == "mem equipment"
        return {"error": "busy"} if self.pieces_unread or self.unreadable else [dict(r) for r in self.pieces]

    def bag_rows(self) -> list[dict[str, Any]]:
        self.bag_unread = self.unreadable
        return [] if self.unreadable else [{"name": n, "count": c} for n, c in self.bag.items()]

    def gain(self, loot: dict[str, int] | None = None) -> None:
        for name, count in (self.loot if loot is None else loot).items():
            self.bag[name] = self.bag.get(name, 0) + count

    def choose(self, pattern: str, row: str | None = None, keys: bool = False,
               still: Any = None) -> dict[str, Any] | None:
        before = len(chests.in_sight({"entities": self.entities}))
        got = super().choose(pattern, row, keys, still)
        if got is not None and len(chests.in_sight({"entities": self.entities})) < before:
            self.gain()
        return got


def ours(b: Looter, loot_line: str) -> None:
    assert b.chests.opened == 1 and b.spoken("opened a chest (1 this run)") == 1
    assert b.logged(loot_line) == 1 and b.logged(NOTHING) == 0 and b.logged(ELSE) == 0
    assert b.chests.chose == {}


def not_ours(b: Looter) -> None:
    """Nothing gained: not counted, not said to be opened by us, said once and aloud."""
    assert b.chests.opened == 0 and b.logged("opened a chest") == 0 and b.logged("the chest gave:") == 0
    assert b.spoken(NOTHING) == 1 and b.logged(ELSE) == 0 and b.chests.chose == {}
    assert b.chests.seen == {}
    assert not go(b) and b.logged(NOTHING) == 1


def silent(b: Looter, opened: int = 0) -> None:
    assert b.chests.opened == opened and b.logged(NOTHING) == 0 and b.logged(ELSE) == 0
    assert b.chests.chose == {}


# ---------------------------------------------------------------- what a chest we open gives
@pytest.mark.parametrize(("loot", "line"), [
    (ARNEBIA, "the chest gave: +9,190 arnebia"),
    (SHARDS, "the chest gave: +24 Level 1 Obsidian Shard"),           # some chests give only shards
    ({"Small Fish": 1}, "the chest gave: +1 Small Fish"),             # more of an item held already
    ({**SHARDS, **ARNEBIA}, "the chest gave: +9,190 arnebia, +24 Level 1 Obsidian Shard")])
def test_any_gain_makes_the_chest_ours(loot: dict[str, int], line: str) -> None:
    b = Looter(loot=loot)
    b.tally = stats.Tally("Hero", "test", clock=Clock())
    assert go(b)
    ours(b, line)
    assert b.tally.results()[0]["chests"] == 1


def test_a_chest_that_leaves_with_nothing_gained_is_not_counted() -> None:
    b = Looter(loot={})
    b.tally = stats.Tally("Hero", "test", clock=Clock())
    assert go(b)
    not_ours(b)
    assert b.tally.parts[stats.FARMING].chests == 0


def finds_a_sword(b: Looter) -> None:
    b.pieces.append({"name": "Iron Sword", "uid": 7, "equipped": 0})


def test_a_chest_that_gives_only_a_piece_of_equipment_is_ours() -> None:
    """The game lists equipment apart from the bag's other items."""
    b = Looter(loot={})
    b.on_choice = [finds_a_sword]
    assert go(b)
    ours(b, "the chest gave: +1 Iron Sword")


def test_equipment_beside_arnebia_is_in_the_loot_line() -> None:
    b = Looter()
    b.on_choice = [finds_a_sword]
    assert go(b)
    ours(b, "the chest gave: +9,190 arnebia, +1 Iron Sword")


def test_a_piece_put_on_or_broken_meanwhile_is_no_gain() -> None:
    b = Looter(loot={})
    finds_a_sword(b)

    def put_on(bot: Looter) -> None:
        bot.pieces[-1]["equipped"] = 1
    b.on_choice = [put_on]
    assert go(b)
    not_ours(b)


def test_equipment_that_cannot_be_read_counts_as_an_unreadable_bag() -> None:
    b = Looter(loot={})
    b.pieces_unread = True
    assert go(b)
    assert b.chests.opened == 1 and b.logged(NOTHING) == 0 and b.logged("the chest gave") == 0


def test_something_lost_and_nothing_gained_is_not_a_gain() -> None:
    b = Looter(loot={"Small Fish": -1})                 # (a fish eaten meanwhile)
    assert go(b)
    not_ours(b)


def test_loot_that_takes_a_moment_to_reach_the_bag_is_waited_for() -> None:
    class Late(Looter):
        due = float("inf")

        def gain(self, loot: dict[str, int] | None = None) -> None:
            self.due = self.clock.time() + chests.LOOT_WAIT - 0.5

        def bag_rows(self) -> list[dict[str, Any]]:
            if self.clock.time() >= self.due:
                self.due = float("inf")
                Looter.gain(self)
            return super().bag_rows()

    b = Late(loot=SHARDS)
    assert go(b)
    ours(b, "the chest gave: +24 Level 1 Obsidian Shard")


def test_what_came_in_before_our_first_choice_is_not_its_loot() -> None:
    """A drop still on its way as we walked to the chest is not counted to it."""
    b = Looter(loot={})
    def drop(bot: Looter) -> None:
        bot.gain({"arnebia": 35})
    b.on_talk = [drop]
    assert go(b)
    not_ours(b)


# ---------------------------------------------------------------- never chosen
@pytest.mark.parametrize("when", ["on_talk", "on_menu"])
def test_one_gone_before_we_ever_chose_is_someone_elses_whatever_the_bag_got(when: str) -> None:
    b = Looter()

    def taken(bot: Looter) -> None:
        bot.take()
        bot.gain({"arnebia": 35})
    setattr(b, when, [taken])
    assert go(b)
    assert b.chests.opened == 0 and b.logged(ELSE) == 1 and b.logged(NOTHING) == 0 and b.ways == []


# ---------------------------------------------------------------- between two tries, after the wait
@pytest.mark.parametrize("when", ["on_talk", "on_menu"])
@pytest.mark.parametrize("loot", [ARNEBIA, SHARDS, {}])
def test_a_chest_gone_between_two_tries_is_ours_when_its_loot_came(when: str, loot: dict[str, int]) -> None:
    b = Looter(stays=99, loot=loot)

    def nothing(bot: Looter) -> None:
        pass

    def late(bot: Looter) -> None:
        bot.take()
        bot.gain()
    setattr(b, when, [nothing, late])                    # as we talk, or ask, the second time
    assert go(b)
    assert len(b.ways) == 1
    if loot:
        assert b.chests.opened == 1 and b.logged("the chest gave:") == 1 and b.logged(ELSE) == 0
    else:
        not_ours(b)


class Slow(Looter):
    """Our first choice acts late: the chest leaves just after the wait for it is over."""

    gone_at: float | None = None

    def choose(self, pattern: str, row: str | None = None, keys: bool = False,
               still: Any = None) -> dict[str, Any] | None:
        got = super().choose(pattern, row, keys, still)
        if got is not None and self.gone_at is None:
            self.gone_at = self.clock.time() + chests.GONE_WAIT + 0.1
        return got

    def sleep(self, seconds: float) -> None:
        super().sleep(seconds)
        if self.gone_at is not None and self.clock.time() >= self.gone_at and chests.in_sight({"entities": self.entities}):
            self.take()
            self.gain()


@pytest.mark.parametrize("loot", [ARNEBIA, SHARDS])
def test_a_slow_game_whose_chest_leaves_after_the_wait_counts_it(loot: dict[str, int]) -> None:
    b = Slow(stays=99, loot=loot)
    assert go(b)
    assert b.chests.opened == 1 and b.logged("the chest gave:") == 1 and b.logged(ELSE) == 0


@pytest.mark.parametrize("loot", [SHARDS, {}])
def test_one_that_leaves_just_after_the_last_wait_is_judged_by_the_bag(loot: dict[str, int]) -> None:
    b = Looter(stays=99, loot=loot)
    close = b.close_dialogs

    def closed() -> None:
        close()
        if len(b.ways) == chests.TRIES and chests.in_sight({"entities": b.entities}):
            b.take()
            b.gain()
    b.close_dialogs = closed  # type: ignore[method-assign]
    assert go(b)
    assert b.chests.opened == int(bool(loot)) and b.logged(NOTHING) == int(not loot) and b.logged(ELSE) == 0


# ---------------------------------------------------------------- later, after we left it
def left(b: Looter) -> None:
    """Three choices that left the chest there: it is paused and the farm goes on."""
    assert go(b)
    assert len(b.ways) == chests.TRIES and -129 in b.chests.skip and -129 in b.chests.chose


def leaves(b: Looter, loot: dict[str, int]) -> None:
    """The chest goes, and its place is looked at until it is taken for gone."""
    b.take()
    b.gain(loot)
    b.snap()
    b.clock.advance(chests.EMPTY_FOR)
    b.snap()


@pytest.mark.parametrize("loot", [ARNEBIA, SHARDS, {}])
def test_one_that_leaves_while_paused_is_judged_by_the_bag(loot: dict[str, int]) -> None:
    b = Looter(stays=99)
    left(b)
    leaves(b, loot)
    assert b.chests.chose[-129].gone
    assert go(b)
    if loot:
        assert b.chests.opened == 1 and b.logged("the chest gave:") == 1 and b.logged(NOTHING) == 0
    else:
        not_ours(b)
    assert not go(b)                                            # judged once


def test_a_patrol_walk_stops_once_for_one_to_judge() -> None:
    b = Looter(stays=99)
    left(b)
    assert not chests.stops_walk(as_bot(b), b.snap())           # there, and paused
    leaves(b, ARNEBIA)
    b.hitting = {-1}
    assert not chests.stops_walk(as_bot(b), b.snap())           # the attack stops the walk itself
    b.hitting = set()
    assert chests.stops_walk(as_bot(b), b.snap())
    assert go(b) and b.chests.opened == 1
    assert not chests.stops_walk(as_bot(b), b.snap())


def test_the_announcement_of_its_opening_leaves_it_to_be_judged() -> None:
    b = Looter(stays=99)
    left(b)
    b.take()
    b.gain()
    b.chests.forget(5281)                                       # the game says it was opened
    assert go(b)
    assert b.chests.opened == 1


def test_one_announced_but_still_there_is_not_judged() -> None:
    b = Looter(stays=99)
    left(b)
    b.chests.forget(5281)                                       # another chest of the map
    assert not go(b) and b.chests.opened == 0 and b.logged(NOTHING) == 0
    leaves(b, ARNEBIA)                                          # then ours goes after all
    assert go(b) and b.chests.opened == 1


@pytest.mark.parametrize("what", ["kill", "harvest", "another chest", "another map", "long after"])
def test_once_something_else_may_have_filled_the_bag_it_is_not_counted(what: str) -> None:
    b = Looter(stays=99)
    left(b)
    if what == "kill":
        b.kills += 1
    elif what == "harvest":
        b.harvests += 1
    elif what == "another chest":
        b.chests.opened += 1
    leaves(b, ARNEBIA)
    if what == "another map":
        here = b.snap
        b.snap = lambda: {**here(), "map": {"id": 5000}}
    elif what == "long after":
        b.clock.advance(chests.JUDGED_FOR)
    go(b)
    silent(b, opened=int(what == "another chest"))


@pytest.mark.parametrize("kill", [False, True])
def test_one_gone_back_for_is_judged_unless_a_kill_filled_the_bag(kill: bool) -> None:
    b = Looter(stays=99)
    left(b)
    b.take()                                                    # not seen leaving
    b.gain()
    b.kills += int(kill)
    b.chests.skip = {}
    assert go(b)                                                # back to its place: empty
    assert b.chests.opened == int(not kill) and b.logged(ELSE) == int(kill) and b.logged(NOTHING) == 0


def test_it_is_not_judged_in_the_middle_of_an_attack() -> None:
    b = Looter(stays=99)
    left(b)
    leaves(b, ARNEBIA)
    b.hitting = {-1}
    assert not go(b) and -129 in b.chests.chose
    b.hitting = set()
    assert go(b) and b.chests.opened == 1


def test_a_fight_between_tries_then_the_chest_gone_is_not_credited_with_the_kill() -> None:
    b = Looter(stays=99)

    def hit(bot: Looter) -> None:
        bot.hitting = {-1}
    b.on_choice = [hit]
    assert go(b) and len(b.ways) == 1
    b.hitting = set()
    b.kills += 1
    b.gain({"arnebia": 35})
    b.on_talk = [Looter.take]
    assert go(b)
    assert b.chests.opened == 0 and b.logged(ELSE) == 1


def test_after_a_fight_the_next_round_measures_the_bag_afresh() -> None:
    b = Looter(stays=99, loot={})

    def hit(bot: Looter) -> None:
        bot.hitting = {-1}
    b.on_choice = [hit]
    assert go(b)
    b.hitting = set()
    b.kills += 1
    b.gain({"arnebia": 35})                                     # the kill's drop, before the next round
    b.stays = 0
    assert go(b)
    not_ours(b)


# ---------------------------------------------------------------- a bag that cannot be read
def test_an_unreadable_bag_never_loses_a_chest_gone_after_our_choice() -> None:
    b = Looter()
    b.unreadable = True
    assert go(b)
    assert b.chests.opened == 1 and b.spoken("opened a chest") == 1 and b.logged("the chest gave") == 0


def test_a_bag_unreadable_once_chosen_counts_it_too() -> None:
    b = Looter()
    def lost(bot: Looter) -> None:
        bot.unreadable = True
    b.on_choice = [lost]
    assert go(b)
    assert b.chests.opened == 1 and b.logged(NOTHING) == 0


def test_an_unreadable_bag_and_a_chest_gone_between_tries_stays_someone_elses() -> None:
    b = Looter(stays=99)
    b.unreadable = True

    def nothing(bot: Looter) -> None:
        pass
    b.on_talk = [nothing, Looter.take]
    assert go(b)
    assert b.chests.opened == 0 and b.logged(ELSE) == 1


def test_an_unreadable_bag_says_nothing_of_one_gone_later() -> None:
    b = Looter(stays=99)
    b.unreadable = True
    left(b)
    leaves(b, ARNEBIA)
    go(b)
    silent(b)


# ---------------------------------------------------------------- several chests, a chest hunt
def test_each_chest_is_judged_by_its_own_loot() -> None:
    near, far = chest(-5, 110, 100), chest(-6, 130, 100)
    b = Looter([near, far], stays=3)
    assert go(b)                                                # the near one stays
    assert go(b)                                                # the far one opens, with loot
    assert b.chests.opened == 1 and list(b.chests.chose) == [-5]
    b.entities = []
    b.snap()
    b.clock.advance(chests.EMPTY_FOR)
    b.snap()
    go(b)                                                       # the near one gone: not the far one's loot
    silent(b, opened=1)


def test_two_chests_of_which_one_gives_nothing() -> None:
    near, far = chest(-5, 110, 100), chest(-6, 130, 100)
    b = Looter([near, far], stays=0, loot={})
    assert go(b)
    b.loot = dict(ARNEBIA)
    assert go(b)
    assert b.chests.opened == 1 and b.logged(NOTHING) == 1 and b.spoken("opened a chest (1 this run)") == 1


class HuntLooter(Hunter):
    """A chest hunt with a bag, which the chest our choice takes away fills with `loot`."""

    def __init__(self, loot: dict[str, int]) -> None:
        super().__init__([])
        self.loot = loot
        self.rows: list[dict[str, Any]] = [{"name": "arnebia", "count": 1000}]
        self.chat = Link()
        self.a = JsonOnly(lambda line: [] if line == "mem equipment" else self.chat.json(line))  # type: ignore[assignment]

    def bag_rows(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.rows]

    def choose(self, pattern: str, row: str | None = None, keys: bool = False,
               still: Any = None) -> dict[str, Any] | None:
        got = super().choose(pattern, row, keys, still)
        self.rows += [{"name": name, "count": count} for name, count in self.loot.items() if name != "arnebia"]
        self.rows[0]["count"] += self.loot.get("arnebia", 0)
        return got

    def logged(self, part: str) -> int:
        return sum(1 for line, _speak in self.lines if part in line)


@pytest.mark.parametrize("loot", [ARNEBIA, {}])
def test_the_chest_hunt_ends_either_way(loot: dict[str, int]) -> None:
    b = HuntLooter(loot)

    def hunt() -> bool:
        return chesthunt.hunt(as_bot(b), b.snap(), 5281, None)
    hunt()
    b.chat.say(APPEARS)
    b.clock.advance(chesthunt.LISTEN_EVERY)
    assert hunt()                                               # sweeping
    b.entities = [chest(x=b.at[0] + 10, y=b.at[1])]
    assert chests.open_nearby(as_bot(b), b.snap())
    assert b.chests.opened == int(bool(loot)) and b.logged(NOTHING) == int(not loot)
    b.chat.say(OPENED)
    b.clock.advance(chesthunt.LISTEN_EVERY)
    assert not hunt()
    assert b.logged("opened by someone else - back to farming") == int(not loot)
