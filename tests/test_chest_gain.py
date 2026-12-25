"""A chest is ours when the bag gained something from it: arnebia or any item since just before our
first "Open the chest". One that leaves with nothing gained was someone else's, or we are too high
in level for the area, whatever else went on meanwhile. When the bag can't tell (unread, or a gain
that something else may have caused), a chest gone right after our choice still counts, and any
other isn't counted. The chest hunt takes neither a counted nor an empty-handed one for a chest the
others opened."""

from __future__ import annotations

from typing import Any

import pytest

from conftest import as_bot, Clock, JsonOnly
from test_chest_hunt import APPEARS, OPENED, Hunter, Link
from test_chest_retries import Racer
from test_chests import Bot, chest, go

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
    assert not go(b)                                            # its place is in view: what we see there first
    b.clock.advance(chests.EMPTY_FOR)
    assert go(b)
    assert b.chests.opened == 1


def test_one_announced_but_still_there_is_not_judged() -> None:
    b = Looter(stays=99)
    left(b)
    b.chests.forget(5281)                                       # another chest of the map
    assert not go(b) and b.chests.opened == 0 and b.logged(NOTHING) == 0
    leaves(b, ARNEBIA)                                          # then ours goes after all
    assert go(b) and b.chests.opened == 1


def far_off(b: Looter) -> dict[str, Any]:
    """A look from too far to see the chest or its place."""
    snap: dict[str, Any] = {"self": {"x": 400.0, "y": 400.0}, "map": {"id": 5281}, "entities": []}
    b.chests.note(snap, b.clock.time())
    return snap


def test_one_seen_again_after_an_announcement_is_not_judged_once_out_of_view() -> None:
    b = Looter(stays=99)
    left(b)
    b.chests.forget(5281)                                       # another chest of the map was opened
    b.snap()                                                    # ours is still there
    assert not b.chests.chose[-129].gone and not b.chests.chose[-129].heard
    snap = far_off(b)
    assert not chests.stops_walk(as_bot(b), snap) and not chests.open_nearby(as_bot(b), snap)
    assert b.chests.opened == 0 and b.chests.gave_nothing == 0 and b.logged(NOTHING) == 0
    assert -129 in b.chests.seen and -129 in b.chests.chose


# ---------------------------------------------------------------- an opening announced: which chest isn't said
def walks_away(b: Looter) -> None:
    """The farm goes on far from the chest: neither it nor its place is in view (it stays in b.entities)."""
    def snap() -> dict[str, Any]:
        s: dict[str, Any] = {"self": {"x": 400.0, "y": 400.0}, "map": {"id": 5281}, "entities": []}
        b.chests.note(s, b.clock.time())
        return s
    b.snap = snap


def walks_back(b: Looter) -> None:
    del b.snap  # pyright: ignore[reportAttributeAccessIssue]


def kept(b: Looter) -> None:
    """Nothing said, nothing counted: the chest is still one to go back to, its choice still to be judged."""
    assert b.chests.opened == 0 and b.chests.gave_nothing == 0
    assert b.logged(NOTHING) == 0 and b.logged(ELSE) == 0 and b.logged("opened a chest") == 0
    assert -129 in b.chests.seen and -129 in b.chests.chose


def test_an_opening_announced_while_ours_is_out_of_view_does_not_write_it_off() -> None:
    b = Looter(stays=99)
    left(b)
    walks_away(b)
    b.chests.forget(5281)                                       # another chest of the map: ours stands
    assert chests.stops_walk(as_bot(b), b.snap())               # the bag is looked at
    assert go(b)
    kept(b)
    before = b.clock.time()
    assert not chests.stops_walk(as_bot(b), b.snap()) and not go(b)
    assert b.clock.time() == before                             # asked once for that line, not at every look
    b.clock.advance(chests.PAUSE + 0.1)
    walks_back(b)
    b.stays = 0
    assert go(b)                                                # still there: opened now
    assert b.chests.opened == 1 and b.logged("the chest gave:") == 1


@pytest.mark.parametrize("loot", [ARNEBIA, SHARDS])
def test_an_opening_announced_out_of_view_with_its_loot_in_the_bag_is_ours(loot: dict[str, int]) -> None:
    b = Looter(stays=99)
    left(b)
    walks_away(b)
    b.take()                                                    # a slow game: our choice acts at last
    b.gain(loot)
    b.chests.forget(5281)
    assert go(b)
    assert b.chests.opened == 1 and b.logged("the chest gave:") == 1 and b.logged(NOTHING) == 0
    assert b.chests.chose == {} and b.chests.seen == {} and not go(b)


