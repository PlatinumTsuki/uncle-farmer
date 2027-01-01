"""Looking for an announced treasure chest (chest_hunt_minutes).

What the game does (chestwatch.py, Margit Rainforest, 2026-11-14 and 2026-11-20):
  - When a chest appears on a field map, the players on that map alone are told, on channel 37
    with no sender: "There's a Shining Small Chest in Margit Rainforest. Go find it and see what's
    inside!". The line says where on the map no more than the game does: a player has to go and
    find it (the radar keys reach 20 steps; the agent sees things up to about 60).
  - "The lucky adventurer has opened the treasure chest in Margit Rainforest." follows when someone
    opens it.
  - On Margit Rainforest a chest came about every 21-24 minutes, and stayed unopened 3 to more than
    18 minutes (one player farming there opened 2 of 4, by chance). On a crowded map they go fast.

Live on Underwater World (2026-11-20, a crowded map), a chest came every 3 to 5 minutes and was
opened 3 seconds to 3 minutes after its announcement: a hunt never got there first. Both lines are
heard whether we hunt or not, so the bot times every chest of the map it is on (not those it opens
itself, even before it has read their announcement: that says nothing of how fast the others are;
nor one that left after its own choice with nothing for it, or has yet to be judged: the game
doesn't say who opened it): when the last
QUICK_OF were opened under MIN_LIFE seconds after their announcement on average, it doesn't hunt
there (said once), and takes it up again once chests stay unopened longer (a quiet hour).

So when our map's chest is announced (and the map is worth it), the farm loop stops picking monsters (it still fights what
attacks us) and sweeps the farm area in lanes LANE steps apart - the ground the agent sees from
each lane overlaps the next - riding the Swift fusion beast as on a trip, nearest unseen ground
first. chests.open_nearby opens the chest once it is in sight. The hunt ends when the chest is
opened (by us or as the game announces) or leaves after our choice, when the whole area has been
seen, or after
chest_hunt_minutes (0: never hunt, chests are only opened when they turn up in sight).
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from typing import Any, TYPE_CHECKING

from .. import atlas
from ..atlaslib import cell_on
from ..i18n import _
from . import bosses, chests

if TYPE_CHECKING:
    from .bot import Bot

CHANNEL = 37
APPEARED = re.compile(r"There's a .*?Chest in (.+?)\. Go find it", re.I)
OPENED = re.compile(r"opened the treasure chest in (.+?)\.", re.I)
LISTEN_EVERY = 2.0      # seconds between two reads of the chat
LANE = 100              # steps between two sweep lanes (the agent sees about 60 each side)
VIEW = 50               # a sweep point within this of where we have been counts as seen
QUICK_OF = 3            # the last this many chests of a map decide whether it is worth a hunt:
MIN_LIFE = 120.0        # ... opened this soon after their announcement on average, it isn't


class Hunt:
    """One map's announced chest, and the ground looked over for it."""

    def __init__(self, mid: int, since: float, ours: int = 0) -> None:
        self.mid = mid
        self.since = since
        self.ours = ours              # chests gone after our choice when it began: one more ends it
        self.points: list[tuple[int, int]] | None = None
        self.seen: list[tuple[float, float]] = []
        self.stopped_walk = False     # a patrol walk has been ended for it


def _state(bot: Bot) -> dict[str, Any]:
    st: dict[str, Any] = bot.__dict__.setdefault("chest_hunt", {
        "mark": None, "listened": -1e9, "hunt": None,
        "appeared": {},      # map -> (when its last chest was announced, chests.gone_after_choice then)
        "lives": {},         # map -> seconds its last chests stayed unopened, newest last
        "quick": set(),      # maps said to be too quick to hunt on
    })
    return st


def worth(bot: Bot, mid: int) -> bool:
    """Whether a hunt has a chance on this map: fewer than QUICK_OF chests timed yet, or they
    stayed unopened MIN_LIFE seconds or more on average."""
    lives: list[float] = _state(bot)["lives"].get(mid, [])[-QUICK_OF:]
    return len(lives) < QUICK_OF or sum(lives) / len(lives) >= MIN_LIFE


