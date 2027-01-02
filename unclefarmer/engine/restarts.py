"""The server's restarts: known from its announcements, and waited out.

A planned restart is announced in the game a day or so before (the notices key, "announcement"; the
words: restartnotice.py), and the server closes every connection within seconds of the time given. It
is back 5 to 30 minutes later.

The game keeps the number of the newest announcement (agent 84's `notices`), so look() asks for it
once a minute and opens the menu only for one not read yet - between fights, never in a dungeon or
with a monster on us. What it finds is kept for every character of that server (FILE): the time is
said when it is known, and again TELL before. Until the restart the farm goes on; for the last SOON
seconds no experience card and no dungeon is started (the restart wipes a card's bonus, "even if it
is suspended"). An announcement in words not understood is put in the log and changes nothing: the
wait for the server (Outage) needs none, as for a crash.

The game also says it in the chat (seen 2026-12-11, a planned restart at 6:00 UTC): the announcement's
own text an hour before, "The server will be restarted at 6:00 am UTC. Please do not perform important
operations before restarting to avoid losing items." four minutes before, and "The server is about to
shut down" seconds before the cut - all three with no player's name, every time the same way. Those
lines (never a player's: one copied the second into Global five seconds later) go to the log, are said
once, and tell the time too (hear): a run that never got to read the menu knows it from them, and the
last one says the restart is now. For the last HOLD seconds, and until the server is back, the
"important operations" wait (hold, put_off): a sale, a purchase, the storehouse, the market or a
transfer cut in half by the restart may lose what it moved.
"""

from __future__ import annotations

import datetime as dt
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TYPE_CHECKING

from .. import gamekeys, jsonio, netstate, paths, settings
from ..i18n import _, N_
from ..link import GameLink, server_name
from . import menus, restartnotice as notice, teamlead

if TYPE_CHECKING:
    from .bot import Bot

AGENT = 84                  # the agent whose `notices` gives the newest announcement's number
FILE = "_server_restarts.json"     # in the profiles folder: {server: {"seen": number, "restarts": [{"id", "at"}]}}
LOOK_EVERY = 60.0           # seconds between two looks at the number
AGAIN = 5.0                 # ... and this soon again when a monster was in the way of reading a new one
SOON = 1800.0               # seconds before a restart with no experience card or dungeon started (a card's length)
TELL = (1800.0, 300.0)      # the restart is said again this long before
LATE = 600.0                # still in the game this long after the time given: it isn't coming
AFTER = 7200.0              # a connection lost up to this long after the time is that restart's
OLD = 4 * 86400.0           # an announcement issued longer ago has no restart to come
SAME = 36 * 3600.0          # a later announcement's restart this close to an earlier one's is that one, moved
MOST_READ = 5               # new announcements opened at one look, the newest
TRIES = 3                   # readings of one announcement that came to nothing before the run leaves it
MENU_WAIT = 3.0             # seconds the menu, its list or a text gets to come
KEEPALIVE = 60.0            # the agent drops a link quiet for 120 s
HEAR_EVERY = 10.0           # seconds between two readings of the game's chat lines (its last comes 6 s before)
CHAT_NEAR = 3 * 3600.0      # an hour with no date, in the chat, is this close or none (read late, it isn't tomorrow's)
HOLD = 300.0                # seconds before a restart with no sale, purchase, storehouse, market or transfer begun
HOLD_STEP = 5.0             # ... looking this often whether it has come and gone
WRITE_OFF = 120.0           # monsters written off this long before the server went away are tried again after
LONG_CUT = 120.0            # a cut shorter than this is no restart (the server is away 5 to 30 minutes)
PAST = 60.0                 # a restart whose time had gone by this long when a run first heard of it: over (the
                            # game cut 14 s after the hour: a run that reads it a minute after is past the restart)
LIST, TEXT = [2], [5, 2]    # the commands of "announcement" and, before its number, of one announcement
RETURN = 256                # the flags of a text's last entry, "return"

