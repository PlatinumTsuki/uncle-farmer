"""Keeping the gear repaired, with the repair toolboxes the player carries.

What the game says, all from its own data:
  - Every hit wears the gear down. When an item is low, the combat packet (IN op=41) carries
    "uid,0" after the skill name ("about to break"); when it breaks, "uid,1", and the client marks
    that item's equipped field negative (game.N.I -> game.i.e(uid, -1)). A broken item gives
    nothing, so the character gets weaker and weaker. Agent v18 reports the warnings (`wear`);
    with an older agent only the broken mark in `mem equipment` is seen.
  - Toolboxes (item texts): "Can repair all the currently outfitted equipment" - Small Toolbox
    up to level 60, Large Toolbox up to level 80, Alloy Toolbox any level. Used, the game asks
    "Do you want to repair all the equipment that is already equipped?" -> Confirm. Pliers mend one
    item at a time, so they are never used: one toolbox mends everything.
  - A city blacksmith repairs one piece at a time (engine/smith.py), where no toolbox can.

So at the first warning the bot repairs everything with the cheapest toolbox that covers the
damaged pieces. A toolbox's limit is the pieces' level, not the character's, and each piece's level is
in its details (the G key, agent `gearinfo`), asked once per piece: a toolbox that reaches none of the
damaged pieces is not used, and what one leaves above its limit goes to the blacksmith. Where a
level can't be read, the character's level stands for it, as it did for every piece. The Alloy Toolbox
covers every level: Small and Large stop at levels 60 and 80.
Three things kept it unused: a character whose level wasn't known yet (no sheet read, no level in
the scan) took every toolbox as fitting, so the cheapest went first and the Alloy Toolbox never
came; a toolbox the game turned down ("too high to be repaired") was given up for ten minutes and
then the same one tried again, never the next, stronger one; and the check after a repair only
looked for broken items, so a Small or Large Toolbox that left high-level gear worn counted as a
full repair. Now the level is read before choosing (the sheet, between fights), an unknown level
takes the strongest toolbox first, and a toolbox that can't do it (turned down, a level limit
under the character's level, gear still broken) hands over to the next, stronger one at once. Only a warning that comes during this run counts: the agent keeps each item's
newest warning for as long as the game is open, so a run's first `wear 0` also hands back warnings
an earlier run already repaired. Every tool is a run of its own (Sell shards, Update shard prices,
Clean the bag now), and each took last night's "about to break" for a new one and spent a toolbox on
gear that was fine. Gear that really broke before the run is still repaired: the game marks it
broken in `mem equipment`, which is read at the run's first gear check and every BROKEN_EVERY. One on
a hotkey (1 .. =) is pressed at once for a broken piece, in a fight too; for a piece only about to
break it waits for the end of the fight, FIGHT_WAIT at most. One that is only in the bag is used the
moment the fight is over (the bag cursor needs its own keys). A player who'd rather not can turn it
off (profile repair_with "off").

A piece that warns again within AGAIN_WITHIN of its repair, AGAIN_TIMES repairs in a row, is set
aside: no toolbox is spent on it (said aloud), the blacksmith takes it where the settings send there,
and it counts as any other again once he has repaired it, once it breaks or is taken off, or after it
has stayed quiet through AGAIN_WITHIN of fighting (the time spent in fights, not the time gone by).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from collections.abc import Sequence
from dataclasses import dataclass
import re

from .. import jsonio
from ..clock import clock_for
from ..errors import carry_on
from ..i18n import _
from . import hazards, smith

if TYPE_CHECKING:
    from .bot import Bot, Stopped

# (name, highest equipment level it repairs, None: every level), cheapest first - the item texts:
# "...not higher than level 60", "...level 80 and below", "Can repair all the currently outfitted equipment"
TOOLBOXES: tuple[tuple[str, int | None], ...] = (("Small Toolbox", 60), ("Large Toolbox", 80), ("Alloy Toolbox", None))
# The question has two forms: "...already equipped?Restrict repairable equipment level: 80" (Small,
# Large) and the same without the limit (the language packs list both) - both start like this.
ASK = r"repair all the equipment"
LEVEL_LIMIT = re.compile(r"Restrict repairable equipment level:\s*(\d+)", re.I)
# a piece's own level in its details ("...; available for elf ; level 70; weight 105; ..."), not its
# "enhance Level 0"
PIECE_LEVEL = re.compile(r";\s*level\s+(\d+)\s*(?:;|$)", re.I)
DETAILS_AGENT = 79        # the agent that asks for a piece's details (`gearinfo`)
NONE_TO_DO = r"No repairable equipment"
TOO_HIGH = r"too high to be repaired"
AFTER_REPAIR = 120.0      # no second repair this soon after one, unless something broke
LATE_WARNING = 10.0       # an "about to break" this soon after a repair was sent before it landed
CHECK_EVERY = 2.0         # seconds between looks at the wear warnings
BROKEN_EVERY = 30.0       # seconds between looks for broken items when nothing warned
RECOUNT = 10.0            # seconds between counts of the toolboxes after a request that may have worked
QUESTION_GRACE = 30.0    # retain ownership of a late answer without blocking combat
FIGHT_WAIT = 30.0        # a toolbox on a key waits this long for a fight's end while nothing is broken
AGAIN_WITHIN = smith.WEAK_AGAIN   # warned again this soon after its repair: the repair didn't keep
AGAIN_TIMES = 3                   # ... this many repairs in a row: no more toolbox spent on that piece


@dataclass(frozen=True)
class _PendingToolbox:
    name: str
    key: str | None
    count: int
    until: float


class Gear:
    """What the bot knows about its gear's wear during a run."""

    def __init__(self) -> None:
        self.wear_seen = 0          # agent clock (ms) of the newest wear warning read
        self.started_at = 0.0       # clock_for(bot).time() of the run's first gear check: warnings
                                    # from before it belong to an earlier run (or the player's play)
        self.older = 0              # how many of those were left out
        self.warned: dict[int, str] = {}     # uid -> "low" or "broken", since the last repair
        self.repaired_at = 0.0      # clock_for(bot).time() of the last repair
        self.failed_at = 0.0        # last repair that didn't work, so it isn't retried every loop
        self.checked_at = 0.0
        self.broken_checked_at = 0.0
        self.said_no_tool = False
        self.said_old_agent = False
        self.said_wait = False
        self.fight_wait_since = 0.0   # a toolbox on a key has waited for the fight's end since then
        self.stuck = False          # something is broken and no toolbox can mend it (the stop waits for the
                                    # fight to end, or for the next look)
        self.pending: _PendingToolbox | None = None
        self.tried: tuple[str, int, int] | None = None   # (toolbox, how many of it, and of all
                                                     # toolboxes, we had) of a request that didn't
                                                     # end in a confirmed repair
        self.tried_checked_at = 0.0
        # the blacksmith (engine/smith.py)
        self.smith_wanted = False   # no toolbox can: to the blacksmith at the next safe moment
        self.smith_given_up: dict[int, str] = {}   # uid -> the state ("low", "broken") he didn't mend it in
        self.smith_failed_at = 0.0
        self.smith_misses = 0       # trips that failed for a passing reason
        self.smith_had = 0          # toolboxes we had when he was asked for: more means one came
        self.smith_stuck = False    # the stop that is due: he couldn't mend a broken piece either
        self.said_smith = False
        self.broken_seen: set[int] = set()         # the pieces broken at the last look
        self.weak_mended: set[int] = set()         # mended with a toolbox under the character's level
        self.weak_until = 0.0       # ... one of them warning again before this wasn't mended
        self.unmended: set[int] = set()            # those: held back from toolboxes, for the blacksmith
        self.no_end_trip = False    # the run's end makes no trip to him: the gear stop, a player's call
        self.box_failed: set[int] = set()          # broken pieces a toolbox couldn't mend
        self.mended_at: dict[int, float] = {}      # uid -> when a repair last mended what it warned of
        self.again: dict[int, int] = {}            # uid -> repairs in a row it warned again soon after
        self.set_aside: dict[int, float] = {}      # uid -> seconds fought when it last warned: no toolbox
        self.spent = 0              # Arnebia spent at blacksmiths
        self.levels: dict[int, int] = {}           # uid -> the piece's level (0: the game didn't say)


