"""An update Windows security stops (an antivirus: error 225; Smart App Control: 4551) says so in plain words,
and that the current version still works; any other failure says what it said before."""

from __future__ import annotations

import os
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
