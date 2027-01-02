"""Reading the game, waiting, the stop flag, phase timing and the chores players ask for.

Part of the Bot class (engine/bot.py), which puts these mixins together; methods call each other
through self whatever part they live in.
"""

from __future__ import annotations

import contextlib
import math
import queue
import time
from collections.abc import Callable, Generator
from typing import TYPE_CHECKING, Any

from ... import gamemem, jsonio
from ...errors import carry_on
from ...i18n import _
from .. import freewalk, hazards, poisonmap, takeback
from .base import (NPC_HP, STOPPING, DayOver, GameBroken, GameLost, PausedUnread, Stopped, WrongCharacter)
from ...clock import Flag, StopFlag
from ...link import GameLink
from .parts import as_bot, Parts

if TYPE_CHECKING:
    from ..bot import Bot

AGENT_HEALTH = 36       # from here the agent counts the game's out-of-memory errors (`health`)
AGENT_ANSWERS = 84      # from here it knows when the server last answered a request (`notices`)
MAP = "mem map"
HEALTH_EVERY = 10.0     # seconds between health reads while running
MEMORY_EVERY = 1800.0   # seconds between the game-memory lines in the log
MEMORY_LOW_MB = 200     # address space left when the game is close to freezing: said once
# A paused run asks the agent something this often: the agent drops a connection that has asked
# nothing for 120 s (StateServer.IDLE_MS), so a pause any longer lost the run its link.
PAUSE_KEEPALIVE = 30.0
PAUSE_MOVED = 0.75      # tiles: moved by hand this far while paused, walks plan again from there


