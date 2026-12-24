"""Opening the treasure chests that turn up while farming.

What the game does, watched live on Margit Rainforest (2026-11-14, chestwatch.py):
  - Now and then a chest appears somewhere on a field map, and the game tells the players on that
    map (channel 37): "There's a Shining Small Chest in Margit Rainforest. Go find it and see
    what's inside!" - only a big loot, once opened, is told to the whole server. Players know of
    about twenty field maps they turn up on (Margit Rainforest, Wolf Prairie, Carter Plain, Fred
    Forest...); any map is looked at here, and chesthunt.py goes looking for an announced one.
  - To the agent the chest is a monster named "Chest" (side -2, as monsters are) with 20,000,000
    max hp: exactly a town NPC's, which is why targets() never took it (NPC_HP) and the bot walked
    past every chest. Its hp goes down a little as players hit it by mistake; it doesn't die.
  - It opens like an NPC: from about 4 steps, select it and press Enter; a menu offers "Open the
    chest", and choosing it opens it at once, with no wait. The chest leaves sight, the loot is in
    the bag straight away (9190 arnebia and 24 Level 1 Obsidian Shard, that time), and channel 37
    says "The lucky adventurer has opened the treasure chest in Margit Rainforest.".
  - The first player there gets it: one that is gone before we arrive was someone else's.

So between fights the farm loop looks for a chest in sight - or one seen in the last few minutes,
even in the middle of a fight, and out of sight since - and, when there is one we can walk to
with no boss near it and nothing hitting us, goes and opens it the way talk() opens an NPC. Others
race for it, so a chest still there after "Open the chest" is chosen again at once, TRIES times in
all. One that still stays, or that we can't talk to, is left alone only PAUSE seconds - the farm
goes on meanwhile, so a chest behind a wall can't hold it up - and then tried again for as long as
it is there. A player who'd rather not can turn it off (profile open_chests).

A chest is counted as ours when it leaves sight within GONE_WAIT of our choice. The game doesn't say
who opened it: one another player opens in that wait, when our own choice did nothing, is counted as
ours too.
"""

from __future__ import annotations

import math
from collections.abc import Generator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from ..i18n import _
from . import bosses, transactions

if TYPE_CHECKING:
    from .bot import Bot

NAME = "Chest"                # the chest's name to the agent, whatever the broadcast calls it
OPEN = r"open the chest"      # its menu entry
MOST_STEPS = 80               # walking steps we go out of our way for a chest
REMEMBERED_STEPS = 160        # ... for one seen earlier (in a fight) that is out of sight now
REMEMBER = 300.0              # seconds a chest seen and gone out of sight is still gone back for
TRIES = 3                     # choices on a chest that stays there, before it is left a moment
PAUSE = 20.0                  # seconds a chest that wouldn't open is left alone, then tried again
GONE_WAIT = 2.0               # seconds the game is given to take the opened chest away
SPOT_SEEN = 30.0              # steps: a chest's place this close is surely in view (the agent sees ~60)
EMPTY_FOR = 1.5               # seconds it stays empty there before the chest is taken for gone (a map
                              # just entered may not have shown everything yet)


