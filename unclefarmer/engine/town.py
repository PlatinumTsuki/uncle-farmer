"""Town errands: the storehouse, shops, buyers - and keeping the bag supplied (restock).

Everything goes through the game's own menus: talk to the NPC (bot.talk), pick an entry with the
walking keys and Enter (bot.choose), and when the game asks "how many?" type the number into its
input box (agent `type` / `typeenter`, the window's own key handlers). Menu texts as the game
shows them:
  storehouse   "item storage" -> "1; 20 Memory Butterfly" ... (pick, then type how many to take out)
               "deposit item" -> your bag rows (pick, then type how many to put in)
  buyers       "Hello <name>, what would you like to sell?" -> "101 Milkfish; Unit price 670 arnebia"
  shops        not logged yet: the bot looks for an entry naming the item, or a "buy" entry first
Every menu met is written to logs/dialogs.log so the unknown ones can be learned from a live run.
"""

from __future__ import annotations

import hashlib
import os
import re
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any, NamedTuple

from .. import applog, atlas, gamelang, jsonio as json, knowledge, paths, settings, stats, travel
from ..clock import clock_for
from ..errors import carry_on
from ..i18n import N_, _, label_name
from . import bagrules, menus, teleshield
from .bot import CONFIRM, Bot, Stopped
from .botparts.bag import NUMBERED_AGENT
from .botparts.base import STOPPING, potion_kind
from .botparts.dialogs import DialogsMixin, in_npc_talking_range
from .botparts.travel import reading_of, ways_out
from .transactions import BEGIN_TRIES, BEGIN_WAIT, InventoryTransaction
from .transactions import counts as bag_counts
from .tripplan import into_poison, leaves_blind, poisoned_doors, round_wanted


NUMBER_AGENT = 56
PASTE_AGENT = 80          # `typepaste`: text with line breaks into the open input box, as Ctrl+V does
INPUT_POLL = 0.025


def counts(b: Bot) -> dict[str, int]:
    """{item name (lower): count} from the bag, summed over its rows."""
    return bag_counts(b)


START_TRIES = 5        # readings of the bag when farming starts, a second apart
START_WAIT = 1.0
KEPT_SHOWN = 6         # kinds of item one "kept in the bag" line names: it is read aloud
TOOK_TRIES = 4         # readings of the bag that confirm a purchase or a withdrawal into the start ...
TOOK_WAIT = 0.25       # ... this far apart

Key = int | str        # what tells one item from another in the bag: its number (name: only an old agent)


def numbered(b: Bot) -> bool:
    """The bag's rows carry the game's own item numbers (bag_items: agent 9 and later)."""
    return int(getattr(b, "agent_version", 0) or 0) >= NUMBERED_AGENT


def start_fits(b: Bot, start: Mapping[Key, int]) -> bool:
    """Whether a start of the bag saved by an earlier part of the run keys its items as this game's
    agent does (numbers, or names for an agent older than 9). One saved with the other kind - the
    agent was changed between - would find no item it knew, and count the whole bag as picked up."""
    want = int if numbered(b) else str
    return all(type(key) is want for key in start)


def item_key(row: Mapping[str, Any], by_number: bool) -> Key | None:
    """What tells this bag row's item from every other: the game's item number (`type`), never its
    name - two items can share one, and the game words it by the language it runs in. by_number off
    (an agent older than 9 sends no number): the name, lower case, is all there is. None: a row the
    run can't follow - no number, or no name - which is never counted as picked up."""
    if by_number:
        number = row.get("type")
        return number if type(number) is int and number > 0 else None
    return str(row.get("name") or "").strip().lower() or None


def bag_by_key(rows: Iterable[Mapping[str, Any]], by_number: bool) -> dict[Key, tuple[str, int]]:
    """{item key: (its name as the game writes it, how many)} of bag rows. The rows of one item add up
    (one item can fill two rows: restricted from trading, and not, or a stack past the game's own
    limit); a row at 0, or with no count, is no row at all."""
    out: dict[Key, tuple[str, int]] = {}
    for row in rows:
        key = item_key(row, by_number)
        try:
            count = int(row.get("count") or 0)
        except (TypeError, ValueError):
            continue
        if key is None or count <= 0:
            continue
        name, held = out.get(key, (str(row.get("name") or "").strip(), 0))
        out[key] = (name, held + count)
    return out


def _read_bag[T](b: Bot, read: Callable[[], T], tries: int, wait: float) -> T | None:
    """read() until the game sends the bag - up to tries readings, wait seconds apart - else None.
    An error reply used to read as an empty bag, and then everything in it counted as picked up this
    run: a short drop or a login still loading at the start, and the rules sold, stored or threw
    away what the player already had."""
    for i in range(tries):
        got = read()
        if not getattr(b, "bag_unread", False):
            return got
        if i + 1 < tries:
            b.sleep(wait)
    return None


def start_counts(b: Bot) -> dict[str, int] | None:
    """The bag by item name, when a tool starts (craftgear's own base), or None: the game sent none."""
    return _read_bag(b, lambda: counts(b), START_TRIES, START_WAIT)


def start_bag(b: Bot) -> dict[Key, int] | None:
    """The bag when a run starts, by item key (bag_start: what was ours before the run, never sold,
    stored or thrown by a rule the player didn't choose), or None when the game sent no bag for
    START_TRIES readings."""
    by_number = numbered(b)
    return _read_bag(b, lambda: {k: n for k, (_name, n) in bag_by_key(b.bag_items(), by_number).items()},
                     START_TRIES, START_WAIT)


def note_bag_start(b: Bot) -> None:
    """bag_start, once a run: the bag as it is, or - the game sent none - empty with
    bag_start_unknown set, so that nothing in the bag counts as picked up (run_gains)."""
    start = start_bag(b)
    if start is None:
        b.__dict__["bag_start_unknown"] = True
        if b.p.get("only_this_run", False):      # (box unticked: everything is touched, nothing to warn of)
            b.log(_("couldn't read the bag before farming: only the items you chose a rule for are sold, "
                    "stored or thrown away this run"), speak=True)
    b.bag_start = start or {}


def _start_again(b: Bot) -> bool:
    """A start the game never sent is read once more the first time the run asks what it picked up,
    when it has picked up nothing yet (no kill, no gathering cast): a game that was only loading
    answers by then, and the run is not left unable to sell or store a thing. True: it has one now."""
    if getattr(b, "bag_start_again", False) or getattr(b, "gather_casts", 0) or getattr(b, "kills", 0):
        return False
    b.__dict__["bag_start_again"] = True
    start = start_bag(b)
    if start is None:
        return False
    b.bag_start = start
    b.__dict__["bag_start_unknown"] = False
    return True


def _gains(b: Bot) -> tuple[dict[str, int] | None, bool]:
    """(what this run picked up, whether the bag could be read for it) - run_gains' answer and why."""
    if getattr(b, "bag_start", None) is None:
        return None, True
    if getattr(b, "bag_start_unknown", False) and not _start_again(b):
        return {}, True
    start = b.bag_start or {}          # (_start_again may have given the run one just now)
    rows = _read_bag(b, b.bag_items, BEGIN_TRIES, BEGIN_WAIT)
    if rows is None:
        return {}, False
    out: dict[str, int] = {}
    for key, (name, held) in bag_by_key(rows, numbered(b)).items():
        got = held - start.get(key, 0)
        if got > 0:
            low = name.strip().lower()
            out[low] = out.get(low, 0) + got
    return out, True


def run_gains(b: Bot) -> dict[str, int] | None:
    """{item (lower case): how many of it this run picked up}, from the bag as it is now against the
    bag the run began with, item by item by number: for bagrules.in_run. Three answers that are not
    one another: None - no run noted a bag (a tool, a trigger list, a command you gave: the whole bag
    counts, as for any request of yours); {} - the start was never read, or the bag can't be read
    now: nothing is known to be the run's, and nothing is touched (a bag that can't be read is never
    an empty one); else the items with something over what they began with. The start is never
    lowered by what is used up, so a bag that reads empty while the game loads can't make the
    player's own stock look picked up."""
    return _gains(b)[0]


def took_in(b: Bot, item: str, n: int) -> None:
    """n of item reached the bag some way other than picking it up (bought, taken out of the
    storehouse): stock the player chose to have, not what the run picked up - the start takes it in,
    as far as the bag shows it now. Nothing is done with no start (a tool), an unknown one, or a bag
    that can't be read just now; what the bag cannot confirm stays unprotected, never a run's
    failure."""
    if getattr(b, "bag_start", None) is None or n <= 0 or getattr(b, "bag_start_unknown", False):
        return
    want = item.strip().lower()
    left = n
    try:
        for tries in range(TOOK_TRIES):         # (a purchase the game confirmed in words: the bag lags it)
            rows = b.bag_items()
            if not getattr(b, "bag_unread", False):
                now = bag_by_key(rows, numbered(b))
                fresh = dict(b.bag_start or {})     # (a copy: the thread that keeps the run's place reads the old one)
                for key in sorted((k for k, (name, _held) in now.items() if name.strip().lower() == want), key=str):
                    give = min(left, max(0, now[key][1] - fresh.get(key, 0)))
                    if give > 0:
                        fresh[key] = fresh.get(key, 0) + give
                        left -= give
                b.bag_start = fresh
                if left <= 0:
                    return
            if tries + 1 < TOOK_TRIES:
                b.sleep(TOOK_WAIT)
    except STOPPING:         # (a stop, a death, a lost game: never carried on from)
        raise
    except Exception as e:
        carry_on(e, "keeping what was bought or taken out from the run's pick-ups")


def cut_to_run(b: Bot, items: Sequence[tuple[str, int]]) -> tuple[list[tuple[str, int]], list[tuple[str, int]], bool]:
    """Of (item, how many) the bot is about to sell or store: (what the run may touch, what stays in the
    bag, whether the bag could be read). With only_this_run (bagrules.in_run) an item the player set no
    rule for is touched as far as the run picked it up, and the allowance is shared by an item's rows;
    a rule the player chose is never cut, and needs no reading of the bag: the bag is read only when an
    item with no rule of the player's is in the list (as bagrules.plan does), and then now - it changes
    while a sale goes on. A bag that can't be read: the items with a rule of the player's pass whole, the
    others are left alone (the third answer says so)."""
    if not b.p.get("only_this_run", False):
        return list(items), [], True
    rules = [bagrules.rule(b.p, item) for item, _n in items]
    if all(r["chosen"] for r in rules):
        return list(items), [], True
    gained, readable = _gains(b)
    if gained is None:
        return list(items), [], True
    if not readable:
        return [(item, n) for (item, n), r in zip(items, rules) if r["chosen"] and n > 0], [], False
    left = dict(gained)
    todo: list[tuple[str, int]] = []
    held: list[tuple[str, int]] = []
    for (item, n), r in zip(items, rules):
        take = bagrules.in_run(b.p, r, item, n, left)
        if not r["chosen"]:
            low = item.strip().lower()
            left[low] = max(0, left.get(low, 0) - take)
        if take > 0:
            todo.append((item, take))
        if n > take:
            held.append((item, n - take))
    return todo, held, True


def kept_in_bag(b: Bot, held: Sequence[tuple[str, int]]) -> None:
    """Say what a sale or a deposit left in the bag because the run isn't known to have picked it up
    (only_this_run), and what to do about it: once for each kind of item in a run - the first line of
    the run aloud, the rest only written - so a bag that stays as it is never repeats itself."""
    told: set[str] = b.__dict__.setdefault("kept_told", set())
    fresh = [(item, n) for item, n in held if item.strip().lower() not in told]
    if not fresh:
        return
    told.update(item.strip().lower() for item, _n in fresh)
    shown = ["%d %s" % (n, item) for item, n in fresh[:KEPT_SHOWN]]
    if len(fresh) > KEPT_SHOWN:
        shown.append(_("and {n} more", n=len(fresh) - KEPT_SHOWN))
    b.log(_("kept in the bag, as they have no rule and this run isn't known to have picked them up: {list}",
            list=", ".join(shown)), speak=not b.__dict__.get("kept_said", False))
    b.__dict__["kept_said"] = True
    if not b.__dict__.get("kept_advised", False):
        b.__dict__["kept_advised"] = True
        b.log(_("to have these sold or stored too, put them on the \"{sell}\" or the \"{store}\" of the bag "
                "manager, or untick \"{box}\"", sell=_("Sell list"), store=_("Storehouse list"),
                box=label_name(_("Items with no rule: touch &only what this run picked up"))))


def bag_unread_note(b: Bot) -> None:
    """Say that the bag couldn't be read to tell what the run picked up (cut_to_run's third answer false):
    only the items the player chose a rule for are sold or stored this time. Aloud the first time in a
    run, only written after, so a game that keeps failing never repeats it by voice."""
    first = not b.__dict__.get("unread_said", False)
    b.__dict__["unread_said"] = True
    b.log(_("couldn't read the bag just now: only the items you chose a rule for are sold or stored this time"),
          speak=first)


# The marks the client writes after an item's name in a list it builds itself, any of them
# (gamelang.MARKS): the storehouse's "deposit item" list reads "78 Memory Butterfly (restricted) ".
ITEM_MARKS = r"(\s*\((" + "|".join(re.escape(m.strip("()")) for m in gamelang.MARKS) + r")\))*"


def item_pattern(item: str) -> str:
    """Matches the item in a menu entry ("187 Large Red Potion", "Large Red Potion; Unit price ...",
    "78 Memory Butterfly (restricted) ") but not a longer name containing it ("Pet Large Red
    Potion"). Without the marks nothing restricted, locked or bound could be put into the
    storehouse: "the menu has no entry like ..."."""
    return r"(^|[;|]\s*|\d\s+)" + re.escape(item.strip()) + ITEM_MARKS + r"\s*($|[|;,])"


def entry_count(b: Bot, e: dict[str, Any], item: str) -> int | None:
    """How many of item a menu row holds ("3; 12 Large Blue Potion|||; restricted from trading",
    "78 Large Blue Potion (restricted) "); None when the row doesn't say."""
    want = r"(?:^|[;|])\s*(\d+)\s+" + re.escape(item.strip()) + ITEM_MARKS + r"\s*($|[|;,])"
    for t in b.entry_texts(e):
        m = re.search(want, t, re.I)
        if m:
            return int(m.group(1))
    return None


def row_count(b: Bot, item: str, menu: dict[str, Any] | None = None) -> int | None:
    """How many the open menu's row of item holds - the row choose() takes, the first. An item can
    have two rows (restricted from trading, and not), and the game gives nothing when asked for more
    than the row holds: ask for at most this, then come back for the next row. menu: the open menu
    when the caller has just read it."""
    top: dict[str, Any] | None = menu if menu is not None else b.dialog().get("top")
    where = b.find_entry(top, item_pattern(item))
    if top is None or where is None:
        return None
    return entry_count(b, top["rows"][where[0]][where[1]], item)


# ---------------------------------------------------------------------------------------- getting there
Npc = tuple[int, str, float, float]      # (map, name, x, y)


Place = tuple[int, tuple[float, float] | None]     # (map, optional cell)


Planner = Callable[[int, tuple[float, float], int, tuple[float, float] | None], tuple[list[dict[str, Any]] | None, float | None]]


NOTHING_BUT_THE_SKILL = 100_000.0     # added to a way only an unshielded teleport makes: the last choice


