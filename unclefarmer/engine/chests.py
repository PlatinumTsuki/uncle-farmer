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

The game doesn't say who opened a chest, but one we open always gives something (arnebia, items,
some only shards): only a character too high in level for the area gets nothing. So a chest that
leaves sight after we chose "Open the chest" - in the wait, between two tries or a little later, on a
slow game - is ours when the bag gained anything since just before our first choice: counted, with
what it gave. Nothing gained: not ours, someone else's or that level (the maps' monster levels
aren't known, so the two can't be told apart) - said so, and not counted.

A bag that gained nothing settles it, whatever else happened. It can't tell when it couldn't be
read, or when it gained something that may not be the chest's: after a kill, a corpse worked on or
another chest of ours, or JUDGED_FOR after our last choice. Then a chest gone right after our choice
is counted as ours, one found gone as we get back to it is someone else's, and of one that leaves
later nothing is said. A choice not judged within JUDGED_FOR, or before we are on another map, is
forgotten. A kill's drop that came in during the few seconds spent on the chest itself would pass
for its loot: none is expected, as nothing is fought then.

The game's line that a chest was opened names the map, not the chest, and a map can hold two. So it
doesn't write off a chest whose choice is still to be judged: with the chest's place in view, what we
see there says; out of view, it is ours when the bag gained from it, and otherwise nothing is said
and it is still one to go back to. A chest's id is its place in one map's list: nothing held against
it on one map counts on another.

Farming inside a danger zone (engine/zonefarm), a chest is opened there like any other. A reason to
leave the zone comes first: none is started then, and one under way stops, to be tried later
(hazards.errand). A talk cut short that way is no failure of the chest's.

