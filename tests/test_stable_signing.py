# pyright: reportPrivateUsage=false
"""Signed stable releases, mandatory for players: what a copy that lists the stable key does
(updater.signature_setting, update_trust in "mandatory"), CI's signing (sign_release.py ci-sign
--channel master) and the draft release (ci_build.py draft-stable). Every key is a TEST ONLY one;
no network, and gh is a pretend one."""

from __future__ import annotations

import email.utils
import hashlib
import io
import json
import os
import shutil
import time
import types
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import ci_build
import release
import sign_release
import update_test_key as test_key
import verify_release
from conftest import returning
from test_ci_signing import PASSWORD, dev_key, hold, pem, says_no_secret
from test_update_signed_download import Server
from test_updater import home, update_log    # pyright: ignore[reportUnusedImport]
from unclefarmer import settings, update_keys, update_trust, updater
from unclefarmer.update_keys import TrustedKey

__all__ = ["home"]       # the autouse fixture: the app folder in the test's own temp folder

VERSION = "2.0.0"
ASSET = "UncleFarmer-%s.zip" % VERSION
BASE = "https://github.com/o/r/releases/download/v%s/" % VERSION
MANIFEST, SIGNATURE = update_trust.manifest_name(VERSION), update_trust.signature_name(VERSION)
SHA = "0123456789abcdef0123456789abcdef01234567"
RUN, RUN_ID = 740, "49000000740"         # the number of the run that built it, and its id on GitHub
DAY = 24 * 3600


def stable_key(key_id: str = test_key.STABLE) -> TrustedKey:
    return {**test_key.trusted(key_id), "channel": "master"}


BACKUP_KEY = test_key.trusted(test_key.BACKUP, "backup")
UNTIL_NOW: list[TrustedKey] = [dev_key(), BACKUP_KEY]                 # the app before the stable key is made
APP_KEYS: list[TrustedKey] = [*UNTIL_NOW, stable_key()]


@pytest.fixture(autouse=True)
def app_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """The app lists the test keys, as it will list the real ones; nothing may ask the keyboard."""
    hold(monkeypatch, APP_KEYS)
    monkeypatch.setattr(updater, "_accepted_files", {})
    for name in (update_trust.TEST_KEYS_VARIABLE, "GITHUB_OUTPUT", "GITHUB_REPOSITORY", "GITHUB_RUN_ID",
                 *sign_release.SECRETS["dev"], *sign_release.SECRETS["master"]):
        monkeypatch.delenv(name, raising=False)

    def asked(prompt: str = "") -> str:
        raise AssertionError("a keyboard prompt: %s" % prompt)
    monkeypatch.setattr(sign_release.getpass, "getpass", asked)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")


def release_zip(folder: Path, version: str = VERSION, channel: str = "master", extra: str = "") -> str:
    """A pretend build as ci_build.py leaves it: the zip and its build-info.json."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ("UncleFarmer-master-%s-0123456.zip" % version)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Uncle Farmer/UncleFarmer.exe", "exe " + version)
        z.writestr("Uncle Farmer/build.json", json.dumps({"version": version, "channel": channel}))
        z.writestr("Uncle Farmer/data/x.json", "{}" + extra)
    (folder / "build-info.json").write_text(json.dumps({
        "release_version": version, "channel": "master", "commit": SHA, "workflow_run_number": str(RUN),
        "workflow_run_id": RUN_ID, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}), encoding="utf-8")
    return str(path)


def secrets(monkeypatch: pytest.MonkeyPatch, key: str = "", password: str = PASSWORD) -> None:
    for name, value in zip(sign_release.SECRETS["master"], (key or pem(test_key.STABLE), password)):
        monkeypatch.setenv(name, value)


def sign_by_hand(zip_path: str, out: Path, *key_ids: str, sequence: int = RUN, revoked: list[str] | None = None) -> None:
    """sign_release.py sign, with the key files already read."""
    out.mkdir(exist_ok=True)
    sign_release.sign(zip_path, "master", sequence, [], str(out), revoked=revoked,
                      loaded=[(k, test_key.private(k)) for k in key_ids])


# ================================================================ a player's copy
@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Server:
    """GitHub serving a stable release that CI signed today."""
    zip_path, out = release_zip(tmp_path / "ci"), tmp_path / "sign"
    secrets(monkeypatch)
    assert sign_release.ci_sign(zip_path, RUN, str(out), "master", ci_build.sha256_of(zip_path)) == "yes"
    monkeypatch.setattr(updater, "SIGNATURE_TRIES", ((0.0, 10.0), (0.0, 20.0), (0.0, 30.0)))      # no pauses
    s = Server()
    s.date = email.utils.formatdate(time.time(), usegmt=True)
    s.files = {ASSET: Path(zip_path).read_bytes(), MANIFEST: (out / MANIFEST).read_bytes(),
               SIGNATURE: (out / SIGNATURE).read_bytes()}
    monkeypatch.setattr(updater, "_open", s.open)
    return s


def content(server: Server, name: str) -> bytes:
    body = server.files[name]
    assert isinstance(body, bytes)
    return body


def signed_again(server: Server, *key_ids: str, **changed: Any) -> None:
    """The manifest with these fields changed, signed by these keys."""
    manifest = test_key.encode({**json.loads(content(server, MANIFEST)), **changed})
    server.files[MANIFEST], server.files[SIGNATURE] = manifest, test_key.sign(manifest, *key_ids or (test_key.STABLE,))


def offer(server: Server, manifest: bool = True, signature: bool = True) -> updater.Release:
    """What the updater makes of GitHub's answer; the zip's own checksum is always the served one's."""
    def asset(name: str) -> dict[str, Any]:
        return {"name": name, "state": "uploaded", "size": len(content(server, ASSET)) if name == ASSET else 100,
                "browser_download_url": BASE + name, "url": BASE + name}
    rel = updater._stable({"tag_name": "v" + VERSION, "assets": [
        asset(ASSET), *([asset(MANIFEST)] if manifest else []), *([asset(SIGNATURE)] if signature else [])]})
    assert rel is not None
    return {**rel, "sha256": hashlib.sha256(content(server, ASSET)).hexdigest()}


def take(rel: updater.Release, setting: str = "off") -> list[str]:
    """Download and unpack as the window does, with the setting as settings.json holds it; returns
    the warnings."""
    warnings: list[str] = []
    updater.check_offer(rel, setting)
    mode = updater.signature_setting(rel, setting)
    if mode == "off":
        path = updater.download(rel)
    else:
        path = updater.download(rel, signature=mode, warn=warnings.append)
    assert Path(updater.unpack(path), "UncleFarmer.exe").read_text() == "exe " + rel["version"]
    return warnings


def refused(home: Path, rel: updater.Release, match: str, setting: str = "off") -> None:
    """The update stops with these words; nothing of it stays, and the installed copy is as it was."""
    (home / "UncleFarmer.exe").write_text("the installed copy")
    with pytest.raises(updater.UpdateError, match=match):
        take(rel, setting)
    assert (home / "UncleFarmer.exe").read_text() == "the installed copy"
    assert not os.path.exists(updater.NEW) and not os.path.exists(os.path.join(updater.UPDATE, ASSET + ".part"))
    assert "signature ok" not in update_log(home)


def state_file(home: Path) -> Path:
    return home / "logs" / update_trust.STATE_NAME


def remembers(home: Path, **state: Any) -> None:
    state_file(home).write_text(json.dumps(state), encoding="utf-8")


# whatever settings.json holds, the value that once was to skip the check included
SETTINGS = ["off", "warn", "require", "", "no such value", "skip-stable-check", "mandatory"]


@pytest.mark.parametrize("setting", SETTINGS)
def test_a_signed_stable_release_is_taken_and_logged(server: Server, home: Path, setting: str) -> None:
    assert take(offer(server), setting) == []
    assert server.asked == [MANIFEST, SIGNATURE, ASSET]
    assert "signed update %s: signature ok, key %s" % (VERSION, test_key.STABLE) in update_log(home)
    state = update_trust.load_state(str(state_file(home)))
    assert state.channels == {"master": update_trust.Seen(RUN, VERSION)}


@pytest.mark.parametrize("setting", SETTINGS)
@pytest.mark.parametrize("manifest, signature, match", [
    (False, False, "has no signature"), (False, True, "has no signature"), (True, False, "no signature file")])
def test_an_unsigned_stable_release_is_refused_the_first_time_too(server: Server, home: Path, setting: str,
                                                                  manifest: bool, signature: bool, match: str) -> None:
    """Whatever settings.json holds, and before any signed release was ever accepted."""
    rel = offer(server, manifest, signature)
    refused(home, rel, match, setting)
    with pytest.raises(updater.UpdateError, match=match):        # the download itself refuses it too
        updater.download(rel, signature=updater.signature_setting(rel, setting))
    assert server.asked == [] and not state_file(home).exists()


@pytest.mark.parametrize("setting", ["off", "warn", "require"])
def test_until_the_stable_key_is_listed_nothing_changes(server: Server, home: Path, monkeypatch: pytest.MonkeyPatch,
                                                        setting: str) -> None:
    hold(monkeypatch, UNTIL_NOW)
    rel = offer(server, manifest=False, signature=False)
    assert updater.signature_setting(rel, setting) == setting and updater.known_refusal(rel, setting) is None
    warnings = take(rel, setting)
    assert len(warnings) == (1 if setting in ("warn", "require") else 0)
    assert server.asked == [ASSET] and not state_file(home).exists()


