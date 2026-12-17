"""Help, Prepare a report (report.py): one zip with the chosen days' logs and the agent's own, the
profiles, plans and settings, e-mail addresses hidden, the agent's port files never in it."""
from __future__ import annotations

import gzip
import os
import time
import zipfile
from collections.abc import Callable
from typing import TYPE_CHECKING

import pytest

from unclefarmer import paths, report

if TYPE_CHECKING:
    import wx

NOW = time.mktime(time.strptime("2026-11-29 18:00", "%Y-%m-%d %H:%M"))
DAY = 86400


def put(path: str, text: str, when: float = NOW) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    os.utime(path, (when, when))
    return path


@pytest.fixture
def app(tmp_path: object, monkeypatch: pytest.MonkeyPatch) -> str:
    root = str(tmp_path)
    monkeypatch.setattr(paths, "AGENT_RUN", os.path.join(root, "agent", "run"))
    monkeypatch.setattr(paths, "SETTINGS", os.path.join(root, "settings.json"))
    logs = paths.LOGS
    put(os.path.join(logs, "2026-11-29.log"), "18:00  Hero: farming, account hero.player@example.com\n")
    put(os.path.join(logs, "field-2026-11-29.jsonl"), '{"kind":"cast"}\n')
    put(os.path.join(logs, "2026-11-28.log"), "yesterday\n", NOW - DAY)
    put(os.path.join(logs, "2026-11-20.log"), "long ago\n", NOW - 9 * DAY)
    put(os.path.join(logs, "bootup.log"), "BEGIN startup\n")
    put(os.path.join(logs, "app", "teardown.log"), "END shutdown\n")
    put(os.path.join(logs, "updater", "updater.log"), "update completed\n")
    put(os.path.join(logs, "chars", "s1", "elf", "1", "Hero.log.1"), "hero@example.com\n")
    put(os.path.join(logs, "chars", "s1", "elf", "1", "Hero.log"), "gathering\n")
    put(os.path.join(logs, "chars", "s2", "hunter", "1", "Hero.log"), "old run\n", NOW - 9 * DAY)
    run = paths.AGENT_RUN
    put(os.path.join(run, "agent.111.log"), "today's game, login bob@mail.example.org\n")
    put(os.path.join(run, "agent.222.log"), "an old game\n", NOW - 9 * DAY)
    put(os.path.join(run, "agent.111.port"), "17311 111 secret")
    os.makedirs(os.path.join(run, "archive"), exist_ok=True)
    gz = os.path.join(run, "archive", "agent.111.20261129-100000.log.gz")
    with gzip.open(gz, "wb") as f:
        f.write(b"rolled over, hero.player@example.com\n")
    os.utime(gz, (NOW, NOW))
    put(os.path.join(paths.PROFILES, "Hero--S1--1.json"), '{"login_email": "hero.player@example.com"}')
    put(os.path.join(paths.PROFILES, "_transfer_settings.json"), '{"accounts": "x"}')
    put(os.path.join(paths.PROFILES, "_learned_ids.json"), "{}")
    put(os.path.join(paths.PLANS, "Mermaid.json"), "{}")
    put(paths.SETTINGS, "{}")
    return root


def zipped(app: str, days: int) -> tuple[zipfile.ZipFile, int, list[str]]:
    target = os.path.join(app, "out.zip")
    count, skipped = report.build(target, days, version="1.2.3-dev.9", now=NOW)
    return zipfile.ZipFile(target), count, skipped


def test_today_s_report_has_both_folders_and_nothing_secret(app: str) -> None:
    z, count, skipped = zipped(app, 1)
    names = set(z.namelist())
    assert {"logs/2026-11-29.log", "logs/field-2026-11-29.jsonl", "logs/bootup.log", "agent/agent.111.log",
            "agent/archive/agent.111.20261129-100000.log", "profiles/Hero--S1--1.json", "plans/Mermaid.json",
            "settings.json", "README.txt"} <= names
    assert {"logs/app/teardown.log", "logs/updater/updater.log", "logs/chars/s1/elf/1/Hero.log",
            "logs/chars/s1/elf/1/Hero.log.1"} <= names
    assert "logs/chars/s2/hunter/1/Hero.log" not in names
    assert "logs/2026-11-28.log" not in names                       # not asked for
    assert "agent/agent.222.log" not in names                       # a game of another day
    assert not any(n.endswith(".port") for n in names)              # the agent's secret
    assert not any("_transfer_settings" in n or "_learned" in n for n in names)
    assert count == len(names) - 1 and skipped == []


