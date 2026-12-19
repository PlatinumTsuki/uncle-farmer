# pyright: reportPrivateUsage=false
"""The danger zones in the results (stats.Tally): a visit is one entry, its time is the time inside
(no pause, job or trip), and it ends with one leave - for low fusion power or for anything else - except
at a player's Stop, which leaves the character inside. The engine's calls into it are tested with the
pretend game in test_zone_farm.py and test_polson.py."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import pytest

from conftest import Clock, as_parts
from test_stats import FakeBot
from unclefarmer import stats

SWAMP, TOWN = 5281, 1041


class Bot(FakeBot):
    """The test stats' bot on a map with a zone, with the tally a run gives it and the Stop key."""

    def __init__(self, tally: stats.Tally, mid: int = SWAMP) -> None:
        super().__init__(mid=mid)
        self.tally: stats.Tally | None = tally
        self.stop_event = threading.Event()

    def look(self) -> None:
        assert self.tally is not None
        self.tally.update(as_parts(self), force=True)


def farming(clock: Clock) -> tuple[stats.Tally, Bot]:
    """A farming run on the swamp, from now."""
    t = stats.Tally("Hero", "Wolves", clock=clock)
    b = Bot(t)
    b.look()
    t.on_map(SWAMP)
    return t, b


def zones(t: stats.Tally) -> tuple[int, float, int, int]:
    r = t.result()
    return r["zone_entries"], r["zone_minutes"], r["zone_leaves_power"], r["zone_leaves_other"]


def test_a_visit_is_one_entry_and_one_leave(clock: Clock) -> None:
    t, b = farming(clock)
    stats.zone_entered(as_parts(b), SWAMP)
    clock.advance(60)
    b.look()
    stats.zone_entered(as_parts(b), SWAMP)        # the protection changed (talent to beast): still that visit
    clock.advance(30)
    stats.zone_left(as_parts(b), low_power=True)
    assert zones(t) == (1, 1.5, 1, 0)
    stats.zone_left(as_parts(b))                  # already over: no second leave
    clock.advance(600)
    b.look()
    assert zones(t) == (1, 1.5, 1, 0)
    stats.zone_entered(as_parts(b), SWAMP)
    clock.advance(30)
    stats.zone_left(as_parts(b))
    assert zones(t) == (2, 2.0, 1, 1)


def test_the_time_of_the_visit_under_way_shows_at_once(clock: Clock) -> None:
    """Read while inside (a results window, a checkpoint): the time up to now, as for the farmed map."""
    t, b = farming(clock)
    stats.zone_entered(as_parts(b), SWAMP)
    clock.advance(120)
    assert zones(t) == (1, 2.0, 0, 0)
    clock.advance(60)
    assert zones(t) == (1, 3.0, 0, 0)
    assert t.results()[0]["zone_minutes"] == 3.0


def test_a_pause_and_a_job_are_no_time_inside(clock: Clock) -> None:
    t, b = farming(clock)
    stats.zone_entered(as_parts(b), SWAMP)
    clock.advance(60)
    t.pause(as_parts(b))
    clock.advance(600)                            # paused: the game is the player's
    assert zones(t) == (1, 1.0, 0, 0)
    t.resume(as_parts(b))
    clock.advance(30)
    with t.activity(as_parts(b), "gem_maker"):
        clock.advance(300)
    clock.advance(30)
    stats.zone_left(as_parts(b))
    assert zones(t) == (1, 2.0, 0, 1)
    assert [r["zone_entries"] for r in t.results()] == [1]    # the job's record has none of it


def test_a_reconnection_is_no_time_inside(clock: Clock) -> None:
    t, b = farming(clock)
    stats.zone_entered(as_parts(b), SWAMP)
    clock.advance(60)
    t.pause(None)                                 # the server is away: nothing can be read
    clock.advance(900)
    t.resume(None)
    b.mid = TOWN                                  # logged back in elsewhere
    clock.advance(30)
    b.look()
    stats.zone_left(as_parts(b))
    assert zones(t) == (1, 1.0, 0, 1)


