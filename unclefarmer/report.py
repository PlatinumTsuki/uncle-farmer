"""Help, Prepare a report: one zip a player can send, instead of two folders to find.

What the bot knows of a few days is spread over logs/ (the day logs, the field logs, the start,
close and update logs, the menus) and agent/run/ (the agent's own log, one per game, which the
agent writes from inside the game next to its port file). The report takes the chosen days of
both (with the parts a busy day's logs were rolled into), the character profiles, the plans, the
scripts and settings.json, into one zip.

Never in it: the agent's port files (their secret lets anything on the PC drive the game), the
private _*.json files of the profiles folder (the arnebia transfer's accounts among them), files
half-written by a save (*.tmp). In every file, each e-mail address becomes <email> (a profile
keeps the game account it was last seen on, login_email, and the logs can name it) and the
Windows user's name in a path becomes <user>. A file that can't be read, or is too big, is left
out and named in the zip's README."""

from __future__ import annotations

import datetime
import glob
import gzip
import os
import re
import time
import zipfile
from collections.abc import Callable, Iterable

from . import applog, paths

EMAIL = re.compile(r"[\w.+%-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z][\w-]*")
# A Windows user name may hold spaces and apostrophes ("John Smith", "O'Brien"), never one of \ / : * ? " < > |.
# The name ends at the path's next separator, or at the quote closing a quoted path (up to six words);
# a name with neither after it (the end of a path in a sentence) is its first word only: where it
# stops is a guess.
_NAME_CHAR = r"(?:[^\\/\"'\s<>|:*?]|'(?=[^\s\\/\"'<>|:*?]))"
_WORD = _NAME_CHAR + "+"
USER_IN_PATH = re.compile(r"(?i)((?:\\{1,2}|/)Users(?:\\{1,2}|/))(?:" + _WORD + "(?: " + _WORD + r"){0,5}(?=\\|/|[\"'])|" + _WORD + ")")
MASK = "<email>"
DAYS = (1, 3, 7)                      # the choices offered: today, the last 3 days, the last 7 days
ALWAYS = ("bootup.log", applog.TEARDOWN_LOG, applog.UPDATER_LOG, "teardown.log", "update.log", "errors.log", "dialogs.log")
OLD_LOGS = ("teardown.log", "update.log")      # where a past version wrote: no longer written, so kept only while recent
NEVER = re.compile(r"(?i)(^_|\.tmp$|\.port$|^chain\.json$|^transfer\.json$)")
MAX_FILE = 200 * 1024 * 1024          # bytes: a bigger file is left out (named in the README)


def mask(text: str) -> str:
    """Every e-mail address replaced with <email>, the user's name in a Windows path with <user>."""
    return USER_IN_PATH.sub(r"\1<user>", EMAIL.sub(MASK, text))


def days_back(days: int, now: float | None = None) -> list[str]:
    """The days' names ("2026-11-29"), today first, `days` of them (calendar days: a clock change
    never skips one)."""
    today = datetime.date.fromtimestamp(time.time() if now is None else now)
    return [(today - datetime.timedelta(days=i)).isoformat() for i in range(max(1, days))]


def start_of(day: str) -> float:
    """Midnight at the start of a day name, local time."""
    return time.mktime(time.strptime(day, "%Y-%m-%d"))


def _with_parts(path: str) -> list[str]:
    """A log and the parts it was rolled into (name.1, name.2...: applog's rotation)."""
    return ([path] if os.path.isfile(path) else []) + sorted(
        (p for p in glob.glob(glob.escape(path) + ".*") if p.rsplit(".", 1)[-1].isascii() and p.rsplit(".", 1)[-1].isdigit()),
        key=lambda p: int(p.rsplit(".", 1)[-1]))


def files_for(days: int, now: float | None = None) -> list[tuple[str, str]]:
    """(path on disk, name in the zip) for a report of the last `days` days."""
    names = days_back(days, now)
    since = start_of(names[-1])
    out: list[tuple[str, str]] = []
    for day in names:
        for name in (day + ".log", "field-%s.jsonl" % day):
            out += [(p, "logs/" + os.path.basename(p)) for p in _with_parts(os.path.join(paths.LOGS, name))]
    for name in ALWAYS:
        parts = _with_parts(os.path.join(paths.LOGS, name))
        out += [(p, "logs/" + os.path.relpath(p, paths.LOGS).replace(os.sep, "/"))
                for p in parts if (p == parts[0] and name not in OLD_LOGS) or _since(p, since)]
    out += [(p, "logs/" + os.path.relpath(p, paths.LOGS).replace(os.sep, "/"))
            for p in applog.character_files(paths.LOGS) if _since(p, since)]
    # the agent's logs of the games of those days (one per game, plus its rolled-over archives)
    run = paths.AGENT_RUN
    literal = glob.escape(run)          # a folder like "Uncle Farmer [test]" is no pattern
    found = (glob.glob(os.path.join(literal, "agent.*.log")) + glob.glob(os.path.join(literal, "*", "agent.*.log.gz"))
             + glob.glob(os.path.join(literal, "*", "agent.*.log")))
    for path in sorted(found):
        if _since(path, since):
            out.append((path, "agent/" + os.path.relpath(path, run).replace(os.sep, "/")))
    for folder, inside in ((paths.PROFILES, "profiles"), (paths.PLANS, "plans"), (paths.SCRIPTS, "scripts")):
        for path in sorted(glob.glob(os.path.join(glob.escape(folder), "*"))):
            if os.path.isfile(path) and not NEVER.search(os.path.basename(path)):
                out.append((path, inside + "/" + os.path.basename(path)))
    if os.path.isfile(paths.SETTINGS):
        out.append((paths.SETTINGS, "settings.json"))
    return out


