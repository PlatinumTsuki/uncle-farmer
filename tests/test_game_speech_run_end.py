# pyright: reportPrivateUsage=false, reportAttributeAccessIssue=false
"""A run gives the game's speech back at its end by the mode the player has NOW (File, Settings or the
character's own), not the one it read when it started."""

from __future__ import annotations

from typing import Any, cast

import pytest

from unclefarmer import settings
from unclefarmer.engine import runner


class Link:
    def __init__(self) -> None:
        self.sent: list[str] = []

    def send(self, line: str) -> str:
        self.sent.append(line)
        return "ok"

    def close(self) -> None:
        self.sent.append("closed")


def run_ended(started_as: str, muted: bool = True, profile: str | None = "Hero", choice: str | None = None) -> Link:
    run = cast(Any, runner.Run.__new__(runner.Run))
    run.muted, run.speech_mode, run.speech_choice, run.profile = muted, started_as, choice, profile
    run.ended_by_itself = False
    link = Link()
    runner.Run._let_go(run, settings.load_app(), None, cast(Any, link))
    return link


def test_a_run_started_while_a_bot_runs_leaves_the_game_muted_when_the_mode_became_always() -> None:
    settings.save_profile("Hero", {"game_speech": "always"})            # changed while the run went on
    assert "speech on" not in run_ended("running").sent


def test_a_run_started_in_always_gives_the_speech_back_when_the_mode_became_while_a_bot_runs() -> None:
    settings.save_profile("Hero", {"game_speech": "running"})
    assert "speech on" in run_ended("always").sent


def test_the_apps_mode_counts_when_the_character_has_none_of_its_own() -> None:
    app = settings.load_app()
    app["game_speech"] = "always"
    settings.save_app(app)
    settings.save_profile("Hero", {"game_speech": ""})
    assert "speech on" not in run_ended("running").sent


def test_an_unchanged_mode_works_as_before() -> None:
    settings.save_profile("Hero", {"game_speech": "running"})
    assert "speech on" in run_ended("running").sent
    assert "speech on" not in run_ended("running", muted=False).sent             # it never muted it
    assert "speech on" not in run_ended("running", choice="off").sent            # the player muted it by hand


def test_a_run_without_a_profile_reads_the_apps_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    app = settings.load_app()
    app["game_speech"] = "always"
    settings.save_app(app)
    assert "speech on" not in run_ended("running", profile=None).sent


def test_a_mode_that_cannot_be_read_keeps_the_one_the_run_started_with(monkeypatch: pytest.MonkeyPatch,
                                                                       allow_ignored_failures: None) -> None:
    def broken() -> dict[str, Any]:
        raise OSError("locked")
    monkeypatch.setattr(settings, "load_app", broken)
    run = cast(Any, runner.Run.__new__(runner.Run))
    run.muted, run.speech_mode, run.speech_choice, run.profile, run.ended_by_itself = True, "running", None, "Hero", False
    link = Link()
    runner.Run._let_go(run, {}, None, cast(Any, link))
    assert "speech on" in link.sent
