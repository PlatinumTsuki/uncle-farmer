"""Watching over a visit to a secret room (chores.share_visit), while we practise or wait there.

The assistant does the killing; the character can walk but not attack. So one look (tick) is: the
usual Stop, pause and daily stop; a death or a hit (a red potion); popups; what players asked by
private message (home, come...); while practising, the drop time kept in reserve and the stop
before the next level; a full bag
(thrown away and stored on the spot, at the room's own storehouse - there is no shop, and nothing
is ever sold); the fresh corpses the assistants leave; and now and then the Manager's count of the
assistant's kills and of the practice time left. Game facts: menus and NPCs as seen in room 205.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..i18n import _
from . import corpses
from .botparts.bag import load_stalled
from .botparts.base import Stopped, in_secret_room

if TYPE_CHECKING:
    from .bot import Bot

WATCH_EVERY = 5.0        # seconds between two looks
HARVEST_EVERY = 2.0      # ... with corpse harvesting on: a corpse is gone in a few seconds
BAG_EVERY = 30.0         # seconds between two looks at the bag
BAG_RETRY = 300.0        # ... after it stayed full (a walk to the storehouse each time would be no use)
DROP_EVERY = 30.0        # seconds between two looks at the drop time
MANAGER_EVERY = 300.0    # seconds between two questions to the Manager
HARVEST_MOST = 10        # corpses tried in one look, before the rest of the look gets its turn
PRACTICE_MOST = 3 * 3600 + 600   # practising until the day's 3 hours are used: never longer in there
MANAGER_AT = (101.0, 100.0)    # the room's Manager, seen there in rooms 205 and 209
STORE = "Ansible Space-Time Storehouse"      # the room's own, seen at (111, 100)
STORE_AT = (111.0, 100.0)

KILLED = re.compile(r"assistant has killed\s+(\d+)\s+monsters?", re.I)


def practice_left(text: str) -> int | None:
    """Seconds of practice time the Manager says are left, or None."""
    m = re.search(r"(?:still have|remaining practice time for today is)\s+(?:(\d+)\s*hours?)?\s*(?:(\d+)\s*minutes?)?"
                  r"\s*(?:(\d+)\s*seconds?)?", text, re.I)
    if not m or not any(m.groups()):
        return None
    h, mi, s = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + s


@dataclass
class Visit:
    """One visit (share_visit), over as many stays in a room as the town trips make of it."""
    left: float = 0.0             # seconds of practice still to do, counted only in a room
    read: Callable[[Bot], tuple[str, bool]] | None = None   # (the Manager's words, no assistant out any more)
    end: float = 0.0              # while in a room: the practice asked for is done then
    wait: float = 0.0             # a farm's trip left this long before a half hour: it waits that long for it
    first: int | None = None      # the assistant's kills, first and last reading of this stay
    last: int | None = None
    earlier: int = 0              # ... of the stays already left
    counted: bool = False         # the Manager told a count at all
    gone: bool = False            # no assistant out though the day's practice time isn't used up
    told_nobody: bool = False     # "nobody to share with" has been said aloud in this visit
    over_at: float | None = None  # the day's practice time runs out then (the last reading)
    bag_next: float = 0.0
    drop_next: float = 0.0
    manager_next: float = 0.0
    load_seen: list[tuple[float, int, int]] = field(default_factory=lambda: [])   # (its own: load_stalled)
    said_full: bool = False

    def begin(self, now: float) -> None:
        """Into a room: the practice time runs, the readings start over."""
        self.end = now + self.left
        self.first = self.last = None
        self.over_at = None
        self.bag_next = self.drop_next = 0.0
        self.manager_next = now + MANAGER_EVERY
        self.load_seen = []

    def leave(self, now: float) -> None:
        """Out of the room: what was practised is off what is left, its kills are kept."""
        self.left = self.remaining(now)
        self.earlier += self._stay_kills()
        self.first = self.last = None
        self.end = 0.0

    def remaining(self, now: float) -> float:
        return max(0.0, self.end - now)

    def _stay_kills(self) -> int:
        if self.first is None or self.last is None:
            return 0
        return self.last - self.first if self.last >= self.first else self.last    # (a count that restarted)

    def kills(self) -> int:
        """The assistant's kills seen over the visit."""
        return self.earlier + self._stay_kills()

    def note(self, text: str, now: float) -> None:
        """What the Manager's menu says: the kills so far and the practice time left."""
        m = KILLED.search(text)
        if m:
            n = int(m.group(1))
            if self.first is None:
                self.first = n
            self.last = n
            self.counted = True
        left = practice_left(text)
        if left is not None:
            self.over_at = now + left


