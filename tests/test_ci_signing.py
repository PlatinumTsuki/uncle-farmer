# pyright: reportPrivateUsage=false
"""CI's signing of the development builds (sign_release.py ci-sign, ci_build.py publish-dev) and
what a copy with the keys does with it. Every key is a TEST ONLY one, put in the list the app holds
for the test; no network."""

from __future__ import annotations

import base64
import email.utils
import hashlib
import io
import json
import os
import time
import types
import zipfile
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization

import ci_build
import sign_release
import update_test_key as test_key
import verify_release
from test_update_signed_download import Server
from test_updater import home, update_log    # pyright: ignore[reportUnusedImport]
from unclefarmer import ed25519, update_keys, update_trust, updater
from unclefarmer.update_keys import TrustedKey

__all__ = ["home"]       # the autouse fixture: the app folder in the test's own temp folder

VERSION = "2.0.1-dev.7"
ASSET = "UncleFarmer-%s.zip" % VERSION
BASE = "https://github.com/o/r/releases/download/v%s/" % VERSION
MANIFEST = update_trust.manifest_name(VERSION)
SIGNATURE = update_trust.signature_name(VERSION)
PASSWORD = "test only, never a real one"
DAY = 24 * 3600
KEY_VARIABLE, PASSWORD_VARIABLE = sign_release.SECRETS["dev"]


def dev_key(key_id: str = test_key.PRIMARY) -> TrustedKey:
    return {**test_key.trusted(key_id), "channel": "dev"}


APP_KEYS: list[TrustedKey] = [dev_key(), test_key.trusted(test_key.BACKUP, "backup")]
APP_KEYS_SHIPPED = list(update_keys.KEYS)      # the real list, before a test puts its own in its place


def pem(key_id: str = test_key.PRIMARY, password: str = PASSWORD) -> str:
    """A TEST ONLY key as the text new-key writes."""
    encryption = (serialization.BestAvailableEncryption(password.encode()) if password
                  else serialization.NoEncryption())
    return test_key.private(key_id).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                  encryption).decode()


def hold(monkeypatch: pytest.MonkeyPatch, keys: list[TrustedKey]) -> None:
    monkeypatch.setattr(update_keys, "KEYS", list(keys))
    monkeypatch.setattr(update_trust, "KEYS", list(keys))


@pytest.fixture(autouse=True)
def app_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """The app holds the test keys, as it will hold the real ones; nothing may ask the keyboard."""
    hold(monkeypatch, APP_KEYS)
    for name in (update_trust.TEST_KEYS_VARIABLE, KEY_VARIABLE, PASSWORD_VARIABLE,
                 "GITHUB_OUTPUT"):
        monkeypatch.delenv(name, raising=False)

    def asked(prompt: str = "") -> str:
        raise AssertionError("a keyboard prompt: %s" % prompt)
    monkeypatch.setattr(sign_release.getpass, "getpass", asked)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")


def secrets(monkeypatch: pytest.MonkeyPatch, key: str = "", password: str = PASSWORD) -> None:
    monkeypatch.setenv(KEY_VARIABLE, key or pem())
    monkeypatch.setenv(PASSWORD_VARIABLE, password)


def release_zip(folder: Path, version: str = VERSION, channel: str = "dev") -> str:
    path = folder / ("UncleFarmer-dev-0123456.zip" if channel == "dev" else "UncleFarmer-%s.zip" % version)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Uncle Farmer/UncleFarmer.exe", "exe " + version)
        z.writestr("Uncle Farmer/build.json", json.dumps({"version": version, "channel": channel}))
        z.writestr("Uncle Farmer/data/x.json", "{}")
    return str(path)


def signed(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.rglob("*.manifest.*"))


def says_no_secret(text: str, key: str) -> None:
    body = [line for line in key.splitlines() if line and not line.startswith("-----")]
    assert PASSWORD not in text and not any(line in text for line in body)


