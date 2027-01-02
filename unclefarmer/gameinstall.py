"""Finding Mist World, and adding Uncle Farmer's agent to it.

The game is a Java program launched by mw.exe, which passes every line of mw.exe.vmoptions to Java.
One line there loads our agent:

    -javaagent:<Uncle Farmer>\\agent\\unclefarmer-agent.jar=<Uncle Farmer>\\agent\\run

Nothing else in the game folder is changed. The original file is kept once as
mw.exe.vmoptions.bak-unclefarmer. Some other tools (mwMod) delete every -javaagent line when they start
the game; if the agent stops answering after using one, install it again.

A game loads the agent only as it starts, so a reinstall (the line gone or pointing at another
Uncle Farmer, or a game running without this copy's agent) closes the open games first:
stale_games() finds them, close_games() closes them.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import errno
import os
import re
import shutil
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from . import jsonio, paths
from .clock import CLOCK, Clock

VMOPTIONS = "mw.exe.vmoptions"
MARKER = "unclefarmer-agent.jar"
# Lines an older build added (MW Farmer, before the rename): replaced on install and removed on
# uninstall, so the game never loads two copies of the agent.
LEGACY = ("mwfarmer-agent.jar",)
# The agent version this copy ships (StateServer.VERSION in agent/src; a test keeps them equal).
# A running game whose agent answers an older one loaded it before this copy was installed.
AGENT_VERSION = 94
MOST_PROCESSES = 1 << 20    # the most processes running_games lists
LONGEST_PATH = 32768        # the longest path Windows gives a file (a program's image name can be that long)
STALE_TEMP = 3600.0         # seconds after which a temporary file next to the game's options is a leftover
_LINE_END = re.compile(r"\r\n|\r|\n")      # str.splitlines() also cuts at \x0b, \x0c, \x1c-\x1e, \x85, \u2028: not the game's lines
CLOSE_WAIT = 20.0       # seconds a game gets to close through its own close button before it is ended


class AgentFileMissing(OSError):
    """install() refused: the agent's jar isn't there, so a line pointing at it would stop the game's Java
    from starting at all."""


def _ours(line: str) -> bool:
    return MARKER in line or any(m in line for m in LEGACY)


def _same_path(a: str, b: str) -> bool:
    """The same folder or file whatever the letter case, the 8.3 short names, the end slash or the
    ".." in how each is written (the launcher passes the short form, a copy started another way the long one)."""
    def norm(path: str) -> str:
        path = path.strip().strip('"')
        path = path.rstrip("\\/") if len(path) > 3 else path
        try:
            return os.path.normcase(os.path.realpath(path))
        except (OSError, ValueError):
            return os.path.normcase(os.path.abspath(path))
    return norm(a) == norm(b)


def same_folder(a: str, b: str) -> bool:
    return _same_path(a, b)


def _is_this_copys_line(line: str) -> bool:
    """Our -javaagent line for THIS copy's agent, however its two paths are written."""
    text = line.strip()
    if text == agent_line():
        return True
    if not text.startswith("-javaagent:"):
        return False
    body = text[len("-javaagent:"):]
    at = body.lower().find(".jar=")
    if at < 0:
        return False
    return _same_path(body[:at + 4], paths.AGENT_JAR) and _same_path(body[at + 5:], paths.AGENT_RUN)


def agent_line() -> str:
    return "-javaagent:%s=%s" % (paths.AGENT_JAR, paths.AGENT_RUN)


def is_game_folder(folder: str | None) -> bool:
    return bool(folder) and os.path.isfile(os.path.join(folder or "", "mw.exe"))


def running_game_folder() -> str:
    """The running game to offer in Settings: the one that has this copy's agent installed, else the
    first one; "" when none runs. With two copies of the game open, the first in the process list
    was an arbitrary one."""
    found = running_game_folders()
    return next((folder for folder in found if status(folder) == "installed"), found[0] if found else "")


def running_game_folders() -> list[str]:
    """Folders of every running mw.exe (so the user rarely has to browse)."""
    out: list[str] = []
    for _pid, folder in running_games():
        if folder not in out:
            out.append(folder)
    return out


def running_games() -> list[tuple[int, str]]:
    """(pid, folder) of every running mw.exe. The game's Java runs inside mw.exe, so the pid is
    also the one its agent writes in agent.<pid>.port."""
    out: list[tuple[int, str]] = []
    psapi, kernel = ctypes.windll.psapi, ctypes.windll.kernel32
    room = 4096
    while True:         # EnumProcesses cuts its list at the room it is given, without saying so
        pids = (wt.DWORD * room)()
        got = wt.DWORD()
        if not psapi.EnumProcesses(ctypes.byref(pids), ctypes.sizeof(pids), ctypes.byref(got)):
            return out
        count = got.value // ctypes.sizeof(wt.DWORD)
        if count < room or room >= MOST_PROCESSES:
            break
        room *= 4
    for pid in pids[:count]:
        h = kernel.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            continue
        try:
            buf = ctypes.create_unicode_buffer(LONGEST_PATH)
            size = wt.DWORD(LONGEST_PATH)
            if kernel.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                if os.path.basename(buf.value).lower() == "mw.exe":
                    out.append((int(pid), os.path.dirname(buf.value)))
        finally:
            kernel.CloseHandle(h)
    return out