def test_the_shipped_list_checks_stable_releases_exactly_when_it_names_their_key() -> None:
    assert update_trust.must_be_signed(update_keys.KEYS)
    shipped = [k for k in update_keys._ENTRIES if k["public_key"]]
    assert update_trust.must_be_signed(shipped) == bool(update_keys.STABLE_PUBLIC_KEY)


@pytest.mark.parametrize("keys, expected", [
    ([], False), (UNTIL_NOW, False), ([stable_key()], True), (APP_KEYS, True),
    ([{**stable_key(), "public_key": "a typing mistake"}], False),
    ([{**stable_key(), "role": "backup"}], False),
    ([{**stable_key(), "valid_until": "2020-01-01T00:00:00Z"}, BACKUP_KEY], True),     # its dates don't end the check
])
def test_which_lists_make_the_check_mandatory(keys: list[TrustedKey], expected: bool) -> None:
    assert update_trust.must_be_signed(keys) == expected


# ---------------------------------------------------------------- what is refused
def bad_signature(s: Server) -> None:
    s.files[SIGNATURE] = test_key.sign(b"something else", test_key.STABLE)


def signed_with(*key_ids: str) -> Callable[[Server], None]:
    return lambda s: signed_again(s, *key_ids)


def signed_as(**changed: Any) -> Callable[[Server], None]:
    return lambda s: signed_again(s, **changed)


def answers(name: str, body: bytes | Exception) -> Callable[[Server], None]:
    def change(s: Server) -> None:
        s.files[name] = body
    return change


def another_zip(s: Server) -> None:
    changed = io.BytesIO(content(s, ASSET))
    with zipfile.ZipFile(changed, "a") as z:
        z.writestr("Uncle Farmer/nobody-signed-this.txt", "x")
    s.files[ASSET] = changed.getvalue()


@pytest.mark.parametrize("setting", ["off", "require"])
@pytest.mark.parametrize("change, match", [
    (bad_signature, "signature is not valid"),
    (signed_with(test_key.OTHER), "doesn't know"),
    (signed_with(test_key.PRIMARY), "doesn't know"),                # the dev builds' key
    (answers(SIGNATURE, b"\xff\x00"), "can't be read"),
    (answers(MANIFEST, b"{}"), "not valid"),
    (answers(MANIFEST, OSError("no connection")), "couldn't be downloaded"),
    (answers(SIGNATURE, TimeoutError("timed out")), "couldn't be downloaded"),
    (signed_as(version="2.0.1"), "for another update"),
    (signed_as(channel="dev"), "for another update"),
    (signed_as(size=5), "for another update"),
    (signed_as(sha256="0" * 64), "not the file that was signed"),
    (signed_as(files={"Uncle Farmer/UncleFarmer.exe": {"size": 9, "sha256": "0" * 64}}), "match the files"),
    (another_zip, "for another update"),
])
def test_a_stable_release_that_is_not_as_signed_is_refused(server: Server, home: Path, change: Callable[[Server], None],
                                                           match: str, setting: str) -> None:
    change(server)
    refused(home, offer(server), match, setting)


def test_a_release_with_two_manifests_is_refused(server: Server, home: Path) -> None:
    rel = offer(server)
    rel["manifests"] = [BASE + MANIFEST] * 2
    refused(home, rel, "more than one")


def test_a_refused_release_can_be_tried_again_and_taken_once_it_is_right(server: Server, home: Path) -> None:
    whole = content(server, MANIFEST)
    server.files[MANIFEST] = OSError("no connection")
    refused(home, offer(server), "couldn't be downloaded")
    server.files[MANIFEST] = whole
    good = content(server, ASSET)
    another_zip(server)
    rel = offer(server)
    rel["size"] = 0                                 # GitHub's list says nothing: only the signature tells
    refused(home, rel, "not the file that was signed")
    server.files[ASSET] = good
    assert take(offer(server)) == []
    assert state_file(home).exists()


def test_a_cancel_stays_a_cancel(server: Server, home: Path) -> None:
    rel = offer(server)
    with pytest.raises(updater.UpdateError, match="^cancelled$"):
        updater.download(rel, lambda done, total: False, signature=updater.signature_setting(rel, "off"))
    assert "FAILED" not in update_log(home)


# ---------------------------------------------------------------- expired, clocks
def at(monkeypatch: pytest.MonkeyPatch, server: Server, days: float, date: bool = True) -> None:
    """That many days later on the PC, and on the server when date."""
    now = time.time() + days * DAY
    server.date = email.utils.formatdate(now, usegmt=True) if date else ""
    monkeypatch.setattr(update_trust, "time", types.SimpleNamespace(time=lambda: now))


