"""Checking a signed update: what the signature files hold and whether this copy accepts them.
The updater uses it (SignedDownload) when the update_signature setting is "warn" or "require", for a
development build once this copy holds a key for them, and for every stable release once this copy
lists a key for those (updater.signature_setting); otherwise nothing here runs.

A signed release carries two files beside its zip:

  UncleFarmer-<version>.manifest.json   what was signed: the product, version, channel, the zip's
                                        name, size and SHA-256, when it was issued and expires, a
                                        sequence number that grows with each release of a channel,
                                        optionally min_version, revoked_keys and files (the size
                                        and SHA-256 of each file in the zip, by its name there)
  UncleFarmer-<version>.manifest.sig    {"signatures": [{"key_id": "...", "signature": "<base64>"}]},
                                        Ed25519 signatures of the manifest file's exact bytes; one
                                        good one is enough

When files is there, the unpacked tree is compared with it too (check_files).

verify() checks the signature over the bytes as received and only then reads them. It raises a
TrustError, and nothing else, for everything it refuses.

The state file (logs/update-trust.json) remembers, per channel, the highest sequence and version
accepted, and the withdrawn keys. A release is only remembered once its files passed too. A
withdrawal signed by a backup key is not held back by the remembered sequence and version, and sets
both back to its own, though never below the installed version: a stolen everyday key could have
pushed them out of reach. Reading the file never refuses anything: a missing or broken one is an
empty one.

"mandatory" is how a stable release is checked, whatever the setting says: a release without a good
signature is refused, from the first one on. It is never a value of the setting.

In "warn" and "mandatory", an expired manifest is only written to the log: the player can do nothing
about it. Its signature is good all the same, so the zip and the files are still compared with it.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import os
import re
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from . import ed25519
from . import jsonio as json
from .i18n import _
from .update_keys import KEYS, TrustedKey

PRODUCT = "UncleFarmer"
FORMAT = 1
MOST = 64 * 1024                # what a manifest or a signature file may be
STATE_NAME = "update-trust.json"
TEST_KEYS_VARIABLE = "UNCLEFARMER_UPDATE_TEST_KEYS"      # a file of test keys, only when run from source
_KEY_FIELDS = ("key_id", "public_key", "role", "valid_from", "valid_until")      # a key's, without "channel"
FAR = 24 * 3600                 # a local clock further than this from the server's is not believed
NO_DATE_GRACE = 7 * 24 * 3600   # the leeway on dates when the server gave no Date
_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-dev\.[0-9]+)?")    # updater.VERSION, in ASCII digits
_SHA256 = re.compile(r"[0-9a-fA-F]{64}")

Mode = Literal["off", "warn", "require", "mandatory"]
CHECKED = ("warn", "require", "mandatory")      # the modes in which a download is checked
# The pauses, in seconds, before an unpacked file that can't be read is tried again (all files
# together, in "mandatory"): an antivirus often holds a new file for a moment.
HELD_WAITS = (0.5, 1.0, 2.0, 4.0)
Reason = Literal["unreadable", "format", "invalid", "unknown_key", "revoked", "key_window", "expired",
                 "mismatch", "rollback", "zip", "tree", "broken", "absent", "unsigned", "unreachable", "ambiguous"]
MISSING: tuple[Reason, ...] = ("absent", "unsigned")    # the release simply carries no (whole) signature
PASSING: tuple[Reason, ...] = ("unreachable", "broken")     # says nothing about the release: it may pass later


class TrustError(Exception):
    """Why a signed update is not accepted: reason for the code and the log, the message for the player.
    outdated comes with "expired": what that manifest says, everything else about it being accepted.
    altered comes with "tree": signed files are missing or changed, as an antivirus does it."""

    def __init__(self, reason: Reason, outdated: Verified | None = None, altered: bool = False) -> None:
        self.reason: Reason = reason
        self.outdated, self.altered = outdated, altered
        super().__init__(_message(reason))


class Cancelled(Exception):
    """The player cancelled the update while the signature files were fetched: nothing is wrong with them."""


def _message(reason: Reason) -> str:
    messages: dict[Reason, str] = {
        "unreadable": _("The signed description of the update can't be read."),
        "format": _("The signed description of the update is in a format this copy doesn't know."),
        "invalid": _("The update's signature is not valid."),
        "unknown_key": _("The update is signed with a key this copy doesn't know."),
        "revoked": _("The update is signed with a key that was withdrawn."),
        "key_window": _("The update is signed with a key that isn't valid at this date."),
        "expired": _("The signed description of the update has expired. It has to be published again."),
        "mismatch": _("The signed description is for another update."),
        "rollback": _("The signed update is older than one this copy has already seen."),
        "zip": _("The downloaded update is not the file that was signed."),
        "tree": _("The unpacked update doesn't match the files that were signed."),
        "absent": _("This update has no signature."),
        "unsigned": _("The description of the update has no signature file."),
        "unreachable": _("The files of the update's signature couldn't be downloaded."),
        "ambiguous": _("The release holds more than one signature for this update."),
        "broken": _("The update's signature could not be checked."),
    }
    return messages[reason]


def manifest_name(version: str) -> str:
    return "%s-%s.manifest.json" % (PRODUCT, version)


def signature_name(version: str) -> str:
    return "%s-%s.manifest.sig" % (PRODUCT, version)


class SignedFile(BaseModel):
    """One file of the zip, as the manifest's files lists it."""
    model_config = ConfigDict(strict=True, extra="ignore", frozen=True)

    size: int
    sha256: str


