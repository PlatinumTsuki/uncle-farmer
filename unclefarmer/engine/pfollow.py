"""The game's follow key walked with the movement keys.

With "follow_arrows" ticked for the character in a game, the agent (91) holds the game's follow key back
and counts its presses, and this walks them: one press walks up to the selected target, two follow it, as
the game does, and a movement key of the player's ends it (the agent counts those too, and a step our
keys don't explain does as well). While the player holds Shift, Ctrl or Alt it lets its keys go and waits.
The way is planned on the bot's own maps, round walls, doors, NPCs and other players. Nothing is fought,
drunk or healed: the player is playing.

Only while no bot runs in that game: a run gets the key given back to the game first.
"""

from __future__ import annotations

import ctypes
import sys
import threading
from typing import Any, Protocol

from .. import applog, atlas, jsonio
from ..atlaslib import MapModel
from ..clock import CLOCK, Clock
from ..errors import carry_on
from ..i18n import _
from ..link import AgentError, AgentLink, OpenLink
from .botparts.base import DIRECTIONS, NPC_HP
from .botparts.walking import WalkingMixin

AGENT = 91              # `pfollow`
IDLE = 0.5              # seconds between two looks while the key is the game's
RETRY = 5.0             # seconds before asking again for a follow key the agent doesn't have yet
TRIES = 6               # ... refusals in a row before it is said
STEP = 0.05             # seconds between two steps of a walk
WATCH = 0.01            # seconds between two looks at Shift, Ctrl and Alt while a key of ours is down
WAIT_MS = 1000          # how long a wait for a press lasts (the agent answers one at once)
TWICE = 0.4             # seconds within which a second press follows the first
MODIFIERS = (0x10, 0x11, 0x12)      # Windows' Shift, Ctrl and Alt, either side


def modifier_held() -> bool:
    """The player's Shift, Ctrl or Alt is down right now, as Windows has the keyboard: whatever window
    they are typing in. Our own keys are pressed inside the game and never show here."""
    if sys.platform != "win32":
        return False
    return any(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000 for vk in MODIFIERS)


class Host(Protocol):
    """The main window's side: what Keeper reads of it from its own thread. Nothing here waits for the
    window: a walk must not go on unsteered while the window is busy."""

    def run_for(self, pid: int) -> object | None: ...

    def character(self, pid: int) -> str | None: ...

    def log(self, line: str, speak: bool = False, who: str | None = None, private: bool = False) -> None: ...


