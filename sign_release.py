"""Sign a release zip for the updater (docs/UPDATER_SIGNING.md). new-key and sign are run by hand
by whoever holds the key; ci-sign is CI's step, for the development builds and the stable releases.

    python sign_release.py new-key --key-id <name> --role primary [--channel dev] --out <key file>
    python sign_release.py sign <zip> --channel master --run <run id> --repo <owner/name> --key <name>=<key file>
    python sign_release.py sign <zip> --channel dev --sequence 740 --key <name>=<key file>
    python sign_release.py ci-sign <zip> --sequence <number> --out <folder> [--channel master --sha256 <zip's>]

ci-sign signs a development build with the key in the environment: UPDATE_SIGNING_KEY_DEV (the key
file's text) and UPDATE_SIGNING_PASSWORD_DEV (its password), set from the repository's secrets. It
asks nothing, writes neither of them anywhere, and only signs with the key that
unclefarmer/update_keys.py lists for the development builds. When it can't sign (no secrets, a
wrong password, a key that isn't listed) it says why and still succeeds: the build goes out
unsigned. When the secret's key is listed as something else than the development builds' own key
(the two public keys swapped, the backup key in the secret), it says signature=refused, and the
build is not published at all: copies would trust the key CI holds as more than it is.

With --channel master it signs a stable release, with UPDATE_SIGNING_KEY_MASTER and
UPDATE_SIGNING_PASSWORD_MASTER, and is strict: whatever stops the signing is an error and fails the
step, since players' copies refuse an unsigned stable release. The zip must have the SHA-256 the build
job gave (--sha256). Only while update_keys.py lists no key for stable releases does it say so and
succeed: nothing is signed yet, as before.

sign writes UncleFarmer-<version>.manifest.json and .manifest.sig beside the zip (or into --out),
the two files to attach to the release. The version and channel come from the zip's build.json.
Before writing them it checks its own work with the app's code (verify_release.check). --key may
be repeated, to sign with an old and a new key while one replaces the other. For a stable release it
first asks GitHub about the run on master that built the zip (ci_build.py, which says what must
hold; gh must be logged in), and that run's number is the sequence number: none is typed.

A key file is an Ed25519 private key, PEM, protected by a password, that other users of the PC
can't read. The password is asked for (ci-sign reads it from the environment) and never printed.
new-key takes one of 12 characters or more, all of them visible ones.
It needs the cryptography package of the dev or signing dependency group (uv sync).
"""

from __future__ import annotations

import argparse
import base64
import datetime
import getpass
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import zipfile
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

import ci_build  # noqa: E402
import verify_release  # noqa: E402
from unclefarmer import ed25519, update_keys, update_trust  # noqa: E402
from unclefarmer.update_keys import TrustedKey  # noqa: E402
from verify_release import Problem  # noqa: E402

DAYS = {"master": 400, "dev": 45}       # how long a signature lasts, by channel
# ci-sign, by channel: the variables of the private key (the key file's text) and of its password
SECRETS = {"dev": ("UPDATE_SIGNING_KEY_DEV", "UPDATE_SIGNING_PASSWORD_DEV"),
           "master": ("UPDATE_SIGNING_KEY_MASTER", "UPDATE_SIGNING_PASSWORD_MASTER")}
BUILDS = {"dev": "development build", "master": "stable release"}       # in what ci-sign says
SIGNED, UNSIGNED, REFUSED = "yes", "no", "refused"   # what ci-sign says, the step's signature= output
MIN_PASSWORD = 12                       # the shortest password new-key takes
OTHERS = {"WD": "Everyone", "BU": "Users", "AU": "Authenticated Users"}      # as Windows' SDDL names them


class Misplaced(Problem):
    """update_keys.py lists the secret's key, but not as the own key of the builds it signs."""


def readable_in(sddl: str) -> list[str]:
    """The groups of every user that an access list (SDDL) lets read the file."""
    found: list[str] = []
    for ace in re.findall(r"\(([^()]*)\)", sddl):
        parts = ace.split(";")
        if len(parts) < 6 or parts[0] != "A" or parts[5] not in OTHERS:
            continue
        rights = parts[2]
        if rights.startswith("0x"):
            reads = bool(int(rights, 16) & 0x90000001)      # read data, generic read, generic all
        else:
            reads = not {rights[i:i + 2] for i in range(0, len(rights), 2)}.isdisjoint({"FA", "GA", "FR", "GR", "CC"})
        if reads:
            found.append(OTHERS[parts[5]])
    return found


