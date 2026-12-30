"""The farm's results also count, among its shards sold and stored, what the After farming list's jobs
then sell or store of what the farm picked up (stats.Tally.after_list_begins)."""

from __future__ import annotations

from typing import Any

import pytest

from conftest import as_parts, Clock
from unclefarmer import stats

from test_stats import FakeBot, sheet


def rows(**counts: int) -> list[dict[str, Any]]:
    """Bag rows; the arnebia is always there (an empty bag is no reading)."""
    return [{"name": name.replace("_", " "), "count": n} for name, n in {"Arnebia": 0, **counts}.items()]


class Farm:
    """A tally with a fake game: the bag as the test says it, one job at a time."""

    def __init__(self, clock: Clock, chain: str | None = None, **bag: int) -> None:
        self.bot = FakeBot(rows=rows(**bag), me={"sheet": sheet()})
        self.tally = stats.Tally("Hero", "Wolves", clock=clock)
        self.tally.chain = chain
        self.tally.update(as_parts(self.bot), force=True)

    def bag(self, **counts: int) -> None:
        self.bot.rows = rows(**counts)
        self.tally.update(as_parts(self.bot), force=True)

    def job(self, key: str, how: str, item: str, n: int, **bag: int) -> None:
        """The job `key` moves n of item, leaving the bag as `bag` says."""
        with self.tally.activity(as_parts(self.bot), key):
            self.bot.rows = rows(**bag)
            self.tally.update(as_parts(self.bot), force=True)
            self.tally.moved(how, item, n)

    def record(self) -> dict[str, Any]:
        return self.tally.results()[0]


def test_what_the_after_list_sells_and_stores_counts_as_far_as_the_farm_picked_up(clock: Clock) -> None:
    f = Farm(clock, Arnebia=0, Green_Shard=50, Wolf_Fur=1)
    f.bag(Arnebia=0, Green_Shard=150, Wolf_Fur=6)              # the farm picks 100 shards and 5 furs
    f.bag(Arnebia=0, Green_Shard=140, Wolf_Fur=6)
    f.tally.moved("thrown", "Green Shard", 10)
    f.tally.after_list_begins()
    # it sells more than the farm picked up (the 50 that were in the bag before it too)
    f.job("sell_shards", "sold", "Green Shard", 120, Arnebia=1200, Green_Shard=20, Wolf_Fur=6)
    f.job("store_items", "stored", "Green Shard", 20, Arnebia=1200, Wolf_Fur=6)
    f.job("clean_bag", "sold", "Wolf Fur", 6, Arnebia=1260)    # not a shard: not the farm's line
    r = f.record()
    assert r["picked"] == {"Green Shard": 100, "Wolf Fur": 5}
    assert r["moved"] == {"thrown": {"Green Shard": 10}, "sold": {"Green Shard": 90}}
    text = stats.report(r, "Wolves")
    assert "+100 Green Shard (10 thrown away, 90 sold)" in text and "Shards sold: 90" in text
    assert "Shards put into the storehouse" not in text
    assert r["arnebia_in"] == 0 and r["sales"] == 1260         # the arnebia: once, as the selling jobs'
    assert r["arnebia"] == 0
    assert stats.earnings(r)[0] == 1260


def test_sold_and_stored_together_never_exceed_what_was_picked_up(clock: Clock) -> None:
    f = Farm(clock, Green_Shard=0)
    f.bag(Green_Shard=80)
    f.tally.after_list_begins()
    f.job("sell_shards", "sold", "green shard", 30, Green_Shard=50)    # (a rule's spelling)
    f.job("store_items", "stored", "Green Shard", 50)
    assert f.record()["moved"] == {"sold": {"Green Shard": 30}, "stored": {"Green Shard": 50}}
    f.job("gather", "stored", "Green Shard", 5)
    assert f.record()["moved"] == {"sold": {"Green Shard": 30}, "stored": {"Green Shard": 50}}