SAYS = re.compile(r"\bserver\b.*\b(re-?boot|re-?start|maintenance|shut(?:ting)?[ -]?down)|"
                  r"\b(re-?boot|re-?start|maintenance|shut(?:ting)?[ -]?down)\w*\b.*\bserver\b", re.I)

Times = dict[int, float]    # the restarts announced: {the announcement's number: when}


class Interrupted(Exception):
    """A monster came while the announcements were read."""


# ------------------------------------------------------------------ what is known, by server
def _path() -> str:
    return os.path.join(paths.PROFILES, FILE)


def _row(rows: object, server: str) -> tuple[int, Times]:
    row: object = rows.get(server) if jsonio.is_object(rows) else None
    if not jsonio.is_object(row):
        return 0, {}
    seen: object = row.get("seen")
    listed: object = row.get("restarts")
    times: Times = {}
    for r in listed if jsonio.is_array(listed) else []:
        if jsonio.is_object(r) and _number(r.get("id")) and _number(r.get("at")):
            times[int(r["id"])] = float(r["at"])
    return (int(seen) if _number(seen) and isinstance(seen, int) else 0), times


def _number(x: object) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def known(server: str) -> tuple[int, Times]:
    """(the newest announcement read, the restarts they told of) for this server."""
    path = _path()
    try:
        with jsonio.lock_for(path):
            return _row(jsonio.read(path, {}), server)
    except (OSError, ValueError):
        return 0, {}


def joined(times: Times, found: Times, dropped: set[int], now: float) -> Times:
    """The restarts known with those of newer announcements: one that moves a restart takes its place,
    one that cancels (dropped: its number) takes away those told of before it, and those over a day
    ago go."""
    out = dict(times)
    for number, at in sorted(found.items()):
        out = {n: t for n, t in out.items() if n >= number or abs(t - at) > SAME}
        out[number] = at
    for number in dropped:
        out = {n: t for n, t in out.items() if n > number or t <= now}
    return {n: t for n, t in out.items() if t > now - 86400}


def keep(server: str, seen: int, found: Times, dropped: set[int], now: float) -> None:
    """Note the announcements read up to `seen` and the restarts in them."""
    path = _path()
    with jsonio.lock_for(path):
        try:
            got: object = jsonio.read(path, {})
        except OSError:
            return                # held by another program: written over now, it would lose the other server's
        except ValueError:
            got = {}
        rows: dict[str, Any] = got if jsonio.is_object(got) else {}
        had, times = _row(rows, server)
        rows[server] = {"seen": max(had, seen),
                        "restarts": [{"id": n, "at": at} for n, at in sorted(joined(times, found, dropped, now).items())]}
        try:
            jsonio.save(path, rows, indent=1)
        except OSError:
            pass                  # this run still knows them (State.found); another character reads them again


@dataclass
class State:
    """One run's looks at the announcements (b.restarts_seen)."""
    server: str = ""
    next_look: float = 0.0
    trying: int = 0                   # the announcement being read ...
    tries: int = 0                    # ... and how often that came to nothing
    done: int = 0                     # the newest one this run has read, or left
    chat: int | None = None           # the chat cursor of the game's own lines
    next_hear: float = 0.0
    heard: set[str] = field(default_factory=lambda: set[str]())
    heard_at: set[float] = field(default_factory=lambda: set[float]())    # restarts the chat told the time of (this run's)
    now_at: set[float] = field(default_factory=lambda: set[float]())      # ... and those it said were now ("about to")
    dropped_at: set[float] = field(default_factory=lambda: set[float]())  # ... and those it moved or cancelled
    dropped_after: int = 0            # the newest announcement known then: a newer one may tell of them again
    seen: int = 0                     # the newest announcement the file says was read
    put_off: set[float] = field(default_factory=lambda: set[float]())     # restarts the farm's trips were held for
    back_at: float = 0.0              # when the server last came back: the chat's lines from before tell nothing new
    found: Times = field(default_factory=lambda: dict[int, float]())      # this run's own findings, file or no file
    dropped: set[int] = field(default_factory=lambda: set[int]())
    times: Times = field(default_factory=lambda: dict[int, float]())
    over: set[float] = field(default_factory=lambda: set[float]())        # restarts the run has been through
    told: set[tuple[float, float]] = field(default_factory=lambda: set[tuple[float, float]]())