def ends_the_run(b: Bot, e: Stopped) -> bool:
    """A Stopped that is the run's own end, not a part of the visit that failed: Stop, a stop rule,
    gear nothing can mend, a player's home or come."""
    return (b.stop_event.is_set() or e.final or getattr(e, "gear_broken", False)
            or getattr(e, "asked", False) or getattr(e, "stay", False))


def read(b: Bot, visit: Visit) -> None:
    """Ask the Manager. A menu that doesn't come is passed over: the last words stand."""
    if visit.read is None:
        return
    try:
        text, gone = visit.read(b)
    except Stopped as e:
        if ends_the_run(b, e):
            raise
        b.log(_("secret room: the Manager didn't answer ({why}) - asked again later", why=e))
        return
    now = b.clock.time()
    visit.note(text, now)
    visit.gone = gone and (practice_left(text) or 0) > 0
    if gone:
        visit.over_at = now          # no assistant out any more: nothing more is practised


def report(b: Bot, visit: Visit) -> None:
    """Say how many monsters the assistant killed (once, as the visit ends) and keep it."""
    if not visit.counted:
        return
    n = visit.kills()
    b.log(_("secret room: the assistant killed 1 monster") if n == 1
          else _("secret room: the assistant killed {n} monsters", n=n), speak=n > 0)
    tally = getattr(b, "tally", None)
    if tally is not None and n > 0:
        tally.note_assistant_kills(n)


def drop_reached(b: Bot, force: bool = False) -> bool:
    """The drop time is down to what the player keeps (a room spends it like a farm)."""
    got = b.drop_to_farm(b.refresh_sheet(force=force) or {})
    return got is not None and got[1] <= 0


def level_near(b: Bot, force: bool = False) -> int | None:
    """The experience the next level still needs, when that is under what "Stop before the next level" (or the
    plan's keep_level) keeps: the assistant's kills give experience. None when there is no such stop."""
    goal = b.level_goal()
    if not goal:
        return None
    need = (b.refresh_sheet(force=force) or {}).get("xp_needed")
    return int(need) if isinstance(need, (int, float)) and 0 <= need < goal else None


def house(b: Bot) -> tuple[int, str, float, float]:
    """The storehouse in the room we stand in, as an NPC town.visit can go to."""
    mid = b.map_id()
    for e in b.snap().get("entities", []):
        if str(e.get("name") or "").strip().lower() == STORE.lower():
            return mid, str(e["name"]), float(e["x"]), float(e["y"])
    return mid, STORE, STORE_AT[0], STORE_AT[1]


def look_bag(b: Bot, visit: Visit, practising: bool) -> str:
    """A bag at its full mark: throw away what the bag manager says, then store its storehouse list
    at the room's own. Still full while practising: the player's "When the bag is full" ("full":
    no more practice; "unload": out to town and back). "" to go on."""
    now = b.clock.time()
    visit.bag_next = now + BAG_EVERY
    sheet = b.refresh_sheet()
    tally = getattr(b, "tally", None)
    if tally is not None:
        tally.update(b)
    if not sheet or not sheet.get("maxload") or sheet["maxload"] <= 0 or sheet.get("load", -1) < 0:
        return ""
    full = b.p.get("bag_full_at", 100)
    share = 100.0 * sheet["load"] / sheet["maxload"]
    b.load_share = share
    visit.load_seen, stalled = load_stalled(visit.load_seen, sheet, full, now, b.last_sheet, visit.kills())
    if share < full and not stalled:
        visit.said_full = False
        return ""
    before = sheet["load"]
    sheet, share, _threw = b.lighten_bag(sheet, full)
    # (a stalled bag, a hair under the mark, is full until something leaves it)
    if share >= full or (stalled and sheet["load"] >= before):
        from . import town                      # town's errands use the whole Bot
        if town.store_at(b, house(b)):
            sheet, share = b.settle_load(sheet, full)
    if share < full and not (stalled and sheet["load"] >= before):
        visit.load_seen = []
        return ""
    visit.bag_next = b.clock.time() + BAG_RETRY
    if not practising:
        return ""                               # a short wait: the farm's own check applies the setting
    return _full_bag(b, visit, int(share))