class ReadingMixin(Parts):
    # Agent errors that only mean the game is in the middle of something (a map loading, a list
    # changing under the reader): worth a few seconds' patience before the run is given up.
    # agent 73: the game's connection has stayed closed (the game keeps showing the world it had)
    CONNECTION_CLOSED = "noworld: the game's connection is closed"
    TRANSIENT = ("busy:", "noplayer:", "noworld: entity map", CONNECTION_CLOSED)
    CONNECTION_GONE = ("noplayer:", "noworld:")
    RECONNECT_GRACE = 30.0
    RECONNECT_RETRY = 10.0
    WAITING_EVERY = 60.0     # seconds between two lines saying the game is still waited for

    PHASES = ("search", "approach", "select", "fight", "rest", "town")

    held: set[str]
    guarding: bool
    speech_front: bool          # the game's speech follows the window in front (the main window sets it)
    daily_stop_at: float
    daily_done: bool
    daily_reset: str
    _speech_at: float
    last_me: dict[str, Any] | None
    _phases: list[list[float | str]]
    kills: int
    started: float
    doing_request: bool
    requests: "queue.Queue[Callable[[Bot], object]]"
    agent_state: bool
    resumed_at = 0.0      # when a pause last ended (check)
    pause_moves = 0       # moves not our walk's (in a pause, the server back, a `wait`): walks plan again
    # a reading for the results alone (PausedUnread): "pause" on the way into a pause, "end" once the
    # farm or the run is over; "" for every other one, which waits for the game
    _once = ""
    broken = None        # why the game stopped working, once it has (GameBroken)
    _health_at = 0.0
    _memory_at = 0.0
    _memory_logged = 0.0
    _memory_warned = False
    _memory_unread = False      # the game's address space couldn't be read, and the log said so

    @property
    def _game(self) -> GameLink:
        return self.a

    @property
    def _pause(self) -> Flag:
        return self.paused

    @property
    def _stop(self) -> StopFlag:
        return self.stop_event

    _snap_at: float = 0.0
    _snap_self: dict[str, Any] | None = None
    _snap_map_id: int | None = None
    notes_map: int | None = None      # the map the notes about monster ids were made on (snap)

    day_pending: bool = False    # the daily stop was raised and the run's ending hasn't begun

    def _day_over(self) -> DayOver:
        return DayOver(_("it's {time} - the day's farming is over (the drop time resets at {reset})",
                         time=time.strftime("%H:%M"), reset=self.daily_reset))

    def day_gate(self) -> None:
        """Before farming goes on: the daily stop again, when something passed over it (a reading
        that must never stop a run, a pause) - it must not be lost, or the farm crosses the drop
        time's reset. Not in a dungeon, which spends none."""
        inside = getattr(self, "in_instance", False) or getattr(self, "drop_free", False)
        if self.day_pending and not inside and not self._stop.is_set():
            raise self._day_over()              # (Stop keeps its own words: check says them)

    def check(self) -> None:
        if self._stop.is_set():
            raise Stopped(_("stopped by you"), final=True)
        self.check_game()
        if (self.daily_stop_at and not self.daily_done and self.clock.time() >= self.daily_stop_at
                and not getattr(self, "in_instance", False) and not getattr(self, "drop_free", False)):
            # The farming day is over, whatever we are doing: once, then the ending runs
            # (defend, then the plan's end place) without this firing again. Not inside a
            # dungeon: it spends no drop time, and the stop comes once the game moves us out.
            self.daily_done = True
            self.day_pending = True
            raise self._day_over()
        self._check_server()
        if self._pause.is_set():
            walking = set(self.held)
            self.let_go()
            # Paused, the game is the player's again: their own Shift, Ctrl and Alt count in it
            # (the run's guard keeps them out only while the bot presses keys).
            guarded = getattr(self, "guarding", False) and self._game.send("guardmods off") == "off"
            # ... and so is its speech: a run mutes the game, and the player can't play it silent
            # ("front": the main window sets it by the window in front, which a pause must not undo)
            talking = (not getattr(self, "speech_front", False)
                       and self._game.send("speech") == "off" and self._game.send("speech on") == "on")
            self._count_pause(True)
            before = self._where()
            self.log(_("paused"))
            poisonmap.paused(as_bot(self))     # (on a poisoned map: how long the beast lasts)
            hazards.paused(as_bot(self))       # (the same in a danger zone)
            freewalk.paused(as_bot(self))      # (by hand, the game pauses after a cast as it ships)
            try:
                # The agent drops a connection that asks nothing for two minutes: a long pause
                # used to end the run as "lost the connection" the moment it went on.
                asked = self.clock.time()
                while self._pause.is_set():
                    if self.clock.wait(self._stop, 0.3):
                        raise Stopped(_("stopped by you"), final=True)
                    if self.clock.time() - asked >= PAUSE_KEEPALIVE:
                        asked = self.clock.time()
                        self._game.send("version")
            finally:
                if guarded:
                    self._game.send("guardmods on")
                if talking and self._game.send("speech") == "on":
                    self._game.send("speech off")      # muted again, as it was (unless the player muted it)
                self._speech_at = 0.0              # the points key's speech check reads it afresh
            # the player may have switched to another character meanwhile: never go on as this one there
            self.same_character(self._game.json("mem self"))
            self._count_pause(False)
            self._snap_at = 0.0                    # nothing read before the pause holds now
            moved = self._moved_since(before)
            self.log(_("going on"))
            self._reread_skills()      # the player may have moved a skill or changed a talent meanwhile
            # the walk we were in goes on: its keys down again, and its stuck and no-damage clocks
            # (walking, fighting) count from now, not from before the pause
            self.resumed_at = self.clock.time()
            if moved:
                # Moved by hand while paused: the walk's path was planned from where we stood. It
                # plans again from here (the walks see pause_moves change and let go at once)
                # instead of pressing on along a line that may now run into a wall and read as stuck.
                self.pause_moves += 1
            for k in walking:
                self.hold(k)

    def _reread_skills(self) -> None:
        """The skill keys and talents again after a pause, when a fight had read them
        (combat.SkillBook.reread). A reading that fails leaves what was known, and never stops the run."""
        book = getattr(self, "skillbook", None)
        if book is None:
            return
        try:
            book.reread()
        except Stopped:
            raise
        except Exception as e:      # the old keys are better than no run (a lost link fails the next request too)
            carry_on(e, "reading the skills again after a pause")

    def _where(self) -> tuple[int | None, float, float] | None:
        """(map id, x, y) as the game has it now; None when it can't be read just now. One read,
        no waiting for a busy game: snap() waits through sleep(), which would pause again inside
        the pause."""
        try:
            s = self._game.json("mem state" if getattr(self, "agent_state", False) else "mem")
        except STOPPING:
            raise                   # a stop or a lost agent is never "somewhere unknown"
        except Exception as e:      # a reading for the pause's sake must never stop a run
            carry_on(e, "reading where we are around a pause")
            return None
        if not jsonio.is_object(s) or not s.get("ok"):
            return None
        me, where = s.get("self"), s.get("map")
        if not jsonio.is_object(me) or not jsonio.is_object(where):
            return None
        x, y, mid = me.get("x"), me.get("y"), where.get("id")
        if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            return None
        return (mid if isinstance(mid, int) else None), float(x), float(y)

    def _moved_since(self, before: tuple[int | None, float, float] | None) -> bool:
        """Did the player move the character while it was paused? Said in the log when so."""
        after = self._where()
        if before is None or after is None:
            return True         # where we stood isn't known: a walk plans again from here, as after a move
        if before[0] != after[0]:
            self.log(_("on another map than when paused - going on from here"))
            return True
        tiles = math.hypot(after[1] - before[1], after[2] - before[2])
        if tiles < PAUSE_MOVED:
            return False
        self.log(_("moved {n} tiles while paused - going on from here", n="%.0f" % max(1.0, tiles)))
        return True

    def _count_last_kills(self) -> None:
        """The last blow's kill, read before the game is the player's: it would be taken for theirs
        (and dropped) on the way out. A failure of this reading is no reason to skip the pause's own."""
        counting: Callable[[], object] | None = getattr(self, "count_kills", None)
        if counting is None:
            return
        try:
            counting()
        except (PausedUnread, *STOPPING):
            raise
        except Exception as e:  # noqa: BLE001 - a convenience: the pause itself is still counted
            carry_on(e, "the last kill before a pause")

    def _count_pause(self, paused: bool) -> None:
        """Paused, the game is the player's: what they kill, pick up or earn by hand is not the
        run's. The results stop counting (a bag and sheet reading on the way in and out), and on
        the way out the casts and deaths the game reported meanwhile are read and dropped, so the
        kill counter never takes them for ours."""
        tally = getattr(self, "tally", None)
        once = self._once
        if paused:
            self._once = "pause"
        try:
            if paused:
                self._count_last_kills()
            if not paused:
                tracker = getattr(self, "kill_tracker", None)
                me: dict[str, Any] = getattr(self, "last_me", None) or {}
                if tracker is not None and "id" in me:
                    tracker.update(me["id"])
            if tally is not None:
                (tally.pause if paused else tally.resume)(self)
        except PausedUnread:            # the connection dropped: paused all the same, with no reading
            if tally is not None:
                tally.pause(None)
        except STOPPING:                # going on found the run over (the day's end, the game lost)
            if tally is not None:
                tally.switch(None, None if paused else tally.before_pause)
            if not paused:
                raise                   # swallowed, the daily stop never came again: it fires once
        except Exception as e:          # a reading is a convenience; never stop a run for it
            carry_on(e, "the results around a pause")
            if tally is not None:
                tally.switch(None, None if paused else tally.before_pause)
        finally:
            self._once = once

    def check_game(self, force: bool = False) -> None:
        """Every few seconds (at once with force, as at a stuck): has the game run out of memory?
        Then the game is frozen, not the character stuck, and the run ends for good (GameBroken).
        Every minute the game's address space is read: into the log every half hour, and said
        once when little is left."""
        if self.broken:
            raise GameBroken(self.broken)
        now = self.clock.time()
        if not force and now - self._health_at < HEALTH_EVERY:
            return
        self._health_at = now
        health: dict[str, Any] = {}
        if getattr(self, "agent_version", 0) >= AGENT_HEALTH:
            health = self.a.json("health")
            if health.get("ok") and health.get("oom"):
                self.broken = _("the game ran out of memory and stopped working ({where}) - restart Mist World",
                                where=health.get("oom_where") or "?")
                raise GameBroken(self.broken)
        if now - self._memory_at < 60:
            return
        self._memory_at = now           # tried: a reading that fails comes again in a minute, not at every look
        pid = getattr(self.a, "pid", None)
        try:
            space = gamemem.address_space(pid) if isinstance(pid, int) else None
        except Exception:      # a reading that fails must never stop a run
            space = None
        if not space:
            if isinstance(pid, int) and not self._memory_unread:
                self._memory_unread = True
                self.log(_("the game's memory can't be read: the warning that it is running out is off"))
            return
        used, limit = space
        if not self._memory_warned and limit - used < MEMORY_LOW_MB:
            self._memory_warned = True
            self.log(_("the game has only {left} MB of memory left - it may freeze soon; restart it when you can",
                       left=limit - used), speak=True)
        if now - self._memory_logged >= MEMORY_EVERY:
            self._memory_logged = now
            threads = health.get("threads")
            self.log(_("game memory: {used} of {limit} MB in use", used=used, limit=limit)
                     + (_(", {n} threads", n=threads) if threads else ""))

    _server_at = 0.0

    def _check_server(self) -> None:
        """Every few seconds: does the server still answer? A dead one leaves the world on the screen
        and often the connection open, with nothing in it working (deadserver)."""
        now = self.clock.time()
        if now < self._server_at or getattr(self, "agent_version", 0) < AGENT_ANSWERS:
            return
        from .. import deadserver              # here: it opens menus, which the Bot is part of
        self._server_at = now + deadserver.look(as_bot(self))

    def wait_for_server(self) -> None:
        """Logged out of a server that is dead: back once it is there again. The wait is _read's, as for
        a connection the server closed itself."""
        self.__dict__["server_down"] = True
        self._server_away()
        self._read("mem self", lambda s: "error" not in s)

    def wait_keys_free(self) -> None:
        """While any of the game's text boxes is open (static Win.w != 0, e.g. mode 5 = a chat
        line), its keyboard handler drops every key we press. Players open a chat line on purpose
        to park the game's keyboard hook, so the bot closes it with Escape.
        Mode 3 (the "how many?" box) is ours to type into, so it doesn't count."""
        told, escapes = False, 0
        while True:
            s = self._game.json("input")
            mode = s.get("mode", 0) if s.get("ok") else 0
            if not s.get("open") or mode == 3:
                return
            escapes += 1
            if escapes <= 3 and self._game.send("typeesc").startswith("escaped"):
                self.sleep(0.2)
                continue
            if not told:   # an agent older than v7 can't press Escape there
                self.log(_("a text box is open in the game (chat?) - the game ignores keys until "
                           "you close it with Escape"), speak=True)
                told = True
            self.sleep(1.0)

    def close_text_box(self) -> bool:
        """A text box that opened while keys were held down (a chat line, mid-walk): they stopped
        working with no press of ours to find out, so the walk looks stuck. True when one was open
        and is closed now - then it was the box, not a wall, and the walk just goes on (the long-run
        simulator caught every such box costing a stuck, a step aside and a place on the stuck ladder)."""
        s = self._game.json("input")
        if not s.get("ok") or not s.get("open") or s.get("mode", 0) == 3:
            return False
        self.wait_keys_free()
        return True

    def sleep(self, seconds: float) -> None:
        end = self.clock.time() + seconds
        while self.clock.time() < end:
            self.check()
            self.clock.wait(self._stop, min(0.1, max(0.0, end - self.clock.time())))
        self.check()

    def _kick_code(self) -> int:
        """Why the server ended the game's connection (takeback), 0 when it isn't known."""
        if getattr(self, "agent_version", 0) < takeback.AGENT_KICKED:
            return 0
        answer = self._game.json("kicked")
        code = answer.get("code") if jsonio.is_object(answer) else None
        return code if isinstance(code, int) else 0

    def _log_back_in(self) -> float | None:
        """One try at bringing our character back into the game: None when it is back, else the
        seconds until the next try may come. GameLost when the server won't let the account in."""
        reconnect = getattr(self, "reconnect", None)
        if reconnect is None or self._stop.is_set() or self._pause.is_set():
            return self.RECONNECT_RETRY     # (stopped or paused, the character is whoever's has it)
        code = self._kick_code()
        no = takeback.refused(code)
        if code == takeback.TOO_OLD:
            # after a maintenance the game updates itself as it starts: opened again, not given up
            raise GameLost(_("the server ended the connection: {why}", why=no), connection=True)
        if no is not None:
            raise GameLost(_("the server ended the connection: {why}", why=no), connection=True, refused=code)
        back: takeback.TakeBack = self.__dict__.setdefault("take_back", takeback.TakeBack())
        name = getattr(self, "character", None) or _("the character")
        if code == takeback.ELSEWHERE or back.out:      # (a try of ours that failed has its own reason)
            back.gone(self.clock.time())
            ours: Callable[[], bool] | None = getattr(self, "taken_by_us", None)
            if ours is not None and ours():
                raise GameLost(_("{name}'s account is played in another game on this PC", name=name),
                               connection=True, refused=takeback.ELSEWHERE)
            wait = back.wait(self.clock.time())
            if wait > 0:
                if self._day_ends_waits():
                    raise GameLost(_("{name} was logged in from somewhere else, and the day's farming is over",
                                     name=name), connection=True, refused=takeback.ELSEWHERE)
                if wait >= takeback.LATER:         # (a wait gone on with was said when it began)
                    self.log(_("{name} was logged in from somewhere else again: trying to take it back in "
                               "{n} minutes", name=name, n=round(wait / 60)), speak=True)
                return wait
            if back.kicked():
                self.log(_("{name} was logged in from somewhere else: taking it back", name=name), speak=True)
        self.note_lost_screen()
        return None if reconnect() else self._server_away()

    def _day_ends_waits(self) -> bool:
        """Is it past the daily stop, so that waiting to get back in is no use? Not in a run with dungeons to do,
        which the stop doesn't end."""
        return bool(self.daily_stop_at and self.clock.time() >= self.daily_stop_at
                    and not getattr(self, "dungeons_too", False))

    def _server_away(self) -> float:
        """A try at logging back in failed: the seconds to the next one. While the server doesn't answer
        (a restart, a crash, or the player's own internet) they grow further apart, for hours, and
        the time isn't the run's; GameLost once it is no use waiting."""
        from .. import restarts            # here: restarts opens menus, which the Bot is part of
        now = self.clock.time()
        away: restarts.Outage | None = self.__dict__.get("outage")
        down = bool(self.__dict__.get("server_down"))
        if away is None and not down:
            return self.RECONNECT_RETRY
        if away is None:
            away = self.__dict__["outage"] = restarts.Outage(now)
            away.say(self.log, _("the server is restarting, as announced: waiting for it to come back")
                     if restarts.expected(as_bot(self)) else
                     _("the server doesn't answer: waiting for it to come back"))
            tally = getattr(self, "tally", None)
            if tally is not None:
                tally.pause(None)
        else:
            away.say(self.log)        # (the internet gone, or back, while the wait goes on)
        if self._day_ends_waits() and now - away.since >= self.RECONNECT_FOR:
            # (a moment's cut on the way home, after the stop, is got over as any other)
            raise GameLost(_("the server didn't come back, and the day's farming is over"), connection=True,
                           refused=takeback.ELSEWHERE)
        if away.over(now):
            raise GameLost(_("the server didn't come back in {n} hours", n=round(away.MOST / 3600)), connection=True,
                           refused=takeback.ELSEWHERE)
        if away.stuck(now, down):
            raise GameLost(_("the server is back, but logging in to it fails"), connection=True)
        return away.gap(now)

    def _server_back(self) -> None:
        """Our character can be read again after the server was away."""
        away: Any = self.__dict__.pop("outage", None)
        lost: float | None = self.__dict__.pop("lost_at", None)     # when the game's connection was found closed
        if away is None:
            if lost is not None:           # logged back in at once: a restart that came on time was this
                from .. import restarts    # (as in _server_away)
                restarts.came_through(as_bot(self), lost)
            return
        from .. import restarts            # (as in _server_away)
        since = min(away.since, lost) if lost is not None else away.since
        restarts.came_through(as_bot(self), since)
        restarts.forget_write_offs(as_bot(self), since)
        self.__dict__["server_down"] = False
        # as after a pause: a walk plans again, a fight's clocks count from now
        self.resumed_at, self._snap_at = self.clock.time(), 0.0
        self.pause_moves += 1
        self.__dict__.pop("xpcard", None)      # a restart wipes the experience card: it is looked at afresh
        tally = getattr(self, "tally", None)
        if tally is not None:
            tally.resume(None)
        self.log(away.back_words(max(1, round((self.clock.time() - away.since) / 60))), speak=True)

    def _read(self, line: str, good: Callable[[dict[str, Any]], object]) -> dict[str, Any]:
        began = self.clock.time()
        next_reconnect = began + self.RECONNECT_GRACE
        say_at = began + self.WAITING_EVERY
        while True:
            r = self._game.json(line)
            back: takeback.TakeBack | None = self.__dict__.get("take_back")
            if good(r):
                # (the map says nothing of our character: the game keeps it through a lost connection)
                if line != MAP:
                    if back is not None and back.out:
                        back.done(self.clock.time())
                    self._server_back()
                return r
            why = (r.get("error") if jsonio.is_object(r) else None) or "?"
            if self._once == "pause" or (self._once and why.startswith(self.CONNECTION_GONE)):
                raise PausedUnread(why)
            if why.startswith(self.CONNECTION_CLOSED):
                self.__dict__.setdefault("lost_at", self.clock.time())     # (for _server_back)
            taken = back is not None and back.out
            if ((why.startswith(self.CONNECTION_CLOSED) or (taken and why.startswith("noplayer: id 0 ")))
                    and next_reconnect == began + self.RECONNECT_GRACE):
                # the connection is gone for sure (the agent waited 5 s): no grace before logging back in
                next_reconnect = began
            if why.startswith(self.CONNECTION_GONE) and self.clock.time() > next_reconnect:
                # The agent refuses while the game's connection is still up (the server only took
                # the character away for a while), so a refused try is tried again a little later.
                again = self._log_back_in()
                now = self.clock.time()
                if again is None:
                    began, next_reconnect = now, now + self.RECONNECT_GRACE
                    continue
                next_reconnect = now + again
                if again > self.RECONNECT_RETRY:
                    began = next_reconnect        # waiting on purpose: the patience counts from the next try
            away = self.__dict__.get("outage") is not None
            if self.clock.time() >= say_at:
                say_at = self.clock.time() + self.WAITING_EVERY * (5 if away else 1)
                self.log(_("still waiting for the game: {why}", why=why))
            # waiting for the next try, on purpose: at someone else's login, or for the server
            held_off = why.startswith(self.CONNECTION_GONE) and (away or (back is not None and back.due is not None))
            if not held_off and (not why.startswith(self.TRANSIENT)
                                 or self.clock.time() > began + self._patience(why, taken)):
                if why.startswith(self.CONNECTION_GONE):
                    # our character is out of the game and logging back in didn't bring it back
                    raise GameLost(_("the game can't be read: {why}", why=why),
                                   connection=why.startswith(self.CONNECTION_CLOSED))
                raise Stopped(_("the game can't be read: {why}", why=why), final=True)
            self.sleep(0.25)

    # The server sometimes tells the game our own character has left (op 33 with our id) and puts
    # it back later (op 32): recorded gaps were mostly under 35 s, and a run given up after 5 s had
    # its character readable again within 15 s. Id 0 is no character at all (logged out, kicked),
    # which no wait brings back.
    SELF_GONE_WAIT = 60.0
    # A dropped connection (often the player's own internet, for a few minutes): logging back in
    # is tried again for this long before the game is given up and opened again. 60 s gave up a
    # game that came back on line a few seconds later.
    RECONNECT_FOR = 300.0
    # A game whose world stopped (its world timer died, a thread hung) while the agent still
    # answers: the character stands still whatever we press, and so does everything around it.
    FROZEN_LOOKS = 4          # readings of the world...
    FROZEN_GAP = 3.0          # ... this many seconds apart, all the same: frozen

    @staticmethod
    def _could_move(e: dict[str, Any]) -> bool:
        """Can this being of the world show a change? Town NPCs (20 million HP) and what lies on the
        ground (a monster with no HP) stand still in a living world as in a frozen one."""
        if e.get("kind") == "npc" or e.get("hp") == NPC_HP:
            return False
        return not (e.get("kind") == "monster" and not e.get("hp"))

    def world_frozen(self) -> bool:
        """Whether nothing at all changes in the game's world: our place and HP, and every
        monster's, player's and effect's place and HP, the same over FROZEN_LOOKS readings. A
        living map has something moving (effects come and go every few seconds). With nothing in
        sight that could move - no one, or only town NPCs and loot on the ground - it can't be
        told: False."""
        seen: object = None
        for i in range(self.FROZEN_LOOKS):
            if i:
                self.sleep(self.FROZEN_GAP)
            s = self._game.json("mem state" if getattr(self, "agent_state", False) else "mem")
            rows: list[dict[str, Any]] = (s.get("entities") or []) if jsonio.is_object(s) and s.get("ok") else []
            if not any(self._could_move(e) for e in rows):
                return False
            me: dict[str, Any] = s.get("self") or {}
            look = (me.get("x"), me.get("y"), me.get("hp"),
                    frozenset((e.get("id"), e.get("x"), e.get("y"), e.get("hp")) for e in rows))
            if seen is not None and look != seen:
                return False
            seen = look
        return True

    def _patience(self, why: str, taken: bool = False) -> float:
        """How long a transient error may last before the run is given up. taken: the character is
        being taken back, so the account being in with no character yet is a login under way."""
        if taken or why.startswith(self.CONNECTION_CLOSED):
            return self.RECONNECT_FOR          # (taken: the server's queue may come before the character)
        if why.startswith("noplayer:") and not why.startswith("noplayer: id 0 "):
            return self.SELF_GONE_WAIT
        return 5.0

    def note_lost_screen(self) -> None:
        """Before each try at logging back in: what the game shows (the window over the lost world,
        its entries, and its last spoken lines), into the log and logs/dialogs.log - the game's own
        voice is off while the bot runs, so this is the only way to know what it said."""
        from .. import restarts            # (as in _server_away)
        try:
            restarts.hear(as_bot(self))    # a restart said in the chat's last seconds
            d = self._game.json("dialog")
            top: dict[str, Any] = (d.get("top") or {}) if jsonio.is_object(d) and d.get("ok") else {}
            texts = [t for row in top.get("rows", []) for e in row if e
                     for t in (e.get("options") or [e.get("text") or e.get("raw")]) if t]
            now_ms = int(self._game.json("said 0").get("now", 0) or 0)     # the agent's clock
            heard = self._game.json("said %d" % max(0, now_ms - 60000))     # the last minute
            said: list[dict[str, Any]] = (heard.get("said") or []) if jsonio.is_object(heard) else []
            lines = [str(x.get("text") or "") for x in said]
            lines = [x for x in lines if x]
            if texts:
                note = getattr(self, "note_dialog", None)
                if note is not None:
                    note(d, "shown while the game's connection is lost", self._snap_map_id or 0)
            shown = " / ".join((texts + lines[-3:])[:8])
            away: Any = self.__dict__.get("outage")
            if shown and (away is None or shown != away.shown):       # (a long wait: once, not at every try)
                self.log(_("the game shows: {shown}", shown=shown))
            if away is not None:
                away.shown = shown
        except Exception as e:          # a note is a convenience; never stop a reconnect for it
            carry_on(e, "noting what the game shows")

    char_id: int | None = None      # the run's character, by the game's id (runner): another one ends the run

    def same_character(self, me: dict[str, Any] | None) -> None:
        """WrongCharacter when the game has another character in than the run's (by the game's id;
        a reading with no id, or id 0 mid-login, says nothing)."""
        want = self.char_id
        got = (me or {}).get("id")
        if want and isinstance(got, int) and got and got != want:
            raise WrongCharacter(_("{other} is logged in now, not {name}: the run stops rather than farming as the "
                                   "wrong character", other=(me or {}).get("name") or got,
                                   name=getattr(self, "character", None) or want))

    def snap(self) -> dict[str, Any]:
        s = self._read("mem state" if getattr(self, "agent_state", False) else "mem",
                       lambda s: s.get("ok"))
        self.same_character(s.get("self"))
        self._snap_at = self.clock.time()
        self._snap_self = s.get("self")
        freewalk.look(as_bot(self), self._snap_self)
        self._snap_seen = s.get("entities")     # whom a monster cast in the field log came from
        map_info = s.get("map")
        map_data: dict[str, Any] = map_info if jsonio.is_object(map_info) else {}
        self._snap_map_id = int(map_data["id"]) if isinstance(map_data.get("id"), int) else None
        chests = getattr(self, "chests", None)
        if chests is not None:
            chests.note(s, self._snap_at)      # a chest seen mid-fight is gone back for after it
        here = self._snap_map_id
        if here and here != self.notes_map:
            # Another map (0 is none: a change in progress). What the bot holds against monster
            # ids was learned on the last one, and an id means something else here.
            left, self.notes_map = self.notes_map, here
            forget: Callable[[], None] | None = getattr(self, "forget_the_map", None)
            if left and forget is not None:
                forget()
        return s

    def me(self) -> dict[str, Any]:
        if self._snap_self is not None and self.clock.time() - self._snap_at < 0.15:
            return self._snap_self
        s = self._read("mem self", lambda s: "error" not in s)
        self.last_me = s
        return s

    def map_id(self) -> int:
        """The map we are on. In the middle of a map change (a teleport, a death, a cable car) the
        game reports map 0 for a moment. That is no map: a route asked for on it ended a run with
        "unexpected error: KeyError('map 0 has no geometry')". So a 0 waits for the change to
        finish (settled_map), here, for every caller."""
        if self._snap_map_id and self.clock.time() - self._snap_at < 0.15:
            return self._snap_map_id
        return self._map_now() or self.settled_map()

    def _map_now(self) -> int:
        """What the game says this instant: 0 in the middle of a map change."""
        return self._read(MAP, lambda m: "error" not in m)["id"]

    def settled_map(self, seconds: float = 15) -> int:
        """The map once a map change has finished. Mid-teleport the game reports map 0 and has no
        player in its entity map (in testing the hearthstone read as "home: 0", then
        "noplayer: id ... not in the entity map" stopped the run). The map is read again after the
        player: when the two disagree, the game was changing maps during the reads, so wait."""
        end = self.clock.time() + seconds
        while self.clock.time() < end:
            m = self._game.json(MAP)
            if "error" not in m and m.get("id"):
                s = self._game.json("mem self")
                if "error" not in s:
                    after = self._game.json(MAP)
                    if "error" not in after and after.get("id") == m["id"]:
                        self.last_me = s
                        return m["id"]
            if self._once == "pause":
                raise PausedUnread("map 0")        # (the sleep below would pause again inside the pause)
            self.sleep(0.3)
        self.me()                 # still unreadable: stop with the game's own reason
        here = self._map_now()
        if not here:              # the player reads, but the map stays at 0: no map to hand on
            raise Stopped(_("the game can't be read: {why}", why="map 0"), final=True)
        return here

    def minutes(self) -> float:
        return (self.clock.time() - self.started) / 60.0

    def run_requests(self) -> None:
        """Do what was asked by private message (messages.py), between steps: never while a
        walking key is held, never inside another request, never in a fight (a `wait` logged out,
        a `come` walked off and the team commands opened their menu between two attacks)."""
        if self.doing_request or self.held or getattr(self, "in_fight", False):
            return
        while True:
            try:
                job = self.requests.get_nowait()
            except queue.Empty:
                return
            self.doing_request = True
            try:
                job(as_bot(self))
            finally:
                self.doing_request = False

    @contextlib.contextmanager
    def timed(self, phase: str) -> Generator[None, None, None]:
        """Count the time spent inside under phase for the hourly timing line. A phase inside
        another (a fight on the way to a monster) counts as itself, not twice."""
        if self.timing is None:
            yield
            return
        frame: list[float | str] = [phase, self.clock.time(), 0.0]
        self._phases.append(frame)
        try:
            yield
        finally:
            self._phases.pop()
            spent = self.clock.time() - float(frame[1])
            self.timing[phase] = self.timing.get(phase, 0.0) + spent - float(frame[2])
            if self._phases:
                self._phases[-1][2] = float(self._phases[-1][2]) + spent

    def timing_report(self, final: bool = False) -> None:
        """Once an hour while farming (and when farming ends): where the time went - searching,
        walking up to monsters, selecting them, fighting, resting, trips to town - to see what
        holds the kill rate down."""
        t = self.timing
        if t is None:
            return
        now = self.clock.time()
        total = now - t["_since"]
        if total < (60 if final else 3600):
            return
        kills = self.kills - t["_kills"]
        names = {"search": _("searching"), "approach": _("walking to monsters"), "select": _("selecting"),
                 "fight": _("fighting"), "rest": _("resting"), "town": _("town and travel"),
                 "other": _("other")}
        spent = {k: t.get(k, 0.0) for k in self.PHASES}
        spent["other"] = max(0.0, total - sum(spent.values()))
        text = ", ".join("%s %d%%" % (names[k], round(100 * v / total)) for k, v in spent.items() if v >= 1)
        if kills:
            self.log(_("last {minutes} min: {kills} kills ({rate} an hour), {secs:.1f} s a kill - {parts}",
                       minutes=int(total / 60), kills=kills, rate=int(kills * 3600 / total),
                       secs=total / kills, parts=text))
        else:
            self.log(_("last {minutes} min: no kills - {parts}", minutes=int(total / 60), parts=text))
        # Contribution is what a night is judged by: the kill counter counts shared kills too
        # (since 2026-10-16), so it can rise while what we earn falls.
        was, got = t.get("_contribution", -1), self.contribution_now()
        if was >= 0 and got >= was:
            self.log(_("last {minutes} min: contribution +{n} ({rate} an hour)",
                       minutes=int(total / 60), n=got - was, rate=int((got - was) * 3600 / total)))
        self.timing = {"_since": now, "_kills": self.kills, "_contribution": got}

    def contribution_now(self) -> int:
        """The character sheet's contribution at its last reading, or -1 when there is none yet."""
        sheet: dict[str, Any] = getattr(getattr(self, "tally", None), "sheet", None) or {}
        return int(sheet.get("contribution", -1))

    def ui(self) -> dict[str, Any]:
        u = self._game.json("mem ui")
        return {} if "error" in u else u