@pytest.mark.parametrize("setting", ["off", "warn", "require"])
def test_an_expired_signature_never_blocks_a_stable_update(server: Server, home: Path, setting: str,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    at(monkeypatch, server, 500)
    assert take(offer(server), setting) == []                      # nothing said to the player
    assert "signed update %s: expired, continuing" % VERSION in update_log(home)
    assert "signature ok" not in update_log(home) and not state_file(home).exists()


@pytest.mark.parametrize("files", [True, False])
def test_an_expired_signature_still_holds_the_zip_and_its_files(server: Server, home: Path, files: bool,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    at(monkeypatch, server, 500)
    if files:
        signed_again(server, files={"Uncle Farmer/UncleFarmer.exe": {"size": 9, "sha256": "0" * 64}})
    else:
        another_zip(server)
    refused(home, offer(server), "match the files" if files else "not the file that was signed")


def test_an_expired_signature_by_a_wrong_key_is_refused(server: Server, home: Path,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    at(monkeypatch, server, 500)
    signed_again(server, test_key.OTHER)
    refused(home, offer(server), "doesn't know")


@pytest.mark.parametrize("date", [True, False])
@pytest.mark.parametrize("days", [-3650, 3650])
def test_a_wrong_clock_neither_blocks_nor_opens(server: Server, home: Path, monkeypatch: pytest.MonkeyPatch, days: int,
                                                date: bool) -> None:
    """The PC's clock is ten years off; the server's date is right, or missing."""
    today = server.date
    at(monkeypatch, server, days)
    server.date = today if date else ""
    refused(home, offer(server, False, False), "has no signature")
    assert take(offer(server)) == []


# ---------------------------------------------------------------- what a copy remembers
@pytest.mark.parametrize("broken", [b"", b"{", b"[]", b"\xff\xfe", b'{"channels": 3, "revoked_keys": 4}'])
def test_a_corrupt_memory_changes_nothing(server: Server, home: Path, broken: bytes) -> None:
    state_file(home).write_bytes(broken)
    refused(home, offer(server, False, False), "has no signature")
    assert take(offer(server)) == []
    assert update_trust.load_state(str(state_file(home))).channels["master"].sequence == RUN


def test_a_memory_that_cannot_be_written_stops_nothing(server: Server, home: Path) -> None:
    state_file(home).mkdir()
    assert take(offer(server)) == [] and take(offer(server)) == []
    assert "can't be remembered" in update_log(home)


def test_a_development_copy_moves_to_the_stable_release(server: Server, home: Path) -> None:
    """Each channel has its own numbers: the dev builds' higher ones are no rollback here."""
    remembers(home, channels={"dev": {"sequence": 9000, "version": "1.9.9-dev.9000"}})
    assert take(offer(server)) == []
    channels = update_trust.load_state(str(state_file(home))).channels
    assert channels["dev"].sequence == 9000 and channels["master"].sequence == RUN


def test_a_copy_several_versions_behind_takes_the_newest(server: Server, home: Path) -> None:
    remembers(home, channels={"master": {"sequence": 100, "version": "1.2.6"}})
    assert take(offer(server)) == []


@pytest.mark.parametrize("sequence, version", [(RUN + 1, "1.9.0"), (1, "2.0.1")])
def test_an_older_release_than_one_already_taken_is_refused(server: Server, home: Path, sequence: int,
                                                            version: str) -> None:
    remembers(home, channels={"master": {"sequence": sequence, "version": version}})
    refused(home, offer(server), "older than one")


# ---------------------------------------------------------------- the backup key
def test_the_backup_key_stands_in_for_the_stable_one(server: Server, home: Path) -> None:
    signed_again(server, test_key.BACKUP)
    assert take(offer(server)) == [] and "key %s" % test_key.BACKUP in update_log(home)


def test_a_withdrawn_stable_key_is_refused_and_the_check_stays(server: Server, home: Path) -> None:
    remembers(home, revoked_keys=[test_key.STABLE])
    refused(home, offer(server), "was withdrawn")
    refused(home, offer(server, False, False), "has no signature")
    signed_again(server, test_key.BACKUP)
    assert take(offer(server)) == []


def test_the_backup_key_withdraws_a_leaked_stable_key(server: Server, home: Path) -> None:
    """The thief had pushed the sequence out of reach: the withdrawal brings it back."""
    remembers(home, channels={"master": {"sequence": 10 ** 9, "version": "1.9.9"}})
    signed_again(server, test_key.BACKUP, revoked_keys=[test_key.STABLE])
    assert take(offer(server)) == []
    state = update_trust.load_state(str(state_file(home)))
    assert state.revoked_keys == {test_key.STABLE} and state.channels["master"].sequence == RUN


def test_a_false_release_leaves_no_mark_when_its_files_are_refused(server: Server, home: Path) -> None:
    """Signed with a stolen stable key, for a version out of reach, and refused once unpacked."""
    signed_again(server, sequence=10 ** 9, files={"Uncle Farmer/UncleFarmer.exe": {"size": 9, "sha256": "0" * 64}})
    refused(home, offer(server), "match the files")
    assert not state_file(home).exists()


def test_a_release_is_remembered_once_its_files_passed(server: Server, home: Path) -> None:
    rel = offer(server)
    updater.check_offer(rel, "off")
    path = updater.download(rel, signature="mandatory")
    assert not state_file(home).exists()
    updater.unpack(path)
    assert update_trust.load_state(str(state_file(home))).channels["master"].sequence == RUN


@pytest.mark.parametrize("installed, goes", [("1.2.5", True), ("2.0.1", False)])
def test_a_withdrawal_brings_the_remembered_version_back_too(server: Server, home: Path, installed: str, goes: bool,
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(updater, "installed_version", returning(installed))
    remembers(home, channels={"master": {"sequence": 10 ** 9, "version": "99.0.0"}})
    refused(home, offer(server), "older than one")
    signed_again(server, test_key.BACKUP, revoked_keys=[test_key.STABLE])
    if goes:
        assert take(offer(server)) == []
        assert update_trust.load_state(str(state_file(home))).channels["master"] == update_trust.Seen(RUN, VERSION)
    else:                                           # never below the installed version
        refused(home, offer(server), "older than one")


def test_a_leaked_backup_key_is_withdrawn_by_itself_beside_the_stable_key(server: Server, home: Path) -> None:
    signed_again(server, test_key.STABLE, test_key.BACKUP, revoked_keys=[test_key.BACKUP])
    assert take(offer(server)) == []
    assert update_trust.load_state(str(state_file(home))).revoked_keys == {test_key.BACKUP}
    signed_again(server, test_key.BACKUP)
    assert "was withdrawn" in str(updater.known_refusal(offer(server), "off"))
    signed_again(server, test_key.STABLE)
    assert take(offer(server)) == []


# ---------------------------------------------------------------- no exception
def test_no_setting_skips_the_check_and_an_unknown_one_becomes_off(tmp_path: Path,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings.paths, "SETTINGS", str(path))
    assert settings.load_app()["update_signature"] == "off"
    path.write_text(json.dumps({"update_signature": "skip-stable-check"}), encoding="utf-8")
    assert settings.load_app()["update_signature"] == "off"


BROKEN_ENTRY: Any = {"key_id": "no other field"}


@pytest.mark.parametrize("keys, setting, expected", [
    (APP_KEYS, "off", "mandatory"), (APP_KEYS, "skip-stable-check", "mandatory"),
    ([BROKEN_ENTRY, stable_key()], "off", "mandatory"),
    (UNTIL_NOW, "off", "off"), (UNTIL_NOW, "warn", "warn"), ([], "off", "off"),
])
def test_keys_that_cannot_be_read_do_not_turn_the_check_off(server: Server, home: Path, setting: str, expected: str,
                                                            monkeypatch: pytest.MonkeyPatch,
                                                            keys: list[TrustedKey]) -> None:
    """Whatever is wrong with them, a stable release stays checked while a stable key is listed, and
    nothing changes while none is. A development build goes on as the setting says."""
    hold(monkeypatch, keys)
    monkeypatch.setattr(update_keys, "STABLE_PUBLIC_KEY", "listed" if expected == "mandatory" else "")

    def broken(frozen: bool) -> Any:
        raise RuntimeError("no")
    monkeypatch.setattr(update_trust, "trusted_keys", broken)
    rel = offer(server)
    assert updater.signature_setting(rel, setting) == expected
    assert updater.signature_setting({**rel, "version": "2.0.0-dev.7"}, "off") == "off"
    assert "the keys can't be read" in update_log(home)
    if expected == "mandatory":
        refused(home, rel, "could not be checked", setting)
        assert updater.known_refusal(rel, setting) is None            # says nothing about the release: still offered


# ---------------------------------------------------------------- the two files come first
def test_the_check_before_the_questions_asks_for_the_two_files_only_once(server: Server, home: Path) -> None:
    rel = offer(server)
    assert updater.known_refusal(rel, "off") is None
    assert server.asked == [MANIFEST, SIGNATURE] and not os.path.exists(updater.UPDATE)
    server.files[MANIFEST] = server.files[SIGNATURE] = OSError("no connection any more")
    updater.check_offer(rel, "off")
    assert take(rel) == []                          # the connection of those two files matters no longer
    assert server.asked == [MANIFEST, SIGNATURE, ASSET]
    assert "signature ok" in update_log(home)


def test_after_a_refusal_the_files_are_asked_for_again(server: Server, home: Path) -> None:
    rel = offer(server)
    updater.check_offer(rel, "off")
    signed_again(server, files={"Uncle Farmer/UncleFarmer.exe": {"size": 9, "sha256": "0" * 64}})
    updater._accepted_files.clear()
    refused(home, rel, "match the files")
    assert updater._accepted_files == {}


@pytest.mark.parametrize("fails, goes", [(1, True), (2, True), (3, False)])
@pytest.mark.parametrize("name", [MANIFEST, SIGNATURE])
def test_a_passing_failure_is_tried_again(server: Server, home: Path, monkeypatch: pytest.MonkeyPatch, name: str,
                                          fails: int, goes: bool) -> None:
    left, waits = [TimeoutError("timed out")] * fails, list[float]()

    def open_(url: str, accept: str, timeout: float) -> Any:
        if url.endswith(name):
            waits.append(timeout)
            if left:
                raise left.pop()
        return server.open(url, accept, timeout)
    monkeypatch.setattr(updater, "_open", open_)
    if goes:
        assert take(offer(server)) == []
    else:
        refused(home, offer(server), "couldn't be downloaded")
    assert waits == [10.0, 20.0, 30.0][:min(fails + 1, 3)]
    assert "%s didn't come (try 1 of 3)" % name in update_log(home)


def test_the_tries_wait_longer_each_time() -> None:
    pauses, timeouts = zip(*updater.SIGNATURE_TRIES)
    assert len(pauses) == 3 and pauses[0] == 0 and list(pauses) == sorted(set(pauses))
    assert timeouts[0] == updater.SIGNATURE_TIMEOUT and list(timeouts) == sorted(set(timeouts))


def test_cancel_ends_the_pause_between_two_tries(server: Server, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(updater, "SIGNATURE_TRIES", ((0.0, 10.0), (3600.0, 20.0)))
    server.files[MANIFEST] = TimeoutError("timed out")
    answers = [True, True, True]
    with pytest.raises(updater.UpdateError, match="^cancelled$"):
        updater.download(offer(server), lambda done, total: bool(answers and answers.pop()), signature="mandatory")
    assert server.asked == [MANIFEST] and "FAILED" not in update_log(home)


def test_a_bad_link_is_not_asked_for_three_times(server: Server, home: Path) -> None:
    rel = offer(server)
    rel["manifests"] = ["file:///c:/a.json"]
    refused(home, rel, "couldn't be downloaded")
    assert server.asked == [] and "try 1 of" not in update_log(home)


@pytest.mark.parametrize("change, passing", [
    (bad_signature, False), (signed_with(test_key.OTHER), False), (signed_as(version="2.0.1"), False),
    (answers(MANIFEST, OSError("no connection")), True), (answers(SIGNATURE, TimeoutError("timed out")), True)])
def test_only_a_refusal_for_good_hides_the_offer(server: Server, home: Path, change: Callable[[Server], None],
                                                 passing: bool) -> None:
    change(server)
    why = updater.known_refusal(offer(server), "off")
    assert (why is None) == passing
    assert ("offered all the same" if passing else "is not offered") in update_log(home)
    assert server.asked.count(MANIFEST) == 1                      # one try: this is before the offer


def test_a_fault_of_the_early_check_hides_nothing(server: Server, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object) -> Any:
        raise RuntimeError("no")
    monkeypatch.setattr(updater, "check_offer", broken)
    assert updater.known_refusal(offer(server), "off") is None and "offered all the same" in update_log(home)


@pytest.mark.parametrize("files, antivirus", [
    ({"Uncle Farmer/UncleFarmer.exe": {"size": 9, "sha256": "0" * 64}}, False),        # files nobody signed
    ("a file short", True)])
def test_a_refusal_says_that_the_installed_version_still_works(server: Server, home: Path, files: Any,
                                                               antivirus: bool) -> None:
    if files == "a file short":
        listed = json.loads(content(server, MANIFEST))["files"]
        files = {**listed, "Uncle Farmer/python3.dll": {"size": 1, "sha256": "0" * 64}}
    signed_again(server, files=files)
    refused(home, offer(server), "The version you have still works.*antivirus" if antivirus else
            "The version you have still works. You can try again later")


# ---------------------------------------------------------------- the window
class Shown:
    """The update window's part of the frame, with what it shows and starts."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        pytest.importorskip("wx")
        from test_built_copy import Started, Window
        from unclefarmer.gui.mainparts import updates
        self.errors: list[str] = []
        self.offered: list[tuple[str, bool]] = []
        self.asked: list[str] = []

        def error(parent: object, text: str) -> None:
            self.errors.append(text)

        def call_after(callback: Any, *args: Any) -> None:
            callback(*args)

        def offer_update(rel: updater.Release, at_start: bool) -> None:
            self.offered.append((rel["version"], at_start))

        def ask(*args: object) -> bool:
            self.asked.append("the bots")
            return False
        monkeypatch.setattr(updater, "frozen", returning(True))
        monkeypatch.setattr(updater, "preflight", returning(None))
        monkeypatch.setattr(updates.threading, "Thread", Started)
        monkeypatch.setattr(updates.wx, "CallAfter", call_after)
        monkeypatch.setattr(updates, "error", error)
        monkeypatch.setattr(updates, "ask_warning", ask)
        monkeypatch.setattr(updates.agentfix, "running_pids", returning([]))
        self.frame: Any = Window()
        self.frame.s["update_signature"] = "off"
        monkeypatch.setattr(self.frame, "bots_going", returning(False), raising=False)
        monkeypatch.setattr(self.frame, "offer_update", offer_update, raising=False)
        monkeypatch.setattr(self.frame, "SetStatusText", returning(None), raising=False)


@pytest.fixture
def window(monkeypatch: pytest.MonkeyPatch, server: Server) -> Shown:
    return Shown(monkeypatch)


@pytest.mark.parametrize("change, why", [
    (bad_signature, "signature is not valid"), (signed_with(test_key.OTHER), "doesn't know"),
    (answers(MANIFEST, OSError("no connection")), "couldn't be downloaded")])
def test_the_window_refuses_before_any_bot_or_game_is_stopped(window: Shown, server: Server,
                                                              monkeypatch: pytest.MonkeyPatch,
                                                              change: Callable[[Server], None], why: str) -> None:
    whole = dict(server.files)
    change(server)
    monkeypatch.setattr(window.frame, "bots_going", returning(True), raising=False)
    window.frame.install_update(offer(server))
    assert len(window.errors) == 1 and why in window.errors[0]
    assert window.errors[0].startswith("The update to 2.0.0 can't run: ") and "still works" in window.errors[0]
    assert window.asked == [] and window.frame.downloads == [] and not window.frame.updating
    assert window.frame.said == ["Checking the update"]
    server.files = whole                            # tried again, now right: on to the questions
    window.frame.install_update(offer(server))
    assert window.asked == ["the bots"] and len(window.errors) == 1


def test_the_window_refuses_a_release_without_a_signature(window: Shown, server: Server) -> None:
    window.frame.install_update(offer(server, False, False))
    assert len(window.errors) == 1 and "This update has no signature." in window.errors[0] and server.asked == []


def test_until_the_stable_key_is_listed_the_window_goes_on_as_before(window: Shown, server: Server,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    hold(monkeypatch, UNTIL_NOW)
    rel = offer(server, False, False)
    window.frame.install_update(rel)
    assert window.frame.downloads == [rel] and window.errors == [] and window.frame.said == [] and server.asked == []


@pytest.mark.parametrize("change, offered", [
    (None, True), (signed_with(test_key.OTHER), False), (answers(MANIFEST, OSError("no connection")), True)])
def test_a_release_refused_for_good_is_not_offered_and_the_help_menu_says_why(
        window: Shown, server: Server, home: Path, monkeypatch: pytest.MonkeyPatch,
        change: Callable[[Server], None] | None, offered: bool) -> None:
    if change is not None:
        change(server)
    rel = offer(server)
    monkeypatch.setattr(updater, "latest", returning(rel))
    monkeypatch.setattr(updater, "check", returning(rel))
    monkeypatch.setattr(updater, "installed_version", returning("1.2.5"))
    monkeypatch.setattr(updater, "take_result", returning(None))
    monkeypatch.setattr(updater, "clean", returning(True))
    window.frame.after_update()
    assert window.offered == ([(VERSION, True)] if offered else []) and window.errors == []
    if not offered:
        assert "the update to 2.0.0 is not offered: The update is signed with a key" in update_log(home)
    window.offered.clear()
    window.frame.check_updates()
    assert window.offered == ([(VERSION, False)] if offered else [])
    assert len(window.errors) == (0 if offered else 1)
    assert offered or "can't run: The update is signed with a key this copy doesn't know." in window.errors[0]


# ================================================================ ci-sign --channel master
def run_ci_sign(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, zip_path: str,
                sha256: str | None = None) -> tuple[int, str]:
    """As the workflow's step runs it: (its exit code, what it wrote for the next job). sha256: what
    the build job said, the zip's own unless given."""
    output = tmp_path / "output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    code = sign_release.main(["ci-sign", zip_path, "--channel", "master", "--sequence", str(RUN), "--out",
                              str(tmp_path / "sign"), "--sha256", ci_build.sha256_of(zip_path) if sha256 is None
                              else sha256])
    return code, output.read_text(encoding="utf-8")


def written(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.rglob("*.manifest.*"))


def test_the_stable_secrets_sign_a_stable_release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                  capsys: pytest.CaptureFixture[str]) -> None:
    zip_path = release_zip(tmp_path / "ci")
    secrets(monkeypatch)
    assert run_ci_sign(tmp_path, monkeypatch, zip_path) == (0, "signature=yes\n")
    manifest = json.loads((tmp_path / "sign" / MANIFEST).read_bytes())
    assert (manifest["version"], manifest["channel"], manifest["sequence"]) == (VERSION, "master", RUN)
    lasts = update_trust._moment(manifest["expires_at"]) - update_trust._moment(manifest["issued_at"])
    assert lasts == 400 * DAY
    assert not any(name in os.environ for name in sign_release.SECRETS["master"])
    said = capsys.readouterr().out
    assert "::notice::the stable release is signed with %s" % test_key.STABLE in said
    says_no_secret(said, pem(test_key.STABLE))


@pytest.mark.parametrize("case, message", [
    ("no secrets", "no signing secrets"),
    ("no password", "one of the two secrets is empty"),
    ("no key", "one of the two secrets is empty"),
    ("wrong password", "wrong password"),
    ("another key", "lists no public key"),
    ("an unprotected key", "not protected by a password"),
    ("a mistyped public key", "lists no public key"),
    ("a dev build", "of the dev channel"),
    ("a broken zip", "not a release zip"),
    ("the dev builds' key", "must not be published"),
    ("the backup key", "must not be published"),
    ("a key for both channels", "must not be published"),
])
def test_whatever_stops_a_stable_signing_fails_the_step(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                        capsys: pytest.CaptureFixture[str], case: str,
                                                        message: str) -> None:
    key, password, zip_path = pem(test_key.STABLE), PASSWORD, release_zip(tmp_path / "ci")
    if case in ("no password", "no secrets"):
        password = ""
    if case in ("no key", "no secrets"):
        key = " "
    elif case == "wrong password":
        password += " not"
    elif case == "another key":
        key = pem(test_key.OTHER)
    elif case == "an unprotected key":
        key = pem(test_key.STABLE, password="")
    elif case == "a mistyped public key":
        hold(monkeypatch, [*UNTIL_NOW, {**stable_key(), "public_key": "a typing mistake"}])
    elif case == "a dev build":
        zip_path = release_zip(tmp_path / "dev", "2.0.0-dev.7", "dev")
    elif case == "a broken zip":
        Path(zip_path).write_bytes(b"not a zip")
    elif case == "the dev builds' key":
        key = pem(test_key.PRIMARY)
    elif case == "the backup key":
        key = pem(test_key.BACKUP)
    elif case == "a key for both channels":
        hold(monkeypatch, [*UNTIL_NOW, test_key.trusted(test_key.STABLE)])
    secrets(monkeypatch, key, password)
    assert run_ci_sign(tmp_path, monkeypatch, zip_path) == (1, "signature=refused\n")
    said = capsys.readouterr().out.strip()
    assert said.startswith("::error::") and message in said and len(said.splitlines()) == 1
    assert written(tmp_path) == []
    says_no_secret(said, key.strip())


@pytest.mark.parametrize("sha256, message", [("0" * 64, "not the one the build job made"), ("", "gave no SHA-256")])
def test_a_zip_changed_since_the_build_is_not_signed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                     capsys: pytest.CaptureFixture[str], sha256: str,
                                                     message: str) -> None:
    secrets(monkeypatch)
    assert run_ci_sign(tmp_path, monkeypatch, release_zip(tmp_path / "ci"), sha256) == (1, "signature=refused\n")
    assert message in capsys.readouterr().out and written(tmp_path) == []


def test_an_unexpected_fault_fails_the_step_and_quotes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    def broken(*args: object, **kwargs: object) -> Any:
        raise RuntimeError(PASSWORD)
    monkeypatch.setattr(sign_release, "sign", broken)
    secrets(monkeypatch)
    assert run_ci_sign(tmp_path, monkeypatch, release_zip(tmp_path / "ci"))[0] == 1
    assert capsys.readouterr().out.strip() == "::error::the stable release is not signed: RuntimeError"


@pytest.mark.parametrize("with_secrets", [True, False])
def test_until_the_stable_key_is_listed_a_stable_build_stays_an_artifact(tmp_path: Path, with_secrets: bool,
                                                                         monkeypatch: pytest.MonkeyPatch,
                                                                         capsys: pytest.CaptureFixture[str]) -> None:
    hold(monkeypatch, UNTIL_NOW)
    if with_secrets:
        secrets(monkeypatch)
    assert run_ci_sign(tmp_path, monkeypatch, release_zip(tmp_path / "ci")) == (0, "signature=no\n")
    assert capsys.readouterr().out.startswith("::notice::unclefarmer/update_keys.py lists no key for stable releases")
    assert written(tmp_path) == [] and not any(name in os.environ for name in sign_release.SECRETS["master"])


def test_the_dev_secrets_are_never_used_for_a_stable_release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in zip(sign_release.SECRETS["dev"], (pem(test_key.STABLE), PASSWORD)):
        monkeypatch.setenv(name, value)
    assert run_ci_sign(tmp_path, monkeypatch, release_zip(tmp_path / "ci"))[0] == 1


# ================================================================ draft-stable
class GitHub:
    """The gh CLI as draft-stable uses it: the releases there are, the update_keys.py of each tag or
    commit, the run that built the zip with its artifact, and every command it was given. trouble spoils
    the draft being made; before_list[n] is done right before the list of releases is read again."""

    def __init__(self, folder: Path, keys: list[TrustedKey] | None = None, trouble: str = "",
                 artifact: str = "") -> None:
        self.folder, self.trouble, self.artifact = folder, trouble, artifact
        folder.mkdir()
        self.releases: list[dict[str, Any]] = []
        self.sources = {SHA: "KEYS = %r" % (APP_KEYS if keys is None else keys)}
        self.tags: dict[str, str] = {}
        self.calls: list[list[str]] = []
        self.number = 100
        self.lag = 0
        self.texts: dict[int, str] = {}          # the files of drafts, by their number
        self.before_list: dict[int, Callable[[], object]] = {}
        self.lists = 0
        self.run: dict[str, Any] = {
            "id": int(RUN_ID), "run_number": RUN, "event": "push", "head_branch": "master", "head_sha": SHA,
            "path": ".github/workflows/ci.yml", "repository": {"full_name": "o/r"},
            "head_repository": {"full_name": "o/r"}}

    def add_draft(self, *key_ids: str, sequence: int = RUN) -> dict[str, Any]:
        """An earlier draft of this version, signed by these keys."""
        rel = self.add(VERSION, draft=True, target_commitish="e" * 40, html_url="https://github.com/o/r/releases/x")
        for name, text in ((MANIFEST, json.dumps({"sequence": sequence})),
                           (SIGNATURE, json.dumps({"signatures": [{"key_id": k} for k in key_ids]}))):
            self.number += 1
            self.texts[self.number] = text
            rel["assets"].append({"id": self.number, "name": name})
        return rel

    def add(self, version: str, keys: list[TrustedKey] | None = None, manifest: dict[str, Any] | None = None,
            **over: Any) -> dict[str, Any]:
        """A release; keys: what its copies hold (None: a version from before signing)."""
        self.number += 1
        tag = "v" + version
        rel: dict[str, Any] = {"id": self.number, "tag_name": tag, "draft": False, "prerelease": False, "assets": []}
        if manifest is not None:
            name = update_trust.manifest_name(version)
            (self.folder / name).write_text(json.dumps(manifest), encoding="utf-8")
            rel["assets"].append({"name": name})
        if keys is not None:
            self.sources[tag] = "KEYS = %r" % keys
        rel.update(over)
        self.releases.append(rel)
        return rel

    def __call__(self, args: list[str]) -> str:
        self.calls.append(args)
        if args[:2] == ["release", "create"]:
            return self.create(args)
        if args[:2] == ["release", "download"]:
            shutil.copy(self.folder / args[args.index("--pattern") + 1], args[args.index("--dir") + 1])
            return ""
        if args[:2] == ["run", "download"]:
            assert args[2] == RUN_ID and args[args.index("--name") + 1] == "UncleFarmer-master-2.0.0-0123456"
            if self.artifact:
                shutil.copy(self.artifact, args[args.index("--dir") + 1])
            return ""
        assert args[0] == "api", args
        if args[1:3] == ["--method", "DELETE"]:
            number = int(args[3].rsplit("/", 1)[1])
            self.releases = [r for r in self.releases if r["id"] != number]
            return ""
        return self.read(args[1])

    def read(self, path: str) -> str:
        assert path.startswith("repos/o/r/"), path
        if "/actions/runs/" in path:
            assert path.endswith("/actions/runs/" + RUN_ID)
            return json.dumps(self.run)
        if "/releases/assets/" in path:
            return self.texts[int(path.rsplit("/", 1)[1])]
        if "/releases?" in path:
            self.lists += 1
            self.before_list.get(self.lists, lambda: None)()
            hidden = self.lag > 0 and any(c[:2] == ["release", "create"] for c in self.calls)
            self.lag -= hidden
            return json.dumps([r for r in self.releases if not (hidden and r.get("made_here"))])
        if "/contents/unclefarmer?" in path:
            names = ["updater.py"] + (["update_keys.py"] if path.rsplit("=", 1)[1] in self.sources else [])
            return json.dumps([{"name": n} for n in names])
        if "/contents/unclefarmer/update_keys.py?" in path:
            return self.sources[path.rsplit("=", 1)[1]]
        wanted = "refs/tags/" + path.split("/matching-refs/tags/")[1]
        return json.dumps([{"ref": ref, "object": {"sha": sha}} for tag, sha in self.tags.items()
                           if (ref := "refs/tags/" + tag).startswith(wanted)])

    def create(self, args: list[str]) -> str:
        files = args[3:args.index("--repo")]
        assets: list[dict[str, Any]] = [
            {"name": os.path.basename(f), "state": "uploaded", "size": os.path.getsize(f),
             "digest": "sha256:" + hashlib.sha256(Path(f).read_bytes()).hexdigest(),
             "browser_download_url": BASE + os.path.basename(f), "url": BASE + os.path.basename(f)} for f in files]
        if self.trouble == "a damaged file":
            assets[0]["digest"] = "sha256:" + "0" * 64
        elif self.trouble in ("a missing file", "gh stops halfway"):
            assets.pop()
        elif self.trouble == "a file cut short":
            assets[0].update(size=1, digest=None)
        self.add(args[2][1:], draft="--draft" in args, assets=assets, made_here=True)
        if self.trouble == "gh stops halfway":
            raise SystemExit(1)
        return ""

    def changes(self) -> list[list[str]]:
        """The commands that write."""
        return [c for c in self.calls if c[:2] == ["release", "create"] or "--method" in c or c[1] in ("delete", "edit")]

    def drafts(self) -> list[dict[str, Any]]:
        return [r for r in self.releases if r["draft"]]


@pytest.fixture
def built(tmp_path: Path) -> tuple[str, Path]:
    """The build of a run on master and its signature, as the draft job fetches them."""
    zip_path, out = release_zip(tmp_path / "ci"), tmp_path / "sign"
    sign_by_hand(zip_path, out, test_key.STABLE)
    return zip_path, out


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ci_build, "DRAFT_WAIT", 0.0)