Something hitting us comes first, unless the player asks otherwise (profile chest_under_attack, off):
then a chest next to us (NEAR) is still opened while our HP is at chest_attack_hp or above, with no
boss near it, once per chest - after that the fight comes first. HP that falls under the mark on the
way drops it. Potions and heals go on while the chest's menu is waited for, and under attack it is
asked once.
"""

from __future__ import annotations

import math
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .. import jsonio
from ..i18n import _
from . import bosses, combat, hazards, transactions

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
LOOT_WAIT = 3.0               # seconds the chest's arnebia and items get to reach the bag
JUDGED_FOR = PAUSE            # seconds after our last choice the bag still says whose the chest was
NEAR = 4.0                    # tiles and steps: a chest this close may be opened while we are attacked
NEAR_BOSS = 40                # under attack, with boss_distance off: a boss this near still keeps us off

WENT = "went"                 # how a chest was found gone: right after our choice,
TAKEN = "taken"               # as we got to it or talked to it,
LATER = "later"               # or seen to leave some time after we left it,
HEARD = "heard"               # or a line says one was opened here while ours is out of view


@dataclass
class Choice:
    """Our "Open the chest" on a chest not settled yet."""
    before: dict[str, int] | None     # the bag just before the first one (None: it couldn't be read)
    fed: tuple[int, int, int]         # what else had filled it by then (_fed)
    mid: Any                          # the map
    at: float = 0.0                   # when we chose last
    gone: bool = False                # seen to leave: judged at the next look (_to_judge)
    heard: bool = False               # one of its map announced as opened: this one, maybe


class Chests:
    """What the bot knows about the chests it has met during a run."""

    def __init__(self) -> None:
        self.opened = 0
        self.gave_nothing = 0                # chests gone after our choice that put nothing in the bag
        self.skip: dict[int, float] = {}     # chest id -> left alone until (clock time)
        self.failed: dict[int, int] = {}     # chest id -> choices that left it there, since its last pause
        self.unanswered: dict[int, int] = {}  # chest id -> talks that failed with it there, since its last pause
        self.said: dict[int, set[str]] = {}  # chest id -> why it didn't open, as said aloud already
        self.chose: dict[int, Choice] = {}   # chest id -> our choice on it, until it is judged
        self.seen: dict[int, tuple[Any, float, float, float]] = {}   # chest id -> (map, x, y, when)
        self.empty: dict[int, float] = {}    # chest id -> since when its place is seen without it
        self.ours_at: dict[Any, float] = {}  # map -> our last choice on a chest of it that went after one
        self.dared: set[int] = set()         # chest ids tried while we were attacked (once each)

    def note(self, snap: dict[str, Any], now: float) -> None:
        """Every look at the game (snap): the chests in sight, kept with where and when. A chest
        that came into sight in the middle of a fight and went out of it before the fight ended
        was forgotten: live, one went unopened for three minutes that way. One whose place is now
        close by and empty is gone (someone opened it): no walking all the way back for it."""
        where: dict[str, Any] = snap.get("map") or {}
        mid = where.get("id")
        for e in snap.get("entities", ()):
            if is_chest(e) and mid != 0:      # 0: a map change under way, no map to keep it for
                self._note_one(e, mid, now)
        self._drop_gone(snap, mid, now)

    def _note_one(self, e: dict[str, Any], mid: Any, now: float) -> None:
        """A chest in sight. Under the id of one of another map it is another chest."""
        cid: int = e["id"]
        if cid in self.seen and self.seen[cid][0] != mid:
            self._drop(cid)
        self.seen[cid] = (mid, e["x"], e["y"], now)
        choice = self.chose.get(cid)
        if choice is not None and choice.mid != mid:
            del self.chose[cid]               # another map's: forgotten, as _to_judge does
        elif choice is not None:              # in sight: it hasn't left, whatever was announced
            choice.gone = choice.heard = False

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
                self._left(k)

    def remembered(self, mid: Any, now: float, sight: set[int]) -> list[dict[str, Any]]:
        """Chests seen on this map within REMEMBER seconds that are out of sight now, as entities
        to walk back to."""
        for k in [k for k, v in self.seen.items() if now - v[3] > REMEMBER]:
            self._drop(k)
        return [{"id": k, "kind": "monster", "name": NAME, "x": x, "y": y, "remembered": True}
                for k, (m, x, y, _t) in self.seen.items() if m == mid and k not in sight]

    def forget(self, mid: Any = None, cid: int | None = None) -> None:
        """A chest opened, by us (cid) or, as the game announces, by someone on a map (mid): no
        going back for it. That line doesn't say which chest, so one whose choice is still to be
        judged is kept, for what we see of it or the bag to say (_to_judge)."""
        if cid is not None:
            self._drop(cid)
            return
        for k in [k for k, v in self.seen.items() if v[0] == mid]:
            if k in self.chose:
                self.chose[k].heard = True
            else:
                self._drop(k)

    def ours_since(self, mid: Any, when: float) -> bool:
        """Whether we chose, at `when` or later, on a chest of this map that then went: the one
        announced at `when` may be that one, opened before its line was read (chesthunt.py)."""
        return self.ours_at.get(mid, -math.inf) >= when

    def place_in_view(self, cid: int, snap: dict[str, Any]) -> bool:
        """Whether this chest's place is close enough to see whether it is there (SPOT_SEEN)."""
        me: dict[str, Any] | None = snap.get("self")
        if not me or cid not in self.seen:
            return False
        _mid, x, y, _when = self.seen[cid]
        return math.hypot(x - me["x"], y - me["y"]) <= SPOT_SEEN

    @property
    def gone_after_choice(self) -> int:
        """Chests judged gone after our choice on them: those counted and those that gave nothing
        (the chest hunt takes neither for one the others opened)."""
        return self.opened + self.gave_nothing

    def undecided(self, mid: Any, now: float) -> bool:
        """Whether a choice of ours on a chest of this map is still to be judged."""
        return any(c.mid == mid and now - c.at <= JUDGED_FOR for c in self.chose.values())

    def pause(self, cid: int, now: float) -> None:
        """Leave a chest that wouldn't open alone for PAUSE seconds; it is tried afresh after."""
        self.skip[cid] = now + PAUSE
        self.failed.pop(cid, None)
        self.unanswered.pop(cid, None)

    def _left(self, cid: int) -> None:
        """A chest seen to leave: a choice of ours on it is still to be judged."""
        if cid in self.chose:
            self.chose[cid].gone = True
        self._drop(cid)

    def _drop(self, cid: int) -> None:
        """A chest gone, or not seen for long: nothing of it is kept (the game may use its id for
        another one). Our choice on it stays until it is judged or too old (_to_judge)."""
        self.seen.pop(cid, None)
        self.empty.pop(cid, None)
        self.skip.pop(cid, None)
        self.failed.pop(cid, None)
        self.unanswered.pop(cid, None)
        self.said.pop(cid, None)
        self.dared.discard(cid)