def state(b: Bot) -> State:
    st = b.__dict__.get("restarts_seen")
    if not isinstance(st, State):
        st = State()
        b.__dict__["restarts_seen"] = st
    return st


def _ats(st: State) -> set[float]:
    """Every restart known: from the announcements (the menu) and from the game's lines in the chat, but
    those the chat has moved or cancelled since."""
    return {*st.times.values(), *st.heard_at, *st.now_at} - st.dropped_at


def _label(st: State, at: float) -> float:
    """The time to say for a restart: the one announced, not the moment "about to shut down" came."""
    told = [t for t in {*st.times.values(), *st.heard_at} - st.dropped_at if abs(t - at) <= HOLD + LATE]
    return min(told, default=at)


def next_at(b: Bot) -> float | None:
    """When this server restarts next, as far as its announcements tell; None when nothing is due."""
    now, st = b.clock.time(), state(b)
    return min((at for at in _ats(st) if at + LATE > now and at not in st.over), default=None)


def soon(b: Bot) -> float | None:
    """The restart due within SOON seconds, else None."""
    at = next_at(b)
    return at if at is not None and at - b.clock.time() <= SOON else None


def expected(b: Bot) -> bool:
    """Is a connection lost now an announced restart's?"""
    now, st = b.clock.time(), state(b)
    return any(at - TELL[-1] <= now <= at + AFTER for at in _ats(st) if at not in st.over)


def came_through(b: Bot, since: float | None = None) -> None:
    """The server went away (at `since`) and is back: an announced restart whose time had come was that.
    A restart keeps the server away for minutes (5 to 30) from its time on, so a cut is one only when it
    lasted LONG_CUT, began no more than TELL[-1] before the time and ended after it: a moment's (the
    player's internet, a character taken back from elsewhere), one that began well before or one over
    before the time leaves the restart still to come."""
    now, st = b.clock.time(), state(b)
    if since is None:
        st.over.update(at for at in _ats(st) if at - TELL[-1] <= now)
    elif now - since >= LONG_CUT:
        st.over.update(at for at in _ats(st) if since >= at - TELL[-1] and at <= now)
    st.back_at = now


def holding(b: Bot) -> float | None:
    """The restart the important operations wait for: due within HOLD seconds, or due already and not
    come yet (the server may close a little late) - until LATE after its time, when it isn't coming."""
    st = state(b)
    ats = _ats(st)
    if not ats:
        return None                   # (most of the time: nothing to ask the clock about)
    now = b.clock.time()
    return min((at for at in ats if at - HOLD <= now < at + LATE and at not in st.over), default=None)


def put_off(b: Bot, fresh: bool = False) -> bool:
    """Between fights: is a trip to town (to restock, to sell and store a full bag, to share arnebia) to
    wait? The farm goes on meanwhile, and the trip is made once the server is back. Said once a restart.
    fresh: before the farm has looked at the announcements (its start), know what there is first."""
    if fresh:
        _refresh(b)
    at = holding(b)
    if at is None:
        return False
    st = state(b)
    shown = _label(st, at)
    if shown not in st.put_off:        # (once a restart: "about to shut down" adds no second one)
        st.put_off.add(shown)
        b.log(_("the server restarts at {time}: no trip to town until it is back", time=hour(shown)), speak=True)
    return True