def owns_question(bot: Bot, dialog: dict[str, Any]) -> bool:
    """A late answer to our toolbox request must not be dismissed as a stray popup."""
    g: Gear | None = getattr(bot, "gear", None)
    if g is None or g.pending is None:
        return False
    if clock_for(bot).time() >= g.pending.until:
        g.pending = None
        return False
    top: dict[str, Any] = dialog.get("top") or {}
    rows: list[list[dict[str, Any] | None]] = top.get("rows", [])
    texts = [t for row in rows for e in row if e for t in bot.entry_texts(e)]
    return any(re.search(ASK + "|" + NONE_TO_DO + "|" + TOO_HIGH, t, re.I) for t in texts)


def equipment(bot: Bot) -> list[dict[str, Any]]:
    rows = bot.a.json("mem equipment")
    return rows if jsonio.is_array(rows) else []


def broken(bot: Bot) -> list[str]:
    """Names of the equipped items the game marked broken."""
    return [r.get("name") or "?" for r in equipment(bot) if (r.get("equipped") or 0) < 0]


def read_wear(bot: Bot, g: Gear) -> bool:
    """Fold the agent's new wear warnings into g.warned. False on an agent without `wear`."""
    r = bot.a.json("wear %d" % g.wear_seen)
    if not jsonio.is_object(r) or "wear" not in r:
        return False
    mine: dict[object, object] | None = None      # uid -> name of what we wear
    warnings: list[dict[str, Any]] = r["wear"]
    for w in warnings:
        g.wear_seen = max(g.wear_seen, w["t"])
        if mine is None:
            mine = {row.get("uid"): row.get("name") for row in equipment(bot)}
        if w["uid"] not in mine:
            continue              # not one of our items
        if w["t"] / 1000.0 < g.started_at:
            g.older += 1          # from before this run: repaired then, or out of date (see the notes)
            continue
        if not w["broken"] and w["t"] / 1000.0 < g.repaired_at + LATE_WARNING:
            # Already on its way when the toolbox mended everything (live: one came 2 s after a
            # repair). Kept, it only waited out AFTER_REPAIR and then spent a second toolbox.
            continue
        state = "broken" if w["broken"] else "low"
        first = w["uid"] not in g.warned        # the first warning of this piece since its repair
        if g.warned.get(w["uid"]) != state:
            g.warned[w["uid"]] = state
            bot.log(_("{item} is about to break", item=mine[w["uid"]]) if state == "low"
                    else _("{item} is broken", item=mine[w["uid"]]), speak=state == "broken")
        if state == "broken":
            _forget_again(g, w["uid"])          # a broken piece is repaired like any other
        elif first:
            _count_again(bot, g, w["uid"], mine[w["uid"]], w["t"] / 1000.0)
        if w["uid"] in g.set_aside:
            g.set_aside[w["uid"]] = _fought(bot)
    return True


