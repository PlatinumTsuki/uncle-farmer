"""Updates from the GitHub releases of Uncle Farmer, on one of two channels.

  master  stable releases: a tag "v<version>" (v0.2.0) with one asset, UncleFarmer-<version>.zip,
          published by hand (release.py). GitHub's "latest release", which never is a pre-release.
  dev     development builds of the dev branch, published by CI (ci.yml, ci_build.py publish-dev):
          a PRE-release tagged "v<version>-dev.<build>" with UncleFarmer-<version>-dev.<build>.zip.
          <version> is the last stable release's, <build> the CI run number, so 0.9.0-dev.57 is a
          build made after 0.9.0, newer than 0.9.0 and older than 0.10.0 (version_tuple orders them).

The player picks the channel in Settings (update_channel, master when never set). Each channel
reads only its own releases: master never takes a pre-release or a "-dev." version, dev only
pre-releases whose tag, version and asset name all have the dev shape. A built copy says which
build it is in build.json beside the exe (write_build); a copy without one is __version__.

Updating goes in three steps:

  1. latest() asks GitHub for the newest release of the channel; the window says what's new and asks.
  2. download() + unpack() put the new folder in update/new, next to the exe.
  3. start_apply() hands the update to bootstrap.exe (the installed, never-replaced native
     bootstrapper, native/bootstrap.c). It runs the NEW UncleFarmer.exe from update/new as a paused
     copier. Only after the window closes and __main__ releases its locks is copying authorized.
     The copier verifies that the old process exited, prepares a complete release on the same
     volume, swaps entries with rollback and reports the result. bootstrap.exe waits for the
     copier to end, recovers an interrupted update if one is pending, starts the updated
     UncleFarmer.exe and exits.

Two executables: UncleFarmer.exe is the application (Nuitka) and the one players start;
bootstrap.exe is the updater/bootstrapper. A copy without a current bootstrap.exe (one older than
it) runs the copier directly, and the copier restarts the app through the bootstrap it installed.

update/ is the staging folder: only the download, the unpacked copy, the result and busy.json
(who is using it) live there, and clean() empties and removes it once nothing uses it. Every step
is written to logs/updater/updater.log with the app's other logs, so a cleanup never takes the log away.

The Nuitka release is flat: exe, DLLs, package folders, agent/, data/, lang/, docs/ and files beside
the exe. Shipped folders are replaced, preserving KEEP_IN entries; build inventories identify
obsolete runtime entries. Character profiles, plans, scripts, settings, logs, messages,
results and anything learned (data/game_texts.json, agent/run) are never in a release, so they stay.

The releases are public, so no login is needed. UNCLEFARMER_GITHUB_TOKEN (a read-only token)
still works for a private fork's releases; without one, a private repository has no update to offer.
"""

from __future__ import annotations

import contextlib
import ctypes
import datetime
import errno
import glob
import hashlib
import http.client
import math
import os
import re
import secrets
import shutil
import ssl
import stat
import subprocess
import sys
import threading
import tempfile
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable, Collection, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import IO, Any, NotRequired, TypedDict, cast

import certifi

from . import __version__, applog, jsonio as json, paths, update_keys, update_recovery as recovery, update_trust
from .i18n import _

# Where releases are published ("owner/name" on GitHub). Empty: there is no place to look, so the
# app never asks the network for one. Only ever a repository the project controls: a name nobody
# controls any more could be taken by someone else, whose "release" every copy would then offer
# and install.
REPO = "afnannasir/uncle-farmer"
LATEST = "https://api.github.com/repos/%s/releases/latest"      # % REPO, when asked
RELEASES = "https://api.github.com/repos/%s/releases?per_page=%d"   # % (REPO, DEV_PAGE)
CHANGELOG_URL = "https://raw.githubusercontent.com/afnannasir/uncle-farmer/master/CHANGELOG.md"
CHANGELOG_TTL = 300.0
CHANGELOG_LIMIT = 2 * 1024 * 1024
CHANGELOG_DEADLINE = 3.0        # times the timeout: all of the changelog, not one read of it
API_LIMIT = 16 * 1024 * 1024    # what one answer of the GitHub API may hold (30 releases are about 1 MB)
DOWNLOAD_MOST = 1024 ** 3       # what an update zip may be (about 40 MB), whatever the answer says
_changelog_lock = threading.Lock()
_changelog_cache: tuple[float, str] | None = None
RELEASE_TTL = 300.0
RATE_RETRY = 60            # seconds to wait when GitHub says "later" without saying when
RATE_MAX = 3600            # the most one answer may hold the checks back (GitHub's quota comes back within an hour)
RATE_STATE = "update-rate-limit.json"  # anonymous quota backoff survives a restart of this copy
_release_lock = threading.Lock()
_release_cache: dict[tuple[str, str, str, str], tuple[float, Release | None]] = {}
_rate_limits: dict[tuple[str, str], float] = {}  # shared by Master and Dev
DEV_PAGE = 30               # the newest releases looked through for dev builds (CI keeps 10)
# the dev channel's shapes; ci_build.py checks its own copy of DEV_VERSION against this one
DEV_VERSION = re.compile(r"^\d+\.\d+\.\d+-dev\.\d+$")
CHANNELS = ("master", "dev")
DEFAULT_CHANNEL = "master"
EXE = recovery.PAYLOAD             # UncleFarmer.exe: the application, which an update replaces
BOOTSTRAP = recovery.BOOTSTRAP     # bootstrap.exe: runs the update and starts the app again
# In bootstrap.exe (native/bootstrap.c): its protocol version. A bootstrap without this marker is
# taken for a missing one.
BOOTSTRAP_MARKER = b"UNCLEFARMER-BOOTSTRAP-2"
# Also in it: its revision, of the same protocol. A committed update puts the release's bootstrap.exe
# in place of a missing one or of an older revision (_install_bootstrap), never of the same or a newer.
BOOTSTRAP_REVISION = 3
BOOTSTRAP_REVISION_MARKER = b"UNCLEFARMER-BOOTSTRAP-REV-"
# in .recovery: the staged copy of an exchange, and the replaced bootstrap.exe
BOOTSTRAP_LEFTOVER = re.compile(r"bootstrap-(?:old-)?[0-9a-f]{16}\.tmp")
BOOTSTRAP_SECONDS = 60.0
BOOTSTRAP_MOST = 4 * 1024 * 1024   # a larger file is the application, never the bootstrap
# For a while (dev builds of 2026-11-14 on) the native front door was UncleFarmer.exe and the app
# UncleFarmerApp.exe. Such a front door carries this marker; the old app name is removed on update.
LEGACY_LAUNCHER_MARKER = b"UNCLEFARMER-NATIVE-LAUNCHER-1"
LEGACY_APP = "UncleFarmerApp.exe"
RESTART_WITHHELD = 3               # the copier's exit code when bootstrap.exe must not start the app
# What Windows answers when its security stops a program or a file: an antivirus (225,
# ERROR_VIRUS_INFECTED) or an application control policy such as Smart App Control (4551,
# ERROR_SYSTEM_INTEGRITY_POLICY_VIOLATION). Said as such to the player (blocked_by_security).
BLOCKED_BY_SECURITY = (225, 4551)
_BLOCKED_SAID = re.compile(r"\[WinError (?:225|4551)\]|\(code (?:225|4551)\)")     # as Python and bootstrap.exe write it
NO_RESTART = "; could not restart the app: "     # what a result's error holds of a restart that failed
# How long the paused copier may take to say it is ready. A freshly unpacked build needs 3-6 s to
# start (Nuitka unpacking, an antivirus scan of an exe it has never seen); 5 s failed real updates.
READY_SECONDS = 30
BUILD_FILE = "build.json"   # beside the exe in a CI build: which build this copy is
UPDATE = os.path.join(paths.APP, "update")
NEW = os.path.join(UPDATE, "new")
RESULT = os.path.join(UPDATE, "result.json")
BUSY = "busy.json"          # in UPDATE while a download, an unpack or the copier uses it
# What busy.json says while only files of the staging folder are being written (the app's own claim,
# a download, an unpacking); once "update copier" is there, the installation itself is being replaced.
PREPARING = ("update", "download", "unpack")
STALE_SECONDS = 6 * 3600    # a busy.json older than this is a leftover, whoever wrote it
LOG = os.path.join(paths.LOGS, applog.UPDATER_LOG)
# Incoming runtime folders are replaced whole. These also identify legacy runtime folders
# that can be removed when absent from a release; new builds record their full shipped inventory.
REPLACE = ("_internal", "unclefarmer", "numpy", "orjson", "pydantic_core", "wx", "certifi")
KEEP_IN = {"agent": ("run",), "data": ("game_texts.json",)}
# never copied, even if a release carried them: the player's own things, plus bootstrap.exe, which
# an ordinary update never replaces in place (_install_bootstrap)
NEVER = {"profiles", "plans", "scripts", "logs", "messages", "results", "survey", "market", "update", "settings.json",
         "schedules.json", ".recovery", BOOTSTRAP}

_lock = threading.Lock()    # the staging folder, inside this process: a claim or a cleanup at a time
_claims: int = 0            # nested claims of this process (busy.json is written for the first)
APPLY_SECONDS = 180.0       # one budget for preparation, retries and installing the whole release
SPACE_MARGIN = 16 * 1024 * 1024
# What an update archive may unpack to (_check_archive_size): far above any release (about 85
# files, 100 MB), far below what would fill a disk
UNPACK_MOST_FILES = 20_000
UNPACK_MOST_FILE = 1024 ** 3            # one entry
UNPACK_MOST_BYTES = 4 * 1024 ** 3       # all of them
# The runtime's flat Nuitka layout. build_exe uses the same list to verify its output.
REQUIRED = (EXE, BOOTSTRAP, "python3*.dll", "wxmsw*_core_*.dll", "wxbase*.dll", "agent/unclefarmer-agent.jar",
            "nvdaControllerClient64.dll", "unclefarmer/native/_routing-*.dll", "data/knowledge.json",
            "data/atlas.json", "data/skills.json", "lang/unclefarmer.pot", "lang/ur/LC_MESSAGES/unclefarmer.mo",
            "docs/USER_GUIDE.md", "README.html", "LICENSE", "numpy", "pydantic_core", "wx",
            "certifi/cacert.pem")
RUNTIME_DIRS = ("numpy", "pydantic_core", "wx")
# Folders a build still ships though nothing in it uses them: every release up to 1.2.4-dev.637 checks
# that an update has an "orjson" folder (its REQUIRED, a folder in RUNTIME_DIRS) and refuses one that
# hasn't. JSON has gone through the standard library since (jsonio.py); the folder holds only a note.
LEGACY_DIRS = {"orjson": "orjson is no longer used. This folder stays so that older versions of Uncle Farmer "
                         "accept this update.\n"}
# A stable release is exactly three numbers (release.py publishes only these); a dev build adds
# "-dev.<build>", which version_tuple reads as the fourth number, so a fourth number is never a release's.
STABLE_VERSION = re.compile(r"\d+\.\d+\.\d+")
VERSION = re.compile(r"\d+\.\d+\.\d+(?:-dev\.\d+)?")


class UpdateError(Exception):
    pass


class RateLimited(UpdateError):
    def __init__(self, until: float) -> None:
        self.until = until
        seconds = max(1, math.ceil(until - time.time()))
        minutes = math.ceil(seconds / 60)       # said in words: a screen reader reads "1m 05s" badly
        if seconds < 60:
            delay = _("less than a minute")
        else:
            delay = _("{n} minute", n=minutes) if minutes == 1 else _("{n} minutes", n=minutes)
        super().__init__(_("GitHub's update request limit was reached. Try again in {delay}.", delay=delay))


class RollbackError(UpdateError):
    """The old files remain in the backup because the filesystem also refused recovery."""


def blocked_by_security(error: object) -> bool:
    """Did Windows security stop the update (BLOCKED_BY_SECURITY)? error: an exception, its causes looked at
    too, or what the copier or bootstrap.exe wrote of one."""
    if isinstance(error, str):
        return _BLOCKED_SAID.search(error) is not None
    seen: set[int] = set()
    while isinstance(error, BaseException) and id(error) not in seen:
        seen.add(id(error))
        if getattr(error, "winerror", None) in BLOCKED_BY_SECURITY or _BLOCKED_SAID.search(str(error)):
            return True
        if isinstance(error, OSError) and _name_block(error) is not error:
            return True
        error = error.__cause__ or error.__context__
    return False


def _windows_answer(path: str) -> int:
    """The error Windows answers to opening this file for reading: 0 when it opens, or can't be asked."""
    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateFileW
        create.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                           ctypes.c_uint32, ctypes.c_void_p]
        create.restype = ctypes.c_void_p
        # GENERIC_READ, shared with every other use, OPEN_EXISTING
        handle = create(path, 0x80000000, 7, None, 3, 0x80, None)
        if handle == ctypes.c_void_p(-1).value:
            return ctypes.get_last_error()
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel.CloseHandle(handle)
    except (AttributeError, OSError):
        pass
    return 0


def _name_block(error: OSError, path: str | None = None, folder: str | None = None) -> OSError:
    """error as Windows would name it, when it only says "Invalid argument" about a file of the staging
    folder: Python's open() and write() can't say a security block (the C runtime has no number for it),
    so Windows is asked again about the file (path, or the error's own), while it is still there.
    error itself when that is no block."""
    name = path or error.filename
    if (error.errno != errno.EINVAL or getattr(error, "winerror", None) is not None
            or not isinstance(name, str) or not _inside(name, folder or UPDATE)):
        return error
    code = _windows_answer(name)
    if code not in BLOCKED_BY_SECURITY:
        return error
    named = OSError(None, "Windows security blocked the file", name, code)
    named.__cause__ = error
    return named