def hold(b: Bot, job: str) -> None:
    """Before an important operation (a sale, a purchase, the storehouse, the market, a transfer): when the
    server restarts within HOLD seconds, wait here until it has been and gone - the wait for the server
    itself is the reading's (snap), as at any lost connection - fighting what attacks meanwhile. A
    restart that doesn't come by LATE after its time is waited for no longer. Stop ends the wait."""
    _refresh(b)
    at = holding(b)
    if at is None:
        return
    b.log(_("the server restarts at {time}: {job} waits until it is back", time=hour(_label(state(b), at)), job=job),
          speak=True)
    while holding(b) is not None:
        b.snap()                       # a lost connection is waited out in here (reading's Outage)
        if b.attackers():
            b.fight_back()
        hear(b)                        # "about to shut down", or a restart moved
        b.sleep(HOLD_STEP)
    st = state(b)
    if any(t in st.over for t in _ats(st) if t <= at + LATE):
        b.log(_("the server is back: {job} goes on", job=job))
    else:
        b.log(_("the server didn't restart: {job} goes on", job=job))


def _refresh(b: Bot) -> None:
    """Outside a farm (a tool, a trigger, a script) nothing looks at the announcements: the restarts known
    for this server (the file, as a farm or another character of ours read them) and the chat's lines."""
    _load(b)
    if int(getattr(b, "agent_version", 0) or 0) >= AGENT:
        hear(b)


def _load(b: Bot) -> int | None:
    """The restarts the file knows for this server, into the run's: the newest announcement read, None
    when the server (or an agent that can tell) isn't known. First, before the chat's lines are heard:
    a line moving or cancelling one must find it there."""
    if int(getattr(b, "agent_version", 0) or 0) < AGENT:
        return None
    st = state(b)
    if not st.server:
        st.server = settings.profile_server(getattr(b, "profile_key", None) or "") or server_name(b.a)
    return _know(st, b.clock.time()) if st.server else None


def forget_write_offs(b: Bot, since: float) -> None:
    """The server is back after going away at `since`: the monster kinds written off as taking no damage
    just before (the server had stopped answering, so nothing took damage) are fought again."""
    from .botparts.fighting import NO_DAMAGE_SKIP     # here: the fighting part is the Bot's
    skip: dict[tuple[int, str], float] | None = getattr(b, "skip_names", None)
    if not skip:
        return
    began = since - WRITE_OFF
    gone = [k for k, until in skip.items() if until - NO_DAMAGE_SKIP >= began]
    for k in gone:
        del skip[k]
    if gone:
        b.log(_("tried again: {names} (written off as the server went away)", names=", ".join(sorted(n for _m, n in gone))))


def hour(at: float) -> str:
    """The time on this PC's clock."""
    return dt.datetime.fromtimestamp(at).strftime("%H:%M")


# ------------------------------------------------------------------ in the run
def look(b: Bot) -> bool:
    """Between fights: the announcements looked at, a new one read. True when the menu was opened."""
    st, now = state(b), b.clock.time()
    loaded, seen = False, None
    if now >= st.next_hear:
        st.next_hear = now + HEAR_EVERY
        if st.chat is None:            # (the file first: a line from before the run may move or cancel its time)
            loaded, seen = True, _load(b)
        hear(b)
        _tell(b, st)
    if now < st.next_look:
        return False
    st.next_look = now + LOOK_EVERY
    if not loaded:
        seen = _load(b)
    if seen is None:
        return False
    newest, opened = _newest(b), False
    if newest > max(seen, st.done) and not getattr(b, "in_instance", False):
        if b.attackers():
            st.next_look = now + AGAIN        # (one gave only 19 minutes)
        else:
            opened = True
            _read_new(b, st, seen, newest)
    _tell(b, st)
    return opened


def _know(st: State, now: float) -> int:
    """The restarts as the file has them now (another game of ours may have read a new one), with this
    run's own. The newest announcement read."""
    seen, times = known(st.server)
    before = set(st.times.values())
    st.times = joined(times, st.found, st.dropped, now)
    # one first known when its time had gone by - a run started after the restart, the file read by a
    # tool: the run can read the game, so it came and went (a cut it was there for is came_through's)
    st.over.update(at for at in st.times.values() if at not in before and at + PAST <= now)
    # one the chat moved or cancelled, told of again by an announcement read since (by another character)
    st.dropped_at -= {at for n, at in st.times.items() if n > st.dropped_after}
    st.seen = seen
    return seen