def _fought(bot: Bot) -> float:
    """Seconds this run has spent fighting: the fights that are over, and the one under way."""
    done = float(getattr(bot, "fought_seconds", 0.0))
    began = float(getattr(bot, "fight_began", 0.0))
    return done + (clock_for(bot).time() - began if bot.in_fight and began else 0.0)


def _count_again(bot: Bot, g: Gear, uid: int, item: object, at: float) -> None:
    """A new warning that a piece is about to break. The first one since a repair of that piece is one
    more in a row when it came soon after it, else the count starts over; with no repair since the
    last one counted, nothing changes. At AGAIN_TIMES no more toolbox is spent on it (said aloud),
    and it goes to the blacksmith where the settings send there."""
    mended = g.mended_at.pop(uid, None)        # (each repair is judged once)
    if mended is not None:
        g.again[uid] = g.again.get(uid, 0) + 1 if at - mended < AGAIN_WITHIN else 0
    if g.again.get(uid, 0) < AGAIN_TIMES or uid in g.set_aside:
        return
    g.set_aside[uid] = _fought(bot)
    bot.log(_("{item} is about to break again soon after {n} repairs in a row: no more toolboxes for it, "
              "it goes to the blacksmith", item=item, n=AGAIN_TIMES) if smith.usable(bot) else
            _("{item} is about to break again soon after {n} repairs in a row: no more toolboxes for it",
              item=item, n=AGAIN_TIMES), speak=True)


def _forget_again(g: Gear, uid: int) -> None:
    """This piece is repaired by toolbox again, and its warnings are counted from the start."""
    g.set_aside.pop(uid, None)
    g.again.pop(uid, None)
    g.mended_at.pop(uid, None)


def _take_back(bot: Bot, g: Gear) -> None:
    """A piece set aside is a piece like any other again once it is broken, no longer worn, or really
    repaired: quiet through AGAIN_WITHIN of our fighting (one that still needs it warns within a few
    hits). The blacksmith's repair forgets it too (smith.py)."""
    if not g.set_aside:
        return
    rows = equipment(bot)
    if not rows:
        return                          # unreadable: nothing changes
    worn: dict[object, int] = {r.get("uid"): r.get("equipped") or 0 for r in rows}
    fought = _fought(bot)
    for uid, heard in list(g.set_aside.items()):
        state = worn.get(uid, 0)
        if state > 0 and fought - heard < AGAIN_WITHIN:
            continue
        _forget_again(g, uid)
        if state >= 0:
            g.warned.pop(uid, None)     # an old warning: repaired since, or not worn


def _only_set_aside(bot: Bot, g: Gear) -> bool:
    """Are the only warnings those of pieces set aside? No toolbox is spent on them: the blacksmith
    is asked for, where the settings send there."""
    if not g.warned or not g.warned.keys() <= g.set_aside.keys():
        return False
    smith.ask(bot, say=False)           # (what was said when it was set aside says it)
    return True


def level(bot: Bot) -> int:
    """The character's level: the last character sheet, else the scan."""
    me: dict[str, Any] = bot.last_me or {}
    sheet: dict[str, Any] = me.get("sheet") or {}
    lv: int = sheet.get("level") or 0
    if lv <= 0:
        scan: dict[str, Any] = bot.p.get("scan") or {}
        lv = scan.get("level") or 0
    return lv


def covers(top: int | None, lv: int) -> bool:
    """Does a toolbox that repairs up to level `top` (None: any level) mend gear of level lv? An
    unknown level (0) is covered only by the toolbox without a limit."""
    return top is None or 0 < lv <= top


def limit_of(name: str) -> int | None:
    """The highest level a toolbox of that name repairs (None: any level, and for an unknown name)."""
    return next((top for n, top in TOOLBOXES if n.lower() == name.strip().lower()), None)


