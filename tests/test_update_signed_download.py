# pyright: reportPrivateUsage=false
"""Signed updates in the download (updater.download): without must_sign it asks and writes nothing
more; with it, the manifest is checked before the zip, the zip against it, then the unpacked files. No
network: _open is replaced, and the keys are the TEST ONLY ones of update_test_key.
test_update_mandatory has the whole way, from the offer to the window, for both channels."""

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
    monkeypatch.setattr(updater, "SIGNATURE_TRIES", ((0.0, updater.SIGNATURE_TIMEOUT),))      # one try, no pause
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


def run(rel: updater.Release | None = None) -> str:
    return updater.download(rel or offer(), must_sign=True)


def refused(rel: updater.Release | None = None, match: str = "") -> None:
    with pytest.raises(updater.UpdateError, match=match):
        run(rel)
    assert not os.path.exists(os.path.join(updater.UPDATE, ZIP_NAME))
    assert not os.path.exists(os.path.join(updater.UPDATE, ZIP_NAME + ".part"))


# ---------------------------------------------------------------- without the check
def test_without_the_check_it_asks_for_the_zip_only_and_touches_no_state(server: Server, home: Path,
                                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """As update_compat.py calls it, once published, on a build that isn't signed yet."""
    def never(*args: object, **kwargs: object) -> Any:
        raise AssertionError("the checking ran without being asked")
    for name in ("SignedDownload", "load_state", "save_state", "trusted_keys"):
        monkeypatch.setattr(update_trust, name, never)
    signed_before(home)
    before = state_file(home).read_bytes()
    server.files[MANIFEST] = b"rubbish"
    assert Path(updater.download(offer())).read_bytes() == ZIP
    assert server.asked == [ZIP_NAME] and state_file(home).read_bytes() == before
    assert "signed" not in update_log(home)


# ---------------------------------------------------------------- a good signed release
def test_a_signed_release_passes_and_is_remembered(server: Server, home: Path) -> None:
    assert Path(run()).read_bytes() == ZIP
    assert server.asked == [MANIFEST, SIGNATURE, ZIP_NAME]
    state = update_trust.load_state(str(state_file(home)))
    assert state.channels["master"] == update_trust.Seen(7, VERSION) and state.last_ok == NOW
    said = [line for line in update_log(home).splitlines() if "signature ok" in line]
    assert len(said) == 1 and said[0].endswith("signed update %s: signature ok, key %s" % (VERSION, PRIMARY))


def test_an_unwritable_state_never_stops_the_update(server: Server, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*args: object) -> None:
        raise OSError("disk full")
    monkeypatch.setattr(update_trust, "save_state", full)
    assert Path(run()).read_bytes() == ZIP
    assert "can't be remembered" in update_log(home)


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


@pytest.mark.parametrize("change, message, before_the_zip", [
    (bad_signature, "signature is not valid", True),
    (unknown_key, "doesn't know", True),
    (truncated, "not valid", True),
    (enormous, "can't be read", True),
    (signed_as(channel="dev"), "for another update", True),
    (signed_as(version="2.0.1"), "for another update", True),
    (signed_as(asset="other.zip"), "for another update", True),
    (signed_as(size=len(ZIP) + 1), "for another update", True),
    (signed_as(min_version="3.0.0"), "older than one", True),
    (lost(MANIFEST, urllib.error.URLError("blocked by a proxy")), "couldn't be downloaded", True),
    (lost(SIGNATURE, urllib.error.HTTPError(BASE, 403, "rate limit", None, None)),   # type: ignore[arg-type]
     "couldn't be downloaded", True),
    (signed_as(sha256="0" * 64), "not the file that was signed", False),
])
def test_what_is_refused(server: Server, home: Path, change: Any, message: str, before_the_zip: bool) -> None:
    change(server)
    refused(match=message)
    assert (ZIP_NAME in server.asked) is not before_the_zip
    assert not state_file(home).exists()
    assert "FAILED" in update_log(home) and "refused" in update_log(home) and "signature ok" not in update_log(home)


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


def test_the_servers_date_wins_over_a_wrong_clock(server: Server, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_trust, "time", types.SimpleNamespace(time=lambda: NOW + 5 * 365 * 86400))
    run()
    assert "signature ok" in update_log(home)


def test_without_a_date_a_week_of_leeway(server: Server, home: Path) -> None:
    server.date = ""
    signed_as(expires_at="2030-05-28T00:00:00Z")(server)
    run()
    assert "signature ok" in update_log(home)


@pytest.mark.parametrize("url", ["file:///etc/passwd", "https://example.com/" + MANIFEST, None])
def test_a_manifest_link_elsewhere_is_never_opened(server: Server, url: object) -> None:
    rel = offer()
    rel["manifests"] = [url]
    refused(rel, "couldn't be downloaded")
    assert server.asked == []


def answering(*answers: bool) -> Callable[[int, int], bool]:
    """A progress callback that says go on for these calls, then Cancel."""
    left = list(answers)

    def progress(done: int, total: int) -> bool:
        return left.pop(0) if left else False
    return progress


def cancelled(progress: Callable[[int, int], bool], home: Path) -> None:
    with pytest.raises(updater.UpdateError, match="^cancelled$"):
        updater.download(offer(), progress=progress, must_sign=True)
    assert not os.path.exists(os.path.join(updater.UPDATE, ZIP_NAME)) and not state_file(home).exists()
    assert "FAILED" not in update_log(home) and "unreachable" not in update_log(home)


@pytest.mark.parametrize("answers, asked", [
    (0, []), (1, [MANIFEST]), (2, [MANIFEST]), (3, [MANIFEST, SIGNATURE]), (4, [MANIFEST, SIGNATURE])])
def test_cancel_is_honoured_around_the_signature_files(server: Server, home: Path, answers: int,
                                                       asked: list[str]) -> None:
    cancelled(answering(*[True] * answers), home)
    assert server.asked == asked                              # never the zip


@pytest.mark.parametrize("name", [MANIFEST, SIGNATURE])
def test_cancel_during_a_wait_that_fails_is_a_cancel(server: Server, home: Path, name: str) -> None:
    server.files[name] = TimeoutError("timed out")
    cancelled(answering(*[True] * (1 if name == MANIFEST else 3)), home)
    assert server.asked[-1] == name


def test_the_signature_files_wait_less_than_the_zip(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []

    def open_(url: str, accept: str, timeout: float) -> Any:
        waits.append(timeout)
        return server.open(url, accept, timeout)
    monkeypatch.setattr(updater, "_open", open_)
    run()
    assert waits == [updater.SIGNATURE_TIMEOUT, updater.SIGNATURE_TIMEOUT, 60]
    assert updater.SIGNATURE_TIMEOUT <= 10


# ---------------------------------------------------------------- an expired manifest
def test_an_expired_manifest_is_only_logged(server: Server, home: Path) -> None:
    signed_as(expires_at="2030-02-01T00:00:00Z")(server)
    assert Path(run()).read_bytes() == ZIP
    assert "expired, continuing" in update_log(home)
    assert "signature ok" not in update_log(home) and not state_file(home).exists()


# ---------------------------------------------------------------- the keys
DATED = [trusted(valid_from="2030-01-01T00:00:00Z", valid_until="2031-01-01T00:00:00Z")]
YEAR = 365 * 86400


@pytest.mark.parametrize("clock, server_date, goes", [
    (NOW, NOW, True), (NOW - YEAR, NOW, True), (NOW + YEAR, NOW, True), (NOW, NOW + 5 * YEAR, False)])
def test_a_keys_dates_are_judged_by_the_servers_date(server: Server, monkeypatch: pytest.MonkeyPatch, clock: float,
                                                     server_date: float, goes: bool) -> None:
    monkeypatch.setattr(update_trust, "KEYS", DATED)
    monkeypatch.setattr(update_trust, "time", types.SimpleNamespace(time=lambda: clock))
    server.date = email.utils.formatdate(server_date, usegmt=True)
    if goes:
        run()
    else:
        refused(match="isn't valid at this date")


def test_a_fault_of_the_checking_refuses(server: Server, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object, **kwargs: object) -> Any:
        raise TypeError("injected")
    monkeypatch.setattr(update_trust, "verify", broken)
    refused(match="could not be checked")
    assert "injected" in update_log(home) and not state_file(home).exists()


def test_nothing_goes_on_without_a_manifest_that_passed(home: Path) -> None:
    signed = update_trust.SignedDownload(keys=KEYS, state_path=str(state_file(home)), version=VERSION, channel="master",
                                         asset=ZIP_NAME, size=0, log=lambda text, level: None)
    with pytest.raises(update_trust.TrustError, match="could not be checked"):
        signed.check_zip(len(ZIP), hashlib.sha256(ZIP).hexdigest())
    with pytest.raises(update_trust.TrustError, match="could not be checked"):
        signed.check_tree(str(home))


def test_one_good_signature_is_enough(server: Server) -> None:
    manifest = server.files[MANIFEST]
    assert isinstance(manifest, bytes)
    for signers in ((PRIMARY, BACKUP), (OTHER, PRIMARY), (BACKUP, OTHER)):
        server.files[SIGNATURE] = sign(manifest, *signers)
        run()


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


@pytest.mark.parametrize("must_sign", [True, False])
@pytest.mark.parametrize("files", [listed(CONTENT), None])
def test_the_signed_files_unpack(server: Server, must_sign: bool, files: object) -> None:
    folder = updater.unpack(updater.download(publish(server, files), must_sign=must_sign))
    assert Path(folder, "UncleFarmer.exe").read_bytes() == b"program"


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
def test_other_files_are_refused(server: Server, home: Path, files: object) -> None:
    path = run(publish(server, files))
    for _again in range(2):        # a second try on the same zip is checked too
        with pytest.raises(updater.UpdateError, match="doesn't match the files"):
            updater.unpack(path)
        assert not os.path.exists(updater.NEW)
    assert "tree, refused" in update_log(home) and "signature ok" not in update_log(home)


def test_ok_is_logged_once_the_unpacked_files_passed_too(server: Server, home: Path) -> None:
    path = run(publish(server, listed(CONTENT)))
    assert "signature ok" not in update_log(home)       # the manifest and the zip passed, the files are still to see
    updater.unpack(path)
    assert update_log(home).count("signature ok") == 1


def test_an_unchecked_download_forgets_an_earlier_checked_one(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    rel = publish(server, {})
    run(rel)
    path = updater.download(rel)

    def never(*args: object) -> None:
        raise AssertionError("the files were checked without being asked")
    monkeypatch.setattr(update_trust, "check_files", never)
    assert updater.unpack(path)


def test_a_fault_while_comparing_the_files(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    def locked(*args: object) -> None:
        raise PermissionError("in use")
    monkeypatch.setattr(update_trust, "check_files", locked)
    path = run(publish(server, listed(CONTENT)))
    with pytest.raises(updater.UpdateError, match="could not be checked"):
        updater.unpack(path)


@pytest.mark.parametrize("files", [
    [], "all", {"a": 3}, {"a": {"size": "1", "sha256": "0" * 64}}, {"a": {"size": -1, "sha256": "0" * 64}},
    {"a": {"size": 1, "sha256": "zz"}}, {"a": {"size": 1}}])
def test_a_misshapen_file_list_is_unreadable(server: Server, files: object) -> None:
    with pytest.raises(updater.UpdateError, match="can't be read"):
        run(publish(server, files))
    assert ZIP_NAME not in server.asked


# ---------------------------------------------------------------- the warnings an older copy left
def kept(home: Path) -> Path:
    """As 1.2.5-dev.735 and the builds after it wrote it, up to the first that refuses instead."""
    return home / "logs" / updater.WARNINGS_NAME


def leave(home: Path, version: str, warnings: object) -> None:
    kept(home).write_text(json.dumps({"version": version, "warnings": warnings}), encoding="utf-8")


def test_what_an_older_copy_found_wrong_is_taken_once(home: Path) -> None:
    assert updater.take_warnings("2.0.1") == []
    leave(home, "2.0.1", ["Not signed.", 1, None, "Not this one either."])
    assert updater.take_warnings("2.0.1") == ["Not signed.", "Not this one either."]
    assert updater.take_warnings("2.0.1") == [] and not kept(home).exists()


def test_what_was_said_of_another_version_is_dropped(home: Path) -> None:
    """That update didn't happen, and no copy replaces the file any more."""
    leave(home, "2.0.1", ["Not signed."])
    assert updater.take_warnings("2.0.2") == [] and not kept(home).exists()


@pytest.mark.parametrize("content", [b"", b"{", b"[]", b"\xff", b"[" * 100000, b'{"version": "2.0.1"}',
                                     b'{"version": "2.0.1", "warnings": "Not signed."}',
                                     b'{"warnings": ["Not signed."]}'])
def test_a_broken_warnings_file_says_nothing_and_goes(home: Path, content: bytes) -> None:
    kept(home).write_bytes(content)
    assert updater.take_warnings("2.0.1") == [] and not kept(home).exists()


def test_a_warnings_file_that_cannot_be_read_or_removed_stops_nothing(home: Path,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    kept(home).mkdir()                          # a folder in its place
    assert updater.take_warnings("2.0.1") == []
    kept(home).rmdir()
    leave(home, "2.0.1", ["Not signed."])

    def locked(path: str) -> None:
        raise PermissionError("in use")
    monkeypatch.setattr(updater.os, "remove", locked)
    assert updater.take_warnings("2.0.1") == ["Not signed."]
    assert "can't be removed" in update_log(home)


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


def test_the_log_of_a_refused_release_can_be_told_from_a_taken_one(server: Server, home: Path) -> None:
    unknown_key(server)
    with contextlib.suppress(updater.UpdateError):
        run()
    assert "signed update %s: unknown_key, refused" % VERSION in update_log(home)