class Chests:
    """What the bot knows about the chests it has met during a run."""

    def __init__(self) -> None:
        self.opened = 0
        self.skip: dict[int, float] = {}     # chest id -> left alone until (clock time)
        self.failed: dict[int, int] = {}     # chest id -> choices that left it there, since its last pause
        self.unanswered: dict[int, int] = {}  # chest id -> talks that failed with it there, since its last pause
        self.said: dict[int, set[str]] = {}  # chest id -> why it didn't open, as said aloud already
        self.seen: dict[int, tuple[Any, float, float, float]] = {}   # chest id -> (map, x, y, when)
        self.empty: dict[int, float] = {}    # chest id -> since when its place is seen without it

    def note(self, snap: dict[str, Any], now: float) -> None:
        """Every look at the game (snap): the chests in sight, kept with where and when. A chest
        that came into sight in the middle of a fight and went out of it before the fight ended
        was forgotten: live, one went unopened for three minutes that way. One whose place is now
        close by and empty is gone (someone opened it): no walking all the way back for it."""
        where: dict[str, Any] = snap.get("map") or {}
        mid = where.get("id")
        for e in snap.get("entities", ()):
            if is_chest(e):
                self.seen[e["id"]] = (mid, e["x"], e["y"], now)
        self._drop_gone(snap, mid, now)

    def _drop_gone(self, snap: dict[str, Any], mid: Any, now: float) -> None:
        """Forget the chests of this map whose place has been in view and empty for EMPTY_FOR."""
        me: dict[str, Any] | None = snap.get("self")
        if not me or "entities" not in snap:
            return
        sight = {e["id"] for e in in_sight(snap)}
        for k, (m, x, y, _when) in list(self.seen.items()):
            if m != mid or k in sight or math.hypot(x - me["x"], y - me["y"]) > SPOT_SEEN:
                self.empty.pop(k, None)
            elif now - self.empty.setdefault(k, now) >= EMPTY_FOR:
                self._drop(k)

    def remembered(self, mid: Any, now: float, sight: set[int]) -> list[dict[str, Any]]:
        """Chests seen on this map within REMEMBER seconds that are out of sight now, as entities
        to walk back to."""
        for k in [k for k, v in self.seen.items() if now - v[3] > REMEMBER]:
            self._drop(k)
        return [{"id": k, "kind": "monster", "name": NAME, "x": x, "y": y, "remembered": True}
                for k, (m, x, y, _t) in self.seen.items() if m == mid and k not in sight]

    def forget(self, mid: Any = None, cid: int | None = None) -> None:
        """A chest opened (by us or, as the game announces, by someone): no going back for it."""
        for k in [cid] if cid is not None else [k for k, v in self.seen.items() if v[0] == mid]:
            self._drop(k)

    def pause(self, cid: int, now: float) -> None:
        """Leave a chest that wouldn't open alone for PAUSE seconds; it is tried afresh after."""
        self.skip[cid] = now + PAUSE
        self.failed.pop(cid, None)
        self.unanswered.pop(cid, None)

    def _drop(self, cid: int) -> None:
        """A chest gone, or not seen for long: nothing of it is kept (the game may use its id for
        another one)."""
        self.seen.pop(cid, None)
        self.empty.pop(cid, None)
        self.failed.pop(cid, None)
        self.unanswered.pop(cid, None)
        self.said.pop(cid, None)


def is_chest(e: dict[str, Any]) -> bool:
    return (e.get("kind") == "monster" and (e.get("name") or "").strip().lower() == NAME.lower()
            and e.get("hp", 0) > 0)


def in_sight(snap: dict[str, Any], cid: int | None = None) -> list[dict[str, Any]]:
    """The chests in this look; cid: only that one."""
    return [e for e in snap.get("entities", ()) if is_chest(e) and (cid is None or e["id"] == cid)]


def stops_walk(bot: Bot, snap: dict[str, Any]) -> bool:
    """A patrol walk ends here: a chest has come into view and we would go and open it."""
    return bool(in_sight(snap)) and pick(bot, snap) is not None


def pick(bot: Bot, snap: dict[str, Any]) -> dict[str, Any] | None:
    """The chest to open now: the nearest one in sight we can walk to, no boss near it and not
    left alone. None when there is none, or when something is hitting us (that fight first)."""
    found = in_sight(snap)
    known: Chests | None = getattr(bot, "chests", None)
    if (not found and not (known and known.seen)) or not bot.p.get("open_chests", True) or bot.in_instance:
        return None
    now = bot.clock.time()
    where: dict[str, Any] = snap.get("map") or {}
    found += bot.chests.remembered(where.get("id"), now, {e["id"] for e in found})
    if not found or bot.attackers():
        return None
    keep = bot.p.get("boss_distance", 40)
    boss_list = bosses.in_sight(snap) if keep else []
    mine = bosses.player_no_go(bot)          # a chest in a no-go circle the player drew stays there
    best: tuple[float, dict[str, Any]] | None = None
    for e in found:
        if bot.chests.skip.get(e["id"], 0) > now or (boss_list and bosses.too_close(e, boss_list, keep)):
            continue
        if mine and not bosses.clear_of((e["x"], e["y"]), mine):
            continue
        steps = bot.walk_dist(snap, e, REMEMBERED_STEPS if e.get("remembered") else MOST_STEPS)
        if steps != math.inf and (best is None or steps < best[0]):
            best = (steps, e)
    return best[1] if best else None