def _planner(b: Bot) -> Planner:
    """Plans as this character's trips are planned (rides, VIP, travel items, teleport spells):
    (legs, cost), or (None, None) when there is no way."""
    level = travel.own_level(b.me())
    # what the trips themselves plan from (reading_of: the bag, the Arnebia in it, a Mage's or an Elf's
    # teleport skill - a far city may be near -, the VIP fares, the rides the run was turned away from)
    reading = reading_of(b)
    # ... and, among monsters with no shield to raise, as the trip will go: the teleport skill not cast
    # from there, only from a map without monsters further on (teleshield)
    from_there = teleshield.for_choosing(b, reading.spells)

    def plan(from_map: int, from_cell: tuple[float, float], to_map: int,
             to_cell: tuple[float, float] | None) -> tuple[list[dict[str, Any]] | None, float | None]:
        # as the trips themselves are planned (the walk-first choice, the rides the level and the
        # run's refusals leave out, VIP fares, stones): one place, travel.plan_for_profile
        shut: set[Any] = set()

        def ask(cast_from: frozenset[int] | None) -> tuple[list[dict[str, Any]] | None, float | None]:
            return travel.plan_for_profile(b.p, from_map, from_cell, to_map, to_cell, too_high=set(reading.too_high),
                                           bag=reading.rows, arnebia=reading.purse, spells=reading.spells,
                                           vip=reading.vip, level=level, with_cost=True, cast_from=cast_from,
                                           avoid=shut)

        def as_gone(cast_from: frozenset[int] | None) -> tuple[list[dict[str, Any]] | None, float | None]:
            # round Polson Wetland, as the trip goes, when it can't be crossed
            shut.clear()
            legs, cost = ask(cast_from)
            if round_wanted(legs, from_map, to_map, reading.can_cross):
                shut.update(poisoned_doors())
                dry, dry_cost = ask(cast_from)
                if dry is not None and not into_poison(dry):
                    return dry, dry_cost
                shut.clear()
            return legs, cost
        legs, cost = as_gone(None)
        if not (reading.spells and legs and legs[0].get("do") == "skill"):
            return (None, None) if legs is None else (legs, cost)
        further = from_there(from_map, from_cell)
        if further is None:
            return legs, cost
        other, other_cost = as_gone(further)
        if other is None:
            # nothing but the skill gets there: the trip casts it then (teleshield.no_way_on_foot)
            return legs, None if cost is None else cost + NOTHING_BUT_THE_SKILL
        return other, other_cost
    return plan


def _blind_choice(b: Bot, rows: Sequence[Npc], plan: Planner) -> bool:
    """Choosing among these from here would be a guess: we stand in a map we can't plan our way out
    of (a gang base, a secret room, a dungeon, an event map) and haven't seen where its way out puts
    us, none of them is on this map, and every way to two or more of them starts with that unknown
    way out - so they all cost the same, and the data's first used to win. A travel item or a
    teleport spell that goes straight somewhere known makes it a real choice, made from here."""
    here = b.map_id()
    if not travel.is_instance(here) or here in ways_out(b) or any(r[0] == here for r in rows):
        return False
    me = b.me()
    reached = 0
    for mid, _name, x, y in rows:
        legs, _cost = plan(here, (me["x"], me["y"]), mid, (x, y + 1))
        if legs is None:
            continue
        if not leaves_blind(legs):
            return False
        reached += 1
    return reached >= 2


def _step_out(b: Bot) -> bool:
    """Out of the map we stand in, so a choice is made from where we come out. True when we left."""
    here = b.map_id()
    leave = getattr(b, "leave_here", None)
    if leave is None:
        return False
    b.log(_("leaving {map} first, to find the nearest from outside", map=atlas.label(here)))
    return bool(leave()) and b.map_id() != here


def nearest(b: Bot, role: str | None, candidates: Sequence[Npc] | None = None,
            back_to: Place | None = None, *, step_out: bool = True) -> Npc | None:
    """The NPC (of that role, or from candidates) cheapest to reach from here: (map, name, x, y).

    back_to: where the trip goes on to afterwards (a farming errand goes back to its farm).
    With no cell, count to the point of entry on that map. Counting the return matters when the
    hearthstone makes a distant city easy to reach but leaves a long walk back to the farm.

    From inside a map we can't plan our way out of (a gang base, a dungeon) every other map costs
    the same unknown "leave", so the first NPC in the data's order used to win: a Gem Maker in the
    gang base entered from central plains went on to Mario Basin's craftsman, an XP loser started
    in a gang base went to Mario Basin's village with Aria Village beside the base's way out. When
    where the way out puts us is known (ways_out: we came in, or left, this run), an NPC on another
    map is judged from there. When it isn't and the choice would be blind (_blind_choice), we get
    out first and choose from where we come out (step_out=False: choose without moving)."""
    rows = list(candidates if candidates is not None else knowledge.service_npcs(role or ""))
    plan = _planner(b)
    if step_out and _blind_choice(b, rows, plan) and _step_out(b):
        return nearest(b, role, rows, back_to, step_out=False)
    here = b.map_id()
    me = b.me()
    out = ways_out(b).get(here) if travel.is_instance(here) else None
    best: tuple[float, Npc] | None = None
    for mid, name, x, y in rows:
        start_map, start_cell, extra = here, (me["x"], me["y"]), 0.0
        if out is not None and mid != here:
            start_map, start_cell, extra = out[0], out[1], travel.LEAVE_COST
        _legs, cost = plan(start_map, start_cell, mid, (x, y + 1))
        if cost is None:
            continue
        if back_to is not None:
            _back, back = plan(mid, (x, y + 1), back_to[0], back_to[1])
            if back is None:
                continue          # no way on from there: a dead end for this trip
            cost += back
        cost += extra
        if best is None or cost < best[0]:
            best = (cost, (mid, name, x, y))
    return best[1] if best else None


def visit(b: Bot, role: str | None, name: str | None = None, candidates: Sequence[Npc] | None = None,
          back_to: Place | None = None) -> str:
    """Travel to the nearest NPC of a role (or the named one, or the nearest of candidates) and open
    its menu. Returns its name. back_to: where the trip goes on to afterwards (nearest)."""
    def find(among: Sequence[Npc] | None) -> Npc | None:
        return nearest(b, role, among) if back_to is None else nearest(b, role, among, back_to)

    if candidates:
        target = find(candidates)
    elif name:
        known = knowledge.describe_npc(name)
        target = (known["map"], known["name"], known["x"], known["y"]) if known else None
    else:
        target = find(None)
    if target is None and candidates:
        raise Stopped(_("none of the {n} places that could do it can be reached from {map}",
                        n=len(candidates), map=atlas.label(b.map_id())))
    if target is None:
        raise Stopped(_("I don't know where to find a {role} - visit one with the agent running first",
                        role=(role or name or "").replace("_", " ")))     # a named NPC has no role
    mid, npc, x, y = target
    # Reopening a nearby NPC's menu is a visit, but doesn't need a travel announcement.
    nearby = b.find_npc(npc, (x, y), DialogsMixin.NPC_SPOT) if b.map_id() == mid else None
    if nearby is None or not in_npc_talking_range(b.me(), nearby, atlas.model(mid)):
        b.log(_("going to {npc} on {map}", npc=npc, map=atlas.label(mid)))
    stats.reading(b)            # the results: loot before the trip, fares on it, the trade after it
    # The walk up to the NPC is travelling too: most visits stay on one map (the next buyer in the
    # same town), where travel() has nothing to plan, so this keeps the Swift fusion beast on for it.
    was = getattr(b, "traveling", False)
    b.traveling = True
    try:
        b.travel(mid)
        stats.reading(b)
        if not b.talk(npc, (x, y)):
            raise Stopped(_("couldn't talk to {npc}", npc=npc))
    finally:
        b.traveling = was
    return npc


# ---------------------------------------------------------------------------------------- menus + typing
def wait_input(b: Bot, want_open: bool = True, seconds: float = 3.0) -> bool:
    end = clock_for(b).time() + seconds
    while clock_for(b).time() < end:
        s = b.a.json("input")
        if s.get("ok") and bool(s.get("open")) == want_open:
            return True
        b.sleep(INPUT_POLL)
    return False


def wait_menu_change(b: Bot, before: dict[str, Any] | None, depth: int) -> None:
    """Use the state-aware wait when the bot has it, preserving the established fallback otherwise."""
    waiter = getattr(b, "wait_menu_change", None)
    if callable(waiter):
        waiter(before, depth=depth)
    else:
        b.sleep(0.4)


def type_text(b: Bot, text: str) -> bool:
    """Answer a box that asks for a name. True once the game has taken it."""
    if not wait_input(b, True):
        return False
    b.a.send("typeclear")
    r = b.a.send("type %s" % text)
    if not r.startswith("typed"):
        b.log(_("couldn't type into the game: {why}", why=r), speak=True)
        return False
    b.sleep(0.2)
    b.a.send("typeenter")
    return wait_input(b, False)


def can_paste(b: Bot) -> bool:
    """Whether the game's agent can put a text with line breaks into an input box."""
    return int(getattr(b, "agent_version", 0) or 0) >= PASTE_AGENT


def _paste_form(lines: list[str]) -> str:
    """The lines as one request word: a backslash and n between them, a backslash doubled, and no control
    character (a real line end would split the request in two)."""
    clean = (re.sub(r"[\x00-\x1f\x7f]", " ", line).replace("\\", "\\\\") for line in lines)
    return "\\n".join(clean)


def type_lines(b: Bot, lines: list[str]) -> bool:
    """Answer a box that asks for text with one line per entry of `lines` (the game takes a pasted line
    break, not a typed one). True once the game has taken it. Needs can_paste()."""
    if not wait_input(b, True):
        return False
    b.a.send("typeclear")
    r = b.a.send("typepaste %s" % _paste_form(lines))
    if not r.startswith("pasted"):
        b.log(_("couldn't type into the game: {why}", why=r), speak=True)
        return False
    b.sleep(0.2)
    b.a.send("typeenter")
    return wait_input(b, False)


def drop_number_box(b: Bot) -> None:
    """The "how many?" box was left open by a number that wasn't taken: close it with the game's own
    Escape (typeesc, refused when no box is open), as the player would. An open box makes the game
    drop every key the bot presses after it (reading.wait_keys_free leaves mode 3 alone, as it is
    the bot's to type into), so the walk, the fights and the menus' Escape would all go unheard."""
    b.a.send("typeesc")


def type_number(b: Bot, n: int) -> bool:
    """Answer the game's "how many?" box. True once it has taken the number; when it hasn't, the
    box is closed again (drop_number_box)."""
    if not wait_input(b, True):
        return False
    before = b.dialog()
    before_menu = before.get("top")
    depth = max(1, int(before.get("open") or 0))
    if int(getattr(b, "agent_version", 0) or 0) >= NUMBER_AGENT:
        answer = b.a.send("number %d" % int(n))
        if not answer.startswith("entered"):
            b.log(_("couldn't type into the game: {why}", why=answer), speak=True)
            drop_number_box(b)
            return False
        if not wait_input(b, False):
            b.log(_("the game didn't take the number"), speak=True)
            drop_number_box(b)
            return False
        wait_menu_change(b, before_menu, depth)
        return True
    b.a.send("typeclear")
    r = b.a.send("type %d" % int(n))
    if not r.startswith("typed"):
        b.log(_("couldn't type into the game: {why}", why=r), speak=True)
        drop_number_box(b)
        return False
    b.sleep(0.2)
    b.a.send("typeenter")
    if not wait_input(b, False):
        b.log(_("the game didn't take the number"), speak=True)
        drop_number_box(b)
        return False
    wait_menu_change(b, before_menu, depth)
    # some menus ask "are you sure?" after the number
    d = b.dialog()
    if d["open"] >= depth and d.get("top") and b.find_entry(d["top"], CONFIRM) is not None:
        b.choose(CONFIRM)
    return True


def pick(b: Bot, pattern: str, quantity: int | None = None) -> bool:
    """Choose an entry; if the game then asks how many, type quantity."""
    if b.choose(pattern) is None:
        return False
    if quantity is None:
        return True
    return type_number(b, quantity)


def open_section(b: Bot, pattern: str, keys: bool = False) -> bool:
    """Choose a section and wait for its menu, rather than accepting the still-open parent.
    keys: choose it with the keys (bot.choose keys), for a second try."""
    d = b.dialog()
    if d["open"] and d.get("top") and b.find_entry(d["top"], pattern) is not None:
        before: dict[str, Any] = d["top"]
        depth = max(1, int(d["open"]))
        if (b.choose(pattern, keys=True) if keys else b.choose(pattern)) is None:
            return False
        after = b.wait_menu_change(before, seconds=3.0, depth=depth)
        top: dict[str, Any] = after.get("top") or {}
        return menus.successor(before, top, int(after.get("open") or 0), depth)
    return False


SECTION_OPENED, SECTION_ABSENT, SECTION_SILENT = "opened", "absent", "silent"
SECTION_ASKS = 3        # an NPC's second menu that doesn't come is asked for this many times in all
SECTION_ASK_GAP = 2.0   # seconds the game is given before the NPC is spoken to again


def open_section_asked(b: Bot, pattern: str, again: Callable[[], object], what: str,
                       final: Callable[[], bool] | None = None) -> str:
    """open_section, asked again when the game closed its menu and showed no sub-menu (seen live
    2026-11-29: the next ask worked at once). SECTION_OPENED; SECTION_ABSENT when a menu is up that
    has no such entry (the game's own answer: no second ask; a menu still showing the entry means
    the choice went unheard, and is asked again); SECTION_SILENT when no menu came after
    SECTION_ASKS asks (or the map changed meanwhile: never spoken to again from elsewhere). `again`
    speaks to the NPC once more and leaves its first menu open. final: True once the game has
    answered in words instead of a menu (a refusal): no further ask."""
    start = b.map_id()
    for ask in range(SECTION_ASKS):
        if open_section(b, pattern):
            return SECTION_OPENED
        shown = b.dialog()
        top = shown.get("top")
        if int(shown.get("open") or 0) and not (top and b.find_entry(top, pattern) is not None):
            return SECTION_ABSENT       # a menu without that entry. With the entry still listed the
                                        # game ignored the choice: that is a menu that didn't come
        if ask + 1 >= SECTION_ASKS or b.map_id() != start or (final is not None and final()):
            break
        b.log(_("the {what}'s menu didn't come - asking once more", what=what))
        b.close_dialogs()
        b.sleep(SECTION_ASK_GAP)
        again()
    return SECTION_SILENT


# ---------------------------------------------------------------------------------------- errands
def in_town(b: Bot, npcs: Sequence[Npc]) -> list[Npc]:
    """The NPCs of a restock trip's town (b.restock_town, a map id) - all of them outside a trip:
    a trip never goes on from one town to another for its errands."""
    town_map: int | None = getattr(b, "restock_town", None)
    return list(npcs) if town_map is None else [n for n in npcs if n[0] == town_map]


def withdraw(b: Bot, item: str, n: int, *, stock: int | None = None) -> int:
    """Take up to n of item out of the storehouse (the trip's town's, during a restock). Returns
    how many arrived in the bag, counted at the storehouse: a potion drunk on the way there is not a
    potion the storehouse failed to hand over (that used to send the trip on to a shop)."""
    houses = in_town(b, knowledge.service_npcs("storehouse"))
    if not houses:
        b.log(_("no storehouse in {map} - not taking {item} out", map=atlas.label(getattr(b, "restock_town", None) or 0),
                item=item))
        return 0
    visit(b, "storehouse", candidates=houses)
    transaction = InventoryTransaction.begin(b)         # the base is read here, after the trip
    try:
        if stock is not None:
            n = _restock_quantity(b, item, stock)
            if n <= 0:
                return 0
        opened = open_section_asked(b, r"^\s*item storage",
                                    lambda: visit(b, "storehouse", candidates=houses), "storehouse")
        if opened != SECTION_OPENED:
            b.log(_("the storehouse menu has no item storage") if opened == SECTION_ABSENT
                  else _("the storehouse didn't open its menu"), speak=True)
            return 0
        d = b.dialog()
        if b.find_entry(d["top"], item_pattern(item)) is None:
            b.log(_("no {item} in the storehouse", item=item))
            b.__dict__.setdefault("storehouse_lacks", set()).add(item.strip().lower())
            return 0
        held = row_count(b, item)
        ask = min(n, held) if held else n
        pick(b, item_pattern(item), ask)
    finally:
        b.close_dialogs()
    # the bag is given its moment, as for a deposit: counted at once, a withdrawal read "took 0"
    # and the farm loop's restock bought again what the storehouse had just handed over
    transaction.expect(item, ask)
    after = transaction.settle(b)
    got = transaction.gained(after, item)
    if stock is not None and got > 0:
        getattr(b, "storehouse_lacks", set[str]()).discard(item.lower())
    if got > 0:
        refused(b).clear()          # something came out: there may be room again
    b.log(_("took {n} {item} out of the storehouse", n=got, item=item))
    stats.moved(b, "withdrawn", item, got)
    took_in(b, item, got)             # yours, not what the run picked up (only_this_run)
    if held is not None and held < n and got > 0:       # the rest is on another row
        got += withdraw(b, item, n - got, stock=stock)
    return got