def piece_level(bot: Bot, uid: int, name: str) -> int:
    """The level of a piece we wear, from the details the game says for it, asked once per piece and
    run. 0 when it isn't known: an older agent, or no details in time."""
    g = bot.gear
    if uid in g.levels:
        return g.levels[uid]
    if not name or int(getattr(bot, "agent_version", 0) or 0) < DETAILS_AGENT:
        return 0
    from . import medals           # (medals imports the Bot, which imports this)
    found = PIECE_LEVEL.search(medals.details(bot, uid, name, having="durability") or "")
    g.levels[uid] = int(found.group(1)) if found else 0
    return g.levels[uid]


def damaged_levels(bot: Bot, ask: bool = True) -> dict[int, int]:
    """{uid: level} of the pieces we wear that are warned of or broken; 0: that one's level isn't
    known. ask False: only what was read before (a menu or a question of ours is open)."""
    g = bot.gear
    out: dict[int, int] = {}
    for r in equipment(bot):
        uid, worn = r.get("uid"), r.get("equipped")
        if uid is not None and ((worn or 0) < 0 or (uid in g.warned and uid not in g.set_aside and worn != 0)):
            out[uid] = piece_level(bot, uid, str(r.get("name") or "")) if ask else g.levels.get(uid, 0)
    return out


def known_levels(levels: dict[int, int]) -> list[int]:
    """The damaged pieces' levels, lowest first; [] unless every one of them is known."""
    return sorted(levels.values()) if levels and all(levels.values()) else []


def toolboxes(bot: Bot, need: Sequence[int] = ()) -> list[tuple[str, str | None, int]]:
    """The toolboxes we have, best choice first: [(name, hotkey or None, count)]. need: the damaged
    pieces' levels, lowest first; a toolbox that reaches none of them is left out. Those that cover the
    highest (the character's level when need is empty) come first, cheapest first, on a hotkey or only
    in the bag: a dearer one on a key (put there by the character's level) is not used for it. One that
    doesn't cover it is a last resort (the game still mends what it can), the strongest of those first.
    With the level unknown only the Alloy Toolbox surely covers it, so it comes first and the others
    follow, strongest first."""
    have: dict[str, tuple[str, int]] = {}
    for r in bot.bag_rows():
        n = (r.get("name") or "").strip()
        if n and r.get("count"):
            have[n.lower()] = (n, have.get(n.lower(), (n, 0))[1] + int(r["count"]))
    lv = need[-1] if need else level(bot)
    out: list[tuple[bool, str, str | None, int]] = []
    for name, top in TOOLBOXES:
        if name.lower() in have:
            if need and top is not None and top < need[0]:
                continue
            n, count = have[name.lower()]
            out.append((covers(top, lv), n, bot.hotkey_of(n), count))
    fits = [x for x in out if x[0]]
    rest = [x for x in out if not x[0]][::-1]          # the strongest of the others first
    return [(n, key, count) for _f, n, key, count in fits + rest]


def learn_level(bot: Bot) -> int:
    """The character's level, reading the character sheet first when it isn't known yet (never in
    a fight: the sheet's keys would browse its window there). 0 when it still isn't known."""
    lv = level(bot)
    if lv <= 0 and not bot.in_fight:
        refresh = getattr(bot, "refresh_sheet", None)
        if refresh is not None:
            try:
                refresh(force=True)
            except Exception as e:           # a failed reading only leaves the level unknown
                carry_on(e, "reading the level for a repair")
            lv = level(bot)
    return lv


def check(bot: Bot) -> bool:
    """Repair at the game's first warning (or when something broke). Called from look_after, so
    walking, travelling and fighting all get it. True when a repair was made. A broken item with
    nothing to repair it ends the run safely, if the profile says so (stop_when_gear_broken):
    broken gear makes every fight harder until the character dies."""
    p = bot.p
    if hazards.leaving(bot):     # out of a danger zone first: nothing is mended or stopped on the way
        _put_off(bot)
        return False
    if (p.get("repair_with") or "toolbox") == "off" or bot.held or getattr(bot, "repairing", False):
        return False
    if getattr(bot, "dying_on_purpose", False):
        return False      # the experience loser dies on purpose: a toolbox between deaths is spent for nothing
                          # (gear that broke meanwhile is still found and mended by the next run)
    g = bot.gear
    now = clock_for(bot).time()
    if g.pending is not None and now >= g.pending.until:
        g.pending = None
    if not _time_to_look(bot, g, now):
        return False
    stop_if_stuck(bot)
    first = not g.started_at
    if first:
        g.started_at = now
    new_agent = read_wear(bot, g)
    _take_back(bot, g)
    if first and g.older:
        bot.log(_("left out {n} gear warnings from before this run (they were dealt with then); "
                  "broken gear is still repaired", n=g.older))
    if not new_agent and not g.said_old_agent:
        g.said_old_agent = True
        bot.log(_("this game's agent can't warn before gear breaks - restart Mist World so the new "
                  "agent loads; until then gear is repaired only once something breaks"))
    gone: list[str] = []
    if g.warned or now - g.broken_checked_at >= BROKEN_EVERY:
        g.broken_checked_at = now
        gone = broken(bot)
        _forget_whole(bot, g)
    if not g.warned and not gone and g.pending is None:
        g.tried = None                # what it was for is gone: a later warning is a new one
        return False
    if g.pending is None and _left_to_others(bot, g, now, gone):
        return False
    if now - g.failed_at < 600 and g.pending is None:
        return False
    if now - g.repaired_at < AFTER_REPAIR and not gone and g.pending is None:
        return False
    bot.repairing = True
    try:
        done = repair(bot, gone)
    finally:
        bot.repairing = False
    if not done:
        stop_if_stuck(bot)
    return done