@pytest.mark.parametrize("what", ["kill", "unreadable"])
def test_an_opening_announced_out_of_view_that_the_bag_cannot_answer_for_is_kept(what: str) -> None:
    b = Looter(stays=99)
    left(b)
    walks_away(b)
    if what == "kill":
        b.kills += 1
        b.gain({"arnebia": 35})
    else:
        b.unreadable = True
    b.chests.forget(5281)
    assert go(b)
    kept(b)


def test_an_opening_announced_with_its_place_in_view_is_settled_by_what_we_see() -> None:
    b = Looter(stays=99)
    left(b)
    b.take()
    b.chests.forget(5281)
    before = b.clock.time()
    assert not go(b) and b.clock.time() == before               # the bag isn't waited on yet
    b.clock.advance(chests.EMPTY_FOR)
    assert go(b)
    not_ours(b)


def test_an_announced_chest_we_never_chose_on_is_still_forgotten() -> None:
    b = Looter(stays=99)
    b.answers = False
    assert go(b)
    b.chests.forget(5281)
    assert b.chests.seen == {} and b.chests.skip == {} and b.chests.chose == {}


# ---------------------------------------------------------------- an id is a chest of one map
class Mapped(Looter):
    mid = 5281

    def snap(self) -> dict[str, Any]:
        s = Bot.snap(self)
        s["map"] = {"id": self.mid}
        self.chests.note(s, self.clock.time())
        return s


def test_the_same_id_on_another_map_is_tried_and_spoken_of_afresh() -> None:
    b = Mapped(stays=99)
    b.answers = False
    assert go(b)                                                # left a moment, and said
    assert -129 in b.chests.skip
    b.mid = 5300
    assert go(b)                                                # no pause carried over
    assert len(b.talks) == 2 and b.spoken("didn't answer") == 2


def test_the_tries_on_one_map_do_not_count_for_the_same_id_on_another() -> None:
    b = Mapped(stays=99, p={"menu_keys_retry": True})

    def hit(bot: Looter) -> None:
        bot.hitting = {-1}
    b.on_choice = [hit]
    assert go(b)                                                # one try, then attacked
    b.hitting = set()
    b.mid = 5300
    assert go(b)
    assert b.ways == [False] + [False, True, True]              # its own three, the first without the keys


def test_a_look_in_the_middle_of_a_map_change_drops_nothing() -> None:
    b = Mapped(stays=99)
    left(b)
    b.mid = 0                                                   # the game reports no map for a moment
    b.snap()
    assert -129 in b.chests.chose and -129 in b.chests.skip and b.chests.seen[-129][0] == 5281


def test_a_choice_does_not_follow_the_id_to_another_map() -> None:
    b = Mapped(stays=99)
    left(b)
    b.mid = 5300
    b.snap()
    assert b.chests.chose == {} and b.chests.skip == {} and b.chests.failed == {}
    b.mid = 5281
    b.take()
    assert not go(b)                                            # nothing of ours left to judge
    assert b.logged(NOTHING) == 0 and b.logged(ELSE) == 0 and b.chests.opened == 0


@pytest.mark.parametrize("what", ["kill", "harvest", "long after"])
@pytest.mark.parametrize("loot", [ARNEBIA, {}])
def test_gone_at_once_an_unchanged_bag_settles_it_whatever_else_happened(what: str, loot: dict[str, int]) -> None:
    b = Looter(loot=loot)
    close = b.close_dialogs

    def meanwhile() -> None:                                    # between the chest going and its judging
        close()
        if what == "kill":
            b.kills += 1
        elif what == "harvest":
            b.harvests += 1
        else:
            b.clock.advance(chests.JUDGED_FOR + 1)              # (a pause during the wait)
    b.close_dialogs = meanwhile  # type: ignore[method-assign]
    assert go(b)
    if loot:                  # counted as ever; what came in may not be the chest's, so it isn't listed
        assert b.chests.opened == 1 and b.logged("the chest gave") == 0 and b.logged(NOTHING) == 0
    else:
        not_ours(b)