def test_e_mail_addresses_are_hidden_everywhere(app: str) -> None:
    z, _count, _skipped = zipped(app, 1)
    for name in z.namelist():
        text = z.read(name).decode("utf-8")
        assert "@" not in text.replace(report.MASK, ""), name
    assert report.MASK in z.read("profiles/Hero--S1--1.json").decode("utf-8")
    assert "rolled over, <email>" in z.read("agent/archive/agent.111.20261129-100000.log").decode("utf-8")


def test_the_last_three_days(app: str) -> None:
    z, _count, _skipped = zipped(app, 3)
    names = set(z.namelist())
    assert "logs/2026-11-28.log" in names and "logs/2026-11-20.log" not in names
    assert "days: 2026-11-29, 2026-11-28, 2026-11-27" in z.read("README.txt").decode("utf-8")


def test_a_file_that_can_t_be_read_is_listed_not_fatal(app: str) -> None:
    def read(path: str) -> tuple[str, bytes]:
        if path.endswith("bootup.log"):
            raise PermissionError("locked")
        return report._read(path)  # pyright: ignore[reportPrivateUsage]
    target = os.path.join(app, "out.zip")
    count, skipped = report.build(target, 1, now=NOW, read=read)
    assert skipped == ["logs/bootup.log"] and count > 0
    assert "logs/bootup.log" in zipfile.ZipFile(target).read("README.txt").decode("utf-8")


def test_a_broken_archive_is_skipped(app: str) -> None:
    put(os.path.join(paths.AGENT_RUN, "archive", "agent.111.20261129-110000.log.gz"), "not gzip")
    _z, _count, skipped = zipped(app, 1)
    assert skipped == ["agent/archive/agent.111.20261129-110000.log.gz"]


def test_no_folders_at_all_still_gives_a_readme(tmp_path: object, monkeypatch: pytest.MonkeyPatch) -> None:
    root = str(tmp_path)
    for name in ("LOGS", "PROFILES", "PLANS", "SCRIPTS", "AGENT_RUN"):
        monkeypatch.setattr(paths, name, os.path.join(root, "missing", name))
    monkeypatch.setattr(paths, "SETTINGS", os.path.join(root, "missing", "settings.json"))
    target = os.path.join(root, "out.zip")
    assert report.build(target, 7, now=NOW) == (0, [])
    assert zipfile.ZipFile(target).namelist() == ["README.txt"]


def test_a_zip_that_can_t_be_written_raises_and_leaves_nothing(app: str) -> None:
    target = os.path.join(app, "no such folder", "out.zip")
    with pytest.raises(OSError):
        report.build(target, 1, now=NOW)
    assert not os.path.exists(target) and not os.path.exists(target + ".part")


def test_a_zip_that_fails_halfway_leaves_the_old_report_alone(app: str, monkeypatch: pytest.MonkeyPatch) -> None:
    target = put(os.path.join(app, "out.zip"), "an older report")

    def full(self: zipfile.ZipFile, name: str, data: object) -> None:
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(zipfile.ZipFile, "writestr", full)
    with pytest.raises(OSError):
        report.build(target, 1, now=NOW)
    with open(target, encoding="utf-8") as f:
        assert f.read() == "an older report"
    assert not os.path.exists(target + ".part")


def test_any_failure_reading_a_file_only_leaves_that_file_out(app: str) -> None:
    def read(path: str) -> tuple[str, bytes]:
        if path.endswith("bootup.log"):
            raise MemoryError("too big")
        return report._read(path)  # pyright: ignore[reportPrivateUsage]
    target = os.path.join(app, "out.zip")
    _count, skipped = report.build(target, 1, now=NOW, read=read)
    assert skipped == ["logs/bootup.log"]


def test_a_damaged_archive_inside_a_good_gzip_header_is_left_out(app: str) -> None:
    good = gzip.compress(b"x" * 5000)
    bad = good[:20] + bytes(b ^ 0xFF for b in good[20:40]) + good[40:]
    path = os.path.join(paths.AGENT_RUN, "archive", "agent.111.20261129-120000.log.gz")
    with open(path, "wb") as f:
        f.write(bad)
    os.utime(path, (NOW, NOW))
    _z, _count, skipped = zipped(app, 1)
    assert "agent/archive/agent.111.20261129-120000.log.gz" in skipped


