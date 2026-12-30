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
RUN = 740
DAY = 24 * 3600
WAY_OUT = update_trust.WAY_OUT


def stable_key(key_id: str = test_key.STABLE) -> TrustedKey:
    return {**test_key.trusted(key_id), "channel": "master"}


BACKUP_KEY = test_key.trusted(test_key.BACKUP, "backup")
UNTIL_NOW: list[TrustedKey] = [dev_key(), BACKUP_KEY]                 # the app before the stable key is made
APP_KEYS: list[TrustedKey] = [*UNTIL_NOW, stable_key()]


@pytest.fixture(autouse=True)
def app_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """The app lists the test keys, as it will list the real ones; nothing may ask the keyboard."""
    hold(monkeypatch, APP_KEYS)
    for name in (update_trust.TEST_KEYS_VARIABLE, "GITHUB_OUTPUT", "GITHUB_REPOSITORY",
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
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}), encoding="utf-8")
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
    assert sign_release.ci_sign(zip_path, RUN, str(out), "master") == "yes"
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
    updater.refuse_unsigned(rel, setting)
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


SETTINGS = ["off", "warn", "require", "", "no such value", "Skip-stable-check", "mandatory"]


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


@pytest.mark.parametrize("setting", ["off", "warn", "require", WAY_OUT])
def test_until_the_stable_key_is_listed_nothing_changes(server: Server, home: Path, monkeypatch: pytest.MonkeyPatch,
                                                        setting: str) -> None:
    hold(monkeypatch, UNTIL_NOW)
    rel = offer(server, manifest=False, signature=False)
    assert updater.signature_setting(rel, setting) == ("off" if setting == WAY_OUT else setting)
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


# ---------------------------------------------------------------- the way out
def test_the_way_out_skips_the_check_of_stable_releases_only(server: Server, home: Path) -> None:
    bad_signature(server)
    assert take(offer(server), WAY_OUT) == []
    assert server.asked == [ASSET] and not state_file(home).exists()
    assert 'not checked, update_signature is "skip-stable-check"' in update_log(home)
    dev: updater.Release = {**offer(server), "version": "2.0.0-dev.7"}
    assert updater.signature_setting(dev, WAY_OUT) == "warn"


def test_the_way_out_survives_in_settings_json_and_is_never_the_default(tmp_path: Path,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings.paths, "SETTINGS", str(path))
    assert settings.load_app()["update_signature"] == "off"
    path.write_text(json.dumps({"update_signature": WAY_OUT}), encoding="utf-8")
    held = settings.load_app()
    assert held["update_signature"] == WAY_OUT
    held["skip_version"] = "1.0.0"
    settings.save_app(held)
    assert json.loads(path.read_text(encoding="utf-8"))["update_signature"] == WAY_OUT
    path.write_text(json.dumps({"update_signature": "skip"}), encoding="utf-8")
    assert settings.load_app()["update_signature"] == "off"


def test_the_window_refuses_an_unsigned_release_before_the_games_are_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("wx")
    from test_built_copy import REL, Started, Window
    from unclefarmer.gui.mainparts import updates
    errors: list[str] = []

    def error(parent: object, text: str) -> None:
        errors.append(text)

    def call_after(callback: Any, *args: Any) -> None:
        callback(*args)
    monkeypatch.setattr(updater, "frozen", returning(True))
    monkeypatch.setattr(updater, "preflight", returning(None))
    monkeypatch.setattr(updates.threading, "Thread", Started)
    monkeypatch.setattr(updates.wx, "CallAfter", call_after)
    monkeypatch.setattr(updates, "error", error)
    monkeypatch.setattr(updates.agentfix, "running_pids", returning([]))
    frame: Any = Window()
    frame.s["update_signature"] = "off"
    monkeypatch.setattr(frame, "bots_going", returning(False), raising=False)
    frame.install_update(REL)
    assert len(errors) == 1 and "This update has no signature." in errors[0]
    assert frame.downloads == [] and not frame.updating
    signed: updater.Release = {**REL, "manifests": ["m"], "signatures": ["s"]}
    frame.install_update(signed)                    # tried again, now signed: on to the download
    assert frame.downloads == [signed] and len(errors) == 1


# ================================================================ ci-sign --channel master
def run_ci_sign(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, zip_path: str) -> tuple[int, str]:
    """As the workflow's step runs it: (its exit code, what it wrote for the next job)."""
    output = tmp_path / "output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    code = sign_release.main(["ci-sign", zip_path, "--channel", "master", "--sequence", str(RUN), "--out",
                              str(tmp_path / "sign")])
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
    commit, and every command it was given. trouble spoils the draft being made."""

    def __init__(self, folder: Path, keys: list[TrustedKey] | None = None, trouble: str = "") -> None:
        self.folder, self.trouble = folder, trouble
        folder.mkdir()
        self.releases: list[dict[str, Any]] = []
        self.sources = {SHA: "KEYS = %r" % (APP_KEYS if keys is None else keys)}
        self.tags: dict[str, str] = {}
        self.calls: list[list[str]] = []
        self.number = 100
        self.lag = 0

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
        assert args[0] == "api", args
        if args[1:3] == ["--method", "DELETE"]:
            number = int(args[3].rsplit("/", 1)[1])
            self.releases = [r for r in self.releases if r["id"] != number]
            return ""
        return self.read(args[1])

    def read(self, path: str) -> str:
        assert path.startswith("repos/o/r/"), path
        if "/releases?" in path:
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


def draft(built: tuple[str, Path], github: GitHub, **more: Any) -> str:
    return ci_build.draft_stable(built[0], VERSION, SHA, str(built[1]), repo="o/r", run=github, **more)


def stopped(built: tuple[str, Path], github: GitHub, capsys: pytest.CaptureFixture[str], why: str) -> None:
    """The job fails with one error that says why; no draft of this version is left by it."""
    capsys.readouterr()
    with pytest.raises(SystemExit) as stop:
        draft(built, github)
    assert stop.value.code == 1
    errors = [line for line in capsys.readouterr().out.splitlines() if line.startswith("::error::")]
    assert len(errors) == 1 and why in errors[0]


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
    github = GitHub(tmp_path / "gh")
    monkeypatch.setattr(ci_build.draft_stable, "__defaults__", (None, github, False))
    ci_build.main(["draft-stable", "--zip", built[0], "--signature-dir", str(built[1]), "--repo", "o/r"])
    assert [r["tag_name"] for r in github.drafts()] == ["v" + VERSION]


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
    old = [github.add(VERSION, draft=True), github.add(VERSION, draft=True)]
    draft(built, github)
    assert [c[3] for c in github.calls if "DELETE" in c] == ["repos/o/r/releases/%d" % r["id"] for r in old]
    assert all(r in github.releases for r in kept) and len(github.releases) == len(kept) + 1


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
        ci_build.draft_stable(built[0], version, sha, str(built[1]), repo=repo, run=github)
    assert github.calls == []


def test_the_shipped_key_file_is_read_as_a_published_version_has_it(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    github = GitHub(tmp_path / "gh")
    github.sources["v1.2.6"] = Path(update_keys.__file__).read_text(encoding="utf-8")
    shipped = [k for k in update_keys._ENTRIES if k["public_key"]]
    assert ci_build.keys_at("v1.2.6", "o/r", github) == shipped and shipped
    assert ci_build.keys_at("v1.2.5", "o/r", github) == []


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