def open_nearby(bot: Bot, snap: dict[str, Any]) -> bool:
    """Open the chest pick() finds. True when it went for one (opened or not): the farm loop
    looks again before anything else."""
    chest = pick(bot, snap)
    if chest is None:
        return False
    me = snap["self"]
    n = int(round(math.hypot(chest["x"] - me["x"], chest["y"] - me["y"])))
    if chest.get("remembered"):
        bot.log(_("going back to the chest seen {n} steps away: going to open it", n=n))
    else:
        bot.log(_("a chest in sight, {n} steps away: going to open it", n=n))
    before = _bag(bot)
    if chest.get("remembered") and _gone_on_the_way(bot, chest):
        bot.log(_("the chest is gone: someone else opened it"))
        return True
    try:
        with bot.timed("approach"):
            opened = _open(bot, chest)
    finally:
        bot.close_dialogs()
        bot.set_modes()           # talk() left the target key on NPCs
        bot.modes_done = True
    c = bot.chests
    if opened:
        c.forget(cid=chest["id"])
        c.opened += 1
        if bot.tally is not None:
            bot.tally.note_chest()
        bot.log(_("opened a chest ({n} this run)", n=c.opened), speak=True)
        _say_loot(bot, before)
    elif _gone(bot, chest):
        c.forget(cid=chest["id"])
        bot.log(_("the chest is gone: someone else opened it"))
    return True


def _gone(bot: Bot, chest: dict[str, Any]) -> bool:
    """Out of sight with its place in view: taken. Out of sight from further off (we never got
    there), we can't tell, and it is kept."""
    snap = bot.snap()
    me = snap["self"]
    return not in_sight(snap, chest["id"]) and math.hypot(chest["x"] - me["x"], chest["y"] - me["y"]) <= SPOT_SEEN


@contextmanager
def _said_once(bot: Bot, heard: set[str]) -> Generator[None]:
    """Around talk() and choose() for one chest: why they got nowhere is said aloud once for that
    chest (dialogs.say_trouble), as one that stays is tried again for as long as it is there.
    Everything else - a warning on the walk there, health, repairs - is said as ever."""
    bot.trouble_heard = heard
    try:
        yield
    finally:
        bot.trouble_heard = None


def _gone_on_the_way(bot: Bot, chest: dict[str, Any]) -> bool:
    """Walk back toward a chest out of sight until it shows, or its place is seen empty (True)."""
    cid = chest["id"]

    def known(_me: dict[str, Any]) -> bool:
        return bool(in_sight(bot.snap(), cid)) or cid not in bot.chests.seen

    with bot.timed("approach"):
        if bot.walk_to((chest["x"], chest["y"]), near=known) == "stuck":
            bot.stuck_in_a_row = 0        # a chest we can't get to is not a lost bot (as approach())
        if not in_sight(bot.snap(), cid) and cid in bot.chests.seen:
            bot.sleep(EMPTY_FOR)          # arrived before the empty place was taken for sure
            bot.snap()
    return cid not in bot.chests.seen


LOOT_WAIT = 3.0               # seconds the chest's arnebia and items get to reach the bag


def _bag(bot: Bot) -> dict[str, int] | None:
    """The bag before a chest is opened (None when it can't be read: no loot line then)."""
    try:
        return transactions.read(bot)       # None too when the game answered with an error
    except Exception:          # a reading that fails must never stop the opening
        return None