# ---------------------------------------------------------------- ci-sign
def test_the_secrets_sign_a_dev_build_that_the_app_accepts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                           capsys: pytest.CaptureFixture[str]) -> None:
    zip_path, out = release_zip(tmp_path), tmp_path / "sign"
    secrets(monkeypatch)
    assert sign_release.ci_sign(zip_path, 731, str(out)) == "yes"
    assert signed(tmp_path) == sorted([MANIFEST, SIGNATURE])
    data, signature = (out / MANIFEST).read_bytes(), (out / SIGNATURE).read_bytes()
    manifest = verify_release.check(zip_path, data, signature, update_trust.trusted_keys(frozen=True))
    assert (manifest.version, manifest.channel, manifest.asset, manifest.sequence) == (VERSION, "dev", ASSET, 731)
    lasts = update_trust._moment(manifest.expires_at) - update_trust._moment(manifest.issued_at)
    assert lasts == 45 * DAY
    assert [s["key_id"] for s in json.loads(signature)["signatures"]] == [test_key.PRIMARY]
    assert KEY_VARIABLE not in os.environ and PASSWORD_VARIABLE not in os.environ
    said = capsys.readouterr().out
    assert "::notice::the development build is signed" in said
    says_no_secret(said, pem())


def test_a_secret_pasted_from_windows_still_works(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    secrets(monkeypatch, "\ufeff" + pem().replace("\n", "\r\n") + "\r\n\r\n", PASSWORD + "\r\n")
    assert sign_release.ci_sign(release_zip(tmp_path), 1, str(tmp_path / "sign")) == "yes"


def run_ci_sign(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, zip_path: str) -> str:
    """As the workflow's step runs it; returns what it wrote for the next step."""
    output = tmp_path / "output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    assert sign_release.main(["ci-sign", zip_path, "--sequence", "7", "--out", str(tmp_path / "sign")]) == 0
    return output.read_text(encoding="utf-8")


@pytest.mark.parametrize("keys, level", [
    (APP_KEYS, "warning"),                  # copies holding the key warn their players about an unsigned build
    ([], "notice"),
    ([test_key.trusted(test_key.BACKUP, "backup")], "notice"),
    ([{**dev_key(), "channel": "master"}], "notice"),
])
def test_without_secrets_nothing_is_signed_and_the_step_succeeds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                 capsys: pytest.CaptureFixture[str],
                                                                 keys: list[TrustedKey], level: str) -> None:
    # a fork or a repository without the secrets: GitHub gives empty text
    hold(monkeypatch, keys)
    monkeypatch.setenv(KEY_VARIABLE, "")
    monkeypatch.setenv(PASSWORD_VARIABLE, "")
    assert run_ci_sign(tmp_path, monkeypatch, release_zip(tmp_path)) == "signature=no\n"
    assert signed(tmp_path) == []
    assert "::%s::no signing secrets" % level in capsys.readouterr().out


@pytest.mark.parametrize("case", ["the backup key", "the public keys swapped", "a key for both channels",
                                  "the same key pasted twice", "a stable releases' key"])
def test_a_misplaced_public_key_refuses_the_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                  capsys: pytest.CaptureFixture[str], case: str) -> None:
    """The secret's key is in the app as something else: publishing that build would make copies
    trust the key CI holds as more than it is."""
    key = pem()
    if case == "the backup key":
        key = pem(test_key.BACKUP)
    elif case == "the public keys swapped":       # the secret holds the everyday key, listed as the backup
        hold(monkeypatch, [dev_key(test_key.BACKUP), test_key.trusted(test_key.PRIMARY, "backup")])
    elif case == "a key for both channels":
        hold(monkeypatch, [test_key.trusted()])
    elif case == "the same key pasted twice":
        hold(monkeypatch, [dev_key(), {**test_key.trusted(test_key.PRIMARY, "backup"), "key_id": "uf-backup-1"}])
    elif case == "a stable releases' key":
        hold(monkeypatch, [{**test_key.trusted(), "channel": "master"}])
    secrets(monkeypatch, key)
    assert run_ci_sign(tmp_path, monkeypatch, release_zip(tmp_path)) == "signature=refused\n"
    assert signed(tmp_path) == []
    said = capsys.readouterr().out.strip()
    assert said.startswith("::error::the development build must not be published") and len(said.splitlines()) == 1
    assert "update_keys.py" in said and "swapped" in said and "treat that key as exposed" in said
    says_no_secret(said, key)