def is_chest(e: dict[str, Any]) -> bool:
    return (e.get("kind") == "monster" and (e.get("name") or "").strip().lower() == NAME.lower()
            and e.get("hp", 0) > 0)


def _map_of(snap: dict[str, Any]) -> Any:
    where: dict[str, Any] = snap.get("map") or {}
    return where.get("id")


def in_sight(snap: dict[str, Any], cid: int | None = None) -> list[dict[str, Any]]:
    """The chests in this look; cid: only that one."""
    return [e for e in snap.get("entities", ()) if is_chest(e) and (cid is None or e["id"] == cid)]


def stops_walk(bot: Bot, snap: dict[str, Any]) -> bool:
    """A patrol walk ends here: a chest has come into view and we would go and open it, or one we
    chose on has left and is to be judged while the bag can still tell."""
    return _to_judge(bot, snap) is not None or bool(in_sight(snap)) and pick(bot, snap) is not None


def dares(bot: Bot, snap: dict[str, Any]) -> bool:
    """Whether a chest next to us may be opened while something hits us (profile
    chest_under_attack): our HP is at chest_attack_hp or above."""
    if not bot.p.get("chest_under_attack", False):
        return False
    return combat.hp_pct(snap.get("self") or {}) >= bot.p.get("chest_attack_hp", 70)


def pick(bot: Bot, snap: dict[str, Any]) -> dict[str, Any] | None:
    """The chest to open now: the nearest one in sight we can walk to, no boss near it and not
    left alone. None when there is none, when something is hitting us (that fight first, unless
    dares and the chest is next to us, once), or when a danger zone we farm must be left first."""
    found = in_sight(snap)
    known: Chests | None = getattr(bot, "chests", None)
    if (not found and not (known and known.seen)) or not bot.p.get("open_chests", True) or bot.in_instance:
        return None
    now = bot.clock.time()
    where: dict[str, Any] = snap.get("map") or {}
    found += bot.chests.remembered(where.get("id"), now, {e["id"] for e in found})
    if not found:
        return None
    attacked = bool(bot.attackers())
    if attacked and not dares(bot, snap) or hazards.leave_due(bot):
        return None
    keep = bot.p.get("boss_distance", 40) or (NEAR_BOSS if attacked else 0)
    boss_list = bosses.in_sight(snap) if keep else []
    mine = bosses.player_no_go(bot)          # a chest in a no-go circle the player drew stays there
    best: tuple[float, dict[str, Any]] | None = None
    for e in found:
        if bot.chests.skip.get(e["id"], 0) > now or (boss_list and bosses.too_close(e, boss_list, keep)):
            continue
        if mine and not bosses.clear_of((e["x"], e["y"]), mine):
            continue
        if attacked and (e.get("remembered") or e["id"] in bot.chests.dared):
            continue
        most = NEAR if attacked else REMEMBERED_STEPS if e.get("remembered") else MOST_STEPS
        steps = bot.walk_dist(snap, e, most)
        if steps != math.inf and (best is None or steps < best[0]):
            best = (steps, e)
    return best[1] if best else None


