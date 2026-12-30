# pyright: reportPrivateUsage=false
"""CI's signing of the development builds (sign_release.py ci-sign --channel dev) and the list of keys
the app ships. Every key is a TEST ONLY one, put in the list the app holds for the test; no network.
test_stable_signing has the stable releases, test_dev_publishing what publish-dev then does, and
test_update_mandatory what a player's copy does with either."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import zipfile
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization

import ci_build
import sign_release
import update_test_key as test_key
import verify_release
from unclefarmer import ed25519, update_keys, update_trust
from unclefarmer.update_keys import TrustedKey

VERSION = "2.0.1-dev.7"
ASSET = "UncleFarmer-%s.zip" % VERSION
MANIFEST = update_trust.manifest_name(VERSION)
SIGNATURE = update_trust.signature_name(VERSION)
PASSWORD = "test only, never a real one"
DAY = 24 * 3600
KEY_VARIABLE, PASSWORD_VARIABLE = sign_release.SECRETS["dev"]


def dev_key(key_id: str = test_key.PRIMARY) -> TrustedKey:
    return {**test_key.trusted(key_id), "channel": "dev"}


def stable_key(key_id: str = test_key.STABLE) -> TrustedKey:
    return {**test_key.trusted(key_id), "channel": "master"}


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
    """The app holds the test keys, as it holds the real ones; nothing may ask the keyboard."""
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


def sign(zip_path: str, out: Path, sequence: int = 7) -> str:
    """ci-sign, told the SHA-256 of the zip as it is."""
    digest = ci_build.sha256_of(zip_path) if os.path.isfile(zip_path) else "0" * 64
    return sign_release.ci_sign(zip_path, sequence, str(out), "dev", digest)


# ---------------------------------------------------------------- ci-sign
def test_the_secrets_sign_a_dev_build_that_the_app_accepts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                           capsys: pytest.CaptureFixture[str]) -> None:
    zip_path, out = release_zip(tmp_path), tmp_path / "sign"
    secrets(monkeypatch)
    assert sign(zip_path, out, 731) == "yes"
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
    assert sign(release_zip(tmp_path), tmp_path / "sign") == "yes"


def run_ci_sign(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, zip_path: str,
                sha256: str | None = None) -> tuple[int, str]:
    """As the workflow's step runs it: (its exit code, what it wrote for the next job). sha256: what
    the build job said, the zip's own unless given."""
    output = tmp_path / "output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    code = sign_release.main(["ci-sign", zip_path, "--channel", "dev", "--sequence", "7", "--out",
                              str(tmp_path / "sign"), "--sha256", ci_build.sha256_of(zip_path) if sha256 is None
                              else sha256])
    return code, output.read_text(encoding="utf-8")


NOTHING_SIGNS_DEV: list[list[TrustedKey]] = [
    [], [test_key.trusted(test_key.BACKUP, "backup")], [stable_key(), test_key.trusted(test_key.BACKUP, "backup")]]


@pytest.mark.parametrize("keys", NOTHING_SIGNS_DEV)
def test_while_no_key_is_listed_the_step_succeeds_unsigned(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                           capsys: pytest.CaptureFixture[str],
                                                           keys: list[TrustedKey]) -> None:
    hold(monkeypatch, keys)
    monkeypatch.setenv(KEY_VARIABLE, "")          # a repository without the secrets: GitHub gives empty text
    monkeypatch.setenv(PASSWORD_VARIABLE, "")
    assert run_ci_sign(tmp_path, monkeypatch, release_zip(tmp_path)) == (0, "signature=no\n")
    assert capsys.readouterr().out == ("::notice::no signing secrets in this run: the development build is not "
                                       "signed\n")
    secrets(monkeypatch)                          # the secrets first, the public key last, as the guide says
    (tmp_path / "output.txt").unlink()
    assert run_ci_sign(tmp_path, monkeypatch, release_zip(tmp_path)) == (0, "signature=no\n")
    said = capsys.readouterr().out
    assert said.startswith("::warning::the development build is not signed: ") and "lists no public key" in said
    assert signed(tmp_path) == []


@pytest.mark.parametrize("case", ["the backup key", "the public keys swapped", "a key for both channels",
                                  "the same key pasted twice", "a stable releases' key", "the backup key, no key listed"])
def test_a_misplaced_public_key_refuses_the_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                  capsys: pytest.CaptureFixture[str], case: str) -> None:
    """The secret's key is in the app as something else: publishing that build would make copies
    trust the key CI holds as more than it is. Also while no key for development builds is listed."""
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
        hold(monkeypatch, [stable_key(test_key.PRIMARY)])
    elif case == "the backup key, no key listed":
        key = pem(test_key.BACKUP)
        hold(monkeypatch, [test_key.trusted(test_key.BACKUP, "backup")])
    secrets(monkeypatch, key)
    assert run_ci_sign(tmp_path, monkeypatch, release_zip(tmp_path)) == (1, "signature=refused\n")
    assert signed(tmp_path) == []
    said = capsys.readouterr().out.strip()
    assert said.startswith("::error::the development build must not be published") and len(said.splitlines()) == 1
    assert "update_keys.py" in said and "swapped" in said and "treat that key as exposed" in said
    says_no_secret(said, key)


