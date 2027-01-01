"""Repairing at a city blacksmith when no toolbox can (profile repair_with "toolbox_smith").

The blacksmith's menu is [1] Repair equipment, [2] Craft Equipment, [3] Breakdown. The repair list shows
every worn piece with the command [1, uid] (the uids of `mem equipment`), 1000 Arnebia a piece; picking
one asks "Are you sure you want to repair this equipment?" (Confirm [-1], cancel [-2]) and the list comes
back without it; with nothing left the game says "No repairable equipment". Only the warned and broken
pieces are repaired, found by uid, never by name. The price is read on the piece's row of the list (the
question carries none) and the question is read before it is confirmed: [-1] confirms any question, and
nothing is ever spent in diamonds.

Nothing is spent below the player's arnebia reserve (profile gem_keep_arnebia, "Never spend arnebia
below"): no trip is made then, and a piece that would take from the reserve is not confirmed. A broken
one then stops the run as any piece he can't mend does.

repair.py decides that the blacksmith is needed (ask, look). The trip (trip) is made only at the safe
moments: between fights on the farm, on a trip's way, between two gathering spots, before a dungeon's door
and at the end of a run, before the way to its end place (at_end) - never from a place that can't be left
and come back to. A broken piece the blacksmith can't mend either ends the run, as one without a toolbox
did (stop_when_gear_broken), unless there is a toolbox that hasn't been tried on it: that one is tried
first.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from .. import atlas, knowledge, travel
from ..clock import clock_for
from ..i18n import _
from . import hazards, restarts

if TYPE_CHECKING:
    from .bot import Bot

FEE = 1000                  # Arnebia a piece
ASKS = 3                    # a menu that doesn't come is asked for this many times
RETRY = 600.0               # a trip that failed for a passing reason is made again after this
MISSES = 3                  # ... this many times in a run, then the piece is given up
WAIT = 3.0
WEAK_AGAIN = 600.0          # warned again this soon after a toolbox under the character's level: not mended
ASK = re.compile(r"repair this equipment", re.I)
DIAMOND = re.compile(r"diamond", re.I)
# the price part of a row of his list ("Great  Sunfire boots;rare " / "Durability 45.8 of 50.0" /
# "cost 1000 Arnebia"): only that part is read, an item can be called "diamond wedding ring"
PRICE = re.compile(r"\s*cost\s+(\d+)\s+Arnebia\s*", re.I)

Piece = tuple[int, str, str]                       # (uid, name, "low" or "broken")


class _Miss(Exception):
    """This trip failed for a reason that may pass: a menu that didn't come, not enough Arnebia.
    stops: a broken piece stops the run at once (a bag that can't be read says nothing of the money)."""

    def __init__(self, why: str, stops: bool = True) -> None:
        super().__init__(why)
        self.stops = stops


def usable(bot: Bot) -> bool:
    """Can this kind of run go to a blacksmith, sooner or later? Not one with the player at the keyboard
    (the walking assistant, a keyboard tool), one that changes nothing (Check only) or one dying on
    purpose. One that follows a player goes only instead of the stop for broken gear."""
    if bot.p.get("repair_with") != "toolbox_smith" or any(
            getattr(bot, what, None) for what in
            ("player_here", "keyboard_tool", "check_only", "dying_on_purpose")):
        return False
    return not getattr(bot, "following", None) or _would_stop(bot)


def _would_stop(bot: Bot) -> bool:
    """Is a piece broken, with the stop for broken gear ticked? Following a player, a warning, or the
    stop unticked, is no reason to leave them."""
    from .repair import equipment
    return bool(bot.p.get("stop_when_gear_broken", True)) and any(
        (r.get("equipped") or 0) < 0 for r in equipment(bot))


def game_leads_out(mid: int) -> bool:
    """A place the game takes us out of by itself (a dungeon, a wedding hall, a secret room, a gang's
    area): the trip waits until we are out."""
    from . import dungeonhold
    return (dungeonhold.kept(mid) is not None or atlas.kind(mid) == "secret_room"
            or int(mid) in travel.GANG_AREAS)


def closed(mid: int) -> bool:
    """A map no trip to a blacksmith starts from: it couldn't be come back to."""
    from . import crafting
    return game_leads_out(mid) or travel.is_instance(mid) or crafting.gang_map(mid)


def pending(bot: Bot) -> list[Piece]:
    """The worn pieces that need the blacksmith, the broken ones first: warned or broken, and not
    already given up in that state."""
    from .repair import equipment
    g = bot.gear
    out: list[Piece] = []
    for r in equipment(bot):
        uid = r.get("uid")
        if uid is None:
            continue
        if (r.get("equipped") or 0) < 0:
            state = "broken"
        elif uid in g.warned:
            state = "low"
        else:
            continue
        if g.smith_given_up.get(uid) not in (state, "broken"):
            out.append((uid, r.get("name") or "?", state))
    return sorted(out, key=lambda piece: piece[2] != "broken")


def failed_on_broken(bot: Bot) -> bool:
    """Is a piece broken that the blacksmith has already failed to mend?"""
    from .repair import equipment
    return any((r.get("equipped") or 0) < 0 and bot.gear.smith_given_up.get(r.get("uid", -1)) == "broken"
               for r in equipment(bot))


def _toolbox_count(bot: Bot) -> int:
    from .repair import toolboxes
    return sum(n for _name, _key, n in toolboxes(bot))


def ask(bot: Bot, say: bool = True) -> bool:
    """No toolbox can mend the gear: ask for the blacksmith. True when the stop must not come now - the
    blacksmith will be tried, or the run is ending already: then what he doesn't get to (at_end) is left to
    the next run, which mends a broken piece, and a piece only warned of once the game warns again or it
    breaks. say False: why was said already, by the caller."""
    if not usable(bot):
        return False
    ending = bool(getattr(bot, "finishing", False))
    if not ending:
        here = bot.map_id()
        if closed(here) and not game_leads_out(here):
            return False         # nothing would take us out of here: as without a blacksmith
    # (with the stop unticked, a broken piece he couldn't mend keeps him from no other piece)
    if (bool(bot.p.get("stop_when_gear_broken", True)) and failed_on_broken(bot)) or not pending(bot):
        return ending
    g = bot.gear
    if not g.smith_wanted:
        g.smith_had = _toolbox_count(bot)
    g.smith_wanted = True
    if say and not ending and not g.said_smith:   # (on the last way nothing is promised)
        g.said_smith = True
        bot.log(_("no toolbox can repair the gear - to the blacksmith as soon as we can"), speak=True)
    return True


def look(bot: Bot) -> bool:
    """Before a toolbox is looked for. A piece that broke since the last look is seen to at once, not
    after the wait of an earlier failure. A piece above a toolbox's limit, or one that warns again soon
    after a toolbox too low for the character's level mended it (where the piece's level isn't known),
    goes to the blacksmith, and so does one a toolbox left broken while he can't be had yet (a dungeon):
    True then, and no other toolbox is spent. Nothing for a run that never goes to one."""
    if not usable(bot):
        return False
    from .repair import covers, equipment, level, limit_of, piece_level, toolboxes
    g = bot.gear
    broke = {r.get("uid", -1) for r in equipment(bot) if (r.get("equipped") or 0) < 0}
    if broke - g.broken_seen:
        g.failed_at = g.smith_failed_at = 0.0
    g.broken_seen = broke
    _weigh_weak_repair(bot, broke)
    if g.smith_wanted and broke and broke <= g.box_failed and _toolbox_count(bot) <= g.smith_had:
        return True              # a toolbox already left these broken: no more spent while he is waited for
    held = g.unmended.intersection(uid for uid, _name, _state in pending(bot))
    if not held:
        return False
    need = max(g.levels.get(uid) or level(bot) for uid in held)     # (the piece's level, where known)
    if any(covers(limit_of(name), need) for name, _key, _n in toolboxes(bot)):
        return False             # a toolbox that does cover the level has turned up
    for uid, piece, _state in pending(bot):
        at = 0 if uid in held or uid in g.set_aside else piece_level(bot, uid, piece)   # (no toolbox for those)
        if at and any(covers(limit_of(name), at) for name, _key, _n in toolboxes(bot)):
            return False         # another piece a toolbox does mend: used for it, the rest stay held
    if broke - g.box_failed and closed(bot.map_id()):
        return False             # broken, not tried, and no blacksmith to be had from here: the toolbox
    return ask(bot)


def _weigh_weak_repair(bot: Bot, broke: set[int]) -> None:
    """Did a toolbox under the character's level mend what it was used on? An unmended piece warns again
    within a few hits: one that does is held back for the blacksmith. One that stays quiet that long was
    mended, and its next warning is ordinary wear."""
    g = bot.gear
    if clock_for(bot).time() >= g.weak_until:
        g.weak_mended.clear()
        return
    again = g.weak_mended & (broke | set(g.warned))
    g.unmended |= again
    g.weak_mended -= again


def mended(bot: Bot, weak: set[int] | None = None) -> None:
    """A toolbox (or a hand) mended the gear: nothing is wanted of the blacksmith. weak: the pieces
    warned, when the toolbox's level limit was under the character's level."""
    g = bot.gear
    g.fight_wait_since = 0.0                       # the next warning waits for its own fight's end
    g.smith_wanted = g.smith_stuck = False
    g.smith_misses, g.smith_failed_at = 0, 0.0     # the next time is a new one, with its own tries
    g.smith_given_up.clear()
    g.unmended.clear()
    g.box_failed.clear()
    g.weak_mended = set(weak or ())
    g.weak_until = clock_for(bot).time() + WEAK_AGAIN


def spent(bot: Bot) -> int:
    """The Arnebia spent at blacksmiths in this run, for a tool that counts its money around a trip."""
    return int(getattr(getattr(bot, "gear", None), "spent", 0))


def now(bot: Bot, ending: bool = False) -> bool:
    """Is this the moment for the trip? ending: asked by the end of the run itself (at_end). The walking
    assistant is kept out by usable(); a survey, and the walk home after gathering, go as they go (walk_only),
    and may stop at a blacksmith."""
    g = getattr(bot, "gear", None)
    if g is None or not getattr(g, "smith_wanted", False) or not usable(bot):
        return False
    if any(getattr(bot, what, False) for what in ("repairing", "held", "in_fight", "coming")) or g.pending is not None:
        return False
    if getattr(bot, "finishing", False) and not ending:
        return False
    if g.smith_failed_at and clock_for(bot).time() - g.smith_failed_at < RETRY:
        return False
    return not (hazards.leaving(bot) or restarts.put_off(bot) or closed(bot.map_id()))


def _money(bot: Bot) -> int | None:
    from . import transfer
    try:
        return transfer.arnebia(bot)
    except Exception:            # a bag not read yet: the blacksmith says what he says
        return None


def _short(bot: Bot, money: int | None, price: int) -> _Miss | None:
    """Why this much arnebia can't be spent at the blacksmith, None when it can: not in the bag, or
    below the player's reserve. A bag that can't be read: nothing is spent while there is a reserve to
    keep (without one, the blacksmith says what he says)."""
    from . import town
    keep = town.arnebia_reserve(bot)
    if money is None:
        return _Miss(_("your arnebia couldn't be read, so the reserve can't be kept"), stops=False) if keep else None
    if money < price:
        return _Miss(_("not enough arnebia"))
    if money - price >= keep:
        return None
    town.say_reserve_hint(bot)
    return _Miss(_("the arnebia reserve would be used ({money} arnebia in the bag, {keep} kept, {price} each)",
                   money=money, keep=keep, price=price))


def at_end(bot: Bot) -> bool:
    """The run is ending, before the way to its end place: what is warned or broken is mended now, as the
    next run would ignore a warning given before it. Not after Stop, and not once the run has stopped for the
    gear or a player has called the character (not_at_the_end). True when the character went."""
    g = getattr(bot, "gear", None)
    if g is None or getattr(g, "no_end_trip", False) or bot.stop_event.is_set():
        return False
    return trip(bot, ending=True)


def not_at_the_end(bot: Bot) -> None:
    """This run's end makes no trip to a blacksmith."""
    g = getattr(bot, "gear", None)
    if g is not None:
        g.no_end_trip = True


def trip(bot: Bot, ending: bool = False) -> bool:
    """Go to the nearest city blacksmith and repair the warned and broken pieces, when this is the moment.
    True when the character went: the caller goes back to what it was doing."""
    if not now(bot, ending):
        return False
    g = bot.gear
    pieces = pending(bot)
    if not pieces:
        g.smith_wanted = False
        return False
    if _toolbox_count(bot) > g.smith_had:
        g.smith_wanted, g.failed_at = False, 0.0          # one came meanwhile: the next look uses it
        return False
    from .repair import stop_if_stuck
    went = False
    bot.repairing = True                                  # no toolbox, no second trip on the way
    try:
        short = _short(bot, _money(bot), FEE)
        if short is not None:
            _failed(bot, pieces, str(short), for_good=False, stops_now=short.stops)
        else:
            bot.log(_("repairing at the blacksmith: {items}", items=", ".join(n for _u, n, _s in pieces)))
            went = True
            _go(bot, ending)
    finally:
        bot.repairing = False
    stop_if_stuck(bot)
    return went


def _go(bot: Bot, ending: bool) -> None:
    """The way to the blacksmith and the repairs there, with what can go wrong."""
    from .botparts.base import GameLost, Respawned, Stopped, WrongCharacter
    deaths = int(getattr(bot, "deaths", 0))
    try:
        with bot.timed("town"):
            _visit(bot)
    except _Miss as e:
        _failed(bot, pending(bot), str(e), for_good=False, stops_now=e.stops)
    except Respawned:
        _died(bot, ending)
        raise
    except Stopped as e:
        if e.final and int(getattr(bot, "deaths", 0)) > deaths:
            _died(bot, True)        # the death that ends the run (the death limit, no way to respawn)
        if (bot.stop_event.is_set() or e.final or isinstance(e, (GameLost, WrongCharacter))
                or any(getattr(e, what, False) for what in ("asked", "stay", "gear_broken"))):
            raise
        _failed(bot, pending(bot), str(e), for_good=False)
    bot.close_dialogs()
    bot.set_modes()


def _died(bot: Bot, last: bool) -> None:
    """A death on the way is a failed try: the same way isn't walked again at once (with no death limit
    that would go on for ever). last: the run is ending, or this death ends it - he isn't tried again."""
    g = bot.gear
    g.smith_failed_at = clock_for(bot).time()
    if last:
        g.no_end_trip = True
    _failed(bot, pending(bot), _("died on the way to him"), for_good=last)


def _failed(bot: Bot, pieces: list[Piece], why: str, for_good: bool, stops_now: bool = True) -> None:
    """The blacksmith didn't mend these. for_good: he can't; else it is tried again later. A broken
    one leaves the stop due (stop_when_gear_broken), unless there is a toolbox that hasn't been tried on
    it: that one is tried first, and the stop comes if it can't either. Not stops_now: the stop waits
    for the last try."""
    if not pieces:
        return
    g = bot.gear
    bot.log(_("the blacksmith couldn't repair {items}: {why}", items=", ".join(n for _u, n, _s in pieces),
              why=why), speak=True)
    if not for_good:
        g.smith_failed_at = clock_for(bot).time()
        g.smith_misses += 1
        for_good = g.smith_misses >= MISSES
    if for_good:
        g.smith_given_up.update({uid: state for uid, _name, state in pieces})
    broke = {uid for uid, _name, state in pieces if state == "broken"}
    stops = bool(bot.p.get("stop_when_gear_broken", True)) and (stops_now or for_good)
    if broke - g.box_failed and _toolbox_count(bot):
        if stops:       # a stop at once if the toolbox can't either; with the stop unticked, asked again
            g.smith_given_up.update(dict.fromkeys(broke, "broken"))
        g.unmended.difference_update(uid for uid, _name, _state in pieces)
        g.failed_at = 0.0
    elif broke and stops:
        g.stuck = g.smith_stuck = True
    if not pending(bot):
        g.smith_wanted = False


def _visit(bot: Bot) -> None:
    """To the blacksmith, and repair what needs it there."""
    from .. import stats
    from . import crafting, town
    from .repair import read_wear
    city = [n for n in knowledge.service_npcs("blacksmith") if not crafting.gang_map(n[0])]
    npc = town.visit(bot, "blacksmith", candidates=city or None, back_to=(bot.map_id(), None))
    g = bot.gear
    read_wear(bot, g)                                     # a warning that came on the way is mended too
    pieces = pending(bot)
    done: list[Piece] = []
    cost = 0
    had = _money(bot)
    try:
        for piece in pieces:
            price = _mend(bot, npc, piece, None if had is None else had - cost)
            if price is not None:
                done.append(piece)
                cost += price
    finally:
        if done:                                          # what was bought stays repaired, whatever came after
            for uid, _name, _state in done:
                g.warned.pop(uid, None)
                g.smith_given_up.pop(uid, None)
                g.weak_mended.discard(uid)
                g.unmended.discard(uid)
                g.box_failed.discard(uid)                 # whole again: not tried, the next time it breaks
                g.set_aside.pop(uid, None)                # ... and repaired by toolbox again
                g.again.pop(uid, None)
                g.mended_at[uid] = clock_for(bot).time()
            g.repaired_at = clock_for(bot).time()
            g.failed_at, g.tried = 0.0, None
            g.spent += cost
            bot.log(_("repaired at the blacksmith: {items} ({fee} arnebia)",
                      items=", ".join(n for _u, n, _s in done), fee=cost))
        stats.reading(bot)
    if not pending(bot):
        g.smith_wanted, g.smith_failed_at, g.smith_misses = False, 0.0, 0


def _is_list(top: dict[str, Any]) -> bool:
    from . import transfer
    return transfer.has_cmd(top, lambda c: len(c) == 2 and c[0] == 1)


def _choose(bot: Bot, top: dict[str, Any], want: Callable[[tuple[int, ...]], bool]) -> None:
    from . import menus, transfer
    cell = transfer.find_cmd(top, want)
    if cell is None or not menus.choose_at(bot, top, cell[0], cell[1]):
        raise _Miss(_("couldn't choose in the blacksmith's menu"))


def _said_nothing_left(bot: Bot, since: int) -> bool:
    from .chores import said_since
    from .repair import NONE_TO_DO
    return any(re.search(NONE_TO_DO, line, re.I) for line in said_since(bot, since))


def _list(bot: Bot, npc: str) -> dict[str, Any] | None:
    """The repair list, None when the game says there is nothing to repair."""
    from . import transfer
    from .chores import said_mark
    for asked in range(ASKS):
        if asked:
            bot.close_dialogs()
            bot.talk(npc)
        top = transfer.wait_for(bot, lambda t: _is_list(t) or transfer.has_cmd(t, lambda c: c == (1,)), WAIT)
        if top is None:
            continue
        if _is_list(top):
            return top
        since = said_mark(bot)
        _choose(bot, top, lambda c: c == (1,))
        listed = transfer.wait_for(bot, _is_list, WAIT, before=top)
        if listed is not None:
            return listed
        if _said_nothing_left(bot, since):
            return None
    raise _Miss(_("the blacksmith's menu didn't open"))


def _mend(bot: Bot, npc: str, piece: Piece, left: int | None) -> int | None:
    """One piece, by its uid. What he asked for it when it is repaired, else None. left: what the bag
    held on arriving less what this visit spent, as the bag may lag behind a repair just made."""
    from . import transfer
    from .chores import said_mark
    uid, _name, state = piece
    for _asked in range(ASKS):
        top = _list(bot, npc)
        cell = None if top is None else transfer.find_cmd(top, lambda c: c == (1, uid))
        if top is None or cell is None:
            _failed(bot, [piece], _("it isn't on the blacksmith's list"), for_good=True)
            if state != "broken":                         # not worn after all: warned of again, not gone for
                bot.gear.warned.pop(uid, None)
            return None
        entry: dict[str, Any] = top["rows"][cell[0]][cell[1]]
        said = bot.entry_texts(entry)
        prices = [int(m.group(1)) for t in said for m in [PRICE.fullmatch(t)] if m]
        if not prices or max(prices) > FEE:               # the question that follows names no price
            row = " | ".join(str(t) for t in entry.get("options") or said)
            bot.close_dialogs()
            _failed(bot, [piece], _("his list doesn't ask {fee} arnebia or less for it: {what}", fee=FEE,
                                    what=row[:90]), for_good=True)
            return None
        price = max(prices)
        money = _money(bot)
        short = _short(bot, money if money is None or left is None else min(money, left), price)
        if short is not None:
            bot.close_dialogs()
            raise short
        since = said_mark(bot)
        _choose(bot, top, lambda c: c == (1, uid))
        question = transfer.wait_for(bot, lambda t: transfer.has_cmd(t, lambda c: c == (-1,)), WAIT, before=top)
        if question is None:
            bot.close_dialogs()
            continue
        texts = [t for _row, _col, e in transfer.cells(question) for t in bot.entry_texts(e)]
        if not any(ASK.search(t) for t in texts) or any(DIAMOND.search(t) for t in texts):
            bot.close_dialogs()                           # not our question: nothing is confirmed
            _failed(bot, [piece], _("he asked something else: {what}", what=" ".join(texts)[:90]), for_good=True)
            return None
        _choose(bot, question, lambda c: c == (-1,))
        if _proof(bot, uid, since):
            return price
        _failed(bot, [piece], _("it's still on the list after confirming"), for_good=True)
        return None
    raise _Miss(_("the blacksmith didn't ask to confirm"))


def _proof(bot: Bot, uid: int, since: int) -> bool:
    """The list back without the piece (or nothing left to repair), and the piece no longer broken."""
    from . import transfer
    from .repair import equipment
    for attempt in range(20):
        top = transfer.top_of(bot)
        gone = (top is not None and _is_list(top)
                and not transfer.has_cmd(top, lambda c: c == (1, uid))) or _said_nothing_left(bot, since)
        if gone and any(r.get("uid") == uid and (r.get("equipped") or 0) >= 0 for r in equipment(bot)):
            return True
        if attempt < 19:
            bot.sleep(0.2)
    return False