def _too_hurt(bot: Bot, cid: int) -> bool:
    """Under attack with the box ticked: note our one try on this chest, and True once our HP has
    fallen under the mark. Never with the box unticked, as before."""
    if not bot.p.get("chest_under_attack", False) or not bot.attackers():
        return False
    bot.chests.dared.add(cid)
    return not dares(bot, bot.snap())


def open_nearby(bot: Bot, snap: dict[str, Any]) -> bool:
    """Open the chest pick() finds. True when it went for one (opened or not), or judged one left
    earlier: the farm loop looks again before anything else."""
    left = _to_judge(bot, snap)
    if left is not None:
        _settle(bot, left, LATER if bot.chests.chose[left].gone else HEARD)
        return True
    chest = pick(bot, snap)
    if chest is None:
        return False
    with hazards.errand(bot):     # (inside a zone: a reason to leave it stops the chest)
        _go_for(bot, snap, chest)
    return True


def _go_for(bot: Bot, snap: dict[str, Any], chest: dict[str, Any]) -> None:
    """open_nearby's walk, opening and words for the chest picked."""
    me = snap["self"]
    n = int(round(math.hypot(chest["x"] - me["x"], chest["y"] - me["y"])))
    if bot.p.get("chest_under_attack", False) and bot.attackers():
        bot.log(_("attacked, but a chest is right here: opening it first"))
    elif chest.get("remembered"):
        bot.log(_("going back to the chest seen {n} steps away: going to open it", n=n))
    else:
        bot.log(_("a chest in sight, {n} steps away: going to open it", n=n))
    if chest.get("remembered") and _gone_on_the_way(bot, chest):
        _settle(bot, chest["id"], TAKEN)
        return
    if hazards.errand_over(bot):
        return                    # the walk out comes first; the chest is tried later
    try:
        with bot.timed("approach"):
            opened = _open(bot, chest, _map_of(snap))
    finally:
        bot.close_dialogs()
        bot.set_modes()           # talk() left the target key on NPCs
        bot.modes_done = True
    if opened:
        _settle(bot, chest["id"], WENT)
    elif hazards.errand_over(bot):
        return                    # stopped to walk out: neither left alone nor taken for gone
    elif _gone(bot, chest):
        _settle(bot, chest["id"], TAKEN)


def _fed(bot: Bot) -> tuple[int, int, int]:
    """What else puts things in the bag, counted: our kills, the corpses harvested, the chests."""
    return (getattr(bot, "kills", 0), getattr(bot, "harvests", 0), bot.chests.opened)


def _can_tell(bot: Bot, choice: Choice) -> bool:
    """Whether what the bag gained since our choice can only be the chest's (no look at the game
    here: one can end the run, and our chest must be counted first)."""
    return bot.clock.time() - choice.at <= JUDGED_FOR and choice.fed == _fed(bot)


def _to_judge(bot: Bot, snap: dict[str, Any]) -> int | None:
    """A chest we chose on and left, seen to leave since (Chests.note), or out of view when a line
    says one was opened (Chests.forget): to be judged now, before anything else fills the bag - not
    in the middle of an attack. A choice grown too old to be judged, or made on another map, is
    forgotten."""
    c: Chests | None = getattr(bot, "chests", None)
    if not c or not c.chose:
        return None
    now = bot.clock.time()
    for cid, choice in list(c.chose.items()):
        if now - choice.at > JUDGED_FOR or choice.mid != _map_of(snap):
            del c.chose[cid]
        elif (choice.gone or choice.heard and not c.place_in_view(cid, snap)) \
                and not in_sight(snap, cid) and not bot.attackers():
            return cid
    return None


