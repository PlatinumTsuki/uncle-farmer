"""All of the app's log files, in one place: the day's run log and field log, errors.log,
dialogs.log, character logs, updater/updater.log, and how each start and close of the app went
(bootup.log, app/teardown.log: Lifecycle).

The level (Settings, Logging) decides which lines are written; the size and number of old files
decide when each file is rotated. Every write is best-effort: a full disk or a locked file must
never take the app down (a file that can't be rotated just grows until it can). The first failure
says so once on stderr, and a traceback that cannot be written goes to stderr instead - a crash
must never be lost.
"""

from __future__ import annotations

import contextlib
import glob
import math
import os
import re
import sys
import threading
import time
import traceback
from collections.abc import Callable, Generator, Mapping
from contextvars import ContextVar

from . import jsonio, logversion, paths
from .errors import carry_on

LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
DEFAULT_LEVEL = "INFO"
DEFAULT_MAX_MB = 5          # a new file after this many megabytes (0: never)
# Order of the eight player classes in the agent's zero-based model class field.
CHARACTER_CLASSES = ("warrior", "orc", "assassin", "hunter", "mage", "elf", "priest", "witcher")
TEARDOWN_LOG = os.path.join("app", "teardown.log")
UPDATER_LOG = os.path.join("updater", "updater.log")

DEFAULT_BACKUPS = 5         # old files kept as name.1 ... name.N

_lock = threading.Lock()
_warned = False
_level = LEVELS.index(DEFAULT_LEVEL)
_max_bytes = int(DEFAULT_MAX_MB * 1024 * 1024)
_backups = DEFAULT_BACKUPS
ROTATE_RETRY = 60.0         # seconds before a rotation that failed is tried again
_rotate_after: dict[str, float] = {}     # path -> when its failed rotation may be tried again
_versions_written: dict[str, set[int | None]] = {}
agent_version: ContextVar[int | None] = ContextVar("log_agent_version", default=None)


def configure(settings: Mapping[str, object] | None = None) -> None:
    """Take the level and the rotation from the app settings (log_level, log_max_mb, log_backups).

    Values from settings.json are not trusted: anything odd falls back to the defaults, so a typo
    can neither silence the logs nor make every line rotate the file."""
    global _level, _max_bytes, _backups
    data: Mapping[str, object] = settings if isinstance(settings, Mapping) else {}
    name = str(data.get("log_level", DEFAULT_LEVEL)).upper()
    _level = LEVELS.index(name) if name in LEVELS else LEVELS.index(DEFAULT_LEVEL)
    _max_bytes = _megabytes(data.get("log_max_mb", DEFAULT_MAX_MB))
    _backups = _count(data.get("log_backups", DEFAULT_BACKUPS))


def _megabytes(value: object) -> int:
    try:
        mb = float(value) if isinstance(value, (int, float, str)) else DEFAULT_MAX_MB
    except (ValueError, OverflowError):      # (an integer of hundreds of digits is an OverflowError to float())
        mb = DEFAULT_MAX_MB
    if not math.isfinite(mb):            # NaN or an infinity (json reads both): no size at all, no start
        mb = DEFAULT_MAX_MB
    return int(min(max(mb, 0.0), 1000.0) * 1024 * 1024)


def _count(value: object) -> int:
    try:
        kept = int(value) if isinstance(value, (int, float, str)) else DEFAULT_BACKUPS
    except (ValueError, OverflowError):      # (an infinite float is an OverflowError to int())
        kept = DEFAULT_BACKUPS
    return min(max(kept, 1), 50)


def shown_megabytes(value: object) -> int:
    """The size setting as the Settings window shows it (whole megabytes): what configure() would use."""
    return _megabytes(value) // (1024 * 1024)


def shown_backups(value: object) -> int:
    """The number of old files as the Settings window shows it: what configure() would use."""
    return _count(value)


def _enabled(level: str) -> bool:
    return LEVELS.index(level) >= _level


def _complain(what: str, exc: BaseException, fallback: str = "") -> None:
    """Say it once: a broken log must not fill the screen (or the crash log) with itself."""
    global _warned
    if not _warned:
        _warned = True
        try:
            sys.stderr.write("Uncle Farmer: can't write the %s: %s\n" % (what, exc))
        except Exception as e:
            carry_on(e, "warning about a broken log")
    if fallback:
        try:
            sys.stderr.write(fallback)
        except Exception as e:
            carry_on(e, "writing the crash traceback to stderr")