class Manifest(BaseModel):
    """The signed fields. Types are strict (a number written as text is refused); a field this
    version doesn't know is ignored."""
    model_config = ConfigDict(strict=True, extra="ignore", frozen=True)

    format: int
    product: str
    version: str
    channel: str
    asset: str
    size: int
    sha256: str
    issued_at: str
    expires_at: str
    sequence: int
    min_version: str = ""
    revoked_keys: list[str] = []
    files: dict[str, SignedFile] | None = None      # by the name in the zip, "/" between folders


@dataclass(frozen=True)
class Seen:
    """The highest sequence and version accepted on one channel."""
    sequence: int
    version: str


@dataclass(frozen=True)
class State:
    channels: dict[str, Seen] = field(default_factory=dict[str, Seen])
    revoked_keys: frozenset[str] = frozenset()
    last_ok: float = 0.0


@dataclass(frozen=True)
class Verified:
    manifest: Manifest
    revoked_keys: frozenset[str]     # keys this manifest withdraws (signed by a backup key), to remember
    key_ids: tuple[str, ...] = ()    # the app's names of the keys whose signatures count, for the log


def _moment(text: str) -> float:
    """An ISO 8601 time with its zone, as a UNIX time; ValueError otherwise."""
    moment = datetime.datetime.fromisoformat(text)
    if moment.tzinfo is None:
        raise ValueError("a time without a zone")
    return moment.timestamp()


def version_numbers(version: str) -> tuple[int, ...]:
    """As updater.version_tuple orders versions: 1.0.1 < 1.0.1-dev.5 < 1.0.2."""
    return tuple(int(n) for n in re.findall(r"[0-9]+", version)[:4])


def judged_time(local: float, server: float | None) -> tuple[float, float]:
    """(the time to judge dates by, the leeway on them). server is the Date of the server's answer:
    it wins over a local clock more than a day away from it. Without one, the local clock is all
    there is, so dates get a week's leeway."""
    if server is None:
        return local, NO_DATE_GRACE
    return (server if abs(server - local) > FAR else local), 0.0


def _public_bytes(key: TrustedKey) -> bytes | None:
    try:
        data = base64.b64decode(key["public_key"], validate=True)
    except ValueError:
        return None
    return data if ed25519.decode_point(data) is not None else None