def _say_loot(bot: Bot, before: dict[str, int] | None) -> None:
    """What the chest gave, into the log: the game puts it in the bag at once, the arnebia a
    moment later (as a sale's). Kept to measure what a chest is worth against the time a hunt
    costs (a night of 15 hunts on Margit Rainforest could only be judged on two old readings)."""
    if before is None:
        return
    try:
        deal = transactions.InventoryTransaction(before)
        rows = bot.bag_rows()
        names = transactions.spellings_of(rows)      # as the game spells them, from the first reading
        after = deal.paid(bot, transactions.counts_of(rows), LOOT_WAIT)
        if not after and getattr(bot, "bag_unread", False):
            return                          # no bag to compare with: no loot line, never a wrong one
        names.update(transactions.spellings_of(bot.bag_rows()))     # a later reading may know more
    except Exception:
        return
    got = [(names.get(n) or n, after[n] - before.get(n, 0)) for n in after if after[n] > before.get(n, 0)]
    got.sort(key=lambda g: (g[0].lower() != transactions.ARNEBIA, g[0].lower()))
    if got:
        bot.log(_("the chest gave: {loot}", loot=", ".join("+{:,} {}".format(d, n) for n, d in got)))
    else:
        bot.log(_("the chest gave nothing that reached the bag"))


def _open(bot: Bot, chest: dict[str, Any]) -> bool:
    """Walk up to it, Enter, "Open the chest"; True once it has gone from sight after our choice.
    A chest still there is tried again at once, TRIES times in all, as long as it is still the one
    to open (_still): a fight or a boss comes first, and it is taken up again right after. With
    the character's menu_keys_retry ticked (off by default), the tries after the first choose with
    the keys (bot.choose keys): on one player's computer the direct choice was made and the chest
    stayed, 24 times in 25, while the same menu opened chests on another computer. One gone before
    we choose is not chosen (someone else's). A chest that used up its tries, or that we couldn't
    talk to, is left alone a moment (Chests.pause); while something is attacking, one we couldn't
    talk to is taken up again right after the fight, TRIES such talks at most before that pause.
    What the game said meanwhile goes to the log when it didn't open."""
    from . import chores           # chores uses the town errands, which use the whole Bot
    since = chores.said_mark(bot)
    c, cid = bot.chests, chest["id"]
    heard = c.said.setdefault(cid, set())

    def there() -> bool:
        return bool(in_sight(bot.snap(), cid))

    while True:
        with _said_once(bot, heard):
            talked = bot.talk(NAME, at=(chest["x"], chest["y"]))
        if not talked:
            if not _gone(bot, chest):
                missed = c.unanswered[cid] = c.unanswered.get(cid, 0) + 1
                # attacked: fight, come back at once - but not for ever, where something is casting
                # at us at every talk
                if missed >= TRIES or not bot.attackers():
                    c.pause(cid, bot.clock.time())
            return False
        keys = c.failed.get(cid, 0) > 0 and bot.p.get("menu_keys_retry", False)
        with _said_once(bot, heard):
            chosen = bot.choose(OPEN, keys=True, still=there) if keys else bot.choose(OPEN, still=there)
        if chosen is not None and _went(bot, cid):
            return True
        if not there():
            return False           # gone, and not by a choice of ours: someone else's
        failed = c.failed[cid] = c.failed.get(cid, 0) + 1
        again = failed < TRIES and _still(bot, cid)
        if chosen is not None:     # (else choose() has said why nothing was chosen)
            if again and bot.p.get("menu_keys_retry", False):
                bot.log(_("chose \"Open the chest\" but the chest is still there - once more with the keys"))
            else:
                bot.log(_("chose \"Open the chest\" but the chest is still there"))
        if not again:
            break
        bot.close_dialogs()        # a menu the game left open would take the walking keys
    if failed >= TRIES:
        c.pause(cid, bot.clock.time())
    said = chores.said_since(bot, since)
    if said:
        bot.log(_("the game said: {lines}", lines=" / ".join(said[-3:])))
    return False


def _went(bot: Bot, cid: int) -> bool:
    """True once the chest has gone from sight, waiting GONE_WAIT at most."""
    end = bot.clock.time() + GONE_WAIT
    while in_sight(bot.snap(), cid):
        if bot.clock.time() >= end:
            return False
        bot.sleep(0.25)
    return True


def _still(bot: Bot, cid: int) -> bool:
    """Whether to try this chest once more now: still in sight, and still the one pick() would go
    for (nothing hitting us, no boss by it, chests still on)."""
    snap = bot.snap()
    chest = pick(bot, snap) if in_sight(snap, cid) else None
    return chest is not None and chest["id"] == cid