# What the game says when the storehouse has no free place for an item it doesn't hold yet (seen
# 2026-11-18, the menu closing after it as after every deposit). An item it already holds a stack
# of still goes in: only that item is refused, not the rest of the trip.
STOREHOUSE_FULL = re.compile(r"\b(item|equipment) storage is full", re.I)
FULL_HEARD = 1.5      # seconds the game is given to say so after a deposit that took nothing


def refused(b: Bot) -> set[str]:
    """The items (lower case) the storehouse turned away as full this run: not taken there again
    until something comes out of it (withdraw)."""
    got: set[str] = b.__dict__.setdefault("storehouse_refused", set())
    return got


def _heard_full(b: Bot, since: int) -> bool:
    from .chores import said_since
    clock = clock_for(b)
    end = clock.time() + FULL_HEARD
    while True:
        if any(STOREHOUSE_FULL.search(line) for line in said_since(b, since)):
            return True
        if clock.time() >= end:
            return False
        b.sleep(0.25)


def deposit(b: Bot, item: str, n: int | None=None, house: Npc | None=None) -> int:
    """Put n (default: all) of item into the storehouse: the nearest, or house (a secret room's
    own, used at the first visit, when the menu is asked again and for the rest on another row).
    One the storehouse turned away as full this run isn't taken there again (refused)."""
    have = counts(b).get(item.lower(), 0)
    if have <= 0:
        return 0
    if item.strip().lower() in refused(b):
        b.log(_("not taking {item} to the storehouse: it is full and holds none yet", item=item))
        return 0
    n = have if n is None else min(n, have)

    def go() -> str:
        if house is None:
            return visit(b, "storehouse")
        return visit(b, "storehouse", candidates=[house])

    go()
    transaction = InventoryTransaction.begin(b)         # the base is read here, after the trip: an
    from .chores import said_mark                       # item drunk on the way is not "put" in
    since = said_mark(b)
    try:
        opened = open_section_asked(b, r"^\s*deposit item", go, "storehouse")
        if opened != SECTION_OPENED:
            b.log(_("the storehouse menu has no deposit") if opened == SECTION_ABSENT
                  else _("the storehouse didn't open its menu"), speak=True)
            return 0
        held = row_count(b, item)
        ask = min(n, held) if held else n
        if not pick(b, item_pattern(item), ask):
            return 0
    finally:
        b.close_dialogs()
    # The game takes the item out of the bag a moment after the menu closes: counted at once, a
    # deposit that worked read "put 0" and "the storehouse may be full" with room to spare, or a
    # stack of it already there. The bag is given that moment (as a withdrawal is).
    transaction.expect(item, -ask)
    put = transaction.lost(transaction.settle(b), item)
    if put <= 0 and _heard_full(b, since):
        refused(b).add(item.strip().lower())
        b.log(_("the storehouse is full: {item} has no place in it", item=item))
    if put > 0:
        b.__dict__.setdefault("storehouse_lacks", set()).discard(item.strip().lower())   # it has some now
    b.log(_("put {n} {item} into the storehouse", n=put, item=item))
    stats.moved(b, "stored", item, put)
    if held is not None and held < n and put > 0:       # the rest is on another row
        put += deposit(b, item, n - put, house)
    return put


# Which shops turned out to stock what, learned on the way: {"<map>|<npc>": {"sells": [...],
# "lacks": [...]}} (lower-cased items). The game data records one potion seller's menu (Apothecary
# Phillips, Giant Rock City); every town has one, and the game describes nearly all of them alike.
SHOPS_SEEN = "_learned_shops.json"   # in the profiles folder (the player's own, never in a release)
BUY_TRIES = 3           # shops tried, nearest first, before an item is given up as not for sale
_shops_lock = threading.Lock()


def _shop_key(npc: Npc) -> str:
    return "%d|%s" % (npc[0], npc[1].strip().lower())


def _shops_path() -> str:
    return os.path.join(paths.PROFILES, SHOPS_SEEN)


def _shops_seen() -> dict[str, dict[str, Any]]:
    """The learned shops; a row that isn't an object (a file edited by hand, or written by another
    version) is no note."""
    return {k: v for k, v in json.read_object_or_empty(_shops_path()).items() if json.is_object(v)}


def _update_shops(change: Callable[[dict[str, dict[str, Any]]], bool]) -> bool:
    """Change the learned shops under the file's lock and save them atomically. A file that can't be
    read just now isn't written over (what the bot learned stays in it); a broken one is kept
    as .corrupt. False when nothing was saved."""
    try:
        return json.update_object(_shops_path(), change)
    except OSError as e:
        applog.write("couldn't keep what the shops showed (%s): %s" % (SHOPS_SEEN, e), "WARNING")
        return False


def note_shop(npc: Npc, item: str, sells: bool) -> None:
    """Remember that this shop's menu listed the item (or didn't). A menu that lists it also wipes
    out the misses counted against it (note_miss)."""
    def change(seen: dict[str, dict[str, Any]]) -> bool:
        row = _shop_row(seen, npc)
        want, other = ("sells", "lacks") if sells else ("lacks", "sells")
        name = item.strip().lower()
        drop = [other, "missed", "missed_twice"] if sells else [other]
        for key in drop:
            if key in row:
                row[key] = [x for x in row[key] if x != name]
        if sells and json.is_object(row.get("missed_at")):
            row["missed_at"].pop(name, None)
        if name not in row.setdefault(want, []):
            row[want].append(name)
        return True
    with _shops_lock:
        _update_shops(change)


def _shop_row(seen: dict[str, dict[str, Any]], npc: Npc) -> dict[str, Any]:
    """The shop's row in the learned shops (made when there is none, or when the file holds
    something else than a row there)."""
    key = _shop_key(npc)
    row = seen.get(key)
    if not json.is_object(row):
        row = seen[key] = {"sells": [], "lacks": []}
    return row


# A town shop whose list has the item is taken off the list of shops for it only when its menu
# didn't show it this many times in a row. The lists were read in two towns (2026-11-19) and every
# town's shop of the kind is assumed alike: one misread menu mustn't hide a shop that sells it, but
# a shop that really doesn't stock it mustn't be walked to on every restock either.
MISSES_TO_LACK = 2
# ...and for this long only (seconds): the shop is tried again after it, as a shop restocks. A
# write-off used to be for good, and a menu whose "Purchase" did nothing on one player's computer
# wrote off every town's potion seller in two trips; a write-off saved without its time (by an
# older bot) has run out already.
MISS_FORGET = 7 * 24 * 3600.0


def _note_missed_at(row: dict[str, Any], name: str) -> None:
    if not json.is_object(row.get("missed_at")):
        row["missed_at"] = {}
    row["missed_at"][name] = time.time()


def _written_off(row: dict[str, Any], name: str) -> bool:
    """The listed shop's menu didn't show it MISSES_TO_LACK times, within MISS_FORGET."""
    at: object = row["missed_at"].get(name) if json.is_object(row.get("missed_at")) else None
    return (name in row.get("missed_twice", []) and isinstance(at, (int, float))
            and time.time() - at < MISS_FORGET)


def note_miss(npc: Npc, item: str) -> int:
    """A listed shop's menu didn't show the item: count it. Returns the misses in a row so far
    (MISSES_TO_LACK or more: the shop is left out for it for MISS_FORGET, shops_for)."""
    misses = 1

    def change(seen: dict[str, dict[str, Any]]) -> bool:
        nonlocal misses
        row = _shop_row(seen, npc)
        name = item.strip().lower()
        once, twice = row.setdefault("missed", []), row.setdefault("missed_twice", [])
        if name in twice:
            _note_missed_at(row, name)      # written off again, from now (it had run out)
            misses = MISSES_TO_LACK
        elif name in once:
            row["missed"] = [x for x in once if x != name]
            twice.append(name)
            _note_missed_at(row, name)
            misses = MISSES_TO_LACK
        else:
            once.append(name)
            misses = 1
        return True
    with _shops_lock:
        _update_shops(change)
    return misses


def listed_shop(npc: Npc, item: str) -> bool:
    """The item is on the list every town shop of this NPC's kind sells (knowledge.shop_lists): one
    menu read without it doesn't make this shop one that lacks it (note_miss). The gang camps'
    sellers aren't town shops - their menus were never read."""
    role = knowledge.listed_role(item)
    return (bool(role) and atlas.kind(npc[0]) != "gang" and npc in knowledge.service_npcs(role or "")
            and not knowledge.listed_lacks(npc[0], npc[1], item))


def shops_for(item: str) -> list[Npc]:
    """Where the item may be bought for arnebia: the shops the game data has seen selling it, and
    every NPC of the kind that sells it (every town's potion seller or grocer). A town shop whose
    list has it stays one until its menu didn't show it MISSES_TO_LACK times in a row (a "lacks"
    note an older bot wrote from one reading doesn't count - a Tulip City Elf that once misread
    Pharmacist Evan's menu went to Violet City for its potions for good); any other is left out
    once its menu turned out not to stock it, and one the shop lists say lacks it (Sunset City's
    Pharmacist Dani: no Large potions) never is. The nearest one is visited first (buy)."""
    name = item.strip().lower()
    seen = _shops_seen()
    out: list[Npc] = [t[:4] for t in knowledge.traders(item, "sell") if t[5] == "arnebia"]
    role = knowledge.shop_role(item)
    for npc in knowledge.service_npcs(role) if role else []:
        row = seen.get(_shop_key(npc), {})
        gone = (knowledge.listed_lacks(npc[0], npc[1], item)
                or (_written_off(row, name) if listed_shop(npc, item) else name in row.get("lacks", [])))
        if npc not in out and not gone:
            out.append(npc)
    return out


LISTED, MISSING, STUCK = "listed", "missing", "stuck"
UNCONFIRMED = "unconfirmed"     # _order: the item was chosen but the game didn't take the number


def _buy_menu(b: Bot, item: str) -> str:
    """With a shop's menu open: get to the list that names the item. LISTED when it is there;
    MISSING when the menu has no such list or the list doesn't name it; STUCK when the menu has a
    buying section that didn't open (its choice did nothing): that says nothing about the shop's
    stock, and isn't counted against it (it was, and the shop was written off)."""
    d = b.dialog()
    opened = True
    if not d.get("open") or not d.get("top") or b.find_entry(d["top"], item_pattern(item)) is None:
        # a top menu first ("buy goods", "buy", "shop")
        opened = _buy_section(b)
        d = b.dialog()
    if not d.get("open") or not d.get("top") or b.find_entry(d["top"], item_pattern(item)) is None:
        b.note_dialog(d, "looking for %s to buy" % item)
        top: dict[str, Any] | None = d.get("top") if d.get("open") else None
        if not opened and top and any(b.find_entry(top, s) is not None for s in BUY_SECTIONS):
            return STUCK
        return MISSING
    return LISTED


BUY_SECTIONS = (r"^\s*buy\b", r"\bbuy goods", r"\bshop\b", r"\bpurchase")


def _buy_section(b: Bot) -> bool:
    """Open the shop's buying list from its top menu. A choice the game left open is tried once
    more with the keys when the character's menu_keys_retry is ticked: on one player's computer
    "Purchase" left the menu as it was at every shop, though it works by hand."""
    if any(open_section(b, section) for section in BUY_SECTIONS):
        return True
    if not b.p.get("menu_keys_retry", False):
        return False
    d = b.dialog()
    top: dict[str, Any] | None = d.get("top") if d.get("open") else None
    found = next(((s, w) for s in BUY_SECTIONS if top for w in [b.find_entry(top, s)] if w is not None), None)
    if top is None or found is None:
        return False                   # the menu has no buying section at all
    section, (r, c) = found
    entry: dict[str, Any] = top["rows"][r][c] or {}
    name = (entry.get("options") or [None])[0] or entry.get("text") or entry.get("raw") or section
    b.log(_("the shop's \"{entry}\" did nothing - once more with the keys", entry=name))
    return open_section(b, section, keys=True)


def _not_on_menu(b: Bot, shop: Npc, item: str) -> None:
    """The shop's menu didn't list the item. A town shop whose list has it is noted as lacking it
    only after MISSES_TO_LACK misses in a row (one may be a misread menu, or not its own); any other
    is at once, and isn't tried for it again."""
    if listed_shop(shop, item):
        if note_miss(shop, item) < MISSES_TO_LACK:
            b.log(_("{npc}'s menu didn't show {item} - see logs\\dialogs.log; trying the next nearest shop",
                    npc=shop[1], item=item))
            return
    else:
        note_shop(shop, item, False)
    b.log(_("{npc} doesn't sell {item} - trying the next nearest shop", npc=shop[1], item=item))


def _order(b: Bot, shop: Npc, item: str, n: int) -> str:
    """With the shop's menu open: order n of item. LISTED when ordered; UNCONFIRMED when the game
    didn't take the number (the bag says whether anything came: buy() waits for it, and only a
    shop that gave nothing is followed by the next); STUCK (its menu didn't open its list) or
    MISSING (noted, _not_on_menu) when the next shop is to be tried."""
    # a potion seller's verified list: the item by its index, no walk down the list
    if menus.pick(b, menus.POTION_SHOP, name=item) is not None:
        note_shop(shop, item, True)
        return LISTED if type_number(b, n) else UNCONFIRMED
    found = _buy_menu(b, item)
    if found == STUCK:
        b.log(_("{npc}'s menu didn't open its list - trying the next nearest shop", npc=shop[1]))
        return STUCK
    if found != LISTED:
        _not_on_menu(b, shop, item)
        return MISSING
    note_shop(shop, item, True)
    return LISTED if pick(b, item_pattern(item), n) else UNCONFIRMED