def readable_by_others(path: str) -> list[str]:
    """Who else may read this file; [] when nobody, or when that can't be found out (said then)."""
    if sys.platform != "win32":
        return ["other users"] if os.stat(path).st_mode & (stat.S_IRGRP | stat.S_IROTH) else []
    with tempfile.TemporaryDirectory() as folder:
        saved = os.path.join(folder, "acl")
        done = subprocess.run(["icacls", os.path.abspath(path), "/save", saved], capture_output=True)
        if done.returncode or not os.path.isfile(saved):
            print("note: the permissions of %s can't be read; make sure nobody else can read it" % path)
            return []
        with open(saved, "rb") as f:
            return readable_in(f.read().decode("utf-16", "replace"))


def _account() -> str:
    """The current Windows account, as icacls takes it in any shell."""
    return "%s\\%s" % (os.environ.get("USERDOMAIN", "."), getpass.getuser())


def restrict_command(path: str) -> str:
    """The command that leaves a key file to the current user only. It works in PowerShell and cmd."""
    if sys.platform != "win32":
        return 'chmod 600 "%s"' % path
    # /inheritance:r drops what the folder gave; /remove:g what was granted to everyone's groups on the file
    return ('icacls "%s" /inheritance:r /grant:r "%s:F" /remove:g "*S-1-1-0" "*S-1-5-32-545" "*S-1-5-11"'
            % (path, _account()))


def _keep_private(path: str) -> None:
    """Only the current user may read the new key file."""
    if sys.platform != "win32":
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
        return
    done = subprocess.run(["icacls", os.path.abspath(path), "/inheritance:r", "/grant:r", _account() + ":F"],
                          capture_output=True)
    if done.returncode:
        print("note: the permissions of %s couldn't be restricted; do it by hand" % path)


def _new_password() -> str:
    """The password of a new key, typed twice."""
    password = getpass.getpass("Password for the new key: ")
    if not password:
        raise Problem("a key without a password is not made")
    if not password.isprintable():      # Ctrl+V in a classic console types one control character
        raise Problem("the password holds a character that can't be seen. In a classic console, paste with a "
                      "right click: Ctrl+V types such a character there instead of pasting")
    if len(password) < MIN_PASSWORD:
        raise Problem("the password needs %d characters or more" % MIN_PASSWORD)
    if getpass.getpass("The same password again: ") != password:
        raise Problem("the two passwords differ")
    return password


def new_key(key_id: str, role: str, path: str, channel: str = "") -> None:
    password = _new_password()
    key = Ed25519PrivateKey.generate()
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.BestAvailableEncryption(password.encode("utf-8")))
    try:
        with open(path, "xb") as f:       # never over an existing key
            f.write(pem)
    except OSError as e:
        raise Problem("can't write %s: %s" % (path, e.strerror)) from e
    _keep_private(path)
    print("The private key is in %s. Back it up; it can't be made again.\n"
          "Its public entry, for unclefarmer/update_keys.py:" % path)
    print(json.dumps(_entry(key_id, key.public_key().public_bytes_raw(), role, channel), indent=4))
    if os.path.abspath(path).casefold().startswith(ROOT.casefold() + os.sep):     # last, so it isn't missed
        print("WARNING: the private key is inside the repository's folder. Move it out: it must never be committed.")


def _entry(key_id: str, public: bytes, role: str, channel: str = "") -> TrustedKey:
    entry: TrustedKey = {"key_id": key_id, "public_key": base64.b64encode(public).decode(), "role": role,
                         "valid_from": "", "valid_until": ""}
    if channel:
        entry["channel"] = channel
    return entry


def load_key(path: str) -> Ed25519PrivateKey:
    try:
        with open(path, "rb") as f:
            pem = f.read()
    except OSError as e:
        raise Problem("can't read the key %s: %s" % (path, e.strerror)) from e
    others = readable_by_others(path)
    if others:
        raise Problem("the key %s can be read by %s. Restrict it first:\n  %s"
                      % (path, ", ".join(others), restrict_command(path)))
    _check_protected(pem, path)
    return _private_key(pem, getpass.getpass("Password of %s: " % path), path)


def _check_protected(pem: bytes, path: str) -> None:
    if b"ENCRYPTED" not in pem:
        raise Problem("the key %s is not protected by a password" % path)