@pytest.mark.parametrize("case, message", [
    ("no secrets", "no signing secrets in this run"),       # a fork, for instance
    ("wrong password", "wrong password"),
    ("no password", "one of the two secrets is empty"),
    ("no key", "one of the two secrets is empty"),
    ("another key", "lists no public key"),
    ("a mistyped public key", "lists no public key"),
    ("an unprotected key", "not protected by a password"),
    ("not a key", "not protected by a password"),
    ("a stable build", "of the master channel"),
    ("a broken zip", "not a release zip"),
    ("another zip than the build's", "not the one the build job made"),
    ("no checksum from the build", "gave no SHA-256"),
])
def test_whatever_stops_the_signing_fails_the_step(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                   capsys: pytest.CaptureFixture[str], case: str, message: str) -> None:
    key, password, zip_path = pem(), PASSWORD, release_zip(tmp_path)
    if case == "wrong password":
        password = PASSWORD + " not"
    elif case == "another key":
        key = pem(test_key.OTHER)
    elif case == "a mistyped public key":
        hold(monkeypatch, [{**dev_key(), "public_key": "a typing mistake"}])
    elif case == "an unprotected key":
        key = pem(password="")
    elif case == "not a key":
        key = "rubbish"
    elif case == "a stable build":
        zip_path = release_zip(tmp_path, "2.0.0", "master")
    elif case == "a broken zip":
        Path(zip_path).write_bytes(b"not a zip")
    monkeypatch.setenv(KEY_VARIABLE, "" if case in ("no key", "no secrets") else key)
    monkeypatch.setenv(PASSWORD_VARIABLE, "" if case in ("no password", "no secrets") else password)
    sha256 = {"another zip than the build's": "0" * 64, "no checksum from the build": ""}.get(case)
    assert run_ci_sign(tmp_path, monkeypatch, zip_path, sha256) == (1, "signature=refused\n")
    assert signed(tmp_path) == []
    said = capsys.readouterr().out
    assert said.startswith("::error::") and message in said and len(said.strip().splitlines()) == 1
    assert "the development build is not signed, and nothing is published" in said
    says_no_secret(said, key)


def test_the_test_keys_of_a_source_copy_never_sign_in_ci(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                         capsys: pytest.CaptureFixture[str]) -> None:
    hold(monkeypatch, [dev_key(test_key.OTHER)])
    keys = tmp_path / "keys.json"
    keys.write_text(json.dumps([dev_key()]), encoding="utf-8")
    monkeypatch.setenv(update_trust.TEST_KEYS_VARIABLE, str(keys))
    secrets(monkeypatch)
    assert sign(release_zip(tmp_path), tmp_path / "sign") == "refused"
    assert signed(tmp_path) == []
    assert "lists no public key" in capsys.readouterr().out


def test_a_build_that_is_not_there_signs_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    secrets(monkeypatch)
    assert sign(str(tmp_path / "missing.zip"), tmp_path / "sign") == "refused"
    assert signed(tmp_path) == []


def test_an_unexpected_fault_never_quotes_what_it_was_given(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                            capsys: pytest.CaptureFixture[str]) -> None:
    def broken(*args: object, **kwargs: object) -> Any:
        raise RuntimeError("%s %s" % (PASSWORD, pem()))
    monkeypatch.setattr(sign_release, "sign", broken)
    secrets(monkeypatch)
    assert sign(release_zip(tmp_path), tmp_path / "sign") == "refused"
    assert capsys.readouterr().out.strip() == (
        "::error::the development build is not signed, and nothing is published: RuntimeError")


def test_the_stable_secrets_are_never_used_for_a_dev_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in zip(sign_release.SECRETS["master"], (pem(), PASSWORD)):
        monkeypatch.setenv(name, value)
    assert run_ci_sign(tmp_path, monkeypatch, release_zip(tmp_path))[0] == 1


# ---------------------------------------------------------------- what is signed
def built_and_signed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[str, Path]:
    zip_path, out = release_zip(tmp_path), tmp_path / "sign"
    secrets(monkeypatch)
    assert sign(zip_path, out) == "yes"
    return zip_path, out


def test_the_names_of_the_two_files_are_the_updaters() -> None:
    assert ci_build.MANIFEST_NAME % VERSION == MANIFEST
    assert ci_build.SIGNATURE_NAME % VERSION == SIGNATURE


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
    assert sign(zip_path, tmp_path / "sign") == "yes"
    assert (tmp_path / "sign" / MANIFEST).stat().st_size <= update_trust.MOST


def test_the_dev_key_is_no_key_for_a_stable_release(tmp_path: Path) -> None:
    """Its private half is on GitHub: it must never pass for a stable release's."""
    zip_path = release_zip(tmp_path, "2.0.0", "master")
    manifest = test_key.encode(test_key.fields(size=os.path.getsize(zip_path),
                                               sha256=hashlib.sha256(Path(zip_path).read_bytes()).hexdigest()))
    with pytest.raises(verify_release.Problem, match="doesn't know"):
        verify_release.check(zip_path, manifest, test_key.sign(manifest), APP_KEYS)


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
