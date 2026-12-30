# pyright: reportPrivateUsage=false
"""Signed updates in the download (updater.download): off asks and writes nothing more; warn and
require check the manifest before the zip and the zip against it. No network: _open is replaced,
and the keys are the TEST ONLY ones of update_test_key."""

from __future__ import annotations

import contextlib
import datetime
import email.utils
import hashlib
import io
import json
import os
import types
import urllib.error
import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from conftest import returning
from test_updater import Resp, home, update_log    # pyright: ignore[reportUnusedImport]
from unclefarmer import update_keys, update_trust, updater
from update_test_key import BACKUP, KEYS, OTHER, PRIMARY, ZIP, encode, fields, sign, trusted

__all__ = ["home"]       # the autouse fixture: the app folder in the test's own temp folder

VERSION = "2.0.0"
BASE = "https://github.com/o/r/releases/download/v2.0.0/"
NOW = datetime.datetime(2030, 6, 1, tzinfo=datetime.timezone.utc).timestamp()


class Server:
    """The files behind the release's links, and every address asked for."""

    def __init__(self) -> None:
        self.files: dict[str, bytes | Exception] = {}
        self.asked: list[str] = []
        self.date = email.utils.formatdate(NOW, usegmt=True)

    def open(self, url: str, accept: str, timeout: float) -> Resp:
        name = url.rsplit("/", 1)[1]
        self.asked.append(name)
        body = self.files[name]
        if isinstance(body, Exception):
            raise body
        return Resp(body, {"Date": self.date, "Content-Length": str(len(body))})


ZIP_NAME = "UncleFarmer-2.0.0.zip"
MANIFEST = update_trust.manifest_name(VERSION)
SIGNATURE = update_trust.signature_name(VERSION)


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Server:
    s = Server()
    manifest = encode(fields())
    s.files = {ZIP_NAME: ZIP, MANIFEST: manifest, SIGNATURE: sign(manifest)}
    monkeypatch.setattr(updater, "_open", s.open)
    monkeypatch.setattr(update_keys, "KEYS", list(KEYS))
    monkeypatch.setattr(update_trust, "KEYS", list(KEYS))
    monkeypatch.setattr(update_trust, "time", types.SimpleNamespace(time=lambda: NOW))
    monkeypatch.delenv(update_trust.TEST_KEYS_VARIABLE, raising=False)
    return s


def offer(manifest: bool = True, signature: bool = True, digest: bool = True) -> updater.Release:
    rel: updater.Release = {"version": VERSION, "tag": "v" + VERSION, "notes": "", "asset": ZIP_NAME,
                            "size": len(ZIP), "url": BASE + ZIP_NAME,
                            "sha256": hashlib.sha256(ZIP).hexdigest() if digest else ""}
    if manifest:
        rel["manifests"] = [BASE + MANIFEST]
    if signature:
        rel["signatures"] = [BASE + SIGNATURE]
    return rel


def state_file(home: Path) -> Path:
    return home / "logs" / update_trust.STATE_NAME


def signed_before(home: Path, sequence: int = 1, version: str = "1.0.0") -> None:
    state_file(home).write_text(json.dumps({"channels": {"master": {"sequence": sequence, "version": version}}}))


def run(mode: str, rel: updater.Release | None = None) -> tuple[str, list[str]]:
    warnings: list[str] = []
    return updater.download(rel or offer(), signature=mode, warn=warnings.append), warnings


def refused(rel: updater.Release | None = None, match: str = "") -> None:
    with pytest.raises(updater.UpdateError, match=match):
        run("require", rel)
    assert not os.path.exists(os.path.join(updater.UPDATE, ZIP_NAME))
    assert not os.path.exists(os.path.join(updater.UPDATE, ZIP_NAME + ".part"))