def _left_to_others(bot: Bot, g: Gear, now: float, gone: list[str]) -> bool:
    """Nothing for a toolbox: one was used meanwhile, the pieces are left to the blacksmith, or only
    pieces set aside from the toolboxes warn."""
    return (_used_meanwhile(bot, g, now, gone) or smith.look(bot)
            or (not gone and _only_set_aside(bot, g)))


def _time_to_look(bot: Bot, g: Gear, now: float) -> bool:
    """A look at the gear every CHECK_EVERY. A toolbox waiting for the fight's end is looked at as
    soon as the fight is over, as the next one may start before that."""
    if now - g.checked_at < CHECK_EVERY and (bot.in_fight or not g.fight_wait_since):
        return False
    g.checked_at = now
    if not bot.in_fight:
        g.fight_wait_since = 0.0      # the fight it waited for is over
    return True


def _forget_whole(bot: Bot, g: Gear) -> None:
    """A piece a toolbox left broken and seen whole again, whoever mended it, counts as not tried the
    next time it breaks. An unreadable equipment list changes nothing."""
    if not g.box_failed:
        return
    rows = equipment(bot)
    if rows:
        g.box_failed &= {r.get("uid", -1) for r in rows if (r.get("equipped") or 0) < 0}


def _put_off(bot: Bot) -> None:
    """Walking out of a danger zone, a question of ours that came late takes the walking keys: close
    it (nothing is spent unconfirmed) and ask again once out."""
    if bot.gear.pending is None or not owns_question(bot, bot.dialog()) or not bot.close_dialogs():
        return
    forget_question(bot)


def forget_question(bot: Bot) -> None:
    """A toolbox question of ours was closed unanswered: nothing was spent, and it is asked again
    without the wait a question that never came gets."""
    g = getattr(bot, "gear", None)
    if g is None or g.pending is None:
        return
    g.pending = g.tried = None
    g.failed_at = 0.0


def _cannot_repair(bot: Bot) -> None:
    """Gear that no toolbox in the bag can mend (the game turned it down, or it is still broken after
    the repair): to the blacksmith when the run can; else, for broken gear, the stop is due as soon as
    no fight is on (stop_if_stuck)."""
    g = bot.gear
    g.box_failed.update(r.get("uid", -1) for r in equipment(bot) if (r.get("equipped") or 0) < 0)
    # what is left now has just failed: only a toolbox that comes after this counts as "one came"
    g.smith_had = sum(n for _name, _key, n in toolboxes(bot))
    if smith.ask(bot):
        return
    g.stuck = bool(bot.p.get("stop_when_gear_broken", True))
    if g.stuck and smith.usable(bot) and smith.failed_on_broken(bot):
        g.smith_stuck = True      # he couldn't either; only a toolbox that comes now puts the stop off


def gear_stop(message: str) -> Stopped:
    """The end of the run for gear nothing can mend. final, so that a task that goes on past a failed
    part (a trip to the bag, a chore, a tool) ends too; gear_broken for the few that read more."""
    from .bot import Stopped
    stop = Stopped(message, final=True)
    stop.gear_broken = True
    return stop


def _stop_somewhere_safe(bot: Bot, message: str) -> None:
    """Go to the run's end place, then end the run for the gear (raises). A death or a lost fight on the
    way there doesn't lose the stop: the run's own end goes on from where we are."""
    from .botparts.base import LosingFight, Respawned
    smith.not_at_the_end(bot)
    was = getattr(bot, "repairing", False)
    bot.repairing = True        # no repair on that way
    try:
        bot.finish()
    except (Respawned, LosingFight):
        pass
    finally:
        bot.repairing = was
    raise gear_stop(message)


def stop_if_stuck(bot: Bot) -> None:
    """End the run safely when gear is broken and no toolbox can mend it, if the profile says so
    (stop_when_gear_broken). Not in a fight (the stop waits for it, with no ten minutes' wait of its own),
    and only for what is still broken now: gear the player mended by hand meanwhile cancels it. An
    unreadable equipment list changes nothing."""
    g = bot.gear
    if not g.stuck or bot.in_fight or (getattr(bot, "finishing", False) and smith.usable(bot)):
        return
    if not bot.p.get("stop_when_gear_broken", True):
        g.stuck = False
        return
    rows = equipment(bot)
    if not rows:
        return
    items = broken(bot)
    if not items:
        g.stuck = False
        return
    if g.smith_stuck and sum(n for _n, _k, n in toolboxes(bot)) > g.smith_had:
        g.stuck = g.smith_stuck = False
        g.failed_at = 0.0         # a toolbox came meanwhile (a restock): the next look uses it
        return
    bot.log(_("{items} still broken: neither a toolbox nor the blacksmith could repair it - going somewhere safe "
              "and stopping", items=", ".join(items)) if g.smith_stuck else
            _("{items} still broken and no toolbox can repair it - going somewhere safe and stopping",
              items=", ".join(items)), speak=True)
    g.stuck = False             # the way to safety runs look_after, which comes back here: stop once
    _stop_somewhere_safe(bot, _("gear broken, can't be repaired"))