def _make_room(path: str) -> None:
    """Rotate path to path.1 (shifting the old ones) once it has reached the set size.

    A rename that fails (another program - an antivirus, an editor - holding one of the files) stops
    the rotation without losing a line: the caller still appends, the file grows a little past the
    size, and the rotation is tried again ROTATE_RETRY seconds later. Only the old files up to the
    first one missing are shifted, so a rotation tried again never pushes the older ones out."""
    if not _max_bytes or time.monotonic() < _rotate_after.get(path, 0.0):
        return
    try:
        size = os.path.getsize(path)
    except OSError:
        return
    if size < _max_bytes:
        return
    try:
        gap = next((i for i in range(1, _backups) if not os.path.exists("%s.%d" % (path, i))), _backups)
        for i in range(gap, 1, -1):
            os.replace("%s.%d" % (path, i - 1), "%s.%d" % (path, i))
        os.replace(path, path + ".1")
    except OSError:
        _rotate_after[path] = time.monotonic() + ROTATE_RETRY
    else:
        _rotate_after.pop(path, None)
        _versions_written.pop(path, None)


def _append(what: str, path: str, text: str, fallback: str = "") -> OSError | None:
    """Append under the lock (and rotate if needed). Returns the OSError when it failed."""
    try:
        with _lock:
            _make_room(path)
            # a lone surrogate half (a broken name, a bad file name) is written as \ud800, not refused:
            # the line - and above all a crash trace - must not be lost to its own odd character
            try:
                output = open(path, "a", encoding="utf-8", errors="backslashreplace")
            except FileNotFoundError:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                output = open(path, "a", encoding="utf-8", errors="backslashreplace")
            with output:
                if output.tell() == 0:
                    _versions_written.pop(path, None)
                version = agent_version.get()
                written = _versions_written.setdefault(path, set())
                add_header = version not in written and (version is not None or not written)
                if add_header:
                    values = logversion.versions(version)
                    output.write(jsonio.dumps({"versions": values}) + "\n" if path.endswith(".jsonl")
                                 else logversion.header(values))
                output.write(text)
            if add_header:
                written.add(version)
        return None
    except OSError as e:
        _complain(what, e, fallback)
        return e


def write(line: str, level: str = "INFO") -> None:
    """One line to today's log, at the given level (INFO unless the caller knows better)."""
    if _enabled(level):
        _append("run log", os.path.join(paths.LOGS, time.strftime("%Y-%m-%d") + ".log"), line + "\n")


def character_path(server: str, character_id: object, name: str, character_class: object) -> str | None:
    """A destination for a confirmed identity. Names are untrusted Windows file components."""
    sid = str(character_id)
    server = server.lower()
    if server not in ("s1", "s2") or not re.fullmatch(r"[0-9]+", sid) or not name:
        return None
    if type(character_class) is int and 0 <= character_class < len(CHARACTER_CLASSES):
        cls = CHARACTER_CLASSES[character_class]
    elif isinstance(character_class, str) and character_class.lower() in CHARACTER_CLASSES:
        cls = character_class.lower()
    else:
        return None
    # (a lone surrogate half, from a broken name, makes a file name no zip or encoder can write down)
    filename = re.sub(r'[<>:"/\\|?*\x00-\x1f\ud800-\udfff]', "_", name).strip(" .")[:100].rstrip(" .") or "_"
    if os.path.isreserved(filename):
        filename = "_" + filename
    return os.path.join(paths.LOGS, "chars", server, cls, sid, filename + ".log")


def existing_character(server: str, character_id: object, name: str) -> str | None:
    """Resolve an event with a server and ID but no class, using an already discovered log."""
    for cls in CHARACTER_CLASSES:
        path = character_path(server, character_id, name, cls)
        if path is None or os.path.isfile(path):
            return path
    return None


def character_files(logs: str) -> list[str]:
    """Current character logs and numbered rotations from a log directory."""
    pattern = os.path.join(glob.escape(logs), "chars", "*", "*", "*", "*.log*")
    return sorted(p for p in glob.glob(pattern) if re.search(r"\.log(?:\.[0-9]+)?$", p) and os.path.isfile(p))


def ensure_character(path: str | None, *, agent: int | None = None) -> None:
    """Create a character's file on discovery, even before the first run."""
    if path is not None and (agent or not os.path.isfile(path)):
        token = agent_version.set(agent)
        try:
            _append("character log", path, "")
        finally:
            agent_version.reset(token)


