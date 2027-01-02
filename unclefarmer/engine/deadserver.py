"""A server that died with the connection still open.

When the server crashes or restarts, the game doesn't put anyone out: the world stays on the screen
and our own character still walks in it, but no hit lands, no door opens and no NPC answers. Usually
the connection closes within seconds, which the agent sees (`mem`: noworld). In the crash of
2026-12-01 it stayed open for an hour and a half: three farms went on hitting monsters that weren't
there, then stopped for want of kills and tried to walk home.

So the server is judged by its answers. A run asks for our HP and MP every few seconds, and the agent
keeps when the last answer to such a request came (`notices`: answered_ms - numbers, the same in every
language). With none for SILENT seconds it is asked again every ASK_GAP; still nothing for DEAD seconds
means nobody is there. In a dungeon that takes longer, as logging out of one may cost the visit.

Then the bot does what a player does: the setting menu's Switch account (logout), which works without
a server. The game only forgets its connection there and leaves it to the server to close, so the agent
closes it; when the menu can't be had, that alone is what ends the dead world. Either way the game is then
as after any lost connection, and the wait for the server is the same (restarts.Outage): a login tried
further and further apart, with no key pressed, until the character is back.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .. import netstate, settings
from ..i18n import _
from . import logout, restarts
from .botparts.base import GameBroken, GameLost, Stopped, WrongCharacter

if TYPE_CHECKING:
    from .bot import Bot

LOOK_EVERY = 10.0       # seconds between two looks while all is well
SILENT = 30.0           # no answer for this long: the server is asked
ASK_GAP = 5.0           # ... again after this many seconds ...
DEAD = 60.0             # ... and with no answer for this long after the first of them, it is dead
DEAD_INSIDE = 180.0     # the same in a dungeon
ASKS = 6                # requests that went unanswered, at least
GAP = 30.0              # this long without a look (a pause, the PC asleep): the count starts again
ALIVE = 60.0            # back in within this long of logging out: the server may have been there all along
WRONG = 2               # this many such logouts while it still sent things: the run judges it no more ...
QUICK = 3600.0          # ... and as many from a silent one (a short cut): no more for this long
GONE_WAIT = 15.0        # seconds for the ended connection to show (the agent takes 5 to be sure)


@dataclass
class Watch:
    """The requests that went unanswered (b.server_watch)."""
    last: float = 0.0
    since: float | None = None
    asks: int = 0
    leaving: bool = False
    wrong: int = 0
    quick: tuple[float, ...] = ()

    def again(self) -> None:
        self.since, self.asks = None, 0

    def trusted(self, now: float) -> bool:
        """Is a missing answer still taken for a dead server, after the logouts it turned out not to be?"""
        return self.wrong < WRONG and len([t for t in self.quick if now - t < QUICK]) < WRONG


class Alive(Exception):
    """The server answers again: nothing to wait for."""


def watch(b: Bot) -> Watch:
    st = b.__dict__.get("server_watch")
    if not isinstance(st, Watch):
        st = b.__dict__["server_watch"] = Watch()
    return st


def _not_now(b: Bot, st: Watch) -> bool:
    """Nothing to find out: the server is being waited for already, the character is someone else's just
    now, it couldn't be brought back (its id isn't known), or the player is at the keyboard (the walking
    assistant)."""
    back = b.__dict__.get("take_back")
    return (st.leaving or not st.trusted(b.clock.time()) or b.__dict__.get("outage") is not None or (back is not None and back.out)
            or b.paused.is_set() or bool(getattr(b, "_once", "")) or getattr(b, "player_here", False)
            or getattr(b, "reconnect", None) is None or logout.waiting(b) is not None
            or not settings.profile_id(getattr(b, "profile_key", None) or ""))


def look(b: Bot) -> float:
    """Does the server still answer? Seconds until the next look. A dead one is waited for in here."""
    st, now = watch(b), b.clock.time()
    if now - st.last > GAP:
        st.again()
    st.last = now
    silent = None if _not_now(b, st) else restarts.quiet(b, "answered_ms")
    if silent is None or silent < SILENT:       # (None too when it never answered one: nothing to judge by)
        st.again()
        return LOOK_EVERY
    if st.since is not None and st.asks >= ASKS and now - st.since >= _limit(b):
        st.again()
        _leave(b, st, silent)
        return LOOK_EVERY
    if b.a.send("ask vitals") not in ("asked", "error: too soon"):
        st.again()                              # nothing went out, so no answer is missing
        return LOOK_EVERY
    if st.since is None:
        st.since = now
    st.asks += 1
    return ASK_GAP


def _limit(b: Bot) -> float:
    return DEAD_INSIDE if getattr(b, "in_instance", False) else DEAD


def settle(b: Bot) -> bool:
    """A run stopped itself (an NPC that didn't answer, a door that didn't open...): was it the server?
    Asked at once; a live one answers in a moment. True when it was dead, waited for, and is back."""
    if int(getattr(b, "agent_version", 0) or 0) < restarts.AGENT or _not_now(b, watch(b)):
        return False
    began, asks = b.clock.time(), 0
    while True:
        said = b.a.send("ask vitals")
        if said not in ("asked", "error: too soon"):
            return False
        asks += 1
        again = b.clock.time() + (ASK_GAP if said == "asked" else 1.2)
        while b.clock.time() < again:
            if b.clock.wait(b.stop_event, 0.25):
                return False
            silent = restarts.quiet(b, "answered_ms")
            if silent is None or silent <= b.clock.time() - began:
                return False
            if asks >= ASKS and b.clock.time() - began >= _limit(b):
                if logout.gone(b.a.json("mem state")):
                    b.me()                  # (its connection closed meanwhile: waited for there)
                    return True
                return _leave(b, watch(b), silent)


def _leave(b: Bot, st: Watch, silent: float) -> bool:
    """Out of the dead world, then the wait for the server. False when there was none after all."""
    if "error" in b.a.json("mem self"):
        return False                # the connection closed by now: what _read waits for
    heard = restarts.quiet(b)
    sending = heard is not None and heard < SILENT
    b.log(_("the internet connection is down: logging out of the game") if netstate.down() else
          _("the server has answered nothing for {n} seconds: logging out of the dead game", n=round(silent)))
    b.let_go()
    st.leaving = True
    try:
        why = _out(b)
    except Alive:
        b.log(_("the server answers again: going on"))
        return False
    finally:
        st.leaving = False
    if why:             # the game itself hangs: closed and opened again (not "back on line": its dead world
        # still shows the character), it waits for the server at its login
        raise GameLost(_("the server answers nothing, and the game couldn't be logged out: {why}", why=why))
    out = b.clock.time()
    b.wait_for_server()
    now = b.clock.time()
    if now - out < ALIVE:
        if sending:
            st.wrong += 1
        else:
            st.quick = (*st.quick[-9:], now)
        if st.wrong >= WRONG and sending:
            b.log(_("the server was there after all: the bot won't log out for missing answers again in this run"))
    return True


def _out(b: Bot) -> str | None:
    """Switch account, as the player does it; the dead connection ended either way. None once out, else
    why not. Alive when the server is back meanwhile."""
    moves = b.pause_moves
    why = _menu(b) if logout.account(b) is not None else _("no saved account")
    if why is not None and b.pause_moves != moves:
        raise Alive                 # (the connection closed under the menu, and was waited for there)
    ended = b.a.send("endconnection")
    if why is None:
        return None
    if ended == "refused: the server answers":
        b.close_dialogs()
        raise Alive
    b.log(_("Couldn't log out: {why}", why=why))
    end = b.clock.time() + GONE_WAIT
    while b.clock.time() < end:
        if logout.gone(b.a.json("mem state")):
            return None
        b.sleep(0.5)
    return ended


def _menu(b: Bot) -> str | None:
    """The setting menu's Switch account: None once out, else why not - a key the game doesn't take and a
    menu that can't be read included, as the agent can still end the connection."""
    for _try in range(3):           # (no key goes past an open text box; wait_keys_free would wait for ever)
        box = b.a.json("input")
        if not box.get("open") or box.get("mode") == 3:
            break
        b.a.send("typeesc")
        b.sleep(0.2)
    else:
        return _("a text box is open in the game")
    over = b.daily_done
    try:
        return logout.log_out(b)
    except (GameLost, GameBroken, WrongCharacter):
        raise
    except Stopped as e:
        if b.stop_event.is_set() or b.daily_done != over:
            raise                   # Stop, or the day's end, which comes only once
        return str(e)