def _in_window(key: TrustedKey, now: float, grace: float) -> bool:
    try:
        start, end = key["valid_from"], key["valid_until"]
        return (not start or now >= _moment(start) - grace) and (not end or now <= _moment(end) + grace)
    except ValueError:
        return False


def signs(key: TrustedKey, channel: str) -> bool:
    """The key may sign releases of this channel: one that names none signs both."""
    return key.get("channel", "") in ("", channel)


def _usable(key: TrustedKey, state: State, now: float) -> bool:
    return key["key_id"] not in state.revoked_keys and _public_bytes(key) is not None and _in_window(key, now, 0.0)


def effective_mode(setting: str, keys: list[TrustedKey], state: State, now: float, channel: str = "") -> Mode:
    """The mode to act on. "require" acts as "warn" unless the app lists a primary key for the
    channel and holds a key of it that can be used: a mistake in what was shipped, or a channel
    that has no key of its own yet, never stops every player's updates. now is the PC's clock until
    the server's Date is known (SignedDownload.server_date). channel "" asks about any channel.
    "mandatory" stays what it is: neither a clock nor a withdrawn key turns it off."""
    if setting == "warn":
        return "warn"
    if setting == "mandatory":
        return "mandatory"
    if setting != "require":
        return "off"
    mine = [k for k in keys if not channel or signs(k, channel)]
    listed = any(k["role"] == "primary" and _public_bytes(k) is not None for k in mine)
    return "require" if listed and any(_usable(k, state, now) for k in mine) else "warn"


def has_signer(keys: list[TrustedKey], channel: str, state: State, now: float) -> bool:
    """This copy holds a primary key it can use for the channel: its releases are meant to be
    signed, so they are worth checking."""
    return any(k["role"] == "primary" and signs(k, channel) and _usable(k, state, now) for k in keys)


def must_be_signed(keys: list[TrustedKey]) -> bool:
    """This copy lists a real key for the stable releases: from then on it takes none that isn't
    signed. A key that was withdrawn, or is past its dates, still counts here: it must not turn the
    check off, and the backup key can sign in its place."""
    return any(k["role"] == "primary" and signs(k, "master") and _public_bytes(k) is not None for k in keys)


def missing_is_refused(mode: Mode, state: State, channel: str) -> bool:
    """A release without a manifest is refused in "mandatory", and in "require" once a signed release
    of this channel has been accepted: before that, it is signing not set up yet."""
    return mode == "mandatory" or (mode == "require" and channel in state.channels)


def is_refused(reason: Reason, mode: Mode, state: State, channel: str) -> bool:
    """Whether what is wrong stops the update, or is only said (or, for "expired", only logged)."""
    if reason in MISSING:
        return missing_is_refused(mode, state, channel)
    return mode == "require" or (mode == "mandatory" and reason != "expired")


def check_links(manifests: list[object], signatures: list[object]) -> None:
    """The release carries one manifest and one signature file; TrustError otherwise."""
    if len(manifests) > 1 or len(signatures) > 1:
        raise TrustError("ambiguous")
    if not manifests:
        raise TrustError("absent")
    if not signatures:
        raise TrustError("unsigned")


def _signatures(data: bytes) -> list[tuple[str, bytes]]:
    """(key_id, signature) pairs of a signature file; an entry of another shape is skipped."""
    raw: object = json.loads(data)
    entries: object = raw.get("signatures") if json.is_object(raw) else None
    if not json.is_array(entries):
        raise TrustError("unreadable")
    found: list[tuple[str, bytes]] = []
    for entry in entries:
        if not json.is_object(entry):
            continue
        key_id, text = entry.get("key_id"), entry.get("signature")
        if isinstance(key_id, str) and isinstance(text, str):
            try:
                found.append((key_id, base64.b64decode(text, validate=True)))
            except ValueError:
                continue
    if not found:
        raise TrustError("unreadable")
    return found


