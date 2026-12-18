"""Reading the files the program ships in its data folder (data/*.json), the same way everywhere.

A file that is missing, can't be read, isn't JSON, or holds something else than it should (a list
where an object goes) is one case with one answer, whichever module reads it:

  - read() raises DataFileError, a ValueError whose text names the file and says what is wrong in
    plain words. For a file the program can't do without (atlas.json: every map).
  - read_or() carries on without the file, with the value the caller gives, and says so once in the
    log. For a file whose loss only takes a feature away (patrol loops, the dungeon list...). Never
    in silence: a player who finds the dungeon list empty has nothing else to tell why.

Both read as the shipped files are written, with or without the byte order mark an editor may add.
A file that is missing is no fault where absent_ok says a folder may not have it (a test's folder,
a copy of the data without its optional files): read_or() gives the fallback without a word."""

from __future__ import annotations

import os
import threading
from typing import Any, cast

from . import applog, jsonio, paths


class DataFileError(ValueError):
    """A shipped data file that can't be used. str() says which, and why."""


_said: set[tuple[str, str]] = set()
_said_lock = threading.Lock()


def forget() -> None:
    """Say again what is wrong with a file the next time it is met (tests)."""
    with _said_lock:
        _said.clear()


def _kind_word(kind: type) -> str:
    return "an object" if kind is dict else "a list"


def read(name: str, kind: type[dict[str, Any]] | type[list[Any]] = dict) -> Any:
    """data/<name> as the JSON it holds, which must be an object (kind dict) or a list (kind list).
    DataFileError for anything else; a missing file is its __cause__ FileNotFoundError."""
    path = os.path.join(paths.DATA, name)
    try:
        got: Any = jsonio.read(path)
    except FileNotFoundError as e:
        raise DataFileError("data/%s is missing: reinstall or update Uncle Farmer" % name) from e
    except OSError as e:
        raise DataFileError("data/%s can't be read: %s" % (name, e)) from e
    except ValueError as e:
        raise DataFileError("data/%s is broken (%s): reinstall or update Uncle Farmer" % (name, e)) from e
    if not isinstance(got, kind):
        raise DataFileError("data/%s should hold %s: reinstall or update Uncle Farmer" % (name, _kind_word(kind)))
    return cast(Any, got)


def read_or(name: str, kind: type[dict[str, Any]] | type[list[Any]], fallback: Any, absent_ok: bool = False) -> Any:
    """read(), or the fallback with one line in the log (once for the same fault) when the file
    can't be used. absent_ok: a file that isn't there gives the fallback quietly."""
    try:
        return read(name, kind)
    except DataFileError as e:
        if absent_ok and isinstance(e.__cause__, FileNotFoundError):
            return fallback
        with _said_lock:
            first = (name, str(e)) not in _said
            _said.add((name, str(e)))
        if first:
            applog.write("%s - carrying on without it" % e, "WARNING")
        return fallback
