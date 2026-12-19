"""Updates on a real NTFS folder: what a declined or repeated update leaves behind, a damaged rescue
copy, an installation reached through a junction, and what the player is told."""
from __future__ import annotations

import io
import os
import sys
import threading
import time
import zipfile
from pathlib import Path
from collections.abc import Callable
from typing import Any, NamedTuple

import pytest

from conftest import returning
from test_update_recovery import release
from test_updater import Resp, junction
from unclefarmer import __main__ as entry, update_recovery as recovery, updater

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows/NTFS recovery integration")


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A built-looking installation in the test's own folder, the updater pointed at it."""
    recovery.ntfs(str(tmp_path))
    folder = release(tmp_path / "home", "0.4.0", b"old")
    (folder / "logs").mkdir()
    monkeypatch.setattr(updater, "frozen", lambda: True)
    monkeypatch.setattr(updater.paths, "APP", str(folder))
    monkeypatch.setattr(updater.paths, "LOGS", str(folder / "logs"))
    monkeypatch.setattr(updater, "UPDATE", str(folder / "update"))
    monkeypatch.setattr(updater, "NEW", str(folder / "update" / "new"))
    monkeypatch.setattr(updater, "RESULT", str(folder / "update" / "result.json"))
    monkeypatch.setattr(updater, "LOG", str(folder / "logs" / "update.log"))
    return folder


class Usage(NamedTuple):
    total: int
    used: int
    free: int


def offered(version: str) -> updater.Release:
    return {"version": version, "tag": "v" + version, "notes": "", "asset": "UncleFarmer-%s.zip" % version,
            "size": 0, "url": "https://github.com/x/y/releases/download/v%s/a.zip" % version, "sha256": ""}


def serve_zip(monkeypatch: pytest.MonkeyPatch) -> None:
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as z:
        z.writestr("Uncle Farmer/UncleFarmer.exe", b"new")
    data = body.getvalue()
    def served(*args: object) -> Resp:
        return Resp(data, {"Content-Length": str(len(data))})
    monkeypatch.setattr(updater, "_open", served)


def fetch(version: str) -> str:
    return updater.unpack(updater.download(offered(version)))


def state(app: Path) -> str | None:
    record = recovery.load(str(app))
    return None if record is None else str(record["state"])