def draft(built: tuple[str, Path], github: GitHub, sha256: str | None = None, **more: Any) -> str:
    """As CI's job makes it; sha256: what the build job said, the zip's own unless given."""
    build = ci_build.stable_build(built[0], RUN_ID, VERSION, SHA, "o/r",
                                  ci_build.sha256_of(built[0]) if sha256 is None else sha256)
    return ci_build.draft_stable(build, str(built[1]), run=github, **more)


def stopped(built: tuple[str, Path], github: GitHub, capsys: pytest.CaptureFixture[str], why: str,
            **more: Any) -> list[str]:
    """The job fails with one error that says why; no draft of this version is left by it. Returns
    the warnings."""
    capsys.readouterr()
    with pytest.raises(SystemExit) as stop:
        draft(built, github, **more)
    assert stop.value.code == 1
    said = capsys.readouterr().out.splitlines()
    errors = [line for line in said if line.startswith("::error::")]
    assert len(errors) == 1 and why in errors[0]
    return [line for line in said if line.startswith("::warning::")]


def test_a_checked_release_becomes_a_draft_with_its_five_files(tmp_path: Path, built: tuple[str, Path],
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.add("1.2.5")                                # from before signing: its copies check nothing
    assert draft(built, github) == "v" + VERSION
    (made,) = github.drafts()
    assert sorted(a["name"] for a in made["assets"]) == sorted(
        [ASSET, ASSET + ".sha256", "build-info.json", MANIFEST, SIGNATURE])
    (create,) = [c for c in github.calls if c[:2] == ["release", "create"]]
    assert "--draft" in create and create[create.index("--target") + 1] == SHA
    assert "--notes" not in create and os.path.isfile(create[create.index("--notes-file") + 1])
    said = capsys.readouterr().out
    assert "signature ok, key %s" % test_key.STABLE in said and "::notice::the draft of v2.0.0 is ready" in said
    assert "::error::" not in said


def test_the_command_reads_what_is_left_out_from_build_info(built: tuple[str, Path], tmp_path: Path,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    github = GitHub(tmp_path / "gh", artifact=built[0])
    monkeypatch.setattr(ci_build.draft_stable, "__defaults__", (github, False))
    command = ["draft-stable", "--zip", built[0], "--signature-dir", str(built[1]), "--repo", "o/r"]
    with pytest.raises(SystemExit):
        ci_build.main(command)                         # by hand, the run has to be named
    assert github.calls == []
    ci_build.main([*command, "--run", RUN_ID])
    assert [r["tag_name"] for r in github.drafts()] == ["v" + VERSION]
    assert ["run", "download"] in [c[:2] for c in github.calls]        # compared with the run's artifact


# ---------------------------------------------------------------- the run that built it
@pytest.mark.parametrize("change, why", [
    ({"head_repository": {"full_name": "someone/r"}}, "source repository is 'someone/r'"),
    ({"head_repository": None}, "source repository is ''"),
    ({"repository": {"full_name": "someone/r"}}, "its repository is 'someone/r'"),
    ({"event": "pull_request"}, "its event is 'pull_request'"),
    ({"head_branch": "dev"}, "its branch is 'dev'"),
    ({"head_sha": "f" * 40}, "its commit is"),
    ({"path": ".github/workflows/other.yml"}, "its workflow is"),
    ({"run_number": RUN + 1}, "build-info.json beside the zip is not of the run"),
])
def test_only_a_run_of_this_repository_on_master_is_signed_or_drafted(
        tmp_path: Path, built: tuple[str, Path], change: dict[str, Any], why: str, capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch) -> None:
    """A pull request from a fork whose branch is called master builds nothing, but shows in the list
    of master's runs; and the build-info.json beside the zip can say anything."""
    github = GitHub(tmp_path / "gh", artifact=built[0])
    github.run.update(change)
    stopped(built, github, capsys, why)
    assert github.changes() == []
    monkeypatch.setattr(ci_build.number_to_sign, "__defaults__", (github,))
    with pytest.raises(SystemExit):
        sign_release.main(["sign", built[0], "--channel", "master", "--run", RUN_ID, "--repo", "o/r", "--key", "a=b",
                           "--out", str(tmp_path / "by-hand")])
    assert why in capsys.readouterr().out and not (tmp_path / "by-hand").exists()


def test_the_run_can_have_been_started_by_hand_and_names_are_compared_without_case(tmp_path: Path,
                                                                                   built: tuple[str, Path]) -> None:
    github = GitHub(tmp_path / "gh")
    github.run.update(event="workflow_dispatch", path=".github/workflows/ci.yml@master",
                      head_repository={"full_name": "O/R"})
    assert draft(built, github) == "v" + VERSION


@pytest.mark.parametrize("case", ["the build job's", "the artifact's", "no zip in the artifact"])
def test_another_zip_than_the_runs_is_not_drafted(tmp_path: Path, built: tuple[str, Path], case: str,
                                                  capsys: pytest.CaptureFixture[str]) -> None:
    artifact = release_zip(tmp_path / "theirs", extra=" ") if case == "the artifact's" else ""
    github = GitHub(tmp_path / "gh", artifact=artifact)
    stopped(built, github, capsys, "the zip is not the one the run", sha256="0" * 64 if case == "the build job's" else "")
    assert github.changes() == []


@pytest.mark.parametrize("sequence", [int(RUN_ID), RUN + 1, RUN - 1])
def test_a_sequence_other_than_the_runs_number_is_not_drafted(tmp_path: Path, built: tuple[str, Path], sequence: int,
                                                              capsys: pytest.CaptureFixture[str]) -> None:
    """The run's id typed instead of its number would make copies refuse every later release."""
    github = GitHub(tmp_path / "gh")
    sign_by_hand(built[0], built[1], test_key.BACKUP, sequence=sequence)
    stopped(built, github, capsys, "signed with the number %d, and its run's is 740" % sequence)
    assert github.changes() == []


@pytest.mark.parametrize("more, why", [
    ([], ""), (["--sequence", str(RUN)], ""), (["--sequence", RUN_ID], "is its run's, 740, not"),
    (["no run"], "needs --run"), (["published"], "already published")])
def test_signing_a_stable_release_by_hand_takes_the_runs_number(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                capsys: pytest.CaptureFixture[str], more: list[str],
                                                                why: str) -> None:
    zip_path = release_zip(tmp_path / "ci")
    github = GitHub(tmp_path / "gh", artifact=zip_path)
    if more == ["published"]:
        github.add(VERSION, APP_KEYS)
    monkeypatch.setattr(ci_build.number_to_sign, "__defaults__", (github,))
    monkeypatch.setattr(sign_release, "load_key", lambda path: test_key.private(test_key.BACKUP))  # pyright: ignore
    command = ["sign", zip_path, "--channel", "master", "--repo", "o/r", "--key", test_key.BACKUP + "=file"]
    command += [] if more == ["no run"] else ["--run", RUN_ID]
    try:
        code = sign_release.main([*command, *(more if more[:1] == ["--sequence"] else [])])
    except SystemExit as stop:
        code = stop.code
    assert code == (1 if why else 0) and why in capsys.readouterr().out
    if why:
        assert written(tmp_path) == []
    else:
        assert json.loads((tmp_path / "ci" / MANIFEST).read_bytes())["sequence"] == RUN


@pytest.mark.parametrize("version, published", [(VERSION, True), ("2.0.1", False), ("1.2.5", True), ("2.0.2", False)])
def test_the_workflow_is_told_whether_the_version_is_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str,
                                                         published: bool, capsys: pytest.CaptureFixture[str]) -> None:
    github, output = GitHub(tmp_path / "gh"), tmp_path / "output.txt"
    github.add(VERSION)
    github.add("1.2.5")
    github.add("2.0.2", draft=True)
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setattr(ci_build.say_published, "__defaults__", (None, github))
    ci_build.main(["is-published", "--version", version])
    assert output.read_text(encoding="utf-8") == "published=%s\n" % ("yes" if published else "no")
    assert ("is already published: this build is not signed" in capsys.readouterr().out) == published


def test_a_question_without_a_stable_version_is_an_error(tmp_path: Path) -> None:
    for version, repo in (("", "o/r"), ("2.0.0-dev.7", "o/r"), (VERSION, "")):
        with pytest.raises(SystemExit):
            ci_build.say_published(version, repo, GitHub(tmp_path / (version + repo.replace("/", "-") + "gh")))


@pytest.mark.parametrize("prerelease", [False, True])
def test_a_published_version_is_left_alone(tmp_path: Path, built: tuple[str, Path], prerelease: bool,
                                           capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.add(VERSION, APP_KEYS, prerelease=prerelease)
    github.add(VERSION, draft=True)
    assert draft(built, github) == ""
    assert github.changes() == [] and len(github.releases) == 2
    assert "::notice::v2.0.0 is already published: nothing is made or changed" in capsys.readouterr().out


def test_only_the_drafts_of_the_same_version_are_replaced(tmp_path: Path, built: tuple[str, Path]) -> None:
    github = GitHub(tmp_path / "gh")
    kept = [github.add("1.2.5"), github.add("2.0.1", draft=True), github.add("2.0.0-dev.7", prerelease=True),
            github.add("1.2.6", draft=True)]
    # one gh left halfway, one of an earlier run, one of this very run tried again
    old = [github.add(VERSION, draft=True), github.add_draft(test_key.STABLE, sequence=RUN - 1),
           github.add_draft(test_key.STABLE)]
    draft(built, github)
    assert [c[3] for c in github.calls if "DELETE" in c] == ["repos/o/r/releases/%d" % r["id"] for r in old]
    assert all(r in github.releases for r in kept) and len(github.releases) == len(kept) + 1


@pytest.mark.parametrize("signers, sequence, why", [
    ([test_key.STABLE], RUN + 1, "is of a later run (number 741, this one is 740)"),          # an old run, run again
    ([test_key.BACKUP], RUN - 1, "was signed by hand (%s)" % test_key.BACKUP),
    ([test_key.STABLE, test_key.BACKUP], RUN, "was signed by hand"),
    (["a key this version no longer lists"], RUN - 1, "was signed by hand"),
])
def test_a_draft_worth_keeping_is_never_replaced(tmp_path: Path, built: tuple[str, Path], signers: list[str],
                                                 sequence: int, why: str, capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    kept = github.add_draft(*signers, sequence=sequence)
    warning = stopped(built, github, capsys, why)[-1]
    assert "another draft of v2.0.0 is still on GitHub, made earlier from commit eeeeeee: https://" in warning
    assert github.releases == [kept] and github.changes() == []


@pytest.mark.parametrize("moment", [2, 3])
def test_a_version_published_meanwhile_is_left_alone(tmp_path: Path, built: tuple[str, Path], moment: int,
                                                     capsys: pytest.CaptureFixture[str]) -> None:
    """Someone publishes the earlier draft while this one is being checked, at each look at the list:
    before the drafts are judged, and right before they are taken away."""
    github = GitHub(tmp_path / "gh")
    earlier = github.add_draft(test_key.STABLE, sequence=RUN - 1)
    another = github.add(VERSION, draft=True)
    github.before_list[moment] = lambda: earlier.update(draft=False)
    assert draft(built, github) == ""
    assert earlier in github.releases and not any(c[:2] == ["release", "create"] for c in github.calls)
    assert (another in github.releases) == (moment == 2)
    assert "is already published: nothing is made or changed" in capsys.readouterr().out


def test_the_list_is_read_once_more_right_before_the_draft_is_made(tmp_path: Path, built: tuple[str, Path],
                                                                   capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.add_draft(test_key.STABLE)
    github.before_list[4] = lambda: github.add(VERSION)
    assert draft(built, github) == ""
    assert not any(c[:2] == ["release", "create"] for c in github.calls)
    assert "is already published: nothing is made or changed" in capsys.readouterr().out


def test_a_newer_version_published_meanwhile_stops_the_draft(tmp_path: Path, built: tuple[str, Path],
                                                             capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.before_list[2] = lambda: github.add("2.0.1")
    stopped(built, github, capsys, "v2.0.1 is already published")
    assert github.changes() == []


def test_after_a_failure_the_drafts_left_are_named_when_stable_releases_are_signed(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import unclefarmer
    monkeypatch.setattr(unclefarmer, "__version__", VERSION)
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    github = GitHub(tmp_path / "gh")
    github.add("1.2.5")
    monkeypatch.setattr(ci_build.leftover_draft, "__defaults__", (None, github))
    ci_build.main(["leftover-draft"])
    assert capsys.readouterr().out == ""
    github.add_draft(test_key.STABLE)
    ci_build.main(["leftover-draft"])
    said = capsys.readouterr().out
    assert said.startswith("::warning::another draft of v2.0.0") and github.changes() == []
    hold(monkeypatch, UNTIL_NOW)
    ci_build.main(["leftover-draft"])
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("case, why", [
    ("unsigned", "can't read"), ("no signature file", "can't read"), ("another zip", "for another update"),
    ("a wrong key", "doesn't know"), ("the dev builds' key", "doesn't know"), ("altered manifest", "not valid"),
    ("another file list", "match the files"), ("expired", "has already expired"),
    ("a build without the key", "lists no usable key"), ("another commit's build", "describes another build"),
    ("no build-info.json", "can't read"),
])
def test_what_a_players_copy_would_refuse_is_never_drafted(tmp_path: Path, built: tuple[str, Path], case: str,
                                                           why: str, capsys: pytest.CaptureFixture[str]) -> None:
    (zip_path, out), github = built, GitHub(tmp_path / "gh", UNTIL_NOW if case == "a build without the key" else None)
    github.add(VERSION, draft=True)
    fields = json.loads((out / MANIFEST).read_bytes())
    if case == "unsigned":
        out = tmp_path / "nothing"
    elif case == "no signature file":
        (out / SIGNATURE).unlink()
    elif case == "another zip":
        release_zip(tmp_path / "ci", extra=" ")
    elif case == "altered manifest":
        (out / MANIFEST).write_bytes((out / MANIFEST).read_bytes() + b" ")
    elif case == "another commit's build":
        info = tmp_path / "ci" / "build-info.json"
        info.write_text(info.read_text(encoding="utf-8").replace(SHA, "f" * 40), encoding="utf-8")
    elif case == "no build-info.json":
        (tmp_path / "ci" / "build-info.json").unlink()
    elif case != "a build without the key":
        key = {"a wrong key": test_key.OTHER, "the dev builds' key": test_key.PRIMARY}.get(case, test_key.STABLE)
        if case == "another file list":
            fields["files"] = {"Uncle Farmer/UncleFarmer.exe": {"size": 9, "sha256": "0" * 64}}
        elif case == "expired":
            fields["expires_at"] = "2020-01-01T00:00:00Z"
        manifest = test_key.encode(fields)
        (out / MANIFEST).write_bytes(manifest)
        (out / SIGNATURE).write_bytes(test_key.sign(manifest, key))
    stopped((zip_path, out), github, capsys, why)
    assert github.changes() == [] and len(github.drafts()) == 1            # not even the earlier draft


NEW_KEY = "TEST-ONLY-DO-NOT-TRUST-STABLE-2"
AFTER: list[TrustedKey] = [*UNTIL_NOW, stable_key(NEW_KEY)]


def test_a_key_the_players_do_not_have_yet_stops_the_draft(tmp_path: Path, built: tuple[str, Path],
                                                           capsys: pytest.CaptureFixture[str]) -> None:
    """The new key is in the new build, but the copies out there are the ones that check it."""
    github = GitHub(tmp_path / "gh", AFTER)
    github.add("1.2.6", APP_KEYS)
    sign_by_hand(built[0], built[1], NEW_KEY)
    stopped(built, github, capsys, "every copy of v1.2.6, the newest stable release, would refuse 2.0.0")
    assert github.changes() == []
    # signed with the backup key, which both versions know, it goes; the old key can be withdrawn with it
    sign_by_hand(built[0], built[1], test_key.BACKUP, revoked=[test_key.STABLE])
    assert draft(built, github) == "v" + VERSION


def test_older_copies_that_would_be_left_behind_are_named(tmp_path: Path, built: tuple[str, Path],
                                                          capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh", AFTER)
    github.add("1.2.5")
    github.add("1.2.6", APP_KEYS)
    github.add("1.2.10", AFTER)
    sign_by_hand(built[0], built[1], NEW_KEY)
    capsys.readouterr()
    assert draft(built, github) == "v" + VERSION
    (line,) = [x for x in capsys.readouterr().out.splitlines() if x.startswith("::warning::the copies of")]
    assert "v1.2.6 (" in line and "v1.2.5" not in line and "v1.2.10" not in line and "backup key" in line


def test_a_leaked_backup_key_is_replaced_by_a_release_it_signs_beside_the_stable_key(
        tmp_path: Path, built: tuple[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    """The new build lists another backup key; the copies out there still list the leaked one."""
    new_backup = test_key.trusted(test_key.OTHER, "backup")
    github = GitHub(tmp_path / "gh", [dev_key(), new_backup, stable_key()])
    github.add("1.2.6", APP_KEYS)
    github.add_draft(test_key.STABLE)                                       # the one CI made
    sign_by_hand(built[0], built[1], test_key.STABLE, test_key.BACKUP, revoked=[test_key.BACKUP])
    capsys.readouterr()
    assert draft(built, github) == "v" + VERSION and "would refuse" not in capsys.readouterr().out
    assert len(github.drafts()) == 1


def test_development_copies_that_would_be_left_behind_are_named_and_stop_nothing(
        tmp_path: Path, built: tuple[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    """Their players may go back to the Master channel: those copies then check the stable release too."""
    github = GitHub(tmp_path / "gh", AFTER)
    github.add("1.2.6", AFTER)
    github.add("1.2.6-dev.730", UNTIL_NOW, prerelease=True)                 # from before the stable key
    for number in (731, 732):
        github.add("1.2.6-dev.%d" % number, APP_KEYS, prerelease=True,
                   manifest={"sequence": 9000, "version": "1.2.6-dev.%d" % number})
    github.add("1.2.6-dev.733", AFTER, prerelease=True)
    sign_by_hand(built[0], built[1], NEW_KEY)
    capsys.readouterr()
    assert draft(built, github) == "v" + VERSION
    (line,) = [x for x in capsys.readouterr().out.splitlines() if x.startswith("::warning::the copies of")]
    assert "v1.2.6-dev.732, v1.2.6-dev.731 (The update is signed with a key" in line and "older than" not in line
    assert "dev.730" not in line and "dev.733" not in line and "the old key and the new one" in line


def test_both_keys_leave_no_copy_behind(tmp_path: Path, built: tuple[str, Path],
                                        capsys: pytest.CaptureFixture[str]) -> None:
    """The planned replacement of a key: signed by hand with the old one and the new one."""
    github = GitHub(tmp_path / "gh", [*APP_KEYS, stable_key(NEW_KEY)])
    github.add("1.2.6", APP_KEYS)
    github.add("1.2.6-dev.731", APP_KEYS, prerelease=True)
    sign_by_hand(built[0], built[1], test_key.STABLE, NEW_KEY)
    capsys.readouterr()
    assert draft(built, github) == "v" + VERSION and "would refuse" not in capsys.readouterr().out


def test_development_builds_numbered_above_the_release_are_named(tmp_path: Path, built: tuple[str, Path],
                                                                 capsys: pytest.CaptureFixture[str]) -> None:
    """The version was changed on dev before the release: 2.0.0-dev.7 counts as newer than 2.0.0."""
    github = GitHub(tmp_path / "gh")
    github.add("1.9.9-dev.6", prerelease=True)
    github.add("2.0.0-dev.7", prerelease=True)
    assert draft(built, github) == "v" + VERSION
    (line,) = [x for x in capsys.readouterr().out.splitlines() if "count as newer" in x]
    assert line.startswith("::warning::") and "v2.0.0-dev.7." in line and "dev.6" not in line


def test_with_every_key_lost_a_person_can_still_make_the_draft(tmp_path: Path, built: tuple[str, Path],
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    new: list[TrustedKey] = [stable_key(NEW_KEY)]
    github = GitHub(tmp_path / "gh", new)
    github.add("1.2.6", APP_KEYS)
    sign_by_hand(built[0], built[1], NEW_KEY)
    stopped(built, github, capsys, "would refuse")
    assert draft(built, github, strand=True) == "v" + VERSION
    assert "::warning::the copies of these versions would refuse" in capsys.readouterr().out


@pytest.mark.parametrize("theirs, why", [
    ({"sequence": RUN + 1, "version": "1.2.6"}, "older than one"),        # the run numbers started again
    ({"sequence": 1, "version": "1.2.6", "revoked_keys": [test_key.STABLE]}, "was withdrawn"),
])
def test_what_the_newest_copies_remember_counts(tmp_path: Path, built: tuple[str, Path], theirs: dict[str, Any],
                                                why: str, capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.add("1.2.6", APP_KEYS, manifest=theirs)
    stopped(built, github, capsys, why)
    assert github.changes() == []


def test_a_version_older_than_the_newest_release_is_not_drafted(tmp_path: Path, built: tuple[str, Path],
                                                                capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.add("2.0.10", APP_KEYS)
    stopped(built, github, capsys, "v2.0.10 is already published")


@pytest.mark.parametrize("sha, goes", [(SHA, True), ("f" * 40, False)])
def test_a_tag_already_there_must_be_this_commit(tmp_path: Path, built: tuple[str, Path], sha: str, goes: bool,
                                                 capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.tags = {"v2.0.0-dev.7": "e" * 40, "v" + VERSION: sha}
    if goes:
        assert draft(built, github) == "v" + VERSION
    else:
        stopped(built, github, capsys, "already exists on another commit")
        assert github.changes() == []


@pytest.mark.parametrize("trouble", ["a damaged file", "a missing file", "a file cut short"])
def test_a_draft_that_is_not_whole_is_taken_away_again(tmp_path: Path, built: tuple[str, Path], trouble: str,
                                                       capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh", trouble=trouble)
    other = github.add("2.0.1", draft=True)
    stopped(built, github, capsys, "the draft of v2.0.0")
    assert github.releases == [other]


def test_a_draft_gh_could_not_finish_is_taken_away_again(tmp_path: Path, built: tuple[str, Path]) -> None:
    github = GitHub(tmp_path / "gh", trouble="gh stops halfway")
    with pytest.raises(SystemExit):
        draft(built, github)
    assert github.releases == []


@pytest.mark.parametrize("lag, goes", [(2, True), (50, False)])
def test_github_may_list_the_draft_a_little_late(tmp_path: Path, built: tuple[str, Path], lag: int, goes: bool,
                                                 capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.lag = lag
    if goes:
        assert draft(built, github) == "v" + VERSION
    else:
        stopped(built, github, capsys, "0 drafts of v2.0.0")


@pytest.mark.parametrize("version, sha, repo", [("2.0.0-dev.7", SHA, "o/r"), ("2.0", SHA, "o/r"),
                                                (VERSION, "abc", "o/r"), (VERSION, SHA, "")])
def test_a_draft_needs_a_stable_version_a_commit_and_a_repository(tmp_path: Path, built: tuple[str, Path],
                                                                  version: str, sha: str, repo: str) -> None:
    github = GitHub(tmp_path / "gh")
    with pytest.raises(SystemExit):
        ci_build.draft_stable(ci_build.stable_build(built[0], RUN_ID, version, sha, repo), str(built[1]), run=github)
    assert github.calls == []


def test_the_shipped_key_file_is_read_as_a_published_version_has_it(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    github = GitHub(tmp_path / "gh")
    github.sources["v1.2.6"] = Path(update_keys.__file__).read_text(encoding="utf-8")
    shipped = [k for k in update_keys._ENTRIES if k["public_key"]]
    assert ci_build.keys_at("v1.2.6", "o/r", github) == shipped and shipped
    assert ci_build.keys_at("v1.2.5", "o/r", github) == []
    github.sources["v1.2.7"] = "\ufeff" + github.sources["v1.2.6"]          # saved with a byte order mark
    assert ci_build.keys_at("v1.2.7", "o/r", github) == shipped


KEY_TEXT = repr(stable_key())


@pytest.mark.parametrize("source, held", [
    ("KEYS: list[dict] = []", 0),                                            # as it was before there was a key
    ("A = 'x'\nKEYS = [%s]" % KEY_TEXT, 1),
    ("_ENTRIES = [%s]\nKEYS = [key for key in _ENTRIES if key[\"public_key\"]]" % KEY_TEXT, 1),
    ("_ENTRIES = [%s]\nKEYS = [key for key in _ENTRIES if ran()]" % KEY_TEXT, None),
    ("KEYS = [key for key in _ENTRIES if key[\"public_key\"]]", None),
    ("KEYS = [dict(%s)]" % KEY_TEXT, None),
    ("KEYS = ran()", None),
    ("KEYS = [ran()]", None),
    ("KEYS = [%s]\nran()" % KEY_TEXT, None),
    ("import os\nKEYS = []", None),
    ("KEYS = []\nKEYS = [%s]" % KEY_TEXT, None),
    ("KEYS = []\nKEYS += [%s]" % KEY_TEXT, None),
    ("KEYS = []\nif True:\n    KEYS.append(1)", None),
    ("KEYS = [{'key_id': 'x'}]", None),
    ("KEYS = [%s]" % KEY_TEXT.replace("'master'", "3"), None),
    ("KEYS = 'none'", None),
    ("A = B = []", None),
    ("", None),
    ("KEYS = [", None),
])
def test_a_moved_tag_runs_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str, held: int | None,
                                  capsys: pytest.CaptureFixture[str]) -> None:
    """The file is only read: written in any other way than ours, it is an error and never a program."""
    def ran() -> Any:
        raise AssertionError("the file of the tag was run")
    import builtins
    monkeypatch.setattr(builtins, "ran", ran, raising=False)
    github = GitHub(tmp_path / "gh")
    github.sources["v1.2.6"] = source
    if held is not None:
        assert ci_build.keys_at("v1.2.6", "o/r", github) == [stable_key()] * held
        return
    with pytest.raises(SystemExit):
        ci_build.keys_at("v1.2.6", "o/r", github)
    assert "::error::the keys in update_keys.py of v1.2.6 can't be read" in capsys.readouterr().out


@pytest.mark.parametrize("changelog, notes, warned", [
    ("# What's new\n\n## 2.0.0\n\n- New \u00e9.\n\n## 1.2.5\n\n- Old.\n", "- New \u00e9.", False),
    ("# What's new\n\n## Unreleased\n\n- Soon.\n\n## 1.2.5\n\n- Old.\n", "- Soon.", True),
    ("# What's new\n\n## 1.2.5\n\n- Old.\n", "Uncle Farmer 2.0.0", True),
    (None, "Uncle Farmer 2.0.0", True),
])
def test_the_drafts_notes_are_the_versions_own(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                               changelog: str | None, notes: str, warned: bool) -> None:
    path = tmp_path / "CHANGELOG.md"
    if changelog is not None:
        path.write_text(changelog, encoding="utf-8")
    assert ci_build.stable_notes(VERSION, str(path)) == notes
    assert ("no section for 2.0.0" in capsys.readouterr().out) == warned


def test_notes_that_are_cut_are_said(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "CHANGELOG.md"
    path.write_text("# What's new\n\n## 2.0.0\n\n" + "- A line of news.\n" * 10000, encoding="utf-8")
    assert len(ci_build.stable_notes(VERSION, str(path)).encode("utf-8")) < ci_build.NOTES_MOST + 100
    assert "the notes of the draft are cut" in capsys.readouterr().out


# ================================================================ release.py
@pytest.mark.parametrize("draft_option", [True, False])
def test_release_py_publishes_nothing_once_stable_releases_are_signed(monkeypatch: pytest.MonkeyPatch,
                                                                      draft_option: bool) -> None:
    def never(*args: object, **kwargs: object) -> Any:
        raise AssertionError("the release went on")
    options = release.Options(version="9.9.9", notes="n", notes_file=None, draft=draft_option, local=False,
                              no_check=False, full=False)
    monkeypatch.setattr(release, "_args", returning(options))
    monkeypatch.setattr(release, "_checked_version", never)
    with pytest.raises(SystemExit, match="signed by CI"):
        release.main()


@pytest.mark.parametrize("keys, local", [(APP_KEYS, True), (UNTIL_NOW, False)])
def test_release_py_still_builds_locally_and_as_before_without_the_key(monkeypatch: pytest.MonkeyPatch,
                                                                       keys: list[TrustedKey], local: bool) -> None:
    class Went(Exception):
        pass

    def on(*args: object) -> Any:
        raise Went
    hold(monkeypatch, keys)
    options = release.Options(version="9.9.9", notes="n", notes_file=None, draft=False, local=local, no_check=False,
                              full=False)
    monkeypatch.setattr(release, "_args", returning(options))
    monkeypatch.setattr(release, "_checked_version", on)
    with pytest.raises(Went):
        release.main()


def test_verify_release_accepts_what_ci_signed(built: tuple[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    assert verify_release.main([built[0], "--manifest", str(built[1] / MANIFEST)]) == 0
    assert "OK: Uncle Farmer 2.0.0 (master channel, sequence 740)" in capsys.readouterr().out
