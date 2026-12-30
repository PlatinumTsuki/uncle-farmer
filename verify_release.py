"""Check a release zip against its signed manifest, as the updater does (docs/UPDATER_SIGNING.md).

    python verify_release.py UncleFarmer-2.0.0.zip
    python verify_release.py <zip> --manifest <file> --signature <file>

For a zip that was downloaded by hand or passed on: it needs the two files of the release beside
it, UncleFarmer-<version>.manifest.json and .manifest.sig. The keys are those of
unclefarmer/update_keys.py (and, as when the app runs from source, of the file
UNCLEFARMER_UPDATE_TEST_KEYS names). It checks the signature, the version, channel and expiry, the
zip's size and SHA-256 and each file in it. It cannot know which releases a copy has already seen,
so an old release whose signature hasn't expired passes.

sign_release.py runs the same check on what it has just signed. ci_build.py draft-stable uses
check_as_installed, which takes a stable release exactly as a player's copy does.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
import zipfile
from typing import Any

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from unclefarmer import update_trust, updater  # noqa: E402
from unclefarmer.update_keys import TrustedKey  # noqa: E402

BUILD = "Uncle Farmer/" + updater.BUILD_FILE      # as release.py's make_zip names it


class Problem(Exception):
    """Why the files can't be accepted, in words for whoever runs the tool."""


def build_info(zip_path: str) -> tuple[str, str]:
    """(version, channel) from the zip's build.json."""
    try:
        with zipfile.ZipFile(zip_path) as z:
            raw: Any = json.loads(z.read(BUILD))
        version, channel = str(raw["version"]), str(raw["channel"])
    except (OSError, zipfile.BadZipFile, KeyError, TypeError, ValueError) as e:
        raise Problem("%s is not a release zip with a %s: %s" % (zip_path, BUILD, e)) from e
    if channel != ("dev" if updater.is_dev(version) else "master"):
        raise Problem("build.json says channel %r for version %r" % (channel, version))
    return version, channel


def file_sha256(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check(zip_path: str, manifest: bytes, signature: bytes, keys: list[TrustedKey]) -> update_trust.Manifest:
    """The manifest, when it is a good signature of this zip by one of keys; Problem otherwise."""
    version, channel = build_info(zip_path)
    try:
        signed = update_trust.verify(manifest, signature, keys=keys, state=update_trust.State(), version=version,
                                     channel=channel, asset="UncleFarmer-%s.zip" % version,
                                     local_time=time.time()).manifest
        update_trust.check_download(signed, os.path.getsize(zip_path), file_sha256(zip_path))
        if signed.files is not None:
            with tempfile.TemporaryDirectory() as folder:
                with zipfile.ZipFile(zip_path) as z:
                    z.extractall(folder)
                update_trust.check_files(signed.files, folder)
    except update_trust.TrustError as e:
        cause = " (%s)" % e.__cause__ if e.__cause__ else ""
        raise Problem("%s%s" % (e, cause)) from e
    except (OSError, zipfile.BadZipFile) as e:
        raise Problem("the files of the zip can't be checked: %s" % e) from e
    return signed


def check_as_installed(zip_path: str, manifest: bytes, signature: bytes, keys: list[TrustedKey]) -> None:
    """Take a stable release as an installed copy holding these keys does, step by step, with the
    app's own code (update_trust.SignedDownload in "mandatory"): the two files, the zip, then what
    unpacks from it. Problem when that copy would refuse it, or would not check it at all."""
    version, channel = build_info(zip_path)
    if channel != "master":
        raise Problem("%s is not a stable release" % version)
    if not update_trust.must_be_signed(keys):
        raise Problem("this version's update_keys.py lists no usable key for stable releases")
    size, now = os.path.getsize(zip_path), time.time()
    files = {update_trust.manifest_name(version): manifest, update_trust.signature_name(version): signature}

    def fetch(_url: object, name: str) -> tuple[bytes, float | None]:
        return files[name], now

    def log(text: str, _level: str) -> None:
        print("   %s" % text, flush=True)

    with tempfile.TemporaryDirectory() as folder:
        signed = update_trust.SignedDownload(
            "mandatory", keys=keys, state_path=os.path.join(folder, update_trust.STATE_NAME), version=version,
            channel=channel, asset="UncleFarmer-%s.zip" % version, size=size, warn=None, log=log)
        try:
            signed.manifest(["the manifest"], ["the signature"], fetch)
            signed.check_zip(size, file_sha256(zip_path))
            unpacked = os.path.join(folder, "new")
            with zipfile.ZipFile(zip_path) as z:
                z.extractall(unpacked)
            signed.check_tree(unpacked)
        except update_trust.TrustError as e:
            raise Problem("%s%s" % (e, " (%s)" % e.__cause__ if e.__cause__ else "")) from e
        except (OSError, zipfile.BadZipFile) as e:
            raise Problem("the files of the zip can't be checked: %s" % e) from e
    if signed.expired:       # a player's copy goes on past that; a release made today can't be
        raise Problem("the signed description has already expired")


def read(path: str) -> bytes:
    """A manifest or signature file; a byte more than allowed when it is too large."""
    try:
        with open(path, "rb") as f:
            return f.read(update_trust.MOST + 1)
    except OSError as e:
        raise Problem("can't read %s: %s" % (path, e.strerror)) from e


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("zip", help="the release zip")
    ap.add_argument("--manifest", help="default: UncleFarmer-<version>.manifest.json beside the zip")
    ap.add_argument("--signature", help="default: the manifest's name ending in .sig")
    a = ap.parse_args(argv)
    try:
        keys = update_trust.trusted_keys(frozen=False)
        if not keys:
            raise Problem("this copy lists no signing key (unclefarmer/update_keys.py): nothing can be verified")
        version, _channel = build_info(a.zip)
        manifest = a.manifest or os.path.join(os.path.dirname(os.path.abspath(a.zip)),
                                              update_trust.manifest_name(version))
        signature = a.signature or os.path.splitext(manifest)[0] + ".sig"
        signed = check(a.zip, read(manifest), read(signature), keys)
    except Problem as e:
        print("NOT VERIFIED: %s" % e)
        return 1
    print("OK: Uncle Farmer %s (%s channel, sequence %d) is the signed file; the signature expires %s"
          % (signed.version, signed.channel, signed.sequence, signed.expires_at))
    return 0


if __name__ == "__main__":
    sys.exit(main())
