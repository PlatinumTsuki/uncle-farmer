"""Where each unfinished run was, so it can carry on from there.

A plan or script keeps its place - the line it is on, the turn of each loop, what the current farm
has already done, the run's minutes and kills, its own `set` values - in profiles/_interrupted_runs.json,
one row per character, every SAVE_EVERY seconds while it runs.

The row stays when the run didn't end: the game was lost (it closed, froze or logged our character
out for good), or Uncle Farmer was closed under it (by the player, an update or the computer
restarting). Then the next start of Uncle Farmer offers to carry on, the same game day only (the
drop time starts again at 00:00 GMT). A run that ended by itself, one stopped with Stop, and one
that failed some other way (a script error, a bug) take their row away: carrying those on would
only repeat what ended them.

A row is only taken up by the same plan or script, unchanged: script.Runner skips straight to the
saved line, still reading the lines on the way that set how the run ends (stop_when, keep_drop...).

A row saved once the script's own lines are over - while its on_stop block runs, or on the way to the
end place that follows it - carries one more key, ON_STOP: why the lines ended (the end, or a Stop
rule, with what the end of the run needs of it), whether the run had farmed, the last line the
script's own lines reached and where on_stop is. Such a row's own "path" says the script's lines are
all done, so a version that knows nothing of the key skips them and runs on_stop from its start.
A run carried on from one runs what is left of on_stop and ends the way the script ended: it never
runs the script's own lines again (on_stop_cause).

A row also keeps the bag the run began with ("bag_start", by item number: what only_this_run leaves
alone), so that a run carried on is the same run: what its first part picked up is still its own.
A row saved once the script's own lines are over carries it too.
"""

from __future__ import annotations

import hashlib
import os
import threading
from collections.abc import Mapping
from typing import Any, cast

from .. import daily, jsonio, paths

FILE = "_interrupted_runs.json"     # in the profiles folder
SAVE_EVERY = 20.0                   # seconds between two saves of a run's place
COUNTDOWN = 10                      # seconds the offer to carry on waits before it does
RESTARTS = "_game_restarts.json"    # in the profiles folder: how often each character's game was opened again
RESTARTS_MOST = 3                   # ... at most this many times a game day: a game that keeps failing is left
SCRIPT_RESTARTS = "_script_restarts.json"   # in the profiles folder: the restart_game lines of the game day
SCRIPT_RESTARTS_DEFAULT, SCRIPT_RESTARTS_MOST = 3, 5    # restart_game's max: by default, and the most it takes
# Lines that only set how the run goes or ends: run again on the way to the saved line, since
# skipping them would lose a time limit, the end place or the drop time kept.
KEPT = frozenset({"stop_when", "end_at", "keep_drop", "keep_level", "triggers", "sound_watch", "sound_mute",
                  "login"})
OPENS = frozenset({"repeat", "while", "if", "call"})   # lines with a block of their own to go into
ON_STOP = "on_stop"                 # the key of a row saved once the script's own lines are over (on_stop_cause)
STOP_FLAGS = ("final", "stay", "asked", "plan_rule", "normal_end")   # what a Stopped says of how the run ends (botparts.base)
ON_PURPOSE = "on_purpose"           # in the ON_STOP key: the script's lines were ended by a rule, the day's stop or a call
MESSAGE_MOST = 300                  # characters of the stop's words kept in a row

_lock = threading.Lock()


def _path() -> str:
    return os.path.join(paths.PROFILES, FILE)


def fingerprint(text: str) -> str:
    """Which version of a plan or script a row was saved by: an edited one doesn't take it up."""
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def rows() -> dict[str, dict[str, Any]]:
    """Every saved place, by character (the profile key)."""
    try:
        got = jsonio.read(_path(), {})
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in got.items() if jsonio.is_object(v)} if jsonio.is_object(got) else {}


def _to_write(path: str) -> dict[str, Any] | None:
    """A file's rows, to change and write back - None when it couldn't be read just now (another
    program holding it a moment): written over then, it lost every other character's row (their
    place to carry on from, their restarts of the day). A file that isn't JSON any more is {}."""
    try:
        got = jsonio.read(path, {})
    except OSError:
        return None
    except ValueError:
        return {}
    return {k: v for k, v in got.items() if jsonio.is_object(v)} if jsonio.is_object(got) else {}


