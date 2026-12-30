# pyright: reportPrivateUsage=false
"""What a player's copy does with the releases of a channel whose key it lists: every test runs for
the stable releases and for the development builds, which are checked the same way
(updater.must_be_signed, update_trust.SignedDownload). Every key is a TEST ONLY one, the releases are
signed as CI signs them (sign_release.py ci-sign), and no test uses the network."""

from __future__ import annotations

import email.utils
import hashlib
import io
import json
import os
import time
import types
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

import ci_build
import sign_release
import update_test_key as test_key
from conftest import returning
from test_ci_signing import PASSWORD, dev_key, hold, pem, stable_key
from test_update_signed_download import Server
from test_updater import home, update_log    # pyright: ignore[reportUnusedImport]
from unclefarmer import settings, update_keys, update_trust, updater
from unclefarmer.update_keys import TrustedKey

__all__ = ["home"]       # the autouse fixture: the app folder in the test's own temp folder

RUN = 740                # the number of the run that built the release
DAY = 24 * 3600
BACKUP_KEY = test_key.trusted(test_key.BACKUP, "backup")
APP_KEYS: list[TrustedKey] = [dev_key(), BACKUP_KEY, stable_key()]


@dataclass(frozen=True)
class Kind:
    """The releases of one channel."""
    channel: str
    version: str
    key: str                # the key that signs them
    other_key: str          # the other channel's
    newer: str              # a version after this one
    older: str              # and one before it


KINDS = {"master": Kind("master", "2.0.0", test_key.STABLE, test_key.PRIMARY, "2.0.1", "1.9.0"),
         "dev": Kind("dev", "2.0.0-dev.740", test_key.PRIMARY, test_key.STABLE, "2.0.0-dev.741", "2.0.0-dev.739")}


