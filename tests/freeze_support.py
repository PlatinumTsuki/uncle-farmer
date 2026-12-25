"""Shared pieces of the freeze tests (test_freeze_files.py, test_freeze_windows.py): files written the
ways a player's files come (a byte order mark from Notepad, Windows line ends, keys a newer version
wrote), and the comparison that says what a load and a save may change.

The freeze tests pin how every file of the app is read and written, so that work on the engine or the
windows can't lose or change what a player has saved without a test saying so. A test that fails here
is not necessarily wrong: it says a format changed. Change the test in the same commit as the code, and
say why in the commit."""

from __future__ import annotations

import json
import os
from typing import Any, cast

BOM = b"\xef\xbb\xbf"


def put(path: str, content: object, *, bom: bool = False, crlf: bool = False, indent: int | None = 2) -> bytes:
    """Write JSON (or the text given) to path the way a player's tools do: with a byte order mark
    (Notepad), with Windows line ends (any editor on Windows), indented or on one line. The bytes written."""
    text = content if isinstance(content, str) else json.dumps(content, indent=indent, ensure_ascii=False)
    if crlf:
        text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    data = text.encode("utf-8")
    if bom:
        data = BOM + data
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return data


def raw(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def parsed(path: str) -> Any:
    """The file's JSON, read as the app reads a file a player may have saved in Notepad."""
    return json.loads(raw(path).decode("utf-8-sig"))


def differences(before: object, after: object, where: str = "") -> list[str]:
    """What of `before` is not in `after`, one line each: a key that is gone, a value that is not the
    same, a list that is not equal. `after` may hold more (a key gained, in an object at any depth, one
    in a list of objects too); objects are compared key by key all the way down, a list of the same length
    entry by entry, any other list as a whole."""
    if isinstance(before, dict) and isinstance(after, dict):
        out: list[str] = []
        for key, value in before.items():                                    # pyright: ignore[reportUnknownVariableType]
            if key not in after:
                out.append("%s%s: gone" % (where, key))
            else:
                out += differences(value, after[key], "%s%s." % (where, key))  # pyright: ignore[reportUnknownArgumentType]
        return out
    if isinstance(before, list) and isinstance(after, list):
        old, new = cast(list[Any], before), cast(list[Any], after)
        if len(old) == len(new) and any(isinstance(x, dict) for x in old):
            out = []
            for i, (b, a) in enumerate(zip(old, new)):
                out += differences(b, a, "%s%d." % (where, i))
            return out
    return [] if before == after else ["%s: %r became %r" % (where.rstrip("."), before, after)]


def gained(before: dict[str, Any], after: dict[str, Any]) -> set[str]:
    """The top-level keys `after` has and `before` hasn't."""
    return set(after) - set(before)


def key_order(table: dict[str, Any], among: set[str] | None = None) -> list[str]:
    """The keys in the order the file lists them (only those in `among`, when given)."""
    return [k for k in table if among is None or k in among]