def buy(b: Bot, item: str, n: int, *, stock: int | None = None, keep: int = 0) -> int:
    """Buy n of item at the nearest shop that sells it: the shops seen selling it and every one of
    the kind that should (a potion seller, a grocer), nearest by travel first. Before, only the one
    shop whose menu the game data held was ever used - a Priest farming Flaming Mountain went to
    Giant Rock City for potions every time. A shop whose menu turns out not to list it is
    remembered and the next nearest tried (BUY_TRIES). Returns how many arrived.

    keep: the arnebia the purchase must leave in the bag (the reserve; _fill passes it for the
    restock's potions). It is looked at before the walk and again at the shop, where the bag is read
    anew, and cuts the number bought down to what the arnebia above it pays for - or to none, said.
    0 (a script's own buy command, which is an order) buys as far as the arnebia goes."""
    shops = shops_for(item)
    if not shops:
        raise Stopped(_("I don't know which shop sells {item}", item=item))
    shops = in_town(b, shops)
    if not shops:
        b.log(_("no shop in {map} sells {item} - not going to another town for it",
                map=atlas.label(getattr(b, "restock_town", None) or 0), item=item), speak=True)
        return 0
    loud = stock is not None            # an explicit restock says it every time, the farm loop's once a run
    n = _before_the_walk(b, item, n, stock, keep, loud)
    if n <= 0:
        return 0
    tried: list[Npc] = []
    silent: list[Npc] = []
    for _try in range(BUY_TRIES):
        target = nearest(b, None, [s for s in shops if s not in tried])
        if target is None:
            break
        tried.append(target)
        try:
            visit(b, None, candidates=[target])
        except Stopped as e:
            if b.stop_event.is_set() or e.final:
                raise
            # a shop that doesn't answer is not a shop that doesn't sell it: not noted, next one
            b.log(_("{npc} didn't answer ({why}) - trying the next nearest shop", npc=target[1], why=e))
            silent.append(target)
            continue
        transaction = InventoryTransaction.begin(b)     # the base is read here, after the trip
        try:
            n = _at_the_shop(b, item, n, stock, keep, transaction, loud)
            if n <= 0:
                return 0
            found = _order(b, target, item, n)
            if found == STUCK:
                silent.append(target)       # like a shop that didn't answer: not noted, the next one
            if found not in (LISTED, UNCONFIRMED):
                continue
        finally:
            b.close_dialogs()
        transaction.expect(item, n)                     # the bag catches up a moment later
        after = transaction.settle(b)
        got = transaction.gained(after, item)
        if found == UNCONFIRMED and got <= 0 and not transaction.unread:
            # the number didn't go in and nothing arrived: this shop took no order, the next may
            b.log(_("{npc} took no order for {item} - trying the next nearest shop", npc=target[1], item=item))
            silent.append(target)
            continue
        b.log(_("bought {n} {item}", n=got, item=item))
        stats.moved(b, "bought", item, got)
        if keep > 0 and got > 0 and not transaction.unread:
            _check_reserve_kept(b, item, transaction.before, after, keep)
        took_in(b, item, got)         # yours, not what the run picked up (only_this_run)
        return got
    if tried and silent == tried:
        # not "no shop lists it": none of them got to say (the restock says so and goes on)
        raise Stopped(_("none of the shops that sell {item} answered", item=item))
    b.log(_("no shop near enough lists {item} - see logs\\dialogs.log", item=item), speak=True)
    return 0


def _before_the_walk(b: Bot, item: str, n: int, stock: int | None, keep: int, loud: bool) -> int:
    """How many to go and buy, looked at before the walk to a shop (0: none, no walk). Without a
    stock (the farm loop's own restock) this is the one look at the money - read again a few times
    when the game sends no bag, if a reserve is to be kept. With one, the count is made at the shop;
    only a reserve already in the way, since an earlier line of the same trip spent what was above
    it, is told before the walk (a bag that can't be read is left to the reading at the shop)."""
    if stock is None:
        if keep > 0:
            base = InventoryTransaction.begin(b)
            return _affordable_quantity(b, item, n, base.before, keep, unread=base.unread, loud=loud)
        return _affordable_quantity(b, item, n, counts(b))
    if keep > 0:
        base = InventoryTransaction.begin(b)
        if not base.unread and _affordable_quantity(b, item, 1, base.before, keep, loud=loud) <= 0:
            return 0
    return n


def _at_the_shop(b: Bot, item: str, n: int, stock: int | None, keep: int,
                 transaction: InventoryTransaction, loud: bool) -> int:
    """How many to order, with the bag as it is at the shop (the base the purchase is checked
    against): what is missing from the stock now, or - after a walk that cost a fare, or with money
    spent since the first look - n again, each cut by the money and the reserve."""
    if stock is not None:
        return _affordable_quantity(b, item, _restock_quantity(b, item, stock), transaction.before,
                                    keep, unread=transaction.unread, loud=loud)
    if keep > 0:
        return _affordable_quantity(b, item, n, transaction.before, keep, unread=transaction.unread, loud=loud)
    return n


def _affordable_quantity(b: Bot, item: str, n: int, have: dict[str, int], keep: int = 0, *,
                         unread: bool = False, loud: bool = False) -> int:
    """How many of the n asked for the arnebia in `have` pays for, keeping `keep` of it (the
    reserve). Said when it is fewer: the shop's own limit (the money) in the log, and a reserve
    that leaves none, or no way to tell, aloud - once a run for an item, every time when loud.

    With no reserve the money alone limits it. With one:
      - the bag couldn't be read (unread): none - what is above the reserve isn't known;
      - no arnebia row in a bag that was read: as without a reserve (nothing is known to be spent,
        as possible() takes it: a shop with no money to take simply takes no order);
      - less arnebia than one piece costs: none, the money's own message (not the reserve's doing);
      - else what the arnebia above the reserve pays for; an item with no known price is bought as
        asked while there is anything above the reserve (it can't be counted without a price)."""
    if n <= 0:
        return n                    # nothing to buy (no room in the bag): nothing to say about money
    if keep <= 0:
        return _by_money(b, item, n, have)
    if unread:
        b.restock_unread = True
        _say_reserve(b, item.strip().lower(),
                     _("{item} not bought: your arnebia couldn't be read, so the reserve can't be kept", item=item),
                     loud=loud)
        return 0
    money = have.get(stats.ARNEBIA)
    if money is None:
        return n
    price = knowledge.unit_price(item)
    if price and money < price:
        return _by_money(b, item, n, have)
    spare = money - keep
    fits = spare // price if price else (n if spare > 0 else 0)
    if fits >= n:
        return n
    _cut_notes(b).add(item.strip().lower())
    if fits <= 0:
        _say_reserve(b, item.strip().lower(),
                     _("{item} not bought: the arnebia reserve would be used ({money} arnebia in the bag, "
                       "{keep} kept)", item=item, money=money, keep=keep), loud=loud)
        return 0
    b.log(_("buying {n} {item}, not {want}: the rest would use the arnebia reserve ({keep} kept)",
            n=fits, item=item, want=n, keep=keep))
    return fits


def _by_money(b: Bot, item: str, n: int, have: dict[str, int]) -> int:
    """The shop's currency limit on a quantity: no more than the arnebia in the bag pays for."""
    price = knowledge.unit_price(item)
    money = have.get(stats.ARNEBIA)
    if price and money is not None and n * price > money:
        afford = money // price
        if afford <= 0:
            b.log(_("not enough arnebia for one {item}: {price} each, {money} in the bag",
                    item=item, price=price, money=money), speak=True)
            return 0
        b.log(_("buying {n} {item}, not {want}: that is what {money} arnebia pays for at {price} each",
                n=afford, item=item, want=n, money=money, price=price))
        return afford
    return n


def _check_reserve_kept(b: Bot, item: str, before: Mapping[str, int], after: Mapping[str, int], keep: int) -> None:
    """After a purchase: the price the table gave may be an old one, and the shop's a dearer one. Said
    (once a run for the item) when the bag's arnebia, which was at or above the reserve, is below it."""
    had, left = before.get(stats.ARNEBIA), after.get(stats.ARNEBIA)
    if had is not None and left is not None and had >= keep > left:
        _say_reserve(b, "cost: " + item.strip().lower(),
                     _("{item} cost more than expected: the arnebia reserve was used ({money} arnebia left, "
                       "{keep} kept)", item=item, money=left, keep=keep), loud=False)


class _Unchecked(int):
    """The 0 of a sale that was made but could not be checked (the bag could not be read): it counts
    as nothing sold, like any 0, yet the caller can tell it from a sale that did not happen."""


UNCHECKED = _Unchecked(0)


def sell(b: Bot, item: str, n: int | None=None) -> int:
    """Sell n (default: all) of item to an NPC the game has shown buying it (best price), or else
    the kind of NPC that should. UNCHECKED (0) when the sale was made but the bag could not be read
    to count it."""
    buyers = [t[:4] for t in sorted(knowledge.traders(item, "buy"),
                                    key=lambda t: (t[5] != "arnebia", -t[4]))]
    role = knowledge.buyer_role(item)
    if not buyers and role is None:
        raise Stopped(_("I don't know who buys {item}", item=item))
    have = counts(b).get(item.lower(), 0)
    if have <= 0:
        return 0
    n = have if n is None else min(n, have)
    visit(b, role, candidates=buyers or None)
    # the base is read here, after the trip: what was drunk or picked up on the way is not sold
    transaction = InventoryTransaction.begin(b)
    if not transaction.unread:
        have = transaction.before.get(item.lower(), 0)
        if have <= 0:
            b.close_dialogs()
            return 0
        n = min(n, have)
    try:
        d = b.dialog()
        if not d.get("open") or not d.get("top") or b.find_entry(d["top"], item_pattern(item)) is None:
            open_section(b, r"\bsell\b")
            d = b.dialog()
        if not d.get("open") or not d.get("top") or b.find_entry(d["top"], item_pattern(item)) is None:
            b.note_dialog(d, "looking for %s to sell" % item)
            b.log(_("{item} isn't on the buyer's list", item=item), speak=True)
            return 0
        held = row_count(b, item, d["top"])
        ask = min(n, held) if held else n
        pick(b, item_pattern(item), ask)
    finally:
        b.close_dialogs()
    # the items leave the bag a moment after the menu closes: counted at once, a sale read "sold 0",
    # its money went to the next job, and the bag trip stored what had been sold
    transaction.expect(item, -ask)
    after = transaction.settle(b)
    if transaction.unread:
        # the menu was used, so the items may well be gone: no number is made up, and the caller
        # must not store or look elsewhere for what this may already have sold
        b.log(_("could not check the sale of {item}: the bag could not be read", item=item), speak=True)
        return UNCHECKED
    sold = transaction.lost(after, item)
    if sold > 0:
        transaction.paid(b, after)     # the money comes in after the items go
    b.log(_("sold {n} {item}", n=sold, item=item))
    stats.moved(b, "sold", item, sold)
    if held is not None and held < n and sold > 0:      # the rest is on another row
        sold += sell(b, item, n - sold)
    return sold


# ---------------------------------------------------------------------------------------- the collection
# What gathering brings in, and who buys it. The buyers stand side by side in the capitals.
COLLECTION_BUYERS = {"fish": "fish_buyer", "ore": "ore_buyer", "herb": "herb_buyer"}
# A buyer's row for one kind in the bag: "101 Milkfish; Unit price 670 arnebia"
BUYER_ROW = re.compile(r"^\s*(\d+)\s+(.+?)\s*;\s*Unit price\s+(\d+)\s+arnebia", re.I)


def buyer_rows(b: Bot) -> list[tuple[int, str, int]]:
    """[(count, item, price)] of the open buyer's menu."""
    d = b.dialog()
    out: list[tuple[int, str, int]] = []
    top: dict[str, Any] = d.get("top") or {}
    rows: list[list[Any]] = top.get("rows", []) if d.get("open") else []
    for row in rows:
        for e in row:
            for t in (b.entry_texts(e) if e else []):
                m = BUYER_ROW.match(t)
                if m:
                    out.append((int(m.group(1)), m.group(2).strip(), int(m.group(3))))
    return out


def collection_left(p: dict[str, Any], rows: list[tuple[int, str, int]]) -> list[tuple[str, int]]:
    """[(item, how many to sell)] of a buyer's rows: everything it lists, but never what the player
    told the bag manager to keep, and never below the number they keep of an item."""
    out: list[tuple[str, int]] = []
    for count, item, _price in rows:
        r = bagrules.rule(p, item)
        if r["chosen"] and r["action"] == "keep":
            continue
        n = count - (r["keep"] if r["chosen"] else 0)
        if n > 0:
            out.append((item, n))
    return out


def _collection_items(bag: dict[str, int]) -> dict[str, set[str]]:
    """Known gathering items in the bag, grouped by buyer role."""
    known_buyers: dict[str, str] = {npc["name"]: npc["role"] for npc in knowledge.data().get("npcs", [])
                                     if npc.get("role") in COLLECTION_BUYERS.values()}
    groups: dict[str, set[str]] = {}
    for item, count in bag.items():
        if count <= 0 or not item:
            continue
        role = knowledge.buyer_role(item)
        roles = {role} if role and role in COLLECTION_BUYERS.values() else {
            known_buyers[name] for _, name, *_ in knowledge.traders(item, "buy") if name in known_buyers}
        for buyer in roles:
            groups.setdefault(buyer, set()).add(item)
    return groups


def _collection_kinds(b: Bot) -> tuple[str, ...]:
    """The buyers a sale asked for with no kind (Tools, a trigger, a script's bare sell_collection) goes to:
    the character's own gathering kind's first (its buyer takes what the data doesn't know yet), then
    every other kind of goods the bag holds and the bag manager doesn't keep - bought at the market or
    got any other way, a fisher's ore is sold too (it stayed in the bag). No profession: those goods'."""
    from . import gathering

    skill, _rank = gathering.read_skill(b)
    bag = counts(b)
    roles = {role for role, items in _collection_items(bag).items()
             if collection_left(b.p, [(bag.get(item, 0), item, 0) for item in sorted(items)])}
    own = (gathering.kind_of(skill),) if skill else ()
    return (*own, *(kind for kind, role in COLLECTION_BUYERS.items() if role in roles and kind not in own))


def _sell_to_collection_buyer(b: Bot, role: str, candidates: Sequence[Npc],
                              required: set[str] | None = None, run_only: bool = False) -> InventoryTransaction:
    attempted: set[str] = set()
    npc = visit(b, role, candidates=candidates)
    transaction = InventoryTransaction.begin(b)     # the base is read here, after the trip: the
    if not b.wait_dialog(3.0):                      # arnebia of fights on the way is not the sale's
        if required is not None:
            raise Stopped(_("couldn't open the collection buyer's list"))
        return transaction
    for _round in range(60):
        rows = buyer_rows(b)
        if not rows and attempted:
            # A sale can close the menu or leave a message. Reopen this buyer where we stand.
            b.close_dialogs()
            if not b.talk(npc) or not b.wait_dialog(3.0):
                break
            rows = buyer_rows(b)
        saleable = collection_left(b.p, rows)
        if run_only:
            saleable, held, readable = cut_to_run(b, saleable)
            kept_in_bag(b, held)
            if not readable:
                bag_unread_note(b)       # (what the player chose a rule for is still in saleable, whole)
        if required is not None:
            required.update(item.lower() for item, _n in saleable)
        todo = [(item, n) for item, n in saleable if item.lower() not in attempted]
        if not todo:
            break
        item, n = todo[0]
        if not pick(b, r"^\s*\d+\s+" + re.escape(item) + r"\s*;\s*Unit price", n):
            b.log(_("the {role} didn't take {item}", role=role.replace("_", " "), item=item))
            break
        attempted.add(item.lower())
        transaction.expect(item, -n)
    return transaction


def _collection_remaining(b: Bot, bag: dict[str, int], items: set[str],
                          run_only: bool = False) -> list[tuple[str, int]]:
    left = collection_left(b.p, [(bag.get(item, 0), item, 0) for item in sorted(items)])
    return cut_to_run(b, left)[0] if run_only else left


def _is_known_noncollection(item: str, known_goods: set[str]) -> bool:
    """True when item is not a recognized collection good and catalog data confirms non-collection."""
    key = item.strip().lower()
    if key in known_goods:
        return False
    if knowledge.is_noncollection(key):
        return True
    return knowledge.item(key) is not None and bool(bagrules.SUPPLY.search(key))


def _collection_sale(b: Bot, kind: str, candidates: Sequence[Npc],
                     required: set[str] | None, run_only: bool = False) -> tuple[int, list[tuple[str, int]]]:
    try:
        transaction = _sell_to_collection_buyer(b, COLLECTION_BUYERS[kind], candidates, required, run_only)
    finally:
        b.close_dialogs()
    after = transaction.settle(b) if transaction.expected else transaction.before
    moved = transaction.removed(after)
    if moved:
        after = transaction.paid(b, after)      # the money comes in after the items go
    got = max(0, after.get("arnebia", 0) - transaction.before.get("arnebia", 0)) if moved else 0
    for item, n in moved:
        b.log(_("sold {n} {item}", n=n, item=item))
        stats.moved(b, "sold", item, n)
    if moved:
        b.log(_("sold the {kind} for {n} arnebia", kind=_collection_word(kind), n=got), speak=True)
    if required is None:
        return got, []
    remaining = _collection_remaining(b, counts(b), required, run_only)
    if remaining and not moved:
        raise Stopped(_("gathering items remain unsold: {items}", items=", ".join(f"{n} {item}" for item, n in remaining)))
    return got, remaining