def _used_meanwhile(bot: Bot, g: Gear, now: float, gone: list[str]) -> bool:
    """A request of ours that didn't end in a confirmed repair (no question in time, a repair the
    bag didn't show) may have been answered all the same: a question that came late, or the player
    repairing by hand meanwhile. One night a toolbox was spent that way, and ten minutes later the
    bot spent a second one on the same warning. So before trying again - and every BROKEN_EVERY
    while it waits - the toolboxes are counted: one fewer than we had, of the one asked with or of
    all of them (the player may have used another kind), is the repair, and nothing more is spent.
    A count that didn't drop (or went up: one bought) or a bag that can't be read is no proof; nor
    is any while something is still broken. Counted every RECOUNT seconds at most otherwise (a
    bag-only toolbox waits out a fight with no wait of its own). True when the gear counts as
    repaired."""
    if g.tried is None or gone:
        return False
    waited = now - g.failed_at < 600
    if now - g.tried_checked_at < (BROKEN_EVERY if waited else RECOUNT):
        return False
    g.tried_checked_at = now
    name, had, had_all = g.tried
    counted = _counts(bot)
    if counted is None:
        return False
    left = counted.get(name.strip().lower(), 0)
    if left >= had and sum(counted.values()) >= had_all:
        return False
    g.tried = None
    g.stuck = False
    g.mended_at.update(dict.fromkeys(g.warned, now))
    g.warned.clear()
    smith.mended(bot)
    g.repaired_at = now
    g.failed_at = 0.0
    g.said_wait = False
    bot.log(_("a {tool} was used after all ({n} left: a late answer, or a repair by hand) - the gear counts "
              "as repaired, no other toolbox spent", tool=name, n=left))
    return True


def repair(bot: Bot, gone: list[str] | None = None) -> bool:
    """Use a toolbox (from its hotkey, else from the bag between fights) and confirm. True when done. A
    toolbox that can't mend this gear - the game turns it down, its level limit is under a damaged
    piece's level, or gear is still broken after it - hands over to the next, stronger one."""
    g = bot.gear
    quiet = g.pending is None and not bot.dialog().get("open")
    if quiet:
        learn_level(bot)  # a sheet opened now would close a pending toolbox question (or a menu of ours)
    levels = damaged_levels(bot, ask=quiet)
    need = known_levels(levels)
    tools = toolboxes(bot, need)
    if g.pending is not None:
        pending = g.pending
        tools = [(pending.name, pending.key, pending.count)] + [t for t in tools if t[0] != pending.name]
    if not tools:
        g.failed_at = clock_for(bot).time()
        asked = smith.ask(bot)
        if not g.said_no_tool and not (asked and g.said_smith):     # (what ask said says it already)
            g.said_no_tool = True
            bot.log(_("no toolbox in the bag repairs gear of this level") if need and toolboxes(bot)
                    else _("the gear needs repairing, but there's no toolbox on a hotkey or in the bag"),
                    speak=True)
        if asked:
            return False
        if gone and bot.p.get("stop_when_gear_broken", True):
            if bot.in_fight:
                _cannot_repair(bot)       # the stop comes when the fight is over, not ten minutes later
                return False
            bot.log(_("{items} broken and nothing to repair it with - going somewhere safe and stopping",
                      items=", ".join(gone)), speak=True)
            _stop_somewhere_safe(bot, _("gear broken, no toolbox"))
        return False
    i = 0
    while i < len(tools):
        name, key, count = tools[i]
        stronger = [t for t in tools[i + 1:] if _stronger(t[0], name)]
        outcome = _use_toolbox(bot, name, key, count, bool(stronger), levels)
        if outcome != WEAK:
            return outcome == DONE
        bot.log(_("trying the {tool} instead", tool=stronger[0][0]))
        i = tools.index(stronger[0])         # WEAK only comes with a stronger one at hand
    return False


DONE, WEAK, FAILED = "done", "weak", "failed"


def _stronger(a: str, b: str) -> bool:
    """Does toolbox a repair higher gear than toolbox b?"""
    ta, tb = limit_of(a), limit_of(b)
    return tb is not None and (ta is None or ta > tb)