def _record(text: str, level: str, exc: BaseException | None = None) -> str:
    now = time.time()
    line = "%s.%03d  %-7s [%d] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
                                        int(now % 1 * 1000), level, os.getpid(), text)
    if exc is not None:
        line += "".join("    %s\n" % row for row in _trace(exc).rstrip("\n").split("\n"))
    return line


def character(path: str, text: str, level: str = "INFO", who: str = "") -> OSError | None:
    """Write to the immutable destination captured by the character's session.

    A file that can't be written (locked, a path too long for Windows) must not lose the line: it
    goes to today's log instead, with the character's name in front, as it did before there were
    character logs. Returns the OSError of the character's file, or None."""
    if not _enabled(level):
        return None
    failure = _append("character log", path, _record(text, level))
    if failure is not None:
        write("%s  %s%s" % (time.strftime("%H:%M:%S"), who + ": " if who else "", text), level)
    return failure


def field(record: dict[str, object]) -> None:
    """One farming record (a fight from the pick on, or a search walk) as a JSON line in
    logs/field-<day>.jsonl: where we stood and how far we walked, for nightwatch.py's report."""
    if _enabled("INFO"):
        try:
            # jsonio: a NaN is written as null (JSON), and a value json can't write (a set, say) as its
            # text - a field note is best-effort and must never raise into the fight that writes it
            line = jsonio.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), **record}, default=str)
        except Exception as e:      # (too deep, a text() that raises...: whatever it is, not into the fight)
            _complain("field log", e)
            return
        _append("field log", os.path.join(paths.LOGS, "field-%s.jsonl" % time.strftime("%Y-%m-%d")), line + "\n")


