"""A schedule that has to log its character in: it waits while the account is in use, rather than
putting the character that has it out of the game."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from unclefarmer import schedule, settings

pytest.importorskip("wx")

from unclefarmer.gui.mainparts import runs as runs_part, scheduling  # noqa: E402

HERO = settings.character_profile("Hero", 7, "S1")
BOB = settings.character_profile("Bob", 8, "S1")
CARL = settings.character_profile("Carl", 9, "S2")
DAN = settings.character_profile("Dan", 10, "S1")
EVE = settings.character_profile("Eve", 11, "S2")       # on the shared account, on the other server
SHARED, OWN = "Farmers@example.com", "carl@example.com"
ACCOUNTS = {HERO: SHARED, BOB: SHARED, CARL: OWN, DAN: OWN, EVE: SHARED}
NOW = dt.datetime(2026, 1, 5, 6, 30)


def run_of(profile: str | None, title: str = "Caves") -> Any:
    return SimpleNamespace(profile=profile, title=title, bot=None)


class Window:
    """Just what start_scheduled reads. live: the account each game says its character is logged in with."""

    def __init__(self, *games: tuple[int, str | None], runs: dict[int, Any] | None = None,
                 live: dict[int, str] | None = None, servers: dict[int, str] | None = None) -> None:
        self.games = [(pid, name, "") for pid, name in games]
        self.runs: dict[int, Any] = dict(runs or {})
        self.live = live or {}
        self.servers = servers or {}         # the server each game says it is on ("": it can't tell)
        self.opened: list[str] = []          # the characters a game was asked for
        self.started: list[tuple[int, str]] = []

    def scheduled_items(self) -> list[tuple[str, str]]:
        return [("plan", "Farm")]

    def refresh_games(self) -> None: ...

    def automatic_login_window(self, profile: str) -> tuple[int | None, str]:
        self.opened.append(profile)
        return next((g[0] for g in self.games if g[1] == profile or not g[1]), None), "opening a game"

    def start(self, pid: int, item: tuple[str, str], **kw: Any) -> str:
        self.started.append((pid, kw["profile"]))
        self.runs[pid] = run_of(kw["profile"], item[1])
        return "started"


@pytest.fixture(autouse=True)
def saved(monkeypatch: pytest.MonkeyPatch) -> None:
    def profiles() -> list[tuple[str, str]]:
        return list(ACCOUNTS.items())

    def load(key: str) -> dict[str, Any]:
        return {"login_email": ACCOUNTS.get(key, "")}
    monkeypatch.setattr(settings, "automatic_login_profiles", profiles)
    monkeypatch.setattr(settings, "load_profile", load)


def answers(monkeypatch: pytest.MonkeyPatch, window: Window) -> None:
    def live(pid: int) -> tuple[str, str]:
        return window.live.get(pid, ""), window.servers.get(pid, "")
    monkeypatch.setattr(runs_part, "account_in", live)


def due(monkeypatch: pytest.MonkeyPatch, window: Window, who: str = HERO) -> tuple[str, str]:
    answers(monkeypatch, window)
    wanted: Any = {"id": "s", "item": "plan:Farm", "character": who}
    return scheduling.SchedulingMixin.start_scheduled(window, wanted, NOW)  # type: ignore[arg-type]


def held_by(window: Window, monkeypatch: pytest.MonkeyPatch, who: str) -> None:
    outcome, why = due(monkeypatch, window)
    assert outcome == schedule.WAIT and why == "%s is using the same account" % who
    assert window.opened == [] and window.started == []         # no game is opened, nothing is logged in


def test_another_character_of_the_account_in_a_game_makes_it_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    window = Window((1, BOB), (2, None), live={1: SHARED.upper()})
    held_by(window, monkeypatch, "Bob - S1")


def test_a_game_that_doesnt_say_its_account_counts_by_the_one_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    held_by(Window((1, BOB), (2, None)), monkeypatch, "Bob - S1")


def test_the_account_the_game_says_counts_over_the_one_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    window = Window((1, DAN), (2, None), live={1: SHARED})      # Dan plays on that account now
    held_by(window, monkeypatch, "Dan - S1")
    window = Window((1, BOB), (2, None), live={1: OWN})         # Bob was moved to another one
    assert due(monkeypatch, window)[0] == schedule.STARTED


@pytest.mark.parametrize("games", [((1, CARL), (2, None)),      # another account
                                   ((1, None), (2, None)),      # at the login screen: nobody is put out
                                   ((2, None),)])
def test_a_free_account_starts_as_before(monkeypatch: pytest.MonkeyPatch,
                                         games: tuple[tuple[int, str | None], ...]) -> None:
    window = Window(*games)
    assert due(monkeypatch, window)[0] == schedule.STARTED and window.started[0][1] == HERO


def test_a_run_still_logging_another_character_in_holds_the_account(monkeypatch: pytest.MonkeyPatch) -> None:
    # two schedules due at the same minute: the first one's game shows nobody yet
    window = Window((1, None), (2, None), runs={1: run_of(BOB)})
    held_by(window, monkeypatch, "Bob - S1")


@pytest.mark.parametrize("field,value", [
    ("carry_queue", [(BOB, None, ("plan", "Farm"), 0.0)]),      # a lost run waiting to carry on
    ("carry_closing", {BOB}),                                   # ... or its game being closed
    ("chain_state", SimpleNamespace(current=SimpleNamespace(profile=BOB))),   # between two rows of a chain
    ("transfer_job", SimpleNamespace(character=BOB)),
])
def test_a_character_about_to_be_logged_in_holds_the_account(monkeypatch: pytest.MonkeyPatch, field: str,
                                                             value: Any) -> None:
    window = Window((2, None))
    setattr(window, field, value)
    held_by(window, monkeypatch, "Bob - S1")


@pytest.mark.parametrize("field,value", [
    ("chain_state", SimpleNamespace(current=None)),             # a chain before its first row
    ("transfer_job", SimpleNamespace(character="")),            # a transfer before its first half
    ("carry_queue", []),
])
def test_an_empty_chain_or_transfer_holds_nothing(monkeypatch: pytest.MonkeyPatch, field: str, value: Any) -> None:
    window = Window((2, None))
    setattr(window, field, value)
    assert due(monkeypatch, window)[0] == schedule.STARTED


def test_a_character_logged_out_for_a_while_keeps_its_account(monkeypatch: pytest.MonkeyPatch) -> None:
    def waits(_frame: Any) -> dict[int, str]:
        return {1: BOB}
    monkeypatch.setattr(scheduling, "waiting_games", waits)
    monkeypatch.setattr(runs_part, "waiting_games", waits)
    held_by(Window((1, None), (2, None)), monkeypatch, "Bob - S1")


def test_the_character_s_own_login_under_way_is_not_doubled(monkeypatch: pytest.MonkeyPatch) -> None:
    window = Window((1, None), (2, None), runs={1: run_of(HERO)})
    outcome, why = due(monkeypatch, window)
    assert outcome == schedule.WAIT and "busy with Caves" in why and window.opened == []


def test_a_character_already_in_its_game_needs_no_login(monkeypatch: pytest.MonkeyPatch) -> None:
    # (two characters of one account can't both be in: whatever says so, no login comes of this schedule)
    window = Window((1, HERO), (2, BOB), live={1: SHARED, 2: SHARED})
    assert due(monkeypatch, window)[0] == schedule.STARTED and window.started == [(1, HERO)]


def test_the_history_says_skipped_and_why_when_the_account_stays_busy(monkeypatch: pytest.MonkeyPatch,
                                                                      tmp_path: Path) -> None:
    window = Window((1, BOB), (2, None), live={1: SHARED})
    answers(monkeypatch, window)
    made = schedule.Scheduler(str(tmp_path / "schedules.json"))
    row = made.add({"item": "plan:Farm", "character": "Hero - S1", "repeat": schedule.DAILY, "time": "06:30",
                    "days": [], "date": "", "enabled": True}, NOW - dt.timedelta(days=1))
    row["character"] = HERO

    def start(s: schedule.Schedule, when: dt.datetime) -> tuple[str, str]:
        return scheduling.SchedulingMixin.start_scheduled(window, s, when)  # type: ignore[arg-type]
    told = made.tick(NOW, start)
    assert "is waiting: Bob - S1 is using the same account" in told[0][1]
    assert made.tick(NOW + dt.timedelta(minutes=5), start) == []      # said once
    made.tick(NOW + dt.timedelta(minutes=16), start)
    assert [h["outcome"] for h in row["history"]] == ["skipped"]
    assert row["history"][0]["detail"] == "Bob - S1 is using the same account"
    assert window.started == []


# ---------------------------------------------------------------- one account, two servers
def test_a_character_of_the_account_on_the_other_server_holds_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    window = Window((1, EVE), (2, None), live={1: SHARED}, servers={1: "S2"})
    assert due(monkeypatch, window)[0] == schedule.STARTED and window.started[0][1] == HERO


def test_one_about_to_be_logged_in_on_the_other_server_holds_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    window = Window((2, None), runs={3: run_of(EVE)})
    window.carry_queue = [(EVE, None, ("plan", "Farm"), 0.0)]  # type: ignore[attr-defined]
    assert due(monkeypatch, window)[0] == schedule.STARTED


def test_the_server_the_game_says_counts_over_its_character_s(monkeypatch: pytest.MonkeyPatch) -> None:
    window = Window((1, DAN), (2, None), live={1: SHARED}, servers={1: "S2"})
    assert due(monkeypatch, window)[0] == schedule.STARTED


@pytest.mark.parametrize("other", [settings.character_profile("Finn", 12), "Finn"])
def test_a_server_not_known_counts_as_the_same_one(monkeypatch: pytest.MonkeyPatch, other: str) -> None:
    ACCOUNTS[other] = SHARED
    try:
        held_by(Window((1, other), (2, None)), monkeypatch, settings.profile_display(other))
    finally:
        del ACCOUNTS[other]


def test_a_scheduled_character_whose_server_is_not_known_waits_as_before(monkeypatch: pytest.MonkeyPatch) -> None:
    hero = settings.character_profile("Hero", 7)            # an old profile with no server
    ACCOUNTS[hero] = SHARED
    try:
        window = Window((1, EVE), (2, None), live={1: SHARED}, servers={1: "S2"})
        outcome, why = due(monkeypatch, window, hero)
        assert outcome == schedule.WAIT and why == "Eve - S2 is using the same account"
    finally:
        del ACCOUNTS[hero]