@pytest.mark.parametrize("case, message", [
    ("wrong password", "wrong password"),
    ("no password", "one of the two secrets is empty"),
    ("no key", "one of the two secrets is empty"),
    ("another key", "lists no public key"),
    ("an unprotected key", "not protected by a password"),
    ("not a key", "not protected by a password"),
    ("no key listed yet", "lists no public key"),
    ("a stable build", "of the master channel"),
])
def test_what_cannot_be_signed_is_said_and_the_step_succeeds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                             capsys: pytest.CaptureFixture[str], case: str,
                                                             message: str) -> None:
    key, password, zip_path = pem(), PASSWORD, ""
    if case == "wrong password":
        password = PASSWORD + " not"
    elif case == "another key":
        key = pem(test_key.OTHER)
    elif case == "an unprotected key":
        key = pem(password="")
    elif case == "not a key":
        key = "rubbish"
    elif case == "no key listed yet":
        hold(monkeypatch, [])
    elif case == "a stable build":
        zip_path = release_zip(tmp_path, "2.0.0", "master")
    monkeypatch.setenv(KEY_VARIABLE, "" if case == "no key" else key)
    monkeypatch.setenv(PASSWORD_VARIABLE, "" if case == "no password" else password)
    assert run_ci_sign(tmp_path, monkeypatch, zip_path or release_zip(tmp_path)) == "signature=no\n"
    assert signed(tmp_path) == []
    said = capsys.readouterr().out
    assert "::warning::the development build is not signed" in said and message in said
    assert len(said.strip().splitlines()) == 1
    says_no_secret(said, key)


def test_the_test_keys_of_a_source_copy_never_sign_in_ci(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                         capsys: pytest.CaptureFixture[str]) -> None:
    hold(monkeypatch, [])
    keys = tmp_path / "keys.json"
    keys.write_text(json.dumps([dev_key()]), encoding="utf-8")
    monkeypatch.setenv(update_trust.TEST_KEYS_VARIABLE, str(keys))
    secrets(monkeypatch)
    assert sign_release.ci_sign(release_zip(tmp_path), 1, str(tmp_path / "sign")) == "no"
    assert signed(tmp_path) == []
    assert "lists no public key" in capsys.readouterr().out


@pytest.mark.parametrize("zip_name", ["missing.zip", "rubbish.zip"])
def test_a_build_that_cannot_be_read_signs_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                   zip_name: str) -> None:
    (tmp_path / "rubbish.zip").write_bytes(b"not a zip")
    secrets(monkeypatch)
    assert sign_release.ci_sign(str(tmp_path / zip_name), 1, str(tmp_path / "sign")) == "no"
    assert signed(tmp_path) == []


def test_an_unexpected_fault_never_quotes_what_it_was_given(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                            capsys: pytest.CaptureFixture[str]) -> None:
    def broken(*args: object, **kwargs: object) -> Any:
        raise RuntimeError("%s %s" % (PASSWORD, pem()))
    monkeypatch.setattr(sign_release, "sign", broken)
    secrets(monkeypatch)
    assert sign_release.ci_sign(release_zip(tmp_path), 1, str(tmp_path / "sign")) == "no"
    said = capsys.readouterr().out
    assert said.strip() == "::warning::the development build is not signed: RuntimeError"


# ---------------------------------------------------------------- publishing
class Gh:
    """publish-dev's GitHub: remembers the calls and answers with the files given to create."""

    def __init__(self) -> None:
        self.files: list[str] = []
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> str:
        self.calls.append(args)
        if args[:2] == ["release", "create"]:
            self.files = [a for a in args[3:] if os.path.isfile(a)]
            return ""
        if args[1].endswith("per_page=100"):
            return "[]"
        return json.dumps(self.release(args[1].rsplit("/", 1)[1]))

    def release(self, tag: str) -> dict[str, Any]:
        names = [os.path.basename(f) for f in self.files]
        return {"tag_name": tag, "prerelease": True, "draft": False, "body": "",
                "assets": [{"name": n, "state": "uploaded", "size": os.path.getsize(f),
                            "browser_download_url": BASE + n, "url": BASE + n}
                           for n, f in zip(names, self.files)]}

    def uploaded(self) -> list[str]:
        return sorted(os.path.basename(f) for f in self.files)


