"""Players' names by their game id, kept from one session to the next, for the Chat window to show.

A private message we send carries only the other player's id. The agent knows the names the game
has shown since it was opened (chat, private messages, players in sight); for anyone else the
conversation showed a number. What the agent learns is kept here: the id, the name, the server and
the day, in profiles/_player_names.json. No message, no place, nothing of what a player did.

A name kept here is only ever SHOWN. It never decides who a message goes to, nor who is trusted: a
player can change name and another take the old one, and the file would not know. The last player
seen with a name is the only one who keeps it.

The file stays on this PC: Help, Prepare a report leaves out the private _*.json files (report.NEVER).
"""

from __future__ import annotations

import atexit
import datetime
import os
import threading
import time
from collections.abc import Iterable
from typing import Any

from . import jsonio, paths
from .errors import TESTING_ENV

FILE = "_player_names.json"
FORMAT = 1
MOST = 10_000               # names kept for one server: past it, those not seen for longest go
SAVE_EVERY = 300.0          # seconds between saves while there is something new
RETRY_EVERY = 60.0          # seconds before a file that couldn't be read is tried again


class Store:
    """The names in memory, and the file they come from. Used from every game's chat thread and
    from the window."""

    def __init__(self) -> None:
        self.lock = threading.Lock()                           # the names; never held while a file is read or written
        self.loading = threading.Lock()                        # one reading of the file at a time
        self.saving = threading.Lock()                         # one save at a time
        self.names: dict[str, dict[int, tuple[str, str]]] = {}  # server -> id -> (name, the day last seen)
        self.owners: dict[str, dict[str, int]] = {}             # server -> name -> id
        self.early: list[tuple[str, int, str, str]] = []        # noted while the file couldn't be read
        self.loaded = False
        self.locked_out = False                                 # a newer bot's file: never written over
        self.dirty = False
        self.saved_at = time.monotonic()
        self.retry_at = 0.0

    def path(self) -> str:
        return os.path.join(paths.PROFILES, FILE)

    # ------------------------------------------------------------ under the lock
    def _put(self, server: str, pid: int, name: str, day: str) -> None:
        names, owners = self.names.setdefault(server, {}), self.owners.setdefault(server, {})
        old = names.get(pid)
        if old == (name, day):
            return
        if old is not None and owners.get(old[0]) == pid:
            del owners[old[0]]
        before = owners.get(name)
        if before is not None and before != pid:
            names.pop(before, None)          # the name is someone else's now
        names[pid] = (name, day)
        owners[name] = pid
        self.dirty = True

    def _take(self, servers: object) -> None:
        """The file's rows; one that isn't as we write it (edited by hand) is left out."""
        if not jsonio.is_object(servers):
            return
        for server, rows in servers.items():
            if not jsonio.is_object(rows):
                continue
            for key, row in rows.items():
                if (key.isdecimal() and jsonio.is_array(row) and len(row) == 2
                        and isinstance(row[0], str) and row[0] and isinstance(row[1], str)):
                    self._put(server, int(key), row[0], row[1])

    def _trim(self) -> None:
        for server, names in self.names.items():
            over = len(names) - MOST
            if over > 0:
                for pid in sorted(names, key=lambda p: names[p][1])[:over]:
                    del self.owners[server][names.pop(pid)[0]]

    # ------------------------------------------------------------ for the others
    def load(self) -> bool:
        """The file read, once. False while it can't be: nothing is then written over it. A file
        another program holds is waited for most of a second: never from the window's thread."""
        with self.loading:
            if self.loaded:
                return True
            if time.monotonic() < self.retry_at:
                return False
            path = self.path()
            try:
                got = jsonio.read(path, None)
            except OSError:
                self.retry_at = time.monotonic() + RETRY_EVERY
                return False
            except ValueError:
                jsonio.copy_aside(path)          # not JSON: kept aside, a fresh file begun
                got = None
            if got and not (jsonio.is_object(got) and (jsonio.is_object(got.get("servers"))
                                                       or isinstance(got.get("format"), int) and got["format"] > FORMAT)):
                jsonio.copy_aside(path)          # JSON, but not our table (a list, an object with no servers): kept
                got = None                       # aside before the first save writes over it
            with self.lock:
                if jsonio.is_object(got):
                    made = got.get("format")
                    if isinstance(made, int) and made > FORMAT:
                        self.locked_out = True
                    else:
                        self._take(got.get("servers"))
                self.dirty = False
                for server, pid, name, day in self.early:
                    self._put(server, pid, name, day)
                self.early = []
                self.loaded = True
            return True

    def name_of(self, server: str, pid: int) -> str:
        """The last name seen for this id on this server, "" when there is none (or the file isn't
        read yet: this never reads it, the window asks)."""
        if not server or pid <= 0:
            return ""
        with self.lock:
            return self.names.get(server, {}).get(pid, ("", ""))[0]

    def note(self, server: str, rows: Iterable[tuple[int, str]]) -> None:
        """Names the game has just shown on this server, the oldest first."""
        if not server:
            return                           # an id without its server could be anyone's
        day = datetime.date.today().isoformat()
        self.load()
        with self.lock:
            for pid, name in rows:
                if self.loaded:
                    self._put(server, pid, name, day)
                else:
                    self.early.append((server, pid, name, day))

    def save_if_due(self) -> None:
        if (self.dirty or self.early) and time.monotonic() - self.saved_at >= SAVE_EVERY:
            self.save()

    def save(self) -> None:
        """Write what is new. A save that fails is tried again in SAVE_EVERY."""
        with self.saving:
            self.saved_at = time.monotonic()
            if not self.load():
                return
            with self.lock:
                if not self.dirty or self.locked_out:
                    return
                self._trim()
                data: dict[str, Any] = {
                    "format": FORMAT,
                    "about": "Players' names by game id, as last seen on this PC, so Chat can show a name instead of "
                             "a number. No messages. Nothing is sent. Delete it while Uncle Farmer is closed to "
                             "forget them.",
                    "servers": {server: {str(pid): [name, day] for pid, (name, day) in names.items()}
                                for server, names in self.names.items()}}
                self.dirty = False
            try:
                jsonio.save(self.path(), data, indent=0)
            except OSError:
                with self.lock:
                    self.dirty = True


store = Store()


def load() -> bool:
    return store.load()


def name_of(server: str, pid: int) -> str:
    return store.name_of(server, pid)


def note(server: str, rows: Iterable[tuple[int, str]]) -> None:
    store.note(server, rows)


def save_if_due() -> None:
    store.save_if_due()


def _at_exit() -> None:
    if not os.environ.get(TESTING_ENV):      # (the tests' names are their own, in their own folders)
        store.save()


atexit.register(_at_exit)
