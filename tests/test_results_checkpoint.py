# pyright: reportPrivateUsage=false
"""A run's results are kept while it runs, so a crash or a power cut doesn't lose them.

The results of a run are saved once, when it ends. A run that never gets there (the program is
killed, the computer loses power) left nothing. While it runs, a tally now keeps a checkpoint file
beside the results; the next start (stats.recover) puts what it holds into the character's results,
once, and takes the file away."""

from __future__ import annotations

import glob
import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import simgame
from conftest import Clock, as_parts

from unclefarmer import settings, stats

HERO = settings.character_profile("Hero", 7, "S1")


@pytest.fixture(autouse=True)
def results(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stats, "RESULTS", str(tmp_path / "results"))     # never the real results


class Bot:
    kills = 0
    deaths = 0

    def bag_rows(self) -> list[dict[str, Any]]:
        return []

    def me(self) -> dict[str, Any]:
        return {}

    def map_id(self) -> int:
        return 5


def running(clock: Clock, kills: int = 40) -> stats.Tally:
    t = stats.Tally("Hero", "Night", clock=clock, profile=HERO)
    t.keep_going()
    t.parts[t.main].kills = kills
    return t


def checkpoints() -> list[str]:
    return sorted(glob.glob(os.path.join(stats.RESULTS, "*.running")))


def test_a_run_killed_before_its_end_still_has_its_results_at_the_next_start() -> None:
    clock = Clock()
    t = running(clock)
    clock.advance(1800)
    t.update(as_parts(Bot()), force=True)
    assert stats.runs(HERO) == []                     # nothing saved yet: it is still running
    assert len(checkpoints()) == 1
    stats._live.clear()                               # the program dies here; the next start recovers
    assert stats.recover() == 1
    rows = stats.runs(HERO)
    assert [r["kills"] for r in rows] == [40]
    assert rows[0]["minutes"] == pytest.approx(30.0) and rows[0]["profile"] == HERO
    assert rows[0].get("remaining_minutes") in (None, 0.0)      # a dead run has no time remaining
    assert checkpoints() == []
    assert stats.recover() == 0                       # once only
    assert [r["kills"] for r in stats.runs(HERO)] == [40]


def test_a_run_that_ends_normally_leaves_no_checkpoint_and_counts_once() -> None:
    clock = Clock()
    t = running(clock)
    clock.advance(600)
    t.update(as_parts(Bot()), force=True)
    assert len(checkpoints()) == 1
    t.finish()
    t.save()
    assert checkpoints() == []
    assert stats.recover() == 0
    assert [r["kills"] for r in stats.runs(HERO)] == [40]


def test_a_cut_between_the_save_and_the_removal_doesn_t_count_the_run_twice(tmp_path: Path) -> None:
    clock = Clock()
    t = running(clock)
    clock.advance(600)
    t.update(as_parts(Bot()), force=True)
    kept = tmp_path / "kept.running"
    shutil.copyfile(checkpoints()[0], kept)
    t.finish()
    t.save()
    shutil.copyfile(kept, os.path.join(stats.RESULTS, os.path.basename(kept).replace("kept", "left")))
    stats.recover()
    assert [r["kills"] for r in stats.runs(HERO)] == [40]       # the finished run's record, once
    assert checkpoints() == []


def test_a_tally_that_wasn_t_asked_writes_no_checkpoint() -> None:
    clock = Clock()
    t = stats.Tally("Hero", "Night", clock=clock, profile=HERO)
    t.parts[t.main].kills = 3
    clock.advance(600)
    t.update(as_parts(Bot()), force=True)
    assert checkpoints() == [] and not os.path.exists(stats.RESULTS)


def test_the_checkpoint_is_not_rewritten_at_every_reading() -> None:
    clock = Clock()
    t = running(clock)
    t.update(as_parts(Bot()), force=True)
    path = checkpoints()[0]
    t.parts[t.main].kills = 41
    clock.advance(stats.CHECKPOINT_EVERY / 4)
    t.update(as_parts(Bot()), force=True)
    with open(path, encoding="utf-8") as f:
        assert '"kills":40' in f.read().replace(" ", "")
    clock.advance(stats.CHECKPOINT_EVERY)
    t.update(as_parts(Bot()), force=True)
    with open(path, encoding="utf-8") as f:
        assert '"kills":41' in f.read().replace(" ", "")


