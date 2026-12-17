"""Which monsters we killed, from the game's own reports (agent v30 `casts`).

A monster is ours when it dies after one of our hits landed on it, whoever struck last: the game
shares a kill among everyone who hurt the monster, so one killed by two players counts for both.
The area skills' kills count too, though the bot never selected those monsters, and so do our
pet's: the game's own count is the player's and the pet's together (Scorpion Cave 2026-10-27: the
game said 298, the pet struck the last blow on 22, and the bot without them said 286). Counting only the
selected target's death, the bot was 5-7% short of the game over a night (Oct 14-15 packets: 166,
342 and 235 kills an hour against 157, 325 and 226 counted).

Sources: our casts with their hit results (target, result, amount; result & 7 == 2 is a dodge,
which does no harm) and the deaths the game reports as "id,0" lines, both read from the agent.
From agent 44 every cast also names its targets with their HP after it, other players' too: who
else is on a monster, and how fast it goes down (fighting.doomed).
"""

from __future__ import annotations

from typing import Any

from .. import jsonio
from ..link import JsonLink

KEEP = 60.0         # seconds one of our hits keeps a monster ours (a fight is far shorter)
DODGED = 2
SAME_DEATH = 1.0    # two reports of a monster's death this close are one (IN op=41 and op=42 may both tell it)
STRUCK_KEEP = 10.0  # seconds someone else's strikes on a monster are remembered (agent 44 "targets")