def save(key: str, row: dict[str, Any]) -> None:
    """This character's place now (best effort: a run never stops for it, and the next save
    comes soon after one skipped)."""
    with _lock:
        every = _to_write(_path())
        if every is None:
            return
        every[key] = dict(row, day=row.get("day") or daily.game_day())
        try:
            jsonio.save(_path(), every, indent=1)
        except OSError:
            pass


def clear(key: str | None) -> None:
    """This character has no unfinished run any more."""
    if not key:
        return
    with _lock:
        every = _to_write(_path())
        if every is None or every.pop(key, None) is None:
            return
        try:
            jsonio.save(_path(), every, indent=1)
        except OSError:
            pass


def get(key: str | None) -> dict[str, Any] | None:
    return rows().get(key) if key else None


def pending(day: str | None = None) -> list[tuple[str, dict[str, Any]]]:
    """The places that can still be carried on today: those of an earlier game day are dropped
    (the day's drop time, the shares of a plan and the chores started again since)."""
    today = day or daily.game_day()
    out: list[tuple[str, dict[str, Any]]] = []
    stale: list[str] = []
    for key, row in rows().items():
        if row.get("day") == today and row.get("item") and row.get("text"):
            out.append((key, row))
        else:
            stale.append(key)
    for key in stale:
        clear(key)
    return out


def restarts_today(key: str, day: str | None = None) -> int:
    """How many times this character's lost game was opened again this game day."""
    try:
        got = jsonio.read(os.path.join(paths.PROFILES, RESTARTS), {})
    except (OSError, ValueError):
        return 0
    row = got.get(key) if jsonio.is_object(got) else None
    if not jsonio.is_object(row) or row.get("day") != (day or daily.game_day()):
        return 0
    count = row.get("count")
    return count if isinstance(count, int) else 0


def note_restart(key: str, day: str | None = None) -> int:
    """One more restart today for this character; how many there were today, this one included."""
    today = day or daily.game_day()
    with _lock:
        count = restarts_today(key, today) + 1
        path = os.path.join(paths.PROFILES, RESTARTS)
        got = _to_write(path)
        if got is None:
            return count                 # not noted this time: the others' counts are kept
        every = {k: v for k, v in got.items() if v.get("day") == today}
        every[key] = {"day": today, "count": count}
        try:
            jsonio.save(path, every, indent=1)
        except OSError:
            pass
    return count


def take_script_restart(key: str, most: int, day: str | None = None) -> int | None:
    """One more restart_game of this character today, counted before the game is closed: how many there
    are today with this one, or None when `most` were had already (nothing counted). OSError when it
    can't be counted (the file unreadable or not writable): an uncounted restart could repeat for ever.
    Apart from the restarts of lost games (note_restart)."""
    today = day or daily.game_day()
    path = os.path.join(paths.PROFILES, SCRIPT_RESTARTS)
    with _lock:
        got = _to_write(path)
        if got is None:
            raise OSError("%s can't be read" % SCRIPT_RESTARTS)
        row = got.get(key)
        count = row.get("count") if row is not None and row.get("day") == today else 0
        count = count if isinstance(count, int) else 0
        if count >= most:
            return None
        every = {k: v for k, v in got.items() if v.get("day") == today}
        every[key] = {"day": today, "count": count + 1}
        jsonio.save(path, every, indent=1)
    return count + 1


def _frame(saved: dict[str, Any]) -> dict[str, Any]:
    """A saved frame of a block, each number read as a number: a row edited by hand (a line "x", a turn of
    2.5 minutes) must not end a run that carries on from it. What a line keeps in its frame besides
    (an XP loser's goal is an object) stays as it was."""
    got = dict(saved)
    for key, kind in (("i", int), ("turn", int), ("branch", int), ("farm_kills", int), ("farm_minutes", float)):
        if key in got:
            try:
                got[key] = kind(got[key])
            except (TypeError, ValueError, OverflowError):
                del got[key]
    return got