def _newest(b: Bot) -> int:
    got = b.a.json("notices")
    n = got.get("announcement") if jsonio.is_object(got) else None
    return n if isinstance(n, int) and not isinstance(n, bool) else 0


def quiet(b: Bot, what: str = "quiet_ms") -> float | None:
    """Seconds since the server last sent anything (or last answered a request: "answered_ms"), None
    when the agent can't tell."""
    if int(getattr(b, "agent_version", 0) or 0) < AGENT:
        return None
    got = b.a.json("notices")
    ms = got.get(what) if jsonio.is_object(got) else None
    return ms / 1000.0 if isinstance(ms, (int, float)) and not isinstance(ms, bool) and ms >= 0 else None


def hear(b: Bot) -> None:
    """The game's own chat lines about a restart, into the log and said once each (never a player's),
    and the restart they tell of kept (_heard)."""
    st = state(b)
    first = st.chat is None
    since = st.chat or 0
    st.chat, lines = teamlead.game_chat_aged(b, since)
    if st.chat < since:                # a game opened again: its agent counts the lines from nothing
        st.chat, lines = teamlead.game_chat_aged(b, 0)
    now = b.clock.time()
    for line, age in lines:
        if SAYS.search(line):
            if not first:              # (the lines from before the run tell the time, not the log)
                b.log(_("the game says: {line}", line=line), speak=line not in st.heard)
            st.heard.add(line)
            _heard(b, st, line, now - age, first)


def _heard(b: Bot, st: State, line: str, when: float, first: bool = False) -> None:
    """A line of the game's about the server, which came at `when`: the restart it tells of - now, for
    "about to shut down" - or one moved or cancelled. Kept for this run only: every character of the
    server is sent the same lines. A run's first reading is of the lines from before it, which the
    agent keeps through a restart: a restart they tell of whose time has gone by is over by now (the
    run can read the game), and "about to shut down" among them is long past."""
    now = b.clock.time()
    if notice.shutting_down(line):
        # (read only after the server came back - after a cut the run came through, or in a new run's first
        # reading of the lines from before it - it says nothing now)
        if not first and when >= st.back_at and when + LATE > now:
            st.now_at.add(when)
        return
    at = notice.restart_in(line, when, CHAT_NEAR)
    if at is not None:
        if at + (PAST if first else LATE) <= now:
            return                     # a restart that has come and gone
        if notice.MOVED.search(line):  # "postponed to 8:00 am": the time it had before is no more
            _drop(st, {t for t in _ats(st) if t != at and abs(t - at) <= SAME and t not in st.over})
        st.heard_at.add(at)
        st.dropped_at.discard(at)
    elif notice.cancels(line):
        pending = {t for t in _ats(st) if t + LATE > now and t not in st.over}
        if pending:
            _drop(st, pending)
            b.log(_("the server's restart is cancelled, the game says"), speak=True)


def _drop(st: State, times: set[float]) -> None:
    """Restarts the chat has moved or cancelled, until an announcement newer than any known now tells of them."""
    st.dropped_at |= times
    st.dropped_after = max(st.dropped_after, st.seen, st.done, max(st.times, default=0))


def _tell(b: Bot, st: State) -> None:
    """Say the next restart: once when it is first known, then each TELL before it."""
    at = next_at(b)
    if at is None:
        return
    left = at - b.clock.time()
    due = [before for before in (float("inf"), *TELL) if left <= before and (at, before) not in st.told]
    if not due or left <= 0:
        return
    st.told.update((at, before) for before in due)
    b.log(_("the server restarts at {time} (in {left}): farming until then", time=hour(at), left=_left(left)),
          speak=True)


