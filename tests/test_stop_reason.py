"""Why each run stopped, in its results: the sentence as it was said, in the run's own record (not in
its jobs, not in several runs added up), shown by the report and kept in the results file."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from conftest import Clock, as_parts
from test_stats import FakeBot, sheet
from unclefarmer import stats

WHY = "out of red potions - stopping"


@pytest.fixture(autouse=True)
def results(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stats, "RESULTS", str(tmp_path / "results"))


def ended(why: str, clock: Clock, chain: str | None = None) -> stats.Tally:
    t = stats.Tally("Hero", "Wolves", clock=clock)
    if chain:
        t.chain = chain
    t.on_map(5361)
    clock.advance(600)
    t.why = why
    t.finish()
    return t


def lines(r: dict[str, Any]) -> list[str]:
    return stats.report(r, "Wolves").splitlines()


def test_the_reason_is_saved_and_the_report_says_it(clock: Clock) -> None:
    ended(WHY, clock).save()
    saved = stats.runs("Hero", kind=None)
    assert [r.get("why") for r in saved] == [WHY]
    assert "Stopped: " + WHY in lines(saved[0])


def test_a_run_still_going_and_an_old_record_have_no_reason(clock: Clock) -> None:
    t = stats.Tally("Hero", "Wolves", clock=clock)
    t.on_map(5361)
    clock.advance(60)
    r = t.result()
    assert "why" not in r and not any(line.startswith("Stopped:") for line in lines(r))
    old = {"character": "Hero", "run": "Wolves", "kind": stats.FARMING, "minutes": 3.0, "kills": 2}
    assert not any(line.startswith("Stopped:") for line in lines(old))


def test_a_reason_that_is_no_text_is_left_out_and_lines_are_one(clock: Clock) -> None:
    base = ended("", clock).result()
    assert not any(line.startswith("Stopped:") for line in lines({**base, "why": 3}))
    assert "Stopped: first second" in lines({**base, "why": "first\n  second"})


def test_the_jobs_of_a_run_did_not_end_it(clock: Clock) -> None:
    t = stats.Tally("Hero", "Wolves", clock=clock)
    t.on_map(5361)
    clock.advance(60)
    bot = FakeBot(rows=[], me={"sheet": sheet()})
    with t.activity(as_parts(bot), "gem_maker"):
        clock.advance(120)
        t.parts["gem_maker"].deaths += 1      # (a job with nothing at all to tell has no record)
    t.why = WHY
    t.finish()
    main, *jobs = t.results()
    assert main["why"] == WHY and jobs and not any("why" in job for job in jobs)


def test_several_runs_added_up_have_no_reason(clock: Clock) -> None:
    first = ended(WHY, clock).result()
    second = ended("stopped by you", clock).result()
    total = stats.add_up([first, second])
    assert "why" not in total and not any(line.startswith("Stopped:") for line in lines(total))


def test_a_run_carried_on_says_why_its_last_part_stopped(clock: Clock) -> None:
    first = ended("lost the connection to the game", clock, chain="c1")
    first.save()
    clock.advance(60)
    second = ended(WHY, clock, chain="c1").result()
    whole, parts = stats.whole_run(second)
    assert parts == 2 and whole["why"] == WHY and "Stopped: " + WHY in lines(whole)


def test_one_job_run_says_why_in_the_jobs_text_and_two_do_not(clock: Clock) -> None:
    def job() -> dict[str, Any]:
        t = stats.Tally("Hero", "Gem Maker", clock=clock, tool="gem_maker")
        clock.advance(60)
        t.why = WHY
        t.finish()
        return t.result()
    one = job()
    assert "Stopped: " + WHY in stats.report_tools([one], "Jobs").splitlines()
    clock.advance(60)
    assert "Stopped: " not in stats.report_tools([one, job()], "Jobs")


def test_the_results_file_holds_the_reason_as_text(clock: Clock) -> None:
    ended(WHY, clock).save()
    with open(stats.file_of("Hero"), encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]
    assert rows and rows[0]["why"] == WHY