def unlinked_games() -> list[tuple[int, str]]:
    """(pid, folder) of the running games that no agent of this copy answers for."""
    from . import link                  # (link reads the settings: not at the top of this module)
    linked = {pid for _port, pid, _secret in link.agents()}
    return [(pid, folder) for pid, folder in running_games() if pid not in linked]


def _agent_version(pid: int) -> int:
    """The version the game's agent answers; 0 when it doesn't answer."""
    from .link import AgentError, AgentLink     # link reads settings; this module stays light
    try:
        with AgentLink(pid=pid, timeout=3) as a:
            return int(a.send("version").split()[1])
    except (AgentError, OSError, ValueError, IndexError):
        return 0


def stale_games(folder: str | None = None) -> list[tuple[int, int]]:
    """(pid, agent version) of every running game without this copy's agent loaded: version 0 for
    one with no agent at all (started before the install, or after a tool removed the line), an
    older number for one that loaded an older Uncle Farmer's agent. With a folder, only the games
    running from that folder: an install writes the line there alone, so a game of another copy of
    Mist World could never be set right by it."""
    from .link import agents
    loaded = {pid for _port, pid, _secret in agents()}
    games = [pid for pid, where in running_games() if not folder or same_folder(where, folder)]
    asked = [pid for pid in games if pid in loaded]
    versions: dict[int, int] = {pid: 0 for pid in games}
    if asked:       # together: a game that answers badly takes seconds, and one after another they add up
        with ThreadPoolExecutor(max_workers=min(len(asked), 8)) as pool:
            versions.update(zip(asked, pool.map(_agent_version, asked)))
    return [(pid, versions[pid]) for pid in games if versions[pid] < AGENT_VERSION]


def _alive(pid: int) -> bool:
    from .link import _alive  # pyright: ignore[reportPrivateUsage]
    return _alive(pid)


def _end(pid: int) -> None:
    """End the game's process (one that didn't close through its own close button)."""
    kernel = ctypes.windll.kernel32
    h = kernel.OpenProcess(0x0001, False, pid)      # PROCESS_TERMINATE
    if h:
        try:
            kernel.TerminateProcess(h, 1)
        finally:
            kernel.CloseHandle(h)


def _ask_to_close(pid: int) -> bool:
    """The game closes as its window's close button does (agent 15's closegame). False when its
    agent can't be asked."""
    from .link import AgentError, AgentLink
    try:
        with AgentLink(pid=pid, timeout=3) as a:
            a.send("arm")
            return a.send("closegame") == "closing"
    except (AgentError, OSError, ValueError):       # (ValueError: an answer that isn't text)
        return False


def close_games(pids: list[int], wait: float = CLOSE_WAIT, clock: Clock = CLOCK,
                alive: Callable[[int], bool] = _alive, *, force: bool = False) -> list[int]:
    """Close every game in pids: through its own close button where its agent answers, then
    whatever is still open after `wait` seconds (or has no agent to ask) is ended. Returns the
    pids still running after that. With force, end the processes without asking the game agent."""
    asked = [] if force else [pid for pid in pids if alive(pid) and _ask_to_close(pid)]
    for pid in pids:
        if pid not in asked and alive(pid):
            _end(pid)
    until = clock.time() + wait
    while any(alive(pid) for pid in asked) and clock.time() < until:
        clock.sleep(0.5)
    for pid in asked:
        if alive(pid):
            _end(pid)
    left = [pid for pid in pids if alive(pid)]
    until = clock.time() + 5.0              # an ended process lets go of its files a moment later
    while left and clock.time() < until:
        clock.sleep(0.25)
        left = [pid for pid in left if alive(pid)]
    return left


class OptionsError(OSError):
    """The game's options file can't be edited safely (it isn't a plain text file)."""


def _read_lines(folder: str) -> tuple[str, list[str], str]:
    path = os.path.join(folder, VMOPTIONS)
    if not os.path.exists(path):
        return path, [], "\r\n"
    with open(path, "rb") as f:
        raw = f.read()
    if raw and not raw.strip(b"\x00"):
        raw = b""       # a file a power cut left filled with zeros holds no option: it is written afresh
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in raw:
        # UTF-16: read as UTF-8 it is full of holes, and a line added in UTF-8 would ruin the rest
        raise OptionsError("%s is not a plain text file (UTF-16?), so Uncle Farmer leaves it alone" % path)
    newline = "\r\n" if b"\r\n" in raw or not raw else "\n"
    # surrogateescape: a byte that isn't UTF-8 (a setting in the Windows code page) comes back as it was
    text = raw.decode("utf-8", errors="surrogateescape")
    return path, [l for l in _LINE_END.split(text) if l.strip()], newline