def _left(seconds: float) -> str:
    minutes = max(1, round(seconds / 60))
    if minutes < 60:
        return _("{n} min", n=minutes)
    return _("{h} h {m} min", h=minutes // 60, m=minutes % 60)


# ------------------------------------------------------------------ the notices menu
Entry = tuple[int, float | None]          # (number, when it was issued)
Window = dict[str, Any]                   # what `dialog` answers: "open" windows, the "top" one's rows


def _read_new(b: Bot, st: State, seen: int, newest: int) -> None:
    """Open the notices, read the new announcements, close them again."""
    if st.trying != newest:
        st.trying, st.tries = newest, 0
    found: Times = {}
    dropped: set[int] = set()
    try:
        done = _open(b) and _read_each(b, seen, newest, found, dropped)
    except Interrupted:
        st.next_look = b.clock.time() + AGAIN
        return
    finally:
        b.close_dialogs()
    now = b.clock.time()
    if done:
        st.done = newest
        st.found.update(found)
        st.dropped_at -= set(found.values())     # (announced anew after the chat moved or cancelled it)
        st.dropped |= dropped
        keep(st.server, newest, found, dropped, now)
        _know(st, now)
        return
    st.tries += 1
    if st.tries >= TRIES:
        st.done = newest          # (not noted as read: another character, or the next run, may have more luck)
        b.log(_("couldn't read the server's announcements (the notices menu): looking again at the next one"))


def _open(b: Bot) -> bool:
    b.close_dialogs()
    b.key(gamekeys.notice_key())
    return _wait(b, lambda d: _with(d, LIST) is not None) is not None and _choose(b, LIST)


def _wait(b: Bot, good: Callable[[Window], bool]) -> Window | None:
    """The window wanted, once it is on top; None when it doesn't come in MENU_WAIT."""
    end = b.clock.time() + MENU_WAIT
    while True:
        d: Window = b.dialog()
        if d.get("top") and good(d):
            return d
        if b.attackers():
            raise Interrupted
        if b.clock.time() >= end:
            return None
        b.sleep(0.15)


def _with(d: Window, cmd: list[int]) -> tuple[int, int] | None:
    """Where the entry with this command is: the menus are known by their commands, not their words."""
    for r, row in enumerate(teamlead.rows(d.get("top"))):
        for c, e in enumerate(row):
            if e and teamlead.cmd_of(e) == cmd:
                return r, c
    return None


def _choose(b: Bot, cmd: list[int]) -> bool:
    d: Window = b.dialog()
    where = _with(d, cmd)
    return where is not None and menus.choose_at(b, d["top"], *where)


def _is_text(d: Window) -> bool:
    """An announcement's own window: over the list, nothing in it to choose but its last line, "return".
    Another window may come up just then (an invitation), and is none."""
    cells = [e for row in teamlead.rows(d.get("top")) for e in row if e]
    return (int(d.get("open") or 0) >= 2 and len(cells) >= 2 and not any(teamlead.cmd_of(e) for e in cells)
            and cells[-1].get("flags") == RETURN)


def entries(b: Bot, d: Window) -> list[Entry]:
    """The announcements of the list, newest first: each one's line has its number in its command, the
    line under it says when it was issued."""
    lines = [(teamlead.cmd_of(row[0]), " ".join(b.entry_texts(row[0])))
             for row in teamlead.rows(d.get("top")) if row and row[0]]
    return [(cmd[2], notice.issued_at(lines[i + 1][1]) if i + 1 < len(lines) else None)
            for i, (cmd, _text) in enumerate(lines) if len(cmd) == 3 and cmd[:2] == TEXT]


def _read_each(b: Bot, seen: int, newest: int, found: Times, dropped: set[int]) -> bool:
    """The new announcements, each opened for its full text (the list cuts them after some 50
    characters, "Dear Players" included). False when the menu didn't come."""
    d = _wait(b, lambda d: any(n == newest for n, _at in entries(b, d)))
    if d is None:
        return False
    now = b.clock.time()
    new = [(n, at) for n, at in entries(b, d) if n > seen and (at is None or now - at <= OLD)]
    for number, issued in new[:MOST_READ]:
        text = _text_of(b, [*TEXT, number])
        if text is None:
            return False
        at = notice.restart_in(text, now if issued is None else issued)
        if at is not None:
            found[number] = at
        elif notice.cancels(text):
            dropped.add(number)
            b.log(_("the server's restart is cancelled, its announcement says"), speak=True)
        elif notice.unclear(text):
            b.log(_("an announcement about the server wasn't understood: {line}", line=text[:400]), speak=True)
    return True


def _text_of(b: Bot, cmd: list[int]) -> str | None:
    """The full text of one announcement of the list, which is on top again after; None when it didn't
    come (asked again, as every menu of the game's: one in a while never does)."""
    for _ask in range(TRIES):
        if _wait(b, lambda d: _with(d, cmd) is not None) is None or not _choose(b, cmd):
            return None
        d = _wait(b, _is_text)
        if d is not None:
            cells = [e for row in teamlead.rows(d["top"]) for e in row if e][:-1]
            b.key(b.p.get("esc_key", "esc"))
            return " ".join(t for e in cells for t in b.entry_texts(e))
    return None


# ------------------------------------------------------------------ the server not there
# the agent's own words (AutomaticLogin.status) for a login that failed because nobody was there
DOWN = (N_("the server doesn't answer"), N_("the server sent nothing"), N_("waiting in the server's queue"),
        N_("timed out waiting for character picker"))


def no_server(why: str) -> bool:
    """Does this failed login mean that the server isn't there (or not for us yet: its queue)?"""
    return why in DOWN


# ... and for one that wasn't tried, as another was under way: it tells nothing about the server
UNDER_WAY = (N_("a login by hand is under way"), N_("the game is connecting again by itself"))
UNDER_WAY_MOST = 600.0      # that other login is left to end this long where nothing else limits it


def in_words(why: str) -> str:
    """Why a login failed, for the log: in the player's language when it is one of these."""
    return _(why) if why in DOWN or why in UNDER_WAY else why


def undecided(why: str) -> bool:
    """Was no login tried, because the player's (or the game's own) is under way?"""
    return why in UNDER_WAY


def sit(seconds: float, wait: Callable[[float], object], link: GameLink) -> bool:
    """Wait, asking the agent something now and then: it drops a link that asks nothing for two
    minutes. wait(seconds) is true when the run is stopped, which ends it: True then."""
    while seconds > 0:
        if wait(min(seconds, KEEPALIVE)):
            return True
        seconds -= KEEPALIVE
        link.send("version")
    return False


class Outage:
    """The server is away (a restart, a crash - or the player's internet, which looks the same from
    here): tried again further and further apart, for up to MOST seconds."""

    MOST = 6 * 3600.0
    ANSWERS = 300.0         # it answers but the login fails this long: the game is opened again

    def __init__(self, now: float) -> None:
        self.since = now
        self.answered: float | None = None
        self.shown = ""                         # what the game had on the screen at the last try
        self.no_internet = False                # Windows said there was none, and that was said

    def say(self, log: Callable[..., object], first: str | None = None) -> None:
        """Tell of the computer's internet going or coming back during the wait, once each (netstate).
        first: the line the wait begins with when the internet isn't what is wrong."""
        down = netstate.down()
        if down and not self.no_internet:
            self.no_internet = True
            first = _("the internet connection is down: waiting for it to come back")
        elif down is False and self.no_internet:
            self.no_internet = False
            first = _("the internet connection is back: waiting for the server")
        if first:
            log(first, speak=True)

    def back_words(self, minutes: int) -> str:
        """The server is back: what was said to be wrong is what is said to be over."""
        if self.no_internet:
            return _("the internet connection is back after {n} minutes: going on", n=minutes)
        return _("the server is back after {n} minutes: going on", n=minutes)

    def gap(self, now: float) -> float:
        """Seconds to the next try: 10 for five minutes, a minute up to half an hour, then five."""
        away = now - self.since
        return 10.0 if away < 300 else 60.0 if away < 1800 else 300.0

    def stuck(self, now: float, down: bool) -> bool:
        """A try failed: is the trouble ours by now, the server answering all along?"""
        if down:
            self.answered = None
            return False
        if self.answered is None:
            self.answered = now
        return now - self.answered >= self.ANSWERS

    def over(self, now: float) -> bool:
        return now - self.since >= self.MOST