def _signers(manifest: bytes, signatures: list[tuple[str, bytes]], keys: list[TrustedKey], state: State,
             channel: str, now: float, grace: float) -> list[TrustedKey]:
    """The keys that signed these bytes and may be used; TrustError with the most telling reason
    when there is none."""
    good: list[TrustedKey] = []
    why: Reason = "unknown_key"
    for key_id, signature in signatures:
        for key in (k for k in keys if k["key_id"] == key_id):
            public = _public_bytes(key)
            if public is None or not signs(key, channel):     # another channel's key is no key here
                continue
            if key_id in state.revoked_keys:
                why = "revoked"
            elif not _in_window(key, now, grace):
                why = "key_window"
            elif ed25519.verify(public, manifest, signature):
                good.append(key)
            else:
                why = "invalid"
    if not good:
        raise TrustError(why)
    return good


def _read_manifest(data: bytes) -> Manifest:
    raw: object = json.loads(data)
    if not json.is_object(raw):
        raise TrustError("unreadable")
    number = raw.get("format")
    if type(number) is int and number != FORMAT:
        raise TrustError("format")
    try:
        manifest = Manifest.model_validate(raw)
        _moment(manifest.issued_at)
        _moment(manifest.expires_at)
    except (ValidationError, ValueError):
        raise TrustError("unreadable") from None
    if (manifest.size <= 0 or manifest.sequence < 0 or not _SHA256.fullmatch(manifest.sha256)
            or not _VERSION.fullmatch(manifest.version)
            or (manifest.min_version and not _VERSION.fullmatch(manifest.min_version))
            or any(f.size < 0 or not _SHA256.fullmatch(f.sha256) for f in (manifest.files or {}).values())):
        raise TrustError("unreadable")
    return manifest


def _check_release(manifest: Manifest, version: str, channel: str, asset: str, state: State,
                   withdraws: bool, installed: str) -> None:
    """withdraws: a backup key signed it and it withdraws keys, so what is remembered doesn't count,
    only the installed version."""
    if (manifest.product, manifest.version, manifest.channel, manifest.asset) != (PRODUCT, version, channel, asset):
        raise TrustError("mismatch")
    seen = state.channels.get(channel)
    offered = version_numbers(manifest.version)
    if withdraws:
        if offered < version_numbers(installed):
            raise TrustError("rollback")
    elif seen is not None and (manifest.sequence < seen.sequence or offered < version_numbers(seen.version)):
        raise TrustError("rollback")
    if manifest.min_version and offered < version_numbers(manifest.min_version):
        raise TrustError("rollback")


def _verify(manifest_bytes: bytes, signature_bytes: bytes, keys: list[TrustedKey], state: State, version: str,
            channel: str, asset: str, now: float, grace: float, installed: str) -> Verified:
    if len(manifest_bytes) > MOST or len(signature_bytes) > MOST:
        raise TrustError("unreadable")
    signers = _signers(manifest_bytes, _signatures(signature_bytes), keys, state, channel, now, grace)
    manifest = _read_manifest(manifest_bytes)
    # only a backup key withdraws keys: a stolen everyday key must not be able to withdraw the backup
    revoked = frozenset(manifest.revoked_keys) if any(k["role"] == "backup" for k in signers) else frozenset[str]()
    if all(k["key_id"] in revoked for k in signers):
        raise TrustError("revoked")
    _check_release(manifest, version, channel, asset, state, bool(revoked), installed)
    verified = Verified(manifest, revoked,
                        tuple(dict.fromkeys(k["key_id"] for k in signers if k["key_id"] not in revoked)))
    if now > _moment(manifest.expires_at) + grace:
        raise TrustError("expired", outdated=verified)
    return verified


def verify(manifest_bytes: bytes, signature_bytes: bytes, *, keys: list[TrustedKey], state: State, version: str,
           channel: str, asset: str, local_time: float, server_time: float | None = None,
           installed: str = "") -> Verified:
    """The manifest of the release on offer (its version, the channel of the setting and the zip's
    name), when a usable key signed these exact bytes and its fields fit. TrustError otherwise,
    also for a fault of the checking itself. installed is the version of the copy that asks: a
    withdrawal can't take it lower."""
    try:
        now, grace = judged_time(local_time, server_time)
        return _verify(manifest_bytes, signature_bytes, keys, state, version, channel, asset, now, grace, installed)
    except TrustError:
        raise
    except (ValueError, RecursionError):
        raise TrustError("unreadable") from None
    except Exception as e:
        raise TrustError("broken") from e