def built_and_signed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[str, Path]:
    zip_path, out = release_zip(tmp_path), tmp_path / "sign"
    secrets(monkeypatch)
    assert sign_release.ci_sign(zip_path, 7, str(out)) == "yes"
    return zip_path, out


def publish(zip_path: str, folder: Path | str, signature: str = "yes") -> Gh:
    gh = Gh()
    ci_build.publish_dev(zip_path, VERSION, "0" * 40, repo="o/r", run=gh, signature_dir=str(folder),
                         signature=signature)
    return gh


def warned(said: str) -> list[str]:
    return [line for line in said.splitlines() if line.startswith("::warning::")]


def test_the_names_of_the_two_files_are_the_updaters() -> None:
    assert ci_build.MANIFEST_NAME % VERSION == MANIFEST
    assert ci_build.SIGNATURE_NAME % VERSION == SIGNATURE


def test_a_signed_build_is_published_with_its_two_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                        capsys: pytest.CaptureFixture[str]) -> None:
    zip_path, out = built_and_signed(tmp_path, monkeypatch)
    capsys.readouterr()
    gh = publish(zip_path, out)
    assert gh.uploaded() == sorted([ASSET, ASSET + ".sha256", MANIFEST, SIGNATURE])
    assert warned(capsys.readouterr().out) == []
    # the updater still picks the zip, with the links of the two files beside it
    got = updater._dev(gh.release("v" + VERSION))
    assert got is not None and got["asset"] == ASSET
    assert got["url"] == BASE + ASSET
    assert got.get("manifests") == [BASE + MANIFEST] and got.get("signatures") == [BASE + SIGNATURE]


@pytest.mark.parametrize("case", ["no folder", "empty folder", "no signature", "no manifest", "another zip",
                                  "unreadable", "no signatures in it"])
def test_anything_but_this_zips_signature_is_left_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                      capsys: pytest.CaptureFixture[str], case: str) -> None:
    zip_path, out = built_and_signed(tmp_path, monkeypatch)
    if case == "empty folder":
        out = tmp_path / "empty"
    elif case == "no signature":
        (out / SIGNATURE).unlink()
    elif case == "no manifest":
        (out / MANIFEST).unlink()
    elif case == "another zip":
        with zipfile.ZipFile(zip_path, "a") as z:
            z.writestr("Uncle Farmer/built-again.txt", "other bytes")
    elif case == "unreadable":
        (out / MANIFEST).write_bytes(b"{")
    elif case == "no signatures in it":
        (out / SIGNATURE).write_bytes(b'{"signatures": []}')
    capsys.readouterr()
    gh = publish(zip_path, "" if case == "no folder" else out)
    assert gh.uploaded() == sorted([ASSET, ASSET + ".sha256"])
    said = warned(capsys.readouterr().out)
    assert "published UNSIGNED" in said[-1]
    assert any("is left out" in line for line in said) == (case not in ("no folder", "empty folder"))


@pytest.mark.parametrize("listed", [True, False])
@pytest.mark.parametrize("signature", ["no", "", "yes"])
def test_publishing_unsigned_is_a_warning_once_a_dev_key_is_listed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                   capsys: pytest.CaptureFixture[str],
                                                                   signature: str, listed: bool) -> None:
    """Signing failed, never ran ("") or its files couldn't be fetched ("yes"): published all the same."""
    if not listed:
        hold(monkeypatch, [])
    gh = publish(release_zip(tmp_path), tmp_path / "sign", signature)
    assert gh.uploaded() == sorted([ASSET, ASSET + ".sha256"])
    said = warned(capsys.readouterr().out)
    assert len(said) == (1 if listed else 0)
    if listed:
        assert "published UNSIGNED" in said[0] and "signing said: %s;" % (signature or "nothing") in said[0]


