"""An update Windows security stops (an antivirus: error 225; Smart App Control: 4551) says so in plain words,
and that the current version still works; any other failure says what it said before."""

from __future__ import annotations

import errno
import os
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

pytest.importorskip("wx")

from conftest import returning  # noqa: E402
from test_updater import copier_environment  # noqa: E402
from unclefarmer import updater  # noqa: E402
from unclefarmer.gui.mainparts import updates  # noqa: E402

PLAIN = "Windows security blocked the update"


def blocked(code: int) -> OSError:
    return OSError(None, "the file was blocked", "UncleFarmer.exe", code)


def wrapped(inner: BaseException) -> updater.UpdateError:
    """As the download raises it: its own words, the real error behind them."""
    try:
        try:
            raise inner
        except OSError:
            raise updater.UpdateError("the download failed")
    except updater.UpdateError as outer:
        return outer


@pytest.mark.parametrize(("error", "yes"), [
    (blocked(225), True),
    (blocked(4551), True),
    (blocked(5), False),                                        # access denied is no security block
    (wrapped(blocked(225)), True),
    (wrapped(blocked(32)), False),
    (updater.UpdateError("the download failed: [WinError 4551] blocked"), True),
    ("OSError: [WinError 225] the file holds a virus: 'x'", True),
    ("The update copier stopped unexpectedly (code 225); the update may not have been applied.", True),
    ("The update copier stopped unexpectedly (code 2251); the update may not have been applied.", False),
    ("Could not start UncleFarmer.exe (Windows/process code 225). Uncle Farmer was not started.", False),
    ("PermissionError: [WinError 5] denied", False),
    ("", False),
    (None, False),
])
def test_what_counts_as_windows_blocking(error: object, yes: bool) -> None:
    assert updater.blocked_by_security(error) is yes


def test_errors_that_name_each_other_end_the_search() -> None:
    first, second = ValueError("a"), ValueError("b")
    first.__context__, second.__context__ = second, first
    assert updater.blocked_by_security(first) is False


@pytest.mark.parametrize(("code", "says"), [(225, "security"), (4551, "security"), (1, "readiness")])
def test_a_copier_windows_blocked_keeps_the_code(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, code: int,
                                                 says: str) -> None:
    def popen(args: list[str], **_kw: object) -> Any:
        return SimpleNamespace(pid=4242, poll=lambda: code, terminate=lambda: None)
    monkeypatch.setattr(updater.subprocess, "Popen", popen)
    monkeypatch.setattr(updater.paths, "APP", str(tmp_path))
    monkeypatch.setattr(updater, "UPDATE", str(tmp_path / "update"))
    monkeypatch.setattr(updater, "NEW", str(tmp_path / "update/new"))
    src = copier_environment(monkeypatch, tmp_path, "0.3.0")
    with pytest.raises(OSError, match=says) as raised:
        updater.start_apply(str(src), "0.3.0")
    assert updater.blocked_by_security(raised.value) is (code != 1)
    assert os.path.exists(tmp_path / updater.EXE)                    # the running copy is untouched