def check_download(manifest: Manifest, size: int, sha256: str) -> None:
    """The downloaded zip's size and SHA-256 against the signed ones."""
    if size != manifest.size or sha256.lower() != manifest.sha256.lower():
        raise TrustError("zip")


def _patiently[T](work: Callable[[], T], waits: Iterator[float]) -> T:
    """What work returns; tried again after the next of these waits while a file is held (OSError),
    never for one that is gone."""
    while True:
        try:
            return work()
        except FileNotFoundError:
            raise
        except OSError:
            wait = next(waits, None)
            if wait is None:
                raise
            time.sleep(wait)


def _tree(folder: str) -> dict[str, str]:
    """The path of each file under folder, by its name in the zip."""
    def stop(error: OSError) -> None:
        raise error                  # a folder that can't be read is not an empty one

    found: dict[str, str] = {}
    for parent, _dirs, names in os.walk(folder, onerror=stop):
        for name in names:
            path = os.path.join(parent, name)
            found[os.path.relpath(path, folder).replace(os.sep, "/")] = path
    return found


def _measured(path: str) -> tuple[int, str]:
    with open(path, "rb") as f:
        return os.path.getsize(path), hashlib.file_digest(f, "sha256").hexdigest()


def check_files(files: dict[str, SignedFile], folder: str, waits: Iterable[float] = ()) -> None:
    """The unpacked zip in folder holds exactly the signed files, each with its size and SHA-256.
    The TrustError's cause names what differs, for the log. waits: see HELD_WAITS."""
    left = iter(waits)
    found = _patiently(lambda: _tree(folder), left)
    missing, extra = files.keys() - found.keys(), found.keys() - files.keys()
    if missing or extra:
        raise TrustError("tree", altered=bool(missing)) from ValueError(
            "missing %s, not signed %s" % (sorted(missing)[:3], sorted(extra)[:3]))
    for name, path in found.items():
        try:
            size, digest = _patiently(lambda path=path: _measured(path), left)
        except FileNotFoundError:           # taken away since the listing
            raise TrustError("tree", altered=True) from ValueError("missing %s" % name)
        if size != files[name].size or digest != files[name].sha256.lower():
            raise TrustError("tree", altered=True) from ValueError("changed %s" % name)


def load_state(path: str) -> State:
    """What was remembered; an empty state for a missing, unreadable or broken file, and each
    part of another shape is left out. Never an error."""
    try:
        raw: object = json.read(path, {})
    except (OSError, ValueError, RecursionError):
        return State()
    if not json.is_object(raw):
        return State()
    channels: dict[str, Seen] = {}
    stored: object = raw.get("channels")
    if json.is_object(stored):
        for name, seen in stored.items():
            if json.is_object(seen):
                sequence, version = seen.get("sequence"), seen.get("version")
                if type(sequence) is int and isinstance(version, str) and _VERSION.fullmatch(version):
                    channels[name] = Seen(sequence, version)
    revoked: object = raw.get("revoked_keys")
    last: object = raw.get("last_ok")
    try:
        last_ok = float(last) if isinstance(last, (int, float)) else 0.0
    except OverflowError:       # an integer too large to be a time
        last_ok = 0.0
    return State(channels,
                 frozenset(k for k in revoked if isinstance(k, str)) if json.is_array(revoked) else frozenset[str](),
                 last_ok)