def status(folder: str | None) -> str:
    """'installed', 'other' (an older Uncle Farmer path), 'missing', 'nogame', or 'unreadable' (the
    game's options file is held by another program, or isn't a text file we can edit)."""
    if not is_game_folder(folder):
        return "nogame"
    try:
        _path, lines, _nl = _read_lines(folder or "")
    except OSError:
        return "unreadable"
    ours = [l for l in lines if _ours(l)]
    if not ours:
        return "missing"
    return "installed" if any(_is_this_copys_line(l) for l in ours) else "other"


FOLDER_FILE = "game_folder.txt"     # the agent writes the folder of the game it runs in here


def agent_folder() -> str:
    """The game folder the agent last ran in (agent/run/game_folder.txt, written as the game
    starts), or ""."""
    try:
        with open(os.path.join(paths.AGENT_RUN, FOLDER_FILE), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def folder_of(pid: int | None, fallback: str = "") -> str:
    """The folder of the game running as pid (agent 48 writes agent.<pid>.folder as it starts),
    else fallback (the settings' game folder). Several copies of the game can run at once, and a
    character's phrases and key settings are in the copy it runs from."""
    if pid is None:
        return fallback
    try:
        with open(os.path.join(paths.AGENT_RUN, "agent.%d.folder" % int(pid)), encoding="utf-8") as f:
            folder = f.read().strip()
    except (OSError, TypeError, ValueError):
        return fallback
    return folder if is_game_folder(folder) else fallback


def find_installed(remembered: str | None = "") -> str | None:
    """The game folder our agent is installed in: the remembered one while it still is, else a
    running game's, else the one the agent last ran in. None when there is none. The setting can
    be empty while the agent is in the game (the line was added by hand, or Settings was saved with
    the box left empty): asking to install it at every start then was wrong, and without the
    folder the game's key settings and texts weren't read either."""
    if remembered and status(remembered) == "installed":
        return remembered
    for folder in running_game_folders() + [agent_folder()]:
        if folder and status(folder) == "installed":
            return folder
    return None


def _write_vmoptions(path: str, text: str) -> None:
    """The game's options file replaced atomically (jsonio.save_text): written in full to a temporary
    file beside it and flushed to the disk first, so a full disk or a crash leaves the old file
    whole - opening it with "w" emptied it before the new lines were safely written, and a game
    whose options file is cut short doesn't start. Line ends as given (newline=""), and the bytes
    _read_lines couldn't read as UTF-8 go back as they were (errors="surrogateescape")."""
    jsonio.save_text(path, text, newline="", errors="surrogateescape")


def _copy_backup(path: str, backup: str) -> None:
    """The player's own options file, copied once as the backup - whole or not at all: a copy cut
    short by a full disk would stand as the backup for good (it is only made when there is none)."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(backup) or ".", prefix=os.path.basename(backup) + ".", suffix=".tmp")
    os.close(fd)
    try:
        shutil.copyfile(path, tmp)
        os.replace(tmp, backup)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _clear_leftovers(path: str) -> None:
    """Temporary files an earlier write of the options file or its backup left beside it (the
    program was ended, or the power cut, between making the file and replacing the target). Only
    the old ones: a file made a moment ago may still be being written."""
    folder, name = os.path.split(path)
    try:
        names = os.listdir(folder or ".")
    except OSError:
        return
    for leftover in names:
        if leftover.startswith(name + ".") and leftover.endswith(".tmp"):
            full = os.path.join(folder, leftover)
            try:
                if time.time() - os.path.getmtime(full) > STALE_TEMP:
                    os.unlink(full)
            except OSError:
                pass


def _check_writable(path: str) -> None:
    """Say at once that the options file is read-only, with the file's name: writing finds out only
    after the system's access errors have been tried again for most of a second."""
    if os.path.exists(path) and not os.access(path, os.W_OK):
        raise PermissionError(errno.EACCES, "the file is read-only", path)


def install(folder: str) -> None:
    """Add (or replace) our line. AgentFileMissing, before anything is written, when the agent's jar isn't
    there: the game's Java refuses to start with a -javaagent that points at nothing."""
    if not os.path.isfile(paths.AGENT_JAR):
        raise AgentFileMissing("the agent file is missing: %s" % paths.AGENT_JAR)
    if not is_game_folder(folder):
        raise FileNotFoundError(errno.ENOENT, "Mist World's mw.exe isn't in this folder", folder)
    path, lines, nl = _read_lines(folder)
    _check_writable(path)
    os.makedirs(paths.AGENT_RUN, exist_ok=True)     # before the line is written: a failure here leaves the game as it was
    _clear_leftovers(path)
    backup = path + ".bak-unclefarmer"
    if os.path.exists(path) and not os.path.exists(backup):
        _copy_backup(path, backup)
    lines = [l for l in lines if not _ours(l)] + [agent_line()]
    _write_vmoptions(path, nl.join(lines) + nl)


def uninstall(folder: str) -> None:
    path, lines, nl = _read_lines(folder)
    if not os.path.exists(path):
        return
    _check_writable(path)
    _clear_leftovers(path)
    _write_vmoptions(path, nl.join(l for l in lines if not _ours(l)) + nl)