def on_stop_cause(row: dict[str, Any]) -> dict[str, Any] | None:
    """What a row saved once the script's own lines were over says (ON_STOP), read defensively: None for
    any other row - every row an older version wrote, and every row saved while the lines ran - and
    for a key that isn't an object (a hand-edited file never gets further than here). Else:
      why     "end" (the lines finished, or `stop` ended them) or "stopped" (a Stopped did)
      farmed  the run had farmed (the after-stop action and the After list are for those)
      upto    the top-level line the lines had reached (what set how the run ends, before it, is
              read again); None when the row doesn't say: every one of them is
      path    where in on_stop the run was: its frames (the lines of an on_stop block that is done
              give one frame, past its last line)
      and, for "stopped" only and each only when it was so: message (what the stop said), final,
      stay, asked, plan_rule, normal_end (the stop's own flags), chain_end (what a character chain does next) and
      on_purpose (the lines were ended by a rule, the day's stop or a call, not by trouble)."""
    raw: Any = row.get(ON_STOP)
    if not isinstance(raw, dict):
        return None
    saying = cast("dict[str, Any]", raw)
    stopped = saying.get("why") == "stopped"
    cause: dict[str, Any] = {"why": "stopped" if stopped else "end", "farmed": saying.get("farmed") is True,
                             "upto": None, "path": []}
    upto = saying.get("upto")
    if isinstance(upto, int) and not isinstance(upto, bool) and upto >= 0:
        cause["upto"] = upto
    where: Any = saying.get("path")
    if isinstance(where, list):
        cause["path"] = [_frame(cast("dict[str, Any]", f)) for f in cast("list[Any]", where) if isinstance(f, dict)]
    if stopped:
        message = saying.get("message")
        if isinstance(message, str) and message:
            cause["message"] = message[:MESSAGE_MOST]
        for flag in STOP_FLAGS + (ON_PURPOSE,):
            if saying.get(flag) is True:
                cause[flag] = True
        end = saying.get("chain_end")
        if isinstance(end, str) and end:
            cause["chain_end"] = end
    return cause


def bag_to_row(start: Mapping[int | str, int]) -> dict[str, int]:
    """What a run's start of the bag (town.bag_by_key's keys) is saved as: "#101" for the game's item
    number, "n:wolf fur" for an item only a name tells (an agent older than 9)."""
    return {("#%d" % key) if isinstance(key, int) else "n:" + key: n for key, n in start.items()}


def bag_row(bot: object) -> dict[str, int] | None:
    """The start of the bag a run's bot holds, as a row keeps it - None while it has none (a run that
    hasn't farmed yet, a tool) or never could read it (the run then reads its start again)."""
    start: Mapping[int | str, int] | None = getattr(bot, "bag_start", None)
    if start is None or getattr(bot, "bag_start_unknown", False):
        return None
    return bag_to_row(start)


def bag_from_row(raw: object) -> dict[int | str, int] | None:
    """The start of the bag a saved row holds, all of it or nothing: one damaged entry (a key that is
    neither "#<number>" nor "n:<name>", a count that isn't a whole number of 0 or more) throws the
    whole start away, for a lost entry would read as "none at the start" - the whole stock the player
    had counted as picked up. None too when the row has none (a row of an older version): the run
    reads its start again."""
    if not jsonio.is_object(raw):
        return None
    out: dict[int | str, int] = {}
    for text, n in raw.items():
        if type(n) is not int or n < 0:
            return None
        key: int | str
        number = text[1:]
        if text.startswith("#") and number.isascii() and number.isdecimal() and int(number) > 0:      # (not "²" or "①": int() has none)
            key = int(number)
        elif text.startswith("n:") and text[2:].strip():
            key = text[2:]
        else:
            return None
        out[key] = n
    return out


def item_of(row: dict[str, Any]) -> tuple[str, str] | None:
    """("plan" or "script", its name) from a saved row (a script by the name the Plans tab lists it under)."""
    kind, _sep, name = str(row.get("item") or "").partition(":")
    if kind not in ("plan", "script") or not name:
        return None
    return (kind, paths.script_name(name) if kind == "script" else name)