def _timed(bot: Bot, mid: int, life: float) -> None:
    """One more chest of this map timed: say when the map turns too quick to hunt on, or back."""
    st = _state(bot)
    lives: list[float] = st["lives"].setdefault(mid, [])
    lives.append(life)
    del lives[:-QUICK_OF]
    ok = worth(bot, mid)
    if not ok and mid not in st["quick"]:
        st["quick"].add(mid)
        bot.log(_("chests on {map} are opened by others within {n} s on average - not looking for them here",
                  map=atlas.label(mid), n=int(sum(lives) / len(lives))), speak=True)
    elif ok and mid in st["quick"]:
        st["quick"].discard(mid)
        bot.log(_("chests on {map} stay unopened longer now - looking for them again", map=atlas.label(mid)))


def listen(bot: Bot, mid: int) -> Hunt | None:
    """Read the chat's new lines (every LISTEN_EVERY seconds): our map's chest announced starts a
    hunt, its opening ends it. Returns the hunt under way, if any."""
    st = _state(bot)
    now = bot.clock.time()
    hunt: Hunt | None = st["hunt"]
    if hunt is not None and hunt.mid != mid:
        hunt = st["hunt"] = None          # another map: that chest is not ours to look for
    if now - st["listened"] < LISTEN_EVERY:
        return hunt
    st["listened"] = now
    try:
        if st["mark"] is None:            # only what is said from now on
            st["mark"] = int(bot.a.json("chat 0").get("last", 0))
            return hunt
        got = bot.a.json("chat %d" % st["mark"])
    except Exception:                     # an agent without the chat: no hunts, never a crash
        return hunt
    st["mark"] = int(got.get("last", st["mark"]) or st["mark"])
    here = atlas.name(mid).strip().lower()
    lines: list[dict[str, Any]] = got.get("chat") or []
    for line in lines:
        if line.get("channel") != CHANNEL or line.get("name"):
            continue
        text = str(line.get("text") or "")
        said = now - float(line.get("age_ms") or 0) / 1000.0     # when the game said it
        m = APPEARED.search(text)
        if m and m.group(1).strip().lower() == here:
            before = st["appeared"].get(mid)
            if before is not None and not bot.chests.ours_since(mid, before[0]):
                _timed(bot, mid, said - before[0])   # never opened: at least that long
            st["appeared"][mid] = (said, bot.chests.gone_after_choice)
            # one in sight can be opened before its line is read: nothing left to look for then
            wanted = worth(bot, mid) and not bot.chests.ours_since(mid, said)
            hunt = st["hunt"] = Hunt(mid, now, bot.chests.gone_after_choice) if wanted else None
            continue
        m = OPENED.search(text)
        if m and m.group(1).strip().lower() == here:
            began = st["appeared"].pop(mid, None)
            unjudged = bot.chests.undecided(mid, now)     # it may be the one we have yet to judge
            # one we chose on says nothing of the others: counted since its announcement was read
            # (began[1]), or chosen since it was said (opened before it was read)
            if began is not None and not unjudged and bot.chests.gone_after_choice == began[1] \
                    and not bot.chests.ours_since(mid, began[0]):
                _timed(bot, mid, said - began[0])
            if hunt is not None and not unjudged and bot.chests.gone_after_choice == hunt.ours \
                    and hunt.points is not None:
                bot.log(_("the chest was opened by someone else - back to farming"))
            hunt = st["hunt"] = None
            bot.chests.forget(mid)
    return hunt


def stops_walk(bot: Bot, mid: int) -> bool:
    """A patrol walk reads the chat too: an opening is heard at once, and our map's chest just
    announced ends the walk (once), so the looking starts now and not where the walk ends."""
    if not bot.p.get("chest_hunt_minutes", 5) or not bot.p.get("open_chests", True) or \
            getattr(bot, "in_instance", False):
        return False
    h = listen(bot, mid)
    if h is None or h.points is not None or h.stopped_walk:
        return False
    h.stopped_walk = True
    return True