@pytest.mark.parametrize("seen_leaving", [True, False])
def test_gone_later_an_unchanged_bag_settles_it_even_after_a_kill(seen_leaving: bool) -> None:
    b = Looter(stays=99)
    left(b)
    b.kills += 1
    if seen_leaving:
        leaves(b, {})
    else:
        b.take()                                                # found gone as we get back to it
        b.chests.skip = {}
    assert go(b)
    not_ours(b)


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

    def __init__(self, loot: dict[str, int], opens: bool = True) -> None:
        super().__init__([])
        self.opens = opens
        self.loot = loot
        self.rows: list[dict[str, Any]] = [{"name": "arnebia", "count": 1000}]
        self.chat = Link()
        self.a = JsonOnly(lambda line: [] if line == "mem equipment" else self.chat.json(line))  # type: ignore[assignment]

    def bag_rows(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.rows]

    def snap(self) -> dict[str, Any]:
        s = super().snap()
        self.chests.note(s, self.clock.time())
        return s

    def fill(self) -> None:
        self.rows += [{"name": name, "count": count} for name, count in self.loot.items() if name != "arnebia"]
        self.rows[0]["count"] += self.loot.get("arnebia", 0)

    def choose(self, pattern: str, row: str | None = None, keys: bool = False,
               still: Any = None) -> dict[str, Any] | None:
        got = super().choose(pattern, row, keys, still)
        if got is not None and not chests.in_sight({"entities": self.entities}):
            self.fill()
        return got

    def logged(self, part: str) -> int:
        return sum(1 for line, _speak in self.lines if part in line)


def sweep(b: HuntLooter) -> bool:
    return chesthunt.hunt(as_bot(b), b.snap(), 5281, None)


def hunting(b: HuntLooter) -> None:
    """Our map's chest announced, and the sweep for it under way."""
    b.chat.say(APPEARS)
    b.clock.advance(chesthunt.LISTEN_EVERY)
    assert sweep(b)


def comes_into_sight(b: HuntLooter) -> None:
    b.entities = [chest(x=b.at[0] + 10, y=b.at[1])]


def announced_opened(b: HuntLooter) -> None:
    b.chat.say(OPENED)
    b.clock.advance(chesthunt.LISTEN_EVERY)
    assert not sweep(b)


def lives(b: HuntLooter) -> list[float]:
    """How long each chest timed on the map stayed unopened."""
    return chesthunt._state(as_bot(b))["lives"].get(5281, [])  # pyright: ignore[reportPrivateUsage]


SOMEONE = "opened by someone else - back to farming"


@pytest.mark.parametrize("loot", [ARNEBIA, {}])
def test_a_chest_gone_after_our_choice_ends_the_hunt_and_is_not_timed(loot: dict[str, int]) -> None:
    b = HuntLooter(loot)
    sweep(b)
    hunting(b)
    comes_into_sight(b)
    assert chests.open_nearby(as_bot(b), b.snap())
    assert b.chests.opened == int(bool(loot)) and b.logged(NOTHING) == int(not loot)
    announced_opened(b)
    assert b.logged(SOMEONE) == 0 and lives(b) == []


@pytest.mark.parametrize("loot", [ARNEBIA, {}])
def test_the_hunt_ends_on_it_without_an_announcement(loot: dict[str, int]) -> None:
    b = HuntLooter(loot)
    sweep(b)
    hunting(b)
    comes_into_sight(b)
    assert chests.open_nearby(as_bot(b), b.snap())
    walks = len(b.walks)
    b.clock.advance(5)
    assert not sweep(b) and len(b.walks) == walks


def test_chests_that_gave_nothing_do_not_make_the_map_look_too_quick() -> None:
    b = HuntLooter({})
    sweep(b)
    for _i in range(chesthunt.QUICK_OF):
        hunting(b)
        comes_into_sight(b)
        assert chests.open_nearby(as_bot(b), b.snap())
        announced_opened(b)
    assert b.logged(NOTHING) == chesthunt.QUICK_OF and b.logged(SOMEONE) == 0
    assert b.logged("not looking for them here") == 0 and chesthunt.worth(as_bot(b), 5281)
    hunting(b)                                                  # the next one is looked for