def _settle(bot: Bot, cid: int, found: str) -> None:
    """A chest has left sight (found: WENT, TAKEN or LATER), or may have (HEARD): ours when the bag
    gained something since our choice on it, not ours when it gained nothing - but the line HEARD
    may be of another chest, so then only a gain settles it. When the bag can't tell (we never
    chose, or the cases the module's text lists), one that WENT is counted, one TAKEN is someone
    else's and nothing is said of one LATER."""
    c = bot.chests
    choice = c.chose.get(cid)
    got: list[tuple[str, int]] | None = None
    if choice is not None:
        sure = _can_tell(bot, choice)      # asked first: reading the bag takes a while
        got = _gained(bot, choice.before)  # [] is certain, whatever else went on
        if got and not sure:
            got = None                     # something else may have put that there
        if found == HEARD and not got:
            choice.heard = False           # asked once for that line; the chest is kept
            return
        c.chose.pop(cid, None)
        if got is not None or found == WENT:       # counted, or gone with nothing for us
            c.ours_at[choice.mid] = max(choice.at, c.ours_at.get(choice.mid, choice.at))
    c.forget(cid=cid)
    if got or (got is None and found == WENT):
        c.opened += 1
        if bot.tally is not None:
            bot.tally.note_chest()
        bot.log(_("opened a chest ({n} this run)", n=c.opened), speak=True)
        if got:
            bot.log(_("the chest gave: {loot}", loot=", ".join("+{:,} {}".format(d, n) for n, d in got)))
    elif got is not None:
        c.gave_nothing += 1
        bot.log(_("the chest gave nothing: someone else opened it, or your level is too high for this area"),
                speak=True)
    elif found == TAKEN:
        bot.log(_("the chest is gone: someone else opened it"))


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


@contextmanager
def _tended(bot: Bot, cid: int) -> Generator[None]:
    """With chest_under_attack ticked, what talk() does while it waits for this chest's menu
    (talk_tend)."""
    if bot.p.get("chest_under_attack", False):
        bot.talk_tend = lambda: _tend(bot, cid)
    try:
        yield
    finally:
        bot.talk_tend = None


def _tend(bot: Bot, cid: int) -> bool:
    """Something hitting us by a chest: potions and heals go on, and False once our HP has fallen
    under the mark (_too_hurt)."""
    _look_after_if_hit(bot)
    return not _too_hurt(bot, cid)


def _look_after_if_hit(bot: Bot) -> None:
    """Potions and heals while a chest keeps us standing under attack (profile chest_under_attack)."""
    if bot.p.get("chest_under_attack", False) and bot.attackers():
        bot.look_after()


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


def _rows(bot: Bot) -> list[dict[str, Any]] | None:
    """Everything the bag holds: the rows of its items, and one for each piece of equipment, which
    the game lists apart (worn ones too: putting one on is no change). None when the game answered
    either with an error."""
    rows = bot.bag_rows()
    if getattr(bot, "bag_unread", False):
        return None
    pieces = bot.a.json("mem equipment")
    if not jsonio.is_array(pieces):
        return None
    return rows + [{"name": p.get("name"), "count": 1} for p in pieces]


def _bag(bot: Bot) -> dict[str, int] | None:
    """What the bag holds before a chest is opened, by name (None when it can't be read: the bag
    can't tell then)."""
    try:
        rows = _rows(bot)
    except Exception:          # a reading that fails must never stop the opening
        return None
    return None if rows is None else transactions.counts_of(rows)


def _gained(bot: Bot, before: dict[str, int] | None) -> list[tuple[str, int]] | None:
    """What reached the bag since `before`, arnebia first: the game puts it there at once, the
    arnebia a moment later (as a sale's), and LOOT_WAIT is given for each. [] when nothing did,
    None when the bag can't be read. Logged, to measure what a chest is worth against the time a
    hunt costs."""
    if before is None:
        return None
    try:
        deal = transactions.InventoryTransaction(before)
        end = bot.clock.time() + LOOT_WAIT
        while True:
            rows = _rows(bot)          # None: an error reply, which is not an empty bag
            if rows is not None:
                after = transactions.counts_of(rows)
                if any(n > before.get(name, 0) for name, n in after.items()):
                    break
            if bot.clock.time() >= end:
                return None if rows is None else []
            bot.sleep(transactions.SETTLE_POLL)
        names = transactions.spellings_of(rows)      # as the game spells them, from the first reading
        after = {**after, **deal.paid(bot, after, LOOT_WAIT)}       # (which reads the items alone)
        names.update(transactions.spellings_of(bot.bag_rows()))     # a later reading may know more
    except Exception:
        return None
    got = [(names.get(n) or n, after[n] - before.get(n, 0)) for n in after if after[n] > before.get(n, 0)]
    got.sort(key=lambda g: (g[0].lower() != transactions.ARNEBIA, g[0].lower()))
    return got


