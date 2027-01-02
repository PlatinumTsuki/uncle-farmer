"""Character chain (Run, Character chain): several characters farm one after the other in one game.

Each row is a character and what it does: a plan, its Autopilot day, or Gathering. The chain
takes the first row not done this game day (00:00 GMT), logs the character in the game out (the
setting menu's Switch account, as `wait` does) when it isn't that row's, and starts the row's run,
which logs the row's character in by itself (the saved account, as a schedule does). A run that
ends by itself marks its row done for the day; the next row follows. Stop ends the whole chain.
A run that failed (an error, an account the game doesn't have) leaves its row undone and the chain
goes on; a row that fails TRIES times in one chain is left for the day. A character whose account
stays in use for as long as the chain waits goes to the end of the chain for one more try, and is left
for the day only if it is still in use then (put_at_end). A row done while its drop
time had more than REDO_SPARE left past what is kept (its plan ended early) is done again, at most
REDO_MOST times a day, once every other row is done - the drop time is what the day is for.

The rows and the choice at the end (stay logged in, or close the game) are in chain.json beside the
schedules; the marks in profiles/_chain_done.json, for the game's day only. Saving the chain keeps what
the file holds that this version can't use: keys it doesn't know, rows it can't run (keepkeys.py).

A row whose plan was deleted is left out for the day, before the game's character is changed for it
(Row.lost): the chain doesn't log a character out for a row with nothing to run.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, cast

from .. import applog, daily, jsonio as json, keepkeys, lostmark, paths, settings

CHAIN_FILE = os.path.join(paths.APP, "chain.json")
DONE_FILE = "_chain_done.json"         # in the profiles folder
ENDS = ("stay", "close")
GATHERING = ("tool", "gather")
TRIES = 2                              # failed runs of a row in one chain before it is left for the day
REDO_SPARE = 600.0                     # seconds of drop time left past the kept time: done again
REDO_MOST = 2                          # ... at most this many times a game day
_lock = threading.Lock()


@dataclass(frozen=True)
class Row:
    """One character and what it does: "plan" (with its name), "autopilot", or "gather". lost: the
    plan the row named was deleted, so the chain leaves the row out (engine/lost.py): that "plan:Name",
    as the row wrote it. A row has no switch of its own, so the mark is what turns it off."""
    profile: str
    do: str
    plan: str = ""
    lost: str = ""


def _rows(raw: object) -> list[Row]:
    out: list[Row] = []
    for r in cast("list[object]", raw) if isinstance(raw, list) else []:
        if not json.is_object(r) or not r.get("profile"):
            continue
        do = str(r.get("do") or "")
        if do in ("autopilot", "gather") or (do == "plan" and r.get("plan")):
            lost = r.get(lostmark.KEY)
            out.append(Row(str(r["profile"]), do, str(r.get("plan") or ""),
                           lost if do == "plan" and lostmark.valid(lost) else ""))
    return out


def load() -> tuple[list[Row], str]:
    """(the rows, what happens at the end: "stay" or "close")."""
    try:
        got = json.read(CHAIN_FILE, None)       # (waits out a file another program holds for a moment)
    except (OSError, ValueError):
        return [], "stay"
    if not json.is_object(got):
        return [], "stay"
    end = str(got.get("end") or "stay")
    return _rows(got.get("rows")), end if end in ENDS else "stay"


def _usable(raw: object) -> bool:
    """Whether this version can run the row the file holds (what load() would give a Row for)."""
    return bool(_rows([raw]))


def save(rows: list[Row], end: str) -> None:
    """Write the chain (whole or not at all: a cut leaves the old chain). What the file holds now that this
    version can't use stays in it: a key of the file or of a row it doesn't know (a row's go with the row
    of the same character, also when the player changed what it does), a row it can't use (kept where it was:
    next to the row that came before it), the file's format number when it is a newer one, and an `end`
    this version doesn't know while the window still shows the "stay" that stands for it. The file is read
    again under its lock, so what another writer put there since the window opened is kept."""
    with _lock, json.lock_for(CHAIN_FILE):
        old = keepkeys.on_file(CHAIN_FILE, ("rows",))
        kept: object = old.get("rows") if old else None
        have = [r for r in (kept if json.is_array(kept) else []) if _usable(r)]
        pairs = keepkeys.match([r.profile for r in rows], [str(r["profile"]) for r in have], settings.same_character)
        written: list[dict[str, Any]] = []
        at: dict[int, int] = {}                       # a row the file holds -> where it is written now
        for n, (r, p) in enumerate(zip(rows, pairs)):
            mine = {"profile": r.profile, "do": r.do, **({"plan": r.plan} if r.do == "plan" else {}),
                    **({lostmark.KEY: r.lost} if r.lost and r.do == "plan" else {})}
            was = have[p] if p is not None else None
            # the plan and its mark belong to a plan row: left on another kind of row they are keys this version
            # doesn't use, kept; the ones of a plan row that was changed into another kind go with the plan
            was_do: object = was.get("do") if json.is_object(was) else None
            known = ("profile", "do", "plan", lostmark.KEY) if r.do == "plan" or was_do == "plan" else ("profile", "do")
            written.append(keepkeys.carry(mine, was, known))
            if was is not None:
                at[id(was)] = n
        woven = keepkeys.weave(written, kept, _usable, lambda x: at.get(id(x)))
        shown = end if end in ENDS else "stay"
        raw_end: object = old.get("end") if old else None
        if shown == "stay" and old and "end" in old and str(raw_end or "stay") not in ENDS:
            shown = raw_end                           # (load() read it as "stay": that is not a choice to change it)
        body: dict[str, Any] = {"format": keepkeys.format_of(old), "end": shown, "rows": woven}
        body.update(keepkeys.unknown(old, ("format", "end", "rows")))
        if len(woven) > len(written):
            applog.write("chain.json: %d row(s) this version can't use were kept as they are" % (len(woven) - len(written)))
        keepkeys.write(CHAIN_FILE, body, indent=2)


def edit_rows(change: Callable[[dict[str, Any]], bool]) -> int:
    """Change rows of chain.json where they stand: change(row) edits a row's JSON in place and says whether
    it did. Every other row, and every key this version doesn't know in a row or in the file, stays as it
    was (save() writes only what a Row holds). How many rows changed; OSError when the file can't be read
    or written, ValueError when it is broken (nothing is written then). For what a deleted plan leaves
    behind (engine/lost.py), which is done on a chain a player may have written with a newer version."""
    changed = 0

    def apply(got: dict[str, Any]) -> bool:
        nonlocal changed
        rows = got.get("rows")
        for row in rows if json.is_array(rows) else []:
            if json.is_object(row) and change(row):
                changed += 1
        return changed > 0
    with _lock:
        raw: object = json.read(CHAIN_FILE, None)      # (a broken file raises here, before anything is copied aside)
        if not json.is_object(raw):
            return 0                 # no chain (or one that holds something else): there is no row to change
        json.update_object(CHAIN_FILE, apply, indent=2)
    return changed


# ---------------------------------------------------------------- the day's marks
def _marks() -> dict[str, dict[str, Any]]:
    """{profile: {"spare": seconds of drop time left past the kept time, "redone": n}} for today."""
    try:
        got = json.read(os.path.join(paths.PROFILES, DONE_FILE), None)
    except (OSError, ValueError):
        return {}
    if not json.is_object(got) or got.get("day") != daily.game_day():
        return {}
    done = got.get("done")
    if not json.is_object(done):
        return {}
    return {str(k): v for k, v in done.items() if json.is_object(v)}


def _write(marks: dict[str, dict[str, Any]], keep_odd: bool = True) -> None:
    """Write today's marks. What the file holds for today that this version doesn't know stays in it: its other
    keys (a newer version's) and the entries of `done` that aren't marks it reads (not with keep_odd False: that
    is clear(), which empties the day's list). A new day starts a file of its own, as ever: what an older day's
    file held was about that day."""
    path = os.path.join(paths.PROFILES, DONE_FILE)
    day = daily.game_day()
    try:
        with json.lock_for(path):
            try:
                on_file: object = json.read(path, None)
            except (OSError, ValueError):
                on_file = None
            today = on_file if json.is_object(on_file) and on_file.get("day") == day else {}
            done: object = today.get("done")
            odd = {k: v for k, v in done.items() if k not in marks and not json.is_object(v)} \
                if keep_odd and json.is_object(done) else {}
            json.save(path, {"day": day, "done": {**marks, **odd}, **keepkeys.unknown(today, ("day", "done"))}, indent=1)
    except OSError:
        pass


def done_today() -> dict[str, dict[str, Any]]:
    with _lock:
        return _marks()


def mark(profile: str, spare: float | None = None) -> None:
    """The row's character is done for the game day (spare: its drop time left past the kept
    time when its run ended, None when not known). The keys this version doesn't know in the
    character's mark stay in it."""
    with _lock, json.lock_for(os.path.join(paths.PROFILES, DONE_FILE)):
        marks = _marks()
        was = marks.get(profile) or {}
        marks[profile] = {"spare": float(spare) if spare is not None else 0.0,
                          "redone": int(was.get("redone") or 0) + (1 if was else 0),
                          **keepkeys.unknown(was, ("spare", "redone"))}
        _write(marks)


def clear() -> None:
    """Let every character of the chain farm again today."""
    with _lock, json.lock_for(os.path.join(paths.PROFILES, DONE_FILE)):
        _write({}, keep_odd=False)


# ---------------------------------------------------------------- the order
def next_row(rows: list[Row], marks: dict[str, dict[str, Any]], failed: dict[str, int]) -> Row | None:
    """The row the chain does next: the first not done today (and not failed TRIES times in this
    chain), else the first done one with enough drop time left to be done again; None when the day
    is over for every row."""
    for r in rows:
        if r.profile not in marks and failed.get(r.profile, 0) < TRIES:
            return r
    for r in rows:
        m = marks.get(r.profile)
        if (r.do != "gather" and m and float(m.get("spare") or 0) > REDO_SPARE and int(m.get("redone") or 0) < REDO_MOST
                and failed.get(r.profile, 0) < TRIES):
            return r
    return None


def put_at_end(state: State, profile: str) -> bool:
    """A character whose account stayed in use for the whole wait goes to the end of this chain's order, for
    one more try: False when it was put there before (it is left out then). The saved chain keeps its own
    order."""
    if profile in state.put_off:
        return False
    state.put_off.add(profile)
    state.rows = sorted(state.rows, key=lambda r: r.profile == profile)      # (stable: the others keep their order)
    return True


# ---------------------------------------------------------------- what a run's end means
@dataclass
class State:
    """A chain going on one game."""
    pid: int
    rows: list[Row]
    end: str = "stay"
    current: Row | None = None
    phase: str = ""                    # "logout" while the game is logged out, "run" while a row runs, "held"
    held: float = 0.0                  # ... while the current row waits for its account, since then
    held_row: str = ""                 # that row's character
    held_why: str = ""                 # what was last said of the wait
    failed: dict[str, int] = field(default_factory=lambda: dict[str, int]())
    advance: bool = False              # `next` by private message: this row is done, go on
    waiting: float = 0.0               # a lost game being opened again since then (0: not waiting)
    # characters whose row's run lost its game, so that a new try carries on from there: (the key the run's
    # place is saved under, what Gathering keeps of it - the bag it began with)
    kept: dict[str, tuple[str, dict[str, Any]]] = field(default_factory=lambda: dict[str, tuple[str, dict[str, Any]]]())
    # places kept in the file for a new try alone, as kept then: taken away when the chain ends first
    own_places: dict[str, dict[str, Any]] = field(default_factory=lambda: dict[str, dict[str, Any]]())
    put_off: set[str] = field(default_factory=lambda: set[str]())    # characters put at the end once (put_at_end)
    gather_only: bool = False          # a row's dungeons took the chain past the reset: nothing more farms
    lost_game: bool = False            # its game was lost with the row given up: another one for the next row
    opening: float = 0.0               # ... waited for since then
    since: float = 0.0                 # when the phase began (the watch's clock)
    missing: int = 0                   # game list readings in a row without the chain's game
    stop: threading.Event = field(default_factory=threading.Event)   # set when the chain ends: ends a logout going on a worker


def after_run(state: State, stopped: bool, ended_by_itself: bool, game_lost: bool, spare: float | None,
              end_kind: str = "") -> str:
    """What the chain does once the run of its current row has ended: "next" (go on), "wait" (its
    lost game is being opened again: the carried-on run's end decides), "stop" (the player stopped
    it, called the character away, or took the game, or it is stuck in a danger zone), or "over" (the
    day's farming is over). The
    row's mark is made here."""
    row = state.current
    advance, state.advance = state.advance, False
    if row is None:
        return "next"
    if advance:
        mark(row.profile, 0.0)
        return "next"
    if stopped or end_kind in ("player", "called_away", "stuck"):
        return "stop"
    if end_kind == "day_over":
        return "over"
    if end_kind == "refused":                    # nothing of it could be farmed: both tries at once
        state.failed[row.profile] = TRIES
        return "next"
    if end_kind == "done":                       # its drop time or level rule: nothing more today
        mark(row.profile, 0.0)
        return "next"
    if ended_by_itself:
        mark(row.profile, spare)
        return "next"
    if game_lost:
        return "wait"
    state.failed[row.profile] = state.failed.get(row.profile, 0) + 1
    return "next"