@pytest.mark.parametrize("loot", [ARNEBIA, {}])
def test_an_announcement_heard_before_our_chest_is_judged_times_nothing(loot: dict[str, int]) -> None:
    b = HuntLooter(loot, opens=False)
    sweep(b)
    hunting(b)
    comes_into_sight(b)
    assert chests.open_nearby(as_bot(b), b.snap())              # it stays: left a moment
    assert -129 in b.chests.chose
    b.entities = []                                             # then it goes (a slow game, or another player)
    b.fill()
    announced_opened(b)
    assert b.logged(SOMEONE) == 0 and lives(b) == []
    b.clock.advance(chests.EMPTY_FOR)
    assert chests.open_nearby(as_bot(b), b.snap())              # its place empty: judged by the bag
    assert b.chests.opened == int(bool(loot)) and b.logged(NOTHING) == int(not loot)


# ---------------------------------------------------------------- opened before its line was read
def read(b: HuntLooter, line: str, said: float) -> None:
    """A line the game said at `said`, read at the next look at the chat."""
    b.chat.say(line, age=b.clock.time() + chesthunt.LISTEN_EVERY - said)


def opened_in_sight(b: HuntLooter) -> float:
    """A chest that turns up in sight is opened before the chat is read again. Returns when it turned up."""
    sweep(b)                                                    # the first read only marks where the chat is
    appeared = b.clock.time()
    comes_into_sight(b)
    b.clock.advance(3)
    assert chests.open_nearby(as_bot(b), b.snap())
    return appeared


@pytest.mark.parametrize("later", [False, True])                # the opening's line read with it, or afterwards
@pytest.mark.parametrize("loot", [ARNEBIA, {}])
def test_a_chest_opened_before_its_line_was_read_is_neither_timed_nor_looked_for(loot: dict[str, int],
                                                                                 later: bool) -> None:
    b = HuntLooter(loot)
    appeared = opened_in_sight(b)
    opened = b.clock.time()
    read(b, APPEARS, appeared)
    if not later:
        read(b, OPENED, opened)
    b.clock.advance(chesthunt.LISTEN_EVERY)
    assert not sweep(b) and b.walks == [] and b.logged("looking for it") == 0
    if later:
        announced_opened(b)
    assert b.logged(SOMEONE) == 0 and lives(b) == []


def test_one_we_opened_whose_opening_was_never_read_is_not_timed_at_the_next() -> None:
    b = HuntLooter(ARNEBIA)
    sweep(b)
    hunting(b)
    comes_into_sight(b)
    assert chests.open_nearby(as_bot(b), b.snap())
    b.clock.advance(1200)
    hunting(b)                                                  # the next one, looked for
    assert lives(b) == []


def test_a_chest_we_opened_before_an_announcement_hides_nothing_of_it() -> None:
    b = HuntLooter(ARNEBIA)
    opened_in_sight(b)
    b.clock.advance(60)
    hunting(b)                                                  # another one turns up: looked for
    b.clock.advance(20)
    announced_opened(b)
    assert b.logged(SOMEONE) == 1 and len(lives(b)) == 1
    assert not b.chests.ours_since(5000, 0.0)                   # nothing of ours on another map


def test_an_older_chest_judged_late_does_not_pass_for_the_one_announced() -> None:
    b = HuntLooter(ARNEBIA, opens=False)
    sweep(b)
    comes_into_sight(b)
    assert chests.open_nearby(as_bot(b), b.snap())              # chosen: it stays
    b.clock.advance(1)
    appeared = b.clock.time()                                   # another chest of the map turns up
    b.entities = []                                             # then the first one goes, with its loot
    b.fill()
    b.snap()
    b.clock.advance(chests.EMPTY_FOR)
    assert chests.open_nearby(as_bot(b), b.snap())
    assert b.chests.opened == 1
    read(b, APPEARS, appeared)
    b.clock.advance(chesthunt.LISTEN_EVERY)
    assert sweep(b)                                             # the new one is looked for


def test_a_choice_too_old_to_judge_leaves_the_chest_timed() -> None:
    b = HuntLooter({}, opens=False)
    sweep(b)
    hunting(b)
    comes_into_sight(b)
    assert chests.open_nearby(as_bot(b), b.snap())
    b.entities = []
    b.clock.advance(chests.JUDGED_FOR)
    announced_opened(b)
    assert b.logged(SOMEONE) == 1 and len(lives(b)) == 1