def _open(bot: Bot, chest: dict[str, Any], mid: Any) -> bool:
    """Walk up to it, Enter, "Open the chest"; True once it has gone from sight after our choice.
    The bag as it was before the first choice made here is kept with it (Chests.chose).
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

    first: Choice | None = None
    while True:
        if _too_hurt(bot, cid):
            return False                   # the fight first
        with _said_once(bot, heard), _tended(bot, cid):
            talked = bot.talk(NAME, at=(chest["x"], chest["y"]))
        if not talked:
            if hazards.errand_over(bot) or _too_hurt(bot, cid):
                return False           # cut short (a zone to leave, our HP): no failure of the chest's
            if not _gone(bot, chest):
                missed = c.unanswered[cid] = c.unanswered.get(cid, 0) + 1
                # attacked: fight, come back at once - but not for ever, where something is casting
                # at us at every talk
                if missed >= TRIES or not bot.attackers():
                    c.pause(cid, bot.clock.time())
            return False
        if _too_hurt(bot, cid):            # the menu is up: nothing chosen, closed by the caller
            return False
        keys = c.failed.get(cid, 0) > 0 and bot.p.get("menu_keys_retry", False)
        choice = first or Choice(_bag(bot), _fed(bot), mid)
        with _said_once(bot, heard):
            chosen = bot.choose(OPEN, keys=True, still=there) if keys else bot.choose(OPEN, still=there)
        if chosen is not None:
            first = c.chose[cid] = choice
            choice.at, choice.gone = bot.clock.time(), False
            if _went(bot, cid):
                return True
        if not there():
            return False           # gone, and not by a choice of ours: someone else's
        failed = c.failed[cid] = c.failed.get(cid, 0) + 1
        again = failed < TRIES and _still(bot, cid)
        if chosen is not None:     # (else choose() has said why nothing was chosen)
            _say_still_there(bot, again)
        if not again:
            break
        bot.close_dialogs()        # a menu the game left open would take the walking keys
    if failed >= TRIES:
        c.pause(cid, bot.clock.time())
    _log_said(bot, chores.said_since(bot, since))
    return False


def _log_said(bot: Bot, said: list[str]) -> None:
    """What the game said while a chest didn't open, into the log."""
    if said:
        bot.log(_("the game said: {lines}", lines=" / ".join(said[-3:])))


def _say_still_there(bot: Bot, again: bool) -> None:
    """The log line for a chest still there after "Open the chest"."""
    if again and bot.p.get("menu_keys_retry", False):
        bot.log(_("chose \"Open the chest\" but the chest is still there - once more with the keys"))
    else:
        bot.log(_("chose \"Open the chest\" but the chest is still there"))


def _went(bot: Bot, cid: int) -> bool:
    """True once the chest has gone from sight, waiting GONE_WAIT at most."""
    end = bot.clock.time() + GONE_WAIT
    while in_sight(bot.snap(), cid):
        if bot.clock.time() >= end:
            return False
        _look_after_if_hit(bot)       # (chosen: nothing to give up, but potions and heals go on)
        bot.sleep(0.25)
    return True


def _still(bot: Bot, cid: int) -> bool:
    """Whether to try this chest once more now: still in sight, and still the one pick() would go
    for (nothing hitting us, no boss by it, chests still on)."""
    snap = bot.snap()
    chest = pick(bot, snap) if in_sight(snap, cid) else None
    return chest is not None and chest["id"] == cid
