"""The Results window, built for real (skipped where wx can't make a window) but never shown: the
periods Today, Yesterday and a chosen day each add up only that day's runs, the Day list holds
every day with runs, newest first, and the longer periods are still there."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import Clock

wx = pytest.importorskip("wx")

from unclefarmer import stats  # noqa: E402
from unclefarmer.gui import results  # noqa: E402

DAY_START = stats.day_bounds("2026-11-10")[0]


@pytest.fixture(scope="module")
def frame() -> Iterator[Any]:
    app = wx.App.Get() or wx.App(False)
    try:
        top = wx.Frame(None)
    except Exception as e:                      # no desktop to make windows on
        pytest.skip("no windows here: %s" % e)
    yield top
    top.Destroy()
    del app


def noon(days_back: int) -> str:
    """Local record timestamp for noon UTC on the chosen game day."""
    t = DAY_START - days_back * 86400 + 12 * 3600
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


@pytest.fixture
def history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stats, "RESULTS", str(tmp_path))
    kills = {0: 5, 1: 7, 2: 11, 40: 13}           # days back -> kills that day
    lines = ['{"kind": "farming", "start": "%s", "minutes": 60, "kills": %d}' % (noon(d), k) for d, k in kills.items()]
    (tmp_path / "Hero.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def dialog(frame: Any) -> Any:
    return results.ResultsDialog(frame, "Hero", lambda name: None)


def pick(dlg: Any, period: str) -> None:
    dlg.when.SetSelection(results.PERIODS.index(period))
    dlg.fill_days()


def kills_line(dlg: Any) -> str:
    text, _spoken = dlg.result()
    assert text is not None
    return next(line for line in text.splitlines() if line.startswith("Farming time:"))


@pytest.mark.usefixtures("history")
def test_each_day_adds_up_only_its_own_runs_and_the_long_periods_stay(frame: Any, clock: Clock) -> None:
    clock.now = DAY_START + 18 * 3600
    dlg = dialog(frame)
    try:
        pick(dlg, "today")
        assert "5 kills" in kills_line(dlg)
        pick(dlg, "yesterday")
        assert "7 kills" in kills_line(dlg)
        assert not dlg.day.IsEnabled()                      # the Day list is for "A day of my choice"
        pick(dlg, "day")
        assert dlg.day.IsEnabled()
        assert dlg.days == [results.day_of(DAY_START - d * 86400) for d in (0, 1, 2, 40)]
        assert dlg.day.GetString(2).endswith("(2 days ago)")
        dlg.day.SetSelection(2)
        assert "11 kills" in kills_line(dlg)
        pick(dlg, "week")
        assert "23 kills" in kills_line(dlg)
        pick(dlg, "all")
        assert "36 kills" in kills_line(dlg)
    finally:
        dlg.Destroy()


def test_a_day_reads_as_its_date_weekday_and_how_long_ago() -> None:
    assert results.day_label("2026-11-08", "2026-11-10") == "2026-11-08, Sunday (2 days ago)"
    assert results.day_label("2026-11-09", "2026-11-10") == "2026-11-09, Monday (yesterday)"
    assert results.day_label("2026-11-10", "2026-11-10") == "2026-11-10, Tuesday (today)"


class Counting:
    """What a Tally reads from a game: kills made so far."""

    def __init__(self, kills: int) -> None:
        self.kills, self.deaths = kills, 0

    def bag_rows(self) -> list[dict[str, Any]]:
        return []

    def me(self) -> dict[str, Any]:
        return {}

    def map_id(self) -> int:
        return 5281


@pytest.mark.usefixtures("history")
def test_a_run_just_saved_is_not_added_to_its_own_file(frame: Any, clock: Clock) -> None:
    from conftest import as_parts
    clock.now = DAY_START + 18 * 3600
    t = stats.Tally("Hero", "Wolves", clock=clock)
    t.update(as_parts(Counting(9)), force=True)
    clock.advance(600)
    t.finish()
    dlg = results.ResultsDialog(frame, "Hero", lambda name: t)
    try:
        pick(dlg, "today")
        assert "14 kills" in kills_line(dlg)                # 5 saved earlier today + 9 running
        t.save()                                            # the run ends: its records are in the file now
        pick(dlg, "today")
        assert "14 kills" in kills_line(dlg)                # not 23: the run is in the file, not also live
    finally:
        dlg.Destroy()


def test_the_last_run_of_a_run_carried_on_is_shown_whole(frame: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stats, "RESULTS", str(tmp_path))
    first = '{"character": "Hero", "kind": "farming", "start": "2026-12-01 09:00:00", "chain": "2026-12-01 09:00:00", "minutes": 30, "kills": 40}'
    second = '{"character": "Hero", "kind": "farming", "start": "2026-12-01 10:00:00", "chain": "2026-12-01 09:00:00", "minutes": 30, "kills": 60}'
    (tmp_path / "Hero.jsonl").write_text(first + "\n" + second + "\n", encoding="utf-8")
    dlg = dialog(frame)
    try:
        dlg.when.SetSelection(results.PERIODS.index("run"))
        dlg.fill_days()
        assert "100 kills" in kills_line(dlg)
    finally:
        dlg.Destroy()


def test_a_last_run_with_no_start_still_shows(frame: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stats, "RESULTS", str(tmp_path))
    (tmp_path / "Hero.jsonl").write_text('{"kind": "farming", "minutes": 30, "kills": 7}\n', encoding="utf-8")
    dlg = dialog(frame)
    try:
        dlg.when.SetSelection(results.PERIODS.index("run"))
        dlg.fill_days()
        assert "7 kills" in kills_line(dlg)
    finally:
        dlg.Destroy()