def _full_bag(b: Bot, visit: Visit, share: int) -> str:
    what = b.p.get("when_bag_full", "stop")
    if what == "stop":
        b.log(_("the bag is {pct}% full with things you keep - no more practice in the secret room", pct=share),
              speak=True)
        return "full"
    if what != "nothing":                                  # (as bag_check reads the setting)
        from . import restarts
        return "" if restarts.put_off(b) else "unload"    # (within minutes: the trip is made after it)
    if not visit.said_full:
        visit.said_full = True
        b.log(_("the bag is {pct}% full - practising on in the secret room", pct=share), speak=True)
    return ""


def harvesting(b: Bot) -> bool:
    """Corpses are being harvested: looked for often."""
    return bool(b.p.get("corpse_skill", False)) and not corpses.state(b).off


def harvest(b: Bot) -> None:
    """The fresh corpses of the assistants, ours and the others'."""
    if not harvesting(b):
        return
    was_blocked, was_busy = getattr(b, "skills_blocked", False), getattr(b, "doing_request", False)
    b.skills_blocked = True                   # no heal or support skill on the way to a corpse
    # A private message (home, come...) waits for the next look: the walk to a corpse must not carry
    # it out half way, with the trip it asks made with the skills held.
    b.doing_request = True
    try:
        for _try in range(HARVEST_MOST):
            if not b.requests.empty() or not corpses.harvest(b, b.snap(), room=True):
                return
            b.check()
    finally:
        b.skills_blocked, b.doing_request = was_blocked, was_busy


def every(b: Bot) -> float:
    """Seconds to wait before the next look."""
    return HARVEST_EVERY if harvesting(b) else WATCH_EVERY


def tick(b: Bot, visit: Visit) -> str:
    """One look around in the room. "" to go on, else why the stay is over: "out" (the game moved
    us, or a request did), "drop", "level", "full", "unload", "time" or "gone" (the assistant)."""
    b.check()
    if not in_secret_room(b):
        over = visit.over_at is not None and b.clock.time() >= visit.over_at - WATCH_EVERY
        b.log(_("secret room: today's practice time is used up") if over else
              _("secret room: the game moved us out"), speak=True)
        return "out"
    b.heal_in_room()
    b.clear_popups()
    b.run_requests()                 # home, come, wait...: now, not after the visit
    if not in_secret_room(b):
        return "out"
    now = b.clock.time()
    practising = visit.remaining(now) > 0
    if now >= visit.drop_next:
        visit.drop_next = now + DROP_EVERY
        if drop_reached(b):
            b.log(_("the drop time is down to what you keep - leaving the secret room"), speak=True)
            return "drop"
        need = level_near(b)
        if need is not None:
            b.log(_("the next level needs only {n} experience - leaving the secret room", n=need), speak=True)
            return "level"
    if now >= visit.bag_next:
        why = look_bag(b, visit, practising)
        if why:
            return why
    harvest(b)
    if b.clock.time() >= visit.manager_next:
        visit.manager_next = b.clock.time() + MANAGER_EVERY
        read(b, visit)
    if practising and visit.over_at is not None and b.clock.time() >= visit.over_at:
        b.log(_("secret room: the assistant is gone - practice over") if visit.gone else
              _("secret room: today's practice time is used up"), speak=True)
        return "gone" if visit.gone else "time"
    return ""


__all__ = ["PRACTICE_MOST", "Visit", "drop_reached", "every", "practice_left", "read", "report", "tick"]