def thread(what: str) -> None:
    """Which OS thread does what ("run 1234 Name"), to logs/threads.log: a profiler attached from
    outside (nightwatch.py, py-spy) sees thread ids only, and this names them."""
    _append("thread log", os.path.join(paths.LOGS, "threads.log"),
            "%s  %d  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), threading.get_native_id(), what))


def crash(title: str, who: str = "", *, destination: str | None = None) -> None:
    """Log the current traceback to its character file, or to errors.log when there is none or the
    character's file can't be written (the app has no console: a trace nowhere else would be lost)."""
    tb = traceback.format_exc()          # captured before any file work: a failed open loses nothing
    text = _record("%s (%s)" % (title, who), "ERROR") + tb
    errors = os.path.join(paths.LOGS, "errors.log")
    if destination and destination != errors and _append("error log", destination, text) is None:
        return
    _append("error log", errors, text, fallback=text)


def dialog(text: str) -> OSError | None:
    """A dialog dump to logs/dialogs.log, rotated the same way. Returns the OSError or None."""
    if not _enabled("INFO"):
        return None
    return _append("dialog log", os.path.join(paths.LOGS, "dialogs.log"), text)


def update(text: str, level: str = "INFO", logs: str | None = None) -> OSError | None:
    """Write updater activity even when regular logs are filtered.

    The copier supplies the installed application's log directory while running from staging.
    """
    return _append("update log", os.path.join(logs or paths.LOGS, UPDATER_LOG), _record(text, level))


def _took(seconds: float) -> str:
    return "%d ms" % (seconds * 1000) if seconds < 1 else "%.1f s" % seconds


def _trace(exc: BaseException) -> str:
    return "".join(traceback.format_exception(exc))


_MARK = re.compile(r"\[(\d+)\] (?:(BEGIN|END) |(.+): (started|done|finished with problems|FAILED))")


class Lifecycle:
    """logs/bootup.log or logs/app/teardown.log: one block per start (or close) of the app. BEGIN, then
    each stage as it starts and as it ends - done, or FAILED with its traceback - and an END line
    that says how the whole went: it is never "ready" or "closed" with a failed stage behind it.

    Written whatever the level, as errors.log is: a start that dies before the window opens has
    nowhere else to say why. Every line carries the process id, so a second copy started
    meanwhile can't be taken for this one. Writing is best-effort like every log here."""

    def __init__(self, name: str, what: str, clock: Callable[[], float] = time.monotonic) -> None:
        self.name, self.what, self.clock = name, what, clock     # "bootup.log", "startup"
        self.open = False                # between BEGIN and END
        self.problems: list[str] = []    # what went wrong this time, for the END line
        self.failed: str | None = None   # the stage whose failure ended it
        self.stage: str | None = None    # the stage under way
        self._began = 0.0
        self._told: BaseException | None = None     # the exception a FAILED line already showed

    def path(self) -> str:
        return os.path.join(paths.LOGS, self.name)

    def _line(self, level: str, text: str, exc: BaseException | None = None) -> None:
        try:
            out = _record(text, level, exc)
            _append(self.what + " log", self.path(), out, fallback=out if exc is not None else "")
        except Exception as e:           # a log line must never be what stops a start or a close
            _complain(self.what + " log", e)

    def begin(self, text: str) -> None:
        """BEGIN a new block, first saying so if the last one in the file never reached its END."""
        self._unfinished()
        self.open, self.problems, self.failed, self.stage = True, [], None, None
        self._began, self._told = self.clock(), None
        self._line("INFO", "BEGIN %s: %s" % (self.what, text))

    def _unfinished(self) -> None:
        """A block without an END: that copy died or hung there (or is still open - a second copy
        started while the first was starting). Only the file's last 64 KB are read."""
        try:
            with open(self.path(), "rb") as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(f.tell() - 65536, 0))
                tail = f.read().decode("utf-8", "replace")
        except OSError:
            return                       # no file yet: nothing came before
        blocks: dict[str, tuple[str | None, str | None]] = {}    # pid -> (stage under way, last done)
        for row in tail.splitlines():
            m = _MARK.search(row)
            if not m:
                continue
            pid, mark, stage, how = m.groups()
            if mark == "BEGIN":
                blocks[pid] = (None, None)
            elif mark == "END":
                blocks.pop(pid, None)
            elif pid in blocks:
                blocks[pid] = (stage, None) if how == "started" else (None, stage)
        for pid, (during, after) in blocks.items():
            where = "during '%s'" % during if during else "after '%s'" % after if after else "at once"
            self._line("WARNING", "the %s of pid %s before this one has no END: still open, or it stopped "
                                  "%s" % (self.what, pid, where))

    def note(self, text: str, level: str = "INFO") -> None:
        self._line(level, text)

    def problem(self, text: str) -> None:
        """Something went wrong that doesn't stop this start or close: a WARNING, and the END says so."""
        self.problems.append(text)
        self._line("WARNING", text)

    @contextlib.contextmanager
    def step(self, name: str, must: bool = True) -> Generator[None]:
        """One stage: "started", then "done", or "FAILED" with its traceback. A stage that must work
        raises its error on (the start can't go on); one that needn't is written down and the next
        stage goes ahead (a close must close)."""
        self.stage = name
        before = len(self.problems)
        self._line("INFO", "%s: started" % name)
        began = self.clock()
        try:
            yield
        except BaseException as e:
            self._line("ERROR", "%s: FAILED after %s: %s: %s" % (name, _took(self.clock() - began),
                                                              type(e).__name__, e), e)
            self._told = e
            self.problems.append(name)
            if must or not isinstance(e, Exception):     # Ctrl+C and exit are never held back
                self.failed = name
                raise
        else:
            if len(self.problems) > before:
                self._line("WARNING", "%s: finished with problems (%s)" % (name, _took(self.clock() - began)))
            else:
                self._line("INFO", "%s: done (%s)" % (name, _took(self.clock() - began)))
        finally:
            self.stage = None

    def crashed(self, exc: BaseException) -> None:
        """An error ended it: its traceback (unless a FAILED line already has it), then END."""
        if exc is not self._told:
            self.failed = self.failed or self.stage or "outside any stage"
            self._line("ERROR", "unexpected error during '%s': %s: %s" % (self.failed, type(exc).__name__, exc), exc)
        self.failed = self.failed or "outside any stage"
        self.end("")

    def end(self, outcome: str) -> bool:
        """The END line: FAILED at the stage that stopped it, else the outcome, with the problems
        met on the way. True only when nothing went wrong."""
        took = _took(self.clock() - self._began)
        if self.failed:
            self._line("ERROR", "END %s: FAILED at '%s' after %s" % (self.what, self.failed, took))
        elif self.problems:
            self._line("WARNING", "END %s: %s in %s, with %d problem%s: %s" % (
                self.what, outcome, took, len(self.problems), "" if len(self.problems) == 1 else "s",
                "; ".join(self.problems)))
        else:
            self._line("INFO", "END %s: %s in %s" % (self.what, outcome, took))
        self.open = False
        return not self.failed and not self.problems


bootup = Lifecycle("bootup.log", "startup")
teardown = Lifecycle(TEARDOWN_LOG, "shutdown")