def test_a_run_going_in_this_program_is_not_taken_for_a_dead_one() -> None:
    clock = Clock()
    t = running(clock)
    t.update(as_parts(Bot()), force=True)
    assert stats.recover() == 0 and len(checkpoints()) == 1 and stats.runs(HERO) == []
    t.finish()
    t.save()
    assert checkpoints() == []


def test_a_checkpoint_of_a_run_that_did_nothing_adds_nothing() -> None:
    clock = Clock()
    t = running(clock, kills=0)
    clock.advance(10)
    t.update(as_parts(Bot()), force=True)
    assert stats.recover() == 0 and stats.runs(HERO, kind=None) == [] and checkpoints() == []


def test_a_damaged_checkpoint_is_left_alone_and_the_others_still_come_back() -> None:
    clock = Clock()
    t = running(clock)
    clock.advance(600)
    t.update(as_parts(Bot()), force=True)
    os.makedirs(stats.RESULTS, exist_ok=True)
    bad = os.path.join(stats.RESULTS, "Broken.2026-01-01_00-00-00.running")
    with open(bad, "w", encoding="utf-8") as f:
        f.write('{"who": "Broken", "records": [')
    wrong = os.path.join(stats.RESULTS, "Wrong.2026-01-01_00-00-00.running")
    with open(wrong, "w", encoding="utf-8") as f:
        f.write('{"who": 5, "records": 7}')
    live = checkpoints()
    stats._live.clear()                                 # as if its program had died
    assert stats.recover() == 1
    assert [r["kills"] for r in stats.runs(HERO)] == [40]
    assert os.path.exists(bad) and os.path.exists(wrong) and len(live) == 3


def test_a_character_with_the_same_name_on_another_server_keeps_its_own_results() -> None:
    other = settings.character_profile("Hero", 9, "S2")
    clock = Clock()
    a = running(clock, kills=10)
    b = stats.Tally("Hero", "Night", clock=clock, profile=other)
    b.keep_going()
    b.parts[b.main].kills = 20
    clock.advance(600)
    a.update(as_parts(Bot()), force=True)
    b.update(as_parts(Bot()), force=True)
    assert len(checkpoints()) == 2
    stats._live.clear()
    assert stats.recover() == 2
    assert [r["kills"] for r in stats.runs(HERO)] == [10]
    assert [r["kills"] for r in stats.runs(other)] == [20]


@pytest.mark.slow
def test_a_run_keeps_a_checkpoint_while_it_farms(sim_env: Callable[..., simgame.SimGame]) -> None:
    game = sim_env()
    s = simgame.Soak(game, "end_at here\nfarm minutes=10", watchdog=120)
    seen: list[int] = []
    log = s.run.on_log

    def on_log(line: str, speak: bool, run: Any) -> None:
        seen.append(len(checkpoints()))
        log(line, speak, run)
    s.run.on_log = on_log
    s.go()
    assert s.reason == "finished"
    assert max(seen) == 1                 # kept while it ran...
    assert checkpoints() == []            # ...and gone once the results were saved


def test_a_run_with_no_signed_in_character_is_recovered_where_save_would_have_put_it() -> None:
    clock = Clock()
    t = stats.Tally("", "Night", clock=clock)
    t.keep_going()
    t.parts[t.main].kills = 12
    clock.advance(600)
    t.update(as_parts(Bot()), force=True)
    assert len(checkpoints()) == 1 and os.path.basename(checkpoints()[0]).startswith("unnamed.")
    stats._live.clear()                                 # the program dies here
    assert stats.recover() == 1 and checkpoints() == []
    assert [r["kills"] for r in stats.runs("")] == [12]
    assert stats.recover() == 0