# ------------------------------------------------------------ a declined update
def test_an_unpacked_update_that_is_not_applied_leaves_no_unfinished_update(
        app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    serve_zip(monkeypatch)
    fetch("0.5.0")
    assert state(app) == "ROLLED_BACK"
    assert not entry._unfinished_update(str(app))  # pyright: ignore[reportPrivateUsage]


def test_a_declined_update_can_be_cleaned_and_a_newer_one_offered_in_the_same_session(
        app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    serve_zip(monkeypatch)
    fetch("0.5.0")
    fetch("0.6.0")                                  # a newer build came out meanwhile
    assert (app / "update" / "new").is_dir()
    assert updater.clean() is True
    assert not (app / "update").exists()


def test_a_recovery_that_runs_after_the_unpack_keeps_the_staged_update(
        app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The app has ended and the copier has not yet taken the lock (or the player started the app
    again): recovery must not empty update/new, which the copier is about to install from."""
    serve_zip(monkeypatch)
    fetch("0.5.0")
    monkeypatch.setattr(recovery, "owner_alive", returning(False))
    recovery.recover(str(app))
    assert (app / "update" / "new" / "Uncle Farmer" / "UncleFarmer.exe").is_file()
    assert not (app / "update" / "result.json").exists()           # and no "interrupted update" report


def test_a_download_is_not_failed_by_a_recovery_lock_held_at_its_end(
        app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    serve_zip(monkeypatch)
    monkeypatch.setattr(updater, "EARLY_END_SECONDS", 0.2, raising=False)
    real_save = recovery.save
    def save(where: str, record: dict[str, Any], new_state: str, operation: str) -> None:
        if operation == "early-operation-done":
            raise recovery.RecoveryError("another updater or recovery process holds the lock")
        real_save(where, record, new_state, operation)
    monkeypatch.setattr(recovery, "save", save)
    assert updater.download(offered("0.5.0")).endswith(".zip")      # the download is not failed by it
    assert state(app) == "DOWNLOADING"                              # the journal stays open, as before


def test_a_download_that_fails_still_ends_its_journal(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(*args: object) -> Any:
        raise updater.UpdateError("the download failed: no network")
    monkeypatch.setattr(updater, "_open", refused)
    with pytest.raises(updater.UpdateError):
        updater.download(offered("0.5.0"))
    assert state(app) == "ROLLED_BACK"


def test_an_update_applied_after_the_unpack_still_installs(app: Path, monkeypatch: pytest.MonkeyPatch,
                                                           tmp_path: Path) -> None:
    serve_zip(monkeypatch)
    fetch("0.5.0")
    source = release(tmp_path / "release", "0.5.0", b"new")
    updater.apply(str(app), str(source), lambda text: None)
    assert (app / recovery.PAYLOAD).read_bytes() == b"new"
    assert state(app) == "COMMITTED"
    assert (app / recovery.HERE / recovery.JOURNAL).is_file()      # a journal stays: bootstrap.exe recovers at every start


# ------------------------------------------------------------ the rescue copy
def damaged(app: Path) -> Path:
    """The rescue copy made and then altered: one of its files changed."""
    updater.ensure_recovery_runtime(str(app), str(app))
    runtime = app / recovery.HERE / "runtime"
    (runtime / recovery.PAYLOAD).write_bytes(b"quarantined")
    return runtime


def test_a_damaged_rescue_copy_is_built_again_instead_of_blocking_every_update(app: Path) -> None:
    runtime = damaged(app)
    updater.ensure_recovery_runtime(str(app), str(app))
    assert (runtime / recovery.PAYLOAD).read_bytes() == b"old"
    updater.ensure_recovery_runtime(str(app), str(app))           # and it verifies again
    assert [p.name for p in (app / recovery.HERE).iterdir() if "preparing" in p.name] == []


def test_a_rescue_copy_without_its_manifest_is_built_again(app: Path) -> None:
    updater.ensure_recovery_runtime(str(app), str(app))
    (app / recovery.HERE / "runtime-manifest.json").unlink()
    updater.ensure_recovery_runtime(str(app), str(app))
    assert (app / recovery.HERE / "runtime-manifest.json").is_file()
    updater.ensure_recovery_runtime(str(app), str(app))


def test_an_unreadable_manifest_is_built_again(app: Path) -> None:
    updater.ensure_recovery_runtime(str(app), str(app))
    (app / recovery.HERE / "runtime-manifest.json").write_text("{torn", encoding="utf-8")
    updater.ensure_recovery_runtime(str(app), str(app))
    updater.ensure_recovery_runtime(str(app), str(app))


def test_the_old_rescue_copy_stays_until_the_new_one_is_complete(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = damaged(app)
    def broken(*args: object) -> None:
        raise OSError("disk full")
    monkeypatch.setattr(updater, "_copy_entry", broken)
    with pytest.raises(OSError, match="disk full"):
        updater.ensure_recovery_runtime(str(app), str(app))
    assert (runtime / recovery.PAYLOAD).read_bytes() == b"quarantined"      # nothing was taken away


def test_a_damaged_rescue_copy_is_not_renewed_while_an_update_is_unfinished(app: Path) -> None:
    runtime = damaged(app)
    record = recovery.begin(str(app), "0.4.0", "0.5.0", "STAGING")
    new = Path(record["staging"])
    new.mkdir(parents=True)
    (new / "data").mkdir()
    (new / "data" / "knowledge.json").write_bytes(b"newer")
    recovery.plan(str(app), record, ["data"])
    with pytest.raises(updater.UpdateError, match="must be recovered"):
        updater.ensure_recovery_runtime(str(app), str(app))
    assert (runtime / recovery.PAYLOAD).read_bytes() == b"quarantined"


def test_a_rescue_copy_that_is_only_in_use_is_not_taken_for_damaged(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    updater.ensure_recovery_runtime(str(app), str(app))
    def in_use(path: str) -> Any:
        raise PermissionError("in use")
    monkeypatch.setattr(recovery, "fingerprint", in_use)
    with pytest.raises(PermissionError):
        updater.ensure_recovery_runtime(str(app), str(app))


# ------------------------------------------------------------ a path through a junction
def test_an_installation_reached_through_a_junction_is_refused_like_bootstrap_does(tmp_path: Path) -> None:
    # bootstrap.exe refuses a link on any component from the drive letter, so the app must not be more
    # permissive than it: it would download an update that the copier then cannot apply
    real = tmp_path / "real"
    folder = release(real / "app", "0.4.0", b"old")
    link = tmp_path / "link"
    junction(link, real)
    through = str(link / folder.name)
    with pytest.raises(recovery.RecoveryError, match="reparse point"):
        recovery.load(through)
    assert entry._unfinished_update(through)  # pyright: ignore[reportPrivateUsage]


def test_a_journal_is_not_written_through_a_junction_above_the_installation(tmp_path: Path) -> None:
    real = tmp_path / "real"
    folder = release(real / "app", "0.4.0", b"old")
    link = tmp_path / "link"
    junction(link, real)
    through = str(link / folder.name)
    with pytest.raises(recovery.RecoveryError, match="reparse point"):
        recovery.begin(through, "0.4.0", "0.5.0", "DOWNLOADING")
    assert recovery.load(str(folder)) is None


def test_a_link_inside_the_installation_or_as_the_installation_is_still_refused(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    folder = release(tmp_path / "app", "0.4.0", b"old")
    junction(folder / recovery.HERE, outside)
    with pytest.raises(recovery.RecoveryError, match="reparse point"):
        recovery.load(str(folder))
    real = release(tmp_path / "real", "0.4.0", b"old")
    link = tmp_path / "root-link"
    junction(link, real)
    with pytest.raises(recovery.RecoveryError, match="reparse point"):
        recovery.safe(str(link / recovery.HERE), str(link))


# ------------------------------------------------------------ the recovery lock is not held while waiting
def test_a_recovery_waiting_for_a_live_owner_does_not_hold_the_lock(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recovery.begin(str(app), "0.4.0", "0.5.0", "DOWNLOADING")      # this process owns it, and is alive
    monkeypatch.setattr(recovery, "OWNER_WAIT", 0.4, raising=False)
    real_sleep = time.sleep
    free: list[bool] = []
    def sleeping(seconds: float) -> None:
        try:
            with recovery.locked(str(app)):         # what the owner (or the next start) would ask for
                free.append(True)
        except recovery.RecoveryError:
            free.append(False)
        real_sleep(0.05)
    monkeypatch.setattr(recovery.time, "sleep", sleeping)
    with pytest.raises(recovery.RecoveryError, match="still running"):
        recovery.recover(str(app))
    assert free and all(free)


def test_a_recovery_finds_an_owner_that_has_ended_while_it_waited(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recovery.begin(str(app), "0.4.0", "0.5.0", "DOWNLOADING")
    (app / "update").mkdir()
    (app / "update" / "new").mkdir()
    calls = iter([True, False])
    def alive(pid: int, stamp: int) -> bool:
        return next(calls)
    monkeypatch.setattr(recovery, "owner_alive", alive)
    assert recovery.recover(str(app)) == "ROLLED_BACK"
    assert not (app / "update" / "new").exists()


# ------------------------------------------------------------ the checks before games are closed
@pytest.mark.usefixtures("update_inline")
def test_the_update_is_checked_before_the_player_is_asked_and_the_games_are_closed(
        monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("wx")
    from test_built_copy import REL, Window
    from unclefarmer.gui.mainparts import updates
    order: list[str] = []
    messages: list[str] = []
    def refuse(rel: updater.Release) -> None:
        order.append("checked")
        raise updater.UpdateError("durable updates require NTFS, found exFAT")
    monkeypatch.setattr(updater, "frozen", lambda: True)
    monkeypatch.setattr(updater, "preflight", refuse, raising=False)
    monkeypatch.setattr(updates.agentfix, "running_pids", lambda: [4242])
    def asked(*args: object) -> bool:
        order.append("asked")
        return True
    def closed(*args: object, **kwargs: object) -> None:
        order.append("closed")
    def error(parent: object, message: str, *more: object) -> None:
        messages.append(message)
    monkeypatch.setattr(updates, "ask_ok", asked)
    monkeypatch.setattr(updates.agentfix, "close_then", closed)
    monkeypatch.setattr(updates, "error", error)
    w = Window()
    w.install_update(REL)
    assert order == ["checked"] and not w.updating
    assert messages and "exFAT" in messages[0]


def test_the_question_to_close_the_games_says_that_a_stuck_one_is_ended() -> None:
    pytest.importorskip("wx")
    from unclefarmer.gui.mainparts.updates import UpdatesMixin
    text = UpdatesMixin._close_games_question(2)  # pyright: ignore[reportPrivateUsage]
    assert "(2 open)" in text and "is ended" in text and "cannot be asked to close" in text


def test_preflight_passes_on_a_sound_installation(app: Path) -> None:
    updater.preflight(offered("0.5.0"))


def test_preflight_leaves_the_players_own_folders_alone(app: Path, monkeypatch: pytest.MonkeyPatch,
                                                         tmp_path: Path) -> None:
    # results moved to another disk through a junction, a big logs folder: the rescue copy takes
    # none of it, so none of it may refuse the update or be walked
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "day.json").write_bytes(b"{}")
    junction(app / "results", elsewhere)
    (app / "logs" / "old.log").write_bytes(b"x")
    junction(app / "logs" / "linked", elsewhere)
    seen: list[str] = []
    real = updater._safe_entry  # pyright: ignore[reportPrivateUsage]
    def spy(path: str, root: str) -> None:
        seen.append(path)
        real(path, root)
    monkeypatch.setattr(updater, "_safe_entry", spy)
    updater.preflight(offered("0.5.0"))
    assert seen and not any(os.sep + "logs" in p or os.sep + "results" in p for p in seen)


def test_preflight_still_refuses_a_link_in_what_the_rescue_copy_takes(app: Path, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    junction(app / "data" / "linked", elsewhere)
    with pytest.raises(updater.UpdateError):
        updater.preflight(offered("0.5.0"))


def test_the_rescue_copy_is_not_refused_for_a_link_in_the_players_folders(app: Path, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    junction(app / "results", elsewhere)
    updater.ensure_recovery_runtime(str(app), str(app))
    assert (app / recovery.HERE / "runtime").is_dir()


def test_preflight_names_a_volume_that_is_not_ntfs(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def exfat(path: str) -> None:
        raise recovery.RecoveryError("durable updates require NTFS, found exFAT")
    monkeypatch.setattr(recovery, "ntfs", exfat)
    with pytest.raises(updater.UpdateError, match="NTFS"):
        updater.preflight(offered("0.5.0"))


def test_preflight_names_too_little_room(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(path: str) -> Usage:
        return Usage(10, 10, 0)
    monkeypatch.setattr(updater.shutil, "disk_usage", full)
    with pytest.raises(updater.UpdateError, match="free space"):
        updater.preflight(offered("0.5.0"))


def test_preflight_names_an_update_that_must_be_recovered_first(app: Path) -> None:
    record = recovery.begin(str(app), "0.4.0", "0.5.0", "STAGING")
    Path(record["staging"]).mkdir(parents=True)
    (Path(record["staging"]) / "data").mkdir()
    (Path(record["staging"]) / "data" / "knowledge.json").write_bytes(b"newer")
    recovery.plan(str(app), record, ["data"])
    recovery.save(str(app), record, "APPLYING", "test")
    with pytest.raises(updater.UpdateError, match="recovered first"):
        updater.preflight(offered("0.5.0"))


def test_preflight_names_another_update_under_way(app: Path) -> None:
    (app / "update").mkdir()
    updater.json.save(str(app / "update" / updater.BUSY),
                      {"pid": os.getppid(), "what": "download", "since": time.time()})
    with pytest.raises(updater.UpdateError, match="another update is under way"):
        updater.preflight(offered("0.5.0"))


def test_an_early_unfinished_update_of_this_process_does_not_stop_the_check(app: Path) -> None:
    recovery.begin(str(app), "0.4.0", "0.5.0", "DOWNLOADING")
    updater.preflight(offered("0.5.0"))


# ------------------------------------------------------------ a link in the download address
@pytest.mark.parametrize("url", ["file:///C:/Windows/win.ini", "http://github.com/x/a.zip", "ftp://github.com/a.zip",
                                 "https://evil.example/a.zip", "https://github.com.evil.example/a.zip", "", None,
                                 "//github.com/a.zip"])
def test_a_download_address_that_is_not_https_on_github_is_refused(url: object) -> None:
    asset: dict[str, Any] = {"name": "UncleFarmer-0.3.0.zip", "size": 1, "state": "uploaded",
                             "browser_download_url": url}
    with pytest.raises(updater.UpdateError, match="unexpected download address"):
        updater._release({"tag_name": "v0.3.0"}, "0.3.0", asset)  # pyright: ignore[reportPrivateUsage]


def test_a_github_download_address_is_kept() -> None:
    asset: dict[str, Any] = {"name": "UncleFarmer-0.3.0.zip", "size": 1, "state": "uploaded",
                             "browser_download_url": "https://github.com/o/r/releases/download/v0.3.0/a.zip"}
    got = updater._release({"tag_name": "v0.3.0"}, "0.3.0", asset)  # pyright: ignore[reportPrivateUsage]
    assert got["url"] == asset["browser_download_url"]


# ------------------------------------------------------------ what bootstrap.exe could not say
def test_a_note_bootstrap_left_is_taken_once(app: Path) -> None:
    folder = app / recovery.HERE
    folder.mkdir()
    (folder / "bootstrap-error-12-345.txt").write_text(
        "Recovery runtime failed (Windows/process code 267).\r\nUncle Farmer was not started.\r\n", encoding="utf-8")
    (folder / "recovery.log").write_text("not a note", encoding="utf-8")
    assert updater.take_bootstrap_errors(str(app)) == [
        "Recovery runtime failed (Windows/process code 267). Uncle Farmer was not started."]
    assert updater.take_bootstrap_errors(str(app)) == []
    assert (folder / "recovery.log").exists() and not (folder / "bootstrap-error-12-345.txt").exists()
    assert "bootstrap.exe left a note" in (app / "logs" / "updater" / "updater.log").read_text(encoding="utf-8")


def test_no_recovery_folder_means_no_note(app: Path) -> None:
    assert updater.take_bootstrap_errors(str(app)) == []


def test_a_note_that_cannot_be_trusted_is_left_alone(app: Path) -> None:
    folder = app / recovery.HERE
    folder.mkdir()
    original = folder / "elsewhere.txt"
    original.write_text("private", encoding="utf-8")
    os.link(original, folder / "bootstrap-error-1-2.txt")        # a hard link: safe() refuses it
    assert updater.take_bootstrap_errors(str(app)) == []
    assert (folder / "bootstrap-error-1-2.txt").exists() and original.read_text(encoding="utf-8") == "private"


def test_a_long_note_is_cut(app: Path) -> None:
    folder = app / recovery.HERE
    folder.mkdir()
    (folder / "bootstrap-error-3-4.txt").write_text("x" * 100000, encoding="utf-8")
    [text] = updater.take_bootstrap_errors(str(app))
    assert len(text) == updater.BOOTSTRAP_ERROR_MOST


def test_the_window_tells_what_bootstrap_could_not_say(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("wx")
    from test_built_copy import Started, Window
    from unclefarmer.gui.mainparts import updates
    told: list[str] = []
    monkeypatch.setattr(updater, "frozen", lambda: True)
    monkeypatch.setattr(updater, "take_bootstrap_errors", lambda: ["Recovery runtime failed."])
    monkeypatch.setattr(updater, "take_result", lambda: None)
    monkeypatch.setattr(updater, "clean", returning(True))
    monkeypatch.setattr(updater, "check", returning(None))
    monkeypatch.setattr(updates.threading, "Thread", Started)
    def error(parent: object, message: str, *more: object) -> None:
        told.append(message)
    monkeypatch.setattr(updates, "error", error)
    Window().after_update()
    assert len(told) == 1 and "Recovery runtime failed." in told[0]
    # also said for a copier that crashed, after which the app was started again
    assert told[0].startswith("Uncle Farmer's update helper reported a problem: ")


# ------------------------------------------------------------ the app started while an update runs
def test_an_update_of_another_process_is_under_way(app: Path) -> None:
    (app / "update").mkdir()
    path = str(app / "update" / updater.BUSY)
    updater.json.save(path, {"pid": os.getppid(), "what": "update copier", "since": time.time()})
    assert updater.update_running(0) is True
    updater.json.save(path, {"pid": os.getpid(), "what": "download", "since": time.time()})
    assert updater.update_running(0) is False                       # this process's own claim
    updater.json.save(path, {"pid": 0x7FFFFFF0, "what": "update copier", "since": time.time()})
    assert updater.update_running(0) is False                       # a copier that is gone
    updater.json.save(path, {"pid": os.getppid(), "what": "update copier", "since": time.time() - 7 * 3600})
    assert updater.update_running(0) is False                       # a leftover


def test_a_copier_that_is_only_finishing_is_waited_for(app: Path) -> None:
    (app / "update").mkdir()
    path = app / "update" / updater.BUSY
    updater.json.save(str(path), {"pid": os.getppid(), "what": "update copier", "since": time.time()})
    def remove_when_free() -> None:
        for _try in range(100):                 # the poll below may hold the file open this very moment
            try:
                path.unlink()
                return
            except PermissionError:
                time.sleep(0.02)
    threading.Timer(0.3, remove_when_free).start()
    assert updater.update_running(5) is False


def _start_beside_an_update(monkeypatch: pytest.MonkeyPatch, what: str, argv: list[str]) -> tuple[list[str], list[str]]:
    """main() with another process holding the update (busy.json says `what`): the order of what
    happened, and what was said."""
    from unclefarmer import instance, paths, selftest
    order: list[str] = []
    shown: list[str] = []
    monkeypatch.setattr(paths, "frozen", lambda: True)
    monkeypatch.setattr(updater, "update_holder", lambda wait=5.0: {"pid": 1, "what": what, "since": time.time()})
    monkeypatch.setattr(instance, "focus_existing", lambda: order.append("focus") or True)
    def say(text: str) -> None:
        order.append("said")
        shown.append(text)
        raise SystemExit(text)
    monkeypatch.setattr(entry, "_say_and_exit", say)
    def self_test(report: str) -> int:
        order.append("self-test")
        return 0
    monkeypatch.setattr(selftest, "run", self_test)
    monkeypatch.setattr(sys, "argv", argv)
    return order, shown


def test_the_app_started_during_an_update_says_so_and_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    _order, shown = _start_beside_an_update(monkeypatch, "update copier", ["UncleFarmer.exe"])
    with pytest.raises(SystemExit):
        entry.main()
    assert shown and "update" in shown[0]


@pytest.mark.parametrize("what", ["update", "download", "unpack"])
def test_a_second_start_during_the_open_apps_own_download_brings_its_window_forward_first(
        monkeypatch: pytest.MonkeyPatch, what: str) -> None:
    order, shown = _start_beside_an_update(monkeypatch, what, ["UncleFarmer.exe"])
    with pytest.raises(SystemExit):
        entry.main()
    assert order == ["focus", "said"] and "update" in shown[0]


@pytest.mark.parametrize("what", ["update", "download", "unpack"])
def test_a_self_test_is_not_stopped_by_an_update_that_is_only_downloading(
        monkeypatch: pytest.MonkeyPatch, what: str) -> None:
    order, shown = _start_beside_an_update(monkeypatch, what, ["UncleFarmer.exe", "--self-test", "report.json"])
    with pytest.raises(SystemExit):
        entry.main()
    assert order == ["self-test"] and shown == []


def test_a_self_test_is_still_stopped_while_the_copier_replaces_files(monkeypatch: pytest.MonkeyPatch) -> None:
    order, shown = _start_beside_an_update(monkeypatch, "update copier", ["UncleFarmer.exe", "--self-test", "x.json"])
    with pytest.raises(SystemExit):
        entry.main()
    assert order == ["said"] and shown            # (and no window of ours to bring forward)


def test_the_holder_of_an_update_is_named(app: Path) -> None:
    (app / "update").mkdir()
    path = str(app / "update" / updater.BUSY)
    updater.json.save(path, {"pid": os.getppid(), "what": "download", "since": time.time()})
    holder = updater.update_holder(0)
    assert holder is not None and holder["what"] == "download" and holder["pid"] == os.getppid()
    updater.json.save(path, {"pid": os.getpid(), "what": "download", "since": time.time()})
    assert updater.update_holder(0) is None


def _applying_update(app: Path) -> None:
    """An interrupted update that had reached the installation: its journal has an entry to put back."""
    record = recovery.begin(str(app), "0.4.0", "0.5.0", "STAGING")
    Path(record["staging"]).mkdir(parents=True)
    (Path(record["staging"]) / "data").mkdir()
    (Path(record["staging"]) / "data" / "knowledge.json").write_bytes(b"newer")
    recovery.plan(str(app), record, ["data"])
    recovery.save(str(app), record, "APPLYING", "test")


def test_the_app_does_not_hand_over_to_a_bootstrap_whose_rescue_copy_is_missing(
        app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (app / recovery.BOOTSTRAP).write_bytes(b"bootstrap " + updater.BOOTSTRAP_MARKER)
    _applying_update(app)
    launched: list[object] = []
    shown: list[str] = []
    monkeypatch.setattr(entry.sys, "exit", lambda code=0: (_ for _ in ()).throw(SystemExit(code)))
    import subprocess
    def popen(*args: object, **kwargs: object) -> None:
        launched.append(args)
    monkeypatch.setattr(subprocess, "Popen", popen)
    import ctypes
    def box(owner: object, text: str, title: str, flags: int) -> None:
        shown.append(text)
    monkeypatch.setattr(ctypes.windll.user32, "MessageBoxW", box)
    with pytest.raises(SystemExit):
        entry._hand_to_bootstrap(str(app), False)  # pyright: ignore[reportPrivateUsage]
    assert launched == [] and shown and "runtime" in shown[0]


@pytest.mark.parametrize("state", ["DOWNLOADING", "EXTRACTING"])
@pytest.mark.parametrize("bootstrap", ["current", "old", "none"])
def test_an_early_interrupted_update_is_settled_by_the_app_when_no_copier_can_do_it(
        app: Path, monkeypatch: pytest.MonkeyPatch, state: str, bootstrap: str) -> None:
    """Nothing of the installation was touched (no entry) and there is no rescue copy to run: the app
    settles it itself, as recover() does, instead of refusing to start."""
    if bootstrap == "current":
        (app / recovery.BOOTSTRAP).write_bytes(b"bootstrap " + updater.BOOTSTRAP_MARKER)
    elif bootstrap == "old":
        (app / recovery.BOOTSTRAP).write_bytes(b"an old bootstrap")
    recovery.begin(str(app), "0.4.0", "0.5.0", state)
    monkeypatch.setattr(recovery, "owner_alive", returning(False))      # the process that began it has ended
    (app / "update" / "new").mkdir(parents=True)
    (app / "update" / "new" / "half.bin").write_bytes(b"x")
    said: list[str] = []
    monkeypatch.setattr(entry, "_say_and_exit", said.append)
    assert entry._unfinished_update(str(app))  # pyright: ignore[reportPrivateUsage]
    entry._hand_to_bootstrap(str(app), False)  # pyright: ignore[reportPrivateUsage]
    assert said == []
    assert not entry._unfinished_update(str(app))  # pyright: ignore[reportPrivateUsage]
    assert not (app / "update" / "new").exists()
    assert (app / "update" / "result.json").is_file()       # the next start says the update did not finish


def test_an_interrupted_update_with_entries_is_still_left_to_bootstrap(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _applying_update(app)
    said: list[str] = []
    def refuse(text: str) -> None:
        said.append(text)
        raise SystemExit(text)
    monkeypatch.setattr(entry, "_say_and_exit", refuse)
    assert entry._settle_early_update(str(app)) is False  # pyright: ignore[reportPrivateUsage]
    assert entry._unfinished_update(str(app))  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(SystemExit):
        entry._hand_to_bootstrap(str(app), False)  # pyright: ignore[reportPrivateUsage]
    assert said


@pytest.mark.parametrize("rescue", [False, True])
def test_an_app_started_by_bootstrap_settles_an_early_update_itself(
        app: Path, monkeypatch: pytest.MonkeyPatch, rescue: bool) -> None:
    """--recovered also means that bootstrap.exe could not start the rescue copy (missing, or present
    and locked): an update that touched nothing must not keep the app closed."""
    (app / recovery.BOOTSTRAP).write_bytes(b"bootstrap " + updater.BOOTSTRAP_MARKER)
    if rescue:
        (app / recovery.HERE / "runtime").mkdir(parents=True)
        (app / recovery.HERE / "runtime" / recovery.PAYLOAD).write_bytes(b"locked")
    recovery.begin(str(app), "0.4.0", "0.5.0", "DOWNLOADING")
    monkeypatch.setattr(recovery, "owner_alive", returning(False))
    said: list[str] = []
    monkeypatch.setattr(entry, "_say_and_exit", said.append)
    entry._hand_to_bootstrap(str(app), True)  # pyright: ignore[reportPrivateUsage]
    assert said == [] and not entry._unfinished_update(str(app))  # pyright: ignore[reportPrivateUsage]


def test_an_app_started_by_bootstrap_says_that_the_rescue_copy_is_missing(
        app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Starting bootstrap.exe again would only come back here: the box names what is missing."""
    (app / recovery.BOOTSTRAP).write_bytes(b"bootstrap " + updater.BOOTSTRAP_MARKER)
    _applying_update(app)
    said: list[str] = []
    def refuse(text: str) -> None:
        said.append(text)
        raise SystemExit(text)
    monkeypatch.setattr(entry, "_say_and_exit", refuse)
    with pytest.raises(SystemExit):
        entry._hand_to_bootstrap(str(app), True)  # pyright: ignore[reportPrivateUsage]
    [text] = said
    assert "is missing" in text and "Start bootstrap.exe" not in text


def test_an_early_update_whose_owner_still_runs_is_not_settled_by_the_app(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recovery.begin(str(app), "0.4.0", "0.5.0", "DOWNLOADING")
    monkeypatch.setattr(recovery, "OWNER_WAIT", 0.2)
    monkeypatch.setattr(recovery, "owner_alive", returning(True))
    assert entry._settle_early_update(str(app)) is False  # pyright: ignore[reportPrivateUsage]
    assert entry._unfinished_update(str(app))  # pyright: ignore[reportPrivateUsage]


def test_a_journal_nobody_can_read_is_not_settled_by_the_app(app: Path) -> None:
    recovery.begin(str(app), "0.4.0", "0.5.0", "DOWNLOADING")
    journal = next((app / recovery.HERE).glob("*.json"), None)
    assert journal is not None
    journal.write_bytes(b"{ not json")
    assert entry._settle_early_update(str(app)) is False  # pyright: ignore[reportPrivateUsage]


# ------------------------------------------------------------ a rollback that could not finish
def test_a_rollback_that_could_not_finish_is_said_in_a_message_box(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    told: list[str] = []
    monkeypatch.setattr(updater, "_alert", told.append, raising=False)
    assert updater._finish_copier(  # pyright: ignore[reportPrivateUsage]
        str(app), None, {"version": "0.5.0", "ok": False, "error": "x"}, safe_restart=False) is False
    assert told and ".recovery" in told[0]


def test_a_failed_update_that_rolled_back_cleanly_stays_quiet(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    told: list[str] = []
    monkeypatch.setattr(updater, "_alert", told.append, raising=False)
    monkeypatch.setattr(updater, "_restart", returning(None))
    assert updater._finish_copier(  # pyright: ignore[reportPrivateUsage]
        str(app), None, {"version": "0.5.0", "ok": False, "error": "x"}) is True
    assert told == []


def test_the_message_box_never_fails_the_copier(monkeypatch: pytest.MonkeyPatch) -> None:
    import ctypes
    def broken(*args: object) -> None:
        raise OSError("no desktop")
    monkeypatch.setattr(ctypes.windll.user32, "MessageBoxW", broken)
    updater._alert("text")  # pyright: ignore[reportPrivateUsage]


def test_the_message_box_opens_in_front(monkeypatch: pytest.MonkeyPatch) -> None:
    """The copier has no window: its box must not open behind the one the player is looking at."""
    import ctypes
    seen: list[int] = []
    def box(owner: object, text: str, title: str, flags: int) -> int:
        seen.append(flags)
        return 0
    monkeypatch.setattr(ctypes.windll.user32, "MessageBoxW", box)
    updater._alert("text")  # pyright: ignore[reportPrivateUsage]
    assert seen and seen[0] & 0x10000 and seen[0] & 0x40000        # MB_SETFOREGROUND, MB_TOPMOST


# ------------------------------------------------------------ the lock taken by the owner meanwhile
def test_a_recovery_waits_when_the_owner_has_the_lock_for_a_moment(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The owner (a download, a copier) asks for the lock between two looks: that is the owner at work,
    not a failure of the recovery."""
    recovery.begin(str(app), "0.4.0", "0.5.0", "DOWNLOADING")
    (app / "update").mkdir()
    real = recovery.locked
    refused = [2]
    def locked(where: str) -> Any:
        if refused[0]:
            refused[0] -= 1
            raise recovery.LockHeld("another updater or recovery process holds the lock")
        return real(where)
    monkeypatch.setattr(recovery, "locked", locked)
    monkeypatch.setattr(recovery, "owner_alive", returning(False))
    assert recovery.recover(str(app)) == "ROLLED_BACK"
    assert refused == [0]


def test_a_recovery_that_never_gets_the_lock_stops_after_its_wait(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recovery.begin(str(app), "0.4.0", "0.5.0", "DOWNLOADING")
    monkeypatch.setattr(recovery, "OWNER_WAIT", 0.2)
    def locked(where: str) -> Any:
        raise recovery.LockHeld("another updater or recovery process holds the lock")
    monkeypatch.setattr(recovery, "locked", locked)
    with pytest.raises(recovery.LockHeld):
        recovery.recover(str(app))


# ------------------------------------------------------------ the copier never renews a rescue copy
def test_a_damaged_rescue_copy_is_not_rebuilt_from_a_staged_version(app: Path, tmp_path: Path) -> None:
    runtime = damaged(app)
    staged = release(tmp_path / "staged", "0.5.0", b"new")
    with pytest.raises(updater.UpdateError, match="failed verification"):
        updater.ensure_recovery_runtime(str(app), str(staged), renew=False)
    assert (runtime / recovery.PAYLOAD).read_bytes() == b"quarantined"


def test_the_copier_asks_for_no_renewal_of_the_rescue_copy(app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from test_updater import alive_only, copier_environment, popen_with
    asked: list[dict[str, object]] = []
    def spy(where: str, source: str, **kwargs: object) -> None:
        asked.append(kwargs)
    src = copier_environment(monkeypatch, app)
    assert src.is_dir()
    monkeypatch.setattr(updater, "ensure_recovery_runtime", spy)
    monkeypatch.setattr(updater, "_wait_for_exit", returning(None))
    monkeypatch.setattr(updater, "apply", returning(None))
    monkeypatch.setattr(updater.subprocess, "Popen", popen_with(lambda args, k: None))
    alive_only(monkeypatch)
    updater.run_apply([str(app), "4242", "0.5.0"])
    assert asked == [{"renew": False}]


def test_a_note_that_is_a_folder_is_left_alone(app: Path) -> None:
    (app / recovery.HERE).mkdir(exist_ok=True)
    (app / recovery.HERE / "bootstrap-error-1-2.txt").mkdir()
    assert updater.take_bootstrap_errors(str(app)) == []
    assert (app / recovery.HERE / "bootstrap-error-1-2.txt").is_dir()


def test_a_recovery_started_while_the_owner_holds_the_real_lock_waits_for_it(
        app: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recovery.begin(str(app), "0.4.0", "0.5.0", "DOWNLOADING")
    taken = threading.Event()
    def owner() -> None:
        with recovery.locked(str(app)):
            taken.set()
            time.sleep(0.4)
    worker = threading.Thread(target=owner)
    worker.start()
    taken.wait()
    monkeypatch.setattr(recovery, "owner_alive", returning(False))
    try:
        assert recovery.recover(str(app)) == "ROLLED_BACK"
    finally:
        worker.join()


# ------------------------------------------------------------ the check does not hold the window
def _checking_window(monkeypatch: pytest.MonkeyPatch) -> tuple[Any, list[str], list[tuple[Any, ...]]]:
    pytest.importorskip("wx")
    from test_built_copy import Window
    from unclefarmer.gui.mainparts import updates
    messages: list[str] = []
    handed_back: list[tuple[Any, ...]] = []
    monkeypatch.setattr(updater, "frozen", lambda: True)
    monkeypatch.setattr(updates.agentfix, "running_pids", returning([]))
    def said(parent: object, message: str, *more: object) -> None:
        messages.append(message)

    def hand_back(callback: Callable[..., object], *args: object) -> None:
        handed_back.append((callback, *args))
    monkeypatch.setattr(updates, "error", said)
    monkeypatch.setattr(updates.wx, "CallAfter", hand_back)
    return Window(), messages, handed_back


def test_the_installation_is_read_off_the_windows_thread_and_the_answer_handed_back(
        monkeypatch: pytest.MonkeyPatch) -> None:
    from test_built_copy import REL
    w, messages, handed_back = _checking_window(monkeypatch)
    threads: list[threading.Thread] = []
    def read(rel: updater.Release) -> None:
        threads.append(threading.current_thread())
    monkeypatch.setattr(updater, "preflight", read)
    w.install_update(REL)
    deadline = time.monotonic() + 5
    while not handed_back and time.monotonic() < deadline:
        time.sleep(0.01)
    assert threads and threads[0] is not threading.main_thread()
    assert w.updating and w.downloads == []        # nothing goes on until the answer is back on the window
    handed_back[0][0](*handed_back[0][1:])
    assert not w.updating and w.downloads == [REL] and not messages


@pytest.mark.parametrize("failure", [updater.UpdateError("durable updates require NTFS, found exFAT"),
                                     OSError("disk gone"), RuntimeError("odd")])
def test_a_check_that_fails_in_any_way_is_said_and_gives_the_window_back(
        monkeypatch: pytest.MonkeyPatch, failure: Exception) -> None:
    from test_built_copy import REL
    w, messages, handed_back = _checking_window(monkeypatch)
    def refuse(rel: updater.Release) -> None:
        raise failure
    monkeypatch.setattr(updater, "preflight", refuse)
    w.install_update(REL)
    deadline = time.monotonic() + 5
    while not handed_back and time.monotonic() < deadline:
        time.sleep(0.01)
    handed_back[0][0](*handed_back[0][1:])
    assert not w.updating and w.downloads == []
    assert messages and str(failure) in messages[0]


def test_a_second_press_while_the_installation_is_read_starts_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    from test_built_copy import REL
    w, _messages, handed_back = _checking_window(monkeypatch)
    gate = threading.Event()
    calls: list[int] = []
    def slow(rel: updater.Release) -> None:
        calls.append(1)
        gate.wait(5)
    monkeypatch.setattr(updater, "preflight", slow)
    w.install_update(REL)
    w.install_update(REL)
    gate.set()
    deadline = time.monotonic() + 5
    while not handed_back and time.monotonic() < deadline:
        time.sleep(0.01)
    assert calls == [1] and len(handed_back) == 1


def test_a_bot_started_while_the_installation_was_read_stops_the_update(monkeypatch: pytest.MonkeyPatch) -> None:
    from test_built_copy import REL
    w, messages, handed_back = _checking_window(monkeypatch)
    monkeypatch.setattr(updater, "preflight", returning(None))
    w.install_update(REL)
    deadline = time.monotonic() + 5
    while not handed_back and time.monotonic() < deadline:
        time.sleep(0.01)
    w.runs[7] = object()                       # the player started a run meanwhile
    handed_back[0][0](*handed_back[0][1:])
    assert w.downloads == [] and not w.updating
    assert messages == ["Stop every running bot first, then update."]


def test_a_download_under_way_is_reported_at_once_not_after_the_wait(app: Path) -> None:
    (app / "update").mkdir()
    updater.json.save(str(app / "update" / updater.BUSY), {"pid": os.getppid(), "what": "download", "since": time.time()})
    started = time.monotonic()
    holder = updater.update_holder(5)
    assert holder is not None and time.monotonic() - started < 2