def test_a_refused_build_is_not_published(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                          capsys: pytest.CaptureFixture[str]) -> None:
    zip_path = release_zip(tmp_path)
    secrets(monkeypatch, pem(test_key.BACKUP))
    said = run_ci_sign(tmp_path, monkeypatch, zip_path).strip().partition("=")[2]
    capsys.readouterr()
    gh = Gh()
    with pytest.raises(SystemExit):
        ci_build.publish_dev(zip_path, VERSION, "0" * 40, repo="o/r", run=gh, signature_dir=str(tmp_path / "sign"),
                             signature=said)
    assert gh.calls == []                                   # nothing uploaded, replaced or removed
    assert "::error::nothing is published" in capsys.readouterr().out
    with pytest.raises(SystemExit):                         # as the workflow's step says it
        ci_build.main(["publish-dev", "--zip", zip_path, "--version", VERSION, "--sha", "0" * 40,
                       "--signature", "refused"])
    assert "::error::nothing is published" in capsys.readouterr().out


@pytest.mark.parametrize("name, expected", [(test_key.PRIMARY, "off"), ("TEST-ONLY-DO-NOT-TRUST-2", "warn")])
def test_a_replacement_key_needs_a_name_never_used(home: Path, monkeypatch: pytest.MonkeyPatch, name: str,
                                                   expected: str) -> None:
    """A withdrawal is remembered by the key's name: under it, the new key is as withdrawn."""
    hold(monkeypatch, [{**dev_key(test_key.OTHER), "key_id": name}, APP_KEYS[1]])
    (home / "logs" / update_trust.STATE_NAME).write_text(json.dumps({"revoked_keys": [test_key.PRIMARY]}),
                                                         encoding="utf-8")
    rel: updater.Release = {"version": VERSION, "tag": "", "notes": "", "asset": ASSET, "size": 1, "url": "u",
                            "sha256": ""}
    assert updater.signature_setting(rel, "off") == expected


def test_the_signed_manifest_keeps_the_shape_older_copies_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The copies that already check signatures read format 1: these fields and no other shape."""
    _zip, out = built_and_signed(tmp_path, monkeypatch)
    manifest = json.loads((out / MANIFEST).read_bytes())
    assert list(manifest) == ["format", "product", "version", "channel", "asset", "size", "sha256", "issued_at",
                              "expires_at", "sequence", "files"]
    assert manifest["format"] == 1
    signature = json.loads((out / SIGNATURE).read_bytes())
    assert list(signature) == ["signatures"] and [sorted(s) for s in signature["signatures"]] == [
        ["key_id", "signature"]]


def test_a_real_sized_build_fits_in_a_manifest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A manifest over update_trust.MOST is refused: a release holds about 90 files."""
    zip_path = release_zip(tmp_path)
    with zipfile.ZipFile(zip_path, "a") as z:
        for n in range(250):
            z.writestr("Uncle Farmer/a_folder_of_the_build/another/file_number_%03d.pyd" % n, "x")
    secrets(monkeypatch)
    assert sign_release.ci_sign(zip_path, 1, str(tmp_path / "sign")) == "yes"
    assert (tmp_path / "sign" / MANIFEST).stat().st_size <= update_trust.MOST


# ---------------------------------------------------------------- a player's copy
@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Server:
    """GitHub serving a dev build that ci-sign signed today."""
    folder = tmp_path / "ci"
    folder.mkdir()
    zip_path, out = built_and_signed(folder, monkeypatch)
    s = Server()
    s.date = email.utils.formatdate(time.time(), usegmt=True)
    s.files = {ASSET: Path(zip_path).read_bytes(), MANIFEST: (out / MANIFEST).read_bytes(),
               SIGNATURE: (out / SIGNATURE).read_bytes()}
    monkeypatch.setattr(updater, "_open", s.open)
    return s


def offer(server: Server, signed_release: bool = True) -> updater.Release:
    body = server.files[ASSET]
    assert isinstance(body, bytes)
    rel: updater.Release = {"version": VERSION, "tag": "v" + VERSION, "notes": "", "asset": ASSET, "size": len(body),
                            "url": BASE + ASSET, "sha256": hashlib.sha256(body).hexdigest()}
    if signed_release:
        rel["manifests"] = [BASE + MANIFEST]
        rel["signatures"] = [BASE + SIGNATURE]
    return rel