# ---------------------------------------------------------------- off
@pytest.mark.parametrize("mode", ["off", "", "Require", "no such mode"])
def test_off_asks_for_the_zip_only_and_touches_no_state(server: Server, home: Path, mode: str,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    def never(*args: object, **kwargs: object) -> Any:
        raise AssertionError("the checking ran while switched off")
    for name in ("SignedDownload", "load_state", "save_state", "trusted_keys"):
        monkeypatch.setattr(update_trust, name, never)
    signed_before(home)
    before = state_file(home).read_bytes()
    server.files[MANIFEST] = b"rubbish"
    path, warnings = run(mode)
    assert Path(path).read_bytes() == ZIP and warnings == []
    assert server.asked == [ZIP_NAME] and state_file(home).read_bytes() == before
    assert "signed" not in update_log(home)


def test_off_is_the_default(server: Server, home: Path) -> None:
    updater.download(offer())
    assert server.asked == [ZIP_NAME] and not state_file(home).exists()


# ---------------------------------------------------------------- a good signed release
@pytest.mark.parametrize("mode", ["warn", "require"])
def test_a_signed_release_passes_and_is_remembered(server: Server, home: Path, mode: str) -> None:
    path, warnings = run(mode)
    assert Path(path).read_bytes() == ZIP and warnings == []
    assert server.asked == [MANIFEST, SIGNATURE, ZIP_NAME]
    state = update_trust.load_state(str(state_file(home)))
    assert state.channels["master"] == update_trust.Seen(7, VERSION) and state.last_ok == NOW
    said = [line for line in update_log(home).splitlines() if "signature ok" in line]
    assert len(said) == 1 and said[0].endswith("signed update %s: signature ok, key %s" % (VERSION, PRIMARY))
    assert " INFO " in said[0]


def test_an_unwritable_state_never_stops_the_update(server: Server, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*args: object) -> None:
        raise OSError("disk full")
    monkeypatch.setattr(update_trust, "save_state", full)
    assert Path(run("require")[0]).read_bytes() == ZIP
    assert "can't be remembered" in update_log(home)


def test_a_broken_state_file_never_refuses(server: Server, home: Path) -> None:
    state_file(home).write_bytes(b"\xff{")
    assert run("require")[1] == []


# ---------------------------------------------------------------- refusals
def bad_signature(s: Server) -> None:
    s.files[SIGNATURE] = sign(b"something else")


def unknown_key(s: Server) -> None:
    s.files[SIGNATURE] = sign(s.files[MANIFEST], OTHER)     # type: ignore[arg-type]


def signed_as(**changed: Any) -> Any:
    def change(s: Server) -> None:
        manifest = encode(fields(**changed))
        s.files[MANIFEST], s.files[SIGNATURE] = manifest, sign(manifest)
    return change


def lost(name: str, error: Exception) -> Any:
    def change(s: Server) -> None:
        s.files[name] = error
    return change


def truncated(s: Server) -> None:
    s.files[MANIFEST] = b'{"format": 1'


def enormous(s: Server) -> None:
    s.files[MANIFEST] = b" " * (update_trust.MOST + 10)


REFUSALS = [
    (bad_signature, "signature is not valid", True),
    (unknown_key, "doesn't know", True),
    (truncated, "not valid", True),
    (enormous, "can't be read", True),
    (signed_as(expires_at="2030-02-01T00:00:00Z"), "expired", True),
    (signed_as(channel="dev"), "for another update", True),
    (signed_as(version="2.0.1"), "for another update", True),
    (signed_as(asset="other.zip"), "for another update", True),
    (signed_as(size=len(ZIP) + 1), "for another update", True),
    (signed_as(min_version="3.0.0"), "older than one", True),
    (lost(MANIFEST, urllib.error.URLError("blocked by a proxy")), "couldn't be downloaded", True),
    (lost(SIGNATURE, urllib.error.HTTPError(BASE, 403, "rate limit", None, None)),   # type: ignore[arg-type]
     "couldn't be downloaded", True),
    (signed_as(sha256="0" * 64), "not the file that was signed", False),
]


@pytest.mark.parametrize("change, message, before_the_zip", REFUSALS)
def test_require_refuses(server: Server, home: Path, change: Any, message: str, before_the_zip: bool) -> None:
    change(server)
    refused(match=message)
    assert (ZIP_NAME in server.asked) is not before_the_zip
    assert not state_file(home).exists()
    assert "FAILED" in update_log(home) and "signature ok" not in update_log(home)


@pytest.mark.parametrize("change, message, before_the_zip", [r for r in REFUSALS if r[1] != "expired"])
def test_warn_says_it_and_goes_on(server: Server, home: Path, change: Any, message: str,
                                  before_the_zip: bool) -> None:
    change(server)
    path, warnings = run("warn")
    assert Path(path).read_bytes() == ZIP
    assert len(warnings) == 1 and message in warnings[0]
    assert not state_file(home).exists()
    assert "continuing" in update_log(home) and "signature ok" not in update_log(home)


def test_a_zip_other_than_the_signed_one_is_refused_even_with_githubs_digest(server: Server) -> None:
    swapped = bytes(reversed(ZIP))
    server.files[ZIP_NAME] = swapped
    rel = offer()
    rel["sha256"] = hashlib.sha256(swapped).hexdigest()
    refused(rel, "not the file that was signed")


def test_an_older_sequence_or_version_is_refused(server: Server, home: Path) -> None:
    signed_before(home, sequence=8, version="1.0.0")
    refused(match="older than one")
    signed_before(home, sequence=1, version="2.0.1")
    refused(match="older than one")


def test_the_servers_date_wins_over_a_wrong_clock(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_trust, "time", types.SimpleNamespace(time=lambda: NOW + 5 * 365 * 86400))
    assert run("require")[1] == []


def test_without_a_date_a_week_of_leeway(server: Server) -> None:
    server.date = ""
    signed_as(expires_at="2030-05-28T00:00:00Z")(server)
    assert run("require")[1] == []


def test_two_manifests_are_ambiguous(server: Server, home: Path) -> None:
    rel = offer()
    rel["manifests"] = [BASE + MANIFEST, BASE + MANIFEST]
    refused(rel, "more than one")
    assert server.asked == []


@pytest.mark.parametrize("url", ["file:///etc/passwd", "https://example.com/" + MANIFEST, None])
def test_a_manifest_link_elsewhere_is_never_opened(server: Server, url: object) -> None:
    rel = offer()
    rel["manifests"] = [url]
    refused(rel, "couldn't be downloaded")
    assert server.asked == []


def test_a_cancel_stays_a_cancel(server: Server) -> None:
    with pytest.raises(updater.UpdateError, match="cancelled"):
        updater.download(offer(), progress=lambda done, total: False, signature="require")


def answering(*answers: bool) -> Callable[[int, int], bool]:
    """A progress callback that says go on for these calls, then Cancel."""
    left = list(answers)

    def progress(done: int, total: int) -> bool:
        return left.pop(0) if left else False
    return progress


def cancelled(mode: str, progress: Callable[[int, int], bool], home: Path) -> None:
    warnings: list[str] = []
    with pytest.raises(updater.UpdateError, match="^cancelled$"):
        updater.download(offer(), progress=progress, signature=mode, warn=warnings.append)
    assert not os.path.exists(os.path.join(updater.UPDATE, ZIP_NAME)) and not state_file(home).exists()
    assert "FAILED" not in update_log(home) and "unreachable" not in update_log(home)


@pytest.mark.parametrize("mode", ["warn", "require"])
@pytest.mark.parametrize("answers, asked", [
    (0, []), (1, [MANIFEST]), (2, [MANIFEST]), (3, [MANIFEST, SIGNATURE]), (4, [MANIFEST, SIGNATURE])])
def test_cancel_is_honoured_around_the_signature_files(server: Server, home: Path, mode: str, answers: int,
                                                       asked: list[str]) -> None:
    cancelled(mode, answering(*[True] * answers), home)
    assert server.asked == asked                              # never the zip


@pytest.mark.parametrize("mode", ["warn", "require"])
@pytest.mark.parametrize("name", [MANIFEST, SIGNATURE])
def test_cancel_during_a_wait_that_fails_is_a_cancel(server: Server, home: Path, mode: str, name: str) -> None:
    server.files[name] = TimeoutError("timed out")
    cancelled(mode, answering(*[True] * (1 if name == MANIFEST else 3)), home)
    assert server.asked[-1] == name


@pytest.mark.parametrize("name", [MANIFEST, SIGNATURE])
def test_warn_asks_once_for_each_file_and_says_what_did_not_come(server: Server, home: Path, name: str) -> None:
    """As the development builds are checked: only a stable release that must be signed is tried again."""
    server.files[name] = TimeoutError("timed out")
    path, warnings = run("warn")
    assert Path(path).read_bytes() == ZIP and len(warnings) == 1 and "couldn't be downloaded" in warnings[0]
    assert "still works" not in warnings[0]            # what a refusal adds has no place in a warning
    assert server.asked == ([MANIFEST, ZIP_NAME] if name == MANIFEST else [MANIFEST, SIGNATURE, ZIP_NAME])


def test_the_signature_files_wait_less_than_the_zip(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []

    def open_(url: str, accept: str, timeout: float) -> Any:
        waits.append(timeout)
        return server.open(url, accept, timeout)
    monkeypatch.setattr(updater, "_open", open_)
    run("require")
    assert waits == [updater.SIGNATURE_TIMEOUT, updater.SIGNATURE_TIMEOUT, 60]
    assert updater.SIGNATURE_TIMEOUT <= 10


# ---------------------------------------------------------------- an expired manifest
def expire(s: Server) -> None:
    signed_as(expires_at="2030-02-01T00:00:00Z")(s)


def test_warn_only_logs_an_expired_manifest(server: Server, home: Path) -> None:
    expire(server)
    path, warnings = run("warn")
    assert Path(path).read_bytes() == ZIP and warnings == []
    assert "expired, continuing" in update_log(home)
    assert "signature ok" not in update_log(home) and not state_file(home).exists()


def test_warn_still_says_another_zip_under_an_expired_manifest(server: Server, home: Path) -> None:
    expire(server)
    swapped = bytes(reversed(ZIP))
    server.files[ZIP_NAME] = swapped
    rel = offer()
    rel["sha256"] = hashlib.sha256(swapped).hexdigest()
    _path, warnings = run("warn", rel)
    assert len(warnings) == 1 and "not the file that was signed" in warnings[0]
    assert "signature ok" not in update_log(home) and not state_file(home).exists()


# ---------------------------------------------------------------- no signature
@pytest.mark.parametrize("has_manifest, has_signature, message", [
    (False, False, "has no signature"), (False, True, "has no signature"), (True, False, "no signature file")])
def test_a_channel_never_signed_only_warns(server: Server, home: Path, has_manifest: bool, has_signature: bool,
                                           message: str) -> None:
    for mode in ("warn", "require"):
        path, warnings = run(mode, offer(has_manifest, has_signature, digest=False))
        assert Path(path).read_bytes() == ZIP and len(warnings) == 1 and message in warnings[0]
    assert not state_file(home).exists() and server.asked == [ZIP_NAME, ZIP_NAME]


@pytest.mark.parametrize("has_manifest, has_signature", [(False, False), (True, False)])
def test_once_signed_a_channel_must_stay_signed(server: Server, home: Path, has_manifest: bool,
                                                has_signature: bool) -> None:
    signed_before(home)
    refused(offer(has_manifest, has_signature), "signature")
    assert server.asked == []
    assert run("warn", offer(has_manifest, has_signature))[1]


# ---------------------------------------------------------------- configuration and faults
def test_require_without_a_key_blocks_nothing(server: Server, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_trust, "KEYS", [])
    path, warnings = run("require")
    assert Path(path).read_bytes() == ZIP and "doesn't know" in warnings[0]
    assert 'acting as "warn"' in update_log(home)


DATED = [trusted(valid_from="2030-01-01T00:00:00Z", valid_until="2031-01-01T00:00:00Z")]
YEAR = 365 * 86400


@pytest.mark.parametrize("clock", [NOW - YEAR, NOW + YEAR])
def test_a_wrong_clock_does_not_turn_require_into_warn(server: Server, home: Path, clock: float,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_trust, "KEYS", DATED)
    monkeypatch.setattr(update_trust, "time", types.SimpleNamespace(time=lambda: clock))
    bad_signature(server)
    refused(match="signature is not valid")
    assert '"require" applies' in update_log(home)


def test_the_servers_date_never_turns_require_into_warn(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_trust, "KEYS", DATED)
    server.date = email.utils.formatdate(NOW + 5 * YEAR, usegmt=True)
    bad_signature(server)
    refused(match="isn't valid at this date")


def test_keys_past_their_date_by_both_clocks_block_nothing(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_trust, "KEYS", [trusted(valid_until="2029-01-01T00:00:00Z")])
    path, warnings = run("require")
    assert Path(path).read_bytes() == ZIP and "isn't valid at this date" in warnings[0]


def test_a_fault_of_the_checking(server: Server, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object, **kwargs: object) -> Any:
        raise TypeError("injected")
    monkeypatch.setattr(update_trust, "verify", broken)
    refused(match="could not be checked")
    path, warnings = run("warn")
    assert Path(path).read_bytes() == ZIP and "could not be checked" in warnings[0]
    assert "injected" in update_log(home) and not state_file(home).exists()


def test_a_backup_key_signs_too(server: Server) -> None:
    server.files[SIGNATURE] = sign(server.files[MANIFEST], PRIMARY, BACKUP)    # type: ignore[arg-type]
    assert run("require")[1] == []


def test_test_keys_only_from_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_trust, "KEYS", [])       # whatever the app's own list holds by now
    path = tmp_path / "keys.json"
    one_channel = {**trusted(BACKUP), "channel": "dev"}
    path.write_text(json.dumps([trusted(OTHER), {"key_id": "half"}, 3, {**trusted(PRIMARY), "channel": 5}, one_channel]))
    monkeypatch.setenv(update_trust.TEST_KEYS_VARIABLE, str(path))
    assert update_trust.trusted_keys(False) == [trusted(OTHER), one_channel]
    assert update_trust.trusted_keys(True) == []
    path.write_text("not json")
    assert update_trust.trusted_keys(False) == []


# ---------------------------------------------------------------- the unpacked files
CONTENT = {"Uncle Farmer/UncleFarmer.exe": b"program", "Uncle Farmer/data/atlas.json": b"{}"}


def listed(content: dict[str, bytes]) -> dict[str, Any]:
    return {name: {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()} for name, data in content.items()}


def publish(server: Server, files: object, content: dict[str, bytes] = CONTENT) -> updater.Release:
    """A real zip of content behind the links, with a signed manifest that lists files (None: none)."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, data in content.items():
            z.writestr(name, data)
    body = buffer.getvalue()
    extra = {} if files is None else {"files": files}
    manifest = encode(fields(size=len(body), sha256=hashlib.sha256(body).hexdigest(), **extra))
    server.files = {ZIP_NAME: body, MANIFEST: manifest, SIGNATURE: sign(manifest)}
    rel = offer(digest=False)
    rel["size"] = len(body)
    return rel


def unpacked(mode: str, rel: updater.Release) -> tuple[str, list[str]]:
    warnings: list[str] = []
    return updater.unpack(updater.download(rel, signature=mode, warn=warnings.append)), warnings


@pytest.mark.parametrize("mode", ["off", "warn", "require"])
@pytest.mark.parametrize("files", [listed(CONTENT), None])
def test_the_signed_files_unpack(server: Server, mode: str, files: object) -> None:
    folder, warnings = unpacked(mode, publish(server, files))
    assert Path(folder, "UncleFarmer.exe").read_bytes() == b"program" and warnings == []


EXE_NAME, ATLAS = "Uncle Farmer/UncleFarmer.exe", "Uncle Farmer/data/atlas.json"
OTHER_TREES = [
    listed({**CONTENT, ATLAS: b"[]"}),                          # same size, other bytes
    listed({**CONTENT, ATLAS: b"{ }"}),                         # other size
    listed({EXE_NAME: b"program"}),                             # a file nobody signed
    listed({**CONTENT, "Uncle Farmer/python3.dll": b"dll"}),    # a signed file that isn't there
    listed({EXE_NAME: b"program", "Uncle Farmer/data/Atlas.json": b"{}"}),
    {},
]


@pytest.mark.parametrize("files", OTHER_TREES)
def test_require_refuses_other_files(server: Server, home: Path, files: object) -> None:
    rel = publish(server, files)
    path = updater.download(rel, signature="require")
    for _again in range(2):        # a second try on the same zip is checked too
        with pytest.raises(updater.UpdateError, match="doesn't match the files"):
            updater.unpack(path)
        assert not os.path.exists(updater.NEW)
    assert "tree, refused" in update_log(home)


@pytest.mark.parametrize("files", OTHER_TREES)
def test_warn_says_other_files_and_goes_on(server: Server, files: object) -> None:
    folder, warnings = unpacked("warn", publish(server, files))
    assert Path(folder, "UncleFarmer.exe").is_file()
    assert len(warnings) == 1 and "doesn't match the files" in warnings[0]


def accepted_lines(home: Path) -> int:
    return update_log(home).count("signature ok")


@pytest.mark.parametrize("mode", ["warn", "require"])
def test_ok_is_logged_once_the_unpacked_files_passed_too(server: Server, home: Path, mode: str) -> None:
    path = updater.download(publish(server, listed(CONTENT)), signature=mode)
    assert accepted_lines(home) == 0            # the manifest and the zip passed, the files are still to see
    updater.unpack(path)
    assert accepted_lines(home) == 1


@pytest.mark.parametrize("mode", ["warn", "require"])
def test_other_files_are_never_logged_as_ok(server: Server, home: Path, mode: str) -> None:
    rel = publish(server, OTHER_TREES[0])
    with contextlib.suppress(updater.UpdateError):
        unpacked(mode, rel)
    assert "signed update %s: tree" % VERSION in update_log(home) and accepted_lines(home) == 0


def test_warn_still_says_other_files_under_an_expired_manifest(server: Server, home: Path) -> None:
    rel = publish(server, OTHER_TREES[0])
    manifest = server.files[MANIFEST]
    assert isinstance(manifest, bytes)
    old = encode({**json.loads(manifest), "expires_at": "2030-02-01T00:00:00Z"})
    server.files[MANIFEST], server.files[SIGNATURE] = old, sign(old)
    _folder, warnings = unpacked("warn", rel)
    assert len(warnings) == 1 and "doesn't match the files" in warnings[0]
    assert accepted_lines(home) == 0


# ---------------------------------------------------------------- the warnings kept for after the restart
def kept(home: Path) -> Path:
    return home / "logs" / updater.WARNINGS_NAME


def test_the_warnings_are_taken_once_by_the_version_they_are_about(home: Path) -> None:
    updater.keep_warnings("2.0.1", ["Not signed.", "Not this one either."])
    assert updater.take_warnings("2.0.0") == [] and kept(home).exists()    # the update didn't happen
    assert updater.take_warnings("2.0.1") == ["Not signed.", "Not this one either."]
    assert updater.take_warnings("2.0.1") == [] and not kept(home).exists()


def test_a_download_with_nothing_to_say_removes_earlier_warnings(home: Path) -> None:
    updater.keep_warnings("2.0.1", ["Not signed."])
    updater.keep_warnings("2.0.1", [])
    assert not kept(home).exists() and updater.take_warnings("2.0.1") == []
    updater.keep_warnings("2.0.1", [])          # nothing to remove: nothing said of it
    assert "can't be kept" not in (update_log(home) if (home / "logs" / "updater").exists() else "")


@pytest.mark.parametrize("content", [b"", b"{", b"[]", b"\xff", b"[" * 100000, b'{"version": "2.0.1"}',
                                     b'{"version": "2.0.1", "warnings": "Not signed."}',
                                     b'{"warnings": ["Not signed."]}'])
def test_a_broken_warnings_file_says_nothing(home: Path, content: bytes) -> None:
    kept(home).write_bytes(content)
    assert updater.take_warnings("2.0.1") == []


def test_only_lines_of_text_are_taken(home: Path) -> None:
    kept(home).write_text(json.dumps({"version": "2.0.1", "warnings": [1, None, "Not signed."]}), encoding="utf-8")
    assert updater.take_warnings("2.0.1") == ["Not signed."]


def test_a_warnings_file_that_cannot_be_written_stops_nothing(home: Path) -> None:
    kept(home).mkdir()                          # a folder in its place
    updater.keep_warnings("2.0.1", ["Not signed."])
    updater.keep_warnings("2.0.1", [])
    assert updater.take_warnings("2.0.1") == []
    assert update_log(home).count("can't be kept") == 2


def test_warnings_that_cannot_be_removed_are_still_said(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    updater.keep_warnings("2.0.1", ["Not signed."])

    def locked(path: str) -> None:
        raise PermissionError("in use")
    monkeypatch.setattr(updater.os, "remove", locked)
    assert updater.take_warnings("2.0.1") == ["Not signed."]
    assert "can't be removed" in update_log(home)


def test_off_forgets_an_earlier_signed_download(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    rel = publish(server, {})
    updater.download(rel, signature="require")
    path = updater.download(rel)

    def never(*args: object) -> None:
        raise AssertionError("the files were checked while switched off")
    monkeypatch.setattr(update_trust, "check_files", never)
    assert updater.unpack(path)


def test_a_fault_while_comparing_the_files(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    def locked(*args: object) -> None:
        raise PermissionError("in use")
    monkeypatch.setattr(update_trust, "check_files", locked)
    rel = publish(server, listed(CONTENT))
    with pytest.raises(updater.UpdateError, match="could not be checked"):
        unpacked("require", rel)
    assert "could not be checked" in unpacked("warn", rel)[1][0]


@pytest.mark.parametrize("files", [
    [], "all", {"a": 3}, {"a": {"size": "1", "sha256": "0" * 64}}, {"a": {"size": -1, "sha256": "0" * 64}},
    {"a": {"size": 1, "sha256": "zz"}}, {"a": {"size": 1}}])
def test_a_misshapen_file_list_is_unreadable(server: Server, files: object) -> None:
    with pytest.raises(updater.UpdateError, match="can't be read"):
        updater.download(publish(server, files), signature="require")
    assert ZIP_NAME not in server.asked


# ---------------------------------------------------------------- the release's assets
def asset(name: str, state: str = "uploaded") -> dict[str, Any]:
    return {"name": name, "state": state, "size": 1, "browser_download_url": BASE + name}


@pytest.mark.parametrize("extra, manifests, signatures", [
    ([], None, None),
    ([asset(MANIFEST), asset(SIGNATURE)], 1, 1),
    ([asset(MANIFEST), asset(SIGNATURE, "starter")], 1, None),
    ([asset(MANIFEST), asset(MANIFEST)], 2, None),
    ([asset("UncleFarmer-1.0.0.manifest.json")], None, None),
])
def test_the_release_carries_the_links(extra: Sequence[dict[str, Any]], manifests: int | None,
                                       signatures: int | None) -> None:
    got = updater._stable({"tag_name": "v2.0.0", "assets": [asset(ZIP_NAME), *extra]})
    assert got is not None and got["url"] == BASE + ZIP_NAME
    assert (len(got["manifests"]) if "manifests" in got else None) == manifests
    assert (len(got["signatures"]) if "signatures" in got else None) == signatures


# ---------------------------------------------------------------- the window
@pytest.mark.parametrize("setting", ["off", "warn"])
def test_the_window_passes_the_setting_and_says_the_warnings(monkeypatch: pytest.MonkeyPatch, setting: str) -> None:
    pytest.importorskip("wx")
    from unclefarmer.gui.mainparts import updates
    from test_built_copy import REL, Started, Window
    frame = Window()
    frame.s["update_signature"] = setting
    said: list[str] = []
    calls: list[dict[str, Any]] = []
    applied: list[str] = []

    def download(rel: updater.Release, progress: object, **kwargs: Any) -> str:
        calls.append(kwargs)
        if "warn" in kwargs:
            kwargs["warn"]("Not signed.")
        return "download.zip"

    def call_after(callback: Any, *args: Any) -> None:
        if callback.__name__ == "_update_done":
            callback(*args)

    def say(line: str) -> None:
        said.append(line)

    def apply(rel: object, folder: str, claim: Any) -> None:
        applied.append(folder)
        claim.__exit__(None, None, None)

    monkeypatch.setattr(updates.wx, "ProgressDialog", returning(types.SimpleNamespace(Destroy=lambda: None)))
    monkeypatch.setattr(updates.threading, "Thread", Started)
    monkeypatch.setattr(updates.wx, "CallAfter", call_after)
    monkeypatch.setattr(updater, "download", download)
    monkeypatch.setattr(updater, "unpack", returning("stage"))
    monkeypatch.setattr(frame, "say", say, raising=False)
    monkeypatch.setattr(frame, "_apply_downloaded_update", apply, raising=False)
    updates.UpdatesMixin._download_update(frame, REL)  # type: ignore[arg-type]
    assert applied == ["stage"]
    # a development build, once the app holds a key for them: checked, the setting still "off"
    monkeypatch.setattr(update_trust, "KEYS", [{**trusted(), "channel": "dev"}])
    dev: updater.Release = {**REL, "version": "99.0.0-dev.1"}
    updates.UpdatesMixin._download_update(frame, dev)  # type: ignore[arg-type]
    assert calls.pop()["signature"] == "warn" and said.pop() == "Warning about the update: Not signed."
    assert applied.pop() == "stage"
    # said now, and kept for the copy that starts after the restart
    assert updater.take_warnings("99.0.0-dev.1") == ["Not signed."]
    if setting == "off":
        assert calls == [{}] and said == []
    else:
        assert calls[0]["signature"] == "warn" and said == ["Warning about the update: Not signed."]