class Walk:
    """One walk to the selected target with the movement keys: step() until it says why it ended."""

    NEAR = 1.25             # tiles from the target (the longer of the two ways) at which we stand
    AGAIN = 2.0             # a followed target this far off is walked to again
    LOST_AFTER = 2.0        # seconds the target may be out of view, or the game unreadable
    STUCK_AFTER = 1.5       # seconds with a key held and no step
    STUCKS = 4              # ... this many times end the walk
    FREE = 12.0             # tiles walked after one of them: what stood in the way is behind us
    AGAINST = 0.9           # tiles moved the way none of our keys go: the player's own key
    AGAINST_WITHIN = 0.5    # seconds between two such moves for them to add up (a set back is no key)
    LINGER = 0.4            # seconds a released key may still carry us
    REPLAN = 0.5            # seconds one plan of the way serves
    LOOK_WINDOWS = 0.2      # seconds between two looks for a menu or a text box

    def __init__(self, link: OpenLink, keys: dict[str, str], diagonal: bool, target: int, follow: bool,
                 moves: int = 0, clock: Clock = CLOCK) -> None:
        self.link, self.keys, self.diagonal, self.clock = link, keys, diagonal, clock
        self.held: dict[int, tuple[int, str]] = {}      # axis -> (the way that coordinate goes, the key)
        self.released: dict[int, tuple[int, float]] = {}
        self.guarded = False
        self.refused: tuple[str, str] = ("", "")        # the key the game refused, and what it said
        self.walls: set[tuple[int, int]] = set()        # cells a step failed into
        self.map: int | None = None
        self.windows_at = 0.0
        self.windows = False
        self.modified = False           # the player held Shift, Ctrl or Alt at the last step
        self.retarget(target, follow, moves)

    def retarget(self, target: int, follow: bool, moves: int = 0) -> None:
        """Another press: the same walk goes on to this target (the held keys stay down). moves: the
        player's movement keys counted before it, which don't end it."""
        now = self.clock.time()
        self.target, self.follow, self.moves = target, follow, moves
        self.resting = False
        self.seen_at = self.read_at = self.moved_at = self.against_at = now
        self.stucks = 0
        self.walked = 0.0               # tiles since the last of them
        self.walls.clear()
        self.hops: list[tuple[int, int]] = []
        self.goal: tuple[int, int] | None = None
        self.planned_at = 0.0
        self.last: tuple[float, float] | None = None
        self.stood: tuple[float, float] | None = None
        self.against = 0.0

    # ------------------------------------------------------------ one step
    def step(self, moves: int) -> str | None:
        """None while it goes on; else "arrived", "player", "map", "dead", "gone", "no way", "stuck"
        or "keys". moves: the player's movement keys counted by now. The keys are let go by the caller
        (release) once it has ended."""
        now = self.clock.time()
        s: Any = self.link.json("mem state")
        if not s.get("ok"):
            self.release()
            self.last = None
            return "gone" if now - self.read_at > self.LOST_AFTER else None
        self.read_at = now
        me: dict[str, Any] = s["self"]
        mid = int(s["map"]["id"])
        if self.map is None:
            self.map = mid
        elif mid != self.map:
            return "map"
        if me.get("hp", 1) <= 0:        # looked at before the windows: the respawn menu is one
            return "dead"
        was_held, self.modified = self.modified, modifier_held()
        if self.modified:
            # the game is the player's while they hold one: no key of ours, no guard on theirs, and
            # a movement key pressed along with it is part of their shortcut, not the walk's end
            self._pause(now)
            self.moves = moves
            return None
        was_open = self.windows
        # a movement key moves a menu's cursor too: with a new one counted, look again for a menu
        if self._window_open(now, fresh=moves != self.moves):
            self._pause(now)            # our keys would move that cursor: wait for it to close
            self.moves = moves
            return None
        pressed, self.moves = moves != self.moves, moves
        if pressed and not (was_open or was_held):
            return "player"
        pos = (float(me["x"]), float(me["y"]))
        if self._players_own_move(pos, now):
            return "player"
        entities: list[dict[str, Any]] = s.get("entities") or []
        target = next((e for e in entities if e.get("id") == self.target), None)
        if target is None:
            self.release()
            return "gone" if now - self.seen_at > self.LOST_AFTER else None
        self.seen_at = now
        at = (float(target["x"]), float(target["y"]))
        return self._toward(s, me, pos, at, now)

    def _toward(self, s: dict[str, Any], me: dict[str, Any], pos: tuple[float, float],
                at: tuple[float, float], now: float) -> str | None:
        gap = max(abs(at[0] - pos[0]), abs(at[1] - pos[1]))
        if gap <= self.NEAR:
            self.release()
            self.moved_at = now
            self.stucks = 0             # there: what stood in the way is behind us
            self.walls.clear()
            if not self.follow:
                return "arrived"
            self.resting = True
            return None
        if self.resting and gap < self.AGAIN:
            self.moved_at = now
            return None
        self.resting = False
        hop = self._next_hop(s, pos, at, now)
        if hop is None:
            return "no way"
        want = self._keys_toward(pos, hop)
        if not want:                    # the end of the way: as close as one can stand
            self.release()
            self.moved_at = now
            self.resting = self.follow
            return None if self.follow else "arrived"
        # a key that goes down moves a menu's cursor: look again for one before a new one does
        if any(self.held.get(axis) != way for axis, way in want.items()) and self._window_open(now, fresh=True):
            self._pause(now)
            return None
        if self._hands_off():           # asked again: the way took its time to plan
            return None
        if not self._press(want):
            return "keys"
        return self._stuck(me, pos, now)

    # ------------------------------------------------------------ the way
    @staticmethod
    def _cell(pos: tuple[float, float]) -> tuple[int, int]:
        return int(pos[0] + 0.5), int(pos[1] + 0.5)

    @staticmethod
    def _blocked(s: dict[str, Any]) -> set[tuple[int, int]]:
        """The cells NPCs and other players stand on (walls to a walk)."""
        cells = set(WalkingMixin._player_cells(s))      # pyright: ignore[reportPrivateUsage]
        entities: list[dict[str, Any]] = s.get("entities") or []
        for e in entities:
            npc = e.get("kind") == "npc" or (e.get("id", 0) < 0 and (e.get("maxhp") or 0) >= NPC_HP)
            if npc and "x" in e and "y" in e:
                cells.add(Walk._cell((e["x"], e["y"])))
        return cells

    def _next_hop(self, s: dict[str, Any], pos: tuple[float, float], at: tuple[float, float],
                  now: float) -> tuple[int, int] | None:
        """The cell to steer for: the next turn of the way to the target, None with no way there."""
        here, goal = self._cell(pos), self._cell(at)
        while self.hops and max(abs(self.hops[0][0] - pos[0]), abs(self.hops[0][1] - pos[1])) <= 0.5:
            del self.hops[0]
        if self.hops and goal == self.goal and now - self.planned_at < self.REPLAN:
            return self.hops[0]
        try:
            m = atlas.model(int(s["map"]["id"]))
        except Exception as e:          # a map the bot doesn't know, or unreadable data
            carry_on(e, "the follow key's map")
            return None
        if not m.ok(*here):
            here = m.nearest_walkable(here[0], here[1], 4) or here
        end = goal if m.ok(*goal) else m.nearest_walkable(goal[0], goal[1], 3) or goal
        if here == end:
            return here
        blocked = self._blocked(s) - {here, end, goal}
        hops = self._plan(m, here, end, (blocked | self.walls) - {here, end})
        if hops is None:
            return None
        self.goal, self.planned_at = goal, now
        self.hops = [h for h in hops if h != here] or [end]
        return self.hops[0]

    def _plan(self, m: MapModel, here: tuple[int, int], end: tuple[int, int],
              blocked: set[tuple[int, int]]) -> list[tuple[int, int]] | None:
        """The turns of the way from here to end, round the blocked cells when there is such a way."""
        for plan in ((m.without(blocked), m) if blocked else (m,)):
            path = plan.route(here, end, avoid_directional=True, gates_fallback=False) or plan.route(here, end)
            if path:
                turns = plan.diag_hops(path) if self.diagonal else plan.waypoints(path)
                return [(int(c[0]), int(c[1])) for c in turns]
        return None

    # ------------------------------------------------------------ the keys
    def _keys_toward(self, pos: tuple[float, float], hop: tuple[int, int]) -> dict[int, tuple[int, str]]:
        want: dict[int, tuple[int, str]] = {}
        for axis in (0, 1):
            delta = hop[axis] - pos[axis]
            if abs(delta) > 0.5:
                sign = 1 if delta > 0 else -1
                want[axis] = (sign, self.keys[DIRECTIONS[(sign, 0) if axis == 0 else (0, sign)]])
                if not self.diagonal:
                    break               # one axis at a time, east-west first
        return want

    def _press(self, want: dict[int, tuple[int, str]]) -> bool:
        """Hold exactly these keys. False when the game refused one."""
        for axis in list(self.held):
            if want.get(axis) != self.held[axis]:
                self._let_go(axis)
        for axis, (sign, key) in want.items():
            if axis in self.held:
                continue
            if not self.guarded:
                # the player's Ctrl (NVDA's quiet) would make our key a Ctrl+key of the game
                self.guarded = self.link.send("guardmods on") == "on"
            answer = self.link.send("keydown " + key)
            if not answer.startswith("down"):
                self.refused = (key, answer)
                return False
            self.held[axis] = (sign, key)
        if not self.held:
            self._unguard()
        return True

    def _let_go(self, axis: int) -> None:
        sign, key = self.held.pop(axis)
        self.released[axis] = (sign, self.clock.time())
        self.link.send("keyup " + key)

    def _unguard(self) -> None:
        if self.guarded:
            self.guarded = False
            self.link.send("guardmods off")

    def release(self) -> None:
        """No key held, the player's Shift, Ctrl and Alt the game's again."""
        for axis in list(self.held):
            self._let_go(axis)
        self._unguard()

    def _pause(self, now: float) -> None:
        """No key held while a window is up or the player holds Shift, Ctrl or Alt, and nothing that
        happens meanwhile counted as ours to judge."""
        self.release()
        self.last = None
        self.moved_at = now

    def _hands_off(self) -> bool:
        """The player holds Shift, Ctrl or Alt by now: everything is let go."""
        if not modifier_held():
            return False
        self.modified = True            # (a movement key pressed with it is part of their shortcut)
        self._pause(self.clock.time())
        return True

    def rest(self, halt: threading.Event) -> None:
        """The STEP until the next step. With a key of ours down, Shift, Ctrl and Alt are looked for all
        along: the guard hides them from the game, so a shortcut typed before the next step would reach
        it without them."""
        until = self.clock.time() + STEP
        while (left := until - self.clock.time()) > 0.001:
            if self.clock.wait(halt, min(WATCH, left)):
                return
            if self.held or self.guarded:
                self._hands_off()

    # ------------------------------------------------------------ what happens to us
    def _window_open(self, now: float, fresh: bool = False) -> bool:
        """A menu or a text box of the game is up: looked at every LOOK_WINDOWS, or now when fresh."""
        if fresh or now >= self.windows_at:
            self.windows_at = now + self.LOOK_WINDOWS
            menu: Any = self.link.json("dialog")
            box: Any = self.link.json("input")
            self.windows = bool(menu.get("open") or box.get("open"))
        return self.windows

    def _players_own_move(self, pos: tuple[float, float], now: float) -> bool:
        """Moved a way our keys don't go (held now, or let go a moment ago): the player's own key."""
        last, self.last = self.last, pos
        if last is None:
            return False
        for axis in (0, 1):
            delta = pos[axis] - last[axis]
            if not delta:
                continue
            sign = 1 if delta > 0 else -1
            held = self.held.get(axis)
            gone = self.released.get(axis)
            ours = (held is not None and held[0] == sign) or (
                gone is not None and gone[0] == sign and now - gone[1] <= self.LINGER)
            if not ours:
                if now - self.against_at > self.AGAINST_WITHIN:
                    self.against = 0.0          # an old one: a long walk adds no such steps up
                self.against += abs(delta)
                self.against_at = now
        return self.against >= self.AGAINST

    def _stuck(self, me: dict[str, Any], pos: tuple[float, float], now: float) -> str | None:
        """A key held and no step for STUCK_AFTER: the cell ahead is taken for a wall and the way planned
        again; "stuck" after STUCKS of them with less than FREE tiles walked in between. A stun (speed 0)
        is no wall."""
        was = self.stood
        step = 0.0 if was is None else max(abs(pos[0] - was[0]), abs(pos[1] - was[1]))
        if was is None or step > 0.1 or me.get("speed") == 0:
            self.stood = pos
            self.moved_at = now
            self.walked += step
            if self.walked >= self.FREE:        # on our way again
                self.stucks = 0
                self.walls.clear()
            return None
        if not self.held or now - self.moved_at < self.STUCK_AFTER:
            return None
        self.walked = 0.0
        self.stucks += 1
        if self.stucks >= self.STUCKS:
            return "stuck"
        here = self._cell(pos)
        ahead = [0, 0]
        for axis, (sign, _key) in self.held.items():
            ahead[axis] = sign
        self.walls.add((here[0] + ahead[0], here[1] + ahead[1]))
        self.release()
        self.hops = []
        self.moved_at = now
        return None