class Release(TypedDict):
    """The newest release, as latest() reads it from GitHub."""
    version: str
    tag: str | None
    notes: str
    asset: str          # the zip's file name
    size: int
    url: str
    sha256: str         # "" when GitHub gives no digest
    # the links of the assets that sign this zip (update_trust.py), only read by a signed download
    manifests: NotRequired[list[object]]
    signatures: NotRequired[list[object]]


class UpdateResult(TypedDict):
    """What the update copier reports to the restarted app (update/result.json)."""
    version: str
    ok: bool
    error: str


def frozen() -> bool:
    """True in the built exe (paths.frozen); from source, updating is git's job."""
    return paths.frozen()


def version_tuple(v: str | None) -> tuple[int, ...]:
    """The numbers to compare: 1.0.1 is (1, 0, 1), a dev build 1.0.1-dev.129 is (1, 0, 1, 129).
    A dev build is made from dev AFTER its release (dev keeps the last release's version), so it
    sorts after 1.0.1 and before 1.0.2, not before 1.0.1 as a semver pre-release would."""
    return tuple(int(n) for n in re.findall(r"\d+", v or "")[:4]) or (0,)


def is_newer(v: str, than: str = __version__) -> bool:
    return version_tuple(v) > version_tuple(than)


def channel(value: object) -> str:
    """The channel a setting names; anything else (never set, a typo) is the default, master."""
    return value if isinstance(value, str) and value in CHANNELS else DEFAULT_CHANNEL


def is_dev(version: str) -> bool:
    """A development build's version (0.9.0-dev.57), as no stable release ever has."""
    return bool(DEV_VERSION.match(version or ""))


def is_stable(version: str) -> bool:
    """A stable release's version (1.2.3): the only shape release.py publishes and master offers."""
    return STABLE_VERSION.fullmatch(version or "") is not None


def log(text: str, level: str = "INFO") -> None:
    """One line to logs/updater/updater.log (applog.update), never an error of its own."""
    applog.update(text, level)


# ---------------------------------------------------------------------------------- this copy
def write_build(folder: str, version: str, build_channel: str, commit: str = "") -> str:
    """build.json in a built folder (ci_build.py, release.py): this copy's version and channel.
    Every build writes one, so an update always replaces the one before."""
    path = os.path.join(folder, BUILD_FILE)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"version": version, "channel": channel(build_channel), "commit": commit,
                   "files": sorted(n.replace(os.sep, "/") for n in _inventory(folder)
                                   if n.split(os.sep)[0].casefold() not in NEVER or n.casefold() == BOOTSTRAP)}, f)
    return path


def installed_version() -> str:
    """This copy's version: a dev build's from build.json (0.9.0-dev.57), else __version__.
    A build.json that doesn't belong to this __version__ is a leftover (a copy unpacked over
    another by hand) and counts for nothing, so it can't hide a stable release."""
    try:
        with open(os.path.join(paths.APP, BUILD_FILE), encoding="utf-8") as f:
            data = json.load(f)
        found = _obj(data)
        v = str(found.get("version") or "") if found is not None else ""
    except (OSError, ValueError):
        return __version__
    if v != __version__ and not (is_dev(v) and version_tuple(v)[:3] == version_tuple(__version__)[:3]):
        return __version__
    return v


# ---------------------------------------------------------------------------------------- GitHub
def _token() -> str:
    return os.environ.get("UNCLEFARMER_GITHUB_TOKEN", "").strip()


class _NoAuthElsewhere(urllib.request.HTTPRedirectHandler):
    """An asset download redirects to GitHub's file storage, which refuses a second login: the
    token goes to api.github.com only."""

    def redirect_request(self, req: urllib.request.Request, fp: IO[bytes], code: int, msg: str,
                         headers: http.client.HTTPMessage, newurl: str) -> urllib.request.Request | None:
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and (urllib.parse.urlparse(newurl).hostname != "api.github.com"
                                or urllib.parse.urlparse(newurl).scheme != "https"):
            new.remove_header("Authorization")
        return new


def _tls_context() -> ssl.SSLContext:
    """Verify GitHub HTTPS using certifi's bundled CAs plus any valid OS store roots."""
    context = ssl.create_default_context(cafile=certifi.where())
    try:
        context.load_default_certs(ssl.Purpose.SERVER_AUTH)
    except (OSError, ssl.SSLError):
        pass
    return context


def _open(url: str, accept: str, timeout: float) -> http.client.HTTPResponse:
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "UncleFarmer/" + __version__})
    if _token() and urllib.parse.urlparse(url).hostname == "api.github.com" and urllib.parse.urlparse(url).scheme == "https":
        req.add_header("Authorization", "Bearer " + _token())
    return urllib.request.build_opener(
        _NoAuthElsewhere,
        urllib.request.HTTPSHandler(context=_tls_context()),
    ).open(req, timeout=timeout)


def _rate_limit(e: urllib.error.HTTPError) -> RateLimited | None:
    """Recognize GitHub quota errors without treating an ordinary forbidden response as one."""
    if e.code not in (403, 429):
        return None
    headers = e.headers or {}
    retry = headers.get("Retry-After")
    remaining = headers.get("X-RateLimit-Remaining")
    reset = headers.get("X-RateLimit-Reset")
    if e.code == 403 and retry is None and remaining != "0":
        try:
            body = _obj(json.loads(e.read(4096)))
        except (OSError, ValueError, http.client.HTTPException):
            body = None
        if "rate limit" not in str((body or {}).get("message", "")).lower():
            return None
    now = time.time()
    skew = _clock_skew(headers.get("Date"), now)    # how far ahead of this PC's clock GitHub's is
    until = now
    if retry:
        try:
            until = now + _bounded(int(retry)) if retry.isdecimal() else _http_time(retry) - skew
        except (ValueError, OverflowError, OSError):
            pass
    if remaining == "0" and reset:
        try:
            until = max(until, _bounded(int(reset)) - skew)
        except ValueError:
            pass
    if not now < until:
        until = now + RATE_RETRY
    return RateLimited(min(until, now + RATE_MAX))


def _bounded(number: int) -> int:
    """A header number held to about 30 000 years either way, so adding it to a time can't overflow a float."""
    return max(-10 ** 12, min(number, 10 ** 12))


def _http_time(text: str) -> float:
    """An HTTP date as a UNIX time; a date without a zone ("-0000") is UTC."""
    moment = parsedate_to_datetime(text)
    return (moment.replace(tzinfo=datetime.timezone.utc) if moment.tzinfo is None else moment).timestamp()


def _clock_skew(date: str | None, now: float) -> float:
    """GitHub's clock minus this PC's, from the Date of its answer (the quota times are on GitHub's clock);
    0 without a readable Date."""
    try:
        return _http_time(date) - now if date else 0.0
    except (ValueError, OverflowError, OSError):
        return 0.0


def _ask(url: str, timeout: float) -> Any:
    """GitHub's JSON answer; None for a 404 (nothing to see), UpdateError when it can't be had."""
    try:
        with _open(url, "application/vnd.github+json", timeout) as r:
            raw = r.read(API_LIMIT + 1)
        if len(raw) > API_LIMIT:
            raise UpdateError("GitHub's answer is too large")
        return json.loads(raw)
    except urllib.error.HTTPError as e:
        with e:
            limited = _rate_limit(e)
        if limited is not None:
            raise limited from e
        if e.code == 404:
            return None
        raise UpdateError("GitHub answered %s" % e.code) from e
    # HTTPException: a connection cut mid-answer (IncompleteRead while the JSON is read)
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as e:
        raise UpdateError(str(getattr(e, "reason", e)) or type(e).__name__) from e


def read_changelog(timeout: float = 10) -> str:
    """Read the public changelog on a worker. Share a recent successful fetch between dialogs."""
    global _changelog_cache
    with _changelog_lock:
        if _changelog_cache is not None and time.monotonic() < _changelog_cache[0]:
            return _changelog_cache[1]
        # the timeout bounds each wait on the socket; a server that trickles a byte at a time would
        # keep "Update now" greyed out for ever, so the whole read has a deadline too
        deadline = time.monotonic() + CHANGELOG_DEADLINE * timeout
        try:
            with _open(CHANGELOG_URL, "text/plain, text/markdown", timeout) as response:
                if response.headers.get_content_type() not in ("text/plain", "text/markdown"):
                    raise UpdateError("unexpected changelog content type")
                pieces: list[bytes] = []
                size = 0
                # read(n) waits until n bytes have come (each wait within the timeout, so a trickle
                # never trips it); read1(n) returns what the next wait brings, so the deadline is seen
                take: Callable[[int], bytes] = getattr(response, "read1", response.read)
                while size <= CHANGELOG_LIMIT:
                    piece = take(min(64 * 1024, CHANGELOG_LIMIT + 1 - size))
                    if not piece:
                        break
                    pieces.append(piece)
                    size += len(piece)
                    if time.monotonic() > deadline:
                        raise UpdateError("the changelog took too long to arrive")
                raw = b"".join(pieces)
                length = response.headers.get("Content-Length")
            if len(raw) > CHANGELOG_LIMIT:
                raise UpdateError("changelog is too large")
            if length is not None and len(raw) != int(length):
                raise UpdateError("incomplete changelog response")
            text = raw.decode("utf-8-sig").strip()
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise UpdateError(str(getattr(e, "reason", e)) or type(e).__name__) from e
        if "\0" in text or not re.match(r"^#{1,2}[ \t]+\S", text):
            raise UpdateError("unreadable changelog")
        _changelog_cache = time.monotonic() + CHANGELOG_TTL, text
        return text


def changelog_section(text: str, version: str) -> str | None:
    """Find the exact version's level-two heading and retain its nested headings and bullets."""
    heading = re.compile(rf"^##[ \t]+(?:\[[vV]?{re.escape(version)}\]|[vV]?{re.escape(version)})(?=\s|$)")
    for section in re.split(r"(?m)(?=^##[ \t]+)", text):
        if heading.match(section):
            return section.strip()
    return None


DIGEST = re.compile(r"sha256:([0-9a-fA-F]{64})")


def _digest(asset: dict[str, Any]) -> str:
    """The asset's SHA-256 from GitHub's "digest" ("sha256:<64 hex>"), lowercase; "" when GitHub
    gives none (older assets). A digest that is there but not that shape is an UpdateError: a
    checksum on offer is never skipped because it can't be read."""
    digest = asset.get("digest")
    if digest is None or digest == "":
        return ""
    found = DIGEST.fullmatch(digest) if isinstance(digest, str) else None
    if found is None:
        raise UpdateError("GitHub gave an unreadable checksum for %s" % asset.get("name"))
    return found.group(1).lower()


DOWNLOAD_HOSTS = ("github.com", "api.github.com")     # where an asset's own link may point


def _download_url(url: object) -> str:
    """The asset's link as GitHub's answer gives it, once it is known to be an https link to GitHub
    (which then redirects to its file storage). Any other scheme (file:, ftp:) or host is an
    UpdateError: an answer is never trusted to send this app to read a local file or another site."""
    parts = urllib.parse.urlparse(url) if isinstance(url, str) else None
    if parts is None or parts.scheme != "https" or (parts.hostname or "").lower() not in DOWNLOAD_HOSTS:
        raise UpdateError("GitHub gave an unexpected download address")
    return cast(str, url)


def _links(rel: dict[str, Any], name: str) -> list[object]:
    """The links of the release's uploaded assets of this name, as GitHub gives them: they are
    checked (_download_url) only when a signed download asks for them."""
    return [a.get("url") if _token() else a.get("browser_download_url") for a in _assets(rel)
            if a.get("name") == name and a.get("state") == "uploaded"]


def _release(rel: dict[str, Any], version: str, asset: dict[str, Any]) -> Release:
    found: Release = {"version": version, "tag": rel.get("tag_name"),
            "notes": (rel.get("body") or "").strip(), "asset": asset["name"], "size": asset.get("size", 0),
            # with a token the API's own asset link (a private repository has no public one)
            "url": _download_url(asset.get("url") if _token() else asset.get("browser_download_url")),
            "sha256": _digest(asset)}
    manifests = _links(rel, update_trust.manifest_name(version))
    signatures = _links(rel, update_trust.signature_name(version))
    if manifests:
        found["manifests"] = manifests
    if signatures:
        found["signatures"] = signatures
    return found


def _obj(value: object) -> dict[str, Any] | None:
    """A JSON object from GitHub (or a file) as a dict, or None when it is something else."""
    return cast(dict[str, Any], value) if isinstance(value, dict) else None


def _assets(rel: dict[str, Any]) -> list[dict[str, Any]]:
    found = rel.get("assets")
    items = cast(list[object], found) if isinstance(found, list) else []
    return [a for a in (_obj(x) for x in items) if a is not None]


def _stable(answer: object) -> Release | None:
    """GitHub's latest release as a master release, or None when it isn't one."""
    rel = _obj(answer)
    if rel is None or rel.get("draft") or rel.get("prerelease"):
        return None
    tag = str(rel.get("tag_name") or "")
    version = tag[1:] if tag[:1] in ("v", "V") else ""
    if not is_stable(version):
        return None
    asset = next((a for a in _assets(rel) if a.get("name") == "UncleFarmer-%s.zip" % version
                  and a.get("state") == "uploaded"), None)
    return None if asset is None else _release(rel, version, asset)