def sell_collection(b: Bot, kinds: tuple[str, ...] | None = None, *, require_empty: bool = False,
                    run_only: bool = False) -> int:
    """Sell the specified collection, or with no kind every kind in the bag (_collection_kinds: the
    character's own gathering kind's buyer first, then the other goods' buyers).

    run_only (gathering's own sales): only what the run picked up, as far as only_this_run says
    (cut_to_run) - an item you never set a rule for that was in the bag when the run began stays in
    it. A sale you ask for yourself (Tools, a trigger list, a script, Buy collection) is the bag as
    it is.

    The buyer lists the qualifying bag rows. Apply the bag manager's keep rules and count the
    arnebia received for verified sales. When a gathering trip requires a clear bag, skip confirmed
    non-collection items and only expand to all collection buyers when unclassified items remain.
    """
    selected = _collection_kinds(b) if kinds is None else kinds
    groups: dict[str, set[str]] = {}
    if require_empty:
        bag = counts(b)
        candidates_in_bag = _collection_remaining(b, bag, set(bag) - {"arnebia", "gold coin"}, run_only)
        if not candidates_in_bag:
            return 0
        groups = _collection_items(bag)
        known_goods: set[str] = {name.strip().lower() for items in groups.values() for name in items}
        remaining_items = [item for item, _count in candidates_in_bag]
        if all(_is_known_noncollection(item, known_goods) for item in remaining_items):
            return 0
        has_unknown = any(
            item.strip().lower() not in known_goods and not _is_known_noncollection(item, known_goods)
            for item in remaining_items
        )
        ordered = dict.fromkeys((*selected, *COLLECTION_BUYERS))
        if has_unknown:
            selected = tuple(ordered)
        else:
            selected = tuple(kind for kind in ordered if COLLECTION_BUYERS[kind] in groups)
    earned = 0
    for kind in selected:
        role = COLLECTION_BUYERS[kind]
        candidates = knowledge.service_npcs(role)
        if not candidates:
            message = _("I don't know where a {role} is", role=role.replace("_", " "))
            if require_empty:
                raise Stopped(message)
            b.log(message)
            continue
        required = groups.get(role, set()) if require_empty else None
        for _attempt in range(60):
            if require_empty:
                b.check()
            got, remaining = _collection_sale(b, kind, candidates, required, run_only)
            earned += got
            if not remaining:
                break
        else:
            raise Stopped(_("some gathering items are still unsold"))
    return earned


def _collection_word(kind: str):
    return {"fish": _("fish"), "ore": _("ore"), "herb": _("herbs")}[kind]


# ---------------------------------------------------------------------------------------- restock
Need = tuple[dict[str, Any], int, int]     # (restock rule, in the bag, wanted)


RESTOCK_RETRY = 1800.0   # seconds before a restock that got nothing is tried again (or sooner: more arnebia)


# --------------------------------------------------------------------------- the arnebia reserve
def arnebia_reserve(b: Bot) -> int:
    """The arnebia the player keeps: the profile's gem_keep_arnebia (20 000 unless set), the one
    number the tools, the gang donation and the supply restock all read; never below 0. Read each
    time, not remembered: a run's own override (the transfer's) is seen as it is. A value that is no
    number (text, a flag, infinity) is the default, never an error in the farm loop."""
    default = int(settings.PROFILE_DEFAULTS["gem_keep_arnebia"])
    raw: Any = getattr(b, "p", {}).get("gem_keep_arnebia", default)
    if isinstance(raw, bool):
        return default
    try:
        return max(0, int(raw))
    except (TypeError, ValueError, OverflowError):
        return default


def reserve_covers(item: str) -> bool:
    """Whether the restock's shop purchases of this item stay within the reserve. Potions only: the
    reserve limits what the bot buys of them; food, toolboxes, pliers and the Hearthstone are bought
    as before. This is the one place that says it."""
    return "potion" in (item or "").lower()


def reserve_for(b: Bot, item: str) -> int:
    """The arnebia a restock purchase of this item must leave in the bag (0: no limit)."""
    return arnebia_reserve(b) if reserve_covers(item) else 0


def _reserve_short(money: int | None, price: int, keep: int) -> bool:
    """The bag has the arnebia for one piece, and the reserve is all that stands in the way."""
    return keep > 0 and money is not None and money >= price and money - keep < price


HINT_KEY = "(where the reserve is set)"      # in _told(), beside the items: said once a run


class ReserveWhy(str):
    """possible()'s reason when the arnebia reserve is the only thing against buying: a string,
    which also tells the restock (once-a-run alerts, one line for several items) and the potion
    watch what it is, with the bag's arnebia and the reserve it was worked out from."""
    money: int
    keep: int


class UnreadWhy(str):
    """possible()'s reason when the game sent no bag and the only way to the item is a shop that must
    keep the reserve: the arnebia above it can't be known, so no trip is made for the shop. A string, which
    also tells the potion watch that this is no reason to stop: a bag that wasn't sent says nothing of
    whether potions can be bought."""


def _told(b: Bot) -> set[str]:
    """What the reserve has been said about this run (an item, or the hint)."""
    told: set[str] | None = getattr(b, "reserve_told", None)
    if told is None:
        told = set()
        b.reserve_told = told
    return told


def _cut_notes(b: Bot) -> set[str]:
    """The items whose purchase the reserve cut down or refused in the restock under way."""
    cut: set[str] | None = getattr(b, "restock_cut", None)
    if cut is None:
        cut = set()
        b.restock_cut = cut
    return cut


def _say_reserve(b: Bot, key: str, text: str, *, loud: bool) -> None:
    """A line about the reserve: always in the log, aloud the first time this run for that key and
    every time when loud (an explicit restock: the player asked and wants to hear). The first line
    said aloud is followed by where the reserve is set - the notice a player gets after the update
    gave the reserve a job it didn't have, and a change made now only counts from the next run."""
    told = _told(b)
    speak = loud or key not in told
    told.add(key)
    b.log(text, speak=speak)
    if speak:
        say_reserve_hint(b)


def say_reserve_hint(b: Bot) -> None:
    """Where the reserve is set, told once a run."""
    told = _told(b)
    if HINT_KEY not in told:
        told.add(HINT_KEY)
        b.log(_("the arnebia reserve is set in Bag and supplies, on the Supplies page; a change counts from the next run"),
              speak=True)


def needs(b: Bot, rules: Sequence[dict[str, Any]] | None, start: bool = False) -> list[Need]:
    """[(rule, have, want)] for every rule that should be topped up now. A rule triggers once the
    item is down to its min ("refill when fewer than": 30 means 30 or fewer); its stock ("fill up
    to") is only how far a trip fills it. With start (an explicit restock, or a trip happening
    anyway) anything below its stock is topped up too - never a reason to leave on its own: 199 of
    200 above a min of 30 is no trip."""
    c = counts(b)
    out: list[Need] = []
    for r in rules or []:
        item = (r.get("item") or "").strip()
        if not item or not r.get("on", True):
            continue
        have = c.get(item.lower(), 0)
        stock = int(r.get("stock") or 0)
        low = int(r.get("min") or 0)
        if (low > 0 and have <= low or start) and have < stock:
            out.append((r, have, stock))
    return out


def _sources(r: dict[str, Any]) -> tuple[bool, bool]:
    """(from the storehouse?, from a shop?) for a rule."""
    source = bagrules.supply_rule(r)
    return source in ("both", "storage"), source in ("both", "buy")


class _Ways(NamedTuple):
    """How a restock rule could be met right now: which sources it names, and whether each can give."""
    store: bool         # the rule names the storehouse
    shop: bool          # the rule names a shop
    from_store: bool    # the storehouse may have some
    sold: bool          # a shop sells it
    from_shop: bool     # ... and the arnebia above the reserve pays for one piece
    money: int | None   # the bag's arnebia (None: no arnebia row)
    price: int          # of one piece, 1 when no price is known
    keep: int           # the reserve that applies to this item (0: none)


def _ways(b: Bot, r: dict[str, Any], retry: bool, money: int | None, unread: bool = False) -> _Ways:
    """unread: the game sent no bag, so `money` is None for want of a reading, not for want of a row."""
    item = r["item"].strip().lower()
    store, shop = _sources(r)
    lacks: set[str] = getattr(b, "storehouse_lacks", set())
    from_store = store and (retry or item not in lacks)
    price = knowledge.unit_price(item) or 1
    # no shop sells it (a grocer has no food or teleport stones): no trip for it, said once
    sold = shop and bool(shops_for(r["item"]))
    keep = reserve_for(b, item) if shop else 0
    # with a reserve to keep, an unread bag leaves what is above it unknown: no trip for the shop alone
    from_shop = sold and not (keep > 0 and unread) and (money is None or money - keep >= price)
    return _Ways(store, shop, from_store, sold, from_shop, money, price, keep)


def possible(b: Bot, r: dict[str, Any], why: list[str], *, retry: bool = False) -> bool:
    """Whether a trip could get any of this rule's item: the storehouse isn't known to be out of it,
    or there is arnebia to buy it (above the reserve, for a potion); and a trip that got none of it
    lately (RESTOCK_RETRY) isn't made again before more arnebia has come in. Why not goes into why;
    it is a ReserveWhy when the reserve alone is what stops a purchase, an UnreadWhy when it is the
    game having sent no bag (so no trip for a shop that has to keep the reserve; it is read again at the
    next look, and not a trip that got none)."""
    item = r["item"].strip().lower()
    money = counts(b).get(stats.ARNEBIA)    # None: the bag shows no arnebia row - not known to be broke
    unread = bool(getattr(b, "bag_unread", False))     # ... or no bag at all (counts() then is {})
    failed: dict[str, tuple[float, int]] = getattr(b, "restock_failed", {})
    last = failed.get(item)
    now = clock_for(b).time()
    if not retry and last is not None and now - last[0] < RESTOCK_RETRY and (money or 0) <= last[1]:
        why.append(_("the last trip for {item} got none, and nothing has changed since", item=r["item"]))
        return False
    w = _ways(b, r, retry, money, unread)
    if w.from_store or w.from_shop:
        return True
    if w.shop and not w.sold:
        why.append(_("no shop sells {item}", item=r["item"]) if not w.store
                   else _("the storehouse has no {item}, and no shop sells it", item=r["item"]))
    elif w.store and not w.shop:
        why.append(_("the storehouse has no {item}", item=r["item"]))
    elif w.shop and w.keep > 0 and unread:
        why.append(UnreadWhy(_("your arnebia couldn't be read, so the reserve can't be kept")))
    elif w.shop and money is not None and 0 < money < w.price:
        why.append(_("not enough arnebia to buy {item}: {price} each, {money} in the bag",
                     item=r["item"], price=w.price, money=money))
    elif w.shop and money is not None and money <= 0:
        why.append(_("no arnebia to buy {item}", item=r["item"]))
    elif _reserve_short(money, w.price, w.keep):
        reason = ReserveWhy(_("the arnebia reserve would be used ({money} arnebia in the bag, {keep} kept, {price} each)",
                              money=money, keep=w.keep, price=w.price))
        reason.money, reason.keep = money or 0, w.keep
        why.append(reason)
    else:
        why.append(_("the storehouse has no {item} and there is no arnebia to buy it", item=r["item"]))
    return False


def _potion_rules(b: Bot, kind: str) -> list[dict[str, Any]]:
    """The ticked rows that refill (not "just tell me") this kind of potion ("hp", "mp"), set to be
    triggered. With a potion named in the profile, only its own rows: no other is drunk in its place."""
    rules: list[dict[str, Any]] = b.p.get("restock") or []
    want = str(b.p.get(kind + "_potion") or "auto").strip().lower()
    return [r for r in rules if potion_kind(str(r.get("item") or "")) == kind and r.get("on", True)
            and (want == "auto" or str(r.get("item") or "").strip().lower() == want)
            and bagrules.supply_rule(r) != "tell" and int(r.get("min") or 0) > 0 and int(r.get("stock") or 0) > 0]


def brings_potions(b: Bot, kind: str) -> bool:
    """Whether restocking can still bring potions of that kind ("hp", "mp"): a ticked row that
    refills (not "just tell me"), set to be triggered, and one a trip could get something for - with
    a potion named in the profile, its own rows alone. A bag the game didn't send says nothing of
    that: it is not a reason to count the potions as out."""
    for r in _potion_rules(b, kind):
        why: list[str] = []
        if possible(b, r, why) or (why and isinstance(why[0], UnreadWhy)):
            return True
    return False


def reserve_blocks(b: Bot, kind: str) -> bool:
    """Whether the arnebia reserve is what keeps a row of that kind of potion from being refilled: a
    row whose shop is its only way (the storehouse has none), with the arnebia for a piece in the
    bag but not above the reserve. Looked at apart from the "last trip got none" guard, which is
    only the consequence of such a refusal."""
    rules = _potion_rules(b, kind)
    if not rules:
        return False
    money = counts(b).get(stats.ARNEBIA)
    for r in rules:
        w = _ways(b, r, False, money)
        if w.shop and w.sold and not w.from_store and _reserve_short(money, w.price, w.keep):
            return True
    return False


def restock_town(b: Bot, todo: Sequence[Need], *, back_to: Place | None = None) -> int | None:
    """The one town (a map) a restock trip goes to: the nearest that has what the trip needs - a
    storehouse for the rules that take from it, a shop of the right kind for those that buy -
    preferring one with all of it. Count the way back as well when a return map is given. The town
    we are in first, whatever else is near. None when no town has any of it."""
    want_store = any(_sources(r)[0] for r, _h, _w in todo)
    shop_items = [r["item"] for r, _h, _w in todo if _sources(r)[1]]
    towns: dict[int, list[Npc]] = {}
    for npc in (knowledge.service_npcs("storehouse") if want_store else []):
        towns.setdefault(npc[0], []).append(npc)
    for item in shop_items:
        for npc in shops_for(item):
            towns.setdefault(npc[0], []).append(npc)
    if not towns:
        return None

    def covers(mid: int) -> int:
        here = towns[mid]
        store = want_store and any(n in knowledge.service_npcs("storehouse") for n in here)
        shops = sum(1 for item in shop_items if any(n in here for n in shops_for(item)))
        return int(store) + shops

    best = max(covers(m) for m in towns)
    full = [m for m in towns if covers(m) == best]
    here = b.map_id()
    if here in full:
        return here
    near = nearest(b, None, [npc for m in full for npc in towns[m]], back_to=back_to)
    return near[0] if near else None


def restock_now(b: Bot) -> bool:
    """The explicit Tools, trigger and script job, protected by the bot's restock guard."""
    return b.restock_now(start=True)


