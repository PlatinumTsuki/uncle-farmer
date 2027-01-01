"""Walking on after a cast: the client's own pause ends at once (the agent's `freewalk`, agent 91).

After each of our casts the client holds our character still for about 0.45 s, whatever key is held
(read in its code, 2026-12-30: the server has no part in it). The agent can end that pause as soon as
it is up. Who asks it to, and when, is wanted()'s to say, and nobody else's.

A connection asks once. The agent keeps it for as long as one connection that asked is open, as it
does the keys held, so it is over with the run or with Uncle Farmer, however that ended. Our
character's own reading says whether it is on ("freewalk" in `mem self`): it is asked for again only
when the agent dropped it (another login). A normal client never makes a step in that pause, so the
server may not take one and put us back where it had us: the agent counts that, and once it is too
often it refuses, to every connection, until the next login. Should the server end the connection
instead, the agent refuses from the second time on, until the game is started again. Said aloud once
here: only that "Attack while moving" is off, and until when. An error (the game isn't as the agent
expects) is no server's no: no login changes it, so it is "until the game is started again" and this
run asks no more. An error that only says our character isn't in the world is no word on the walk.

The agent also counts, on or not, how many of our casts were made on the move and how long each
stopped our steps. A farm with it on writes them to the field log (kind "walk"), beside what was
counted before it, and to the run's results. A run without it sends nothing at all."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any

from .. import applog, jsonio, settings
from ..clock import clock_for
from ..i18n import _
from ..link import AgentError, GameLink
from .botparts.base import AGENT_PATIENCE

if TYPE_CHECKING:
    from .bot import Bot

AGENT = 91               # the agent's `freewalk`
ASK_AGAIN = 5.0          # seconds to the next asking after one that failed, or was dropped
REST = 300.0             # ... once the server, or this game, won't have it
# the agent's answers that no asking again changes for now
PUT_BACK = "refused: the server"         # it puts our character back: until the next login
LOST = "refused: the connection"         # it was lost right after such steps, twice: until the game is started again
BROKEN = "error:"                        # this game isn't as the agent expects: the same, and not asked again
FAILED = "error: it failed"              # ... its call into the game keeps failing: the agent says so, no second try
# ... unless it only says our character is between two maps, or logged out: nothing about the walk
AWAY = ("error: nowin", "error: noworld", "error: noplayer", "error: busy")
NOTE_EVERY = 600.0       # seconds between two field log lines of a farm
# the agent's counts, and the run's results' names for them
COUNTS = {"casts": "own_casts", "moving": "casts_moving", "stood": "casts_held", "stood_ms": "held_ms",
          "ended": "pauses_ended", "put": "placed", "back": "put_back"}


def wanted(profile: Mapping[str, Any], agent: int) -> tuple[bool, str]:
    """Whether a run's or a tool's connection asks for the pause to be skipped, and why (or why not). The
    one place that decides. Only they ask: by hand the game keeps its pause, as it does while a run is
    paused (paused)."""
    if agent < AGENT:
        return False, "older agent"
    if not profile.get("shoot_while_walking", False):
        return False, "box unticked"
    return True, "box ticked, run going"


class FreeWalk:
    """One connection's side of it."""

    def __init__(self, link: GameLink, log: Callable[..., object]) -> None:
        self.link, self.log = link, log
        self.asked = False          # this connection asked, and got it
        self.on = False             # as the last reading of our character says
        self.ask_at = 0.0           # not asked before this
        self.misses = 0
        self.said = False

    def keep(self, want: bool, me: Mapping[str, Any], now: float) -> None:
        """After every reading of our character: nothing is sent while things are as wanted."""
        self.on = bool(me.get("freewalk"))
        if not want:
            self.stop()
        elif not (self.asked and self.on) and now >= self.ask_at:
            self.ask(now)

    def stop(self) -> None:
        """Off, if this connection has it on; asked for again at the next reading that wants it."""
        if self.asked:
            self.asked = self.on = False
            self.ask_at = 0.0
            self.link.send("freewalk off")

    def ask(self, now: float) -> None:
        reply = self.link.send("freewalk on")
        self.asked = self.on = reply == "on"
        self.ask_at = now + ASK_AGAIN
        if self.on:
            self.misses, self.said = 0, False
            return
        if reply.startswith(AWAY):
            return
        self.misses += 1
        if not reply.startswith((PUT_BACK, LOST, FAILED)) and self.misses < AGENT_PATIENCE:
            return
        # after an error, never again: it could come back with nothing said, long after "it is off"
        self.ask_at = math.inf if reply.startswith(BROKEN) else now + REST
        if not self.said:
            self.said = True
            applog.field({"kind": "walk refused", "why": reply})      # (the agent's own words, for the logs)
            self.log(self.why_not(reply), speak=True)

    @staticmethod
    def why_not(reply: str) -> str:
        """Only that the box is off, and until when: nothing of how the walking is done."""
        if reply.startswith((LOST, BROKEN)):
            return _("\"Attack while moving\" is off until the game is started again")
        return _("\"Attack while moving\" is off until the next login")


# ------------------------------------------------------------------ a run's bot