def accepted(state: State, verified: Verified, now: float) -> State:
    """The state once this release has been accepted: nothing in it ever goes down, but for the
    channel's sequence and version, which a withdrawal (verified.revoked_keys) sets to its own:
    verify() has seen that its version isn't below the installed one."""
    manifest = verified.manifest
    highest = Seen(manifest.sequence, manifest.version)
    if not verified.revoked_keys:
        seen = state.channels.get(manifest.channel, highest)
        highest = Seen(max(seen.sequence, manifest.sequence),
                       max(seen.version, manifest.version, key=version_numbers))
    return State({**state.channels, manifest.channel: highest}, state.revoked_keys | verified.revoked_keys, now)


def save_state(path: str, state: State) -> None:
    """Written atomically; OSError when it can't be."""
    json.save(path, {"channels": {name: {"sequence": s.sequence, "version": s.version}
                                  for name, s in state.channels.items()},
                     "revoked_keys": sorted(state.revoked_keys), "last_ok": state.last_ok})


def trusted_keys(frozen: bool) -> list[TrustedKey]:
    """The keys of update_keys.py. A copy run from source (never the built exe) also takes the keys
    of the file UNCLEFARMER_UPDATE_TEST_KEYS names, a JSON list of entries shaped as theirs."""
    keys = list(KEYS)
    name = "" if frozen else os.environ.get(TEST_KEYS_VARIABLE, "")
    if not name:
        return keys
    try:
        raw: object = json.read(name)
    except (OSError, ValueError, RecursionError):
        return keys
    for entry in raw if json.is_array(raw) else []:
        if (json.is_object(entry) and isinstance(entry.get("channel", ""), str)
                and all(isinstance(entry.get(k), str) for k in _KEY_FIELDS)):
            key: TrustedKey = {"key_id": entry["key_id"], "public_key": entry["public_key"], "role": entry["role"],
                               "valid_from": entry["valid_from"], "valid_until": entry["valid_until"]}
            if "channel" in entry:
                key["channel"] = entry["channel"]
            keys.append(key)
    return keys


# (url, file name) -> the file's bytes and the server's Date as a UNIX time (None without one)
Fetch = Callable[[object, str], "tuple[bytes, float | None]"]