def _waits_for_the_fight(bot: Bot, name: str, key: str) -> bool:
    """A toolbox on a key is pressed at once, in a fight too, for a broken piece. While the gear is
    only about to break, the end of the fight is waited for, FIGHT_WAIT at most (said once a wait).
    A broken piece no toolbox can mend is no reason to press one now."""
    g = bot.gear
    no_box = g.box_failed | g.unmended
    if (any(state == "broken" and uid not in no_box for uid, state in g.warned.items())
            or any((r.get("equipped") or 0) < 0 and r.get("uid") not in no_box for r in equipment(bot))):
        return False
    now = clock_for(bot).time()
    if not g.fight_wait_since:
        g.fight_wait_since = now
        bot.log(_("the gear is about to break: the {tool} on key {key} is used after this fight, in "
                  "{secs} seconds at most", tool=name, key=key, secs=int(FIGHT_WAIT)))
    return now - g.fight_wait_since < FIGHT_WAIT


def _question(bot: Bot, name: str, key: str | None, count: int) -> dict[str, Any] | None:
    """Resume a late owned question, or send one toolbox request and wait briefly."""
    g = bot.gear
    if g.pending is not None:
        d = bot.dialog()
        if not owns_question(bot, d):
            return None
    elif not key and bot.in_fight:
        if not g.said_wait:
            g.said_wait = True
            bot.log(_("the gear needs repairing: the {tool} is only in the bag, so after this fight "
                      "(on a hotkey it needn't wait that long)", tool=name))
        return None
    elif key and bot.in_fight and _waits_for_the_fight(bot, name, key):
        return None
    else:
        if bot.dialog().get("open"):
            return None             # some menu of ours is open: later
        where = _("key {key}", key=key) if key else _("the bag")
        bot.log(_("repairing all the gear with a {tool} from {where} ({n} left)", tool=name, where=where, n=count))
        g.pending = _PendingToolbox(name, key, count, clock_for(bot).time() + QUESTION_GRACE)
        # until a confirmed repair: counted again before any retry
        g.tried = (name, count, sum(n for _n, _k, n in toolboxes(bot)))
        if key:
            bot.key(key)
        elif not bot.use_item(name):
            g.pending = g.tried = None   # nothing was sent: nothing to count
            g.failed_at = clock_for(bot).time()
            return None
        d = bot.wait_dialog(3.0)
        if d is None or not d.get("top"):
            g.failed_at = clock_for(bot).time()
            bot.log(_("the {tool} didn't open its question - not repaired", tool=name), speak=True)
            return None
    return d


def _use_toolbox(bot: Bot, name: str, key: str | None, count: int, can_hand_over: bool,
                 levels: dict[int, int]) -> str:
    """One toolbox: DONE, WEAK (hand over to a stronger one), or FAILED. levels: the damaged pieces'
    (damaged_levels)."""
    g = bot.gear
    d = _question(bot, name, key, count)
    if d is None:
        return FAILED
    g.pending = None
    texts = [t for row in d["top"]["rows"] for e in row if e for t in bot.entry_texts(e)]
    bot.note_dialog(d, "repair with %s" % name)
    if any(re.search(NONE_TO_DO, t, re.I) for t in texts):
        bot.close_dialogs()
        rows = equipment(bot)
        if rows and all(isinstance(r.get("equipped"), int) and r["equipped"] >= 0 for r in rows):
            g.warned.clear()
            g.tried = None            # nothing was used: nothing to count
            g.stuck = False
            smith.mended(bot)
        else:
            # the warnings stay, so check() would ask again in CHECK_EVERY seconds: wait instead
            g.failed_at = clock_for(bot).time()
            if rows:
                _cannot_repair(bot)   # the game says nothing is repairable, and something is still broken
        return FAILED
    if any(re.search(TOO_HIGH, t, re.I) for t in texts) or not any(re.search(ASK, t, re.I) for t in texts):
        bot.close_dialogs()
        line = _("the {tool} can't repair this gear: {what}", tool=name, what=(texts[0] if texts else "?")[:90])
        if can_hand_over:
            bot.log(line)
            return WEAK
        g.failed_at = clock_for(bot).time()
        bot.log(line, speak=True)
        if re.search(TOO_HIGH, " ".join(texts), re.I):
            _cannot_repair(bot)       # turned down, and no stronger toolbox to hand over to
        return FAILED
    limit = next((int(m.group(1)) for t in texts for m in [LEVEL_LIMIT.search(t)] if m), 0)
    need = known_levels(levels)
    lv = need[-1] if need else level(bot)
    if can_hand_over and limit and lv > limit:
        # the game's own limit for this toolbox is under a damaged piece's level (the character's,
        # when the pieces' aren't known): it would stay worn, and a stronger toolbox is at hand
        bot.close_dialogs()
        line = (_("the {tool} only repairs gear up to level {limit}, and a piece here is level {level}",
                  tool=name, limit=limit, level=lv) if need else
                _("the {tool} only repairs gear up to level {limit}, and this character is level {level}",
                  tool=name, limit=limit, level=lv))
        bot.log(line)
        return WEAK
    from .bot import CONFIRM
    broken_before = {r["uid"] for r in equipment(bot)
                     if r.get("uid") is not None and (r.get("equipped") or 0) < 0}
    top = limit or limit_of(name)
    beyond = {uid for uid, at in levels.items() if need and top and at > top}    # left to the blacksmith
    if bot.choose(CONFIRM) is None:
        g.failed_at = clock_for(bot).time()
        return FAILED
    bot.sleep(1.0)
    bot.close_dialogs()
    verified, left, still = _verify(bot, name, count, broken_before, beyond)
    if left is not None and left >= count:
        bot.log(_("the {tool} is still in the bag after the repair ({n}) - the game may not have used it",
                  tool=name, n=left))
    if still:
        line = _("still broken after the repair: {items}", items=", ".join(still))
        if can_hand_over:
            bot.log(line)
            return WEAK
        g.failed_at = clock_for(bot).time()
        bot.log(line, speak=True)
        _cannot_repair(bot)           # the last toolbox left the gear broken
        return FAILED
    if not verified:
        g.failed_at = clock_for(bot).time()
        if left is None:
            # Whether the game used the toolbox is unknown. Kept, these warnings would bring a
            # toolbox out every 600 s for good; the game warns again if the gear is still worn,
            # and broken gear is looked for anyway.
            g.warned.clear()
        bot.log(_("couldn't confirm the repair with a {tool} - not marked repaired", tool=name), speak=True)
        return FAILED
    weak = g.warned.keys() - g.set_aside.keys() if not need and top and lv > top else None
    _repaired(bot, name, top, weak, beyond)
    return DONE