def lanes(lo: int, hi: int, lane: int = LANE) -> list[int]:
    """Where the lanes run across [lo, hi]: half a lane in, then a lane apart. A side narrower
    than half a lane still gets one, down its middle (a long narrow patrol area had none at
    all, and was taken for searched before a step was walked)."""
    return list(range(lo + lane // 2, hi + 1, lane)) or [(lo + hi) // 2]


def sweep_points(mid: int, area: Sequence[float] | None, me: dict[str, Any],
                 lane: int = LANE) -> list[tuple[int, int]]:
    """Walkable points along lanes `lane` apart over the area (the whole map without one), lane by
    lane, back and forth: what the hunt walks to, nearest unseen first. Only those in the part of
    the map we stand in: walk_to finds no way into a part walled off from ours."""
    m = atlas.model(mid)
    mx, my = cell_on(m, me["x"], me["y"])
    ours = m.comp_of(mx, my) if m.ok(mx, my) else None
    x0, y0, x1, y1 = (int(v) for v in (area or (1, 1, m.w, m.h)))
    out: list[tuple[int, int]] = []
    xs = lanes(x0, x1, lane)
    for i, y in enumerate(lanes(y0, y1, lane)):
        for x in (xs if i % 2 == 0 else xs[::-1]):
            c = m.nearest_walkable(x, y, radius=lane // 3)
            if c is None or m.portal[c[1], c[0]] or (ours is not None and m.comp_of(c[0], c[1]) != ours):
                continue
            out.append((int(c[0]), int(c[1])))
    return out


def hunt(bot: Bot, snap: dict[str, Any], mid: int, area: Sequence[float] | None) -> bool:
    """Once each time round the farm loop, after chests in sight had their chance: our map's chest
    has been announced and is still to be found, so walk on to the nearest ground not looked over
    yet. True when we walked (the loop looks again). Not while something attacks us (that fight
    first), nor in a dungeon, nor with chests switched off."""
    minutes = bot.p.get("chest_hunt_minutes", 5)
    if not minutes or not bot.p.get("open_chests", True) or getattr(bot, "in_instance", False):
        return False
    h = listen(bot, mid)
    if h is not None and bot.chests.gone_after_choice > h.ours:
        _state(bot)["hunt"] = h = None    # gone after our choice, with its loot or without: over
    if h is None or chests.in_sight(snap) or bot.attackers():
        return False
    now = bot.clock.time()
    me = snap["self"]
    if h.points is None:
        mine = bosses.player_no_go(bot)      # never swept through: the player's no-go circles
        h.points = [p for p in sweep_points(mid, area, me) if bosses.clear_of(p, mine)]
        bot.log(_("a chest turned up on {map} - looking for it (up to {n} minutes)",
                  map=atlas.label(mid), n=int(minutes)), speak=True)
    h.seen.append((me["x"], me["y"]))
    if now - h.since > minutes * 60:
        return _give_up(bot, _("no chest found in {n} minutes - back to farming", n=int(minutes)))
    left = [p for p in h.points if all(math.hypot(p[0] - x, p[1] - y) > VIEW for x, y in h.seen)]
    if not left:
        return _give_up(bot, _("looked over the whole area, no chest - back to farming"))
    goal = min(left, key=lambda p: math.hypot(p[0] - me["x"], p[1] - me["y"]))
    h.seen.append(goal)               # tried once, whatever the walk does: never the same point twice

    def found(_me: dict[str, Any]) -> bool:
        # the chest, the hunt over - or a boss coming (bosses.coming): the walk stops there and the
        # farm loop walks off from it (keep_away), as a patrol walk does
        snap = bot.snap()
        return (bool(chests.in_sight(snap)) or listen(bot, mid) is not h
                or bosses.coming(bot, snap) is not None)
    was = (getattr(bot, "traveling", False), getattr(bot, "chest_hunting", False))
    bot.traveling = True              # the Swift fusion beast, and a stop for whatever attacks us
    bot.chest_hunting = True          # but still the farm map: a boss coming and a lost fight count
    try:
        with bot.timed("search"):
            bot.walk_to((float(goal[0]), float(goal[1])), near=found)
    finally:
        bot.traveling, bot.chest_hunting = was
    return True


def _give_up(bot: Bot, why: str) -> bool:
    _state(bot)["hunt"] = None
    bot.log(why)
    return False