def restock(b: Bot, rules: list[dict[str, Any]], start: bool = False) -> bool:
    """Top up every rule that needs it: storehouse first (free), then the shop, all in one town
    (restock_town) - never on to another town. A rule that can't be met (no arnebia, the
    storehouse out of it, a trip that got none, the arnebia above the reserve not paying for a
    potion, the game having sent no bag to tell it from) makes no trip, and says why once. When a
    reserve applies to a row, the rows under their minimum come first: they share what it leaves.
    True if a trip was made."""
    todo = needs(b, rules, start)
    told: set[str] = getattr(b, "supply_told", set())
    b.supply_told = told
    # "just tell me" rules never make a trip: say it once, then leave them
    for r, have, _w in todo:
        if bagrules.supply_rule(r) == "tell" and r["item"] not in told:
            told.add(r["item"])
            b.log(_("low on {item}: {have} left", item=r["item"], have=have), speak=True)
    todo = [t for t in todo if bagrules.supply_rule(t[0]) != "tell"]
    skipped: set[str] = getattr(b, "restock_skipped", set())
    b.restock_skipped = skipped
    able: list[Need] = []
    held: list[tuple[Need, ReserveWhy]] = []        # the lines only the arnebia reserve keeps from a trip
    for t in todo:
        why: list[str] = []
        if possible(b, t[0], why, retry=start):
            able.append(t)
            skipped.discard(t[0]["item"])
        elif start or t[0]["item"] not in skipped:
            skipped.add(t[0]["item"])
            if why and isinstance(why[0], ReserveWhy):
                held.append((t, why[0]))
            else:
                b.log(_("not restocking {item}: {why}", item=t[0]["item"], why=why[0] if why else "?"), speak=True)
    _say_held(b, held, start)
    if not able:
        if start:
            message = (_("Restock now: no supplies could be restocked.") if todo
                       else _("Restock now: nothing to restock; no supplies need purchasing or withdrawal."))
            b.log(message, speak=True)
        return False
    # once we're going anyway, top up everything that's short (and can be had)
    todo = [t for t in needs(b, rules, True) if bagrules.supply_rule(t[0]) != "tell" and possible(b, t[0], [], retry=start)]
    if any(_sources(r)[1] and reserve_for(b, r["item"]) > 0 for r, _h, _w in todo):
        todo = _urgent_first(todo)          # only where a reserve is shared: with none the list's order is the player's
    farm = getattr(b, "farming_on", None)
    back_to = (farm, None) if not start and farm is not None else None
    where = restock_town(b, todo, back_to=back_to)
    what = ", ".join("%s %d/%d" % (r["item"], h, w) for r, h, w in todo)
    if where is None:
        # no town found from here by the data: the errands look for their NPCs themselves
        b.log(_("restocking: {what}", what=what), speak=True)
    else:
        b.log(_("restocking in {map}: {what}", map=atlas.label(where), what=what), speak=True)
    b.restock_town = where
    _cut_notes(b).clear()
    try:
        for r, _have, want in todo:
            _top_up(b, r, want, start)
    finally:
        b.restock_town = None
        b.restock_unread = False
    still = [(r["item"], h) for r, h, _w in needs(b, rules, start)
             if not start or bagrules.supply_rule(r) != "tell"]
    if still:
        _say_still_short(b, still)
    elif start:
        b.log(_("Restock now: supplies are at their configured targets."), speak=True)
    return True


def _top_up(b: Bot, r: dict[str, Any], want: int, start: bool) -> None:
    """One row of a restock trip: fill it, and note a trip that got none (possible() then leaves the
    row alone until more arnebia comes in, or RESTOCK_RETRY has passed)."""
    b.restock_unread = False
    item = r["item"].strip().lower()
    # a shop or storehouse that doesn't answer skips the item, never the run: the farm
    # loop's own restock (start=False) used to end the whole run on one silent NPC
    if start:
        got = _try_trip(b, N_("couldn't restock {item}: {why}"), r["item"],
                        lambda: _fill(b, r, want - counts(b).get(item, 0), stock=want)) or 0
    else:
        # counted again now: an earlier line of the same item may have filled it already
        got = _try_trip(b, N_("couldn't restock {item}: {why}"), r["item"],
                        lambda: _fill(b, r, want - counts(b).get(item, 0))) or 0
    if got <= 0 and counts(b).get(item, 0) <= int(r.get("min") or 0):
        # a bag the game didn't send is no trip that was of no use: it is tried again at once
        if not b.restock_unread:
            b.__dict__.setdefault("restock_failed", {})[item] = (clock_for(b).time(),
                                                                 counts(b).get(stats.ARNEBIA) or 0)
    elif got > 0:
        getattr(b, "restock_failed", {}).pop(item, None)


def _say_still_short(b: Bot, still: Sequence[tuple[str, int]]) -> None:
    """What is still short after the trip, aloud - with the cause when the reserve cut a purchase
    short (the line that follows a reduced purchase is the one a player hears)."""
    what = ", ".join("%s %d" % s for s in still)
    if any(item.strip().lower() in _cut_notes(b) for item, _h in still):
        b.log(_("still short after restocking: {what} (the arnebia reserve limited the purchase)", what=what),
              speak=True)
    else:
        b.log(_("still short after restocking: {what}", what=what), speak=True)


def _urgent_first(todo: list[Need]) -> list[Need]:
    """The rows already at or under their minimum before the ones only being topped up. They share
    the arnebia above the reserve (and, short of money, all of it), and the list's own order let a
    cheap top-up - a pet's potion, a roll - spend what the potion about to run out needed."""
    def topping_up(t: Need) -> bool:
        low = int(t[0].get("min") or 0)
        return not (low > 0 and t[1] <= low)
    return sorted(todo, key=topping_up)          # stable: the list's order within each group


def _say_held(b: Bot, held: Sequence[tuple[Need, ReserveWhy]], start: bool) -> None:
    """The lines the arnebia reserve keeps from a trip. Each is written to the log; aloud, the first
    time this run for that item (every time for an explicit restock). Several at once are one
    spoken line: a Restock now with six potion rows told the same cause six times. Two rows of one
    potion (a hand-edited profile can have them) are one item: named once, whatever its spelling."""
    if not held:
        return
    told = _told(b)
    items: dict[str, tuple[str, ReserveWhy]] = {}       # lower-case name -> (name as written, why): the first row's
    for t, why in held:
        items.setdefault(t[0]["item"].strip().lower(), (t[0]["item"], why))
    loud = [name for key, (name, _why) in items.items() if start or key not in told]
    told.update(items)
    for name, why in items.values():
        b.log(_("not restocking {item}: {why}", item=name, why=why), speak=len(loud) == 1 and name in loud)
    if len(loud) > 1:
        first = next(iter(items.values()))[1]
        b.log(_("not restocking {items}: the arnebia reserve would be used ({money} arnebia in the bag, {keep} kept)",
                items=", ".join(loud), money=first.money, keep=first.keep), speak=True)
    if loud:
        say_reserve_hint(b)


def _restock_quantity(b: Bot, item: str, stock: int) -> int:
    """Recount at the service and cap the top-up by the game's known bag load and learned weight."""
    sheet: dict[str, Any] = b.me().get("sheet") or {}
    if getattr(b, "agent_sheet", False):
        fresh = b.ask_sheet(force=True)
        if isinstance(fresh, dict):
            sheet = fresh
    missing = max(0, stock - counts(b).get(item.strip().lower(), 0))
    maximum, load = sheet.get("maxload"), sheet.get("load")
    if maximum is not None and maximum > 0 and load is not None:
        room = max(0, maximum - load)
        weight = bagrules.weights().get(item.strip().lower())
        if room <= 0 or weight and weight > 0:
            fits = int(room / weight) if weight and weight > 0 else 0
            if fits < missing:
                b.log(_("bag capacity allows {n} more {item}", n=fits, item=item), speak=True)
            missing = min(missing, fits)
    return missing


def _fill(b: Bot, r: dict[str, Any], missing: int, *, stock: int | None = None) -> int:
    """Withdraw, then buy what is still missing, as the rule's source allows. How many came in."""
    if missing <= 0:
        return 0
    store, shop = _sources(r)
    item = r["item"].strip() if stock is not None else r["item"]
    got = 0
    options: dict[str, int] = {"stock": stock} if stock is not None else {}
    if store:
        # Normal and restricted items can occupy separate storage rows. One
        # withdrawal takes only one row; reopen the list before resorting to a shop.
        while missing > 0:
            # a storehouse that doesn't answer leaves the item to the shop
            taken = _try_trip(b, N_("couldn't take {item} out of the storehouse: {why}"), item,
                              lambda missing=missing: withdraw(b, item, missing, **options))
            if taken is None:
                break
            got += taken
            remaining = (max(0, stock - counts(b).get(item.lower(), 0)) if stock is not None
                         else max(0, missing - taken))
            progressed = taken > 0 and remaining < missing
            missing = remaining
            if not progressed:
                break
    if stock is not None:
        missing = max(0, stock - counts(b).get(item.lower(), 0))
    if missing > 0 and shop and (shops_for(item) or not store):
        # from the storehouse and the shop, but no shop sells it: what the storehouse had is all
        # (possible() said so); buying alone still says it doesn't know a shop (Stopped)
        keep = reserve_for(b, item)         # a potion bought here leaves the reserve in the bag
        got += buy(b, item, missing, **options, **({"keep": keep} if keep > 0 else {})) or 0
    return got


# ---------------------------------------------------------------------------------------- shards
def shard_catalog() -> tuple[dict[str, dict[str, Any]], dict[str, list[float]]]:
    """{shard name: {"price", "makes"}} and {map: [x, y]} of the Shard Markets (data/shards.json,
    built from the market's own menus)."""
    try:
        with open(os.path.join(paths.DATA, "shards.json"), encoding="utf-8") as f:
            d: dict[str, Any] = json.load(f)
        return d.get("shards", {}), d.get("markets", {})
    except (OSError, ValueError):
        return {}, {}


def market_candidates(markets: dict[str, list[float]]) -> list[Npc]:
    """(map, name, x, y) for each Shard Market, under the name the game uses there now: the survey
    found the "Shard Marketplace" renamed "Shard Broker" in every city (2026-10-11), and talk()
    finds an NPC by its exact name.

    Every city's market, not only those in shards.json: that file holds the cities whose market
    menu was read (its prices), and leaving the others out sent a character in Mario Basin or
    Holy Blood City to sell shards in another city past their own market."""
    out: list[Npc] = []
    npcs: list[dict[str, Any]] = knowledge.data().get("npcs", [])

    def surveyed(n: dict[str, Any]) -> bool:
        return any(str(src).startswith("survey") for src in n.get("sources", []))

    for m, xy in markets.items():
        here = [n for n in npcs if n.get("map") == int(m) and n.get("role") == "shard_market" and surveyed(n)]
        best = min(here, key=lambda n: abs(n["x"] - xy[0]) + abs(n["y"] - xy[1]), default=None)
        out.append((int(m), best["name"] if best else "Shard Broker", xy[0], xy[1]))
    seen = {npc[0] for npc in out}
    for mid, name, x, y in knowledge.service_npcs("shard_market"):
        if mid in seen or atlas.kind(mid) == "gang":
            continue
        seen.add(mid)
        known = next((n for n in npcs if n.get("map") == mid and n.get("name") == name), None)
        out.append((mid, name if known is not None and surveyed(known) else "Shard Broker", x, y))
    return out


TRADE_MOST = 2000      # the Shard Market's "how many" box takes at most this many at a time
MARKET_OPEN = 0.3      # a broker's fixed market list follows their conversation promptly


def market_lists(b: Bot, name: str, wait: float = 0.0) -> bool:
    """The Shard Market's list is open and has the shard: by the verified layout when the agent
    reads it (agent 53), else by the entries' text. `wait` gives the completed previous trade a
    moment to show the market after opening a conversation."""
    if menus.find(b, menus.SHARD_MARKET, name=name, wait=wait) is not None:
        return True
    d = b.dialog()
    return bool(d["open"] and d.get("top") and b.find_entry(d["top"], item_pattern(name)) is not None)


def shard_trade(b: Bot, name: str, action: str, n: int,
                reopen: Callable[[], bool] | None = None) -> int:
    """With the Shard Market's list open: buy or sell n of a shard, in steps the "how many" box
    takes (TRADE_MOST); the list opens again after each. Each step goes by the verified index when
    the agent can (the shard's row, then the buy or sell row of that same shard's id), else by the
    entries' text as before. A step that began by index never goes on by text: a buy/sell menu
    that isn't the one for the shard just chosen is left unanswered, so the wrong shard is never
    bought or sold. Returns how many were asked for in the steps taken."""
    done = 0
    while done < n:
        # A completed sale closes the broker in the real client. Reopen the fixed market before
        # another 2,000-item batch instead of waiting for a list that cannot return by itself.
        if done and reopen is not None and not reopen():
            break
        step = min(n - done, TRADE_MOST)
        # The agent's one-command sale sells only: a buy always goes the menu way below.
        item_id = menus.item_id(b, menus.SHARD_MARKET, name) if action == "sell" else None
        if item_id is not None:
            sold = menus.shard_sell(b, item_id, step)
            if sold == menus.SOLD:
                done += step
                continue
            if sold == menus.UNSURE:
                done += step          # the bag check afterwards says what really went
                if done < n:          # ... and nothing more is tried before it has: said, not silent
                    b.log(_("the Shard Market's sale of {item} wasn't confirmed - the other {n} aren't tried "
                            "now, the bag check will say what went", item=name, n=n - done), speak=True)
                break
        # Each choice is direct (the agent verifies the fixed market's item id and row), so do
        # not pause after it.  The next direct choice waits for the game's real next menu instead.
        listed = menus.pick(b, menus.SHARD_MARKET, name=name, settle=False)
        if listed is not None:
            if menus.pick(b, menus.SHARD_TRADE, item_id=int(listed["id"]), action=action, wait=3.0,
                          then_text=False, settle=False) is None:
                b.log(_("the Shard Market's buy and sell menu for {item} didn't come up as expected - "
                        "nothing chosen there, see logs\\dialogs.log", item=name), speak=True)
                b.close_dialogs()
                break
            if not type_number(b, step):
                break
        else:
            if b.choose(item_pattern(name)) is None or not b.wait_dialog(3.0):
                break
            if not pick(b, r"\b%s\b" % action, step):
                break
        done += step
    return done


def _sell_shard_batch(b: Bot, todo: list[tuple[str, int]], open_market: Callable[[str], bool]) -> str:
    """Hand one verified plan to the agent in a single command (menus.SENT, NOT_SENT, or UNSURE
    when the sending stopped part way). Sent is not proof that the server sold it all: the caller
    reads the bag afterwards and sells only what is left."""
    if not open_market(todo[0][0]):
        return menus.NOT_SENT
    ids = menus.market_item_ids(b, [name for name, _n in todo])
    if ids is None:
        return menus.NOT_SENT
    plan = [(item_id, min(remaining, TRADE_MOST))
            for item_id, (_name, count) in zip(ids, todo)
            for remaining in range(count, 0, -TRADE_MOST)]
    return menus.shard_sell_direct_all(b, plan)


def _left_to_sell(todo: list[tuple[str, int]], before: dict[str, int], now: dict[str, int]) -> list[tuple[str, int]]:
    """What of the plan the bag says is still unsold: never more than was meant to go, so a keep
    rule ("sell N, keep the rest") holds even when part of a batch went through."""
    left: list[tuple[str, int]] = []
    for name, n in todo:
        gone = max(0, before.get(name.lower(), 0) - now.get(name.lower(), 0))
        if n - gone > 0:
            left.append((name, n - gone))
    return left


def _sell_shard_steps(b: Bot, todo: list[tuple[str, int]], open_market: Callable[[str], bool]) -> None:
    """The per-shard path: for an older agent, and for whatever a batch left unsold."""
    for name, n in todo:
        if not open_market(name):
            b.log(_("the Shard Market didn't list {item}", item=name))
            continue
        shard_trade(b, name, "sell", n, reopen=lambda name=name: open_market(name))
    b.close_dialogs()


def _reach_market(b: Bot, candidates: Sequence[Npc], transaction: InventoryTransaction, first: bool) -> str:
    """Go to the Shard Market. The first time (no sale made yet) the bag is read again once there:
    shards drunk, used or picked up on the way are not part of the sale."""
    broker = visit(b, None, candidates=candidates)
    if first:
        transaction.rebase(b)
    return broker