def update(rel: updater.Release, setting: str = "off") -> list[str]:
    """Download and unpack as the window does, with the setting as settings.json holds it; returns
    the warnings. The update must go through."""
    warnings: list[str] = []
    mode = updater.signature_setting(rel, setting)
    if mode == "off":
        path = updater.download(rel)
    else:
        path = updater.download(rel, signature=mode, warn=warnings.append)
    folder = updater.unpack(path)
    assert Path(folder, "UncleFarmer.exe").read_text() == "exe " + VERSION
    return warnings


def passed(home: Path) -> list[str]:
    """The log's lines saying a signature was checked and accepted."""
    path = home / "logs" / "updater" / "updater.log"
    return [line for line in update_log(home).splitlines() if "signature ok" in line] if path.exists() else []


def test_a_dev_build_is_checked_with_the_setting_left_off(server: Server, home: Path) -> None:
    assert update(offer(server)) == []
    assert [line.split("signed update ")[1] for line in passed(home)] == [
        "%s: signature ok, key %s" % (VERSION, test_key.PRIMARY)]
    log = update_log(home)
    assert PASSWORD not in log and APP_KEYS[0]["public_key"] not in log
    assert server.asked == [MANIFEST, SIGNATURE, ASSET]
    state = update_trust.load_state(str(home / "logs" / update_trust.STATE_NAME))
    assert state.channels == {"dev": update_trust.Seen(7, VERSION)}


def later(server: Server, monkeypatch: pytest.MonkeyPatch, days: int) -> None:
    now = time.time() + days * DAY
    server.date = email.utils.formatdate(now, usegmt=True)
    monkeypatch.setattr(update_trust, "time", types.SimpleNamespace(time=lambda: now))


@pytest.mark.parametrize("days, expired", [(44, False), (46, True)])
def test_an_expired_signature_is_only_logged(server: Server, home: Path, monkeypatch: pytest.MonkeyPatch, days: int,
                                             expired: bool) -> None:
    """The player can do nothing about it."""
    later(server, monkeypatch, days)
    assert update(offer(server)) == []
    assert ("expired, continuing" in update_log(home)) == expired
    assert len(passed(home)) == (0 if expired else 1)
    assert (home / "logs" / update_trust.STATE_NAME).exists() == (not expired)


def test_another_keys_signature_only_warns(server: Server, home: Path) -> None:
    manifest = server.files[MANIFEST]
    assert isinstance(manifest, bytes)
    server.files[SIGNATURE] = test_key.sign(manifest, test_key.OTHER)
    warnings = update(offer(server))
    assert len(warnings) == 1 and "doesn't know" in warnings[0]
    assert not (home / "logs" / update_trust.STATE_NAME).exists() and passed(home) == []


@pytest.mark.parametrize("case", ["unsigned", "unreachable", "damaged", "changed manifest", "another zip"])
def test_whatever_is_wrong_with_the_signature_never_stops_a_dev_update(server: Server, home: Path,
                                                                       case: str) -> None:
    if case == "unreachable":
        server.files[MANIFEST] = OSError("no connection")
    elif case == "damaged":
        server.files[SIGNATURE] = b"\xff\x00"
    elif case == "changed manifest":
        manifest = server.files[MANIFEST]
        assert isinstance(manifest, bytes)
        server.files[MANIFEST] = manifest + b" "
    elif case == "another zip":
        body = server.files[ASSET]
        assert isinstance(body, bytes)
        swapped = io.BytesIO(body)
        with zipfile.ZipFile(swapped, "a") as z:
            z.writestr("Uncle Farmer/nobody-signed-this.txt", "x")
        server.files[ASSET] = swapped.getvalue()
    assert len(update(offer(server, signed_release=case != "unsigned"))) == 1
    assert passed(home) == []