def _dev(answer: object) -> Release | None:
    """One release from the list as a dev build, or None: a pre-release, not a draft, tagged
    v<dev version>, carrying exactly UncleFarmer-<dev version>.zip."""
    rel = _obj(answer)
    if rel is None or rel.get("draft") or not rel.get("prerelease"):
        return None
    tag = str(rel.get("tag_name") or "")
    version = tag[1:] if tag[:1] in ("v", "V") else ""
    if not is_dev(version):
        return None
    want = "UncleFarmer-%s.zip" % version
    # an asset still being uploaded (CI publishing right now) is not one yet
    asset = next((a for a in _assets(rel) if a.get("name") == want
                  and a.get("state") == "uploaded"), None)
    return None if asset is None else _release(rel, version, asset)


def latest(timeout: float=10, update_channel: str = DEFAULT_CHANNEL) -> Release | None:
    """Share recent metadata across startup and manual checks, and honor GitHub's quota cooldown."""
    if not REPO:
        return None
    ch, token = channel(update_channel), _token()
    state = os.path.join(paths.LOGS, RATE_STATE)
    quota = state, token
    key = state, REPO, ch, token
    with _release_lock:
        cached = _release_cache.get(key)
        if cached is not None and time.monotonic() < cached[0]:
            return None if cached[1] is None else cached[1].copy()
        until = _rate_limits.get(quota, 0)
        if not token:
            until = max(until, _saved_rate_limit(state))
        if until > time.time():
            raise RateLimited(until)
        try:
            rel = _latest(timeout, ch)
        except RateLimited as e:
            _rate_limits[quota] = e.until
            if not token:
                try:
                    json.save(state, {"until": e.until})
                except OSError:
                    pass   # a read-only installation still backs off in this process
            log("GitHub release metadata rate limited (auth=%s), retry after %s" % (
                "token" if token else "anonymous", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e.until))),
                "WARNING")
            raise
        _release_cache[key] = time.monotonic() + RELEASE_TTL, rel
        return None if rel is None else rel.copy()


def _saved_rate_limit(path: str) -> float:
    try:
        value = (_obj(json.read(path, default=None)) or {}).get("until")
        now = time.time()
        if isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value) and now < value <= now + RATE_MAX:
            return float(value)
    except (OSError, ValueError):
        pass
    return 0


def _latest(timeout: float, ch: str) -> Release | None:
    if ch == "dev":
        answer = _ask(RELEASES % (REPO, DEV_PAGE), timeout)
        if answer is None:
            return None
        if not isinstance(answer, list):
            raise UpdateError("GitHub's list of releases isn't a list")
        builds = [b for b in (_dev(r) for r in cast(list[object], answer)) if b is not None]
        return max(builds, key=lambda b: version_tuple(b["version"]), default=None)
    return _stable(_ask(LATEST % REPO, timeout))


def check(timeout: float=10, update_channel: str = DEFAULT_CHANNEL) -> Release | None:
    """The channel's newest release if it is newer than this copy, else None (errors too: None)."""
    ch = channel(update_channel)
    try:
        rel = latest(timeout, ch)
    except UpdateError as e:
        log("update check (%s) failed: %s" % (ch, e), "WARNING")
        return None
    mine = installed_version()
    if rel is None:
        log("update check (%s): no release to see; this copy is %s" % (ch, mine))
        return None
    newer = is_newer(rel["version"], mine)
    log("update check (%s): newest %s, this copy %s: %s" % (ch, rel["version"], mine,
                                                             "newer, offered" if newer else "nothing newer"))
    return rel if newer else None


# ---------------------------------------------------------------------------------- staging
def _junction(path: str) -> bool:
    try:
        return os.path.isjunction(path)
    except (AttributeError, OSError):
        return False


def _link(path: str) -> bool:
    return os.path.islink(path) or _junction(path)


def _same(a: str, b: str) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _inside(path: str, folder: str) -> bool:
    """path is folder itself or below it, after every link is resolved."""
    p, f = os.path.normcase(os.path.realpath(path)), os.path.normcase(os.path.realpath(folder))
    try:
        return os.path.commonpath([p, f]) == f
    except ValueError:                   # another drive
        return False


def _checked_staging(staging: str, app: str) -> str | None:
    """staging when it is exactly <app>/update, a real folder (no link or junction that could lead
    elsewhere); else None, and nothing in it may be deleted. Nothing but that one folder ever
    qualifies, so the app folder, settings, profiles and logs can never be taken for it."""
    if os.path.normcase(os.path.basename(os.path.normpath(staging))) != "update":
        return None
    if _link(staging) or not _same(os.path.dirname(os.path.abspath(staging)), app):
        return None
    if not _inside(staging, app) or _same(staging, app):
        return None
    return staging


def _staging(staging: str | None = None, app: str | None = None) -> str:
    staging, app = staging or UPDATE, app or paths.APP
    if _checked_staging(staging, app) is None:
        raise UpdateError("%s is not the app's own update folder" % staging)
    return staging


def _safe_entry(path: str, root: str) -> None:
    """Reject links in any existing component before reading/writing an update-owned entry."""
    if not _inside(path, root):
        raise UpdateError("unsafe update path: %s" % path)
    current = os.path.abspath(path)
    while True:
        if _link(current):
            raise UpdateError("linked update path: %s" % current)
        if _same(current, root):
            return
        parent = os.path.dirname(current)
        if parent == current:
            raise UpdateError("unsafe update path: %s" % path)
        current = parent


def _alive(pid: int) -> bool:
    """A process with this id is running (this one always is)."""
    if pid == os.getpid():
        return True
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True
    kernel = _kernel32()
    h = kernel.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        code = kernel.GetLastError()
        if code != 87:  # ERROR_INVALID_PARAMETER: this PID does not exist
            log("cannot inspect process %d: Windows error %d; treating it as active" % (pid, code), "WARNING")
        return code != 87
    try:
        code = ctypes.c_ulong()
        return not kernel.GetExitCodeProcess(h, ctypes.byref(code)) or code.value == 259
    finally:
        kernel.CloseHandle(h)


FILETIME_EPOCH = 11644473600       # seconds from 1601-01-01 (a Windows FILETIME) to 1970-01-01
PORT_SLACK = 2.0                   # a file time's coarseness, and a clock that moved a little


def _started(pid: int) -> float | None:
    """When the process pid started (Unix time), or None when it can't be read."""
    if os.name != "nt":
        return None
    kernel = _kernel32()
    handle = kernel.OpenProcess(0x1000, False, pid)     # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        return recovery.process_stamp(handle) / 1e7 - FILETIME_EPOCH
    except (OSError, AttributeError, ValueError):
        return None
    finally:
        kernel.CloseHandle(handle)


def agent_games(app: str | None = None) -> list[int]:
    """The processes that have this copy's agent loaded: every agent/run/agent.<pid>.port whose
    process still runs and started before the agent wrote that file (a later process that Windows
    gave the same PID is not one). Whatever the game's exe is called, its agent writes this file
    as it starts, holds agent/unclefarmer-agent.jar open and appends its logs to agent/run for as
    long as it runs: an update must not touch agent/ meanwhile (the backup of agent/ would not
    match the plan, and the jar can't be moved)."""
    run = os.path.join(app or paths.APP, "agent", "run")
    found: set[int] = set()
    for path in glob.glob(os.path.join(glob.escape(run), "agent.*.port")):
        try:
            with open(path, encoding="utf-8") as f:
                pid = int(f.read().split()[1])
            written = os.path.getmtime(path)
        except (OSError, ValueError, IndexError):
            continue
        if pid == os.getpid():
            continue
        started = _started(pid)
        # None: gone, or a process we may not inspect (a game runs as the player, so it isn't one)
        if started is None or started > written + PORT_SLACK or not _alive(pid):
            continue
        found.add(pid)
    return sorted(found)


def _refuse_running_agent(app: str) -> None:
    games = agent_games(app)
    if games:
        raise UpdateError("Mist World is still running with Uncle Farmer's agent loaded (process %s). Close "
                          "every Mist World window, then update again" % ", ".join(str(g) for g in games))


def _stamp() -> int | None:
    """This process's creation time (update_recovery.current_stamp, as the journal's owner_stamp),
    which tells it from a later process Windows gives the same PID; None when it can't be read."""
    try:
        return recovery.current_stamp()
    except (OSError, AttributeError, ValueError):
        return None


def _holder_alive(pid: int, stamp: object) -> bool:
    """busy.json's writer still runs: that process, not a later one that was given its PID. A
    record from before stamps (or with an unreadable one) has only the PID to go by, as it always
    had, so a live older-format holder is never taken for a leftover."""
    if type(stamp) is not int or stamp <= 0:
        return _alive(pid)
    if pid <= 0:
        return False
    try:
        return recovery.owner_alive(pid, stamp)
    except (recovery.RecoveryError, OSError, AttributeError):
        return _alive(pid)          # can't be inspected (another user's process): as _alive says