# ---------------------------------------------------------------- what the player reads
@pytest.fixture
def told(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    said: list[str] = []

    def error(_parent: object, message: str, title: str | None = None) -> None:
        said.append(message)
    monkeypatch.setattr(updates, "error", error)
    monkeypatch.setattr(updater, "installed_version", returning("1.2.5"))
    monkeypatch.setattr(updater, "clean", returning(True))
    return said


def window(**kw: Any) -> Any:
    return SimpleNamespace(**{"destroyed": False, "updating": True, "preparing_update": False,
                              "pending_update": None, "s": {"check_updates": False}, **kw})


def downloaded(w: Any, err: Exception) -> None:
    updates.UpdatesMixin._update_done(w, cast(Any, SimpleNamespace(Destroy=returning(None))),  # pyright: ignore[reportPrivateUsage]
                                      cast(Any, {"version": "9.0.0"}), None, err)


@pytest.mark.parametrize("err", [blocked(225), wrapped(blocked(4551))])
def test_a_blocked_download_says_so_and_that_this_version_works(told: list[str], err: Exception) -> None:
    downloaded(window(), err)
    assert len(told) == 1 and told[0].startswith(PLAIN) and "Uncle Farmer 1.2.5 still works" in told[0]
    assert updater.LOG in told[0]


def test_any_other_failed_download_says_what_it_did(told: list[str]) -> None:
    downloaded(window(), updater.UpdateError("the download stopped"))
    assert told == ["The update didn't download: the download stopped"]


def test_a_blocked_check_and_a_blocked_start_say_so(told: list[str]) -> None:
    rel = cast(Any, {"version": "9.0.0"})
    updates.UpdatesMixin._update_checked(window(), rel, blocked(225))  # pyright: ignore[reportPrivateUsage]
    updates.UpdatesMixin._apply_prepared(window(), rel, None, blocked(4551), None)  # pyright: ignore[reportPrivateUsage]
    assert len(told) == 2 and all(line.startswith(PLAIN) for line in told)
    updates.UpdatesMixin._apply_prepared(window(), rel, None, OSError("no"), None)  # pyright: ignore[reportPrivateUsage]
    assert told[-1] == "The update couldn't start: no"


def test_a_block_as_the_games_are_checked_says_so(told: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    def games() -> list[int]:
        raise blocked(225)
    monkeypatch.setattr(updates.agentfix, "running_pids", games)
    updates.UpdatesMixin._apply_downloaded_update(window(), cast(Any, {"version": "9.0.0"}), "x", None)  # pyright: ignore[reportPrivateUsage]
    assert len(told) == 1 and told[0].startswith(PLAIN)


def started_again(monkeypatch: pytest.MonkeyPatch, result: updater.UpdateResult | None, notes: list[str]) -> None:
    monkeypatch.setattr(updater, "take_result", returning(result))
    monkeypatch.setattr(updater, "take_warnings", returning([]))
    monkeypatch.setattr(updater, "take_bootstrap_errors", returning(notes))
    monkeypatch.setattr(updater, "frozen", lambda: True)
    updates.UpdatesMixin.after_update(window())


def test_the_copier_s_blocked_installation_says_so_at_the_next_start(told: list[str],
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    started_again(monkeypatch, {"version": "9.0.0", "ok": False, "error": "OSError: [WinError 225] a virus: 'x'"},
                  ["The update copier stopped unexpectedly (code 4551); the update may not have been applied."])
    assert len(told) == 2 and all(line.startswith(PLAIN) for line in told)


def test_a_restart_windows_blocked_keeps_its_own_words(told: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    """The new version is installed then: "it wasn't installed" would be wrong."""
    why = updater.NO_RESTART + "OSError: [WinError 225] a virus"
    started_again(monkeypatch, {"version": "9.0.0", "ok": False, "error": why},
                  ["Recovery runtime failed (Windows/process code 225). The update was not applied."])
    assert told[0].startswith("The update to 9.0.0 didn't finish: ") and PLAIN not in told[0]
    assert told[1].startswith("Uncle Farmer's update helper reported a problem: ")


# ---------------------------------------------------------------- open() can't say a block: Windows is asked again
def invalid(path: object = None) -> OSError:
    """What open() and write() raise on a file Windows security blocks."""
    return OSError(errno.EINVAL, "Invalid argument", path)


@pytest.fixture
def staging(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    app = tmp_path / "app"
    (app / "logs").mkdir(parents=True)
    up = app / "update"
    up.mkdir()
    for name, value in (("APP", str(app)), ("LOGS", str(app / "logs"))):
        monkeypatch.setattr(updater.paths, name, value)
    for name, value in (("UPDATE", str(up)), ("NEW", str(up / "new")), ("RESULT", str(up / "result.json")),
                        ("LOG", str(app / "logs" / "updater.log"))):
        monkeypatch.setattr(updater, name, value)
    return up


def windows_says(monkeypatch: pytest.MonkeyPatch, code: int) -> list[str]:
    asked: list[str] = []

    def answer(path: str) -> int:
        asked.append(os.path.basename(path))
        return code
    monkeypatch.setattr(updater, "_windows_answer", answer)
    return asked


@pytest.mark.parametrize(("code", "blocked_"), [(225, True), (4551, True), (0, False), (5, False)])
def test_an_invalid_argument_about_an_update_file_is_asked_of_windows_again(
        monkeypatch: pytest.MonkeyPatch, staging: Path, code: int, blocked_: bool) -> None:
    asked = windows_says(monkeypatch, code)
    assert updater.blocked_by_security(wrapped(invalid(str(staging / "new" / "x.dll")))) is blocked_
    assert asked == ["x.dll"]


def test_windows_is_asked_about_nothing_else(monkeypatch: pytest.MonkeyPatch, staging: Path,
                                             tmp_path: Path) -> None:
    asked = windows_says(monkeypatch, 225)
    for error in (invalid(str(tmp_path / "elsewhere.txt")), invalid(), PermissionError(13, "denied", str(staging / "x")),
                  OSError(None, "sharing", str(staging / "x"), 32)):
        assert updater.blocked_by_security(error) is False
    assert asked == []


@pytest.mark.skipif(os.name != "nt", reason="Windows' own answer")
def test_windows_answer_for_a_file_that_opens_and_one_that_is_gone(tmp_path: Path) -> None:
    here = tmp_path / "here.txt"
    here.write_text("x", encoding="utf-8")
    assert updater._windows_answer(str(here)) == 0  # pyright: ignore[reportPrivateUsage]
    assert updater._windows_answer(str(tmp_path / "gone.txt")) == 2  # pyright: ignore[reportPrivateUsage]
    os.remove(here)                                  # (the handle was let go)


@pytest.mark.parametrize("code", [225, 0])
def test_a_download_windows_blocks_is_named_before_its_partial_file_goes(
        monkeypatch: pytest.MonkeyPatch, staging: Path, code: int) -> None:
    asked = windows_says(monkeypatch, code)

    def opened(*_a: object) -> Any:
        raise invalid()                              # (as a write does: no file named)
    monkeypatch.setattr(updater, "_open", opened)
    rel = cast(Any, {"url": "u", "size": 0, "asset": "a.zip"})
    with pytest.raises(updater.UpdateError, match="the download failed") as raised:
        updater._fetch(rel, str(staging / "a.zip"), None)  # pyright: ignore[reportPrivateUsage]
    assert asked[0] == "a.zip.part"
    windows_says(monkeypatch, 0)                     # the partial file is gone by now
    assert updater.blocked_by_security(raised.value) is (code == 225)


def test_an_unpacked_file_windows_blocks_is_named(monkeypatch: pytest.MonkeyPatch, staging: Path,
                                                  tmp_path: Path) -> None:
    windows_says(monkeypatch, 225)
    z = tmp_path / "r.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("Uncle Farmer/UncleFarmer.exe", "MZ")

    def copy(*_a: object) -> None:
        raise invalid()
    monkeypatch.setattr(updater.shutil, "copyfileobj", copy)
    with pytest.raises(OSError, match="blocked") as raised:
        updater.unpack(str(z))
    assert updater.blocked_by_security(raised.value)
