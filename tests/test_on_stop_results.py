"""A script's on_stop is the run's own "After farming" (Run, Autopilot's script of the day writes those
steps there): what it sells or stores of the shards the farm picked up counts in the farm's record too,
never more than was picked up (stats.Tally.after_list_begins, engine/script.py). The script Runner with
a real tally, and the farm, the shop and the storehouse stood in."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import pytest

from conftest import as_bot, as_parts, Clock, stand_in
from test_script import FakeBot
from test_stats import sheet
from unclefarmer import stats
from unclefarmer.engine import autopilot, restarts, script as S, town, triggers
from unclefarmer.engine.botparts.base import GameLost, Stopped

PRICE = 10          # arnebia a shard or a fur fetches here
SHARD = "Green Shard"
FARM = "farm map=5121 minutes=1\n"


class Played(FakeBot):
    """A bot with a bag and a real tally; farm lines, sales and deposits change the bag."""

    def __init__(self, clock: Clock, chain: str | None = None, shards: int = 0) -> None:
        books = stats.Tally("Hero", "the day", clock=clock)
        super().__init__(tally=books)
        self.books = books                   # (the bot's tally, with its type)
        self.mev["sheet"] = sheet()
        self.bag: dict[str, int] = {"Arnebia": 0, SHARD: shards, "Wolf Fur": 0}
        self.farmed = False
        self.deaths = 0
        self.daily_done = False
        self.finds: list[int] = []           # shards each farm line picks up, in turn
        self.fails: dict[int, BaseException] = {}     # the sale or deposit (0: the first) that raises
        self.stop_after: int | None = None            # ... and after which the player presses Stop
        self.trades = 0
        books.chain = chain
        books.update(as_parts(self), force=True)

    def bag_rows(self) -> list[dict[str, Any]]:
        return [{"name": name, "count": n} for name, n in self.bag.items()]

    def check(self) -> None:
        if self.stop_event.is_set():
            raise Stopped("stopped by you", final=True)

    def pick_up(self) -> None:
        """A farm line: the shards it finds, some furs and kills with them."""
        found = self.finds.pop(0) if self.finds else 0
        self.bag[SHARD] += found
        if found:
            self.bag["Wolf Fur"] += 5
            self.kills += 3
        self.farmed = True
        self.books.update(as_parts(self), force=True)

    def trade(self, how: str, item: str, n: int | None) -> int:
        """Sell or deposit n (default all) of item, told to the tally as town.py tells it."""
        if self.trades in self.fails:
            raise self.fails[self.trades]
        name = next(k for k in self.bag if k.lower() == item.lower())
        n = self.bag[name] if n is None else min(n, self.bag[name])
        self.bag[name] -= n
        if how == "sold":
            self.bag["Arnebia"] += n * PRICE
        stats.moved(as_parts(self), how, item, n)
        if self.trades == self.stop_after:
            self.stop_event.set()
        self.trades += 1
        return n

    def farm_record(self) -> dict[str, Any]:
        self.books.finish(as_parts(self))
        return self.books.results()[0]


@pytest.fixture(autouse=True)
def game(monkeypatch: pytest.MonkeyPatch) -> None:
    def farm(_self: S.Runner, _node: Any, b: Any, _o: dict[str, Any]) -> None:
        b.pick_up()

    def sell(b: Any, item: str, n: int | None = None) -> int:
        return b.trade("sold", item, n)

    def deposit(b: Any, item: str, n: int | None = None, house: Any = None) -> int:
        return b.trade("stored", item, n)

    def sell_shards(b: Any) -> int:
        return b.trade("sold", SHARD, None) if b.bag[SHARD] else 0

    monkeypatch.setattr(S.Runner, "_do_farm", farm)
    monkeypatch.setattr(town, "sell", stand_in(town.sell, sell))
    monkeypatch.setattr(town, "deposit", stand_in(town.deposit, deposit))
    monkeypatch.setattr(town, "sell_shards_now", stand_in(town.sell_shards_now, sell_shards))
    monkeypatch.setattr(restarts, "hold", stand_in(restarts.hold, lambda b, job: None))


def play(bot: Played, text: str, main: bool = True, row: dict[str, Any] | None = None,
         places: list[Any] | None = None) -> BaseException | None:
    runner = S.Runner(as_bot(bot), text)
    runner.main_run = main
    if places is not None:
        runner.on_place = lambda: places.append(copy.deepcopy(runner.position()))
    if row is not None:
        runner.resume_from(row)
    try:
        runner.run()
    except BaseException as e:      # noqa: BLE001 - the test looks at what ended it
        return e
    return None


def day(before: list[str], after: list[str], steps: dict[str, str], farm: str = FARM) -> str:
    """The script Run, Autopilot writes for these lists."""
    p = {"trigger_sequences": {"before": {"steps": [triggers.step(a) for a in before]},
                               "after": {"steps": [triggers.step(a) for a in after]}}}
    read: Callable[[str], str] = lambda action: steps.get(action, action + "\n")
    return autopilot.day_script(p, farm, read, "the day")


def test_the_day_script_counts_what_its_after_steps_sell_and_store(clock: Clock) -> None:
    bot = Played(clock, shards=40)                     # 40 from before the day
    bot.finds = [100]
    text = day(["sell_shards"], ["script:tidy", "sell_shards"],
               {"script:tidy": "sell green shard 30\ndeposit Green Shard 20\n"})   # (the script's spelling)
    assert "triggers off" in text and "on_stop" in text
    assert play(bot, text) is None
    r = bot.farm_record()
    assert r["picked"] == {SHARD: 100, "Wolf Fur": 5}
    assert r["moved"] == {"sold": {SHARD: 80}, "stored": {SHARD: 20}}
    assert stats.earnings(r)[0] == 1200 == bot.bag["Arnebia"]        # the arnebia: each once


def test_more_sold_at_the_end_than_was_picked_up_counts_only_what_was(clock: Clock) -> None:
    bot = Played(clock, shards=50)
    bot.finds = [100]
    assert play(bot, FARM + "on_stop\n  sell Green Shard\n  sell Wolf Fur\nend\n") is None
    r = bot.farm_record()
    assert r["picked"] == {SHARD: 100, "Wolf Fur": 5} and r["shards"] == {SHARD: -50}
    assert r["moved"] == {"sold": {SHARD: 100, "Wolf Fur": 5}}
    assert "+100 Green Shard (100 sold)" in stats.report(r, "the day")


@pytest.mark.parametrize("last, sold", [("sell Green Shard 30", 80), ("sell Green Shard", 100)])
def test_a_script_that_sells_before_it_farms(clock: Clock, last: str, sold: int) -> None:
    bot = Played(clock, shards=50)
    bot.finds = [100]
    assert play(bot, "sell Green Shard\n" + FARM + "on_stop\n  " + last + "\nend\n") is None
    r = bot.farm_record()
    assert r["picked"] == {SHARD: 100, "Wolf Fur": 5}
    assert r["moved"]["sold"] == {SHARD: sold}                 # never more than the farm picked up


def test_a_before_step_sale_is_not_the_farms(clock: Clock) -> None:
    bot = Played(clock, shards=50)
    bot.finds = [100]
    assert play(bot, day(["sell_shards"], ["sell_shards"], {})) is None
    assert bot.farm_record()["moved"] == {"sold": {SHARD: 100}}


def test_several_farms_in_the_day(clock: Clock) -> None:
    bot = Played(clock, shards=50)
    bot.finds = [100, 100]
    text = FARM + "sell Green Shard 100\n" + FARM + "on_stop\n  sell Green Shard\nend\n"
    assert play(bot, text) is None
    r = bot.farm_record()
    assert r["picked"][SHARD] == 200 and r["moved"]["sold"] == {SHARD: 200}


def test_a_job_on_the_way_between_two_farms_is_not_counted(clock: Clock) -> None:
    bot = Played(clock)
    bot.finds = [100, 40]
    text = FARM + "sell_shards\n" + FARM + "on_stop\n  sell_shards\nend\n"
    assert play(bot, text) is None
    r = bot.farm_record()
    assert r["picked"][SHARD] == 140 and r["moved"]["sold"] == {SHARD: 40}     # the end's sale only


@pytest.mark.parametrize("finds", [[], [0]])
def test_nothing_to_sell(clock: Clock, finds: list[int]) -> None:
    bot = Played(clock)
    bot.finds = list(finds)
    assert play(bot, FARM + "on_stop\n  sell_shards\n  sell Green Shard\n  deposit Green Shard\nend\n") is None
    assert bot.farm_record()["moved"] == {}


def test_a_stop_in_the_middle_of_on_stop_counts_what_was_sold_by_then(clock: Clock) -> None:
    bot = Played(clock)
    bot.finds = [100]
    bot.stop_after = 0
    ended = play(bot, FARM + "on_stop\n  sell Green Shard 30\n  sell Green Shard 70\nend\n")
    assert isinstance(ended, Stopped) and bot.bag[SHARD] == 70
    assert bot.farm_record()["moved"] == {"sold": {SHARD: 30}}


def test_a_stop_during_the_farm_runs_no_on_stop_and_counts_nothing(clock: Clock) -> None:
    bot = Played(clock)
    bot.finds = [100]
    bot.stop_event.set()
    assert isinstance(play(bot, FARM + "on_stop\n  sell Green Shard\nend\n"), Stopped)
    assert bot.books.after_base is None


def test_a_stop_rule_ends_the_farm_and_on_stop_still_counts(clock: Clock,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    def farm_then_stop(_self: S.Runner, _node: Any, b: Any, _o: dict[str, Any]) -> None:
        b.pick_up()
        raise Stopped("drop time used up")
    monkeypatch.setattr(S.Runner, "_do_farm", farm_then_stop)
    bot = Played(clock, shards=10)
    bot.finds = [100]
    assert isinstance(play(bot, FARM + "on_stop\n  sell Green Shard\nend\n"), Stopped)
    assert bot.farm_record()["moved"] == {"sold": {SHARD: 100}}


def test_a_run_that_never_farmed_keeps_its_sales_as_they_were(clock: Clock) -> None:
    bot = Played(clock, shards=40)
    assert play(bot, "say hello\non_stop\n  sell Green Shard\nend\n") is None
    assert bot.books.after_base is None
    assert bot.farm_record()["moved"] == {"sold": {SHARD: 40}}


def test_a_step_script_of_a_list_does_not_start_the_count(clock: Clock) -> None:
    bot = Played(clock, shards=40)
    bot.farmed = True                                   # (a Before farming step on a run carried on)
    assert play(bot, "say step\non_stop\n  sell Green Shard\nend\n", main=False) is None
    assert bot.books.after_base is None


def test_carried_on_inside_on_stop_counts_against_the_earlier_part(clock: Clock) -> None:
    text = FARM + "on_stop\n  sell Green Shard 30\n  sell Green Shard 80\nend\n"
    first = Played(clock, shards=10)
    first.books.chain = chain = stats.start_stamp(first.books.started)
    first.finds = [100]
    first.fails = {1: GameLost("gone")}                 # the game is lost at the second sale
    places: list[Any] = []
    assert isinstance(play(first, text, places=places), GameLost)
    assert first.farm_record()["moved"] == {"sold": {SHARD: 30}}
    first.books.save()
    clock.advance(120)
    second = Played(clock, chain=chain, shards=80)
    second.farmed = True                                # (Run takes it from the row)
    assert play(second, text, row=places[-1]) is None
    r = second.farm_record()
    assert second.bag[SHARD] == 0 and r["moved"] == {"sold": {SHARD: 70}}      # 10 were not the farm's
    second.books.save()
    whole, parts = stats.whole_run(stats.runs("Hero")[-1])
    assert parts == 2 and whole["picked"][SHARD] == 100 and whole["moved"]["sold"] == {SHARD: 100}