class Keeper(threading.Thread):
    """One game's follow key, held back and walked while its character wants that and no bot runs.
    The window sets `wanted` (TalkMixin.keep_follow_keys): the movement keys, {} to leave the key alone."""

    def __init__(self, pid: int, host: Host, clock: Clock = CLOCK) -> None:
        super().__init__(daemon=True, name="unclefarmer-follow-%d" % pid)
        self.pid, self.host, self.clock = pid, host, clock
        self.halt = threading.Event()
        self.cancelled = threading.Event()      # the player's Stop: the walk under way ends
        self.unsupported = False                # an older agent
        self.wanted: dict[str, Any] = {}
        self.refusals = 0
        self.count: int | None = None           # presses seen so far; None while the key is the game's
        self.watched: tuple[str, ...] = ()      # the movement keys the agent was asked to count
        self.moves = 0                          # the player's own presses of them, as the agent counts
        self.walk: Walk | None = None
        self.name_of_target = ""
        self.followed = ""                      # who the walk under way follows
        self.stopped: tuple[float, str] | None = None   # one press ended a follow: (when, of whom), still unsaid

    def stop(self) -> None:
        self.halt.set()

    def cancel(self) -> None:
        """The player's Stop. With no walk under way it stops nothing, and not the next one either."""
        if self.walk is not None:
            self.cancelled.set()

    def run(self) -> None:
        applog.thread("follow key %d" % self.pid)
        link: AgentLink | None = None
        try:
            link = AgentLink(pid=self.pid)
            version = link.send("version")
            if not version.startswith("mwagent ") or int(version.split()[1]) < AGENT:
                self.unsupported = True
                link.close()
                link = None
                self._say_unsupported()
                return
            link.send("arm")
            while not self.halt.is_set():
                self.round(link)
        except (AgentError, OSError, ValueError):
            pass                        # the game closed (the agent gives the key back by itself)
        except Exception as e:
            carry_on(e, "the follow key")
            applog.crash("follow key thread %s" % self.pid)
        finally:
            if link is not None:
                self._give_back(link)
                link.close()

    def _say(self, line: str) -> None:
        self.host.log(line, True, self.host.character(self.pid) or None)

    def _say_unsupported(self) -> None:
        """Said once, and only when that game's character wants its follow key walked."""
        while not self.halt.is_set():
            if self.wanted:
                self._say(_("the follow key can't be walked: restart the game so the new agent loads"))
                return
            self.clock.wait(self.halt, IDLE)

    def round(self, link: OpenLink) -> None:
        """One turn of the loop: whose the key is, a new press, a step of the walk."""
        wanted = self.wanted
        if not wanted or self.host.run_for(self.pid) is not None:
            self._give_back(link)
            link.send("ping")           # (the agent drops a connection that asks nothing for two minutes)
            self.clock.wait(self.halt, IDLE)
            return
        keys = tuple(sorted(wanted["move_keys"].values()))
        if self.count is None or keys != self.watched:
            got: Any = link.json("pfollow on " + " ".join(keys))        # the player's presses of them counted
            if not got.get("ok"):
                # the game may not have loaded its follow yet: asked again, and said only when it stays so
                self.refusals += 1
                if self.refusals == TRIES:
                    self._say(_("the follow key can't be walked: {why}", why=got.get("why") or got.get("error")))
                self.clock.wait(self.halt, RETRY)
                return
            self.refusals = 0
            if self.count is None:
                self.count = int(got["count"])
            self.watched = keys
        pressed: Any = link.json("pfollow wait %d %d" % (self.count, WAIT_MS) if self.walk is None else "pfollow")
        self.moves = int(pressed.get("moves", self.moves))
        if int(pressed.get("count", self.count)) > self.count:
            self.count = int(pressed["count"])
            self._pressed(link, wanted, bool(pressed.get("two")))
        if self.cancelled.is_set():
            self.cancelled.clear()
            self._end("player")
        self._step()

    def _pressed(self, link: OpenLink, wanted: dict[str, Any], twice: bool) -> None:
        """A press of the follow key, on the target the game has selected. wanted: as round() read it (the
        window may have changed its mind since)."""
        ui: Any = link.json("mem ui")
        s: Any = link.json("mem state")
        target: object = ui.get("target") if jsonio.is_object(ui) else None
        me: dict[str, Any] = s.get("self") or {}
        entities: list[dict[str, Any]] = s.get("entities") or [] if s.get("ok") else []
        found = next((e for e in entities if e.get("id") == target), None)
        if found is None or target == me.get("id"):
            self._end("player")             # nobody to walk to: a walk under way ends, as a follow does
            return
        name = str(found.get("name") or "")
        following = self.walk is not None and self.walk.follow
        if self.walk is None:
            self.cancelled.clear()          # a Stop meant for the walk before this one
            self.walk = Walk(link, wanted["move_keys"], bool(wanted.get("diagonal", True)), int(found["id"]),
                             twice, self.moves, self.clock)
        else:
            self.walk.retarget(int(found["id"]), twice, self.moves)
        if twice:
            self.stopped = None
            self.followed = name
            self._say(_("following {name}", name=name))
        elif following:
            self.stopped = (self.clock.time(), self.followed)   # (the second press of a double may come now)
        self.name_of_target = name

    def _say_stopped(self, name: str) -> None:
        self._say(_("no longer following {name}", name=name))

    def _step(self) -> None:
        if self.stopped is not None and self.clock.time() - self.stopped[0] > TWICE:
            name, self.stopped = self.stopped[1], None
            self._say_stopped(name)
        if self.walk is None:
            return
        why = self.walk.step(self.moves)
        if why is None:
            self.walk.rest(self.halt)
        else:
            self._end(why)

    def _end(self, why: str) -> None:
        walk, self.walk = self.walk, None
        stopped, self.stopped = self.stopped, None
        if walk is None:
            return
        walk.release()
        if stopped is not None:
            self._say_stopped(stopped[1])
        if why in ("no way", "stuck"):
            self._say(_("can't get to {name}", name=self.name_of_target))
        elif why == "keys":
            self._say(_("key {key} didn't work: {why}", key=walk.refused[0], why=walk.refused[1]))
        elif walk.follow:
            self._say_stopped(self.followed)

    def _give_back(self, link: OpenLink) -> None:
        """No key held, and the follow key the game's again."""
        try:
            if self.walk is not None:
                self.walk.release()
                self.walk = None
                self.stopped = None
            if self.count is not None:
                self.count = None
                link.json("pfollow off")
        except (AgentError, OSError):
            pass                        # (a closed connection gives both back by itself)
