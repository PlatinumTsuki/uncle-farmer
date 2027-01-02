# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
"""The log files: the level, the day's file name, rotation, and the best-effort promises."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
import sys
import time

import pytest

from unclefarmer import applog
from unclefarmer import jsonio, logversion
from pathlib import Path
from collections.abc import Iterator


@pytest.fixture(autouse=True)
def fresh(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(applog, "_warned", False)
    monkeypatch.setattr(applog, "_rotate_after", {})
    monkeypatch.setattr(applog, "_versions_written", {})
    yield
    applog.configure()


def test_write_appends_to_the_days_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    applog.write("first")
    applog.write("second")
    path = tmp_path / (time.strftime("%Y-%m-%d") + ".log")
    assert path.read_text(encoding="utf-8") == logversion.header(logversion.versions()) + "first\nsecond\n"


def test_the_level_hides_lines_but_never_a_crash(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    applog.configure({"log_level": "ERROR"})
    applog.write("quiet")
    assert list(tmp_path.glob("*.log")) == []
    try:
        raise ValueError("boom")
    except ValueError:
        applog.crash("Title", "Hero")
    assert "ValueError: boom" in (tmp_path / "errors.log").read_text(encoding="utf-8")


def test_warnings_pass_a_warning_level(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    applog.configure({"log_level": "WARNING"})
    applog.write("info line")
    applog.write("warning line", "WARNING")
    text = next(tmp_path.glob("*.log")).read_text(encoding="utf-8")
    assert "warning line" in text
    assert "info line" not in text


def test_rotation_keeps_the_set_number_of_old_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    applog.configure({"log_max_mb": 0.00001, "log_backups": 2})     # about ten bytes
    for n in range(5):
        applog.write("line number %d" % n)
    base = (tmp_path / (time.strftime("%Y-%m-%d") + ".log"))
    assert base.is_file()
    assert (tmp_path / (base.name + ".1")).is_file()
    assert (tmp_path / (base.name + ".2")).is_file()
    assert not (tmp_path / (base.name + ".3")).exists()
    assert "line number 4" in base.read_text(encoding="utf-8")
    assert "line number 3" in (tmp_path / (base.name + ".1")).read_text(encoding="utf-8")
    assert base.read_text(encoding="utf-8").startswith(logversion.header(logversion.versions()))


@pytest.mark.skipif(sys.platform != "win32", reason="a file held open can't be renamed on Windows only")
def test_a_rotation_that_fails_still_writes_the_line_and_is_tried_again_later(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    applog.configure({"log_max_mb": 0.00001, "log_backups": 3})     # about ten bytes
    base = tmp_path / (time.strftime("%Y-%m-%d") + ".log")
    applog.write("first line, long enough to be rotated")
    applog.write("second line")                                     # rotates the first away
    old = tmp_path / (base.name + ".1")
    assert "first line" in old.read_text(encoding="utf-8")
    with open(base, encoding="utf-8"):                              # another program holds it: no rename
        applog.write("third line, written while the file is held")
        applog.write("fourth line, before the retry")
    assert "third line" in base.read_text(encoding="utf-8")
    assert "fourth line" in base.read_text(encoding="utf-8")
    assert not (tmp_path / (base.name + ".3")).exists()             # the failed tries pushed nothing out
    assert capsys.readouterr().err == ""                            # a failed rotation isn't a failed write
    applog.write("fifth line, still waiting for the retry")
    assert not (tmp_path / (base.name + ".3")).exists()
    monkeypatch.setattr(applog, "_rotate_after", {})               # the retry pause is over
    applog.write("sixth line, after the file was let go")
    assert "sixth line" in base.read_text(encoding="utf-8")
    assert "fifth line" in old.read_text(encoding="utf-8")
    assert "first line" in (tmp_path / (base.name + ".2")).read_text(encoding="utf-8")
    assert not (tmp_path / (base.name + ".3")).exists()


def test_a_rotation_waits_its_pause_before_it_is_tried_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    applog.configure({"log_max_mb": 0.00001, "log_backups": 2})
    tried: list[str] = []
    real = os.replace

    def locked(src: str, dst: str) -> None:
        tried.append(src)
        raise PermissionError(13, "in use by another program", src)
    monkeypatch.setattr(applog.os, "replace", locked)
    clock = [100.0]
    monkeypatch.setattr(applog.time, "monotonic", lambda: clock[0])
    base = tmp_path / (time.strftime("%Y-%m-%d") + ".log")
    applog.write("first line, long enough to be rotated")
    applog.write("second line")
    applog.write("third line")
    assert len(tried) == 1                                          # once, then the pause
    assert base.read_text(encoding="utf-8").count("line") == 3
    clock[0] += applog.ROTATE_RETRY
    monkeypatch.setattr(applog.os, "replace", real)
    applog.write("fourth line")
    assert "third line" in (tmp_path / (base.name + ".1")).read_text(encoding="utf-8")
    assert base.read_text(encoding="utf-8") == logversion.header(logversion.versions()) + "fourth line\n"


def test_no_rotation_when_the_size_is_zero(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    applog.configure({"log_max_mb": 0, "log_backups": 2})
    for n in range(50):
        applog.write("x" * 100 + str(n))
    assert len(list(tmp_path.glob("*.log*"))) == 1


def test_bad_settings_fall_back_to_the_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    applog.configure({"log_level": "nonsense", "log_max_mb": "big", "log_backups": None})
    assert applog._level == applog.LEVELS.index(applog.DEFAULT_LEVEL)
    assert applog._max_bytes == applog.DEFAULT_MAX_MB * 1024 * 1024
    assert applog._backups == applog.DEFAULT_BACKUPS
    applog.write("still written")


def test_dialog_respects_the_level_and_returns_the_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    applog.configure({"log_level": "ERROR"})
    assert applog.dialog("ignored\n") is None
    assert not (tmp_path / "dialogs.log").exists()
    applog.configure({"log_level": "INFO"})
    assert applog.dialog("kept\n") is None
    assert (tmp_path / "dialogs.log").read_text(encoding="utf-8") == (
        logversion.header(logversion.versions()) + "kept\n"
    )
    broken = tmp_path / "broken"
    broken.write_text("not a folder", encoding="utf-8")
    monkeypatch.setattr(applog.paths, "LOGS", str(broken))
    problem = applog.dialog("lost\n")
    assert isinstance(problem, OSError)
    assert applog._warned


def test_a_broken_log_never_raises_and_warns_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    broken = tmp_path / "broken"
    broken.write_text("not a folder", encoding="utf-8")
    monkeypatch.setattr(applog.paths, "LOGS", str(broken))
    applog.write("first")
    applog.write("second")
    assert applog._warned
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        applog.crash("Title", "Hero")          # still no raise; the traceback goes to stderr
    assert not os.path.exists(broken / "errors.log")


def test_a_line_with_a_lone_surrogate_is_written_not_lost(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    applog.write("name \ud800 x")
    applog.field({"who": "a \udc00 b"})
    logs = sorted(p.name for p in tmp_path.iterdir())
    assert len(logs) == 2
    for p in tmp_path.iterdir():
        assert "\\ud" in p.read_text(encoding="utf-8")


def test_character_logs_use_separate_paths_and_never_mix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    logs = tmp_path / "logs"
    monkeypatch.setattr(applog.paths, "LOGS", str(logs))
    first = applog.character_path("S1", 1001, "Same", 3)
    second = applog.character_path("S2", 1001, "Same", 5)
    assert first and Path(first) == logs / "chars/s1/hunter/1001/Same.log"
    assert second and Path(second) == logs / "chars/s2/elf/1001/Same.log"
    applog.ensure_character(first)
    applog.ensure_character(second)
    header = logversion.header(logversion.versions())
    assert Path(first).read_text(encoding="utf-8") == header
    assert Path(second).read_text(encoding="utf-8") == header

    def activity(args: tuple[str, str]) -> None:
        path, line = args
        for number in range(40):
            applog.character(path, f"{line} {number}")

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(activity, [(first, "Hunt"), (second, "Cast")]))
    a = Path(first).read_text(encoding="utf-8").removeprefix(header).splitlines()
    b = Path(second).read_text(encoding="utf-8").removeprefix(header).splitlines()
    assert len(a) == len(b) == 40
    assert all("INFO" in line and "Hunt" in line and "Cast" not in line for line in a)
    assert all("INFO" in line and "Cast" in line and "Hunt" not in line for line in b)
    assert not list(logs.glob("*.log"))


def test_discovery_then_character_run_records_each_known_version_once(tmp_path: Path) -> None:
    path = str(tmp_path / "hero.log")
    applog.ensure_character(path)
    applog.ensure_character(path, agent=42)
    applog.ensure_character(path, agent=42)
    applog.character(path, "first run")
    applog.ensure_character(path, agent=43)
    assert Path(path).read_text(encoding="utf-8").splitlines()[:2] == [
        logversion.header(logversion.versions()).rstrip(),
        logversion.header(logversion.versions(42)).rstrip(),
    ]
    assert Path(path).read_text(encoding="utf-8").count("| Agent=42") == 1
    assert Path(path).read_text(encoding="utf-8").count("| Agent=43") == 1


def test_field_header_is_valid_jsonl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    token = applog.agent_version.set(42)
    try:
        applog.field({"who": "Hero"})
    finally:
        applog.agent_version.reset(token)
    lines = next(tmp_path.glob("*.jsonl")).read_text(encoding="utf-8").splitlines()
    assert jsonio.loads(lines[0]) == {"versions": logversion.versions(42)}
    assert jsonio.loads(lines[1])["who"] == "Hero"


def test_character_crash_preserves_traceback_and_path_is_safe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    assert applog.character_path("S1", "../outside", "Hero", "elf") is None
    assert applog.character_path("", 1001, "Hero", "elf") is None
    path = applog.character_path("S1", 1001, "../NUL", "elf")
    assert path and Path(path).parent == tmp_path / "chars/s1/elf/1001"
    applog.configure({"log_level": "ERROR"})
    applog.character(path, "quiet")
    assert not Path(path).exists()
    try:
        raise ValueError("broken")
    except ValueError:
        applog.crash("Run", "../NUL", destination=path)
    text = Path(path).read_text(encoding="utf-8")
    assert "ERROR" in text and "Traceback" in text and "ValueError: broken" in text
    assert "quiet" not in text and not (tmp_path / "errors.log").exists()


def test_a_crash_whose_character_file_cannot_be_written_goes_to_errors_log(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, allow_ignored_failures: None) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    blocker = tmp_path / "chars"
    blocker.write_text("a file where a folder should be", encoding="utf-8")
    monkeypatch.setattr(sys, "stderr", None)           # as under pythonw: nowhere to complain to
    try:
        raise ValueError("boom")
    except ValueError:
        applog.crash("a run", "Hero", destination=str(blocker / "s1" / "mage" / "1" / "Hero.log"))
    text = (tmp_path / "errors.log").read_text(encoding="utf-8")
    assert "a run (Hero)" in text and "ValueError: boom" in text


def test_a_character_line_that_cannot_be_written_is_reported_to_the_caller(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    blocker = tmp_path / "chars"
    blocker.write_text("x", encoding="utf-8")
    assert applog.character(str(blocker / "Hero.log"), "hello") is not None
    good = tmp_path / "ok" / "Hero.log"
    assert applog.character(str(good), "hello") is None
    assert "hello" in good.read_text(encoding="utf-8")


def test_a_character_line_with_a_lone_surrogate_is_written_not_lost(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    path = tmp_path / "Hero.log"
    applog.character(str(path), "hello \ud800 text")
    assert "\\ud800" in path.read_text(encoding="utf-8")


def test_a_character_name_with_a_lone_surrogate_makes_a_name_that_can_be_encoded(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(applog.paths, "LOGS", str(tmp_path))
    path = applog.character_path("S1", 3, "Bad\ud800name", 1)
    assert path is not None
    path.encode("utf-8")                 # raises on a lone surrogate half