class Box:
    """"Attack while moving" in the character's saved settings, while a run goes on. A run keeps the
    settings it began with; but this box is about how the game itself behaves, so it is ticked or
    unticked for a run under way as well, within EVERY seconds."""
    EVERY = 5.0

    def __init__(self, key: str) -> None:
        self.key, self.saved = key, settings.SavedProfile()
        self.look_at = 0.0
        self.ticked = self.read()

    def read(self) -> bool | None:
        profile = self.saved.read(self.key)
        return None if profile is None else bool(profile.get("shoot_while_walking", False))

    def changed(self, now: float) -> bool | None:
        """How it is now, when the player just changed it; else None."""
        if now < self.look_at:
            return None
        self.look_at = now + self.EVERY
        was, ticked = self.ticked, self.read()
        if ticked is None:
            return None                       # (can't be read right now)
        self.ticked = ticked
        return ticked if was is not None and ticked != was else None


def start(b: Bot) -> None:
    """A run's bot is set up: from now on, for all the run does."""
    key: str | None = getattr(b, "profile_key", None)
    if key and agent_of(b) >= AGENT:
        b.free_walk_box = Box(key)
    _ask(b)


def _ask(b: Bot) -> None:
    want, _why = wanted(b.p, agent_of(b))
    if want and getattr(b, "free_walk", None) is None:
        b.free_walk = FreeWalk(b.a, b.log)
        b.free_walk.ask(clock_for(b).time())


def agent_of(b: Bot) -> int:
    return int(getattr(b, "agent_version", 0) or 0)


def look(b: Bot, me: dict[str, Any] | None) -> None:
    """At every reading of the world."""
    box: Box | None = getattr(b, "free_walk_box", None)
    if box is not None and me is not None:
        ticked = box.changed(clock_for(b).time())
        if ticked is not None:
            settings.set_not_saved(b.p, "shoot_while_walking", ticked)      # (the player saved it already)
            _ask(b)
    state: FreeWalk | None = getattr(b, "free_walk", None)
    if state is not None and me is not None:
        state.keep(wanted(b.p, agent_of(b))[0], me, clock_for(b).time())


def paused(b: Bot) -> None:
    """The run is paused: the game is the player's, its pause after a cast with it."""
    state: FreeWalk | None = getattr(b, "free_walk", None)
    if state is not None:
        state.stop()


def on(b: Bot) -> bool:
    state: FreeWalk | None = getattr(b, "free_walk", None)
    return state is not None and state.on


def refused(b: Bot) -> bool:
    """The walk was refused and the player told so; not any more once it is taken again."""
    state: FreeWalk | None = getattr(b, "free_walk", None)
    return state is not None and state.said


# ------------------------------------------------------------------ what came of it

def count(b: Bot, map_id: int) -> Count | None:
    """This farm's counts, only where the pause is skipped: any other run asks the agent nothing."""
    return Count(b, map_id) if getattr(b, "free_walk", None) is not None else None


class Count:
    """The agent's counts over one farm: a field log line every NOTE_EVERY seconds and one at its end.
    The first line also has what the agent had counted before this farm, since the game started
    ("before"): farmed without the box until then, that is what to hold these against."""

    def __init__(self, b: Bot, map_id: int) -> None:
        self.map_id = map_id
        self.at = clock_for(b).time()
        self.kills = b.kills
        self.was = self.before = read(b)

    def note(self, b: Bot, final: bool = False) -> None:
        now = clock_for(b).time()
        if not final and now - self.at < NOTE_EVERY:
            return
        got = read(b)
        was, self.was = self.was, got
        seconds, self.at = now - self.at, now
        kills, self.kills = b.kills - self.kills, b.kills
        if got is None or was is None:
            return                            # (an older agent, or a reading that failed)
        if got["casts"] < was["casts"]:
            was = dict.fromkeys(COUNTS, 0)    # the game was started again since
        rows = {k: got[k] - was[k] for k in COUNTS}
        if not rows["casts"]:
            return
        row: dict[str, Any] = {
            "kind": "walk", "who": getattr(b, "character", None), "map": self.map_id, "ms": int(now * 1000),
            "s": round(seconds, 1), "kills": kills, "on": on(b), "why": wanted(b.p, agent_of(b))[1], **rows}
        if self.before is not None:
            row["before"], self.before = self.before, None
        applog.field(row)
        tally = getattr(b, "tally", None)
        if tally is not None:
            tally.note_walk({COUNTS[k]: n for k, n in rows.items()})

    def restart(self, b: Bot) -> None:
        """Count from now: what came since the last line was another farm's (one held inside this one,
        engine/dungeonhold), which wrote its own."""
        self.at, self.kills, self.was = clock_for(b).time(), b.kills, read(b)


def read(b: Bot) -> dict[str, int] | None:
    """The agent's counts since the game started, or None."""
    if agent_of(b) < AGENT:
        return None
    try:
        r = b.a.json("freewalk")
    except (AgentError, OSError, ValueError):
        return None                           # (a farm that ends with the game gone still ends)
    if not jsonio.is_object(r) or not r.get("ok"):
        return None
    return {k: v if isinstance(v := r.get(k), int) else 0 for k in COUNTS}