def _repaired(bot: Bot, name: str, top: int | None, weak: set[int] | None, beyond: set[int]) -> None:
    """A confirmed repair: forget what it mended. weak: what a toolbox under the character's level was
    used on, where the pieces' levels aren't known; beyond: the pieces above its limit (top), which are
    left to the blacksmith."""
    g = bot.gear
    over = {uid: state for uid, state in g.warned.items() if uid in beyond}
    smith.mended(bot, weak=weak)
    g.repaired_at = clock_for(bot).time()
    g.mended_at.update(dict.fromkeys(g.warned.keys() - beyond, g.repaired_at))
    g.warned.clear()
    g.warned.update(over)
    g.failed_at = 0.0
    g.said_wait = False
    g.tried = None
    g.stuck = False
    if not beyond:
        bot.log(_("all the gear repaired with a {tool}", tool=name))
        return
    g.unmended |= beyond
    bot.log(_("repaired with a {tool}, except {items}: above level {limit}", tool=name, limit=top,
              items=", ".join(r.get("name") or "?" for r in equipment(bot) if r.get("uid") in beyond)))
    smith.ask(bot)


def _verify(bot: Bot, name: str, count: int, broken_before: set[int],
            beyond: set[int]) -> tuple[bool, int | None, list[str]]:
    """Wait for the server's answer to a confirmed repair: (repaired, toolboxes left, still broken).

    The agent has no durability reading for merely worn gear, so the evidence is the game using
    the toolbox up (with nothing still broken), or every item broken before now mended. A used
    toolbox counts whatever its level limit: the limit is the equipment's level, not the
    character's, and the game mends what it can (a level-69 character's level-60 gear is mended
    by a Small Toolbox). Requiring the limit to cover the character's level kept the warnings
    after every such repair, and check() spent another toolbox every 600 s all night.
    """
    left: int | None = None
    still: list[str] = []
    for attempt in range(20):
        left = _count(bot, name)
        rows = bot.a.json("mem equipment")
        valid = (jsonio.is_array(rows) and bool(rows)
                 and all(jsonio.is_object(r) and isinstance(r.get("equipped"), int) for r in rows))
        still = ([r.get("name") or "?" for r in rows if r["equipped"] < 0 and r.get("uid") not in beyond]
                 if valid else [])
        # not broken (broken() counts below 0 as broken): the server's equipped value may be 0
        fixed: set[int | None] = {r.get("uid") for r in rows if r["equipped"] >= 0} if valid else set()
        used = left is not None and left < count
        meant = broken_before - beyond            # what this toolbox was to mend
        if not still and (used or (valid and bool(meant) and meant <= fixed)):
            return True, left, []
        if attempt < 19:
            bot.sleep(0.15)
    return False, left, still


def _count(bot: Bot, name: str) -> int | None:
    """Toolboxes remaining, or None for an unreadable bag (never evidence of consumption)."""
    counted = _counts(bot)
    return None if counted is None else counted.get(name.strip().lower(), 0)


def _counts(bot: Bot) -> dict[str, int] | None:
    """Each toolbox's count in the bag (lowercase name -> count; one read), or None for an
    unreadable bag."""
    try:
        rows = bot.a.json("mem bag")
        if not jsonio.is_array(rows):
            return None
    except Exception as e:
        carry_on(e, "counting the toolboxes")
        return None
    kinds = {n.lower() for n, _top in TOOLBOXES}
    out = dict.fromkeys(kinds, 0)
    for r in rows:
        n = str(r.get("name") or "").strip().lower()
        if n in kinds:
            out[n] += int(r.get("count") or 0)
    return out