_STAMP = re.compile(rb"(\d{4}-\d\d-\d\d) \d\d:\d\d:\d\d\.\d{3} ")


def _from_day(data: bytes, day: str) -> bytes:
    """The lines of a character's log from that day on ("2026-11-29"), the indented lines of a
    traceback with the line they belong to. A character's file is not one file a day: it holds
    everything up to its rotation, whatever the days chosen for the report. A file that carries no
    time stamp at all is left whole."""
    lines = data.splitlines(keepends=True)
    stamps = [_STAMP.match(line) for line in lines]
    if not any(stamps):
        return data
    keep = False
    kept: list[bytes] = []
    for line, stamp in zip(lines, stamps):
        if stamp:
            keep = stamp.group(1).decode("ascii") >= day
        if keep:
            kept.append(line)
    return b"".join(kept)


def _writable(name: str) -> str:
    """A name the zip can write: a lone surrogate half (a broken character name in a file name) shows as \\udXXX."""
    return name.encode("utf-8", "backslashreplace").decode("utf-8")


def _since(path: str, since: float) -> bool:
    try:
        return os.path.getmtime(path) >= since
    except OSError:
        return False


class TooBig(Exception):
    """A file past MAX_FILE: left out of the report."""


def _read(path: str) -> tuple[str, bytes]:
    """The file's name inside the zip's folder and its masked bytes; a .gz is unpacked first (its
    name loses .gz). Every file here is text (logs, JSON, scripts); one that isn't UTF-8 is
    masked all the same, its odd bytes replaced."""
    name = os.path.basename(path)
    if path.endswith(".gz"):
        with gzip.open(path, "rb") as f:
            raw = f.read(MAX_FILE + 1)
        name = name[:-3]
    else:
        if os.path.getsize(path) > MAX_FILE:
            raise TooBig(path)
        with open(path, "rb") as f:
            raw = f.read()
    if len(raw) > MAX_FILE:
        raise TooBig(path)
    return name, mask(raw.decode("utf-8", "replace")).encode("utf-8")


def build(target: str, days: int, version: str = "", now: float | None = None,
          files: Iterable[tuple[str, str]] | None = None,
          read: Callable[[str], tuple[str, bytes]] = _read) -> tuple[int, list[str]]:
    """Write the report zip to target: the files of the last `days` days. Returns how many files
    went in and the names of those left out (listed in README.txt too): any file that fails to
    read is one of them, never the end of the report. An error writing the zip itself (no room,
    no right to write there) is raised: the caller says so."""
    chosen = list(files if files is not None else files_for(days, now))
    first_day = days_back(days, now)[-1]
    skipped: list[str] = []
    count = 0
    tmp = target + ".part"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for path, name in chosen:
                try:
                    base, data = read(path)
                except Exception:              # locked, gone, a broken .gz (zlib.error), too big
                    skipped.append(_writable(name))
                    continue
                folder = name.rsplit("/", 1)[0] if "/" in name else ""
                if name.startswith("logs/chars/"):
                    data = _from_day(data, first_day)
                z.writestr(_writable(folder + "/" + base if folder else base), data)
                count += 1
            z.writestr("README.txt", readme(days, version, count, skipped, now))
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return count, skipped


def readme(days: int, version: str, count: int, skipped: list[str], now: float | None = None) -> str:
    lines = ["Uncle Farmer report", "made %s, version %s" % (time.strftime("%Y-%m-%d %H:%M", time.localtime(now)),
                                                           version or "?"),
             "days: %s" % ", ".join(days_back(days, now)), "files: %d" % count,
             "e-mail addresses are replaced with %s and the Windows user's name with <user>; "
             "the agent's port files are never included" % MASK,
             "it does hold: the logs (character names, the names of players seen), the character profiles "
             "(names, ids, the scanned bag, skills and pets), the plans, the scripts and settings.json "
             "(trusted players, replies, folders); character names and ids are in file names too "
             "(logs/chars, profiles); a character's log holds only the lines of the chosen days"]
    if skipped:
        lines.append("left out (couldn't be read, or over %d MB): %s" % (MAX_FILE // (1024 * 1024), ", ".join(skipped)))
    return "\n".join(lines) + "\n"


def default_name(now: float | None = None) -> str:
    return "uncle-farmer-report-%s.zip" % time.strftime("%Y-%m-%d-%H%M%S", time.localtime(now))