def _private_key(pem: bytes, password: str, path: str) -> Ed25519PrivateKey:
    """The key of a PEM text; path names it in what is said."""
    _check_protected(pem, path)
    try:
        key = serialization.load_pem_private_key(pem, password.encode("utf-8"))
    except (ValueError, TypeError):
        raise Problem("wrong password, or %s is not a private key" % path) from None
    if not isinstance(key, Ed25519PrivateKey):
        raise Problem("%s is not an Ed25519 key" % path)
    return key


def zip_files(zip_path: str) -> dict[str, dict[str, object]]:
    """Each file of the zip by its name there: what the manifest's files holds."""
    files: dict[str, dict[str, object]] = {}
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if not info.is_dir():
                files[info.filename] = {"size": info.file_size, "sha256": hashlib.sha256(z.read(info)).hexdigest()}
    return files


def _utc(moment: datetime.datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def manifest_for(zip_path: str, sequence: int, days: int, min_version: str, revoked: list[str]) -> dict[str, Any]:
    version, channel = verify_release.build_info(zip_path)
    now = datetime.datetime.now(datetime.UTC)
    manifest: dict[str, Any] = {
        "format": update_trust.FORMAT, "product": update_trust.PRODUCT, "version": version, "channel": channel,
        "asset": "UncleFarmer-%s.zip" % version, "size": os.path.getsize(zip_path),
        "sha256": verify_release.file_sha256(zip_path), "issued_at": _utc(now),
        "expires_at": _utc(now + datetime.timedelta(days=days)), "sequence": sequence}
    if min_version:
        manifest["min_version"] = min_version
    if revoked:
        manifest["revoked_keys"] = revoked
    manifest["files"] = zip_files(zip_path)
    return manifest


def _verification_keys(signers: list[tuple[str, bytes]], revoked: list[str], channel: str) -> list[TrustedKey]:
    """What the app will check the signatures with: its own entry for a listed key_id (with its
    role and dates), one made from the key otherwise. Says what a player's copy would not take."""
    keys: list[TrustedKey] = []
    for key_id, public in signers:
        entry = _entry(key_id, public, "primary")
        listed = [k for k in update_trust.trusted_keys(frozen=False) if k["key_id"] == key_id]
        if not listed:
            print("note: %s is not listed in unclefarmer/update_keys.py: no copy accepts it until it is" % key_id)
        elif listed[0]["public_key"] != entry["public_key"]:
            print("WARNING: unclefarmer/update_keys.py lists another public key as %s" % key_id)
        elif not update_trust.signs(listed[0], channel):
            print("WARNING: %s signs only the %s channel: no copy accepts it for %s"
                  % (key_id, listed[0].get("channel"), channel))
        keys.append(listed[0] if listed else entry)
    if revoked and not any(k["role"] == "backup" for k in keys):
        print("WARNING: only a copy that lists one of these keys as its backup key withdraws what you name, and "
              "unclefarmer/update_keys.py here lists none of them as one")
    return keys


def sign(zip_path: str, channel: str, sequence: int, key_files: list[str], out: str = "", days: int | None = None,
         min_version: str = "", revoked: list[str] | None = None,
         loaded: list[tuple[str, Ed25519PrivateKey]] | None = None,
         keys: list[TrustedKey] | None = None) -> tuple[str, str]:
    """Write the manifest and signature files and return their paths; Problem, with nothing
    written, when they wouldn't pass the app's own check. loaded holds keys already read, beside
    key_files; keys, when given, are exactly what the signatures are checked with."""
    version, built = verify_release.build_info(zip_path)
    if channel != built:
        raise Problem("the zip is a build of the %s channel, not %s" % (built, channel))
    days = DAYS[channel] if days is None else days
    if days <= 0:
        raise Problem("--days must be above 0")
    manifest = manifest_for(zip_path, sequence, days, min_version, revoked or [])
    data = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    signers: list[tuple[str, bytes]] = []
    signatures: list[dict[str, str]] = []
    holders = list(loaded or [])
    for spec in key_files:
        key_id, found, path = spec.partition("=")
        if not (key_id and found and path):
            raise Problem("--key is <name of the key>=<key file>, not %r" % spec)
        holders.append((key_id, load_key(path)))
    for key_id, key in holders:
        signature, public = key.sign(data), key.public_key().public_bytes_raw()
        if not ed25519.verify(public, data, signature):
            raise Problem("the signature made with %s doesn't verify" % key_id)
        signers.append((key_id, public))
        signatures.append({"key_id": key_id, "signature": base64.b64encode(signature).decode()})
    signature_data = (json.dumps({"signatures": signatures}, indent=2) + "\n").encode("utf-8")
    verify_release.check(zip_path, data, signature_data,
                         _verification_keys(signers, revoked or [], channel) if keys is None else keys)
    folder = out or os.path.dirname(os.path.abspath(zip_path))
    paths = (os.path.join(folder, update_trust.manifest_name(version)),
             os.path.join(folder, update_trust.signature_name(version)))
    try:
        for path, content in zip(paths, (data, signature_data)):
            with open(path, "wb") as f:
                f.write(content)
    except OSError as e:
        raise Problem("can't write into %s: %s" % (folder, e.strerror)) from e
    return paths


def _annotate(level: str, text: str) -> None:
    """One line, shown on the run's summary page when this is GitHub Actions."""
    print(("::%s::%s" if os.environ.get("GITHUB_ACTIONS") else "%s: %s") % (level, text), flush=True)


def ci_sign(zip_path: str, sequence: int, out: str, channel: str = "dev", sha256: str = "") -> str:
    """Sign a build with the key of CI's secrets for its channel (see the module notes). sha256 is the
    zip's as the build job gave it: a stable release isn't signed without it. SIGNED when
    the two files were written; UNSIGNED when a development build is to go out without them, or when
    the app lists no key for stable releases yet; REFUSED when the build must not go out (Misplaced,
    and anything that stops a stable release's signing). Never raises and never prints the key or
    the password: whatever is wrong is said."""
    key_variable, password_variable = SECRETS[channel]
    pem = os.environ.pop(key_variable, "")          # popped: no program started from here sees them
    password = os.environ.pop(password_variable, "").rstrip("\r\n")
    build, strict = BUILDS[channel], channel == "master"
    level, unsigned = ("error", REFUSED) if strict else ("warning", UNSIGNED)
    if strict and not update_keys.lists_stable_key():
        _annotate("notice", "unclefarmer/update_keys.py lists no key for stable releases yet: this one is neither "
                            "signed nor drafted, only kept with this run")
        return UNSIGNED
    if not pem.strip() and not password:
        # with a key in the app, the copies holding it warn their players about an unsigned build
        _annotate(level if strict or update_keys.lists_dev_key() else "notice",
                  "no signing secrets in this run: the %s stays unsigned" % build)
        return unsigned
    try:
        if strict:
            _check_built(zip_path, sha256)
        key_id = _sign_with_secret(zip_path, sequence, out, pem, password, channel)
    except Misplaced as e:
        _annotate("error", "the %s must not be published: %s" % (build, " ".join(str(e).split())))
        return REFUSED
    except Problem as e:
        _annotate(level, "the %s is not signed: %s" % (build, " ".join(str(e).split())))
        return unsigned
    except Exception as e:
        # only the kind of the error: what it says could quote what it was given
        _annotate(level, "the %s is not signed: %s" % (build, type(e).__name__))
        return unsigned
    _annotate("notice", "the %s is signed with %s" % (build, key_id))
    return SIGNED


def _check_built(zip_path: str, sha256: str) -> None:
    """The zip is the one the build job made, not one put in its place since."""
    if not sha256:
        raise Problem("the build job gave no SHA-256 for the zip")
    if verify_release.file_sha256(zip_path) != sha256.lower():
        raise Problem("the zip is not the one the build job made: its SHA-256 differs")


def _sign_with_secret(zip_path: str, sequence: int, out: str, pem: str, password: str, channel: str) -> str:
    """Sign as ci_sign says and return the key's name; Problem (Misplaced for a key listed as
    something else), with nothing written, otherwise."""
    key_variable = SECRETS[channel][0]
    if not (pem.strip() and password):
        raise Problem("one of the two secrets is empty (%s, %s)" % SECRETS[channel])
    built = verify_release.build_info(zip_path)[1]
    if built != channel:
        raise Problem("only a %s is signed here, and this one is of the %s channel" % (BUILDS[channel], built))
    text = pem.lstrip("\ufeff").strip().replace("\r\n", "\n") + "\n"      # a byte order mark, Windows lines
    key = _private_key(text.encode("utf-8"), password, key_variable)
    public = base64.b64encode(key.public_key().public_bytes_raw()).decode()
    keys = update_trust.trusted_keys(frozen=True)      # what the built app holds: never the test keys
    listed = [k for k in keys if k["public_key"] == public]
    if not listed:
        raise Problem("unclefarmer/update_keys.py lists no public key for the key of %s" % key_variable)
    wrong = next((k for k in listed if k["role"] != "primary" or k.get("channel") != channel), None)
    if wrong is not None:       # every entry that holds it: the same key pasted twice counts too
        raise Misplaced(
            "unclefarmer/update_keys.py lists the public key of %s as %s, not only as the %ss' own "
            "key (are two public keys swapped?). Fix update_keys.py with a new commit. If the secret holds the "
            "backup private key, delete the secret and treat that key as exposed"
            % (key_variable, wrong["key_id"], BUILDS[channel]))
    os.makedirs(out, exist_ok=True)
    sign(zip_path, channel, sequence, [], out, loaded=[(listed[0]["key_id"], key)], keys=keys)
    return listed[0]["key_id"]


def _sequence(zip_path: str, channel: str, sequence: int | None, run_id: str, repo: str) -> int:
    """The number to sign by hand with: the one typed for a development build, and for a stable release
    its run's, once GitHub has confirmed that the run on master built this zip (it stops otherwise). A
    number too high would make copies refuse every later release."""
    if channel != "master":
        if sequence is None:
            raise Problem("a development build needs --sequence, the number after -dev. in its version")
        return sequence
    if not run_id:
        raise Problem("a stable release needs --run, the id of the run on master that built the zip")
    number = ci_build.number_to_sign(ci_build.stable_build(zip_path, run_id, repo=repo))
    if sequence not in (None, number):
        raise Problem("the sequence number of this release is its run's, %d, not %d" % (number, sequence))
    return number


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new-key", help="make a key pair, the private half protected by a password")
    n.add_argument("--key-id", required=True)
    n.add_argument("--role", required=True, choices=("primary", "backup"))
    n.add_argument("--out", required=True, help="the private key's file, outside the repository")
    n.add_argument("--channel", default="", choices=("", "dev", "master"),
                   help="the only channel the key may sign (default: both)")
    c = sub.add_parser("ci-sign", help="sign a build with the key in the environment (CI)")
    c.add_argument("zip")
    c.add_argument("--sequence", required=True, type=int, help="the run number: it only grows")
    c.add_argument("--out", required=True, help="the folder for the two files")
    c.add_argument("--channel", default="dev", choices=sorted(SECRETS),
                   help="whose key and rules: dev (default) or master, where a failure fails the step")
    c.add_argument("--sha256", default="", help="the zip's SHA-256 from the build job (needed for master)")
    s = sub.add_parser("sign", help="write a release zip's manifest and signature")
    s.add_argument("zip")
    s.add_argument("--channel", required=True, choices=sorted(DAYS))
    s.add_argument("--run", default="", help="stable release: the id of the run on master that built the zip")
    s.add_argument("--repo", default="", help="stable release: owner/name of the repository of that run")
    s.add_argument("--sequence", type=int,
                   help="development build: the number after -dev. in its version (a stable release: its run's number)")
    s.add_argument("--key", required=True, action="append", help="<name of the key>=<key file> (repeatable)")
    s.add_argument("--days", type=int, help="how long the signature lasts (master 400, dev 45)")
    s.add_argument("--min-version", default="")
    s.add_argument("--revoke", action="append", help="withdraw this key (repeatable; needs the backup key)")
    s.add_argument("--out", default="", help="the folder for the two files (default: the zip's)")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "new-key":
            new_key(a.key_id, a.role, a.out, a.channel)
        elif a.cmd == "ci-sign":
            outcome = ci_sign(a.zip, a.sequence, a.out, a.channel, a.sha256)
            output = os.environ.get("GITHUB_OUTPUT")
            if output:
                with open(output, "a", encoding="utf-8") as f:
                    f.write("signature=%s\n" % outcome)
            # a dev build's step succeeds all the same: publish-dev acts on what was said
            return 1 if a.channel == "master" and outcome == REFUSED else 0
        else:
            sequence = _sequence(a.zip, a.channel, a.sequence, a.run, a.repo)
            for path in sign(a.zip, a.channel, sequence, a.key, a.out, a.days, a.min_version, a.revoke):
                print("written:", path)
    except Problem as e:
        print("error: %s" % e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
