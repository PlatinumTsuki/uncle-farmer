"""Files the app writes again from its own model keep what this version doesn't understand.

A schedule, a chain row, the transfer's settings, a line of the market list: each is read into
the keys this version knows and written back from them. Left like that, a key a newer version
(or the other interface, when two share a file) put in the file is gone with the next save of an
older one. The rule for these files is the opposite: whatever the file holds that this version can't
use is kept as it is, and written back with the rest.

  - unknown(): the keys of an object that aren't in a list of known ones, in the file's order.
  - carry(): a row as it goes into the file: its known keys, then every key it doesn't know - the ones
    the row holds, and the ones the file holds now for the same row (the file's value wins: this
    version never edits what it doesn't know, so the file's is the latest).
  - on_file(): what the file holds now, read again right before it is written (under jsonio.lock_for),
    so that what another writer put there in the meantime is what is kept.
  - weave(): the rows this version holds, with the rows it can't use put back where they were (right
    after the row that came before them, which goes where that row goes).
  - notes_kept(): for a file of plain lines the player edits as a list, the notes in it (comments, blank lines)
    put back where they were when the list is saved.
  - format_of(): the file's own format number, never lowered by a version that knows an older one.
  - write(): the file written whole and atomically, whatever a kept value holds.

Nothing here refuses to write: a file that can't be read just now is written from what this version
holds (and the log says so), a broken file or one of another shape is copied aside first (.corrupt, once
for the same content) and written again. The order of the keys: the ones a version writes first, in its own
order, then the others in the file's order, so a file this version wrote is the same bytes when it is saved
again, and one a newer version wrote changes its order at most once.
"""

from __future__ import annotations

import difflib
import filecmp
import os
import time
from collections.abc import Callable, Collection, Hashable, Mapping, Sequence
from typing import Any

from . import applog, jsonio as json

_ABSENT: Any = object()
# A file that is read to keep what is in it is waited for a little longer than jsonio waits for a file in use: a
# write that goes on without reading it loses what a newer version put there. Seconds, after jsonio's own waits.
LONGER_WAITS = (0.5, 1.0)


def patiently(action: Callable[[], Any]) -> Any:
    """action() - the read of a file about to be written - tried again after LONGER_WAITS while it fails with an
    error that passes by itself (a file an antivirus, a backup or the indexer holds for a moment: jsonio.REPLACE_BUSY,
    access denied too). Any other error, or the same one at the end, is raised."""
    for wait in LONGER_WAITS:
        try:
            return action()
        except OSError as e:
            if not json.busy(e, json.REPLACE_BUSY):
                raise
        time.sleep(wait)
    return action()


def unknown(raw: object, known: Collection[str]) -> dict[str, Any]:
    """The entries of a JSON object whose keys aren't in known, in the object's order; {} for anything
    that isn't an object."""
    if not json.is_object(raw):
        return {}
    return {k: v for k, v in raw.items() if k not in known}


def carry(row: Mapping[str, Any], old: object, known: Collection[str]) -> dict[str, Any]:
    """row as it is written: the keys of row that are in known (in row's order), then the others - row's
    own, and those of old (the file's object for the same row, or anything else when there is none), whose
    value wins where both have the key."""
    out = {k: v for k, v in row.items() if k in known}
    out.update(unknown(row, known))
    out.update(unknown(old, known))
    return out


def format_of(old: object, ours: int = 1) -> int:
    """The format number the file holds (a whole number from 1 up), else ours. A file a newer version wrote
    keeps its number: an older version writing it again must not make it look old to the one that wrote it."""
    value = old.get("format") if json.is_object(old) else None
    if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
        return value
    return ours


def aside(path: str) -> None:
    """A copy of a file this version can't carry over, next to it as .corrupt, before it is written again.
    Not made again when the newest copy already is that file (the one a start made, say)."""
    newest = _newest_copy(path)
    if newest is not None:
        try:
            if filecmp.cmp(path, newest, shallow=False):
                return
        except OSError:
            pass
    target = json.copy_aside(path)
    applog.write("%s can't be carried over as it is: a copy is kept as %s" % (path, target or "(no copy could be made)"),
                 "WARNING")


def _newest_copy(path: str) -> str | None:
    """The copy jsonio.copy_aside made last: <name>.corrupt, or the highest <name>.corrupt.N; None when
    there is none."""
    last = path + ".corrupt"
    if not os.path.exists(last):
        return None
    n = 2
    while os.path.exists("%s.corrupt.%d" % (path, n)):
        last = "%s.corrupt.%d" % (path, n)
        n += 1
    return last


def on_file(path: str, lists: Collection[str] = ()) -> dict[str, Any] | None:
    """The JSON object the file holds now, to take what it holds that this version doesn't know; call it
    under jsonio.lock_for(path), right before writing. A file another program holds for a moment is waited for
    (patiently). None when there is nothing to take: no file, one that
    can't be read just now (said in the log: the writer goes on from what it holds), or one that is broken, holds
    something else than an object, or has one of `lists` as something else than a list - those are copied
    aside first (aside()), as the writer is about to replace them."""
    try:
        got: object = patiently(lambda: json.read(path, _ABSENT))
    except ValueError:
        aside(path)
        return None
    except OSError as e:
        applog.write("%s can't be read to keep what is in it (%s): it is written from what is held" % (path, e),
                     "WARNING")
        return None
    if got is _ABSENT:
        return None
    if not json.is_object(got):
        aside(path)
        return None
    for key in lists:
        if got.get(key) is not None and not json.is_array(got[key]):
            aside(path)
            return None
    return got