def test_without_a_key_in_the_app_a_dev_update_is_as_before(server: Server, home: Path,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    hold(monkeypatch, [])
    assert updater.signature_setting(offer(server), "off") == "off"
    assert update(offer(server)) == []
    assert server.asked == [ASSET] and not (home / "logs" / update_trust.STATE_NAME).exists()
    assert passed(home) == []


@pytest.mark.parametrize("setting", ["warn", "require"])
def test_an_older_copy_without_the_key_reads_it_and_goes_on(server: Server, monkeypatch: pytest.MonkeyPatch,
                                                           setting: str) -> None:
    hold(monkeypatch, [])
    warnings = update(offer(server), setting)
    assert len(warnings) == 1 and "doesn't know" in warnings[0]


@pytest.mark.parametrize("keys, state, expected", [
    (APP_KEYS, {}, "warn"),
    ([], {}, "off"),
    ([test_key.trusted(test_key.BACKUP, "backup")], {}, "off"),           # no key that signs dev builds
    ([{**dev_key(), "channel": "master"}], {}, "off"),
    ([{**dev_key(), "public_key": "a typing mistake"}], {}, "off"),
    ([{**dev_key(), "valid_until": "2020-01-01T00:00:00Z"}], {}, "off"),
    (APP_KEYS, {"revoked_keys": [test_key.PRIMARY]}, "off"),
])
def test_which_copies_check_a_dev_build(home: Path, monkeypatch: pytest.MonkeyPatch, keys: list[TrustedKey],
                                        state: dict[str, Any], expected: str) -> None:
    hold(monkeypatch, keys)
    (home / "logs").mkdir(exist_ok=True)
    (home / "logs" / update_trust.STATE_NAME).write_text(json.dumps(state), encoding="utf-8")
    rel: updater.Release = {"version": VERSION, "tag": "", "notes": "", "asset": ASSET, "size": 1, "url": "u",
                            "sha256": ""}
    assert updater.signature_setting(rel, "off") == expected
    assert updater.signature_setting(rel, "require") == "require"
    assert updater.signature_setting(rel, "warn") == "warn"


@pytest.mark.parametrize("setting", ["off", "warn", "require"])
def test_a_stable_release_is_left_to_the_setting(setting: str) -> None:
    rel: updater.Release = {"version": "2.0.0", "tag": "v2.0.0", "notes": "", "asset": "UncleFarmer-2.0.0.zip",
                            "size": 1, "url": "u", "sha256": ""}
    assert updater.signature_setting(rel, setting) == setting


def test_keys_that_cannot_be_read_leave_the_update_as_it_was(server: Server, home: Path,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object) -> Any:
        raise TypeError("a mistake in the list")
    monkeypatch.setattr(update_trust, "has_signer", broken)
    assert updater.signature_setting(offer(server), "off") == "off"
    assert "keys can't be read" in update_log(home)


def test_the_dev_key_is_no_key_for_a_stable_release(tmp_path: Path) -> None:
    """Its private half is on GitHub: it must never pass for a stable release's."""
    zip_path = release_zip(tmp_path, "2.0.0", "master")
    manifest = test_key.encode(test_key.fields(size=os.path.getsize(zip_path),
                                               sha256=verify_release.file_sha256(zip_path)))
    with pytest.raises(verify_release.Problem, match="doesn't know"):
        verify_release.check(zip_path, manifest, test_key.sign(manifest), APP_KEYS)
    assert update_trust.effective_mode("require", APP_KEYS, update_trust.State(), time.time(), "master") == "warn"
    assert update_trust.effective_mode("require", APP_KEYS, update_trust.State(), time.time(), "dev") == "require"


# ---------------------------------------------------------------- the list of keys the app ships
def test_the_apps_key_list_is_sound() -> None:
    """Checked on the real entries, so a key pasted wrong fails here before it reaches anyone."""
    entries = update_keys._ENTRIES
    assert len({k["key_id"] for k in entries}) == len(entries)
    for key in entries:
        if key["role"] == "primary":      # a primary key names its channel: the one on GitHub is dev's
            assert key.get("channel") in ("dev", "master")
            assert not key["key_id"].startswith("uf-dev-") or key.get("channel") == "dev"
            assert key["key_id"].startswith("uf-stable-") == (key.get("channel") == "master")
        else:
            assert key["role"] == "backup" and "channel" not in key
    made = [k["public_key"] for k in entries if k["public_key"]]
    for public in made:
        assert ed25519.decode_point(base64.b64decode(public, validate=True)) is not None
    assert len(set(made)) == len(made), "the backup key must be another key than the one on GitHub"
    assert [k["public_key"] for k in entries if k["public_key"]] == [k["public_key"] for k in APP_KEYS_SHIPPED]
