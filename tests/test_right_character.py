"""A job or a start aimed at one character must not act as another one: the window's check is done
before the worker reads the game, and the player can switch in between. A normal start is not refused,
and an old schedule with a plain name doesn't pick one of two characters of that name."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("wx")

from unclefarmer import schedule, settings  # noqa: E402
from unclefarmer.engine import triggers  # noqa: E402
from unclefarmer.gui.mainparts import runs as runs_part, scheduling  # noqa: E402

from conftest import Clock, returning  # noqa: E402
from test_runner import make  # noqa: E402

HERO = settings.character_profile("Hero", 7, "S1")
HERO2 = settings.character_profile("Hero", 8, "S2")
BOB = settings.character_profile("Bob", 9, "S1")


@pytest.mark.parametrize("expected", [HERO, settings.character_profile("Hero", 7), "Hero", None])
def test_the_expected_character_is_not_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                               expected: str | None) -> None:
    run, _, _, done = make(monkeypatch, tmp_path, agent=42)     # Hero, id 7, the server not read
    run.expected_profile = expected
    run.run()
    assert done == ["finished"] and not run.failed


@pytest.mark.parametrize("kind", ["plan", "errand"])
def test_another_character_in_the_game_ends_the_run_at_once(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                           kind: str) -> None:
    run, links, _, done = make(monkeypatch, tmp_path, agent=42)
    run.kind, run.profile, run.expected_profile = kind, BOB, BOB
    run.run()
    assert run.failed and run.end_kind == "player" and run.bot is None and not run.game_lost
    assert done == ["The logged-in character changed before the job started."]
    assert "arm" not in links[0].sent              # nothing was done in the game


def test_a_job_whose_character_signed_out_logs_nobody_in(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, links, _, done = make(monkeypatch, tmp_path, agent=42, snap={"ok": False})
    run.kind, run.profile, run.expected_profile = "errand", HERO, HERO
    asked: list[bool] = []

    def login(*_args: object) -> None:
        asked.append(True)
    monkeypatch.setattr(run, "_login_saved_character", login)
    run.run()
    assert done == ["The character signed out before the job started."]
    assert asked == [] and run.failed and run.end_kind == "player" and "arm" not in links[0].sent


def test_a_start_that_is_no_job_still_logs_its_character_in(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, links, _, done = make(monkeypatch, tmp_path, agent=42, snap={"ok": False})
    run.kind, run.profile, run.expected_profile = "plan", HERO, HERO

    def logged_in(*_args: Any) -> None:
        links[0].snap = {"ok": True, "self": {"name": "Hero", "id": 7, "x": 5, "y": 6}, "map": {"id": 5121}}
    monkeypatch.setattr(run, "_login_saved_character", logged_in)
    run.run()
    assert done == ["finished"]


class FakeRun:
    def __init__(self, *_args: Any, **_kw: Any) -> None:
        self.profile: str | None = None
        self.expected_profile: str | None = None

    def start(self) -> None: ...


class Frame:
    def __init__(self) -> None:
        self.clock, self.runs, self.last_line = Clock(), dict[int, Any](), dict[int, str]()

    def selected_pid(self) -> int:
        return 1

    def snapshot(self, pid: int | None = None) -> Any:
        return {"self": {"name": "Hero", "id": 7}, "map": {"name": "tulip city"}}

    def character(self, pid: int) -> str:
        return HERO

    def say(self, text: str) -> None: ...
    def on_log(self, *_args: Any) -> None: ...
    def on_done(self, *_args: Any) -> None: ...
    def locate(self, *_args: Any) -> None: ...
    def last_seen(self, *_args: Any) -> None: ...
    def label_games(self) -> None: ...
    def update_buttons(self) -> None: ...


@pytest.mark.parametrize("expect", [HERO, None])
def test_a_tool_job_carries_the_character_it_was_asked_for(monkeypatch: pytest.MonkeyPatch,
                                                          expect: str | None) -> None:
    monkeypatch.setattr(runs_part, "Run", FakeRun)
    frame = Frame()
    assert runs_part.RunsMixin.run_errand(frame, "clean_bag\n", "Cleaning", expect=expect)  # type: ignore[arg-type]
    # a menu tool names nobody: the character read in the game at the click (Hero, id 7)
    assert frame.runs[1].expected_profile == (expect or settings.character_profile("Hero", 7))


class Starter:
    """Just what start reads for a tool asked by private message."""

    def __init__(self, in_game: str) -> None:
        self.games = [(1, in_game, "")]
        self.runs: dict[int, Any] = {}
        self.last_line: dict[int, str] = {}
        self.s: dict[str, Any] = {}
        self.clock = Clock()

    def selected_pid(self) -> int:
        return 1

    def selected_item(self) -> None: ...

    def _item_for_game(self, pid: int, item: tuple[str, str]) -> tuple[str, str]:
        return item

    def on_log(self, *_args: Any) -> None: ...
    def on_done(self, *_args: Any) -> None: ...
    def locate(self, *_args: Any) -> None: ...
    def last_seen(self, *_args: Any) -> None: ...
    def label_games(self) -> None: ...
    def update_buttons(self) -> None: ...
    def poll(self) -> None: ...


@pytest.mark.parametrize("remote,in_game,profile,want", [
    (True, HERO, None, HERO),       # "start" by private message: whoever is in that game
    (True, HERO, BOB, BOB),         # a chain, a schedule: the character they name
    (True, "", None, None),         # nobody known there: as before
    (False, HERO, None, None),      # Start (F5): logs in or takes whoever is there, as before
])
def test_a_start_carries_the_character_it_is_for(monkeypatch: pytest.MonkeyPatch, remote: bool, in_game: str,
                                                profile: str | None, want: str | None) -> None:
    monkeypatch.setattr(runs_part, "Run", FakeRun)
    frame = Starter(in_game)
    tool = ("tool", next(iter(dict(triggers.TOOLS))))
    runs_part.RunsMixin.start(frame, 1, tool, remote=remote, profile=profile)  # type: ignore[arg-type]
    assert frame.runs[1].expected_profile == want


class Window:
    """Just what start_scheduled reads."""

    def __init__(self, *profiles: str) -> None:
        self.games = [(pid, profile, "") for pid, profile in enumerate(profiles, 1)]
        self.runs: dict[int, Any] = {}
        self.started: list[tuple[int, str | None]] = []

    def scheduled_items(self) -> list[tuple[str, str]]:
        return [("plan", "Farm")]

    def start(self, pid: int, item: tuple[str, str], **kw: Any) -> str:
        self.started.append((pid, kw["profile"]))
        self.runs[pid] = type("Run", (), {"title": item[1]})()
        return "started"


def due(monkeypatch: pytest.MonkeyPatch, window: Window, who: str) -> str:
    monkeypatch.setattr(settings, "automatic_login_profiles", returning(list[tuple[str, str]]()))
    wanted: Any = {"id": "s", "item": "plan:Farm", "character": who}
    now = dt.datetime(2026, 1, 5, 6, 30)
    return scheduling.SchedulingMixin.start_scheduled(window, wanted, now)[0]  # type: ignore[arg-type]


@pytest.mark.parametrize("who", ["Hero", "hero"])
def test_a_plain_name_two_logged_in_characters_share_waits(monkeypatch: pytest.MonkeyPatch, who: str) -> None:
    window = Window(HERO, HERO2)
    assert due(monkeypatch, window, who) == schedule.WAIT
    assert window.started == []


@pytest.mark.parametrize("who,games,pid,profile", [
    ("Hero", (BOB, HERO), 2, HERO),                                 # one of that name: as before
    (HERO2, (HERO, HERO2), 2, HERO2),                               # the exact key among two of a name
    (settings.profile_display(HERO2), (HERO, HERO2), 2, HERO2),     # "Hero - S2"
])
def test_a_schedule_with_one_match_starts_on_it(monkeypatch: pytest.MonkeyPatch, who: str,
                                                games: tuple[str, ...], pid: int, profile: str) -> None:
    window = Window(*games)
    assert due(monkeypatch, window, who) == schedule.STARTED
    assert window.started == [(pid, profile)]


def test_a_game_at_the_login_screen_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    window = Window("", BOB)
    assert due(monkeypatch, window, "Hero") == schedule.WAIT
    assert window.started == []