class GitHub(Server):
    """GitHub serving one release that CI signed today."""

    def __init__(self, kind: Kind, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        super().__init__()
        self.kind = kind
        self.asset = "UncleFarmer-%s.zip" % kind.version
        self.manifest = update_trust.manifest_name(kind.version)
        self.signature = update_trust.signature_name(kind.version)
        self.base = "https://github.com/o/r/releases/download/v%s/" % kind.version
        folder.mkdir()
        zip_path = folder / "built.zip"
        with zipfile.ZipFile(zip_path, "w") as z:
            z.writestr("Uncle Farmer/UncleFarmer.exe", "exe " + kind.version)
            z.writestr("Uncle Farmer/build.json", json.dumps({"version": kind.version, "channel": kind.channel}))
            z.writestr("Uncle Farmer/data/x.json", "{}")
        for name, value in zip(sign_release.SECRETS[kind.channel], (pem(kind.key), PASSWORD)):
            monkeypatch.setenv(name, value)
        digest = ci_build.sha256_of(str(zip_path))
        assert sign_release.ci_sign(str(zip_path), RUN, str(folder), kind.channel, digest) == "yes"
        self.date = email.utils.formatdate(time.time(), usegmt=True)
        self.files = {self.asset: zip_path.read_bytes(), self.manifest: (folder / self.manifest).read_bytes(),
                      self.signature: (folder / self.signature).read_bytes()}

    def content(self, name: str) -> bytes:
        body = self.files[name]
        assert isinstance(body, bytes)
        return body

    def signed_again(self, *key_ids: str, **changed: Any) -> None:
        """The manifest with these fields changed, signed by these keys."""
        manifest = test_key.encode({**json.loads(self.content(self.manifest)), **changed})
        self.files[self.manifest] = manifest
        self.files[self.signature] = test_key.sign(manifest, *key_ids or (self.kind.key,))

    def offer(self, manifest: bool = True, signature: bool = True) -> updater.Release:
        """What the updater makes of GitHub's answer; the zip's own checksum is always the served one's."""
        def asset(name: str) -> dict[str, Any]:
            size = len(self.content(self.asset)) if name == self.asset else 100
            return {"name": name, "state": "uploaded", "size": size, "browser_download_url": self.base + name,
                    "url": self.base + name}
        dev = self.kind.channel == "dev"
        names = [self.asset, *([self.manifest] if manifest else []), *([self.signature] if signature else [])]
        rel = (updater._dev if dev else updater._stable)(
            {"tag_name": "v" + self.kind.version, "prerelease": dev, "assets": [asset(name) for name in names]})
        assert rel is not None
        return {**rel, "sha256": hashlib.sha256(self.content(self.asset)).hexdigest()}


@pytest.fixture(params=list(KINDS))
def kind(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Kind:
    """The channel; the app lists the test keys, as it lists the real ones."""
    hold(monkeypatch, APP_KEYS)
    monkeypatch.setattr(updater, "_accepted_files", {})
    monkeypatch.delenv(update_trust.TEST_KEYS_VARIABLE, raising=False)
    return KINDS[request.param]


@pytest.fixture
def server(kind: Kind, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GitHub:
    monkeypatch.setattr(updater, "SIGNATURE_TRIES", ((0.0, 10.0), (0.0, 20.0), (0.0, 30.0)))      # no pauses
    s = GitHub(kind, tmp_path / "ci", monkeypatch)
    monkeypatch.setattr(updater, "_open", s.open)
    return s


def without_key(kind: Kind) -> list[TrustedKey]:
    """The app before the key of this channel was listed."""
    return [k for k in APP_KEYS if k["key_id"] != kind.key]


def take(rel: updater.Release) -> None:
    """Check, download and unpack as the window does."""
    updater.check_offer(rel)
    path = updater.download(rel, must_sign=updater.must_be_signed(rel))
    assert Path(updater.unpack(path), "UncleFarmer.exe").read_text() == "exe " + rel["version"]


def refused(home: Path, rel: updater.Release, match: str) -> None:
    """The update stops with these words; nothing of it stays, and the installed copy is as it was."""
    (home / "UncleFarmer.exe").write_text("the installed copy")
    with pytest.raises(updater.UpdateError, match=match):
        take(rel)
    assert (home / "UncleFarmer.exe").read_text() == "the installed copy"
    assert not os.path.exists(updater.NEW) and not os.path.exists(os.path.join(updater.UPDATE, rel["asset"] + ".part"))
    assert "signature ok" not in update_log(home)


def state_file(home: Path) -> Path:
    return home / "logs" / update_trust.STATE_NAME


def remembers(home: Path, **state: Any) -> None:
    state_file(home).write_text(json.dumps(state), encoding="utf-8")


def remembered(home: Path) -> update_trust.State:
    return update_trust.load_state(str(state_file(home)))


# ---------------------------------------------------------------- when it is checked
def test_a_signed_release_is_taken_and_logged(server: GitHub, home: Path) -> None:
    take(server.offer())
    assert server.asked == [server.manifest, server.signature, server.asset]
    said = [line for line in update_log(home).splitlines() if "signature ok" in line]
    assert len(said) == 1 and " INFO " in said[0]
    assert said[0].endswith("signed update %s: signature ok, key %s" % (server.kind.version, server.kind.key))
    assert remembered(home).channels == {server.kind.channel: update_trust.Seen(RUN, server.kind.version)}
    log = update_log(home)
    assert PASSWORD not in log and not any(k["public_key"] in log for k in APP_KEYS)


@pytest.mark.parametrize("manifest, signature, match", [
    (False, False, "has no signature"), (False, True, "has no signature"), (True, False, "no signature file")])
def test_an_unsigned_release_is_refused_the_first_time_too(server: GitHub, home: Path, manifest: bool, signature: bool,
                                                           match: str) -> None:
    """Before any signed release was ever accepted."""
    rel = server.offer(manifest, signature)
    refused(home, rel, match)
    with pytest.raises(updater.UpdateError, match=match):        # the download itself refuses it too
        updater.download(rel, must_sign=updater.must_be_signed(rel))
    assert server.asked == [] and not state_file(home).exists()


@pytest.mark.parametrize("held", [None, "off", "warn", "require", "", "no such value", 3])
def test_whatever_the_settings_hold_the_check_stays(server: GitHub, home: Path, tmp_path: Path, held: object,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """update_signature is a line that older versions wrote or let people write: it is kept in the file
    as anything unknown is, and decides nothing."""
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({} if held is None else {"update_signature": held}), encoding="utf-8")
    monkeypatch.setattr(settings.paths, "SETTINGS", str(path))
    assert settings.load_app().get("update_signature") == held
    assert not list(tmp_path.glob("settings.json.*"))               # nothing broken about it: no copy put aside
    assert updater.must_be_signed(server.offer())
    refused(home, server.offer(False, False), "has no signature")
    take(server.offer())


def test_until_the_key_is_listed_nothing_is_checked(server: GitHub, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    hold(monkeypatch, without_key(server.kind))
    for rel in (server.offer(False, False), server.offer()):
        assert not updater.must_be_signed(rel) and updater.known_refusal(rel) is None
        take(rel)
    assert server.asked == [server.asset] * 2 and not state_file(home).exists() and "signed update" not in update_log(home)


@pytest.mark.parametrize("held, expected", [
    ("nothing", False), ("the backup key", False), ("the other channel's key", False), ("the key", True),
    ("every key", True), ("a mistyped key", False), ("the key as a backup", False), ("a key past its dates", True),
    ("a key for both channels", True),
])
def test_which_lists_make_the_check_mandatory(kind: Kind, held: str, expected: bool) -> None:
    own = next(k for k in APP_KEYS if k["key_id"] == kind.key)
    lists: dict[str, list[TrustedKey]] = {
        "nothing": [], "the backup key": [BACKUP_KEY], "the other channel's key": without_key(kind), "the key": [own],
        "every key": APP_KEYS, "a mistyped key": [{**own, "public_key": "a typing mistake"}],
        "the key as a backup": [{**own, "role": "backup"}],
        "a key past its dates": [{**own, "valid_until": "2020-01-01T00:00:00Z"}, BACKUP_KEY],
        "a key for both channels": [test_key.trusted(test_key.OTHER)]}
    assert update_trust.must_be_signed(lists[held], kind.channel) == expected


def test_the_shipped_list_checks_a_channel_exactly_when_it_names_its_key(kind: Kind) -> None:
    shipped = [k for k in update_keys._ENTRIES if k["public_key"]]
    own = update_keys.DEV_PUBLIC_KEY if kind.channel == "dev" else update_keys.STABLE_PUBLIC_KEY
    assert update_trust.must_be_signed(shipped, kind.channel) == bool(own)
    assert update_keys.DEV_PUBLIC_KEY, "never emptied: the copies out there refuse unsigned development builds"


BROKEN_ENTRY: Any = {"key_id": "no other field"}


def test_an_entry_that_cannot_be_read_neither_blocks_nor_opens(server: GitHub, home: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    name = "DEV_PUBLIC_KEY" if server.kind.channel == "dev" else "STABLE_PUBLIC_KEY"
    monkeypatch.setattr(update_keys, name, "listed")
    hold(monkeypatch, [BROKEN_ENTRY, *APP_KEYS])
    refused(home, server.offer(False, False), "has no signature")
    take(server.offer())


@pytest.mark.parametrize("listed", [True, False])
def test_keys_that_cannot_be_read_do_not_turn_the_check_off(server: GitHub, home: Path, listed: bool,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever is wrong with them, a channel stays checked while its key is listed, and nothing
    changes for one that has none."""
    hold(monkeypatch, APP_KEYS if listed else without_key(server.kind))

    def broken(frozen: bool) -> Any:
        raise RuntimeError("no")
    monkeypatch.setattr(update_trust, "trusted_keys", broken)
    rel = server.offer()
    assert updater.must_be_signed(rel) == listed
    assert "the keys can't be read" in update_log(home)
    if listed:
        refused(home, rel, "could not be checked")
        assert updater.known_refusal(rel) is None            # says nothing about the release: still offered
    else:
        take(rel)


# ---------------------------------------------------------------- what is refused
Change = Callable[[GitHub], None]


def bad_signature(s: GitHub) -> None:
    s.files[s.signature] = test_key.sign(b"something else", s.kind.key)


def signed_with(key_id: str) -> Change:
    return lambda s: s.signed_again(key_id)


def signed_with_the_other_channels_key(s: GitHub) -> None:
    s.signed_again(s.kind.other_key)


def signed_as(**changed: Any) -> Change:
    return lambda s: s.signed_again(**changed)


def signed_for_a_newer_version(s: GitHub) -> None:
    s.signed_again(version=s.kind.newer)


def signed_for_the_other_channel(s: GitHub) -> None:
    s.signed_again(channel="master" if s.kind.channel == "dev" else "dev")


def answers(file: str, body: bytes | Exception) -> Change:
    """What GitHub gives for "manifest" or "signature"."""
    def change(s: GitHub) -> None:
        s.files[getattr(s, file)] = body
    return change


def another_zip(s: GitHub) -> None:
    changed = io.BytesIO(s.content(s.asset))
    with zipfile.ZipFile(changed, "a") as z:
        z.writestr("Uncle Farmer/nobody-signed-this.txt", "x")
    s.files[s.asset] = changed.getvalue()


OTHER_FILES = {"Uncle Farmer/UncleFarmer.exe": {"size": 9, "sha256": "0" * 64}}


@pytest.mark.parametrize("change, match", [
    (bad_signature, "signature is not valid"),
    (signed_with(test_key.OTHER), "doesn't know"),
    (signed_with_the_other_channels_key, "doesn't know"),
    (answers("signature", b"\xff\x00"), "can't be read"),
    (answers("manifest", b"{}"), "not valid"),
    (answers("manifest", OSError("no connection")), "couldn't be downloaded"),
    (answers("signature", TimeoutError("timed out")), "couldn't be downloaded"),
    (signed_for_a_newer_version, "for another update"),
    (signed_for_the_other_channel, "for another update"),
    (signed_as(size=5), "for another update"),
    (signed_as(sha256="0" * 64), "not the file that was signed"),
    (signed_as(files=OTHER_FILES), "match the files"),
    (another_zip, "for another update"),
])
def test_a_release_that_is_not_as_signed_is_refused(server: GitHub, home: Path, change: Change, match: str) -> None:
    change(server)
    refused(home, server.offer(), match)


def test_a_release_with_two_manifests_is_refused(server: GitHub, home: Path) -> None:
    rel = server.offer()
    rel["manifests"] = [server.base + server.manifest] * 2
    refused(home, rel, "more than one")


def test_a_refused_release_can_be_tried_again_and_taken_once_it_is_right(server: GitHub, home: Path) -> None:
    whole = server.content(server.manifest)
    server.files[server.manifest] = OSError("no connection")
    refused(home, server.offer(), "couldn't be downloaded")
    server.files[server.manifest] = whole
    good = server.content(server.asset)
    another_zip(server)
    rel = server.offer()
    rel["size"] = 0                                 # GitHub's list says nothing: only the signature tells
    refused(home, rel, "not the file that was signed")
    server.files[server.asset] = good
    take(server.offer())
    assert state_file(home).exists()


def test_a_cancel_stays_a_cancel(server: GitHub, home: Path) -> None:
    rel = server.offer()
    with pytest.raises(updater.UpdateError, match="^cancelled$"):
        updater.download(rel, lambda done, total: False, must_sign=updater.must_be_signed(rel))
    assert "FAILED" not in update_log(home)


# ---------------------------------------------------------------- expired, clocks
def at(monkeypatch: pytest.MonkeyPatch, server: Server, days: float, date: bool = True) -> None:
    """That many days later on the PC, and on the server when date."""
    now = time.time() + days * DAY
    server.date = email.utils.formatdate(now, usegmt=True) if date else ""
    monkeypatch.setattr(update_trust, "time", types.SimpleNamespace(time=lambda: now))


def test_an_expired_signature_never_blocks_an_update(server: GitHub, home: Path,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    at(monkeypatch, server, sign_release.DAYS[server.kind.channel] - 1)
    take(server.offer())
    assert "signature ok" in update_log(home) and "expired" not in update_log(home)
    state_file(home).unlink()
    at(monkeypatch, server, sign_release.DAYS[server.kind.channel] + 1)
    assert updater.known_refusal(server.offer()) is None
    take(server.offer())
    assert "signed update %s: expired, continuing" % server.kind.version in update_log(home)
    assert update_log(home).count("signature ok") == 1 and not state_file(home).exists()


@pytest.mark.parametrize("files", [True, False])
def test_an_expired_signature_still_holds_the_zip_and_its_files(server: GitHub, home: Path, files: bool,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    at(monkeypatch, server, 500)
    if files:
        server.signed_again(files=OTHER_FILES)
    else:
        another_zip(server)
    refused(home, server.offer(), "match the files" if files else "not the file that was signed")


def test_an_expired_signature_by_a_wrong_key_is_refused(server: GitHub, home: Path,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    at(monkeypatch, server, 500)
    server.signed_again(test_key.OTHER)
    refused(home, server.offer(), "doesn't know")


@pytest.mark.parametrize("date", [True, False])
@pytest.mark.parametrize("days", [-3650, 3650])
def test_a_wrong_clock_neither_blocks_nor_opens(server: GitHub, home: Path, monkeypatch: pytest.MonkeyPatch, days: int,
                                                date: bool) -> None:
    """The PC's clock is ten years off; the server's date is right, or missing."""
    today = server.date
    at(monkeypatch, server, days)
    server.date = today if date else ""
    refused(home, server.offer(False, False), "has no signature")
    take(server.offer())


# ---------------------------------------------------------------- what a copy remembers
@pytest.mark.parametrize("broken", [b"", b"{", b"[]", b"\xff\xfe", b'{"channels": 3, "revoked_keys": 4}'])
def test_a_corrupt_memory_changes_nothing(server: GitHub, home: Path, broken: bytes) -> None:
    state_file(home).write_bytes(broken)
    refused(home, server.offer(False, False), "has no signature")
    take(server.offer())
    assert remembered(home).channels[server.kind.channel].sequence == RUN


def test_a_memory_that_cannot_be_written_stops_nothing(server: GitHub, home: Path) -> None:
    state_file(home).mkdir()
    take(server.offer())
    take(server.offer())
    assert "can't be remembered" in update_log(home)


def test_a_copy_that_changes_channel_takes_the_release(server: GitHub, home: Path) -> None:
    """Each channel has its own numbers: the other one's higher ones are no rollback here."""
    other = KINDS["master" if server.kind.channel == "dev" else "dev"]
    remembers(home, channels={other.channel: {"sequence": 9000, "version": other.newer}})
    take(server.offer())
    channels = remembered(home).channels
    assert channels[other.channel].sequence == 9000 and channels[server.kind.channel].sequence == RUN


def test_a_copy_several_versions_behind_takes_the_newest(server: GitHub, home: Path) -> None:
    remembers(home, channels={server.kind.channel: {"sequence": 100, "version": server.kind.older}})
    take(server.offer())


@pytest.mark.parametrize("what", ["the number", "the version"])
def test_an_older_release_than_one_already_taken_is_refused(server: GitHub, home: Path, what: str) -> None:
    sequence, version = (RUN + 1, server.kind.older) if what == "the number" else (1, server.kind.newer)
    remembers(home, channels={server.kind.channel: {"sequence": sequence, "version": version}})
    refused(home, server.offer(), "older than one")


# ---------------------------------------------------------------- the backup key
def test_the_backup_key_stands_in_for_the_everyday_one(server: GitHub, home: Path) -> None:
    server.signed_again(test_key.BACKUP)
    take(server.offer())
    assert "key %s" % test_key.BACKUP in update_log(home)


def test_a_withdrawn_key_is_refused_and_the_check_stays(server: GitHub, home: Path) -> None:
    remembers(home, revoked_keys=[server.kind.key])
    refused(home, server.offer(), "was withdrawn")
    refused(home, server.offer(False, False), "has no signature")
    server.signed_again(test_key.BACKUP)
    take(server.offer())


def test_a_new_key_under_the_name_of_a_withdrawn_one_is_refused(server: GitHub, home: Path,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    """A withdrawal is remembered by the key's name: a replacement needs a name never used."""
    new: TrustedKey = {**test_key.trusted(test_key.OTHER), "channel": server.kind.channel}
    remembers(home, revoked_keys=[server.kind.key])
    server.signed_again(test_key.OTHER)
    hold(monkeypatch, [{**new, "key_id": server.kind.key}, BACKUP_KEY])
    server.files[server.signature] = server.content(server.signature).replace(
        test_key.OTHER.encode(), server.kind.key.encode())
    refused(home, server.offer(), "was withdrawn")
    server.signed_again(test_key.OTHER)
    hold(monkeypatch, [new, BACKUP_KEY])
    take(server.offer())


def test_the_backup_key_withdraws_a_leaked_key(server: GitHub, home: Path) -> None:
    """The thief had pushed the sequence out of reach: the withdrawal brings it back."""
    remembers(home, channels={server.kind.channel: {"sequence": 10 ** 9, "version": server.kind.older}})
    server.signed_again(test_key.BACKUP, revoked_keys=[server.kind.key])
    take(server.offer())
    state = remembered(home)
    assert state.revoked_keys == {server.kind.key} and state.channels[server.kind.channel].sequence == RUN


def test_a_false_release_leaves_no_mark_when_its_files_are_refused(server: GitHub, home: Path) -> None:
    """Signed with a stolen key, for a version out of reach, and refused once unpacked."""
    server.signed_again(sequence=10 ** 9, files=OTHER_FILES)
    refused(home, server.offer(), "match the files")
    assert not state_file(home).exists()


def test_a_release_is_remembered_once_its_files_passed(server: GitHub, home: Path) -> None:
    rel = server.offer()
    updater.check_offer(rel)
    path = updater.download(rel, must_sign=True)
    assert not state_file(home).exists()
    updater.unpack(path)
    assert remembered(home).channels[server.kind.channel].sequence == RUN


@pytest.mark.parametrize("goes", [True, False])
def test_a_withdrawal_brings_the_remembered_version_back_too(server: GitHub, home: Path, goes: bool,
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    kind = server.kind
    monkeypatch.setattr(updater, "installed_version", returning(kind.older if goes else kind.newer))
    remembers(home, channels={kind.channel: {"sequence": 10 ** 9, "version": "99.0.0"}})
    refused(home, server.offer(), "older than one")
    server.signed_again(test_key.BACKUP, revoked_keys=[kind.key])
    if goes:
        take(server.offer())
        assert remembered(home).channels[kind.channel] == update_trust.Seen(RUN, kind.version)
    else:                                           # never below the installed version
        refused(home, server.offer(), "older than one")


def test_a_leaked_backup_key_is_withdrawn_by_itself_beside_the_everyday_key(server: GitHub, home: Path) -> None:
    server.signed_again(server.kind.key, test_key.BACKUP, revoked_keys=[test_key.BACKUP])
    take(server.offer())
    assert remembered(home).revoked_keys == {test_key.BACKUP}
    server.signed_again(test_key.BACKUP)
    assert "was withdrawn" in str(updater.known_refusal(server.offer()))
    server.signed_again()
    take(server.offer())


# ---------------------------------------------------------------- a key is replaced
NEW_KEY = "TEST-ONLY-DO-NOT-TRUST-2"


def test_the_steps_to_replace_a_key_leave_no_copy_behind(server: GitHub, home: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """docs/UPDATER_SIGNING.md, a planned replacement, seen by a copy that took the builds listing both
    keys, and by one that skipped them all."""
    new: TrustedKey = {**test_key.trusted(NEW_KEY), "channel": server.kind.channel}
    server.signed_again(NEW_KEY)                    # what CI signs once the secrets are the new key's
    hold(monkeypatch, [*APP_KEYS, new])
    take(server.offer())
    hold(monkeypatch, APP_KEYS)
    refused_log = str(updater.known_refusal(server.offer()))
    assert "doesn't know" in refused_log
    server.signed_again(server.kind.key, NEW_KEY)   # one build signed by hand with both
    take(server.offer())
    server.signed_again(test_key.BACKUP)            # or with the backup key
    take(server.offer())


def test_the_steps_after_a_leak_leave_no_copy_behind(server: GitHub, home: Path,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    kind = server.kind
    server.signed_again(test_key.BACKUP, revoked_keys=[kind.key])      # the build that brings the new key in
    take(server.offer())
    # that build is now the installed copy: it lists the new key in place of the leaked one
    hold(monkeypatch, [*without_key(kind), {**test_key.trusted(NEW_KEY), "channel": kind.channel}])
    server.signed_again()
    assert "doesn't know" in str(updater.known_refusal(server.offer()))         # the thief's
    server.signed_again(NEW_KEY)
    take(server.offer())


# ---------------------------------------------------------------- the two files come first
def test_the_check_before_the_questions_asks_for_the_two_files_only_once(server: GitHub, home: Path) -> None:
    rel = server.offer()
    assert updater.known_refusal(rel) is None
    assert server.asked == [server.manifest, server.signature] and not os.path.exists(updater.UPDATE)
    server.files[server.manifest] = server.files[server.signature] = OSError("no connection any more")
    updater.check_offer(rel)
    take(rel)                                       # the connection of those two files matters no longer
    assert server.asked == [server.manifest, server.signature, server.asset]
    assert "signature ok" in update_log(home)


def test_a_release_replaced_between_the_check_and_the_download_is_refused_once(server: GitHub, home: Path) -> None:
    rel = server.offer()
    updater.check_offer(rel)
    another_zip(server)                             # published again meanwhile, with its own signature
    served = server.content(server.asset)
    server.signed_again(size=len(served), sha256=hashlib.sha256(served).hexdigest(), files=None)
    again = server.offer()
    refused(home, {**again, "size": rel["size"]}, "size")
    assert updater._accepted_files == {}
    rel = server.offer()
    updater.check_offer(rel)
    assert Path(updater.download(rel, must_sign=True)).read_bytes() == served


@pytest.mark.parametrize("fails, goes", [(1, True), (2, True), (3, False)])
@pytest.mark.parametrize("file", ["manifest", "signature"])
def test_a_passing_failure_is_tried_again(server: GitHub, home: Path, monkeypatch: pytest.MonkeyPatch, file: str,
                                          fails: int, goes: bool) -> None:
    left, waits, name = [TimeoutError("timed out")] * fails, list[float](), getattr(server, file)

    def open_(url: str, accept: str, timeout: float) -> Any:
        if url.endswith(name):
            waits.append(timeout)
            if left:
                raise left.pop()
        return server.open(url, accept, timeout)
    monkeypatch.setattr(updater, "_open", open_)
    if goes:
        take(server.offer())
    else:
        refused(home, server.offer(), "couldn't be downloaded")
    assert waits == [10.0, 20.0, 30.0][:min(fails + 1, 3)]
    assert "%s didn't come (try 1 of 3)" % name in update_log(home)


def test_the_tries_wait_longer_each_time() -> None:
    pauses, timeouts = zip(*updater.SIGNATURE_TRIES)
    assert len(pauses) == 3 and pauses[0] == 0 and list(pauses) == sorted(set(pauses))
    assert timeouts[0] == updater.SIGNATURE_TIMEOUT and list(timeouts) == sorted(set(timeouts))


def test_cancel_ends_the_pause_between_two_tries(server: GitHub, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(updater, "SIGNATURE_TRIES", ((0.0, 10.0), (3600.0, 20.0)))
    server.files[server.manifest] = TimeoutError("timed out")
    answers = [True, True, True]
    with pytest.raises(updater.UpdateError, match="^cancelled$"):
        updater.download(server.offer(), lambda done, total: bool(answers and answers.pop()), must_sign=True)
    assert server.asked == [server.manifest] and "FAILED" not in update_log(home)


def test_a_bad_link_is_not_asked_for_three_times(server: GitHub, home: Path) -> None:
    rel = server.offer()
    rel["manifests"] = ["file:///c:/a.json"]
    refused(home, rel, "couldn't be downloaded")
    assert server.asked == [] and "try 1 of" not in update_log(home)


@pytest.mark.parametrize("change, passing", [
    (bad_signature, False), (signed_with(test_key.OTHER), False), (signed_for_a_newer_version, False),
    (answers("manifest", OSError("no connection")), True), (answers("signature", TimeoutError("timed out")), True)])
def test_only_a_refusal_for_good_hides_the_offer(server: GitHub, home: Path, change: Change, passing: bool) -> None:
    change(server)
    why = updater.known_refusal(server.offer())
    assert (why is None) == passing
    assert ("offered all the same" if passing else "is not offered") in update_log(home)
    assert server.asked.count(server.manifest) == 1                      # one try: this is before the offer


def test_a_fault_of_the_early_check_hides_nothing(server: GitHub, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object) -> Any:
        raise RuntimeError("no")
    monkeypatch.setattr(updater, "check_offer", broken)
    assert updater.known_refusal(server.offer()) is None and "offered all the same" in update_log(home)


@pytest.mark.parametrize("antivirus", [False, True])
def test_a_refusal_says_that_the_installed_version_still_works(server: GitHub, home: Path, antivirus: bool) -> None:
    files: dict[str, Any] = OTHER_FILES                                     # files nobody signed
    if antivirus:                                                           # a file short
        listed = json.loads(server.content(server.manifest))["files"]
        files = {**listed, "Uncle Farmer/python3.dll": {"size": 1, "sha256": "0" * 64}}
    server.signed_again(files=files)
    refused(home, server.offer(), "The version you have still works.*antivirus" if antivirus else
            "The version you have still works. You can try again later")


# ---------------------------------------------------------------- the window
class Shown:
    """The update window's part of the frame, with what it shows and starts."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, channel: str) -> None:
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
        self.frame.s["update_channel"] = channel
        monkeypatch.setattr(self.frame, "bots_going", returning(False), raising=False)
        monkeypatch.setattr(self.frame, "offer_update", offer_update, raising=False)
        monkeypatch.setattr(self.frame, "SetStatusText", returning(None), raising=False)


@pytest.fixture
def window(monkeypatch: pytest.MonkeyPatch, server: GitHub) -> Shown:
    return Shown(monkeypatch, server.kind.channel)


@pytest.mark.parametrize("change, why", [
    (bad_signature, "signature is not valid"), (signed_with(test_key.OTHER), "doesn't know"),
    (answers("manifest", OSError("no connection")), "couldn't be downloaded")])
def test_the_window_refuses_before_any_bot_or_game_is_stopped(window: Shown, server: GitHub,
                                                              monkeypatch: pytest.MonkeyPatch, change: Change,
                                                              why: str) -> None:
    whole = dict(server.files)
    change(server)
    monkeypatch.setattr(window.frame, "bots_going", returning(True), raising=False)
    window.frame.install_update(server.offer())
    assert len(window.errors) == 1 and why in window.errors[0]
    assert window.errors[0].startswith("The update to %s can't run: " % server.kind.version)
    assert "still works" in window.errors[0]
    assert window.asked == [] and window.frame.downloads == [] and not window.frame.updating
    assert window.frame.said == ["Checking the update"]
    server.files = whole                            # tried again, now right: on to the questions
    window.frame.install_update(server.offer())
    assert window.asked == ["the bots"] and len(window.errors) == 1


def test_the_window_refuses_a_release_without_a_signature(window: Shown, server: GitHub) -> None:
    window.frame.install_update(server.offer(False, False))
    assert len(window.errors) == 1 and "This update has no signature." in window.errors[0] and server.asked == []


def test_until_the_key_is_listed_the_window_goes_on_as_before(window: Shown, server: GitHub,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    hold(monkeypatch, without_key(server.kind))
    rel = server.offer(False, False)
    window.frame.install_update(rel)
    assert window.frame.downloads == [rel] and window.errors == [] and window.frame.said == [] and server.asked == []


@pytest.mark.parametrize("change, offered", [
    (None, True), (signed_with(test_key.OTHER), False), (answers("manifest", OSError("no connection")), True)])
def test_a_release_refused_for_good_is_not_offered_and_the_help_menu_says_why(
        window: Shown, server: GitHub, home: Path, monkeypatch: pytest.MonkeyPatch, change: Change | None,
        offered: bool) -> None:
    if change is not None:
        change(server)
    rel, version = server.offer(), server.kind.version
    monkeypatch.setattr(updater, "latest", returning(rel))
    monkeypatch.setattr(updater, "check", returning(rel))
    monkeypatch.setattr(updater, "installed_version", returning("1.2.5"))
    monkeypatch.setattr(updater, "take_result", returning(None))
    monkeypatch.setattr(updater, "clean", returning(True))
    window.frame.after_update()
    assert window.offered == ([(version, True)] if offered else []) and window.errors == []
    if not offered:
        assert "the update to %s is not offered: The update is signed with a key" % version in update_log(home)
    window.offered.clear()
    window.frame.check_updates()
    assert window.offered == ([(version, False)] if offered else [])
    assert len(window.errors) == (0 if offered else 1)
    assert offered or "can't run: The update is signed with a key this copy doesn't know." in window.errors[0]


@pytest.mark.parametrize("change, goes", [(None, True), (another_zip, False), (signed_as(files=OTHER_FILES), False)])
def test_the_windows_download_is_the_checked_one(window: Shown, server: GitHub, home: Path,
                                                 monkeypatch: pytest.MonkeyPatch, change: Change | None,
                                                 goes: bool) -> None:
    """Whatever happened since the early check, the zip and its files are compared before the new
    version can run."""
    from unclefarmer.gui.mainparts import updates
    if change is not None:
        change(server)
    applied: list[str] = []

    def apply(rel: object, folder: str, claim: Any) -> None:
        applied.append(folder)
        claim.__exit__(None, None, None)
    monkeypatch.setattr(updater, "frozen", returning(False))        # a built copy wants every file of a real build
    monkeypatch.setattr(updates.wx, "ProgressDialog", returning(types.SimpleNamespace(
        Destroy=lambda: None, Update=returning((True, False)))))
    monkeypatch.setattr(window.frame, "_apply_downloaded_update", apply, raising=False)
    updates.UpdatesMixin._download_update(window.frame, server.offer())
    assert bool(applied) == goes and len(window.errors) == (0 if goes else 1)
    if not goes:
        assert "The update didn't download: " in window.errors[0] and "still works" in window.errors[0]
        assert not os.path.exists(updater.NEW)