class SignedDownload:
    """The signature checking of one download, for "warn", "require" or "mandatory": manifest()
    before the zip is asked for, check_zip() on what arrived and check_tree() on what was unpacked
    from it, each of the last two followed by remember(). In "require" and "mandatory" a refusal
    raises TrustError; in "warn" it goes to warn() and the update goes on. installed is this copy's
    version."""

    def __init__(self, setting: str, *, keys: list[TrustedKey], state_path: str, version: str, channel: str,
                 asset: str, size: int, warn: Callable[[str], object] | None,
                 log: Callable[[str, str], object], installed: str = "") -> None:
        self.state_path, self.installed = state_path, installed
        self.setting, self.keys = setting, keys
        self.version, self.channel, self.asset, self.size = version, channel, asset, size
        self._warn, self._log = warn, log
        self.state = load_state(state_path)
        self.verified: Verified | None = None
        self.passed = False       # the manifest, then the zip too
        self.complete = False     # all there was to compare passed: may be remembered
        self.expired = False      # went on past an expired manifest: compared, never "ok" nor remembered
        try:
            self.mode = effective_mode(setting, keys, self.state, time.time(), channel)
        except Exception as e:       # the keys can't even be looked at: manifest() then says "broken"
            log("signed update: the keys can't be read: %r" % e, "WARNING")
            self.mode: Mode = "require" if setting == "require" else "warn"
        if setting == "require" and self.mode == "warn":
            log('signed update: "require" without a usable key in this copy, acting as "warn"', "WARNING")

    def refuse(self, error: TrustError) -> None:
        """Raise it, or only say it: in "warn", and in "require" for a release without a signature on
        a channel that has never had a signed one (signing not set up yet, not an attack). "expired"
        is only logged, unless "require" refuses it."""
        refused = is_refused(error.reason, self.mode, self.state, self.channel)
        cause = " (%r)" % error.__cause__ if error.__cause__ else ""
        self._log("signed update %s: %s, %s%s" % (self.version, error.reason,
                                                  "refused" if refused else "continuing", cause), "WARNING")
        if refused:
            raise error
        if self._warn is not None and error.reason != "expired":
            self._warn(str(error))

    def server_date(self, server: float | None) -> None:
        """Look for a usable key again at the server's date, so that a wrong PC clock doesn't turn
        "require" into "warn". It only ever turns "warn" into "require": the Date isn't signed."""
        if server is None or self.setting != "require" or self.mode == "require":
            return
        now = judged_time(time.time(), server)[0]
        if effective_mode(self.setting, self.keys, self.state, now, self.channel) == "require":
            self.mode = "require"
            self._log('signed update: a key is usable at the server\'s date, "require" applies', "WARNING")

    def manifest(self, manifests: list[object], signatures: list[object], fetch: Fetch) -> None:
        """Get and check the manifest; manifests and signatures are the links of the release's
        assets of those names. Cancelled, raised by fetch, goes through."""
        try:
            self.verified = self._manifest(manifests, signatures, fetch)
            self.passed = True
        except TrustError as e:
            self.refuse(e)
            if e.outdated is not None:      # not refused: a zip other than the signed one is still said
                self.verified, self.passed, self.expired = e.outdated, True, True
        except Cancelled:
            raise
        except Exception as e:
            broken = TrustError("broken")
            broken.__cause__ = e
            self.refuse(broken)

    def _manifest(self, manifests: list[object], signatures: list[object], fetch: Fetch) -> Verified:
        check_links(manifests, signatures)
        try:
            manifest, date = fetch(manifests[0], manifest_name(self.version))
            self.server_date(date)
            signature, later = fetch(signatures[0], signature_name(self.version))
            self.server_date(later)
        except Cancelled:
            raise
        except Exception as e:
            raise TrustError("unreachable") from e
        verified = verify(manifest, signature, keys=self.keys, state=self.state, version=self.version,
                          channel=self.channel, asset=self.asset, local_time=time.time(),
                          server_time=date if date is not None else later, installed=self.installed)
        if self.size and verified.manifest.size != self.size:
            raise TrustError("mismatch")
        return verified

    def check_zip(self, size: int, sha256: str) -> None:
        """The downloaded zip against the signed size and SHA-256; nothing to compare without a
        manifest that passed (already refused or warned about)."""
        if self.verified is None or not self.passed:
            return
        try:
            check_download(self.verified.manifest, size, sha256)
        except TrustError as e:
            self.passed = False
            self.refuse(e)
        else:
            if self.verified.manifest.files is None:        # no tree to compare: that was all
                self._accepted()

    def _accepted(self) -> None:
        """The only sign in the log that a release was checked and accepted: said once everything
        there is to compare has passed."""
        self.complete = True
        if self.verified is not None and not self.expired:
            self._log("signed update %s: signature ok, key %s" % (self.version, ", ".join(self.verified.key_ids)),
                      "INFO")

    def check_tree(self, folder: str) -> None:
        """The unpacked zip against the signed files. Nothing to compare when the manifest lists
        none, or when it or the zip didn't pass (already refused or warned about). A refusal leaves
        passed as it is, so unpacking the same zip again is checked again."""
        if self.verified is None or not self.passed or self.verified.manifest.files is None:
            return
        self.complete = False
        try:
            check_files(self.verified.manifest.files, folder, HELD_WAITS if self.mode == "mandatory" else ())
        except TrustError as e:
            self.refuse(e)
        except Exception as e:
            broken = TrustError("broken")
            broken.__cause__ = e
            self.refuse(broken)
        else:
            self._accepted()

    def remember(self) -> None:
        """Keep what was accepted, once all there is to compare has passed: a release refused for its
        files must not raise what is remembered. A state that can't be written never stops an update."""
        if self.verified is None or not self.complete or self.expired:
            return
        try:
            save_state(self.state_path, accepted(self.state, self.verified, time.time()))
        except Exception as e:
            self._log("signed update: what was accepted can't be remembered: %s" % e, "WARNING")