def busy(staging: str | None = None) -> dict[str, Any] | None:
    """Who uses the staging folder: busy.json's {"pid", "what", "since"} while that process still
    runs; None when nobody does (no file, a broken one, a process that is gone, a later process
    with the same PID, or older than STALE_SECONDS)."""
    path = os.path.join(staging or UPDATE, BUSY)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        pid, since = int(data["pid"]), float(data["since"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if time.time() - since > STALE_SECONDS or not _holder_alive(pid, data.get("stamp")):
        return None
    return {"pid": pid, "what": str(data.get("what") or "update"), "since": since}


def _busy_record(what: str, **more: Any) -> dict[str, Any]:
    record: dict[str, Any] = {"pid": os.getpid(), "what": what, "since": time.time(), **more}
    stamp = _stamp()
    if stamp is not None:
        record["stamp"] = stamp
    return record


def _mark_busy(staging: str, what: str) -> None:
    _staging(staging, os.path.dirname(staging))
    _safe_entry(os.path.join(staging, BUSY), staging)
    os.makedirs(staging, exist_ok=True)
    _save_shared(os.path.join(staging, BUSY), _busy_record(what))


def _save_shared(path: str, data: dict[str, Any], seconds: float = 5.0) -> None:
    """json.save for a file another process polls (busy.json, apply.json). Windows refuses to
    replace a file while a reader has it open (Access is denied), so retry for a moment."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            json.save(path, data)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.02)


@contextmanager
def claimed(what: str) -> Generator[None]:
    """Hold the staging folder for a download or an unpack: busy.json says so, cleanup leaves it
    alone, and another copy of the app can't start its own update into it. Nested claims of this
    process are one claim. UpdateError when another running process holds it."""
    global _claims
    _staging()
    with _lock:
        if _claims == 0:
            holder = busy(UPDATE)
            if holder and holder["pid"] != os.getpid():
                raise UpdateError("another update is under way (%s, process %d)" % (holder["what"], holder["pid"]))
            _mark_busy(UPDATE, what)
        _claims += 1
    try:
        yield
    finally:
        with _lock:
            _claims -= 1
            if _claims == 0:
                try:
                    _staging()
                    holder = busy(UPDATE)
                    if holder is None or holder["pid"] == os.getpid():
                        os.remove(os.path.join(UPDATE, BUSY))
                except (OSError, UpdateError) as error:
                    if not isinstance(error, FileNotFoundError):
                        log("could not release staging claim: %s" % error, "WARNING")


def _remove(path: str, staging: str, left: list[str]) -> None:
    """Delete one entry of the staging folder. A link or junction goes itself, never what it points
    at; anything that resolves outside the folder is left alone; read-only files are made writable
    once; what can't go (in use, no permission) is added to left."""
    if _link(path):
        try:
            if os.path.isdir(path) and _junction(path):
                os.rmdir(path)
            else:
                os.unlink(path)
        except OSError as e:
            left.append("%s (%s)" % (path, e))
        return
    if not _inside(path, staging) or _same(path, staging):
        left.append("%s (outside the staging folder: left alone)" % path)
        return

    def retry(func: Callable[..., object], p: str, exc: BaseException) -> None:
        if isinstance(exc, PermissionError):
            try:
                os.chmod(p, stat.S_IWRITE)
                func(p)
                return
            except OSError as again:
                exc = again
        if not isinstance(exc, FileNotFoundError):
            left.append("%s (%s)" % (p, exc))

    if os.path.isdir(path):
        shutil.rmtree(path, onexc=retry)
    else:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except OSError as e:
            retry(os.remove, path, e)


def _move_old_log(staging: str, app: str) -> None:
    """Older versions wrote update/update.log: it joins logs/updater/updater.log before the folder goes."""
    old = os.path.join(staging, "update.log")
    if not os.path.isfile(old) or _link(old):
        return
    try:
        with open(old, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return
    if applog.update("---- the update log of an older version, from the staging folder ----\n" + text.rstrip("\n"),
                     logs=os.path.join(app, "logs")) is None:
        try:
            os.remove(old)
        except OSError:
            pass


def _purge(staging: str, app: str, keep: tuple[str, ...]) -> list[str]:
    """Empty the (checked) staging folder but for keep, and remove it when nothing is left.
    Returns what couldn't go."""
    left: list[str] = []
    _staging(staging, app)
    if not os.path.isdir(staging):
        return left
    _move_old_log(staging, app)
    for name in os.listdir(staging):
        _staging(staging, app)
        if name in keep:
            continue
        _remove(os.path.join(staging, name), staging, left)
    try:
        if not os.listdir(staging):
            os.rmdir(staging)
    except OSError:
        pass
    return left


def _recovery_blocks_cleanup(app: str) -> tuple[str, str] | None:
    """Why the staging folder must stay, as (log line, level), or None. An unfinished or unreadable
    recovery journal keeps it, and so does another process holding the recovery lock right now:
    the journal is read under update_recovery.locked, which every writer holds, so a journal
    another process is replacing this moment is never read half-way."""
    if not os.path.isdir(os.path.join(app, recovery.HERE)):
        return None          # no journal was ever written here: nothing to lock or read
    try:
        with recovery.locked(app):
            try:
                transaction = recovery.load(app)
            except recovery.RecoveryError as error:
                return "staging cleanup refused: %s" % error, "ERROR"
    except (recovery.RecoveryError, OSError) as error:
        return "staging cleanup deferred: %s" % error, "WARNING"
    if transaction and transaction["state"] not in recovery.TERMINAL:
        return "staging cleanup deferred: persistent update recovery is pending", "WARNING"
    return None


def clean(wait: float = 0.0) -> bool:
    """Empty the staging folder (update/) and remove it: old downloads, a half download, the
    unpacked copy, the old update.log (moved to logs/ first). Never while a running process holds
    it (busy): wait up to that many seconds for it to finish (the update copier is closing just
    as the updated app starts), else leave it for the next start. Only <app>/update itself is
    ever emptied. True when it is empty (but for a result still to be read); what couldn't go is
    in logs/updater/updater.log."""
    staging, app = UPDATE, paths.APP
    blocked = _recovery_blocks_cleanup(app)
    if blocked is not None:
        log(*blocked)
        return False
    if not os.path.exists(staging):
        return True
    if _checked_staging(staging, app) is None:
        log("staging cleanup refused: %s is not the app's own update folder" % staging, "WARNING")
        return False
    holder = busy(staging)
    if holder and wait > 0 and holder["pid"] != os.getpid():
        try:
            _wait_for_exit(holder["pid"], wait)
        except UpdateError:
            return False
    with _lock:
        if _checked_staging(staging, app) is None:
            log("staging cleanup refused: the folder changed while waiting", "WARNING")
            return False
        holder = busy(staging)
        if holder and holder["pid"] == os.getpid() and not _claims:
            # this process's own record while it holds no claim (claimed() keeps the count): left
            # by a release that couldn't remove it, so nothing uses the folder; the purge takes it
            log("staging cleanup: a leftover busy record of this process is ignored")
            holder = None
        if holder or _claims:
            who = holder or {"what": "update", "pid": os.getpid()}
            log("staging cleanup put off: the %s of process %d still uses it" % (who["what"], who["pid"]))
            return False
        left = _purge(staging, app, (os.path.basename(RESULT),))
    if left:
        log("staging cleanup left %d item(s), tried again at the next start: %s" % (len(left), "; ".join(left[:5])),
            "WARNING")
        return False
    log("staging folder cleaned")
    return True


# ---------------------------------------------------------------------------------------- download
# Beside the rescue copy: written when it is made by a version that accepts a link above the folder.
RUNTIME_STAMP = "runtime-stamp.json"


def ensure_recovery_runtime(app: str, source: str, *, renew: bool = True) -> None:
    """Publish once, before any journal or install mutation; never update this rescue copy in place.
    renew: a copy that no longer matches its manifest is built again from `source`; the copier, whose
    source is the staged and not yet trusted version, passes False and refuses instead."""
    with recovery.locked(app):
        _ensure_recovery_runtime_locked(app, source, renew)


def _ensure_recovery_runtime_locked(app: str, source: str, renew: bool = True) -> None:
    recovery.ntfs(app)
    root = os.path.join(app, recovery.HERE)
    recovery.safe(root, app)
    os.makedirs(root, exist_ok=True)
    _sweep_bootstrap_leftovers(app)
    runtime = os.path.join(root, "runtime")
    manifest = os.path.join(root, "runtime-manifest.json")
    recovery.safe(runtime, app)
    recovery.safe(manifest, app)
    stamp = os.path.join(root, RUNTIME_STAMP)
    recovery.safe(stamp, app)
    def arm() -> None:
        armed = os.path.join(root, "armed")
        recovery.safe(armed, app)
        recovery.atomic(armed, {"protocol": 1}, app, envelope=False)
    if os.path.isdir(runtime) and _legacy_runtime(runtime):
        _retire_runtime(app, root, runtime, manifest)
    damaged, retired = False, ""
    if os.path.isdir(runtime):
        if _runtime_intact(runtime, manifest, app):
            if not (renew and _refuses_this_folder(app, manifest, stamp)):
                arm()
                return
            try:
                _refuse_renewal_during_update(app)
            except UpdateError:          # it may be the one needed by that update: left in place
                arm()
                return
        else:
            # Altered, half deleted (an antivirus quarantine) or without its manifest: a rescue copy
            # that can't be trusted is built again from this known-working copy, never left to block
            # every update. The damaged one stays until the new one is complete (see below).
            if not renew:
                raise UpdateError("the independent recovery runtime failed verification")
            _refuse_renewal_during_update(app)
        recovery.fingerprint(runtime, app)       # reject nested reparse points before moving or removing it
        damaged = True
    for name in os.listdir(root):
        if name.startswith("runtime-preparing-"):
            abandoned = os.path.join(root, name)
            recovery.safe(abandoned, app)
            recovery.fingerprint(abandoned, app)
            recovery.remove_private_tree(abandoned, app)
    # bootstrap.exe runs the rescue copy's UncleFarmer.exe; the copy needs no bootstrap of its own
    files = _verify_release(source, bootstrap=False, skip=NEVER)      # the copy below takes nothing of NEVER
    _refuse_read_only(source)
    needed = sum(size for name, size in files.items() if name.split(os.sep)[0].casefold() not in NEVER) + SPACE_MARGIN
    if shutil.disk_usage(root).free < needed:
        raise UpdateError("not enough free space for the independent recovery runtime")
    deadline = time.monotonic() + APPLY_SECONDS
    temporary = tempfile.mkdtemp(prefix="runtime-preparing-", dir=root)
    # A killed preparation leaves only private artifacts. No installed entry was touched.
    for name in os.listdir(source):
        if name.casefold() not in NEVER:
            _copy_entry(os.path.join(source, name), os.path.join(temporary, name), log, deadline)
    _verify_release(temporary, bootstrap=False)
    recovery.durable_tree(temporary, app)
    if damaged:
        retired = os.path.join(root, "runtime-preparing-retired-%s" % secrets.token_hex(8))
        recovery.safe(retired, app)
        recovery.rename(runtime, retired)   # a killed removal leaves only a private "preparing" leftover
        log("the recovery runtime was renewed")
    json.save(manifest, recovery.fingerprint(temporary, app))
    recovery.flush(manifest)
    recovery.rename(temporary, runtime)
    recovery.atomic(stamp, {"manifest": _stamped_digest(manifest)}, app, envelope=False)
    arm()
    if damaged:
        recovery.remove_private_tree(retired, app)


def preflight(rel: Release) -> None:
    """Say, before the player is asked to close the games, what would stop the download or the
    rescue copy that comes first: a volume that is not NTFS, a recovery folder under a link, an
    interrupted update still to recover, another update under way, too little room. UpdateError
    names it; nothing is written but the (empty) .recovery folder the lock needs."""
    app = paths.APP
    try:
        recovery.ntfs(app)
        recovery.safe(os.path.join(app, recovery.HERE), app)
        with recovery.locked(app):
            current = recovery.load(app)
            runtime = os.path.join(app, recovery.HERE, "runtime")
            needed = int(rel.get("size") or 0) + SPACE_MARGIN
            if not os.path.isdir(runtime):         # the rescue copy comes first: a whole copy of this one
                files = _verify_release(app, bootstrap=False, skip=NEVER)     # what the copy takes, no more
                _refuse_read_only(app)
                needed += sum(size for name, size in files.items() if name.split(os.sep)[0].casefold() not in NEVER)
    except recovery.RecoveryError as error:
        raise UpdateError(str(error)) from error
    if current and current["state"] not in recovery.TERMINAL and (
            current["state"] not in recovery.EARLY or current["owner"] != os.getpid()
            and recovery.owner_alive(current["owner"], current["owner_stamp"])):
        raise UpdateError("an unfinished update must be recovered first: close Uncle Farmer and start it again")
    holder = busy(UPDATE)
    if holder and holder["pid"] != os.getpid():
        raise UpdateError("another update is under way (%s, process %d)" % (holder["what"], holder["pid"]))
    if shutil.disk_usage(app).free < needed:
        raise UpdateError("not enough free space for the update (%d MB needed)" % (needed // 2 ** 20))


def _stamped_digest(path: str) -> str:
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _refuses_this_folder(app: str, manifest: str, stamp: str) -> bool:
    """The installation is reached through a link above it, and the rescue copy was made by a version
    whose path check refused that: it could repair nothing and every restart through it would fail. A
    copy made since then has its manifest's digest in the stamp."""
    folder = os.path.dirname(os.path.abspath(app))
    while not (os.path.islink(folder) or _junction(folder)):
        if os.path.dirname(folder) == folder:
            return False
        folder = os.path.dirname(folder)
    try:
        with open(stamp, encoding="utf-8") as stream:
            return json.load(stream) != {"manifest": _stamped_digest(manifest)}
    except (OSError, ValueError):
        return True


def _runtime_intact(runtime: str, manifest: str, app: str) -> bool:
    """The rescue copy is what its manifest says. A missing or unreadable manifest is not intact;
    a copy that can't be read (a file in use) raises its OSError instead: that is not damage."""
    try:
        with open(manifest, encoding="utf-8") as stream:
            expected = json.load(stream)
    except (FileNotFoundError, ValueError):
        return False
    return recovery.fingerprint(runtime, app) == expected


def _refuse_renewal_during_update(app: str) -> None:
    current = recovery.load(app)
    if current and current["state"] not in recovery.TERMINAL and current["entries"]:
        raise UpdateError("an unfinished update must be recovered before the recovery runtime is renewed")


def _legacy_runtime(runtime: str) -> bool:
    """A rescue copy from the UncleFarmerApp.exe layout: its UncleFarmer.exe is the old front door."""
    exe = os.path.join(runtime, EXE)
    return not os.path.isfile(exe) or _has_marker(exe, LEGACY_LAUNCHER_MARKER)


def _retire_runtime(app: str, root: str, runtime: str, manifest: str) -> None:
    """Replace a legacy rescue copy, only while no started replacement could still need it."""
    _refuse_renewal_during_update(app)
    retired = os.path.join(root, "runtime-preparing-retired-%s" % secrets.token_hex(8))
    recovery.safe(retired, app)
    recovery.fingerprint(runtime, app)       # reject nested reparse points before moving or removing it
    recovery.rename(runtime, retired)   # a killed removal leaves only a private "preparing" leftover
    if os.path.exists(manifest):
        os.remove(manifest)
    recovery.remove_private_tree(retired, app)
    log("the recovery runtime from the older two-exe layout was renewed")


@contextmanager
def _early_transaction(phase: str, version: str = "") -> Generator[None]:
    if not frozen():
        yield
        return
    ensure_recovery_runtime(paths.APP, paths.APP)
    with recovery.locked(paths.APP):
        current = recovery.load(paths.APP)
        target = version or (str(current["target"]) if current else "?")
        record = recovery.begin(paths.APP, installed_version(), target, phase)
    try:
        yield
    except Exception:
        with recovery.locked(paths.APP):
            recovery.save(paths.APP, record, "ROLLED_BACK", "early-operation-failed")
        raise
    # Done: nothing of the installation was touched, and what the step left in update/ is the player's
    # to apply or drop. An open record would make a player who only declines the update (or closes the
    # app) look like an interrupted one: a false alarm at the next start, a staging folder that clean()
    # keeps, and a second offer refused for its other version.
    _end_early(record)


EARLY_END_SECONDS = 3.0     # how long a finished download or unpack waits for the recovery lock


def _end_early(record: dict[str, Any]) -> None:
    """Close the journal of a step that succeeded. Another process holding the recovery lock for a
    moment (a start's recovery, a second copy) must not fail a download that is done: after
    EARLY_END_SECONDS the journal is left open, as it was before this step closed it, and logged."""
    deadline = time.monotonic() + EARLY_END_SECONDS
    while True:
        try:
            with recovery.locked(paths.APP):
                recovery.save(paths.APP, record, "ROLLED_BACK", "early-operation-done")
            return
        except (recovery.RecoveryError, OSError) as error:
            if time.monotonic() >= deadline:
                log("the early update journal stays open: %s" % error, "WARNING")
                return
            time.sleep(0.1)


SIGNATURE_SECONDS = 60.0    # all of one signature file, however slowly it comes
SIGNATURE_TIMEOUT = 10.0    # each wait on its socket: they are small, and nothing moves meanwhile
# A release that must be signed is refused without these files, so a passing failure to get one is
# tried again: (the pause before the try, each wait on its socket), in seconds.
SIGNATURE_TRIES: tuple[tuple[float, float], ...] = ((0.0, SIGNATURE_TIMEOUT), (2.0, 20.0), (5.0, 30.0))
CANCEL_STEP = 0.2           # how often a pause asks whether the player pressed Cancel


def _fetch_signature(url: object, stop_if_cancelled: Callable[[], object],
                     timeout: float) -> tuple[bytes, float | None]:
    """A manifest or signature file: its bytes (at most one more than allowed, which the checking
    then refuses) and the server's Date. stop_if_cancelled raises when the player pressed Cancel:
    asked before the request, between its pieces and when a wait has failed."""
    deadline = time.monotonic() + SIGNATURE_SECONDS
    pieces: list[bytes] = []
    size = 0
    stop_if_cancelled()
    with _open(_download_url(url), "application/octet-stream", timeout) as r:
        take: Callable[[int], bytes] = getattr(r, "read1", r.read)
        while size <= update_trust.MOST:
            piece = take(update_trust.MOST + 1 - size)
            if not piece:
                break
            pieces.append(piece)
            size += len(piece)
            stop_if_cancelled()
            if time.monotonic() > deadline:
                raise UpdateError("the signature file took too long to arrive")
        length, date = r.headers.get("Content-Length"), r.headers.get("Date")
    if size <= update_trust.MOST and length is not None and size != int(length):
        raise UpdateError("the signature file stopped at %d of %s bytes" % (size, length))
    data = b"".join(pieces)
    try:
        return data, _http_time(date) if date else None
    except (ValueError, TypeError, OverflowError, OSError):
        return data, None


def _fetch_patiently(url: object, name: str, stop_if_cancelled: Callable[[], object],
                     tries: Sequence[tuple[float, float]]) -> tuple[bytes, float | None]:
    """_fetch_signature, tried again after each failure as tries says (SIGNATURE_TRIES)."""
    for number, (pause, timeout) in enumerate(tries, 1):
        until = time.monotonic() + pause
        while time.monotonic() < until:
            stop_if_cancelled()
            time.sleep(CANCEL_STEP)
        try:
            return _fetch_signature(url, stop_if_cancelled, timeout)
        except update_trust.Cancelled:
            raise
        except Exception as e:
            log("signed update: %s didn't come (try %d of %d): %s" % (name, number, len(tries), e), "WARNING")
            if number == len(tries):
                raise
    raise UpdateError("no try is left")


def _release_channel(rel: Release) -> str:
    return "dev" if is_dev(rel["version"]) else "master"


def _signed_download(rel: Release) -> update_trust.SignedDownload:
    try:
        keys = update_trust.trusted_keys(frozen())
    except Exception as e:          # nothing can be checked, and only a checked release asks
        raise update_trust.TrustError("broken") from e
    return update_trust.SignedDownload(
        keys=keys, state_path=os.path.join(paths.LOGS, update_trust.STATE_NAME), version=rel["version"],
        channel=_release_channel(rel), asset=rel["asset"], size=int(rel.get("size") or 0), log=log,
        installed=installed_version())


# zip path -> the signature checking it was downloaded with, for unpack()
_signed_zips: dict[str, update_trust.SignedDownload] = {}
# link -> the signature file check_offer() got from it and accepted, for the next check: download()
# verifies the same bytes again without asking for them, so no passing failure can stop an update whose
# games were closed for it. Used once, and forgotten when anything is refused: a new try gets them again.
_accepted_files: dict[object, tuple[bytes, float | None]] = {}


def _check_signature(signed: update_trust.SignedDownload, rel: Release,
                     progress: Callable[[int, int], object] | None,
                     tries: Sequence[tuple[float, float]] = ()) -> dict[object, tuple[bytes, float | None]]:
    """signed.manifest(), honouring Cancel before, between and after the signature files: they come
    before the zip, whose pieces are what normally asks. update_trust.Cancelled when pressed. tries:
    SIGNATURE_TRIES unless told. Returns what was fetched, by its link."""
    got: dict[object, tuple[bytes, float | None]] = {}

    def stop_if_cancelled() -> None:
        if progress is not None and progress(0, int(rel.get("size") or 0)) is False:
            raise update_trust.Cancelled("cancelled")

    def fetch(url: object, name: str) -> tuple[bytes, float | None]:
        try:
            link = _download_url(url)
            got[link] = _accepted_files.pop(link, None) or _fetch_patiently(link, name, stop_if_cancelled,
                                                                            tries or SIGNATURE_TRIES)
            return got[link]
        except update_trust.Cancelled:
            raise
        except Exception:
            stop_if_cancelled()     # cancelled during a wait that then failed: that, not "unreachable"
            raise

    signed.manifest(rel.get("manifests", []), rel.get("signatures", []), fetch)
    stop_if_cancelled()
    return got


class SignatureRefused(UpdateError):
    """The signature check stops the update (update_trust.TrustError), said for the player. passing:
    it says nothing about the release itself, which may well pass later."""

    def __init__(self, error: update_trust.TrustError) -> None:
        self.passing = error.reason in update_trust.PASSING
        super().__init__("%s %s" % (error, _(
            "The version you have still works. Your antivirus may have changed or removed a file: check it, then try "
            "again.") if error.altered else _("The version you have still works. You can try again later.")))


def _refused(error: update_trust.TrustError) -> SignatureRefused:
    """What to raise for the refusal, once nothing accepted earlier is kept for the next try."""
    _accepted_files.clear()
    return SignatureRefused(error)


# In logs/, written by older copies only (the first is 1.2.5-dev.735): they install a development build
# whose signature doesn't pass, and leave what was wrong with it here for that build to say again.
WARNINGS_NAME = "update-warnings.json"


def take_warnings(version: str) -> list[str]:
    """What the older copy that installed this version found wrong with it, once: the file is then
    removed, as is a broken one or one about another version. Never raises."""
    path = os.path.join(paths.LOGS, WARNINGS_NAME)
    try:
        with open(path, encoding="utf-8") as f:
            data = _obj(json.load(f))
    except OSError:                                 # none, or not readable right now
        return []
    except (ValueError, RecursionError):
        data = None
    try:
        os.remove(path)
    except OSError as e:
        log("signed update: %s can't be removed: %s" % (WARNINGS_NAME, e), "WARNING")
    found = data.get("warnings") if data is not None and data.get("version") == version else None
    return [why for why in found if isinstance(why, str)] if json.is_array(found) else []


def must_be_signed(rel: Release) -> bool:
    """This copy takes the release only with a good signature: it lists a key for its channel, stable
    releases or development builds (update_keys.py). Nothing else decides it, no setting either."""
    channel = _release_channel(rel)
    try:
        return update_trust.must_be_signed(update_trust.trusted_keys(frozen()), channel)
    except Exception as e:
        log("signed update: the keys can't be read: %r" % e, "WARNING")
        return _lists_key(channel)


def _lists_key(channel: str) -> bool:
    """A key for this channel is listed, asked when the keys can't be read as they should: a fault
    there must not turn the check off."""
    dev = channel == "dev"
    try:
        return update_keys.lists_dev_key() if dev else update_keys.lists_stable_key()
    except Exception:
        return bool(update_keys.DEV_PUBLIC_KEY if dev else update_keys.STABLE_PUBLIC_KEY)


def check_offer(rel: Release, tries: Sequence[tuple[float, float]] = ()) -> None:
    """Check the signature of a release that must be signed, before the player is asked anything or a
    bot or a game is stopped for it: its two small files are all this needs. SignatureRefused when
    this copy wouldn't take the release; what passed is kept for download()."""
    if not must_be_signed(rel):
        return
    try:
        _accepted_files.update(_check_signature(_signed_download(rel), rel, None, tries))
    except update_trust.TrustError as e:
        raise _refused(e) from e


def known_refusal(rel: Release) -> UpdateError | None:
    """Why this copy wouldn't take the release, to know before it is offered; None when it would, and
    when that can't be told now (its signature files don't come): the offer then stays, and
    check_offer() asks again once the player accepts it. One try only. Never raises."""
    try:
        check_offer(rel, SIGNATURE_TRIES[:1])
    except SignatureRefused as e:
        log("the update to %s %s: %s" % (rel["version"], "can't be checked yet, offered all the same" if e.passing
                                         else "is not offered", e), "WARNING")
        return None if e.passing else e
    except Exception as e:
        log("the update to %s can't be checked yet, offered all the same: %r" % (rel["version"], e), "WARNING")
    return None


def download(rel: Release, progress: Callable[[int, int], object] | None = None, *, must_sign: bool = False) -> str:
    """Download the release's zip into update/; progress(done, total) -> False cancels. Returns
    the zip's path. Checks the size and, when GitHub gives one, the SHA-256. Older downloads in
    the staging folder go first; a failed or cancelled one leaves no partial file behind.
    must_sign is what must_be_signed() answered: the release's signature is then checked before the
    zip is asked for, and the zip against it. Left out only by update_compat.py, which runs this very
    code, once published, on a build that isn't signed yet."""
    _staging()
    if os.path.basename(rel["asset"]) != rel["asset"] or any(c in rel["asset"] for c in "\\/:"):
        raise UpdateError("invalid release asset name")
    with claimed("download"), _early_transaction("DOWNLOADING", rel["version"]):
        if _checked_staging(UPDATE, paths.APP) is not None:
            with _lock:
                left = _purge(UPDATE, paths.APP, (BUSY, os.path.basename(RESULT)))
            if left:
                log("older staging files still in use, left: %s" % "; ".join(left[:3]), "WARNING")
        os.makedirs(UPDATE, exist_ok=True)
        path = os.path.join(UPDATE, rel["asset"])
        _safe_entry(path, UPDATE)
        _safe_entry(path + ".part", UPDATE)
        _signed_zips.pop(path, None)
        log("download of %s (%s) started" % (rel["asset"], rel["version"]))
        try:
            signed = _signed_download(rel) if must_sign else None
            if signed is not None:
                _check_signature(signed, rel, progress)
            got = _fetch(rel, path, progress, None if signed is None else signed.check_zip)
        except Exception as e:
            try:
                _staging()
                _safe_entry(path + ".part", UPDATE)
                os.remove(path + ".part")
            except (OSError, UpdateError) as cleanup_error:
                if not isinstance(cleanup_error, FileNotFoundError):
                    log("partial download cleanup failed: %s" % cleanup_error, "WARNING")
            log("download of %s %s" % (rel["asset"], "cancelled" if str(e) == "cancelled" else "FAILED: %s" % e),
                "INFO" if str(e) == "cancelled" else "WARNING")
            if isinstance(e, update_trust.TrustError):
                raise _refused(e) from e
            if isinstance(e, update_trust.Cancelled):
                raise UpdateError(str(e)) from e
            raise
        if signed is not None:
            signed.remember()           # only when no list of files is still to be compared (unpack)
            _signed_zips[path] = signed
        log("download of %s done: %d bytes, %s" % (rel["asset"], got,
                                                   "checksum ok" if rel.get("sha256") else "no checksum given"))
        return path


def _fetch(rel: Release, path: str, progress: Callable[[int, int], object] | None,
           check: Callable[[int, str], object] | None = None) -> int:
    sha, done, listed = hashlib.sha256(), 0, int(rel.get("size") or 0)
    total = listed
    try:
        with _open(rel["url"], "application/octet-stream", 60) as r, open(path + ".part", "wb") as f:
            try:
                total = int(r.headers.get("Content-Length") or total)
                if total < 0:
                    raise ValueError("negative length")
            except (ValueError, TypeError) as e:
                raise UpdateError("invalid Content-Length header") from e
            if listed and total != listed:
                raise UpdateError("the download's size (%d bytes) differs from the %d GitHub lists" % (total, listed))
            limit = total or DOWNLOAD_MOST
            if limit > DOWNLOAD_MOST:
                raise UpdateError("the download is larger than any update (%d bytes)" % limit)
            while True:
                _staging()
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                if done + len(chunk) > limit:
                    raise UpdateError("the download is larger than the %d bytes it announced" % limit
                                      if total else "the download is larger than any update")
                f.write(chunk)
                recovery.checkpoint("download-chunk")
                sha.update(chunk)
                done += len(chunk)
                if progress and progress(done, total) is False:
                    raise UpdateError("cancelled")
    except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
        failed = UpdateError("the download failed: %s" % getattr(e, "reason", e))
        if isinstance(e, OSError):
            named = _name_block(e, path + ".part")      # (asked now: the partial file is removed next)
            if named is not e:
                raise failed from named
        raise failed
    if total and done != total:
        raise UpdateError("the download stopped at %d of %d bytes" % (done, total))
    if rel.get("sha256") and sha.hexdigest() != rel["sha256"]:
        raise UpdateError("the downloaded file is damaged (its checksum is wrong)")
    if check is not None:
        check(done, sha.hexdigest())        # before the zip takes its name: a refused one never does
    _staging()
    _safe_entry(path, UPDATE)
    _safe_entry(path + ".part", UPDATE)
    os.replace(path + ".part", path)
    return done


def _check_archive_size(entries: list[zipfile.ZipInfo], folder: str) -> None:
    """Refuse, before one byte is written, an archive that unpacks to more than any release could
    be (a "zip bomb" would fill the disk), and one the disk has no room for. The sizes are the
    archive's own; zipfile never writes more than an entry says (and checks its CRC), and unpack
    compares each written file with it. A release is about 85 files and 100 MB unpacked, so the
    limits leave it a hundred times the room."""
    if len(entries) > UNPACK_MOST_FILES:
        raise UpdateError("the update archive holds too many entries (%d)" % len(entries))
    big = next((e for e in entries if e.file_size > UNPACK_MOST_FILE), None)
    if big is not None:
        raise UpdateError("the update archive holds a file that is too large: %s" % big.filename)
    total = sum(e.file_size for e in entries)
    if total > UNPACK_MOST_BYTES:
        raise UpdateError("the update archive unpacks to too much (%d MB)" % (total // 2 ** 20))
    if shutil.disk_usage(folder).free < total + SPACE_MARGIN:
        raise UpdateError("not enough free space to unpack the update (%d MB needed)" % ((total + SPACE_MARGIN) // 2 ** 20))


def _check_signed_tree(zip_path: str) -> None:
    """What was unpacked into update/new against the signed list of files, for a zip downloaded
    with its signature checked."""
    signed = _signed_zips.get(zip_path)
    if signed is None:
        return
    try:
        signed.check_tree(NEW)
    except update_trust.TrustError as e:
        cause = e.__cause__             # a file Windows security blocks can't be read: asked while it is there
        named = _name_block(cause) if isinstance(cause, OSError) else cause
        _remove(NEW, UPDATE, [])        # a refused tree doesn't stay
        if named is not cause:
            raise _refused(e) from named
        raise _refused(e) from e
    signed.remember()                  # not before: a release refused for its files leaves no mark


def unpack(zip_path: str) -> str:
    """Unpack the release into update/new and return the folder holding the new exe."""
    _staging()
    _safe_entry(NEW, UPDATE)
    with claimed("unpack"), _early_transaction("EXTRACTING"):
        if os.path.exists(NEW):
            left: list[str] = []
            if _checked_staging(UPDATE, paths.APP) is None:
                raise UpdateError("%s is not the app's own update folder" % UPDATE)
            _remove(NEW, UPDATE, left)
            if left or os.path.exists(NEW):
                raise UpdateError("the last unpacked update is still in use: %s" % "; ".join(left[:2]))
        os.makedirs(NEW)
        root = os.path.realpath(NEW)
        try:
            try:
                with zipfile.ZipFile(zip_path) as z:
                    _check_archive_size(z.infolist(), UPDATE)
                    seen: set[str] = set()
                    for entry in z.infolist():
                        name = entry.filename
                        if ("\\" in name or ":" in name or name.startswith("/") or
                                stat.S_ISLNK(entry.external_attr >> 16) or any(
                                    p in (".", "..") or p.endswith((".", " ")) for p in name.rstrip("/").split("/"))):
                            raise UpdateError("unsafe update archive entry: %s" % name)
                        key = name.rstrip("/").casefold()
                        if key in seen:
                            raise UpdateError("duplicate update archive entry: %s" % name)
                        seen.add(key)
                        target = os.path.realpath(os.path.join(NEW, name))
                        if target != root and not target.startswith(root + os.sep):
                            raise UpdateError("the update holds a file outside its folder: %s" % name)
                        _staging()
                        _safe_entry(target, NEW)
                        if entry.is_dir():
                            os.makedirs(target, exist_ok=True)
                        else:
                            os.makedirs(os.path.dirname(target), exist_ok=True)
                            _safe_entry(target, NEW)
                            try:
                                with z.open(entry) as source, open(target, "wb") as output:
                                    shutil.copyfileobj(source, output)
                            except OSError as e:
                                raise _name_block(e, target)    # (a write says no file: this one)
                            recovery.checkpoint("extraction-file")
                            if os.path.getsize(target) != entry.file_size:
                                raise UpdateError("incomplete extracted file: %s" % name)
            except zipfile.BadZipFile:
                raise UpdateError("the downloaded file is not a zip")
            _check_signed_tree(zip_path)
            for folder, _dirs, files in os.walk(NEW):
                if EXE in files:
                    log("unpacked %s" % os.path.basename(zip_path))
                    return folder
            raise UpdateError("the update has no %s" % EXE)
        except UpdateError as e:
            log("unpacking %s FAILED: %s" % (os.path.basename(zip_path), e), "WARNING")
            raise


@dataclass
class ApplyProcess:
    process: subprocess.Popen[bytes]
    staging: str
    app: str
    token: str
    version: str

    def cancel(self) -> None:
        """No authorization was issued: this child may be stopped without interrupting copying.
        When it is bootstrap.exe, the copier it runs ends with it (a kill-on-close job)."""
        try:
            if self.process.poll() is None:
                self.process.terminate()
        except OSError:
            log("could not terminate the paused copier; it has no copy authorization\n" + traceback.format_exc(), "ERROR")
        log("the paused update copier was cancelled")

    def activate(self) -> None:
        if self.process.poll() is not None:
            raise OSError("the paused update copier exited before shutdown completed")
        _staging(self.staging, self.app)
        target = os.path.join(self.staging, "apply.json")
        _safe_entry(target, self.staging)
        _save_shared(target, {"token": self.token})


_pending_apply: ApplyProcess | None = None


def start_apply(new_folder: str, version: str) -> ApplyProcess:
    """Start a paused copier and verify its PID/token readiness before allowing app shutdown."""
    if not frozen():
        raise UpdateError("updates cannot run from source")
    _staging()
    _safe_entry(new_folder, NEW)
    _verify_release(new_folder, version)
    _refuse_read_only(paths.APP, _managed_entries(paths.APP, new_folder))   # said while the window can say it
    token = secrets.token_hex(16)
    # The running installation is known to boot. A staged copier may fail its
    # handshake, so it must not become the first/only rescue runtime here.
    ensure_recovery_runtime(paths.APP, paths.APP)
    copier = os.path.join(new_folder, EXE)
    bootstrap = os.path.join(paths.APP, BOOTSTRAP)
    if is_bootstrap(bootstrap):
        # bootstrap.exe runs the copier, then starts the updated app and exits (native/bootstrap.c)
        args = [bootstrap, "--update", copier, str(os.getpid()), version, token]
        cwd = paths.APP
    else:
        # no current bootstrap yet: the copier runs alone and restarts the app itself (_restart)
        args = [copier, "--apply-update", paths.APP, str(os.getpid()), version, token]
        cwd = new_folder
    process = subprocess.Popen(args, cwd=cwd, close_fds=True,
                               creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) |
                               getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    handle = ApplyProcess(process, UPDATE, paths.APP, token, version)
    deadline = time.monotonic() + READY_SECONDS
    try:
        while time.monotonic() < deadline:
            code = process.poll()
            if code is not None:
                if code in BLOCKED_BY_SECURITY:     # bootstrap.exe ends with what Windows answered to the copier
                    raise OSError(None, "Windows security stopped the update copier", None, code)
                raise OSError("the update copier exited before reporting readiness")
            with _lock:
                _staging()
                try:
                    with open(os.path.join(UPDATE, BUSY), encoding="utf-8") as f:
                        signal = _obj(json.load(f))
                except (OSError, ValueError):
                    signal = None
            # the copier's own pid, or bootstrap.exe's when it runs the copier
            if signal and process.pid in (signal.get("pid"), signal.get("launcher")) and signal.get("token") == token:
                log("the update copier for %s started and is paused for app shutdown" % version)
                return handle
            time.sleep(0.05)
        raise OSError("the update copier did not report readiness within %d seconds" % READY_SECONDS)
    except Exception:
        handle.cancel()
        raise


def schedule_apply(handle: ApplyProcess) -> None:
    """The window closed; activation waits until __main__ releases data/instance locks."""
    global _pending_apply
    _pending_apply = handle


def finish_apply() -> None:
    global _pending_apply
    handle, _pending_apply = _pending_apply, None
    if handle is None:
        return
    try:
        handle.activate()
    except Exception as error:
        log("cannot activate the update copier: %s\n%s" % (error, traceback.format_exc()), "ERROR")
        handle.cancel()
        _finish_copier(handle.app, None, {"version": handle.version, "ok": False, "error": str(error)})


# ---------------------------------------------------------------------------------------- applying
def _kernel32() -> Any:
    kernel = ctypes.windll.kernel32
    # Win32 HANDLEs are pointer-sized; ctypes' default c_int truncates them on 64-bit Windows.
    for name in ("OpenProcess", "CloseHandle", "WaitForSingleObject", "GetExitCodeProcess"):
        method = getattr(kernel, name, None)
        if method is not None and hasattr(method, "restype"):
            if name == "OpenProcess":
                method.restype = ctypes.c_void_p
                method.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
            else:
                method.argtypes = [ctypes.c_void_p, ctypes.c_void_p] if name == "GetExitCodeProcess" else (
                    [ctypes.c_void_p, ctypes.c_ulong] if name == "WaitForSingleObject" else [ctypes.c_void_p])
    return kernel


def _wait_for_exit(pid: int, seconds: float=120) -> None:
    if pid <= 0:
        raise UpdateError("invalid old application process")
    kernel = _kernel32()
    h = kernel.OpenProcess(0x00100000, False, pid)          # SYNCHRONIZE
    if h:
        try:
            status = kernel.WaitForSingleObject(h, int(seconds * 1000))
            if status != 0:
                raise UpdateError("the old app is still running" if status == 258 else "cannot check the old app process")
        finally:
            kernel.CloseHandle(h)
    if _alive(pid):
        raise UpdateError("the old app is still running")


def _copy(src: str, dst: str, log: Callable[[str], None], tries: int = 30, *, deadline: float | None = None) -> None:
    """Copy one file, waiting a while for one still in use (an antivirus scan, a closing game)."""
    for i in range(tries):
        _before_deadline(deadline)
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            _before_deadline(deadline)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            log("in use, waiting: %s" % dst)
            time.sleep(min(2, max(0, deadline - time.monotonic())) if deadline is not None else 2)


def _before_deadline(deadline: float | None) -> None:
    if deadline is not None and time.monotonic() >= deadline:
        raise UpdateError("the update operation timed out (overall deadline)")


def _inventory(folder: str, deadline: float | None = None, skip: Collection[str] = ()) -> dict[str, int]:
    """Every file under folder, with its size; any link, duplicate name or odd entry is refused. skip
    names top-level entries that are left out altogether (the player's own folders, which a copy of
    the installation never takes: they are not looked at, and so cannot refuse anything)."""
    result: dict[str, int] = {}
    for parent, dirs, files in os.walk(folder):
        _before_deadline(deadline)
        if skip and parent == folder:
            dirs[:] = [d for d in dirs if d.casefold() not in skip]
            files = [f for f in files if f.casefold() not in skip]
        names: set[str] = set()
        for name in dirs + files:
            if name.casefold() in names:
                raise UpdateError("duplicate update entry: %s" % name)
            names.add(name.casefold())
            _safe_entry(os.path.join(parent, name), folder)
        for name in files:
            path = os.path.join(parent, name)
            result[os.path.relpath(path, folder)] = os.path.getsize(path)
    return result


def _verify_release(src: str, version: str | None = None, deadline: float | None = None, *,
                    bootstrap: bool = True, skip: Collection[str] = ()) -> dict[str, int]:
    """bootstrap=False: an installed copy or the rescue runtime, which may lack bootstrap.exe (an
    older copy gets it only after its update commits). skip: top-level entries not inventoried
    (see _inventory); what is required is still checked."""
    if not os.path.isdir(src) or _link(src):
        raise UpdateError("the staged release is not a safe directory")
    files = _inventory(src, deadline, skip)
    missing = [m for m in missing_runtime(src) if bootstrap or m != BOOTSTRAP]
    if missing:
        raise UpdateError("the update is missing or has an invalid required entry: %s" % ", ".join(missing))
    try:
        with open(os.path.join(src, BUILD_FILE), encoding="utf-8") as f:
            info = _obj(json.load(f))
        found = info.get("version") if info else None
        if not isinstance(found, str) or VERSION.fullmatch(found) is None or version is not None and found != version:
            raise ValueError("release version mismatch")
    except (OSError, ValueError) as e:
        raise UpdateError("invalid update build.json: %s" % e) from e
    return files


def _managed_entries(app: str, src: str) -> list[str]:
    """The installed entries an update from src backs up and replaces (all but NEVER)."""
    managed = _old_managed(app) | {n.casefold() for n in os.listdir(src)}
    return [name for name in os.listdir(app) if name.casefold() in managed - NEVER]


def _refuse_read_only(folder: str, names: list[str] | None = None) -> None:
    """UpdateError naming the read-only files an update would copy from folder: those entries
    (names), or everything but NEVER (the rescue copy takes all of it), with data/ and agent/ and
    their preserved data/game_texts.json and agent/run. Every copy is flushed to disk
    (update_recovery.flush) and Windows flushes only a file it may write, so such a file would stop
    the update half-way through. It stops here instead, before anything is copied, and the
    player's file keeps its attribute: nothing changes it for them."""
    found: list[str] = []
    for name in sorted(os.listdir(folder) if names is None else names):
        if name.casefold() in NEVER:
            continue
        top = os.path.join(folder, name)
        files = [top] if not os.path.isdir(top) else [
            os.path.join(parent, f) for parent, _dirs, here in os.walk(top) for f in here]
        found += [os.path.relpath(f, folder) for f in files if not os.stat(f).st_mode & stat.S_IWRITE]
    if found:
        raise UpdateError("read-only file%s in the Uncle Farmer folder: %s. An update must be able to write "
                          "every file it keeps; make %s writable (Properties, untick Read-only) and update "
                          "again" % ("s" if len(found) > 1 else "", ", ".join(found[:3]) + (" ..." if len(found) > 3 else ""),
                                     "them" if len(found) > 1 else "it"))


def missing_runtime(folder: str) -> list[str]:
    """One shared file/type/size contract for the release builder and updater."""
    missing: list[str] = []
    # the folder is a literal path ("Uncle Farmer [old]" is a valid folder name); only the
    # required patterns themselves hold wildcards
    root = glob.escape(folder)
    for pattern in REQUIRED:
        matches = glob.glob(os.path.join(root, *pattern.split("/")))
        if not matches or not all(os.path.isdir(p) if pattern in RUNTIME_DIRS else
                                  os.path.isfile(p) and os.path.getsize(p) > 0 for p in matches):
            missing.append(pattern)
    return missing


def _copy_entry(src: str, dst: str, report: Callable[[str], None], deadline: float) -> None:
    _before_deadline(deadline)
    if os.path.isdir(src):
        os.makedirs(dst, exist_ok=True)
        for name in sorted(os.listdir(src)):
            _copy_entry(os.path.join(src, name), os.path.join(dst, name), report, deadline)
    else:
        _copy(src, dst, report, deadline=deadline)
        recovery.checkpoint("staging-file")
        _before_deadline(deadline)
        if os.path.getsize(src) != os.path.getsize(dst):
            raise UpdateError("incomplete prepared update file: %s" % src)


def _shipped_files(app: str) -> set[str]:
    """Read either an older top-level inventory or the current relative-file inventory."""
    names: set[str] = set()
    try:
        with open(os.path.join(app, BUILD_FILE), encoding="utf-8") as f:
            info = _obj(json.load(f))
        entries: object = info.get("files") if info else None
        if isinstance(entries, list):
            for entry in cast(list[object], entries):
                if isinstance(entry, str):
                    parts = entry.replace("\\", "/").split("/")
                    if all(p not in ("", ".", "..") and ":" not in p for p in parts):
                        names.add("/".join(parts).casefold())
    except (OSError, ValueError):
        pass  # older releases did not carry an inventory
    return names


def _old_managed(app: str) -> set[str]:
    """Only a build's own inventory and recognizable runtime files may become obsolete."""
    names = {n.casefold() for n in os.listdir(app) if n.casefold() in REPLACE or n.casefold().endswith((".dll", ".pyd"))
             or n.casefold() == LEGACY_APP.casefold()}
    names.update(n.split("/")[0] for n in _shipped_files(app))
    return names - NEVER


def _keep_learned_data(app: str, target: str, report: Callable[[str], None], deadline: float) -> None:
    old = os.path.join(app, "data")
    if not os.path.isdir(old):
        return
    shipped = _shipped_files(app)
    keep = KEEP_IN["data"]
    for relative in _inventory(old, deadline):
        # Unshipped files were retained by the old data merge. Keep that behavior;
        # remove only obsolete data that an actual previous release inventory identifies.
        key = "data/" + relative.replace(os.sep, "/").casefold()
        # KEEP_IN entries are copied once, by _prepare_tree (a second copy over a read-only one fails)
        if key not in shipped and relative.split(os.sep)[0].casefold() not in keep:
            _copy_entry(os.path.join(old, relative), os.path.join(target, relative), report, deadline)


def _prepare_tree(app: str, src: str, prepared: str, report: Callable[[str], None], deadline: float) -> None:
    for name in sorted(os.listdir(src)):
        key = name.casefold()
        if key == BOOTSTRAP:
            # never installed by the transaction: the prepared copy only completes the release check
            installed = os.path.join(app, BOOTSTRAP)
            _copy_entry(installed if os.path.isfile(installed) else os.path.join(src, name),
                        os.path.join(prepared, BOOTSTRAP), report, deadline)
            continue
        if key in NEVER:
            continue
        source, target = os.path.join(src, name), os.path.join(prepared, name)
        keep = KEEP_IN.get(key, ())
        if not keep or not os.path.isdir(source):
            _copy_entry(source, target, report, deadline)
            continue
        os.makedirs(target)
        if key == "data":
            _keep_learned_data(app, target, report, deadline)
        for child in os.listdir(source):
            if child.casefold() not in keep:
                _copy_entry(os.path.join(source, child), os.path.join(target, child), report, deadline)
        old = next((n for n in os.listdir(app) if n.casefold() == key), name)
        old_folder = os.path.join(app, old)
        if os.path.isdir(old_folder):
            for child in os.listdir(old_folder):
                if child.casefold() in keep:
                    entry = os.path.join(old_folder, child)
                    _safe_entry(entry, app)
                    _inventory(entry, deadline) if os.path.isdir(entry) else None
                    _copy_entry(entry, os.path.join(target, child), report, deadline)


def _rename_entry(source: str, target: str, report: Callable[[str], None], deadline: float, *, rollback: bool = False) -> None:
    while True:
        if not rollback:
            _before_deadline(deadline)
        try:
            recovery.move(source, target)
            return
        except PermissionError:
            _before_deadline(deadline)
            report("in use, waiting: %s" % target)
            time.sleep(min(0.2, max(0, deadline - time.monotonic())))


class _Timings:
    """How long each phase of one update took, for the updater log. Measurement only: nothing is
    decided by it. A lap gives the time since the one before to a phase; a phase met again (once
    for each entry) adds up."""

    def __init__(self) -> None:
        self.started = self._last = time.perf_counter()
        self.spent: dict[str, float] = {}

    def lap(self, phase: str) -> None:
        now = time.perf_counter()
        self.spent[phase] = self.spent.get(phase, 0.0) + now - self._last
        self._last = now

    def since(self, before: dict[str, float]) -> str:
        """The phases that went on since `before`, a copy of spent."""
        return ", ".join("%s %.2f s" % (phase, spent - before.get(phase, 0.0))
                         for phase, spent in self.spent.items() if spent != before.get(phase))

    def line(self) -> str:
        phases = self.since({})
        total = time.perf_counter() - self.started
        return "timing: %s%.2f s in all" % (phases + "; " if phases else "", total)


def _note(report: Callable[[str], None], text: str) -> None:
    """A line that only informs: failing to write it must never change how the update ends."""
    with contextlib.suppress(Exception):
        report(text)


def _install_tree(app: str, src: str, prepared: str, backup: str, report: Callable[[str], None], deadline: float,
                  transaction: dict[str, Any], times: _Timings) -> None:
    incoming = {name.casefold(): name for name in os.listdir(prepared)}
    existing = {name.casefold(): name for name in os.listdir(app)}
    keys = (set(incoming) | _old_managed(app)) - NEVER
    ordered = sorted(keys - {recovery.PAYLOAD.casefold(), BUILD_FILE}) + [recovery.PAYLOAD.casefold(), BUILD_FILE]
    names = [existing.get(k) or incoming[k] for k in ordered if k in existing or k in incoming]
    # Retain installed casing in both the prepared tree and durable plan.
    for key, new_name in incoming.items():
        if key in existing and existing[key] != new_name:
            os.rename(os.path.join(prepared, new_name), os.path.join(prepared, existing[key]))
            incoming[key] = existing[key]
    recovery.plan(app, transaction, names)
    times.lap("plan")
    try:
        for key in ordered:
            _before_deadline(deadline)
            old_name, new_name = existing.get(key), incoming.get(key)
            if old_name is None and new_name is None:
                continue
            # Retain the installed spelling on Windows, including protected folder casing.
            name = old_name or new_name
            assert name is not None
            destination = os.path.join(app, name)
            if _same(destination, app):
                raise UpdateError("invalid managed application entry")
            _safe_entry(destination, app)
            saved: str | None = None
            before = dict(times.spent)
            if old_name is not None:
                saved = os.path.join(backup, old_name)
                recovery.save(app, transaction, "BACKING_UP", "backup-intent:" + name)
                times.lap("journal")
                _copy_entry(destination, saved, report, deadline)
                recovery.checkpoint("backup-copied:" + name)
                entry = next(e for e in transaction["entries"] if e["name"] == name)
                if recovery.fingerprint(saved, app) != entry["old"]:
                    raise UpdateError("backup verification failed: " + name)
                recovery.durable_tree(saved, app)
                times.lap("backup")
                transaction["backed_up"].append(name)
                recovery.save(app, transaction, "BACKING_UP", "backup-verified:" + name)
                retired = os.path.join(os.path.dirname(backup), "retired")
                os.makedirs(retired, exist_ok=True)
                recovery.save(app, transaction, "APPLYING", "retire-intent:" + name)
                times.lap("journal")
                _rename_entry(destination, os.path.join(retired, name), report, deadline)
                recovery.checkpoint("original-retired:" + name)
                times.lap("swap")
            if new_name is not None:
                recovery.save(app, transaction, "APPLYING", "replace-intent:" + name)
                times.lap("journal")
                _rename_entry(os.path.join(prepared, new_name), destination, report, deadline)
                recovery.checkpoint("replacement-moved:" + name)
                times.lap("swap")
            transaction["replaced"].append(name)
            transaction["waiting"].remove(name)
            recovery.save(app, transaction, "APPLYING", "replacement-recorded:" + name)
            times.lap("journal")
            report(("updated " if key in KEEP_IN or not os.path.isdir(destination) else "replaced ") + name)
            _note(report, "timing of %s: %s" % (name, times.since(before)))
            _before_deadline(deadline)
        recovery.save(app, transaction, "VERIFYING", "verify-installed")
        _verify_release(app, transaction["target"], deadline, bootstrap=False)
        if not recovery.complete(app, transaction):
            raise UpdateError("the installed files do not match the complete staged release")
        recovery.durable_tree_for_entries(app, transaction)
        recovery.save(app, transaction, "COMMITTING", "installation-verified")
        recovery.save(app, transaction, "COMMITTED", "committed")
        times.lap("verification")
    except Exception as failure:
        times.lap("failed step")
        recovery_deadline = time.monotonic() + APPLY_SECONDS
        try:
            recovery.rollback(app, transaction, lambda a, b: _rename_entry(a, b, report, recovery_deadline, rollback=True))
        except Exception as error:
            times.lap("rollback")
            try:
                recovery.save(app, transaction, "RECOVERY_REQUIRED", "rollback-incomplete")
            except Exception:
                report("could not record rollback failure: " + traceback.format_exc())
            raise RollbackError("%s; rollback incomplete; backup retained at %s: %s" % (
                failure, backup, error)) from failure
        times.lap("rollback")
        raise


def apply(app: str, src: str, log: Callable[[str], None], *, deadline: float | None = None) -> None:
    if not os.path.isdir(app) or not os.path.isfile(os.path.join(app, EXE)) or _link(app) or _same(app, src):
        raise UpdateError("invalid destination application directory")
    times = _Timings()
    try:
        with recovery.locked(app):
            times.lap("lock")
            _apply_locked(os.path.abspath(app), src, log, times, deadline=deadline)
            durable = recovery.load(os.path.abspath(app))
            if durable and durable["state"] == "COMMITTED":
                _install_bootstrap(os.path.abspath(app), src, log)
                times.lap("bootstrap")
    except recovery.RecoveryError as error:
        raise UpdateError(str(error)) from error
    finally:
        _note(log, times.line())


def _apply_locked(app: str, src: str, log: Callable[[str], None], times: _Timings, *,
                  deadline: float | None = None) -> None:
    """Prepare on the same volume, swap entries, and roll every swap back on failure."""
    deadline = deadline if deadline is not None else time.monotonic() + APPLY_SECONDS
    if not os.path.isdir(app) or not os.path.isfile(os.path.join(app, EXE)) or _link(app) or _same(app, src):
        raise UpdateError("invalid destination application directory")
    files = _verify_release(src, deadline=deadline)
    # before anything is copied: a running game's agent writes into agent/run all the time
    _refuse_running_agent(app)
    managed = _managed_entries(app, src)
    _refuse_read_only(app, managed)
    needed = sum(files.values()) + SPACE_MARGIN
    backup_sizes: list[int] = []
    for name in managed:
        path = os.path.join(app, name)
        _safe_entry(path, app)
        backup_sizes.append(sum(_inventory(path, deadline).values()) if os.path.isdir(path) else os.path.getsize(path))
    needed += sum(backup_sizes) + max(backup_sizes, default=0)  # verified backups and one recovery copy
    for folder, names in KEEP_IN.items():
        if folder == "data" and os.path.isdir(os.path.join(app, folder)):
            needed += sum(_inventory(os.path.join(app, folder), deadline).values())
            continue
        for name in names:
            preserved = os.path.join(app, folder, name)
            if os.path.isdir(preserved):
                needed += sum(_inventory(preserved, deadline).values())
            elif os.path.isfile(preserved):
                needed += os.path.getsize(preserved)
    if shutil.disk_usage(os.path.dirname(os.path.abspath(app))).free < needed:
        raise UpdateError("not enough free space to prepare the update safely")
    with open(os.path.join(src, BUILD_FILE), encoding="utf-8") as f:
        target = _obj(json.load(f))
    assert target is not None
    try:
        with open(os.path.join(app, BUILD_FILE), encoding="utf-8") as f:
            previous = _obj(json.load(f))
    except (OSError, ValueError):
        previous = None
    times.lap("checks")
    transaction = recovery.begin(app, str(previous.get("version", "?")) if previous else "?", str(target["version"]))
    work = os.path.dirname(transaction["backup"])
    prepared, backup = os.path.join(work, "new"), os.path.join(work, "old")
    try:
        os.makedirs(prepared)
        os.mkdir(backup)
        _prepare_tree(app, src, prepared, log, deadline)
        _verify_release(prepared, deadline=deadline)
        times.lap("preparation")
        _install_tree(app, src, prepared, backup, log, deadline, transaction, times)
    except Exception:
        times.lap("failed step")
        if not transaction["entries"] or recovery.unchanged(app, transaction):
            recovery.save(app, transaction, "ROLLED_BACK", "preparation-failed")
        raise
    finally:
        durable = recovery.load(app)
        if durable and durable["state"] in recovery.TERMINAL:
            try:
                recovery.cleanup(app, durable)
            except OSError as error:
                log("temporary update files retained at %s: %s" % (work, error))
            times.lap("cleanup")


def _small_program(path: str) -> bytes:
    """The file's bytes, or none when it is missing, unreadable or too large to be a bootstrap."""
    try:
        if os.path.getsize(path) > BOOTSTRAP_MOST:
            return b""
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return b""


def _has_marker(path: str, marker: bytes) -> bool:
    return marker in _small_program(path)


def is_bootstrap(path: str) -> bool:
    """Whether this file is a current bootstrap.exe (it speaks --update and --relaunch)."""
    return _has_marker(path, BOOTSTRAP_MARKER)


def bootstrap_revision(path: str) -> int:
    """0: not a bootstrap.exe of this protocol; 2: one from before revisions; else its revision."""
    data = _small_program(path)
    if BOOTSTRAP_MARKER not in data:
        return 0
    found = re.search(re.escape(BOOTSTRAP_REVISION_MARKER) + rb"(\d+)", data)
    return int(found.group(1)) if found else 2


def _install_bootstrap(app: str, src: str, log: Callable[[str], None]) -> None:
    """Put the release's bootstrap.exe in place when the copy has none, or an older revision.

    The transaction never touches bootstrap.exe (it is protected), so it is done here, after the
    commit, under the recovery lock. The installed one may be running (it runs this very copier):
    Windows refuses to overwrite a running program but lets it be renamed, so the old one is moved
    into .recovery and the new one takes its name. The running one goes on as before; the new one
    serves from the next start. A failure never fails the update: the previous file stays, and the
    next update tries again."""
    _sweep_bootstrap_leftovers(app)
    installed, shipped = os.path.join(app, BOOTSTRAP), os.path.join(src, BOOTSTRAP)
    if not is_bootstrap(shipped) or bootstrap_revision(installed) >= bootstrap_revision(shipped):
        return
    try:
        _safe_entry(installed, app)
        mark = secrets.token_hex(8)
        staged = os.path.join(app, recovery.HERE, "bootstrap-%s.tmp" % mark)
        old = os.path.join(app, recovery.HERE, "bootstrap-old-%s.tmp" % mark)
        recovery.safe(staged, app)
        recovery.safe(old, app)
        try:
            shutil.copyfile(shipped, staged)
            recovery.flush(staged)
            _exchange_bootstrap(installed, staged, old, log)
        finally:
            _discard(staged)
        _discard(old)       # refused while it is still running: a later sweep removes it
        recovery.flush(installed)
        log("installed %s" % BOOTSTRAP)
    except Exception as error:
        log("could not install %s: %s: %s" % (BOOTSTRAP, type(error).__name__, error))


def _exchange_bootstrap(installed: str, staged: str, old: str, log: Callable[[str], None]) -> None:
    """staged takes installed's name, and installed (if there is one) is kept as old. When the second
    rename fails, the first is undone."""
    deadline = time.monotonic() + BOOTSTRAP_SECONDS
    replaced = os.path.lexists(installed)
    if replaced:
        _replace_when_free(installed, old, deadline)
    try:
        _replace_when_free(staged, installed, deadline)
    except OSError:
        if replaced:
            try:
                _replace_when_free(old, installed, time.monotonic() + BOOTSTRAP_SECONDS)
            except OSError as error:
                log("could not put the previous %s back: %s" % (BOOTSTRAP, error))
        raise


def _replace_when_free(source: str, target: str, deadline: float) -> None:
    """One same-volume rename, tried again while another program (an antivirus) holds a file."""
    while True:
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.2)


def _discard(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _sweep_bootstrap_leftovers(app: str) -> None:
    """Remove what an exchange of bootstrap.exe left in .recovery: a staged copy (a killed install),
    or the replaced one, which Windows keeps while it runs. Called under the recovery lock; never an
    error of its own."""
    root = os.path.join(app, recovery.HERE)
    try:
        names = os.listdir(root)
    except OSError:
        return
    for name in names:
        if BOOTSTRAP_LEFTOVER.fullmatch(name):
            path = os.path.join(root, name)
            try:
                recovery.safe(path, app)
            except (OSError, recovery.RecoveryError):
                continue
            _discard(path)


def _copier_app(src: str) -> str | None:
    """Derive the sole writable destination from this helper's trusted update/new location."""
    current = os.path.abspath(src)
    while os.path.dirname(current) != current:
        parent = os.path.dirname(current)
        if os.path.basename(current).casefold() == "new" and os.path.basename(parent).casefold() == "update":
            app = os.path.dirname(parent)
            _staging(parent, app)
            _safe_entry(src, parent)
            if not _link(app) and os.path.isfile(os.path.join(app, EXE)):
                return app
            return None
        current = parent
    return None


def _report_result(app: str, result: UpdateResult) -> None:
    try:
        staging = _staging(os.path.join(app, "update"), app)
        target = os.path.join(staging, "result.json")
        _safe_entry(target, staging)
        json.save(target, result)
    except Exception:
        applog.update("FAILED to write update result\n" + traceback.format_exc(), "ERROR", logs=os.path.join(app, "logs"))


def _alert(text: str) -> None:
    """A message box, which a screen reader reads: the one way left to speak once the window is gone.
    Never an error of its own."""
    try:
        # MB_ICONERROR | MB_SETFOREGROUND | MB_TOPMOST: this process has no window of its own, and the
        # box must not open behind the one the player is looking at
        ctypes.windll.user32.MessageBoxW(None, text, "Uncle Farmer", 0x10 | 0x10000 | 0x40000)
    except (AttributeError, OSError):
        pass


def _reason(error: BaseException) -> str:
    """What an error says to the player: our own refusals as the plain sentence they are (a screen
    reader would read "UpdateError" before each), anything else with its kind, so a bug is known."""
    if isinstance(error, (UpdateError, recovery.RecoveryError)):
        return str(error)
    return "%s: %s" % (type(error).__name__, error)


def _restart(app: str) -> str | None:
    """Start the app again once this process has ended: through bootstrap.exe --relaunch (it waits
    for this process, recovers if needed, starts UncleFarmer.exe and exits), else directly."""
    try:
        target = os.path.join(app, EXE)
        _safe_entry(target, app)
        if not os.path.isfile(target):
            raise UpdateError("the application executable is unavailable")
        bootstrap = os.path.join(app, BOOTSTRAP)
        _safe_entry(bootstrap, app)
        args = [bootstrap, "--relaunch", str(os.getpid())] if is_bootstrap(bootstrap) else [target]
        subprocess.Popen(args, cwd=app, close_fds=True,
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        return None
    except Exception as error:
        applog.update("FAILED to restart the application\n" + traceback.format_exc(), "ERROR", logs=os.path.join(app, "logs"))
        return _reason(error)


def _await_activation(update: str, token: str) -> None:
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        _staging(update, os.path.dirname(update))
        path = os.path.join(update, "apply.json")
        _safe_entry(path, update)
        try:
            with open(path, encoding="utf-8") as f:
                signal = _obj(json.load(f))
            if signal and signal.get("token") == token:
                return
        except (OSError, ValueError):
            pass
        time.sleep(0.05)
    raise UpdateError("the application did not authorize the update")


def _finish_copier(app: str, pid: int | None, result: UpdateResult, *, safe_restart: bool = True,
                   launch: bool = True) -> bool:
    """Report, and say whether the app may start again (the old one has ended and nothing is half
    restored). launch: start it here (_restart); bootstrap.exe starts it when it ran this copier.
    Report and restart must not block one another, even when either operation fails."""
    _report_result(app, result)
    if not safe_restart:
        applog.update("FAILED rollback: automatic restart withheld; use the retained backup named in the update result",
                       "ERROR", logs=os.path.join(app, "logs"))
        _alert("The update failed and the previous version could not be fully restored, so Uncle Farmer "
               "does not start by itself. Your files and the backups are kept in the .recovery folder of the "
               "Uncle Farmer folder: do not delete it. Press OK on this message, then start Uncle Farmer again to "
               "try the recovery once more, and send the files in .recovery to the developer if it keeps failing.")
        return False
    try:
        if pid is not None and _alive(pid):
            return False
        if not launch:
            applog.update("copier: done; bootstrap.exe starts the app again", logs=os.path.join(app, "logs"))
            return True
        restart_error = _restart(app)
        if restart_error:
            result["ok"] = False
            result["error"] += NO_RESTART + restart_error
            _report_result(app, result)
            return False
        return True
    except Exception:
        applog.update("FAILED to check recovery process\n" + traceback.format_exc(), "ERROR",
                       logs=os.path.join(app, "logs"))
        return False


def run_apply(argv: list[str]) -> int:
    """Validate the staged helper, wait for authorization and exit, then report/recover separately.

    argv: <app folder> <old pid> <version> [<token>] [--bootstrap]. --bootstrap: bootstrap.exe runs
    this copier and starts the app afterwards. Returns the exit code: 0 when the app may start
    again, RESTART_WITHHELD when it must not."""
    by_bootstrap = bool(argv) and argv[-1] == "--bootstrap"
    if by_bootstrap:
        argv = argv[:-1]
    app: str | None = None
    pid: int | None = None
    safe_restart = True
    restart = False
    result: UpdateResult = {"version": "?", "ok": False, "error": ""}
    times = _Timings()
    try:
        src = os.path.dirname(os.path.abspath(sys.executable))
        app = _copier_app(src)
        if app is None:
            raise UpdateError("the updater is not inside a valid application's update/new folder")
        if len(argv) not in (3, 4):
            raise UpdateError("expected application path, old process ID and version")
        try:
            pid = int(argv[1])
        except ValueError as error:
            raise UpdateError("invalid old application process ID") from error
        if pid <= 0 or VERSION.fullmatch(argv[2]) is None:
            raise UpdateError("invalid process ID or update version")
        result["version"] = argv[2]
        if not _same(argv[0], app):
            raise UpdateError("invalid destination application directory")
        if not frozen():
            raise UpdateError("updates cannot run from source")
        _verify_release(src, argv[2])
        update = _staging(os.path.join(app, "update"), app)
        if len(argv) == 4:
            token = argv[3]
            if re.fullmatch(r"[0-9a-f]{32}", token) is None:
                raise UpdateError("invalid update authorization token")
            _staging(update, app)
            _safe_entry(os.path.join(update, BUSY), update)
            signal = _busy_record("update copier", token=token)
            if by_bootstrap:
                signal["launcher"] = os.getppid()     # the process the app started and watches
            # one write: the app is polling this file, and each replace races its reads
            _save_shared(os.path.join(update, BUSY), signal)
            times.lap("request checks")
            _await_activation(update, token)
            times.lap("waiting for the app's go-ahead")
        else:
            _mark_busy(update, "update copier")
            times.lap("request checks")
        def report(text: str) -> None:
            applog.update("copier: " + text, logs=os.path.join(app or "", "logs"))
        report("updating %s to %s" % (app, result["version"]))
        _wait_for_exit(pid)
        if _alive(pid):
            raise UpdateError("the old app is still running")
        times.lap("waiting for the app to close")
        ensure_recovery_runtime(app, src, renew=False)     # src is not yet known to boot: it never replaces a rescue copy
        times.lap("recovery copy")
        apply(app, src, report)
        times.lap("installation")
        result["ok"] = True
    except Exception as error:
        times.lap("failed step")
        safe_restart = not isinstance(error, RollbackError)
        named = (_name_block(error, folder=os.path.join(app, "update"))
                 if isinstance(error, OSError) and app else error)
        result["error"] = _reason(named)
        applog.update("copier: FAILED " + result["error"] + "\n" + traceback.format_exc(), "ERROR",
                       logs=os.path.join(app, "logs") if app else paths.LOGS)
    finally:
        if app is not None:
            restart = _finish_copier(app, pid, result, safe_restart=safe_restart, launch=not by_bootstrap)
            times.lap("result and restart")
            with contextlib.suppress(Exception):      # measurement only: the exit code stands
                applog.update("copier: " + times.line(), logs=os.path.join(app, "logs"))
    return 0 if restart else RESTART_WITHHELD


BOOTSTRAP_ERROR = re.compile(r"bootstrap-error-\d+-\d+\.txt")
BOOTSTRAP_ERROR_MOST = 4096        # bytes read of one such note


def take_bootstrap_errors(app: str | None = None) -> list[str]:
    """What bootstrap.exe wrote when it could not recover or start the app, once: .recovery holds a
    bootstrap-error-<pid>-<tick>.txt for each; its own message box may have been missed, or not shown
    at all. Each note is read (what it says is returned), logged, and removed. A note that is a link,
    or that can't be read or removed, is left alone."""
    app = app or paths.APP
    root = os.path.join(app, recovery.HERE)
    try:
        names = sorted(n for n in os.listdir(root) if BOOTSTRAP_ERROR.fullmatch(n))
    except OSError:
        return []
    found: list[str] = []
    for name in names:
        path = os.path.join(root, name)
        try:
            recovery.safe(path, app)
            with open(path, encoding="utf-8", errors="replace") as stream:
                text = " ".join(stream.read(BOOTSTRAP_ERROR_MOST).split())
            os.remove(path)
        except (OSError, recovery.RecoveryError) as error:
            log("could not take bootstrap note %s: %s" % (name, error), "WARNING")
            continue
        log("bootstrap.exe left a note: %s" % text, "WARNING")
        if text:
            found.append(text)
    return found


def update_holder(wait: float = 5.0) -> dict[str, Any] | None:
    """The other process downloading, unpacking or applying an update right now (busy.json's
    {"pid", "what", "since"}: a live process that is not this one); None when there is none. A
    copier that is only finishing gets `wait` seconds to end."""
    deadline = time.monotonic() + wait
    while True:
        holder = busy(UPDATE)
        if holder is None or holder["pid"] == os.getpid():
            return None
        if holder["what"] in PREPARING or time.monotonic() >= deadline:
            return holder           # (a download is not about to end: nothing to wait for)
        time.sleep(0.1)


def update_running(wait: float = 5.0) -> bool:
    """Another process is downloading, unpacking or applying an update right now."""
    return update_holder(wait) is not None


def take_result() -> UpdateResult | None:
    """After an update: {"version", "ok", "error"}, once. None when there was no update. The
    caller cleans the staging folder afterwards (clean(wait=...)), which it does either way: a
    failed update's copy is of no further use, and the log in logs/ says what happened."""
    try:
        with open(RESULT, encoding="utf-8") as f:
            data = _obj(json.load(f))
        if (data is None or not isinstance(data.get("version"), str) or type(data.get("ok")) is not bool
                or not isinstance(data.get("error"), str)):
            raise ValueError("invalid update result structure")
        result: UpdateResult = {"version": data["version"], "ok": data["ok"], "error": data["error"]}
    except OSError:
        return None
    except ValueError:
        result = {"version": "?", "ok": False, "error": "the update's result file is unreadable"}
    try:
        os.remove(RESULT)
    except OSError:
        pass
    log("the update to %s %s" % (result.get("version"), "finished" if result.get("ok") else
                                 "didn't finish: %s" % result.get("error")), "INFO" if result.get("ok") else "WARNING")
    return result