def test_rolled_over_parts_of_a_busy_day_come_too(app: str) -> None:
    put(os.path.join(paths.LOGS, "2026-11-29.log.1"), "this morning\n")
    put(os.path.join(paths.LOGS, "field-2026-11-29.jsonl.2"), "{}\n")
    put(os.path.join(paths.LOGS, "dialogs.log.1"), "menus\n")
    put(os.path.join(paths.LOGS, "dialogs.log.2"), "old menus\n", NOW - 9 * DAY)
    put(os.path.join(paths.AGENT_RUN, "archive", "agent.111.20261129-090000.log"), "not compressed yet\n")
    z, _count, _skipped = zipped(app, 1)
    names = set(z.namelist())
    assert {"logs/2026-11-29.log.1", "logs/field-2026-11-29.jsonl.2", "logs/dialogs.log.1",
            "agent/archive/agent.111.20261129-090000.log"} <= names
    assert "logs/dialogs.log.2" not in names                        # older than the days asked for


def test_any_file_of_a_profile_is_masked_and_half_saved_ones_stay_out(app: str) -> None:
    put(os.path.join(paths.PROFILES, "Hero--S1--1.json.corrupt"), '{"login_email": "hero.player@example.com"')
    put(os.path.join(paths.PROFILES, "Hero--S1--1.json.ab12.tmp"), '{"login_email": "hero')
    z, _count, _skipped = zipped(app, 1)
    assert "<email>" in z.read("profiles/Hero--S1--1.json.corrupt").decode("utf-8")
    assert "profiles/Hero--S1--1.json.ab12.tmp" not in z.namelist()


def test_what_is_masked_and_what_is_not() -> None:
    assert report.mask("login a%b.c+d@mail.example.com done") == "login <email> done"
    assert report.mask("trusted Kim@S1, version pkg@1.2.3") == "trusted Kim@S1, version pkg@1.2.3"
    assert report.mask(r"game C:\Users\Someone\Games\Mist World") == r"game C:\Users\<user>\Games\Mist World"
    assert report.mask(r'"game_folder": "C:\\Users\\Someone\\Games"') == r'"game_folder": "C:\\Users\\<user>\\Games"'