class KillTracker:
    def __init__(self, link: JsonLink) -> None:
        self.a = link
        self.since = 0          # agent clock (ms) of the newest cast or death read
        self.read = False       # the first update only notes the agent's clock (see update)
        self.begun = 0          # ms the run began (the bot's results): no death before it is its kill
        self.hit: dict[int, int] = {}       # monster id -> agent ms of our last hit on it
        self.live: bool | None = None       # None until read; False: the agent reports no deaths (before v30)
        self.seen: set[tuple[Any, ...]] = set()   # (kind, id, ms) read at the newest millisecond, so a reread skips them
        self.fresh: list[dict[str, Any]] = []     # casts read for the first time by the last update (all casters)
        self.died: list[int] = []           # every monster death the last update read, ours or not (spawns.py)
        self.own: set[int] = set()          # our pets' ids: their strikes are ours, not someone else's
        self.counted: dict[int, int] = {}   # monster id -> agent ms of the death last counted as ours
        self.struck: dict[int, list[tuple[int, float]]] = {}   # monster id -> [(agent ms, HP after it)] of someone else's strikes
        self.pet_struck: dict[int, int] = {}   # monster id -> agent ms of our pet's last strike

    def update(self, me_id: int) -> list[int]:
        """Read what happened since the last call: the ids of monsters that died with a hit of
        ours on them, each once. [] while the agent can't tell (self.live False). Someone else's
        strikes (agent 44) go to self.struck, our pets' to self.pet_struck.

        The agent keeps the casts and deaths of before this tracker's run (the last run's, or a
        fight played by hand): the next run counted the last one's kills as its own (kills=10
        ended after 3). So the first call reads the agent's clock and starts from it: everything
        up to then is skipped, and it returns no deaths."""
        self.fresh = []
        self.died = []
        # from one millisecond back: a cast or death noted in the same millisecond as the newest one
        # read, but just after that read, would otherwise be skipped for good
        r = self.a.json("casts %d" % (self.since - 1))
        if not jsonio.is_object(r) or "error" in r:
            return []
        before = -1
        if not self.read:
            self.read = True
            before = int(r.get("now") or 0)
            self.since = max(self.since, before)
        newest = self.since
        seen: set[tuple[Any, ...]] = set()
        casts: list[dict[str, Any]] = r.get("casts", [])
        for c in casts:
            newest = max(newest, c["t"])
            key = ("c", c.get("caster"), c.get("seq"), c["t"])
            seen.add(key)
            if key in self.seen or c["t"] <= before:
                continue
            self.fresh.append(c)
            if c.get("caster") != me_id:
                self._note_struck(c)
                continue
            for h in c.get("hits", []):
                # a row that isn't [id, result, ...] of whole numbers is no hit: it costs only itself, and
                # `since` still moves on (a TypeError out of here would read the same cast again for ever)
                if (jsonio.is_array(h) and len(h) >= 2 and isinstance(h[0], int) and isinstance(h[1], int)
                        and h[0] < 0 and h[1] & 7 != DODGED):
                    self.hit[h[0]] = c["t"]
        if "deaths" not in r:
            self.live = False       # no deaths: before v30, but its casts still feed the stats
            self.since = newest
            self.seen = {k for k in seen if k[-1] == newest}
            self._forget_old(newest)
            return []
        self.live = True
        out: list[int] = []
        deaths: list[list[int]] = r.get("deaths", [])
        for mid, t in deaths:
            newest = max(newest, t)
            seen.add(("d", mid, t))
            if ("d", mid, t) in self.seen or t <= before:
                continue
            self.died.append(mid)
            if self._ours(mid, t):
                out.append(mid)
        self.since = newest
        self.seen = {k for k in seen if k[-1] == newest}
        self._forget_old(newest)
        return out

    def start(self, me_id: int) -> None:
        """The run begins: the agent's clock is read now, if no update has yet. The first update skips
        everything before it (see update), so one left to a later look would skip a fight of the run's
        own first moments with it (a defence on the way to the farm)."""
        if not self.read:
            self.update(me_id)

    def _ours(self, mid: int, t: int) -> bool:
        """This death (t: agent ms) is a kill of ours not counted yet. What was noted of the monster
        goes: ids are reused, and the next life starts clean."""
        self.struck.pop(mid, None)
        pet = self.pet_struck.pop(mid, None)
        last = self.hit.pop(mid, None)
        counted = self.counted.get(mid)
        if counted is not None and t - counted <= SAME_DEATH * 1000:
            return False            # the same death again, with our last hit only now read
        if t < self.begun or not any(s is not None and t - s <= KEEP * 1000 for s in (last, pet)):
            return False
        self.counted[mid] = t
        return True

    def _forget_old(self, newest: int) -> None:
        cutoff = newest - KEEP * 1000
        for mid in [m for m, t in self.hit.items() if t < cutoff]:
            del self.hit[mid]
        for mid in [m for m, t in self.counted.items() if t < cutoff]:
            del self.counted[mid]
        old = newest - STRUCK_KEEP * 1000
        for mid in [m for m, rows in self.struck.items() if rows[-1][0] < old]:
            del self.struck[mid]
        for mid in [m for m, t in self.pet_struck.items() if t < cutoff]:
            del self.pet_struck[mid]

    def _note_struck(self, c: dict[str, Any]) -> None:
        """A cast by someone else (or our pet) at monsters: who is on which one, and its HP after."""
        caster = c.get("caster")
        if not isinstance(caster, int) or caster < 0:
            return              # a monster's own cast
        if caster in self.own:
            hits: list[list[Any]] = c.get("hits") or []
            for h in hits:
                if len(h) >= 2 and isinstance(h[0], int) and h[0] < 0 and isinstance(h[1], int) and h[1] & 7 != DODGED:
                    self.pet_struck[h[0]] = c["t"]
        targets: list[list[Any]] = c.get("targets") or []
        for row in targets:
            if len(row) < 2 or not isinstance(row[0], int) or row[0] >= 0:
                continue
            mid, hp = row[0], row[1]
            if caster in self.own:
                self.pet_struck[mid] = c["t"]
            elif isinstance(hp, (int, float)) and hp > 0:
                rows = self.struck.setdefault(mid, [])
                rows.append((c["t"], hp))
                # only the last STRUCK_KEEP seconds count for the rate: a monster a group keeps hitting
                # would otherwise grow its list for ever, and its rate be the whole fight's average
                old = c["t"] - STRUCK_KEEP * 1000
                while rows and rows[0][0] < old:
                    rows.pop(0)

    def claimed(self, mid: int) -> bool:
        """Someone else (another player or their pet) struck this monster lately."""
        return mid in self.struck

    def pets_alone(self, mid: int) -> bool:
        """Only our pet has been at it lately: its HP going down is our own doing."""
        return mid in self.pet_struck and mid not in self.struck

    def struck_rate(self, mid: int) -> float | None:
        """HP a second it is losing to someone else, from their strikes' HP readings (two at
        least, half a second apart), or None. The server's own numbers, timed to the
        millisecond: known from the second strike on, where the world's readings need a while."""
        rows = self.struck.get(mid) or []
        if len(rows) < 2 or rows[-1][0] - rows[0][0] < 500:
            return None
        drop = rows[0][1] - rows[-1][1]
        return 1000.0 * drop / (rows[-1][0] - rows[0][0]) if drop > 0 else None

    def tagged(self, mid: int) -> bool:
        """We have hurt this monster lately: it's partly ours, and finishing it gets the kill."""
        return mid in self.hit

    def hit_since(self, ms: int) -> "dict[int, int]":
        """The monsters our hits landed on from agent time ms on: {id: ms of the last hit}."""
        return {m: t for m, t in self.hit.items() if t >= ms}
