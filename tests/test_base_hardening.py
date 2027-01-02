# pyright: reportPrivateUsage=false
# White-box tests: they reach into module state (leading-underscore names) the way test_applog does.
"""The small foundations (logs, trusted players, times, the day's reset, file locks, the self-test,
the agent link, the keys) when they are given values nobody expected: they carry on or say it plainly,
they don't raise from deep inside a fight or a start."""

from __future__ import annotations

import ctypes
import datetime as dt
import json
import os
import sys
import time
import types
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from conftest import Clock
from test_ask_vitals import AskLink
from test_health import H
from test_link import Sock, patch, port_file

from unclefarmer import applog, daily, errors, filelock, link, paths, schedule, selftest, settings, trust
from unclefarmer.engine.botparts import keys as botkeys
from unclefarmer.engine.botparts.base import note_failure
from unclefarmer.engine.botparts.keys import KeysMixin


@pytest.fixture(autouse=True)
def fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog, "_warned", False)
    monkeypatch.setattr(errors, "_noted", set[tuple[str, str]](), raising=False)


# ---------------------------------------------------------------- log settings that are not numbers
@pytest.mark.parametrize("mb", [float("nan"), float("inf"), float("-inf"), "nan", "inf"])
def test_a_size_that_is_not_a_finite_number_is_the_default(mb: object) -> None:
    applog.configure({"log_max_mb": mb})
    assert applog._max_bytes == applog.DEFAULT_MAX_MB * 1024 * 1024
    applog.configure()


@pytest.mark.parametrize("kept", [float("nan"), float("inf"), float("-inf"), "nan", "inf"])
def test_a_count_that_is_not_a_finite_number_is_the_default(kept: object) -> None:
    applog.configure({"log_backups": kept})
    assert applog._backups == applog.DEFAULT_BACKUPS
    applog.configure()


@pytest.mark.parametrize("value, mb, kept", [(float("nan"), 5, 5), (float("inf"), 5, 5), (None, 5, 5), (0, 0, 1),
                                              (20, 20, 20), ("7", 7, 7), (5000, 1000, 50), (-3, 0, 1)])
def test_the_settings_window_shows_what_the_log_uses(value: object, mb: int, kept: int) -> None:
    assert applog.shown_megabytes(value) == mb
    assert applog.shown_backups(value) == kept


def test_a_size_of_hundreds_of_digits_is_the_default() -> None:
    # an integer that no float can hold: json reads it, and the settings model accepts any integer
    applog.configure({"log_max_mb": 10 ** 400, "log_backups": 10 ** 400})
    assert applog._max_bytes == applog.DEFAULT_MAX_MB * 1024 * 1024 and applog._backups == 50
    assert applog.shown_megabytes(10 ** 400) == applog.DEFAULT_MAX_MB
    applog.configure()


@pytest.mark.parametrize("body", [
    '{"log_max_mb": NaN, "log_backups": Infinity}',
    '{"log_max_mb": "nan", "log_backups": -Infinity}',
    '{"log_max_mb": 1' + "0" * 400 + ', "log_backups": 1' + "0" * 400 + "}"])
def test_a_settings_file_with_odd_log_numbers_still_starts(body: str) -> None:
    Path(paths.SETTINGS).write_text(body, encoding="utf-8")
    config = settings.load_app()                  # (the settings model already puts back NaN and the like)
    applog.configure(config)
    assert applog.shown_megabytes(config["log_max_mb"]) in range(0, 1001)
    applog.configure()