def test_a_stop_keeps_the_time_and_counts_no_leave(clock: Clock) -> None:
    t, b = farming(clock)
    stats.zone_entered(as_parts(b), SWAMP)
    clock.advance(90)
    b.stop_event.set()
    stats.zone_farm_over(as_parts(b))
    assert zones(t) == (1, 1.5, 0, 0)
    clock.advance(600)
    t.finish(as_parts(b))
    assert zones(t) == (1, 1.5, 0, 0)


def test_a_farm_over_inside_is_a_leave(clock: Clock) -> None:
    t, b = farming(clock)
    stats.zone_entered(as_parts(b), SWAMP)
    clock.advance(90)
    stats.zone_farm_over(as_parts(b))             # the game lost, a rule of the run...
    assert zones(t) == (1, 1.5, 0, 1)
    stats.zone_farm_over(as_parts(b))             # no visit under way: nothing
    assert zones(t) == (1, 1.5, 0, 1)


@pytest.mark.parametrize("stop", [False, True])
def test_a_farm_over_after_a_flight_to_town_counts_no_time_there(clock: Clock, stop: bool) -> None:
    """The hearthstone and a heal in town with no trip noted (a flight from a fight), then the run
    ends there: none of it is time inside or farming time, and the visit is left even on a Stop."""
    t, b = farming(clock)
    stats.zone_entered(as_parts(b), SWAMP)
    clock.advance(60)
    b.look()
    b.mid = TOWN
    clock.advance(300)
    if stop:
        b.stop_event.set()
    stats.zone_farm_over(as_parts(b))
    assert zones(t) == (1, 1.0, 0, 1)
    assert t.result()["farm_minutes"] == 1.0


def test_a_trip_is_no_time_inside(clock: Clock) -> None:
    """A trip sets out with the visit still open (a talent visit of a poisoned map): none of the trip
    is time inside, until we read the zone's map again (nothing read on the way: a death's way back)."""
    t, b = farming(clock)
    stats.zone_entered(as_parts(b), SWAMP)
    clock.advance(60)
    t.leave_map(SWAMP)
    b.mid = TOWN
    clock.advance(300)
    b.mid = SWAMP
    clock.advance(10)
    b.look()                                      # back: counted again from here
    clock.advance(60)
    b.look()
    assert zones(t) == (1, 2.0, 0, 0)


def test_a_visit_is_farming_time_from_its_entry_to_the_way_off_the_map(clock: Clock) -> None:
    """A poisoned map: in after a wait elsewhere, out through a door with no look on the way - all of
    the visit is farming time too, never more time inside than farming."""
    t, b = farming(clock)
    b.mid = TOWN
    clock.advance(60)
    b.look()                                      # waiting by the door
    clock.advance(30)
    b.mid = SWAMP
    stats.zone_entered(as_parts(b), SWAMP)
    clock.advance(60)
    b.look()
    clock.advance(40)                             # the walk out, no look on the way
    b.mid = TOWN
    stats.zone_left(as_parts(b))
    clock.advance(20)
    b.look()
    r = t.result()
    assert r["zone_minutes"] == r["farm_minutes"] == 1.7


def test_a_death_counts_no_time_since_the_last_look(clock: Clock) -> None:
    t, b = farming(clock)
    stats.zone_entered(as_parts(b), SWAMP)
    clock.advance(60)
    b.look()
    clock.advance(40)                             # the death and the way back to life
    stats.zone_left(as_parts(b), gone=True)
    assert zones(t) == (1, 1.0, 0, 1)


