"""The run's end (on_done, results, the link closed) happens whatever fails on the way to it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_runner import make

from unclefarmer import applog
from unclefarmer.engine import triggers
from unclefarmer.engine import runner as R


def test_a_failing_log_line_in_the_after_steps_does_not_skip_the_end(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, allow_ignored_failures: None) -> None:
    run, links, _logs, done = make(monkeypatch, tmp_path)

    def failing_step(self: R.Run) -> None:
        raise triggers.TriggerFailed("a step that had to work didn't")

    monkeypatch.setattr(R.Run, "_after_farming", failing_step)

    def broken_window(line: str, speak: bool, r: Any) -> None:
        if "a step that had to work" in line:
            raise RuntimeError("the window's log broke")

    run.on_log = broken_window
    try:
        run.run()
    except RuntimeError:
        pass                        # the error may still be seen by the thread's hook
    assert done == ["a step that had to work didn't"]
    assert run.done_called is True
    assert links[0].closed is True


def test_the_end_runs_once_when_nothing_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, links, _logs, done = make(monkeypatch, tmp_path)
    run.run()
    assert len(done) == 1
    assert links[0].closed is True


def test_a_crash_trace_with_an_unencodable_character_is_still_written(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    try:
        raise ValueError("bad \ud800 name")
    except ValueError:
        applog.crash("a run", "Hero")
    text = (tmp_path / "errors.log").read_text(encoding="utf-8")
    assert "a run (Hero)" in text
    assert "ValueError" in text


def test_a_file_error_that_ends_a_run_leaves_its_traceback(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                           allow_ignored_failures: None) -> None:
    from test_run_exit_paths import raising
    run, _links, _logs, done = make(monkeypatch, tmp_path, runner=raising(PermissionError(13, "denied", "Hero.json")))
    run.run()
    assert done and "lost the connection" in done[0]
    assert "PermissionError" in (tmp_path / "errors.log").read_text(encoding="utf-8")


def test_a_socket_error_that_ends_a_run_needs_no_traceback(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                           allow_ignored_failures: None) -> None:
    from test_run_exit_paths import raising
    run, _links, _logs, done = make(monkeypatch, tmp_path, runner=raising(ConnectionResetError("gone")))
    run.run()
    assert done and "lost the connection" in done[0]
    assert not (tmp_path / "errors.log").exists()


def test_a_profile_that_cannot_be_saved_does_not_end_the_run_as_a_lost_game(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from test_runner import FakeRunner
    from unclefarmer import settings

    class Learns(FakeRunner):
        def run(self) -> None:
            super().run()
            self.bot.save_profile({"hearth_home": "Square"})        # type: ignore[attr-defined]

    def refused(character: str, data: dict[str, Any]) -> None:
        raise PermissionError(13, "denied", "Hero.json")

    run, _links, _logs, done = make(monkeypatch, tmp_path, runner=Learns)
    monkeypatch.setattr(settings, "save_profile", refused)
    run.run()
    assert run.game_lost is False
    assert done and "lost the connection" not in done[0]
    assert "not saved" in next(p for p in tmp_path.glob("*.log")).read_text(encoding="utf-8")