def test_nothing_changes_during_the_farm_and_the_before_list_is_left_out(clock: Clock) -> None:
    f = Farm(clock, Green_Shard=40)
    f.job("sell_shards", "sold", "Green Shard", 40)            # Before farming: yesterday's loot
    f.bag(Green_Shard=25)
    f.job("sell_shards", "sold", "Green Shard", 20, Green_Shard=5)     # a job on the way
    assert "sold" not in f.record()["moved"]                   # live, during the farm: as before
    f.tally.after_list_begins()
    assert "sold" not in f.record()["moved"]                   # nothing moved by the list yet
    f.job("sell_shards", "sold", "Green Shard", 5)
    assert f.record()["moved"] == {"sold": {"Green Shard": 5}}
    f.tally.after_list_begins()                                # once a run: the start stays where it was
    assert f.record()["moved"] == {"sold": {"Green Shard": 5}}


def test_a_stop_in_the_middle_of_the_list_counts_what_was_sold_by_then(clock: Clock) -> None:
    f = Farm(clock, Green_Shard=0)
    f.bot.kills = 12                      # (a record with no farming is set apart, as a job)
    f.bag(Green_Shard=80)
    f.tally.after_list_begins()
    with pytest.raises(KeyboardInterrupt):
        with f.tally.activity(as_parts(f.bot), "sell_shards"):
            f.bot.rows = rows(Green_Shard=68)
            f.tally.update(as_parts(f.bot), force=True)
            f.tally.moved("sold", "Green Shard", 12)
            raise KeyboardInterrupt
    f.tally.finish(as_parts(f.bot))
    f.tally.save()
    assert stats.runs("Hero")[-1]["moved"] == {"sold": {"Green Shard": 12}}
    day = stats.add_up(stats.runs("Hero"))
    assert day["moved"]["sold"] == {"Green Shard": 12}


def test_a_run_carried_on_inside_the_list_counts_against_its_earlier_part(clock: Clock) -> None:
    first = Farm(clock, Green_Shard=10)
    first.tally.chain = chain = stats.start_stamp(first.tally.started)
    first.bot.kills = 12
    first.bag(Green_Shard=110)                                  # picks 100
    first.tally.after_list_begins()
    first.job("sell_shards", "sold", "Green Shard", 30, Green_Shard=80)     # the game is lost here
    first.tally.finish(as_parts(first.bot))
    first.tally.save()
    clock.advance(120)
    second = Farm(clock, chain=chain, Green_Shard=80)          # only the rest of the list
    second.tally.after_list_begins()
    second.job("sell_shards", "sold", "Green Shard", 80)       # 70 of the farm's, 10 from before it
    r = second.record()
    assert r["moved"] == {"sold": {"Green Shard": 70}} and r["picked"] == {}
    second.tally.finish(as_parts(second.bot))
    second.tally.save()                                         # kept, though it farmed nothing
    whole, parts = stats.whole_run(stats.runs("Hero")[-1])
    assert parts == 2
    assert whole["picked"] == {"Green Shard": 100} and whole["moved"]["sold"] == {"Green Shard": 100}
    assert "Shards sold: 100" in stats.report(whole, "Wolves")


@pytest.mark.usefixtures("allow_ignored_failures")      # the failed reading is noted, and the list goes on
def test_earlier_parts_that_cannot_be_read_count_nothing_more(
        clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_a: object, **_k: object) -> list[Any]:
        raise ValueError("not a results file")
    monkeypatch.setattr(stats, "runs", broken)
    f = Farm(clock, chain="2026-01-01 10:00:00", Green_Shard=0)
    f.tally.after_list_begins()
    f.job("sell_shards", "sold", "Green Shard", 5)
    assert f.record()["moved"] == {}


def test_a_run_that_keeps_no_results_has_nothing_to_tell() -> None:
    class Bare:
        pass
    stats.after_list(as_parts(Bare()))