def test_an_unreadable_bag_loses_no_time(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("UNCLEFARMER_TESTING", raising=False)     # as the app: a failed reading is only noted

    class Unread(Bot):
        def bag_rows(self) -> list[dict[str, Any]]:
            raise ValueError("busy")

    t, b = farming(clock)
    stats.zone_entered(as_parts(b), SWAMP)
    clock.advance(60)
    Unread(t).look()                              # skipped
    clock.advance(60)
    b.look()
    assert zones(t) == (1, 2.0, 0, 0)


def test_without_a_tally_nothing_is_counted(clock: Clock) -> None:
    b = Bot(stats.Tally("Hero", "Wolves", clock=clock))
    b.tally = None                                # a keyboard tool's run keeps no results
    stats.zone_entered(as_parts(b), SWAMP)
    stats.zone_left(as_parts(b), low_power=True)
    stats.zone_farm_over(as_parts(b))


# ---------------------------------------------------------------- what is shown
def _visits(clock: Clock, entries: int, low: int, minutes: float) -> dict[str, Any]:
    t, b = farming(clock)
    for i in range(entries):
        stats.zone_entered(as_parts(b), SWAMP)
        clock.advance(minutes * 60 / entries)
        stats.zone_left(as_parts(b), low_power=i < low)
    return t.result()


@pytest.mark.parametrize("entries,low,words", [
    (1, 1, "1 entry, {time} inside, left once for low fusion power"),
    (1, 0, "1 entry, {time} inside"),                   # (nothing about power: the talent uses none)
    (3, 2, "3 entries, {time} inside, left 2 times for low fusion power"),
])
def test_the_report_and_the_spoken_line_say_the_zones(clock: Clock, entries: int, low: int, words: str) -> None:
    r = _visits(clock, entries, low, 6)
    assert "Danger zones: " + words.format(time="00:06") in stats.report(r, "Wolves").splitlines()
    assert "zones: " + words.format(time="6 min") in stats.short(r)
    assert ("low fusion power" in stats.short(r)) is bool(low)


def test_without_a_visit_nothing_is_said(clock: Clock) -> None:
    t, _b = farming(clock)
    clock.advance(600)
    r = t.result()
    assert r["zone_entries"] == 0 and r["zone_minutes"] == 0.0
    assert "Danger zones" not in stats.report(r, "Wolves") and "zones:" not in stats.short(r)


def test_records_from_before_have_no_visits_and_add_up_with_new_ones(clock: Clock) -> None:
    old: dict[str, Any] = {"kind": "farming", "character": "Hero", "run": "Wolves", "minutes": 30.0, "kills": 5,
                           "start": "2026-12-01 10:00:00"}
    up = stats.upgrade(dict(old))
    assert [up[k] for k in stats.ZONE_COUNTS] == [0, 0, 0, 0]
    assert "Danger zones" not in stats.report(old, "Wolves") and "zones:" not in stats.short(old)
    new = _visits(clock, 2, 1, 4)
    total = stats.add_up([old, new, new])
    assert [total[k] for k in stats.ZONE_COUNTS] == [4, 8.0, 2, 2]
    assert "Danger zones: 4 entries, 00:08 inside, left 2 times for low fusion power" in stats.report(total, "Day")
    assert stats.add_up([old])["zone_entries"] == 0


def test_a_saved_record_with_a_broken_zone_count_is_not_read() -> None:
    good = {"kind": "farming", "run": "Wolves", "minutes": 3.0, "kills": 1, "zone_entries": 2}
    assert stats._record(json.dumps(good)) is not None
    assert stats._record(json.dumps(dict(good, zone_entries="two"))) is None
    assert stats._record(json.dumps(dict(good, zone_minutes=[1]))) is None


def test_the_visits_are_saved_with_the_run_and_its_checkpoint(clock: Clock, tmp_path: Path,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stats, "RESULTS", str(tmp_path / "results"))
    t, b = farming(clock)
    t.keep_going(every=60)
    stats.zone_entered(as_parts(b), SWAMP)
    clock.advance(20)                             # a short run that only went into a zone is kept
    stats.zone_left(as_parts(b), low_power=True)
    b.look()                                      # the checkpoint
    [kept] = list((tmp_path / "results").glob("*" + stats.RUNNING))
    assert json.loads(kept.read_text(encoding="utf-8"))["records"][0]["zone_entries"] == 1
    t.finish()
    t.save()
    [r] = stats.runs("Hero")
    assert [r[k] for k in stats.ZONE_COUNTS] == [1, 0.3, 1, 0]