def sell_shards(b: Bot, names: Iterable[str], at_most: dict[str, int] | None = None) -> int:
    """Sell shards of the given types at the nearest Shard Market (live menu, seen in our logs:
    talk -> a row per shard "<name> | Unit price N arnebia" -> "buy" / "sell" -> "Please enter the
    quantity to sell, up to 2000"). at_most: {lower-cased name: how many} - the bag rule's "sell N,
    keep the rest". Returns how many kinds were sold."""
    _s, markets = shard_catalog()
    transaction = InventoryTransaction.begin(b)
    have = transaction.before
    todo: list[tuple[str, int]] = []
    for n in names:
        in_bag = have.get(n.lower(), 0)
        if in_bag > 0:
            todo.append((n, min(in_bag, (at_most or {}).get(n.lower(), in_bag))))
    if not todo:
        return 0
    if not markets:
        b.log(_("I don't know where a Shard Market is"), speak=True)
        return 0
    candidates = market_candidates(markets)
    broker: str | None = None
    opened = 0              # times open_market was asked: the first is before any sale

    def open_market(name: str) -> bool:
        """Open the broker's fixed market only when it is not already on screen."""
        nonlocal broker, opened
        opened += 1
        # With a current agent the pick that follows checks the whole list itself, so the screen's
        # own text is enough here (no extra `menu` read) - but it must list the shard: a popup left
        # on screen is not the market and would stop every sale.
        if menus.can_pick(b):
            d = b.dialog()
            if d.get("open") and d.get("top") and b.find_entry(d["top"], item_pattern(name)) is not None:
                return True
        elif market_lists(b, name):
            return True
        b.close_dialogs()
        if broker is None:
            broker = _reach_market(b, candidates, transaction, opened == 1)
        elif not b.talk(broker):
            return False
        return market_lists(b, name, MARKET_OPEN)

    # A whole market plan in one agent command is fastest. The bag then says what really went,
    # and only that which is still unsold goes the step-by-step way.
    left = todo
    if _sell_shard_batch(b, todo, open_market) != menus.NOT_SENT:      # (UNSURE: the bag says how far it got)
        for name, n in todo:
            transaction.expect(name, -n)
        left = _left_to_sell(todo, transaction.before, transaction.settle(b))
        if left:
            b.log(_("the Shard Market didn't take all of it at once - selling the rest one by one"))
    if left:
        _sell_shard_steps(b, left, open_market)
    b.close_dialogs()
    return _note_shard_sales(b, transaction, todo)


def _note_shard_sales(b: Bot, transaction: InventoryTransaction, todo: list[tuple[str, int]]) -> int:
    """What the bag says was sold, logged and counted. Returns how many kinds went."""
    if not transaction.expected:
        for name, n in todo:
            transaction.expect(name, -n)
    after = transaction.settle(b)
    moved = transaction.removed(after)
    if moved:
        transaction.paid(b, after)      # the money comes in after the shards go: count it here
    for name, gone in moved:
        b.log(_("sold {n} {item} at the Shard Market", n=gone, item=name))
        stats.moved(b, "sold", name, gone)
    return len(moved)


# ---------------------------------------------------------------------------------------- gems
GEM_SHARD = re.compile(r"^\s*Level (\d+) (.+?) Shard\s*$", re.I)
SHARDS_PER_GEM = 4      # the game's own instructions: four shards of a colour and level make a gem


def gem_of(shard: str | None) -> str | None:
    """("Level 1 Obsidian Shard") -> "Level 1 Obsidian"; None for anything else (Enhance Crystal
    Shards make crystals, not gems)."""
    m = GEM_SHARD.match(shard or "")
    return "Level %s %s" % (m.group(1), m.group(2)) if m else None


def menu_text(b: Bot) -> str:
    d = b.dialog()
    top: dict[str, Any] = d.get("top") or {}
    return " | ".join(t for row in top.get("rows", []) for e in row if e for t in b.entry_texts(e))


def _open_shard_synthesis(b: Bot, opener: Callable[[], object] | None = None) -> bool:
    """The Gem Craftsman's shard list, open. Reuses an open one, else opens one: opener(), or the
    nearest Gem Craftsman."""
    for _try in range(2):
        d = b.dialog()
        top = d.get("top") if d["open"] else None
        if top and b.find_entry(top, r"^\s*shard synthesis") is not None:
            b.choose(r"^\s*shard synthesis")
            return bool(b.wait_dialog(3.0))
        if top and b.find_entry(top, r"Shard\s*\d+\s*$") is not None:
            return True                       # already in the shard list
        b.close_dialogs()
        if opener:
            opener()
        else:
            visit(b, "gem_craftsman")
    return False


def _page_naming(b: Bot, pattern: str, seconds: float = 3.0) -> str | None:
    """The open menu's text once it matches pattern, or None when it doesn't within `seconds`."""
    clock = clock_for(b)
    end = clock.time() + seconds
    while True:
        text = menu_text(b)
        if re.search(pattern, text, re.I):
            return text
        if clock.time() >= end:
            return None
        b.sleep(0.15)


