"""A scheduled run whose login fails is tried a few times more, one whose server doesn't answer waits for
it, and its history says error, not stopped, when it never got in."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from unclefarmer import schedule, settings
from unclefarmer.engine import runner as R
from unclefarmer.engine.botparts.base import Stopped

pytest.importorskip("wx")

from unclefarmer.gui.mainparts import scheduling  # noqa: E402

HERO = settings.character_profile("Hero", 7, "S1")
NOW = dt.datetime(2026, 1, 5, 6, 30)
DOWN = "the server doesn't answer"
FAILS = "timed out loading character"       # a failure that isn't the server's silence


class Link:
    """A game at its sign-in screen: each login ends with the next status ("ready": it is in)."""

    def __init__(self, *statuses: str, refusal: str = "", kicked: int = 0) -> None:
        self.statuses, self.refusal, self.kicked = list(statuses), refusal, kicked
        self.logins = 0
        self.world = False          # somebody in the game, whoever brought them

    def send(self, line: str) -> str:
        return {"version": "mwagent 999", "arm": "armed"}.get(line, "ok")

    def json(self, line: str) -> dict[str, Any]:
        if line.startswith("autologin "):
            self.logins += 1
            return {"ok": False, "error": self.refusal} if self.refusal else {"ok": True}
        if line == "autologinstatus":
            status = self.statuses.pop(0)
            self.world = status == "ready"
            return {"running": False, "status": status}
        if line == "kicked":
            return {"code": self.kicked}
        return {"ok": self.world, "error": "noplayer: id 0 "}

    def close(self) -> None: ...


class Kit:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, link: Link, *, scheduled: bool = True) -> None:
        self.link = link
        self.lines: list[str] = []
        self.waits: list[float] = []
        self.ours = False           # the account is played in another game of ours
        self.ends: list[str] = []
        self.run = R.Run("farm minutes=1\n", "Night", 1, self.log, self.done)
        self.run.kind = "script"
        self.run.profile = HERO
        if scheduled:
            self.run.schedule = ("s", "2026-01-05 06:30")

        def stopped(_seconds: float | None = None) -> bool:
            return self.run.stop_event.is_set()
        monkeypatch.setattr(self.run.stop_event, "wait", stopped)

        def sit(seconds: float, _wait: object, _link: object) -> bool:
            self.waits.append(seconds)
            return False
        monkeypatch.setattr(R.restarts, "sit", sit)
        monkeypatch.setattr(self.run, "_ours_has_it", lambda: self.ours)

        def saved(_name: str) -> dict[str, Any]:
            return dict(settings.PROFILE_DEFAULTS, login_email="hero@example.com")
        monkeypatch.setattr(settings, "load_profile", saved)
        self.stop_at: dt.datetime | None = None     # the day's stop (none, so no test depends on the hour)

        def day(_app: object) -> tuple[dt.datetime | None, str | None]:
            return self.stop_at, None
        monkeypatch.setattr(R.daily, "plan", day)

    def log(self, line: str, speak: bool, run: object) -> None:
        self.lines.append(line)

    def done(self, reason: str, run: object) -> None:
        self.ends.append(reason)

    def login(self) -> None:
        self.run._login_saved_character(self.link, R.AGENT_STATE + 100)    # type: ignore[arg-type]


def test_it_is_tried_again_one_three_and_five_minutes_later(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = Kit(monkeypatch, Link(FAILS, "character selection could not start", FAILS, "ready"))
    kit.login()
    assert kit.link.logins == 4 and kit.waits == [60.0, 180.0, 300.0]
    assert any(FAILS in line and "in 1 min" in line for line in kit.lines)


def test_after_the_last_try_it_gives_up_with_why(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = Kit(monkeypatch, Link(*[FAILS] * 9))
    with pytest.raises(Stopped, match=FAILS):
        kit.login()
    assert kit.link.logins == 4 and sum(kit.waits) == 540


def test_a_start_by_hand_is_told_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = Kit(monkeypatch, Link(DOWN), scheduled=False)
    with pytest.raises(Stopped):
        kit.login()
    assert kit.link.logins == 1 and kit.waits == []


@pytest.mark.parametrize("link", [
    Link("character is not in the account picker"),
    Link(refusal="this is not a saved account"),
    Link(refusal="invalid saved account"),
    Link("the server ended the login (reason -6)", kicked=-6),      # the saved password is refused
    Link("timed out waiting for character picker", kicked=-9),      # banned
])
def test_what_no_try_gets_past_isnt_tried_again(monkeypatch: pytest.MonkeyPatch, link: Link) -> None:
    link.logins = 0
    kit = Kit(monkeypatch, link)
    with pytest.raises(Stopped):
        kit.login()
    assert kit.link.logins == 1 and kit.waits == []


def test_a_character_with_no_saved_account_isnt_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = Kit(monkeypatch, Link())

    def none(_name: str) -> dict[str, Any]:
        return dict(settings.PROFILE_DEFAULTS)
    monkeypatch.setattr(settings, "load_profile", none)
    with pytest.raises(Stopped, match="no saved account"):
        kit.login()
    assert kit.link.logins == 0 and kit.waits == []


def test_a_character_in_by_now_isnt_logged_in_a_second_time(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = Kit(monkeypatch, Link("timed out loading character"))     # the world came a little later

    def sit(_seconds: float, _wait: object, _link: object) -> bool:
        kit.link.world = True
        return False
    monkeypatch.setattr(R.restarts, "sit", sit)
    kit.login()
    assert kit.link.logins == 1


def test_an_account_taken_meanwhile_by_another_of_our_games_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = Kit(monkeypatch, Link(FAILS))
    kit.ours = True             # logged in by hand in another game between the two tries
    with pytest.raises(Stopped, match="another game on this PC"):
        kit.login()
    assert kit.link.logins == 1 and len(kit.waits) == 3


def test_the_player_s_own_login_under_way_costs_no_try(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = Kit(monkeypatch, Link(*["a login by hand is under way"] * 3, FAILS, FAILS, FAILS, "ready"))
    kit.login()
    assert kit.waits == [10.0, 10.0, 10.0, 60.0, 180.0, 300.0]


@pytest.mark.parametrize("seconds,logins", [(30, 1), (120, 2), (3600, 4)])
def test_no_try_is_made_after_the_day_s_stop(monkeypatch: pytest.MonkeyPatch, seconds: int, logins: int) -> None:
    """A schedule due a little before the stop: a try the stop would come before is left out, as the run
    would log in and have nothing left to farm."""
    kit = Kit(monkeypatch, Link(*[FAILS] * 9))
    kit.stop_at = dt.datetime.now() + dt.timedelta(seconds=seconds)
    with pytest.raises(Stopped, match=FAILS):
        kit.login()
    assert kit.link.logins == logins and len(kit.waits) == logins - 1


def test_a_run_that_farms_nothing_is_tried_again_across_the_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = Kit(monkeypatch, Link(FAILS, "ready"))
    kit.run.text = "wait 1\n"
    kit.stop_at = dt.datetime.now() + dt.timedelta(seconds=30)
    kit.login()
    assert kit.link.logins == 2


def history(tmp_path: Path, kit: Kit) -> list[str]:
    made = schedule.Scheduler(str(tmp_path / "schedules.json"))
    row = made.add({"item": "script:Night", "character": "Hero", "repeat": schedule.DAILY, "time": "06:30",
                    "days": [], "date": "", "enabled": True}, NOW)
    kit.run.schedule = (row["id"], "2026-01-05 06:30")
    window: Any = SimpleNamespace(scheduler=made, now=lambda: NOW)
    scheduling.SchedulingMixin.schedule_ended(window, kit.run, kit.ends[0])
    return [h["outcome"] for h in row["history"]]


def whole(monkeypatch: pytest.MonkeyPatch, kit: Kit, blocked: str | None = None) -> None:
    """The whole run, on a day with no stop (blocked: the day's farming over until then)."""
    def day(_app: object) -> tuple[None, str | None]:
        return None, blocked

    def link(**_kw: object) -> Link:
        return kit.link
    monkeypatch.setattr(R.daily, "plan", day)
    monkeypatch.setattr(R, "AgentLink", link)
    kit.run.run()


def test_a_scheduled_run_that_never_got_in_is_an_error_in_the_history(monkeypatch: pytest.MonkeyPatch,
                                                                     tmp_path: Path) -> None:
    kit = Kit(monkeypatch, Link(*[FAILS] * 4))
    whole(monkeypatch, kit)
    assert kit.link.logins == 4 and kit.run.failed and kit.ends == [FAILS]
    assert history(tmp_path, kit) == [schedule.FAILED]


def test_stop_during_the_wait_ends_the_tries_and_is_no_error(monkeypatch: pytest.MonkeyPatch,
                                                             tmp_path: Path) -> None:
    kit = Kit(monkeypatch, Link(DOWN))

    def stop(_seconds: float, _wait: object, _link: object) -> bool:
        kit.run.stop()
        return True
    monkeypatch.setattr(R.restarts, "sit", stop)
    whole(monkeypatch, kit)
    assert kit.link.logins == 1 and not kit.run.failed and kit.ends == ["stopped by you"]
    assert history(tmp_path, kit) == ["stopped"]


def test_a_scheduled_run_refused_for_the_day_is_no_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    kit = Kit(monkeypatch, Link())
    whole(monkeypatch, kit, blocked="06:00")
    assert kit.link.logins == 0 and not kit.run.failed
    assert history(tmp_path, kit) == ["stopped"]


# ---------------------------------------------------------------- a server that doesn't answer
def clocked(monkeypatch: pytest.MonkeyPatch, kit: Kit) -> list[float]:
    """The waits move the time on, from a morning with no day's stop in sight."""
    now = [NOW.timestamp()]
    monkeypatch.setattr(R.time, "time", lambda: now[0])

    def sit(seconds: float, _wait: object, _link: object) -> bool:
        kit.waits.append(seconds)
        now[0] += seconds
        return False
    monkeypatch.setattr(R.restarts, "sit", sit)
    return now


def spoken(kit: Kit) -> list[str]:
    said: list[str] = []

    def log(line: str, speak: bool, run: object) -> None:
        kit.lines.append(line)
        if speak:
            said.append(line)
    kit.run.on_log = log
    return said


def test_a_server_that_doesnt_answer_is_waited_for_and_said(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = Kit(monkeypatch, Link(*[DOWN] * 40, "ready"))
    clocked(monkeypatch, kit)
    said = spoken(kit)
    kit.login()
    assert kit.link.logins == 41 and kit.waits[0] == 10 and kit.waits[-1] == 60     # no three tries only
    assert [x for x in said if "waiting for it to come back" in x]
    assert "the server is back after 15 minutes: going on" in said[-1]
    assert kit.run.server_waited == sum(kit.waits)


def test_it_gives_up_after_six_hours_and_the_history_says_error(monkeypatch: pytest.MonkeyPatch,
                                                                tmp_path: Path) -> None:
    kit = Kit(monkeypatch, Link(*[DOWN] * 900))
    clocked(monkeypatch, kit)
    whole(monkeypatch, kit)
    assert kit.run.failed and kit.ends == ["the server didn't come back in 6 hours"]
    assert R.restarts.Outage.MOST <= sum(kit.waits) < R.restarts.Outage.MOST + 600
    assert kit.run.server_waited == sum(kit.waits)                 # the history says it waited, got in or not
    assert history(tmp_path, kit) == [schedule.FAILED]


def test_the_day_s_stop_ends_the_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = Kit(monkeypatch, Link(*[DOWN] * 900))
    clocked(monkeypatch, kit)
    kit.stop_at = NOW + dt.timedelta(hours=1)
    with pytest.raises(Stopped, match="the day's farming is over"):
        kit.login()
    assert sum(kit.waits) < 3600


def test_a_stop_passed_while_a_try_was_under_way_is_no_new_day(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = Kit(monkeypatch, Link(*[DOWN] * 900))
    now = clocked(monkeypatch, kit)
    first = NOW + dt.timedelta(seconds=100)
    kit.stop_at = first
    real = kit.link.json

    def slow(line: str) -> dict[str, Any]:
        if line == "autologinstatus" and len(kit.waits) == 3:
            now[0] += 120.0                    # this try ends after the stop...
            kit.stop_at = first + dt.timedelta(days=1)    # ... and the next one to come is tomorrow's
        return real(line)
    monkeypatch.setattr(kit.link, "json", slow)
    with pytest.raises(Stopped, match="the day's farming is over"):
        kit.login()
    assert kit.link.logins == 4


def test_a_run_that_farms_nothing_waits_past_the_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = Kit(monkeypatch, Link(*[DOWN] * 20, "ready"))
    clocked(monkeypatch, kit)
    kit.run.text = "wait 1\n"
    kit.stop_at = NOW + dt.timedelta(seconds=30)
    kit.login()
    assert kit.link.logins == 21


def test_back_with_the_login_failing_the_few_tries_follow(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = Kit(monkeypatch, Link(*[DOWN] * 60, *[FAILS] * 900))
    clocked(monkeypatch, kit)
    with pytest.raises(Stopped, match=FAILS):
        kit.login()
    assert kit.waits[-3:] == [60.0, 180.0, 300.0] and kit.link.logins < 70


def test_what_no_try_gets_past_ends_the_wait_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = Kit(monkeypatch, Link(DOWN, "character is not in the account picker", "ready"))
    clocked(monkeypatch, kit)
    with pytest.raises(Stopped, match="not in the account picker"):
        kit.login()
    assert kit.link.logins == 2 and kit.waits == [10.0]


def test_the_server_can_go_away_after_a_first_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = Kit(monkeypatch, Link(FAILS, *[DOWN] * 10, "ready"))
    clocked(monkeypatch, kit)
    kit.login()
    assert kit.link.logins == 12 and kit.waits[:2] == [60.0, 10.0]


def test_a_character_in_by_now_ends_the_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = Kit(monkeypatch, Link(DOWN))
    now = clocked(monkeypatch, kit)

    def sit(seconds: float, _wait: object, _link: object) -> bool:
        now[0] += 600.0
        kit.link.world = True                   # logged in by the player meanwhile
        return False
    monkeypatch.setattr(R.restarts, "sit", sit)
    said = spoken(kit)
    kit.login()
    assert kit.link.logins == 1 and "the server is back after 10 minutes: going on" in said[-1]


def test_stop_ends_the_wait_for_the_server(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    kit = Kit(monkeypatch, Link(*[DOWN] * 9))
    clocked(monkeypatch, kit)

    def stop(seconds: float, _wait: object, _link: object) -> bool:
        if kit.link.logins < 3:
            return False
        kit.run.stop()
        return True
    monkeypatch.setattr(R.restarts, "sit", stop)
    whole(monkeypatch, kit)
    assert kit.ends == ["stopped by you"] and not kit.run.failed and kit.link.logins == 3
    assert history(tmp_path, kit) == ["stopped"]


def test_the_history_says_how_long_it_waited(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    kit = Kit(monkeypatch, Link())
    made = schedule.Scheduler(str(tmp_path / "schedules.json"))
    row = made.add({"item": "script:Night", "character": "Hero", "repeat": schedule.DAILY, "time": "06:30",
                    "days": [], "date": "", "enabled": True}, NOW)
    kit.run.schedule = (row["id"], "2026-01-05 06:30")
    kit.run.server_waited, kit.run.ended_by_itself = 2520.0, True
    window: Any = SimpleNamespace(scheduler=made, now=lambda: NOW)
    scheduling.SchedulingMixin.schedule_ended(window, kit.run, "finished")
    assert [(h["outcome"], h["detail"]) for h in row["history"]] == [
        ("finished", "finished; waited 42 min for the server")]
