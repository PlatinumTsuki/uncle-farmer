"""Scheduled runs: a plan, script, tool or trigger sequence for a character - once, every day, or
on chosen days of the week.

Kept in schedules.json beside settings.json: the player's own, never in a release (the updater
leaves it alone). Times are the computer's local time; a time the clock skips when summer time
begins counts as the first minute after the gap (real()). Nothing here starts anything itself: the
main window calls tick() every few seconds with a start() of its own, the same start the Start
button uses, so a scheduled run is an ordinary run - its log, results, daily stop and end place.

The rules:
  - An occurrence runs at most once. Before a run is started its occurrence is written down as
    handled (and saved), so a crash or a second tick can't start it again; if the start then
    can't happen, the mark is taken back.
  - A time that passed while the app was closed, or while the schedule was off, is not made up
    for later: an occurrence more than LATE old is written down as missed, never run late. One
    entry covers every occurrence missed in a row.
  - One run per game: while the character's game is running something else (another schedule, a
    run the player started, the walking assistant) the occurrence waits; if it still can't start
    after LATE it is written down as skipped, with why. The same goes for a game that isn't open.
  - A plan or script that no longer exists, or doesn't pass its check, is an error for that
    occurrence (written down, not retried). Deleting a plan or script a schedule names turns the
    schedule off at once instead (engine/lost.py: the "lost_item" mark below), so there is no
    error every night; one made again with the same name turns it back on.
  - Every start, end, miss, skip, error, turning off and turning on goes into the schedule's
    history: when it was due, when it happened, what happened.
  - What the file holds that this version can't use stays in it when it is saved (keepkeys.py): a key
    of the file or of an entry it doesn't know, an entry it can't use (a newer kind of repeat, say).
    Such an entry is never loaded or run.
"""

from __future__ import annotations

import copy
import datetime as dt
import os
import secrets
import threading
from collections.abc import Callable, Iterable, Iterator
from typing import Any, TypeGuard

from . import jsonio as json, keepkeys, lostmark, numerals, paths
from .i18n import N_, _

SCHEDULES = os.path.join(paths.APP, "schedules.json")
LATE = dt.timedelta(minutes=15)     # an occurrence still starts this long after its time, never later
HISTORY_KEEP = 50                   # entries kept per schedule, newest last
STAMP = "%Y-%m-%d %H:%M"            # how times are written in the file
ZONE: dt.tzinfo | None = None       # the time zone times are in; None: the computer's own
ONCE, DAILY, WEEKLY = "once", "daily", "weekly"
REPEATS = (ONCE, DAILY, WEEKLY)
REPEAT_NAMES = {ONCE: N_("Once"), DAILY: N_("Every day"), WEEKLY: N_("On chosen days")}
DAY_NAMES = (N_("Monday"), N_("Tuesday"), N_("Wednesday"), N_("Thursday"), N_("Friday"), N_("Saturday"), N_("Sunday"))

# what start() answers
STARTED = "started"     # the run is going
WAIT = "wait"           # can't now (the game is busy or not open): try again until LATE
FAILED = "error"        # can't ever (the plan is gone, the script is broken): written down, not retried
# what the history says ("disabled" and "enabled" are not occurrences: no "due" time, nothing ran)
DISABLED, ENABLED = "disabled", "enabled"
OUTCOMES = {STARTED: N_("started"), "finished": N_("finished"), "stopped": N_("stopped"), FAILED: N_("error"),
            "missed": N_("missed"), "skipped": N_("skipped"), DISABLED: N_("disabled"), ENABLED: N_("enabled again")}
# A schedule turned off because the plan or script it names was deleted keeps what it named under LOST, as
# it wrote it ("plan:Night", see lostmark.py): every other field stays, so making the thing again (or
# choosing another) repairs it. Only on a schedule that is off; an older version drops it when it
# saves, and the schedule then stays off like one the player turned off.
LOST = lostmark.KEY
KIND_WORDS = {"plan": N_("plan"), "script": N_("script")}
# The keys of a schedule this version reads and writes. Any other key an entry holds (one a newer version
# or the other interface added) stays on the entry, after these, and in the file when it is saved (keepkeys.py).
KNOWN = ("id", "item", "character", "repeat", "time", "date", "days", "enabled", "handled", "history", LOST)