def make_gems(b: Bot, wanted: dict[str, int], opener: Callable[[], object] | None = None) -> int:
    """Turn shards into gems at the Gem Craftsman ("shard synthesis"), for the Gem Maker
    (engine/crafting.py). wanted: {shard name: how many of it may be used}. Four shards make one gem
    of their level and this never fails; leftovers (fewer than four) stay in the bag. The menu is read live: the
    shard list ("Level 1 Obsidian Shard42"), then the craftsman's own line "synthesize 1 Level 1
    Obsidian needs 4 Level 1 Obsidian Shard; fee N arnebia" and the "please enter" box, so the
    number of shards and the fee come from the game, not from here. Returns the gems made."""
    have = counts(b)
    spelled = {(r.get("name") or "").strip().lower(): (r.get("name") or "").strip() for r in b.bag_rows()}
    todo: list[tuple[str, str, int]] = []
    for name, n in wanted.items():
        name = spelled.get(name.strip().lower(), name.strip())      # the bag's own spelling
        gem = gem_of(name)
        n = min(n, have.get(name.lower(), 0))
        if gem and n >= SHARDS_PER_GEM:
            todo.append((name, gem, n))
    if not todo:
        return 0
    b.log(_("making gems: {list}", list=", ".join("%d %s" % (n, s) for s, _g, n in todo)), speak=True)
    made = 0
    for shard, gem, n in todo:
        if not _open_shard_synthesis(b, opener):
            b.log(_("couldn't open the Gem Craftsman's shard synthesis"), speak=True)
            break
        row = r"^\s*" + re.escape(shard) + r"\s*\d+\s*$"
        if b.choose(row) is None or not b.wait_dialog(3.0):
            b.log(_("the Gem Craftsman didn't list {item}", item=shard))
            continue
        # some shards first ask which level to make ("synthesize Level 3 ..."): take this shard's own
        top = b.dialog().get("top")
        if top and b.find_entry(top, r"^\s*synthesize Level \d") is not None:
            if b.choose(r"^\s*synthesize\s+" + re.escape(gem) + r"\s*$") is None or not b.wait_dialog(3.0):
                b.log(_("the Gem Craftsman offered no way to make {gem}", gem=gem))
                continue
        text = _page_naming(b, r"\bsynthesize\s+\d+\s+" + re.escape(gem) + r"\s+needs\b")
        if text is None:              # still the page before: its numbers aren't this gem's
            b.log(_("the Gem Craftsman's page for {gem} didn't come up - nothing was spent", gem=gem), speak=True)
            b.close_dialogs()
            continue
        need = re.search(r"needs\s+(\d+)", text, re.I)
        need = int(need.group(1)) if need else SHARDS_PER_GEM
        fee = re.search(r"fee\s+(\d+)\s+arnebia", text, re.I)
        fee = int(fee.group(1)) if fee else 0
        b.p.setdefault("gem_fees", {})[gem.lower()] = fee      # so shards are only bought when the fee is affordable too
        k = n // max(1, need)
        if fee:
            spare = counts(b).get("arnebia", 0) - arnebia_reserve(b)
            k = min(k, max(0, spare) // fee)
        if k <= 0:
            b.log(_("not enough spare arnebia to make {gem} (fee {fee} each)", gem=gem, fee=fee), speak=True)
            b.close_dialogs()
            continue
        before = counts(b).get(gem.lower(), 0)
        if not pick(b, r"please enter|enter quantity|enter the number", k):
            b.log(_("the Gem Craftsman didn't ask how many {gem} to make", gem=gem))
            b.close_dialogs()
            continue
        b.sleep(0.6)
        got = counts(b).get(gem.lower(), 0) - before
        made += max(0, got)
        b.log(_("made {n} {gem} from {used} {shard}", n=got, gem=gem, used=got * need, shard=shard))
    b.close_dialogs()
    return made



def load_now(b: Bot) -> int | None:
    """The bag's load right now (opens and closes the character sheet), or None."""
    sheet: dict[str, Any] = b.refresh_sheet(force=True) or {}
    return sheet.get("load") if sheet.get("maxload", 0) > 0 else None


def _by_the_rules(b: Bot) -> tuple[dict[str, int], list[str]]:
    """What bagrules.plan is given: ({item: how many} in the bag, the hotkey items)."""
    scan: dict[str, Any] = b.p.get("scan") or {}
    hotkeys: list[dict[str, Any]] = scan.get("hotkeys", [])
    hot: list[str] = [h["item"] for h in hotkeys if h.get("item")]
    bag: dict[str, int] = {}
    for r in b.bag_rows():
        if r.get("name") and r.get("count"):
            bag[r["name"]] = bag.get(r["name"], 0) + int(r["count"])
    return bag, hot


def _say_full(b: Bot, store: Sequence[tuple[str, int]]) -> None:
    full = [name for name, _n in store if name.lower() in refused(b)]
    if full:
        b.log(_("the storehouse is full - these stay in the bag until there is room in it: {list}",
                list=", ".join(full)), speak=True)


def store_at(b: Bot, house: Npc) -> int:
    """Only the storehouse part of a bag trip, at house (the secret room's own): what the bag
    manager says to store goes in; what it says to sell or throw away is left for the town trip,
    and nothing is ever sold or taken to another storehouse from here. Returns how many kinds of
    item were stored."""
    bag, hot = _by_the_rules(b)
    turned = refused(b)         # (said once already: not asked for, nor told again, every few minutes)
    store = [(k, n) for k, a, n in bagrules.plan(b.p, bag, hot, lambda: run_gains(b))
             if a == "store" and k.strip().lower() not in turned]
    if not store:
        return 0
    b.log(_("secret room storehouse: {items}", items=", ".join("%d %s" % (n, k) for k, n in store)), speak=True)
    done = 0
    for name, n in store:
        if _try_trip(b, N_("couldn't store {item}: {why}"), name,
                     lambda name=name, n=n: _weighed(b, name, lambda: deposit(b, name, n, house))):
            done += 1
    _say_full(b, store)
    return done


def unload(b: Bot) -> int:
    """A bag trip by the bag manager's rules (engine/bagrules.py): for each item, keep / store /
    sell / throw away, keeping the number the player set. Shards are sold at the Shard Market,
    other things to an NPC the game has shown buying them; what can't be sold is stored instead.
    Every action is weighed (sheet load before and after) so the bag manager learns item weights.
    Returns how many kinds of item left the bag."""
    bag, hot = _by_the_rules(b)
    todo = bagrules.plan(b.p, bag, hot, lambda: run_gains(b))
    if not todo:
        b.log(_("the bag is heavy, but no rule says to store, sell or throw anything in it - "
                "open the bag manager to choose"), speak=True)
        return 0
    b.log(_("bag trip: {items}", items=", ".join("%s %d %s" % (a, n, k) for k, a, n in todo)), speak=True)
    done = 0
    _shards, _markets = shard_catalog()
    shard_names = {n.lower() for n in _shards}
    # 1. shards in one visit to the market
    to_market = [(k, n) for k, a, n in todo if a == "sell" and k.lower() in shard_names]
    for name, n in to_market:
        # a Shard Broker that doesn't answer skips the shard, not the run
        if _try_trip(b, N_("couldn't sell {item}: {why}"), name,
                     lambda name=name, n=n: _weighed(b, name, lambda: _sell_one_shard(b, name, n))):
            done += 1
    # 2. other sales to NPC buyers; what nobody buys falls back to the storehouse
    store = [(k, n) for k, a, n in todo if a == "store"]
    done += _sell_to_buyers(b, [(k, n) for k, a, n in todo if a == "sell" and k.lower() not in shard_names], store)
    # 3. the storehouse
    for name, n in store:
        if _try_trip(b, N_("couldn't store {item}: {why}"), name,
                     lambda name=name, n=n: _weighed(b, name, lambda: deposit(b, name, n))):
            done += 1
    _say_full(b, store)
    # 4. throwing away, last, only what the player said
    for name, a, n in todo:
        if a == "throw":
            if _weighed(b, name, lambda name=name, n=n: b.throw_item(name, n)):
                done += 1
    return done


def _weighed(b: Bot, name: str, action: Callable[[], int]) -> int:
    """Do it, and learn the item's weight from the load before and after."""
    before = load_now(b)
    moved = action()
    if moved:
        w = bagrules.learn_weight(name, before, load_now(b), moved)
        if w is not None:
            b.log(_("{item} weighs {w} each", item=name, w=w))
    return moved


def _try_trip(b: Bot, failed: str, name: str, action: Callable[[], int]) -> int | None:
    """action(); a Stopped from it is said and passed over, unless the player pressed Stop. failed is
    the English text ("couldn't ... {item}: {why}"), marked with N_ and translated here, where a
    translation with a wrong {name} falls back to English."""
    try:
        return action()
    except Stopped as e:
        if b.stop_event.is_set() or e.final:
            raise
        b.log(_(failed, item=name, why=e))
        return None


def _sell_to_buyers(b: Bot, sales: Iterable[tuple[str, int]], store: list[tuple[str, int]]) -> int:
    """Sell to NPC buyers; what nobody buys (or that didn't sell) goes onto store instead."""
    done = 0
    for name, n in sales:
        if bagrules.buyer(name) or knowledge.buyer_role(name):
            sold = _try_trip(b, N_("couldn't sell {item}: {why}"), name,
                             lambda name=name, n=n: _weighed(b, name, lambda: sell(b, name, n)))
            if sold:
                done += 1
                continue
            if isinstance(sold, _Unchecked):
                continue              # sold, not counted (said): not "nobody buys it", and not stored
        b.log(_("nobody I know buys {item} - storing it instead", item=name))
        store.append((name, n))
    return done


# ---------------------------------------------------------------------------------------- Tools: by hand
def _bag_and_hotkeys(b: Bot) -> tuple[dict[str, int], list[str]]:
    """{item as the bag spells it: count} and the items on hotkeys, as a bag trip reads them."""
    scan: dict[str, Any] = b.p.get("scan") or {}
    hotkeys: list[dict[str, Any]] = scan.get("hotkeys", [])
    bag: dict[str, int] = {}
    for r in b.bag_rows():
        if r.get("name") and r.get("count"):
            bag[r["name"]] = bag.get(r["name"], 0) + int(r["count"])
    return bag, [h["item"] for h in hotkeys if h.get("item")]


def shards_to_sell(b: Bot) -> tuple[list[tuple[str, int]], list[str]]:
    """What the game menu's Sell shards now would sell: [(shard, how many)] that the bag manager says to sell
    (keeping the number its rule keeps) and the Shard Market buys; and the shards set to sell that
    the market doesn't list (not sold, said)."""
    bag, hot = _bag_and_hotkeys(b)
    market, _m = shard_catalog()
    buys = {n.lower() for n in market}
    sell: list[tuple[str, int]] = []
    other: list[str] = []
    for name, action, n in bagrules.plan(b.p, bag, hot, None):
        if action != "sell" or "shard" not in name.lower():
            continue
        if name.lower() in buys:
            sell.append((name, n))
        else:
            other.append(name)
    return sell, other


def sell_shards_now(b: Bot) -> int:
    """The game menu's Sell shards now: sell the shards the bag manager says to sell at the nearest Shard
    Market - the one in this city when it has one - and nothing else (the bag trip's shard step on
    its own). Says what was sold and what wasn't. Returns how many kinds were sold."""
    todo, other = shards_to_sell(b)
    for name in other:
        b.log(_("not selling {item}: the Shard Market doesn't buy it", item=name))
    if not todo:
        b.log(_("no shards to sell: nothing in the bag is on the bag manager's sell list"), speak=True)
        return 0
    before = counts(b)
    b.log(_("selling shards: {list}", list=", ".join("%d %s" % (n, s) for s, n in todo)))
    sell_shards(b, [s for s, _n in todo], at_most={s.lower(): n for s, n in todo})
    after = counts(b)
    sold = [(s, before.get(s.lower(), 0) - after.get(s.lower(), 0)) for s, _n in todo]
    done = [(s, k) for s, k in sold if k > 0]
    left = [s for s, k in sold if k <= 0]
    if left:
        b.log(_("not sold: {list}", list=", ".join(left)), speak=True)
    if done:
        b.log(_("sold {list}", list=", ".join("%d %s" % (k, s) for s, k in done)), speak=True)
    return len(done)


def throw_list(p: dict[str, Any]) -> list[tuple[str, int]]:
    """The bag manager's throw-away list: [(item, how many it keeps)], only what the player put
    there themselves."""
    rules: dict[str, object] = p.get("bag_rules") or {}
    return sorted((name, int(r.get("keep") or 0)) for name, r in rules.items()
                  if json.is_object(r) and r.get("action") == "throw")


def clean_bag(b: Bot) -> int:
    """The game menu's Clean the bag now: throw away, right where we stand, what the bag manager's
    throw-away list says (keeping the number each rule keeps) - only what is on that list, never
    anything else. Says what went, what couldn't be thrown and what wasn't there. Returns how many
    kinds of item left the bag."""
    listed = {name for name, _keep in throw_list(b.p)}
    if not listed:
        b.log(_("the throw-away list is empty - choose items in Character, Bag and supplies"), speak=True)
        return 0
    bag, hot = _bag_and_hotkeys(b)
    if not bag:
        b.log(_("the bag is empty - nothing to throw away"), speak=True)
        return 0
    todo = [(name, n) for name, action, n in bagrules.plan(b.p, bag, hot, None)
            if action == "throw" and name.lower() in listed and bagrules.rule(b.p, name)["chosen"]]
    if not todo:
        b.log(_("nothing in the bag is on the throw-away list (or only what its rules keep)"), speak=True)
        return 0
    if b.stop_event.is_set():
        raise Stopped(_("stopped"))
    discard = getattr(b, "throw_items", None)
    direct = discard(todo) if discard else None
    if direct is not None:
        thrown = direct
        failed = [name for name, _n in todo if not any(done == name for done, _gone in thrown)]
        for name, gone in thrown:
            stats.moved(b, "thrown", name, gone)
        if failed:
            b.log(_("couldn't throw away: {list}", list=", ".join(failed)), speak=True)
        if thrown:
            b.log(_("threw away {list}", list=", ".join("%d %s" % (k, s) for s, k in thrown)), speak=True)
        return len(thrown)
    thrown: list[tuple[str, int]] = []
    failed: list[str] = []
    for name, n in todo:
        if b.stop_event.is_set():
            raise Stopped(_("stopped"))
        gone = b.throw_item(name, n)
        if gone > 0:
            thrown.append((name, gone))
        else:
            failed.append(name)
    if failed:
        b.log(_("couldn't throw away: {list}", list=", ".join(failed)), speak=True)
    if thrown:
        b.log(_("threw away {list}", list=", ".join("%d %s" % (k, s) for s, k in thrown)), speak=True)
    return len(thrown)


def store_list(p: dict[str, Any]) -> list[tuple[str, int]]:
    """The bag manager's store list ("Move to storehouse"): [(item, how many it keeps in the bag)],
    only what the player put there themselves."""
    rules: dict[str, object] = p.get("bag_rules") or {}
    return sorted((name, int(r.get("keep") or 0)) for name, r in rules.items()
                  if json.is_object(r) and r.get("action") == "store")


def store_items(b: Bot) -> int:
    """The game menu's Store items now: put into the storehouse what the bag manager's store list says
    (keeping the number each rule keeps in the bag) - only what is on that list, read as it is now,
    never anything else. The bag trip's storehouse step on its own (deposit, at the nearest
    storehouse). Says what went in, what the storehouse didn't take (full, or refused) and what
    wasn't in the bag. Returns how many kinds of item were stored."""
    listed = store_list(b.p)
    if not listed:
        b.log(_("the storage list is empty - choose items to move to the storehouse in Character, Bag and supplies"),
              speak=True)
        return 0
    bag, hot = _bag_and_hotkeys(b)
    names = {name for name, _keep in listed}
    todo = [(name, n) for name, action, n in bagrules.plan(b.p, bag, hot, None)
            if action == "store" and name.lower() in names and bagrules.rule(b.p, name)["chosen"]]
    have = {k.lower() for k, v in bag.items() if v > 0}
    missing = sorted(name for name in names if name not in have)
    kept = sorted(name for name in names if name in have and name not in {t.lower() for t, _n in todo})
    if missing:
        b.log(_("not in the bag: {list}", list=", ".join(missing)))
    if kept:
        b.log(_("kept in the bag, as their rules say: {list}", list=", ".join(kept)))
    if not todo:
        b.log(_("nothing in the bag is on the storage list (or only what its rules keep)"), speak=True)
        return 0
    b.log(_("storing: {list}", list=", ".join("%d %s" % (n, s) for s, n in todo)))
    stored: list[tuple[str, int]] = []
    failed: list[str] = []
    for name, n in todo:
        if b.stop_event.is_set():
            raise Stopped(_("stopped"))
        put = _try_trip(b, N_("couldn't store {item}: {why}"), name, lambda name=name, n=n: deposit(b, name, n))
        if put:
            stored.append((name, put))
            if put < n:
                failed.append(_("{item} ({n} of {want}: the storehouse took no more)", item=name, n=put, want=n))
        else:
            failed.append(name)
    full = [name for name in failed if name.lower() in refused(b)]
    failed = [name for name in failed if name not in full]
    if full:
        b.log(_("the storehouse is full - these stay in the bag until there is room in it: {list}",
                list=", ".join(full)), speak=True)
    if failed:
        b.log(_("not stored (the storehouse may be full): {list}", list=", ".join(failed)), speak=True)
    if stored:
        b.log(_("stored {list}", list=", ".join("%d %s" % (k, s) for s, k in stored)), speak=True)
    return len(stored)


# ---------------------------------------------------------------------------------------- shard prices
# The Shard Market's prices change; data/shards.json keeps the last ones read, which the bag manager
# and the results use. The game menu's Update shard prices reads the market's list again.
SHARDS_FILE = "shards.json"
PRICE_MOST = 100_000_000          # no shard has cost anywhere near this: a reading above it is wrong
SHOWN_PRICE = re.compile(r"\bunit price\s+(\d{1,9})\s+arnebia", re.I)


class PriceReading:
    """What the market's list gave: valid prices by the name shards.json uses, and what was left out."""

    def __init__(self) -> None:
        self.prices: dict[str, int] = {}
        self.bad: list[str] = []          # rows that were read but not used, with why
        self.unknown: list[str] = []      # shards the list shows that shards.json doesn't have


def read_market_prices(top: dict[str, Any] | None, known: Iterable[str]) -> PriceReading:
    """The prices on the Shard Market's list as the game shows it (logs/dialogs.log): row 0 a header
    with no command, then one row per shard, options [name, "Unit price N arnebia; ..."] and cmd
    [1, item id, N]. A price is used only when the text and the command agree, it is a whole number
    from 1 to PRICE_MOST, the shard is one shards.json has, and no other row gives it another
    price. Anything else is left out with the reason; a menu that isn't the market's list gives
    nothing at all."""
    out = PriceReading()
    rows: list[list[dict[str, Any] | None]] = (top or {}).get("rows") or []
    names = {" ".join(k.split()).casefold(): k for k in known}
    head = rows[0][0] if rows and rows[0] else None
    if head is None or head.get("cmd") is not None or len(rows) < 2:
        out.bad.append(_("the open menu isn't the Shard Market's list"))
        return out
    seen: dict[str, int] = {}
    clash: set[str] = set()
    for r, row in enumerate(rows[1:], start=1):
        e = row[0] if len(row) == 1 else None
        options: list[Any] = (e or {}).get("options") or []
        name = str(options[0]).strip() if options and options[0] else ""
        cmd: list[Any] = (e or {}).get("cmd") or []
        label = name or _("row {n}", n=r)
        if e is None or not name or len(cmd) != 3 or cmd[0] != 1:
            out.bad.append(_("{row}: not a shard row", row=label))
            continue
        shown = [int(m.group(1)) for t in options[1:] if isinstance(t, str) for m in [SHOWN_PRICE.search(t)] if m]
        sent = cmd[2]
        if not shown:
            out.bad.append(_("{row}: no price shown", row=label))
            continue
        if not isinstance(sent, int) or isinstance(sent, bool) or sent != shown[0]:
            out.bad.append(_("{row}: the price shown ({shown}) isn't the one the menu sends ({sent})",
                             row=label, shown=shown[0], sent=sent))
            continue
        if not 1 <= sent <= PRICE_MOST:
            out.bad.append(_("{row}: {price} isn't a price", row=label, price=sent))
            continue
        key = names.get(" ".join(name.split()).casefold())
        if key is None:
            out.unknown.append(name)
            continue
        if key in seen and seen[key] != sent:
            clash.add(key)
        seen[key] = sent
    for key in sorted(clash):
        out.bad.append(_("{row}: listed twice with different prices", row=key))
        seen.pop(key, None)
    out.prices = seen
    return out


def save_shard_prices(prices: Mapping[str, int]) -> list[tuple[str, int, int]]:
    """Write the new prices into data/shards.json, every other field and shard as it was, in the
    file's own layout. Only valid prices of shards it has are written (read_market_prices); one that
    isn't a positive whole number is never written over a good one. Returns [(shard, old, new)] of
    the prices that changed."""
    path = os.path.join(paths.DATA, SHARDS_FILE)
    # The whole read-change-save holds the file's lock: two markets read at once each wrote their
    # prices over the other's.
    with json.lock_for(path):
        return _save_shard_prices(path, prices)


def _save_shard_prices(path: str, prices: Mapping[str, int]) -> list[tuple[str, int, int]]:
    text = json.read_text(path)
    data: object = json.loads(text)
    shards: object = data.get("shards") if json.is_object(data) else None
    if not json.is_object(data) or not json.is_object(shards):
        raise ValueError(_("{file} isn't a shard price list", file=SHARDS_FILE))
    changed: list[tuple[str, int, int]] = []
    for name, price in prices.items():
        row: object = shards.get(name)
        if not json.is_object(row) or isinstance(price, bool) or not 1 <= price <= PRICE_MOST:
            continue
        old = row.get("price")
        if old == price:
            continue
        # only the number changes: the file keeps its own layout, byte for byte
        at = re.compile(r"(%s\s*:\s*\{\s*\"price\"\s*:\s*)-?\d+(?=\s*[,}])" % re.escape(json.dumps(name)))
        text, n = at.subn(lambda m: m.group(1) + str(price), text, count=1)
        if n != 1:
            raise ValueError(_("{file}: the price of {shard} isn't where it should be", file=SHARDS_FILE, shard=name))
        row["price"] = price
        changed.append((name, old if isinstance(old, int) else 0, price))
    if changed:
        if json.loads(text) != data:       # the edit must say exactly what was meant, or nothing is saved
            raise ValueError(_("{file}: the new prices didn't come out right - nothing saved", file=SHARDS_FILE))
        json.save_text(path, text)
    return changed


# When the Shard Market's prices were last read, for every character on this PC (the prices in
# data/shards.json are shared too): {"at": <clock time>, "sig": <fingerprint of data/shards.json>}.
# The Before and After farming lists don't go back to the Shard Broker while the prices are fresher
# than SHARD_PRICES_FRESH; the Tools menu and a script's update_shard_prices always do. The note
# belongs to the file it was written for: an update that brings its own data/shards.json puts the
# release's old prices back, and a note from before that doesn't make them fresh.
SHARD_PRICES_READ = "_shard_prices_read.json"   # in the profiles folder
SHARD_PRICES_FRESH = 8 * 3600.0                 # seconds


def shard_prices_sig() -> str | None:
    """A fingerprint of data/shards.json as it is now (None when it can't be read)."""
    try:
        with open(os.path.join(paths.DATA, SHARDS_FILE), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def shard_prices_age(b: Bot) -> float | None:
    """Seconds since the shard prices were last read from a Shard Market, None if never (or the
    note can't be read, or it is from the future: a clock set back, or it was written for another
    data/shards.json than the one there now - an update replaced it - or by a version that didn't
    say which)."""
    got = json.read_object_or_empty(os.path.join(paths.PROFILES, SHARD_PRICES_READ))
    sig = got.get("sig")
    if not isinstance(sig, str) or sig != shard_prices_sig():
        return None
    at = got.get("at")
    if isinstance(at, bool) or not isinstance(at, (int, float)):
        return None
    age = clock_for(b).time() - at
    return age if age >= 0 else None


def _note_shard_prices_read(b: Bot) -> None:
    try:
        json.save(os.path.join(paths.PROFILES, SHARD_PRICES_READ),
                  {"at": clock_for(b).time(), "sig": shard_prices_sig()}, indent=None)
    except OSError:
        pass


def update_shard_prices(b: Bot) -> int:
    """The game menu's Update shard prices: read the nearest Shard Market's list and keep its prices in
    data/shards.json. Says what changed, what stayed, and every row or shard that couldn't be read
    (those keep their old price). Returns how many prices changed."""
    shards, markets = shard_catalog()
    if not shards:
        b.log(_("the shard price list (data\\shards.json) can't be read"), speak=True)
        return 0
    if not markets:
        b.log(_("I don't know where a Shard Market is"), speak=True)
        return 0
    visit(b, None, candidates=market_candidates(markets))
    try:
        d = b.dialog()
        b.note_dialog(d, "reading the shard prices")
        got = read_market_prices(d.get("top"), shards)
    finally:
        b.close_dialogs()
    for why in got.bad:
        b.log(_("shard price not used: {why}", why=why))
    if got.unknown:
        b.log(_("not in the price list, left out: {list}", list=", ".join(got.unknown)))
    missing = sorted(set(shards) - set(got.prices))
    if missing:
        b.log(_("not read, old price kept: {list}", list=", ".join(missing)))
    if not got.prices:
        b.log(_("no shard prices could be read - nothing changed"), speak=True)
        return 0
    try:
        changed = save_shard_prices(got.prices)
    except (OSError, ValueError) as e:
        b.log(_("couldn't save the shard prices: {err}", err=e), speak=True)
        return 0
    _note_shard_prices_read(b)
    for name, old, new in changed:
        b.log(_("{shard}: {old} -> {new} arnebia", shard=name, old=old, new=new))
    b.log(_("shard prices: {changed} changed, {same} unchanged, {missing} not read",
            changed=len(changed), same=len(got.prices) - len(changed), missing=len(missing)), speak=True)
    return len(changed)


def _sell_one_shard(b: Bot, name: str, n: int) -> int:
    before = counts(b).get(name.lower(), 0)
    sell_shards(b, [name], at_most={name.lower(): n})
    return before - counts(b).get(name.lower(), 0)