# ---------------------------------------------------------------- the field log
def test_a_field_record_with_nan_is_valid_json_and_one_with_a_set_is_still_written(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    applog.field({"a": float("nan"), "ids": {1}})
    (path,) = tmp_path.glob("field-*.jsonl")
    metadata, row = [json.loads(line, parse_constant=lambda c: pytest.fail("not JSON: " + c))
                     for line in path.read_text(encoding="utf-8").splitlines()]
    assert "versions" in metadata
    assert row["a"] is None and row["ids"] == "{1}"


def test_a_field_record_that_cannot_be_written_says_so_once_and_never_raises(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    loop: dict[str, Any] = {}
    loop["me"] = loop
    applog.field(loop)
    assert applog._warned
    assert not list(tmp_path.glob("field-*.jsonl"))


def test_a_field_record_that_is_too_deep_or_cannot_say_what_it_is_never_raises(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    deep: dict[str, Any] = {}
    cur = deep
    for _ in range(20000):
        cur["x"] = {}
        cur = cur["x"]

    class Mute:
        def __str__(self) -> str:
            raise AttributeError("no text")
    applog.field({"deep": deep})          # (a note that can't be written is dropped: it must not raise)
    applog.field({"odd": Mute()})
    applog.field({"fine": 1})
    (path,) = tmp_path.glob("field-*.jsonl")
    assert '"fine":1' in path.read_text(encoding="utf-8")


# ---------------------------------------------------------------- trusted players
@pytest.mark.parametrize("entry", ["²", "①", "²³", "9" * 5000])
def test_digits_int_cannot_read_are_a_name_not_an_id(entry: str) -> None:
    t = trust.Trusted([entry, "2001"])
    assert t.ids == {2001} and t.names == {entry.lower()}


def test_an_id_stays_an_id() -> None:
    assert trust.Trusted(["007", "123456789012345678"]).ids == {7, 123456789012345678}


# ---------------------------------------------------------------- times of a schedule
@pytest.mark.parametrize("text", ["²:30", "6:①", "9" * 5000 + ":30", "٦:x"])
def test_a_time_with_odd_digits_gets_the_plain_message(text: str) -> None:
    with pytest.raises(ValueError, match="hours:minutes"):
        schedule.parse_time(text)


def test_arabic_digits_are_still_a_time() -> None:
    assert schedule.parse_time("٦:٣٠") == (6, 30)


# ---------------------------------------------------------------- the reset across a clock change
def _use_zone(rule: str | None) -> None:
    """The computer's own time zone, as datetime.astimezone() reads it (not the fixed offsets the tests
    pass): TZ for the C library, told to look again (time.tzset, or the Windows runtime's _tzset)."""
    if rule is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = rule
    tzset = getattr(time, "tzset", None)           # (not on Windows, where the C runtime is told instead)
    if tzset:
        tzset()
    elif sys.platform == "win32":
        os.putenv("TZ", rule or "")
        ctypes.CDLL("ucrtbase")._tzset()


@pytest.fixture
def new_york() -> Iterator[None]:
    """US Eastern time with summer time (the C library's own rule), put back afterwards."""
    old = os.environ.get("TZ")
    _use_zone("EST5EDT")
    try:
        if dt.datetime(2026, 3, 9, tzinfo=dt.timezone.utc).astimezone().utcoffset() != dt.timedelta(hours=-4):
            pytest.skip("this computer's C library has no zone rule to set")
        yield
    finally:
        _use_zone(old)


def _now_is(monkeypatch: pytest.MonkeyPatch, moment: dt.datetime) -> None:
    """daily's own clock reading, pinned (the zone is the computer's: new_york)."""
    class Pinned(dt.datetime):
        @classmethod
        def now(cls, tz: dt.tzinfo | None = None) -> Pinned:      # type: ignore[override]
            return cls.fromtimestamp(moment.timestamp(), tz)
    monkeypatch.setattr(daily, "dt", types.SimpleNamespace(
        datetime=Pinned, timedelta=dt.timedelta, timezone=dt.timezone, date=dt.date))


def test_the_spring_reset_is_read_in_the_offset_of_the_reset_not_of_now(
        new_york: None, monkeypatch: pytest.MonkeyPatch) -> None:
    # The clocks go forward at 07:00 GMT on 2026-03-08. At 03:00 GMT that day it is 22:00 in winter time
    # (-5), but the reset (00:00 GMT on the 9th) falls in summer time (-4): 20:00, not 19:00.
    _now_is(monkeypatch, dt.datetime(2026, 3, 8, 3, 0, tzinfo=dt.timezone.utc))
    assert daily.reset_clock() == "20:00"
    assert daily.default_clock() == "19:50"


def test_the_autumn_reset_is_read_in_the_offset_of_the_reset_and_so_is_the_plan(
        new_york: None, monkeypatch: pytest.MonkeyPatch) -> None:
    # The clocks go back at 06:00 GMT on 2026-11-01. At 04:30 GMT it is 00:30 summer time (-4), the reset
    # (00:00 GMT on the 2nd) is 19:00 in winter time (-5): a stop 10 minutes before is 18:50, not 19:50.
    _now_is(monkeypatch, dt.datetime(2026, 11, 1, 4, 30, tzinfo=dt.timezone.utc))
    assert daily.reset_clock() == "19:00"
    assert daily.default_clock() == "18:50"
    nxt, blocked = daily.plan({"daily_stop_at": "18:50"}, dt.datetime(2026, 11, 1, 18, 55))
    assert (nxt, blocked) == (dt.datetime(2026, 11, 2, 18, 50), "19:00")


def test_a_reset_asked_for_with_its_own_timezone_keeps_that_timezone() -> None:
    zone = dt.timezone(dt.timedelta(hours=5))
    now = dt.datetime(2026, 1, 1, 12, 0, tzinfo=zone)
    assert daily.reset_local(now) == dt.datetime(2026, 1, 2, 5, 0)


# ---------------------------------------------------------------- moving a file the app holds
pytestmark_windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows file sharing")


@pytestmark_windows
def test_a_move_over_a_held_file_lets_it_go_and_holds_the_new_one(tmp_path: Path) -> None:
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text("new", encoding="utf-8")
    b.write_text("old", encoding="utf-8")
    try:
        assert filelock.acquire(str(a)) and filelock.acquire(str(b))
        filelock.move(str(a), str(b))
        assert b.read_text(encoding="utf-8") == "new" and not a.exists()
        with pytest.raises(PermissionError):         # still held: the file there is the protected one
            b.unlink()
    finally:
        filelock.release_all()


@pytestmark_windows
def test_a_failed_move_over_a_held_file_gives_both_handles_back(tmp_path: Path,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text("new", encoding="utf-8")
    b.write_text("old", encoding="utf-8")
    try:
        assert filelock.acquire(str(a)) and filelock.acquire(str(b))

        def refuse(src: str, dst: str) -> None:
            raise PermissionError("in use")
        monkeypatch.setattr(filelock.os, "replace", refuse)
        with pytest.raises(PermissionError):
            filelock.move(str(a), str(b))
        monkeypatch.undo()
        for path in (a, b):
            with pytest.raises(PermissionError):
                path.unlink()
    finally:
        filelock.release_all()


@pytestmark_windows
def test_a_move_to_a_name_the_app_does_not_protect_leaves_it_free(tmp_path: Path) -> None:
    a, aside = tmp_path / "a.json", tmp_path / "a.json.corrupt"
    a.write_text("{", encoding="utf-8")
    try:
        assert filelock.acquire(str(a))
        filelock.move(str(a), str(aside))
        aside.unlink()                               # nothing holds it: a set-aside copy stays the user's
    finally:
        filelock.release_all()


# ---------------------------------------------------------------- the self-test report
def test_the_self_test_makes_the_folder_of_its_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(selftest, "checks", lambda: [("data", lambda: "fine", True)])
    path = tmp_path / "not" / "yet" / "report.json"
    assert selftest.run(str(path)) == 0
    assert json.loads(path.read_text(encoding="utf-8"))["ok"] is True


def test_a_self_test_report_that_cannot_be_written_is_a_code_not_a_trace(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(selftest, "checks", lambda: [("data", lambda: "fine", True)])
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    assert selftest.run(str(blocker / "report.json")) == 2
    assert "can't write the report" in capsys.readouterr().err


def test_a_self_test_that_cannot_say_so_on_stderr_still_gives_the_code(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Closed:
        def write(self, text: str) -> int:
            raise ValueError("I/O operation on closed file")
    monkeypatch.setattr(selftest, "checks", lambda: [("data", lambda: "fine", True)])
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(sys, "stderr", Closed())
    assert selftest.run(str(blocker / "report.json")) == 2


# ---------------------------------------------------------------- one request, one line
def test_a_line_break_in_a_request_never_makes_a_second_request(monkeypatch: pytest.MonkeyPatch,
                                                                 tmp_path: Path) -> None:
    sock = Sock([b"ok\n", b"0\n", b"0\n"])
    patch(monkeypatch, tmp_path, sock)
    port_file(tmp_path, 1, 17311, "sec", 1000)
    a = link.AgentLink()
    assert a.send("idof Bad\nkey 1") == "0"
    assert a.send("say a\rb\r\nc") == "0"
    assert sock.sent == [b"auth sec\n", b"idof Bad key 1\n", b"say a b  c\n"]
    assert all(s.count(b"\n") == 1 for s in sock.sent)


# ---------------------------------------------------------------- a lost link is not "the agent can't"
class Lost(AskLink):
    def send(self, line: str) -> str:
        raise link.AgentError("closed")


@pytest.mark.parametrize("call", ["sheet", "vitals"])
def test_a_lost_link_while_asking_stops_the_run(call: str) -> None:
    h = H({"vitals_key": "r", "sheet_key": "`"})
    h.link = Lost()
    h.a = h.link
    h.agent_ask = h.agent_sheet = True
    with pytest.raises(link.AgentError):
        h.ask_sheet(True) if call == "sheet" else h.ask_vitals("vitals")
    assert h.agent_ask and h.agent_sheet and h.keys_pressed == []


def test_an_ordinary_failure_while_asking_still_hands_the_job_to_the_key() -> None:
    class Odd(AskLink):
        def send(self, line: str) -> str:
            raise ValueError("an old fake link")
    h = H()
    h.link = Odd()
    h.a = h.link
    assert h.ask_vitals("vitals") is False
    assert h.ask_sheet(True) is False


# ---------------------------------------------------------------- attack keys with skills by keys
class _ByKeys:
    agent_slots = False
    p: dict[str, list[str]] = {"attack_keys": ["j"]}

    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.last_attack: tuple[str, float] | None = None
        self.slept: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)

    attack_slot = KeysMixin.attack_slot
    switch_wait = KeysMixin.switch_wait


def test_the_fast_switch_wait_knows_every_game_attack_key_when_skills_go_by_keys(
        monkeypatch: pytest.MonkeyPatch, clock: Clock) -> None:
    from unclefarmer import gamekeys
    monkeypatch.setattr(gamekeys, "attack_key_list", lambda: ["j", "k", "5", "6", "7", "8", "9", "0", "-", "="])
    b = _ByKeys(clock)
    assert b.attack_slot("5") == "5"           # not in the profile, an attack key of the game
    b.switch_wait("j")
    b.switch_wait("5")                         # another attack key right after: wait out the gap
    assert b.slept and b.slept[0] > 0
    assert b.attack_slot("x") is None
    assert botkeys.game_attack_keys(b)[2] == "5"


# ---------------------------------------------------------------- failures carried on from
def test_a_failure_carried_on_from_leaves_one_line_per_kind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(errors.TESTING_ENV)
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    for _ in range(5):
        errors.carry_on(ValueError("no map"), "reading a map")
    errors.carry_on(KeyError("x"), "reading a map")
    errors.carry_on(ValueError("again"), "scanning the character")
    (path,) = tmp_path.glob("*.log")
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("Versions: ")
    assert lines[1:] == ["carried on after reading a map failed: ValueError: no map",
                     "carried on after reading a map failed: KeyError: 'x'",
                     "carried on after scanning the character failed: ValueError: again"]


def test_a_failure_carried_on_from_is_still_re_raised_in_tests() -> None:
    with pytest.raises(ValueError, match="hidden"):
        errors.carry_on(ValueError("hidden"), "somewhere")


def test_carrying_on_survives_a_log_that_cannot_be_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(errors.TESTING_ENV)
    broken = tmp_path / "broken"
    broken.write_text("not a folder", encoding="utf-8")
    monkeypatch.setattr(applog.paths, "LOGS", str(broken))
    assert errors.carry_on(ValueError("x"), "writing") is None
    assert errors.carry_on(OSError("y"), paths.LOGS) is None


def test_a_failure_the_bot_already_says_is_not_said_twice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(errors.TESTING_ENV)
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    said: list[str] = []

    class Bot:
        def log(self, text: str) -> None:
            said.append(text)
    note_failure(Bot(), "the map", ValueError("no"))
    assert len(said) == 1 and not list(tmp_path.glob("*.log"))