def homes(rows: Sequence[Any], ident: Callable[[Any], Hashable | None]) -> Callable[[Any], int | None]:
    """For weave() (one use each): where in rows the row with the same identity as the one it is given is - the
    first time it is asked for an identity the first row that has it, the second time the second, as the rows
    with the same identity come in the file; None when no row is left for it, or the identity is None (a row
    that has none)."""
    at: dict[Hashable, list[int]] = {}
    for i, row in enumerate(rows):
        key = _identity(ident, row)
        if key is not None:
            at.setdefault(key, []).append(i)
    asked: dict[Hashable, int] = {}

    def home(old: Any) -> int | None:
        key = _identity(ident, old)
        if key is None:
            return None
        n = asked.get(key, 0)
        asked[key] = n + 1
        spots = at.get(key, [])
        return spots[n] if n < len(spots) else None
    return home


def _identity(ident: Callable[[Any], Hashable | None], row: Any) -> Hashable | None:
    try:
        return ident(row)
    except (KeyError, TypeError, AttributeError, ValueError):
        return None


def weave(rows: Sequence[Any], old: object, usable: Callable[[Any], bool], home: Callable[[Any], int | None]) -> list[Any]:
    """rows (what this version holds, as it writes them), with every row of `old` (the file's list) that it
    can't use put back: each one just after the closest row before it in `old` that this version can use
    and still holds (home() says where that is in rows), in `old`'s order; ahead of everything when there is
    none. A list that isn't one has nothing to put back. A row `old` can't use that is also one of rows (the
    same, as written) is not put back: it is already there."""
    base = list(rows)
    if not json.is_array(old):
        return base
    first: list[Any] = []
    after: dict[int, list[Any]] = {}
    anchor: int | None = None
    for item in old:
        if _usable(usable, item):
            at = _home(home, item)
            if at is not None:
                anchor = at
            continue
        if any(item == r for r in base):
            continue
        if anchor is None:
            first.append(item)
        else:
            after.setdefault(anchor, []).append(item)
    out: list[Any] = list(first)
    for i, row in enumerate(base):
        out.append(row)
        out += after.get(i, [])
    return out


def _usable(usable: Callable[[Any], bool], item: Any) -> bool:
    try:
        return bool(usable(item))
    except (KeyError, TypeError, AttributeError, ValueError):
        return False


def _home(home: Callable[[Any], int | None], item: Any) -> int | None:
    try:
        return home(item)
    except (KeyError, TypeError, AttributeError, ValueError):
        return None


def notes_kept(old: Sequence[str], lines: Sequence[str], is_note: Callable[[str], bool]) -> list[str]:
    """For a file of plain lines the player edits as a list (the reply lines), with notes of their own in it
    (a blank line, a # comment): `lines` - the list as edited, without the notes - written back with the notes of
    `old` (the file's lines now) where they were. A note stays in front of the line it was in front of; when
    that line is gone, in front of the next one that is still there (or at the end), and an edited line is the
    same line (the lines are matched as a diff does, in order). `lines` as they are when the file holds no note."""
    kept = [line.strip() for line in old if not is_note(line)]
    paired: dict[int, int] = {}                  # the place in `lines` of each line of `kept` that is still there
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, kept, list(lines), autojunk=False).get_opcodes():
        if tag in ("equal", "replace"):
            for n in range(min(i2 - i1, j2 - j1)):
                paired[i1 + n] = j1 + n
    ahead: dict[int, list[str]] = {}             # the notes in front of each line of `lines`
    waiting: list[str] = []
    seen = 0
    for line in old:
        if is_note(line):
            waiting.append(line)
            continue
        if seen in paired:
            ahead.setdefault(paired[seen], []).extend(waiting)
            waiting = []
        seen += 1
    out: list[str] = []
    for j, line in enumerate(lines):
        out += ahead.get(j, [])
        out.append(line)
    return out + waiting


def match(keys: Sequence[str], old: Sequence[str], loose: Callable[[str, str], bool] | None = None) -> list[int | None]:
    """For each of keys, the position in old of the one it stands for, each of old once: by the same text
    first, then by loose() for those left (the key an older version wrote for the same thing). None when
    there is none."""
    out: list[int | None] = [None] * len(keys)
    taken: set[int] = set()
    for i, key in enumerate(keys):
        for j, other in enumerate(old):
            if j not in taken and other == key:
                out[i] = j
                taken.add(j)
                break
    if loose is not None:
        for i, key in enumerate(keys):
            if out[i] is not None:
                continue
            for j, other in enumerate(old):
                if j not in taken and _alike(loose, key, other):
                    out[i] = j
                    taken.add(j)
                    break
    return out


def _alike(loose: Callable[[str, str], bool], key: str, other: str) -> bool:
    try:
        return bool(loose(key, other))
    except (AttributeError, TypeError, ValueError):       # (a key that isn't text: nothing to match it with)
        return False


def write(path: str, body: object, indent: int | None = 2) -> None:
    """body as JSON into path atomically (json.save). A text in it that UTF-8 can't write (a lone surrogate
    a file's \\ud800 escape gave: a kept value comes from files nobody checked) is written as ? instead of
    stopping every later save."""
    text = json.dumps(body, indent=indent)
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        text = json.dumps(_encodable(body), indent=indent)
    json.save_text(path, text)


def _encodable(value: Any) -> Any:
    if isinstance(value, str):
        return value.encode("utf-8", "replace").decode("utf-8")
    if isinstance(value, dict):
        return {_encodable(k): _encodable(v) for k, v in value.items()}      # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, (list, tuple)):
        return [_encodable(v) for v in value]                                 # pyright: ignore[reportUnknownVariableType]
    return value