def test_a_file_too_big_is_left_out(app: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(report, "MAX_FILE", 30)
    put(os.path.join(paths.LOGS, "errors.log"), "x" * 100)
    _z, _count, skipped = zipped(app, 1)
    assert "logs/errors.log" in skipped


def test_the_days_are_calendar_days() -> None:
    import datetime
    for start in range(0, 400 * DAY, DAY // 3):            # a year and more, three times a day
        days = report.days_back(3, NOW + start)
        first = datetime.date.fromisoformat(days[0])
        assert days == [(first - datetime.timedelta(days=i)).isoformat() for i in range(3)]


def test_the_window_side_says_it_started_and_reports_any_failure(monkeypatch: pytest.MonkeyPatch, tmp_path: object) -> None:
    from unclefarmer import speech
    from unclefarmer.gui import reportdialog
    said: list[str] = []
    told: list[str] = []

    def speak(text: str, interrupt: bool = False) -> bool:
        said.append(text)
        return True

    def call_after(f: Callable[..., object], *a: object) -> None:
        f(*a)

    def tell(parent: object, text: str, title: str | None = None) -> None:
        told.append(text)
    monkeypatch.setattr(speech, "speak", speak)
    monkeypatch.setattr(reportdialog.wx, "CallAfter", call_after)
    monkeypatch.setattr(reportdialog, "error", tell)
    monkeypatch.setattr(reportdialog, "info", tell)

    def boom(*a: object, **k: object) -> tuple[int, list[str]]:
        raise RuntimeError("something odd")
    monkeypatch.setattr(report, "build", boom)
    reportdialog.start(as_window(), os.path.join(str(tmp_path), "r.zip"), 1)
    wait_idle(reportdialog)
    assert said == ["Preparing the report..."]
    assert told and "something odd" in told[0]
    assert not reportdialog._busy.is_set()  # pyright: ignore[reportPrivateUsage]


def test_a_second_ask_while_one_runs_is_told_so(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.gui import reportdialog
    told: list[str] = []

    def tell(parent: object, text: str, title: str | None = None) -> None:
        told.append(text)
    monkeypatch.setattr(reportdialog, "info", tell)
    reportdialog._busy.set()  # pyright: ignore[reportPrivateUsage]
    try:
        reportdialog.prepare_report(as_window())
    finally:
        reportdialog._busy.clear()  # pyright: ignore[reportPrivateUsage]
    assert told and "already being prepared" in told[0]


class _Window:
    def __bool__(self) -> bool:
        return True


def as_window() -> "wx.Window":
    from typing import cast
    return cast("wx.Window", _Window())


def wait_idle(module: object) -> None:
    import threading
    for t in threading.enumerate():
        if t.name == "report":
            t.join(5)



@pytest.mark.parametrize("path", [
    r"C:\Users\John Smith\Downloads\x",
    r"C:\\Users\\John Smith\\x",
    r"C:\Users\O'Brien\x",
    "file:///C:/Users/John Smith/x",
    r"\\?\C:\Users\Zoe Lee\Desktop",
    r"C:\Users\Jean-Luc\x",
])
def test_a_user_name_with_a_space_or_an_apostrophe_is_masked_whole(path: str) -> None:
    masked = report.mask("opened " + path + " ok")
    for part in ("John", "Smith", "Brien", "Lee", "Zoe", "Jean", "Luc"):
        assert part not in masked
    assert "<user>" in masked


def test_masking_a_user_name_keeps_what_comes_around_it() -> None:
    assert report.mask(r"'C:\Users\Kim' and C:\Users\Kim: failed") == r"'C:\Users\<user>' and C:\Users\<user>: failed"
    assert report.mask(r"C:\Users\John Smith\Games\Mist World") == r"C:\Users\<user>\Games\Mist World"
    assert report.mask(r"in C:\Users\Kim\x and D:\Users\Lee\y") == r"in C:\Users\<user>\x and D:\Users\<user>\y"


def test_the_readme_says_what_the_report_holds() -> None:
    text = report.readme(1, "1.0", 3, [], NOW)
    assert "profiles" in text and "settings.json" in text and "trusted players" in text


def test_a_quoted_path_ending_at_the_user_folder_is_masked_whole() -> None:
    assert report.mask("""denied: 'C:\\Users\\John Smith' failed""") == "denied: 'C:\\Users\\<user>' failed"
    assert report.mask('''opened "C:\\Users\\Zoe Lee" ok''') == 'opened "C:\\Users\\<user>" ok'


def test_a_user_name_of_several_words_is_masked_whole() -> None:
    masked = report.mask(r"C:\Users\Mary Ann Van Der Berg\Desktop")
    assert masked == r"C:\Users\<user>\Desktop"


def test_a_character_log_keeps_only_the_lines_of_the_days_asked_for(app: str) -> None:
    path = os.path.join(paths.LOGS, "chars", "s1", "mage", "12", "Bob.log")
    put(path, "2026-11-23 10:00:00.000  INFO    [5] six days ago\n"
              "2026-11-29 09:00:00.000  ERROR   [5] a crash today\n"
              "    Traceback of that crash\n"
              "2026-11-28 09:00:00.000  INFO    [5] yesterday\n")
    z, _count, _skipped = zipped(app, 1)
    text = z.read("logs/chars/s1/mage/12/Bob.log").decode("utf-8")
    z.close()
    assert "a crash today" in text and "Traceback of that crash" in text
    assert "six days ago" not in text and "yesterday" not in text
    z, _count, _skipped = zipped(app, 3)
    text = z.read("logs/chars/s1/mage/12/Bob.log").decode("utf-8")
    assert "yesterday" in text and "six days ago" not in text


def test_a_line_of_an_older_day_in_a_character_log_that_has_no_date_marks_is_kept_whole(app: str) -> None:
    z, _count, _skipped = zipped(app, 1)
    assert z.read("logs/chars/s1/elf/1/Hero.log").decode("utf-8").splitlines() == ["gathering"]


def test_a_character_name_with_a_lone_surrogate_does_not_stop_the_report(app: str) -> None:
    path = os.path.join(paths.LOGS, "chars", "s1", "mage", "3", "Bad\ud800name.log")
    put(path, "2026-11-29 09:00:00.000  INFO    [5] hello\n")
    z, count, _skipped = zipped(app, 1)
    assert count > 5 and "README.txt" in z.namelist()
    assert any(n.startswith("logs/chars/s1/mage/3/Bad") for n in z.namelist())


def test_the_old_start_and_close_logs_of_a_past_version_follow_the_days_asked_for(app: str) -> None:
    put(os.path.join(paths.LOGS, "teardown.log"), "old close\n", NOW - 30 * DAY)
    put(os.path.join(paths.LOGS, "update.log"), "old update\n", NOW - 30 * DAY)
    z, _count, _skipped = zipped(app, 1)
    assert "logs/teardown.log" not in z.namelist() and "logs/update.log" not in z.namelist()
    z.close()
    put(os.path.join(paths.LOGS, "teardown.log"), "close today\n")
    z, _count, _skipped = zipped(app, 1)
    assert "logs/teardown.log" in z.namelist()


def test_the_readme_says_the_names_are_in_the_file_names_too_and_the_character_logs_are_cut() -> None:
    text = report.readme(1, "1.0", 3, [], NOW)
    assert "file names" in text and "chosen days" in text