Schedule = dict[str, Any]
Starter = Callable[[Schedule, dt.datetime], "tuple[str, str]"]     # (STARTED | WAIT | FAILED, detail)


# ---------------------------------------------------------------- times
def parse_time(text: str) -> tuple[int, int]:
    """"6:30" or "06:30" -> (6, 30). ValueError with a message for the player otherwise."""
    h, sep, m = text.strip().partition(":")
    try:
        # true decimal digits of one script (Arabic ones too), not "²" or "①", which isdigit() lets by
        hour, minute = numerals.to_int(h.strip()), numerals.to_int(m.strip())
        if not sep or hour is None or minute is None:
            raise ValueError
    except ValueError:
        raise ValueError(_("Time: write it as hours:minutes, for example 06:30")) from None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(_("Time: hours go from 0 to 23 and minutes from 0 to 59"))
    return hour, minute


def parse_date(text: str) -> dt.date:
    try:
        return dt.datetime.strptime(text.strip(), "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(_("Date: write it as year-month-day, for example 2026-11-05")) from None


def stamp(t: dt.datetime) -> str:
    return t.strftime(STAMP)


def unstamp(text: object) -> dt.datetime | None:
    try:
        return dt.datetime.strptime(str(text), STAMP)
    except ValueError:
        return None


def real(t: dt.datetime) -> dt.datetime:
    """t, or when the clock never shows it (the hour skipped when summer time begins), the first
    minute after the gap: 02:30 on that night is 03:00. Times the clock shows twice (when summer
    time ends) are left as they are: the first of the two counts."""
    minute = dt.timedelta(minutes=1)
    for _i in range(3 * 60):            # no zone skips more than a couple of hours
        if _wall(t) == t:
            return t
        t = (t + minute).replace(second=0, microsecond=0)
    return t


def _wall(t: dt.datetime) -> dt.datetime:
    """What the clock reads at the moment the wall time t is taken for: t itself, unless t is in
    a gap."""
    try:
        if ZONE is None:
            return t.astimezone().replace(tzinfo=None)
        return t.replace(tzinfo=ZONE).astimezone(dt.timezone.utc).astimezone(ZONE).replace(tzinfo=None)
    except (OverflowError, OSError, ValueError):     # a hand-edited year the computer can't place
        return t


def occurrences(s: Schedule, after: dt.datetime, until: dt.datetime) -> Iterator[dt.datetime]:
    """Every time the schedule comes round in (after, until], oldest first."""
    try:
        hour, minute = parse_time(str(s.get("time", "")))
    except ValueError:
        return
    repeat = s.get("repeat")
    if repeat == ONCE:
        try:
            day = parse_date(str(s.get("date", "")))
        except ValueError:
            return
        t = real(dt.datetime.combine(day, dt.time(hour, minute)))
        if after < t <= until:
            yield t
        return
    listed: list[object] = s.get("days") or []
    days: set[int] = set(range(7)) if repeat == DAILY else {d for d in listed if _day(d)}
    if repeat not in (DAILY, WEEKLY) or not days:
        return
    day = after.date()
    while True:
        t = dt.datetime.combine(day, dt.time(hour, minute))
        if t > until:
            return
        if day.weekday() in days:
            t = real(t)
            if after < t <= until:
                yield t
        day += dt.timedelta(days=1)


def _day(d: object) -> TypeGuard[int]:
    return isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= 6


def next_due(s: Schedule, now: dt.datetime) -> dt.datetime | None:
    """When it runs next: the occurrence waiting to start, else the first one after now. None
    when it is off or never comes round again."""
    if not s.get("enabled"):
        return None
    handled = unstamp(s.get("handled")) or now
    waiting = due_waiting(s, now)
    if waiting is not None:
        return waiting
    return next(occurrences(s, max(handled, now), now + dt.timedelta(days=400)), None)


def due_waiting(s: Schedule, now: dt.datetime) -> dt.datetime | None:
    """The occurrence of s that has come round and waits to start (not too old for that), or None."""
    due = latest_due(s, now) if s.get("enabled") else None
    return due if due is not None and now - due <= LATE else None


def latest_due(s: Schedule, now: dt.datetime) -> dt.datetime | None:
    """The newest occurrence that has come round and not been dealt with yet, or None."""
    handled = unstamp(s.get("handled"))
    if handled is None:
        return None
    last = None
    for t in occurrences(s, handled, now):
        last = t
    return last


# ---------------------------------------------------------------- the file
def clean(raw: object) -> Schedule | None:
    """A schedule read from the file, or None for one that isn't usable (a hand-edited file must
    cost only its broken entry)."""
    if not json.is_object(raw):
        return None
    sid, item, who, repeat = raw.get("id"), raw.get("item"), raw.get("character"), raw.get("repeat")
    if not (isinstance(sid, str) and sid and isinstance(item, str) and ":" in item
            and isinstance(who, str) and who.strip() and repeat in REPEATS):
        return None
    try:
        parse_time(str(raw.get("time", "")))
        if repeat == ONCE:
            parse_date(str(raw.get("date", "")))
    except ValueError:
        return None
    kept: object = raw.get("history")
    history: list[Any] = kept if json.is_array(kept) else []
    days: object = raw.get("days")
    out: Schedule = {
        "id": sid, "item": item, "character": who.strip(), "repeat": repeat, "time": str(raw["time"]).strip(),
        "date": str(raw.get("date") or ""), "days": sorted({d for d in days if _day(d)}) if json.is_array(days) else [],
        "enabled": bool(raw.get("enabled", True)),
        "handled": raw.get("handled") if unstamp(raw.get("handled")) else None,
        "history": [h for h in history if json.is_object(h)][-HISTORY_KEEP:]}
    lost: object = raw.get(LOST)
    if not out["enabled"] and lostmark.valid(lost):
        out[LOST] = lost            # (written after these, and only when there is one: a file without it is written as it was)
    out.update(keepkeys.unknown(raw, KNOWN))      # what this version doesn't know: after every key it does, as the file has it
    return out


def load(path: str = SCHEDULES) -> list[Schedule]:
    try:
        return read(path)
    except (OSError, ValueError):
        return []


def read(path: str = SCHEDULES) -> list[Schedule]:
    """The schedules in the file ([] when there is none yet). OSError when it is there but can't be
    read, ValueError when it is broken: the Scheduler must not save over those as if empty."""
    raw: object = json.read(path, {})
    rows: object = raw.get("schedules") if json.is_object(raw) else None
    out = [s for s in (clean(r) for r in (rows if json.is_array(rows) else [])) if s is not None]
    return out


def _id(row: object) -> str | None:
    sid = row.get("id") if json.is_object(row) else None
    return sid if isinstance(sid, str) else None


def save(items: list[Schedule], path: str = SCHEDULES) -> None:
    """Write the schedules (atomically). What the file holds now that this version can't use stays in it:
    a key of the file or of an entry it doesn't know (an entry's own keys come with the entry, and what
    the file has for the same entry now wins), an entry it can't use (kept where it was: next to the entry
    that came before it), the file's format number when it is a newer one. A file it can't read just now
    is written from the schedules held; a broken one, or one of another shape, is copied aside first."""
    with json.lock_for(path):
        old = keepkeys.on_file(path, ("schedules",))
        kept: object = old.get("schedules") if old else None
        same: dict[str, Any] = {}
        for entry in kept if json.is_array(kept) else []:
            c = clean(entry)
            if c is not None:
                same.setdefault(str(c["id"]), entry)
        rows = [keepkeys.carry(s, same.get(_id(s) or ""), KNOWN) for s in items]
        body: dict[str, Any] = {"format": keepkeys.format_of(old),
                                "schedules": keepkeys.weave(rows, kept, lambda e: clean(e) is not None,
                                                            keepkeys.homes(rows, _id))}
        body.update(keepkeys.unknown(old, ("format", "schedules")))
        keepkeys.write(path, body, indent=2)


# ---------------------------------------------------------------- the schedules
def item_of(s: Schedule) -> tuple[str, str]:
    """(kind, name) of what a schedule runs. A script is named as the Plans tab lists it (its file's name)."""
    kind, _sep, name = str(s["item"]).partition(":")
    return kind, paths.script_name(name) if kind == "script" and name else name


def same_item(first: str, second: str) -> bool:
    """Whether two "kind:name" item texts run the same plan or script, as item_of reads them (a script
    named with a dot or a long dash is the one the file's name says), in any case."""
    a, b = item_of({"item": first}), item_of({"item": second})
    return a[0] == b[0] and a[1].casefold() == b[1].casefold()


def describe_when(s: Schedule) -> str:
    """"every day at 06:30", "on Monday, Friday at 22:00", "once, 2026-11-05 at 06:30"."""
    at = str(s.get("time"))
    if s.get("repeat") == DAILY:
        return _("every day at {time}", time=at)
    if s.get("repeat") == WEEKLY:
        listed: list[object] = s.get("days") or []
        days = ", ".join(_(DAY_NAMES[d]) for d in listed if _day(d))
        return _("on {days} at {time}", days=days, time=at)
    return _("once, {date} at {time}", date=s.get("date"), time=at)


class Scheduler:
    """The schedules and their file. Every change is saved straight away. Used from the main
    window's thread; the lock keeps a run ending on its own thread (ended()) from writing at the
    same moment."""

    def __init__(self, path: str = SCHEDULES) -> None:
        self.path = path
        self.lock = threading.RLock()
        self.waiting: dict[str, str] = {}        # schedule id -> why its due occurrence is waiting (said once)
        self.problems: list[str] = []            # the last tick's lines of occurrences missed, skipped or failed
        self.dirty = False      # what happened is only in memory: the last save after a start failed
        self.unread: OSError | None = None      # the file was there but couldn't be read at the start
        try:
            self.items = read(path)
        except ValueError:
            json.copy_aside(path)                # broken: kept as .corrupt; the next save starts it again
            self.items = []
        except OSError as e:
            self.items = []
            self.unread = e

    def save(self) -> None:
        """Every schedule into the file. While the file couldn't be read at the start it is read
        again first and what was added since goes onto it; OSError (and nothing written) while
        it still can't be: an empty list saved there would lose every schedule the player made."""
        with self.lock:
            if self.unread is not None:
                self._reread()                   # OSError again: nothing is written
            save(self.items, self.path)
            self.dirty = False

    def _reread(self) -> None:
        """The file that couldn't be read at the start, read now: its schedules, then any made
        since. OSError while it still can't be read."""
        try:
            on_file = read(self.path)
        except ValueError:
            json.copy_aside(self.path)
            on_file = []
        ours = {s["id"] for s in on_file}
        self.items = on_file + [s for s in self.items if s["id"] not in ours]
        self.unread = None

    def _save_or_undo(self, s: Schedule, before: Schedule, waiting: dict[str, str]) -> None:
        """Save; when that fails, put s and the waiting notes back as they were and raise. An
        occurrence stamped handled in memory but not on disk was taken for done at the next tick,
        so a failed save meant the scheduled run never started and no history said so."""
        try:
            self.save()
        except BaseException:
            s.clear()
            s.update(before)
            self.waiting.clear()
            self.waiting.update(waiting)
            raise

    def _save_batch(self, changed: list[Schedule], before: list[Schedule], waiting: dict[str, str]) -> None:
        """_save_or_undo for several schedules changed together: one save, and all of them put back when
        it fails."""
        try:
            self.save()
        except BaseException:
            for s, was in zip(changed, before):
                s.clear()
                s.update(was)
            self.waiting.clear()
            self.waiting.update(waiting)
            raise

    def _save_after_start(self) -> None:
        """Save what a start did. It has happened, so memory keeps it whatever the file says: a
        failed save leaves it dirty for the next tick to write first, and is raised."""
        try:
            self.save()
        except BaseException:
            self.dirty = True
            raise

    def get(self, sid: str) -> Schedule | None:
        return next((s for s in self.items if s["id"] == sid), None)

    # ------------------------------------------------------------ editing
    def add(self, fields: Schedule, now: dt.datetime) -> Schedule:
        """A new schedule from the editor's fields. Times before now never run: it starts counting
        from now."""
        with self.lock:
            s = clean({**fields, "id": secrets.token_hex(4), "history": []})
            if s is None:
                raise ValueError(_("The schedule isn't complete"))
            s["handled"] = stamp(now)
            self.items.append(s)
            self.save()
            return s

    def update(self, sid: str, fields: Schedule, now: dt.datetime) -> Schedule:
        """Change a schedule (its history stays). From now on its new times count: an occurrence
        the change puts in the past is not run. A schedule turned off because what it named was
        deleted (LOST) stays marked while it is saved off and still names that: its time can be changed
        without losing the pointer to what is missing. Turned on, or pointed at something else, it is the
        player's own again."""
        with self.lock:
            old = self.get(sid)
            if old is None:
                raise ValueError(_("That schedule is gone"))
            merged: Schedule = {**old, **fields, "id": sid, "history": old.get("history") or []}
            if LOST in merged and not same_item(str(merged.get("item", "")), str(old[LOST])):
                del merged[LOST]
            s = clean(merged)       # (a schedule that is on carries no mark)
            if s is None:
                raise ValueError(_("The schedule isn't complete"))
            s["handled"] = stamp(max(now, unstamp(old.get("handled")) or now))
            self.items[self.items.index(old)] = s
            self.waiting.pop(sid, None)
            self.save()
            return s

    def set_enabled(self, sid: str, on: bool, now: dt.datetime) -> None:
        """Turn a schedule on or off. Turned on again, it counts from now: what came round while it
        was off doesn't run."""
        with self.lock:
            s = self.get(sid)
            if s is None or s["enabled"] == on:
                return
            s["enabled"] = on
            if on:
                s["handled"] = stamp(now)
                s.pop(LOST, None)       # the player turned it on: it is theirs again
            self.waiting.pop(sid, None)
            self.save()

    # ------------------------------------------------------------ what a deleted plan or script leaves
    def current(self) -> list[Schedule]:
        """The schedules as they are now. When the file couldn't be read at the start it is read again
        first (OSError while it still can't be): what names a plan must not be looked for in an empty
        list that only stands for a file nobody could read."""
        with self.lock:
            if self.unread is not None:
                self._reread()
            return list(self.items)

    def turn_off_lost(self, sids: Iterable[str], now: dt.datetime) -> list[str]:
        """The plan or script these schedules name was deleted: turn each one that is on off, marking it
        with what it named (LOST), and write it in its history. One that is off already (the player's own
        doing, or marked before) isn't touched. The ids turned off; nothing is changed when the save fails
        (OSError)."""
        with self.lock:
            picked = [s for s in (self.get(i) for i in dict.fromkeys(sids)) if s is not None and s.get("enabled")]
            if not picked:
                return []
            before, waiting = [copy.deepcopy(s) for s in picked], dict(self.waiting)
            for s in picked:
                kind, name = item_of(s)
                s["enabled"] = False
                s[LOST] = str(s["item"])
                self.waiting.pop(s["id"], None)
                self.note(s, "", DISABLED, _("the {kind} {name} was deleted", kind=_(KIND_WORDS.get(kind, kind)),
                                             name=name), now)
            self._save_batch(picked, before, waiting)
            return [s["id"] for s in picked]

    def turn_on_found(self, sids: Iterable[str], now: dt.datetime) -> tuple[list[str], list[str]]:
        """What they named is there again: turn each marked schedule back on, counting from now (what came
        round while it was off is not made up). One that would never run again (a "once" whose day has
        passed) is left as it is, marked. (the ids turned on, the ids left off); OSError and nothing changed
        when the save fails."""
        with self.lock:
            on: list[Schedule] = []
            left: list[str] = []
            for sid in dict.fromkeys(sids):
                s = self.get(sid)
                if s is None or s.get("enabled") or LOST not in s:
                    continue
                if next_due({**s, "enabled": True, "handled": stamp(now)}, now) is None:
                    left.append(sid)
                else:
                    on.append(s)
            if not on:
                return [], left
            before, waiting = [copy.deepcopy(s) for s in on], dict(self.waiting)
            for s in on:
                kind, name = item_of(s)
                del s[LOST]
                s["enabled"] = True
                s["handled"] = stamp(now)
                self.waiting.pop(s["id"], None)
                self.note(s, "", ENABLED, _("the {kind} {name} is there again", kind=_(KIND_WORDS.get(kind, kind)),
                                            name=name), now)
            self._save_batch(on, before, waiting)
            return [s["id"] for s in on], left

    def keep_off(self, sids: Iterable[str]) -> None:
        """"Keep it off": the mark goes, the schedule stays off as if the player had turned it off."""
        with self.lock:
            picked = [s for s in (self.get(i) for i in dict.fromkeys(sids)) if s is not None and LOST in s]
            if not picked:
                return
            before, waiting = [copy.deepcopy(s) for s in picked], dict(self.waiting)
            for s in picked:
                del s[LOST]
            self._save_batch(picked, before, waiting)

    def retarget(self, changes: dict[str, str], now: dt.datetime, *, enable: bool) -> list[str]:
        """Make these schedules (id -> the new "kind:name" they run) name another plan or script, the way
        the editor would; a mark goes. enable: turn them on too, counting from now (the repair of one
        that was turned off); without it each keeps being on or off as it is (a rename). The ids changed."""
        with self.lock:
            picked = [(s, item) for s, item in ((self.get(i), item) for i, item in changes.items())
                      if s is not None]
            if not picked:
                return []
            before, waiting = [copy.deepcopy(s) for s, _item in picked], dict(self.waiting)
            for s, item in picked:
                s["item"] = item
                s.pop(LOST, None)
                if enable and not s.get("enabled"):
                    s["enabled"] = True
                    s["handled"] = stamp(now)
                    self.waiting.pop(s["id"], None)
                    kind, name = item_of(s)
                    self.note(s, "", ENABLED, _("it runs the {kind} {name} now", kind=_(KIND_WORDS.get(kind, kind)),
                                                name=name), now)
            self._save_batch([s for s, _item in picked], before, waiting)
            return [s["id"] for s, _item in picked]

    def remove(self, sid: str) -> None:
        with self.lock:
            self.items = [s for s in self.items if s["id"] != sid]
            self.waiting.pop(sid, None)
            self.save()

    def cancel_waiting(self, now: dt.datetime, why: str) -> list[Schedule]:
        """Stop every bot: the occurrences still waiting for their game are written down as skipped
        (why), never started a moment later. The schedules they belong to; OSError (kept in memory,
        written by the next tick) when the file can't be written."""
        with self.lock:
            gone: list[Schedule] = []
            for sid in list(self.waiting):
                del self.waiting[sid]
                s = self.get(sid)
                due = due_waiting(s, now) if s is not None else None
                if s is None or due is None:
                    continue                  # (an occurrence too old is written down as missed by the tick)
                self._skip(s, due, why, now)
                gone.append(s)
            if gone:
                self._save_after_start()
            return gone

    def skip_waiting(self, sid: str, now: dt.datetime, why: str) -> Schedule | None:
        """"Skip this time": the one occurrence of this schedule that waits to start is written down as
        skipped (why), and the next ones count as before. The schedule, or None when it no longer waits
        (started, written down as missed, turned off or removed meanwhile) and nothing changed. OSError
        (kept in memory, written by the next tick) when the file can't be written: it is still skipped."""
        with self.lock:
            s = self.get(sid)
            due = due_waiting(s, now) if s is not None else None
            if s is None or due is None:
                return None
            self.waiting.pop(sid, None)
            self._skip(s, due, why, now)
            self._save_after_start()
            return s

    def _skip(self, s: Schedule, due: dt.datetime, why: str, now: dt.datetime) -> None:
        self.note(s, due, "skipped", why, now)
        s["handled"] = stamp(due)
        if s.get("repeat") == ONCE:
            s["enabled"] = False

    # ------------------------------------------------------------ history
    def note(self, s: Schedule, due: dt.datetime | str, outcome: str, detail: str, now: dt.datetime) -> None:
        with self.lock:
            h: list[dict[str, Any]] = s.setdefault("history", [])
            h.append({"due": due if isinstance(due, str) else stamp(due), "at": now.strftime("%Y-%m-%d %H:%M:%S"),
                      "outcome": outcome, "detail": detail})
            del h[:-HISTORY_KEEP]

    def ended(self, sid: str, due: str, outcome: str, detail: str, now: dt.datetime) -> None:
        """A scheduled run has ended: finished, stopped or error, and why."""
        with self.lock:
            s = self.get(sid)
            if s is None:
                return
            self.note(s, due, outcome, detail, now)
            self.save()

    # ------------------------------------------------------------ running
    def tick(self, now: dt.datetime, start: Starter) -> list[tuple[Schedule, str]]:
        """Start what is due. Returns [(schedule, what to tell the player)] for what happened: a
        start, a miss, a skip, an error, and once for each occurrence that has to wait."""
        said: list[tuple[Schedule, str]] = []
        with self.lock:
            self.problems = []
            if self.unread is not None:
                try:
                    self._reread()      # the schedules on file count once it can be read
                except OSError:
                    pass                # nothing can start meanwhile: a start's save would fail (and say so)
            if self.dirty:
                self.save()       # what the last tick couldn't write goes first; nothing starts until it can
            for s in list(self.items):
                if s.get("enabled"):
                    said += self._tick_one(s, now, start)
        return said

    def _tick_one(self, s: Schedule, now: dt.datetime, start: Starter) -> list[tuple[Schedule, str]]:
        """One schedule's due occurrences. Each change is saved before anything acts on it, and a
        failed save undoes the change (_save_or_undo), so the next tick tries that occurrence
        again: it is never taken for done without being written down, and never started twice."""
        before, waiting = copy.deepcopy(s), dict(self.waiting)
        handled = unstamp(s.get("handled"))
        if handled is None:                       # a hand-written entry: count from now
            s["handled"] = stamp(now)
            self._save_or_undo(s, before, waiting)
            return []
        due_all = list(occurrences(s, handled, now))
        if not due_all:
            return []
        due = due_all[-1]
        told: list[tuple[Schedule, str]] = []
        older = due_all[:-1]
        if now - due > LATE:
            older = due_all
        if older:
            why = self.waiting.pop(s["id"], None) if older[-1] == due else None
            outcome = "skipped" if why else "missed"
            detail = why or _("the app wasn't running then")
            if len(older) > 1:
                detail = _("{n} times, {first} to {last}: {why}", n=len(older), first=stamp(older[0]),
                           last=stamp(older[-1]), why=detail)
            self.note(s, older[-1], outcome, detail, now)
            s["handled"] = stamp(older[-1])
            told.append((s, _("{what} for {who}: {outcome} ({why})", what=item_of(s)[1], who=s["character"],
                              outcome=_(OUTCOMES[outcome]), why=detail)))
            if s.get("repeat") == ONCE:
                s["enabled"] = False
            self._save_or_undo(s, before, waiting)
            self.problems.append(told[-1][1])
            if older[-1] == due:
                return told
            before, waiting = copy.deepcopy(s), dict(self.waiting)
        # mark it handled before starting, so nothing can start it twice: never started unless saved
        was = s["handled"]
        s["handled"] = stamp(due)
        self._save_or_undo(s, before, waiting)
        try:
            outcome, detail = start(s, due)
        except Exception as e:     # a start that blew up is that occurrence's error, not the app's end
            outcome, detail = FAILED, repr(e)
        if outcome == WAIT:
            s["handled"] = was
            self._save_after_start()
            if self.waiting.get(s["id"]) != detail:
                self.waiting[s["id"]] = detail
                told.append((s, _("{what} for {who} is waiting: {why}", what=item_of(s)[1], who=s["character"],
                                  why=detail)))
            return told
        self.waiting.pop(s["id"], None)
        self.note(s, due, STARTED if outcome == STARTED else FAILED, detail, now)
        if s.get("repeat") == ONCE:
            s["enabled"] = False
        self._save_after_start()
        if outcome == STARTED:
            told.append((s, _("Scheduled: starting {what} for {who}", what=item_of(s)[1], who=s["character"])))
        else:
            told.append((s, _("Scheduled {what} for {who} couldn't start: {why}", what=item_of(s)[1],
                              who=s["character"], why=detail)))
            self.problems.append(told[-1][1])
        return told
