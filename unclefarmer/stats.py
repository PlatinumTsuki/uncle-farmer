"""Results: what each run earned, kept per character so a day or a week can be added up.

Nothing here presses a key. The bag (arnebia, shards, every other item) is read from the game's
memory, and contribution, experience and battlefield merit come from the character sheet the bot
reads anyway for the bag's load. A run's record is one JSON line in results/<Character>.jsonl.

The bag's arnebia is kept two ways: what came in (picked up, sold) and what went out (shops,
fares), each reading's change on its own side, with a reading on both sides of every trade and
trip so a purchase never cancels out loot. Earnings are what came in, plus what the run's selling
jobs (selling shards, cleaning the bag) brought; expenses are what the run bought at the shops, its
own restocking before or after the farming too; net earnings are the one less the other. An item
used up is counted, never priced: most potions are made, given, or come from events and the gang,
and nothing in the bag tells them from bought ones (until 2026-12 each one drunk was an expense at
the shop's price, whoever had paid for it or nobody). Experience is counted from the sheet's "upgrading requires N experience":
it falls as experience comes in, and a level-up adds what was left of the old level (what was
earned into the new one shows up from the next reading on). At the top level there is no such
line; contribution goes up instead.
"""

from __future__ import annotations

import calendar
import contextlib
import copy
import math
import os
import re
import threading
import time
from collections.abc import Callable, Collection, Generator, Iterable, Mapping
from typing import TYPE_CHECKING, Any, TypeGuard

from . import filelock, jsonio as json, knowledge, paths
from .clock import CLOCK, Clock
from .engine.botparts.base import PausedUnread, STOPPING, note_failure
from .errors import carry_on
from .i18n import N_, _

if TYPE_CHECKING:
    from .engine.botparts.parts import Parts

Record = dict[str, Any]       # one run's results, as saved in results/<Character>.jsonl
Hit = dict[str, Any]          # one recorded hit: damage, kind, skill, target

RESULTS = os.path.join(paths.APP, "results")
UPDATE_EVERY = 20.0          # seconds between bag readings while running
CHECKPOINT_EVERY = 120.0     # seconds between two checkpoints of a running run (keep_going)
RUNNING = ".running"         # a running run's checkpoint: results/<character>.<start>.running
ARNEBIA = "arnebia"
FARMING = "farming"          # a record's kind: farming, or a job that isn't (TOOL)
TOOL = "tool"
# The jobs kept apart from farming, by the script command that runs them: on their own from the
# Tools menu, or inside a farming run (chores before farming, `gem_maker` in a script).
SCRIPT = "script"            # a run that never farmed (a survey, a plan stopped on its way): kept apart, by name
TOOLS: dict[str, str] = {"buy_collection": N_("Buying collection items"), "gem_maker": N_("Gem Maker"), "gem_breaker": N_("Gem Breaker"), "potion_maker": N_("Potion Maker"), "craft_equipment": N_("Craft equipment"), "enhance": N_("Equipment Enhancer"), "chores": N_("Daily chores"),
                         "secret_room": N_("Secret room practice"),
                         "gather": N_("Gathering"), "sell_collection": N_("Selling the collection"),
                         "sell_shards": N_("Selling shards"), "clean_bag": N_("Cleaning the bag"),
                         "update_shard_prices": N_("Updating shard prices"), "store_items": N_("Storing items"),
                         "restock": N_("Restocking supplies"), "market": N_("Market searcher and buyer"),
                         "bounties": N_("Hunting bounties"), "construction_scan": N_("Construction scanner"),
                         "transfer": N_("Arnebia transfer"), "lose_xp": N_("XP loser"),
                         SCRIPT: N_("Runs that never farmed")}
# The jobs that turn a farming run's loot into arnebia: what they bring counts in its earnings.
SELLING = ("sell_shards", "clean_bag")
RESTOCK = "restock"          # the job that buys supplies: a farming run's own counts in its expenses
# the danger zones (and the map poisoned all over) farmed inside, as a record counts them: the visits, the
# minutes inside, and how each visit ended (for low fusion power, or for anything else)
ZONE_COUNTS = ("zone_entries", "zone_minutes", "zone_leaves_power", "zone_leaves_other")
# our casts and the walk, as the agent counted them (engine/freewalk): all of them, those on the move, how
# many of these stopped our steps and for how long, the pauses ended early, and the server's own placings:
# all, and those that took our steps back
WALK_COUNTS = ("own_casts", "casts_moving", "casts_held", "held_ms", "pauses_ended", "placed", "put_back")
MOVES = ("thrown", "sold", "stored", "bought", "withdrawn")
OUT = ("thrown", "sold", "stored")      # left the bag after being picked up
IN = ("bought", "withdrawn")            # came into the bag without being picked up
# what the After farming list's jobs do with a farm's shards that its own record counts too
AFTER = ("sold", "stored")
DROP_RESET = 600             # the day's drop time back up by more than this: the game day began again

DODGE = 2                    # hit result & 7: the game's own codes (the combat announcer reads them)
BREAK = 4
CRIT = 5
HEAL = 6


def _kind(result: int) -> str:
    """What the game called one hit: a miss, a defence break, a critical hit, a heal or a plain hit."""
    r = result & 7
    if r == DODGE:
        return "miss"
    if r == BREAK:
        return "break"
    if r == CRIT:
        return "crit"
    if r == HEAL:
        return "heal"
    return "normal"


def _blank_side() -> dict[str, Any]:
    return {"hits": 0, "misses": 0, "crits": 0, "breaks": 0, "normals": 0, "damage": 0,
            "best": None, "best_normal": None, "best_crit": None, "best_break": None,
            "last": None, "last_crit": None, "last_break": None}


class _Side:
    """The hits one direction, with the records a player asks for: best, last, by kind."""

    def __init__(self) -> None:
        # the fields of _blank_side(), which result() writes out
        self.hits = self.misses = self.crits = self.breaks = self.normals = self.damage = 0
        self.best: Hit | None = None
        self.best_normal: Hit | None = None
        self.best_crit: Hit | None = None
        self.best_break: Hit | None = None
        self.last: Hit | None = None
        self.last_crit: Hit | None = None
        self.last_break: Hit | None = None
        self.by_monster: dict[str, _Side] = {}

    def miss(self) -> None:
        self.misses += 1

    def add(self, kind: str, amount: int, skill: str, other: dict[str, Any], by: str | None = None) -> None:
        if kind == "heal":
            return
        if kind == "miss":
            self.misses += 1
            return
        self.hits += 1
        if kind == "crit":
            self.crits += 1
        elif kind == "break":
            self.breaks += 1
        else:
            self.normals += 1
        self.damage += amount
        hit = {"damage": amount, "kind": kind, "skill": skill, "target": other}
        self.last = hit
        if kind == "crit":
            self.last_crit = hit
        if kind == "break":
            self.last_break = hit
        for name in ("best", "best_" + kind):
            was: Hit | None = getattr(self, name)
            if was is None or amount > was["damage"]:
                setattr(self, name, hit)
        if by is not None:
            self.by_monster.setdefault(by, _Side()).add(kind, amount, skill, other)

    def result(self) -> dict[str, Any]:
        out: dict[str, Any] = {k: getattr(self, k) for k in _blank_side()}
        if self.by_monster:
            out["by_monster"] = {n: s.result() for n, s in self.by_monster.items()}
        return out


HEAL_TARGETS = ("self", "pet", "others")     # whom our heals landed on


def _blank_skill() -> dict[str, int]:
    return {"uses": 0, "hits": 0, "misses": 0, "crits": 0, "damage": 0, "healed": 0}


def _blank_heals() -> dict[str, dict[str, int]]:
    return {who: {"amount": 0, "times": 0} for who in HEAL_TARGETS}


def skill_name(raw: object) -> str:
    """A cast's skill as the player knows it: the game's "Level 3 " in front taken off."""
    return re.sub(r"^Level \d+ ", "", str(raw or "")).strip()


class CombatStats:
    """Damage the game reported, both ways, from the casts it sends the agent.

    A cast's "hits" are [target, result, amount]; result & 7 is the game's own code (2 dodged,
    4 defence break, 5 critical, 6 heal). Our casts hitting a monster are damage given; a
    monster's cast hitting us is damage received. No "hits" at all (an older agent) leaves the
    whole block null rather than pretending zero.

    Every cast of ours also counts for its skill (skills: how often it was cast, buffs too, the
    damage and healing it did), and a heal of ours counts for whom it landed on (heals): us, our
    pet, or someone else. Only skills: a potion is no cast, so the HP it gives is not in here.
    """

    def __init__(self, clock: Clock = CLOCK) -> None:
        # observe() and note_kill() run on the run's thread while the window reads result(): the
        # lock keeps result() from walking the dicts as a cast is folded in
        self.lock = threading.RLock()
        self.given = _Side()
        self.received = _Side()
        self.skills: dict[str, dict[str, int]] = {}
        self.heals = _blank_heals()
        self.last_kill: dict[str, Any] | None = None
        self.live = False
        self.on = True               # off while the run does something else than farming, or is paused
        self.clock = clock

    def observe(self, casts: Iterable[dict[str, Any]] | None, me_id: int,
                names: Mapping[int, str] | None = None, pets: Collection[int] = ()) -> None:
        """Fold in casts read for the first time. pets: our pets' ids, for the heals they get."""
        with self.lock:
            self._observe(casts, me_id, names, pets)

    def _observe(self, casts: Iterable[dict[str, Any]] | None, me_id: int,
                 names: Mapping[int, str] | None, pets: Collection[int]) -> None:
        if not self.on:
            return
        names = names or {}
        for c in casts or []:
            mine = c.get("caster") == me_id
            row = self.skills.setdefault(skill_name(c.get("skill")), _blank_skill()) if mine else None
            if row is not None:
                row["uses"] += 1        # a buff too: it has no "hits" key, but it was cast
            hits = c.get("hits")
            if not json.is_array(hits):
                continue
            self.live = True
            skill = skill_name(c.get("skill"))
            if not hits:
                # An attack packet with no hit line is the game's miss (a buff has no "hits" key
                # at all, so it never gets here).
                (self.given if mine else self.received).miss()
                if row is not None:
                    row["misses"] += 1
                continue
            for h in hits:
                if not json.is_array(h) or len(h) < 2 or not isinstance(h[1], int):
                    continue
                target = h[0]
                amount = int(h[2]) if len(h) > 2 and isinstance(h[2], (int, float)) else 0
                kind = _kind(h[1])
                amount = abs(amount)    # one sign for every total (the skill rows always counted it so)
                if row is not None:
                    self._count(row, kind, amount, target, me_id, pets)
                if mine and target != me_id:
                    self.given.add(kind, amount, skill, {"id": target, "name": names.get(target)})
                elif not mine and target == me_id:
                    who = c.get("caster")
                    name = names.get(who) if isinstance(who, int) else None
                    self.received.add(kind, amount, skill, {"id": who, "name": name},
                                      by=name or "monster %s" % who)

    def _count(self, row: dict[str, int], kind: str, amount: int, target: object, me_id: int,
               pets: Collection[int]) -> None:
        """One hit of our cast, into its skill's row and, for a heal, into whom it healed."""
        if kind == "heal":
            row["healed"] += amount
            who = "self" if target == me_id else "pet" if target in pets else "others"
            self.heals[who]["amount"] += amount
            self.heals[who]["times"] += 1
        elif target == me_id:
            return              # a line about us on our own cast is no hit on anything
        elif kind == "miss":
            row["misses"] += 1
        else:
            row["hits"] += 1
            row["damage"] += amount
            if kind == "crit":
                row["crits"] += 1

    def note_heard(self, name: str) -> None:
        """A cast of ours the game sent no report for, known by its sound (combat.read_sounds):
        counted with the skill's casts, with no hit (it is a buff or a guard on us)."""
        with self.lock:
            if self.on:
                self.skills.setdefault(skill_name(name), _blank_skill())["uses"] += 1

    def note_kill(self, name: str | None) -> None:
        with self.lock:
            if not self.on:
                return
            self.last_kill = {"name": name or None,
                              "at": time.strftime("%H:%M:%S", time.localtime(self.clock.time()))}

    def result(self) -> dict[str, Any] | None:
        """A copy, all the way down: nothing in it changes as the fight goes on."""
        with self.lock:
            if not self.live:
                return None
            return copy.deepcopy({"given": self.given.result(), "received": self.received.result(),
                                  "skills": {k: dict(v) for k, v in self.skills.items()},
                                  "heals": {k: dict(v) for k, v in self.heals.items()},
                                  "last_kill": self.last_kill})



def _prices() -> dict[str, int]:
    try:
        with open(os.path.join(paths.DATA, "shards.json"), encoding="utf-8") as f:
            shards: dict[str, dict[str, Any]] = json.load(f).get("shards", {})
        return {k.lower(): v.get("price", 0) for k, v in shards.items()}
    except (OSError, ValueError):
        return {}


def is_shard(name: str) -> bool:
    return "shard" in name.lower()


def shop_prices() -> dict[str, int]:
    """{item (lower case): arnebia each} for every item a shop sells for arnebia. The game data's own
    fixed prices, as knowledge.unit_price takes them: an NPC's own menu (the cheapest one selling
    it), else the list of its kind of town shop, else the item record's."""
    out: dict[str, int] = {}
    npcs: list[dict[str, Any]] = knowledge.data().get("npcs", [])
    for npc in npcs:
        goods: list[dict[str, Any]] = npc.get("goods") or []
        for g in goods:
            price = g.get("price")
            if g.get("they") != "sell" or g.get("currency") != ARNEBIA or not _whole(price) or price <= 0:
                continue
            key = str(g.get("item") or "").strip().lower()
            if key and (key not in out or price < out[key]):
                out[key] = price
    for listed in knowledge.shop_lists().values():
        for key, price in listed.items():
            if key not in out and price > 0:
                out[key] = price
    items: list[dict[str, Any]] = knowledge.data().get("items", [])
    for it in items:
        # the item's own list price (toolboxes, hearthstones, Pet Rice Rolls: the grocers' menus
        # were never recorded), where no shop menu gave one
        key = str(it.get("name") or "").strip().lower()
        price = it.get("price")
        if key and key not in out and _whole(price) and price > 0:
            out[key] = price
    return out


def _whole(v: object) -> TypeGuard[int]:
    return isinstance(v, int) and not isinstance(v, bool)


def purchases(bought: Mapping[str, int], prices: Mapping[str, int]) -> dict[str, dict[str, int]]:
    """What was bought at the shops: {item: {"n": how many, "cost": arnebia, "unpriced": how many of
    them have no stored price, and so no cost}}."""
    out: dict[str, dict[str, int]] = {}
    for name, n in bought.items():
        if _whole(n) and n > 0:
            price = prices.get(name.strip().lower())
            out[name] = {"n": n, "cost": n * (price or 0), "unpriced": 0 if price else n}
    return out


def _add_purchases(dst: dict[str, dict[str, int]], src: Mapping[str, Any] | None) -> None:
    for name, row in (src or {}).items():
        if json.is_object(row):
            d = dst.setdefault(name, {"n": 0, "cost": 0, "unpriced": 0})
            for k in d:
                v: object = row.get(k)
                d[k] += v if _whole(v) else 0


class _Part:
    """What one activity of a run did (farming, or a job like the Gem Maker): its time, the bag's
    changes, what the bot itself moved in or out of the bag, and what the sheet gained."""

    def __init__(self) -> None:
        self.seconds = 0.0
        self.changes: dict[str, int] = {}     # item -> net change of the bag while this activity ran
        self.moved: dict[str, dict[str, int]] = {m: {} for m in MOVES}
        self.arnebia_in = self.arnebia_out = 0   # the bag's arnebia: what came in, what went out
        self.gains = {"contribution": 0, "merit": 0}
        self.xp = self.levels = 0
        self.xp_lost = 0                      # what the next level needs went up: a death, the XP loser
        self.kills = self.deaths = 0
        self.chests = 0                       # treasure chests opened while farming
        self.assistant_kills = 0              # monsters our secret room assistant killed (the Manager's count)
        self.zone_entries = 0                 # visits of a danger zone farmed inside...
        self.zone_seconds = 0.0               # ... the time inside them...
        self.zone_leaves_power = self.zone_leaves_other = 0     # ... and why they ended (ZONE_COUNTS)
        self.walk: dict[str, int] = {k: 0 for k in WALK_COUNTS}

    def add_changes(self, was: Mapping[str, int], now: Mapping[str, int]) -> None:
        """One bag reading's change since the last: into the net changes, and the arnebia also
        into what came in or went out."""
        for n in set(now) | set(was):
            d = now.get(n, 0) - was.get(n, 0)
            if not d:
                continue
            self.changes[n] = self.changes.get(n, 0) + d
            if n.lower() == ARNEBIA:
                if d > 0:
                    self.arnebia_in += d
                else:
                    self.arnebia_out -= d

    def busy(self) -> bool:
        return bool(any(self.changes.values()) or any(any(v.values()) for v in self.moved.values())
                    or any(self.gains.values()) or self.xp or self.xp_lost or self.kills or self.deaths
                    or self.chests or self.zone_entries or self.assistant_kills)


class _MapPart:
    """What farming one map did in a run: the time on it (not the trips away from it, nor a pause),
    the kills and deaths there, the chests opened there, and the arnebia and shards the bag gained
    while on it."""

    def __init__(self) -> None:
        self.seconds = 0.0
        self.kills = self.deaths = self.chests = 0
        self.arnebia = 0
        self.shards: dict[str, int] = {}

    def record(self) -> dict[str, Any]:
        return {"minutes": round(self.seconds / 60.0, 1), "kills": self.kills, "deaths": self.deaths,
                "chests": self.chests, "arnebia": self.arnebia,
                "shards": {n: v for n, v in self.shards.items() if v}}


def _not_the_runs(bot: object, me: Mapping[str, Any]) -> bool:
    """Is another character in the game than the run's (by the game's id; no id says nothing)?"""
    want: object = getattr(bot, "char_id", None)
    return bool(want and me.get("id") and me.get("id") != want)


class Tally:
    """One run. update() is called by the bot between fights; result() can be read any time, from
    any thread: every change to the tally holds self.lock, and result()/results() build their
    records under it as copies of their own (the results window once walked part.changes while the
    run added to it: "dictionary changed size during iteration"). Readings from the game happen
    outside the lock, so a reader never waits on the game.

    A run's gains go to what it is doing: farming, or a job that isn't farming (TOOLS) - the Gem
    Maker turning shards into gems is no loot, and the chores' walk is no farming time. While the
    run is paused the game is the player's, so nothing that happens then is counted at all: the
    bag and the sheet are read on the way into a pause and out of it, and only the change between
    two readings inside one activity counts. Kills, damage and the time an hour is worked out
    from are farming's alone.

    The bag alone can't tell loot that was thrown away from loot never picked up, so the bot tells
    the tally what it moved itself (moved(): thrown away, sold, stored, bought, taken out of the
    storehouse); picked up = what the bag gained + what went out - what came in other ways."""

    def __init__(self, character: str, title: str, clock: Clock = CLOCK, tool: str | None = None,
                 profile: str | None = None) -> None:
        """tool: the TOOLS key of a run that is that job on its own (Tools menu), not farming.
        profile: the character's settings key (name, server, id): its own results file (file_of)."""
        self.lock = threading.RLock()
        self.character, self.title = character, title
        self.profile = profile
        self.clock = clock
        self.started = self.clock.time()
        self.ended: float | None = None
        self.why = ""                    # why the run stopped, as it was said (set as the run ends)
        self.main = tool or FARMING      # what the run is: the activity its own record is about
        # A run carried on after an interruption (engine/resume.py): the start of its first part,
        # written into each record so the parts can be added up (whole_run)
        self.chain: str | None = None
        self.doing: str | None = self.main      # where gains go now; None while paused
        self.parts = {self.main: _Part()}
        self.since = self.started        # when `doing` began
        self.paused_s = 0.0
        self.before_pause = self.main
        self.bag0: dict[str, int] | None = None     # {item: count} at the first reading
        self.bag: dict[str, int] = {}               # ... at the last one
        self.sheet0: dict[str, int] | None = None   # {contribution, xp_needed, level, merit} at the first sheet
        self.sheet: dict[str, int] | None = None
        self.drop_left: int | None = None   # seconds of the day's drop time left, at the last sheet seen
        self.drop_at = 0.0                  # ... the clock time it was seen at
        # The run ends that long before the drop time is out (drop_stop: what is kept, and the few
        # minutes it runs on after we leave), None when it doesn't end with the drop time
        self.drop_margin: float | None = None
        self.drop_base: int | None = None   # the drop time left the drop time used is counted down from
        self.drop_used = 0.0                # seconds of the day's drop time the run used
        self.drop_day = ""                  # the game day drop_base was read on
        self.counters = (0, 0)       # the bot's kills and deaths at the last reading
        self.maps: list[int] = []
        self.by_map: dict[int, _MapPart] = {}    # farming, map by map (on_map)
        self.farm_map: int | None = None         # the map being farmed now, None between farms
        self.map_since = self.started            # when farm_map's time was last counted
        self.map_on = False                      # ... and whether we were on it, farming, then
        self.zone_map: int | None = None         # the map of the danger zone visit under way (note_zone_in)
        self.zone_since = self.started           # when its time was last counted...
        self.zone_on = False                     # ... and whether we were on that map then
        self.combat = CombatStats(clock)
        self.combat.on = self.main == FARMING
        self.last_update = 0.0
        self.prices = _prices()
        self.shop_prices = shop_prices()
        # the After farming list: what each activity had sold and stored when it began (None: not begun),
        # and the shards (lower case) the earlier parts of a run carried on picked up and still had
        self.after_base: dict[str, dict[str, dict[str, int]]] | None = None
        self.left_over: dict[str, int] = {}
        self.saved = False                 # save() writes a run's records once, however often it is called
        self.saving = False                # ... and one save is under way (a second, on another thread, waits for nothing)
        self.spoken = self.clock.time()    # for the spoken progress lines (results_every)
        self.deadlines: list[float] = []   # clock times the run ends at the latest (deadline())
        self.keep_every: float | None = None     # seconds between checkpoints; None: none are kept (keep_going)
        self.kept_at = -math.inf                 # the clock time of the last checkpoint
        self.kept_path: str | None = None        # the checkpoint's file, once there is one

    def keep_going(self, every: float = CHECKPOINT_EVERY) -> None:
        """Keep what the run has earned in a checkpoint file while it runs, at most every `every`
        seconds of its clock (the readings in update() carry it out). A run that never reaches its
        end (the program killed, the power gone) leaves nothing else: recover() at the next start
        puts what the checkpoint holds into the character's results. save() takes the file away."""
        self.keep_every = every

    def _keep(self, now: float) -> None:
        if self.keep_every is None or self.saved or self.ended is not None or now - self.kept_at < self.keep_every:
            return
        self.kept_at = now
        try:
            records = _worth(self.results())
            if not records:
                return                   # nothing to keep yet
            who = self.profile or self.character
            path = self.kept_path or _checkpoint_file(who, self.started)
            json.save(path, {"who": who, "records": records}, indent=None)
            self.kept_path = path
            _live.add(path)
        except Exception as e:           # the checkpoint is a safety net: never a reason to stop the run
            carry_on(e, "keeping the run's results so far")

    def _drop_checkpoint(self) -> None:
        """The run's records are in the results file: its checkpoint has nothing more to say."""
        path, self.kept_path, self.keep_every = self.kept_path, None, None
        if path is None:
            return
        _live.discard(path)
        try:
            filelock.delete(path)        # (the app holds its results folder's files: its own delete lets go first)
        except FileNotFoundError:
            pass
        except OSError as e:             # left there: the next start finds its records saved already
            carry_on(e, "taking away the run's checkpoint")

    # the main activity's numbers, as the run's own record has them
    @property
    def kills(self) -> int:
        return self.parts[self.main].kills

    @property
    def deaths(self) -> int:
        return self.parts[self.main].deaths

    @property
    def xp(self) -> int:
        return self.parts[self.main].xp

    @property
    def levels(self) -> int:
        return self.parts[self.main].levels

    def _part(self) -> _Part | None:
        return self.parts.get(self.doing) if self.doing is not None else None

    # ------------------------------------------------------------ reading
    def _reading(self, bot: Parts) -> tuple[list[dict[str, Any]], dict[str, Any], int] | None:
        """The bag, the character and the map, read now; None when they can't be, or when another
        character is in the game: none of that is the run's."""
        try:
            rows = bot.bag_rows()
            me = bot.me()               # (after the bag: a switch in between shows here too)
            mid = bot.map_id()
        except STOPPING:
            raise                       # a stop, a death or a lost agent must not read as "no stats"
        except PausedUnread:
            return None                 # the game gone as the run pauses or ends: no reading, no failure
        except Exception as e:          # a reading is a convenience; never stop a run for it
            note_failure(bot, "the run's statistics", e)
            return None
        return None if _not_the_runs(bot, me) else (rows, me, mid)

    def update(self, bot: Parts, force: bool = False) -> None:
        now = self.clock.time()
        if not force and now - self.last_update < UPDATE_EVERY:
            return
        self.last_update = now
        self._keep(now)
        read = self._reading(bot)
        if read is None:
            return
        rows, me, mid = read
        bag: dict[str, int] = {}
        for r in rows:
            n = (r.get("name") or "").strip()
            if n:
                bag[n] = bag.get(n, 0) + int(r.get("count") or 0)
        kills, deaths = int(bot.kills or 0), int(getattr(bot, "deaths", 0) or 0)
        with self.lock:
            part = self._part()
            here = self._on_the_farm(mid)
            fought = self._on_the_farm(mid, left=True)
            # the clock now, not before the readings: a pause or a reconnection inside them counted
            # the map's time up to later already. On the map whatever we do there: a pause or a job
            # on it is no trip away from it
            self._count_map_time(self.clock.time(), self.farm_map is not None and mid == self.farm_map)
            self._count_zone_time(self.clock.time(), mid == self.zone_map)
            if bag:
                if self.bag0 is None:
                    self.bag0 = dict(bag)
                elif part is not None:
                    part.add_changes(self.bag, bag)
                    if here is not None:
                        _map_changes(here, self.bag, bag)
                self.bag = bag
            if fought is not None:
                fought.kills += max(0, kills - self.counters[0])
                fought.deaths += max(0, deaths - self.counters[1])
            self.note_sheet(me.get("sheet"))
            if part is not None:
                if self.doing == FARMING:
                    part.kills += max(0, kills - self.counters[0])
                part.deaths += max(0, deaths - self.counters[1])
            self.counters = (kills, deaths)
            if mid and mid not in self.maps and self.doing == FARMING:
                self.maps.append(mid)

    def settle(self, bot: Parts, quiet: bool = False) -> None:
        """Count what the kills, the bag and the deaths have made since the last reading, now, before
        the map farmed changes (a farm begins or ends, a trip sets out): a reading is credited to the
        map it is made on, so what was left for a later one would go to the next map, or to none.
        quiet: for an end that must not be stopped by it (a lost game, a stop): nothing is raised and
        a game that is gone isn't waited for. Otherwise a stop (STOPPING) propagates, as in any reading,
        and any other failure is only noted (note_failure)."""
        counting: Callable[[], object] | None = getattr(bot, "count_kills", None)
        held: object = getattr(bot, "_once", "")
        if quiet:
            vars(bot)["_once"] = "end"
        try:
            if counting is not None:
                counting()
            self.update(bot, force=True)
        except STOPPING:
            if not quiet:
                raise                   # a stop, a death or a lost agent is the caller's to see
        except Exception as e:  # noqa: BLE001 - a counting convenience: never in the way of a trip or an end
            if not quiet:
                note_failure(bot, "the run's statistics", e)
        finally:
            if quiet:
                vars(bot)["_once"] = held

    def note_assistant_kills(self, n: int) -> None:
        """A secret room visit's assistant killed n monsters (not kills of ours: counted apart)."""
        with self.lock:
            part = self._part() or self.parts[self.main]     # (a Stop during a pause leaves no activity)
            part.assistant_kills += n

    def note_chest(self) -> None:
        """The bot opened a treasure chest (its loot comes in with the bag's next reading)."""
        with self.lock:
            part = self._part()
            if part is not None and self.doing == FARMING:
                part.chests += 1
                if self.farm_map is not None:
                    self.by_map.setdefault(self.farm_map, _MapPart()).chests += 1

    def on_map(self, mid: int | None) -> None:
        """A farm of map mid begins (None: it is over). From now on what farming gains on that map
        is also counted for it, map by map."""
        with self.lock:
            self._count_map_time(self.clock.time(), self.map_on)
            self.farm_map = int(mid) if mid else None
            self.map_on = self.farm_map is not None      # a farm begins where it farms
            if self.farm_map is not None:
                self.by_map.setdefault(self.farm_map, _MapPart())

    def leave_map(self, mid: int | None) -> None:
        """A trip sets out from map mid: the farmed map's time is counted up to now if we were on it,
        and none of the trip is (nothing may be read on the way: a death's way back, a flight to town,
        then the first reading back on the map). The same for a danger zone visit under way."""
        with self.lock:
            now = self.clock.time()
            self._count_map_time(now, mid is not None and mid == self.farm_map)
            self._count_zone_time(now, mid is not None and mid == self.zone_map)
            self.map_on = self.zone_on = False

    def _on_the_farm(self, mid: int | None, left: bool = False) -> _MapPart | None:
        """The farmed map's part when a reading made on map mid counts for it: farming, on it. left:
        for the kills and deaths, also the first reading after the game took us off it with no trip begun
        (map_on is still true: a death sends us to town, a stone or a kick elsewhere): the death and the
        kills before it happened on the farmed map, not in the town they are read in. Not the bag: what
        it changes in town (a purchase, a sale) is no farm's."""
        if self.farm_map is None or self.doing != FARMING or (mid != self.farm_map and not (left and self.map_on)):
            return None
        return self.by_map.setdefault(self.farm_map, _MapPart())

    def _count_map_time(self, now: float, on_it: bool) -> None:
        """The time since the last count goes to the farmed map when we were farming on it at both
        ends (on_it: now). A time before the last count changes nothing: going back to it would count
        the time between twice (a game read for minutes, with pauses and resumes inside the reading,
        once counted 4 hours of map in an 8 minute run)."""
        if now < self.map_since:
            return
        if self.farm_map is not None and self.doing == FARMING and on_it and self.map_on:
            self.by_map.setdefault(self.farm_map, _MapPart()).seconds += now - self.map_since
        self.map_since, self.map_on = now, on_it

    # ------------------------------------------------------------ danger zones
    def note_walk(self, counts: Mapping[str, int]) -> None:
        """What the agent counted of our casts on the move since the last time (WALK_COUNTS)."""
        with self.lock:
            _add((self._part() or self.parts[self.main]).walk, counts)       # (a dungeon's farm is the tool's, not the field's)

    def note_zone_in(self, mid: int) -> None:
        """A visit of a danger zone on map mid begins: the character farms inside it (engine/zonefarm),
        or on a map poisoned all over (engine/poisonmap). One already under way goes on (its
        protection changed: the talent's beast, or back)."""
        with self.lock:
            if self.zone_map is not None:
                return
            now = self.clock.time()
            self._count_map_time(now, mid == self.farm_map)     # (a look too: on it from here)
            self.zone_map, self.zone_since, self.zone_on = mid, now, True
            self.parts.setdefault(FARMING, _Part()).zone_entries += 1

    def note_zone_out(self, low_power: bool = False, gone: bool = False) -> None:
        """The visit under way ends (none: nothing): one leave, for low fusion power or for anything
        else. gone: the time since the last look isn't counted (a death: when it came isn't known)."""
        with self.lock:
            if self.zone_map is None:
                return
            now = self.clock.time()
            self._count_zone_time(now, self.zone_on and not gone)
            if self.zone_map == self.farm_map and not gone:
                # the visit was on the farmed map up to here: the map's time too (the walk off a
                # poisoned map ends on another, with no look on the way)
                self._count_map_time(now, self.map_on)
            part = self.parts.setdefault(FARMING, _Part())
            if low_power:
                part.zone_leaves_power += 1
            else:
                part.zone_leaves_other += 1
            self.zone_map = None

    def note_zone_stop(self) -> None:
        """The player's Stop during a visit: its time up to now, and no leave - the character is
        left inside."""
        with self.lock:
            self._count_zone_time(self.clock.time(), self.zone_on)
            self.zone_map = None

    def _count_zone_time(self, now: float, on_it: bool) -> None:
        """As _count_map_time, for the time of a danger zone visit: the time since the last count,
        when we were on its map at both ends and farming (no pause, job or trip), never backwards."""
        if now < self.zone_since:
            return
        if self.zone_map is not None and self.doing == FARMING and on_it and self.zone_on:
            self.parts.setdefault(FARMING, _Part()).zone_seconds += now - self.zone_since
        self.zone_since, self.zone_on = now, on_it

    def note_sheet(self, sheet: dict[str, Any] | None) -> None:
        with self.lock:
            self._note_sheet(sheet)

    def _note_sheet(self, sheet: dict[str, Any] | None) -> None:
        left = drop_left(sheet)
        if left is not None:
            # the drop time used from what the game said, not from its age: the same sheet read again
            # later is older, not a drop time that fell (in town, in a dungeon it doesn't)
            said: object = (sheet or {}).get("drop_seconds")
            if _whole(said):
                self._count_drop(said)
            self.drop_left, self.drop_at = left, self.clock.time()
        if not sheet or not _whole(sheet.get("level", -1)) or sheet.get("level", -1) < 0:
            return
        # a number the sheet gave as null or text is no reading (-1): one bad field costs only itself
        cur: dict[str, int] = {k: v if _whole(v) else -1
                               for k, v in ((k, sheet.get(k, -1)) for k in ("contribution", "xp_needed", "level", "merit"))}
        prev = self.sheet
        part = self._part()
        if prev is None:
            self.sheet0 = dict(cur)
        elif cur == prev:
            return
        elif part is not None:
            for k in ("contribution", "merit"):
                if cur[k] >= 0 and prev[k] >= 0:
                    part.gains[k] += cur[k] - prev[k]
            if cur["level"] == prev["level"]:
                if cur["xp_needed"] >= 0 and prev["xp_needed"] >= 0:
                    part.xp += max(0, prev["xp_needed"] - cur["xp_needed"])
                    part.xp_lost += max(0, cur["xp_needed"] - prev["xp_needed"])
            elif cur["level"] > prev["level"]:
                part.levels += cur["level"] - prev["level"]
                if prev["xp_needed"] >= 0:
                    part.xp += prev["xp_needed"]
        self.sheet = cur

    def _count_drop(self, left: int) -> None:
        """The drop time used: each fall of the drop time left the game says while the run isn't paused (what the
        player farms by hand isn't the run's; a job on the way is farming's tail, the drop time runs
        on a few minutes after the monsters). A small rise is a reading's rounding and changes
        nothing; a big one, or a reading on another game day, is the day starting again, counted from
        anew."""
        base = self.drop_base
        day = game_day_of(self.clock.time())
        if base is None or self.doing is None or left > base + DROP_RESET or day != self.drop_day:
            self.drop_base, self.drop_day = left, day
        elif left < base:
            self.drop_used += base - left
            self.drop_base = left

    def drop_stop(self, margin: float | None) -> None:
        """The run ends `margin` seconds before the drop time is out (None: not with the drop time):
        Time remaining counts down to it too."""
        with self.lock:
            self.drop_margin = margin

    def _drop_end(self, end: float) -> float | None:
        """The clock time the drop time stops the run at, from the last sheet seen (counted down
        since while farming), or None."""
        if self.drop_margin is None or self.drop_left is None:
            return None
        left = self.drop_left - self.drop_margin
        if self.doing == FARMING and self.map_on:
            left -= max(0.0, end - self.drop_at)       # (not on a trip, in town: it doesn't fall there)
        return end + max(0.0, left)

    def moved(self, how: str, item: str, n: int) -> None:
        """The bot moved n of item itself: how is one of MOVES (thrown, sold, stored, bought,
        withdrawn)."""
        with self.lock:
            part = self._part() or self.parts[self.main]
            if n > 0 and how in part.moved:
                if how in OUT:  # by the bag's own spelling: a script's sell or deposit line may write it otherwise
                    item = next((name for name in (*self.bag, *(self.bag0 or {})) if name.lower() == item.lower()), item)
                part.moved[how][item] = part.moved[how].get(item, 0) + int(n)

    def after_list_begins(self) -> None:
        """The After farming list starts, or the run's script's on_stop: from now on the shards sold or
        stored also count in the farm's record, never more than the farm picked up (in all its parts,
        for a run carried on). Once a run; what the farm's record says before is not changed."""
        left = _left_over(self.profile or self.character, self.chain, start_stamp(self.started))
        with self.lock:
            if self.after_base is None:
                self.after_base = {key: {how: dict(part.moved[how]) for how in AFTER}
                                   for key, part in self.parts.items()}
                self.left_over = left

    def _count_after(self, record: str, moved: dict[str, dict[str, int]], picked: Mapping[str, int]) -> None:
        """Into the farm record's own moved: the shards sold or stored since the After farming list or
        on_stop began, as far as what was picked up and not yet thrown, sold or stored goes. They come
        from the other activities, whose arnebia stays with the job that sold, and from a script's own
        sell and deposit lines, which are in the farm's moves already and are held to the same."""
        if record != FARMING or self.after_base is None:
            return
        own = self._own_since(moved)          # (taken out of `moved`, to be counted with the others)
        room = dict(self.left_over)           # shard (lower case) -> how many of the farm's are left
        names: dict[str, str] = {}
        for n, v in picked.items():
            if is_shard(n):
                names[n.lower()] = n
                room[n.lower()] = room.get(n.lower(), 0) + v
        for how in OUT:
            for n, v in moved.get(how, {}).items():
                if n.lower() in room:
                    room[n.lower()] -= v
        for how in AFTER:
            for n, v in [*own.get(how, {}).items(), *self._others_since(how)]:
                low = n.lower()
                take = min(v, room.get(low, 0))
                if take > 0:
                    items = moved.setdefault(how, {})
                    name = names.get(low, n)
                    items[name] = items.get(name, 0) + take
                    room[low] -= take
            if how in moved and not moved[how]:
                del moved[how]

    def _own_since(self, moved: dict[str, dict[str, int]]) -> dict[str, dict[str, int]]:
        """Takes out of the farm's `moved` the shards it sold or stored itself since after_base (a
        script's lines), and gives them."""
        base = (self.after_base or {}).get(FARMING, {})
        own: dict[str, dict[str, int]] = {}
        for how in AFTER:
            items = moved.get(how, {})
            for n, v in list(items.items()):
                before = base.get(how, {}).get(n, 0)
                if is_shard(n) and v > before:
                    own.setdefault(how, {})[n] = v - before
                    items[n] = before
                    if not before:
                        del items[n]
        return own

    def _others_since(self, how: str) -> Generator[tuple[str, int], None, None]:
        """(item, how many) the other activities sold or stored (how) since after_base."""
        base = self.after_base or {}
        for key, part in self.parts.items():
            if key != FARMING:
                before = base.get(key, {}).get(how, {})
                for n, v in part.moved[how].items():
                    yield n, v - before.get(n, 0)

    def deadline(self, at: float) -> None:
        """The run ends at clock time `at` at the latest: its time limit, the clock time its plan
        stops at, or the daily stop. The earliest one is what Time remaining counts down to."""
        with self.lock:
            if at > 0 and at not in self.deadlines:
                self.deadlines.append(at)

    def ends_at(self) -> float | None:
        with self.lock:
            return min(self.deadlines) if self.deadlines else None

    # ------------------------------------------------------------ what the run is doing
    def switch(self, bot: Parts | None, doing: str | None) -> None:
        """From now on gains go to `doing` (None: nowhere, as while paused). The bag and sheet are
        read first, so what came before goes to the activity it came in."""
        if doing == self.doing:
            return
        if bot is not None:
            self.update(bot, force=True)        # outside the lock: it reads the game
        with self.lock:
            now = self.clock.time()
            self._count_map_time(now, self.map_on)       # (where we are hasn't changed)
            self._count_zone_time(now, self.zone_on)
            if self.doing is None:
                self.paused_s += now - self.since
            else:
                self.parts[self.doing].seconds += now - self.since
            self.since = now
            self.doing = doing
            if doing is not None:
                self.parts.setdefault(doing, _Part())
            with self.combat.lock:
                self.combat.on = doing == FARMING

    def pause(self, bot: Parts | None) -> None:
        if self.doing is not None:
            self.before_pause = self.doing
            self.switch(bot, None)

    def resume(self, bot: Parts | None) -> None:
        if self.doing is None:
            self.switch(bot, self.before_pause)

    @contextlib.contextmanager
    def activity(self, bot: Parts, name: str) -> Generator[None, None, None]:
        """Inside the with block gains go to name (a TOOLS key), then back to where they went."""
        before = self.doing
        self.switch(bot, name)
        try:
            yield
        finally:
            try:
                self.switch(bot, before)
            except Exception as e:      # stopping, or the game gone: switch back without a reading
                carry_on(e, "the results after " + name)
                self.switch(None, before)

    # ------------------------------------------------------------ results
    def result(self) -> Record:
        """The run's own record (farming, or the job it was), a plain dict: what gets saved,
        added up and shown. A copy of its own, taken under the lock."""
        with self.lock:
            return copy.deepcopy(self._record(self.main))

    def results(self) -> list[Record]:
        """Every record of the run: its own, then one for each other job it did on the way
        (chores before farming, the Gem Maker inside a script). Copies, all from one moment."""
        with self.lock:
            out = [self._record(self.main)]
            for key, part in self.parts.items():
                if key != self.main and part.busy():
                    out.append(self._record(key))
            return copy.deepcopy(out)

    def _record(self, key: str) -> Record:
        part = self.parts.get(key) or _Part()
        end = self.ended or self.clock.time()
        seconds = part.seconds + (end - self.since if self.doing == key else 0.0)
        changes = {n: d for n, d in part.changes.items() if d}
        moved = {m: {n: v for n, v in items.items() if v} for m, items in part.moved.items()}
        moved = {m: items for m, items in moved.items() if items}
        picked: dict[str, int] = {}
        used: dict[str, int] = {}
        for n in set(changes) | {n for items in moved.values() for n in items}:
            if n.lower() == ARNEBIA:
                continue
            v = (changes.get(n, 0) + sum(moved.get(m, {}).get(n, 0) for m in OUT)
                 - sum(moved.get(m, {}).get(n, 0) for m in IN))
            if v > 0:
                picked[n] = v
            elif v < 0:
                used[n] = -v
        s1: dict[str, Any] = self.sheet or {}
        farming = key == FARMING
        self._count_after(key, moved, picked)     # (after `picked`: that is the farm's own)
        inside = part.zone_seconds
        if farming and self.doing == FARMING and self.zone_map is not None and self.zone_on:
            inside += max(0.0, end - self.zone_since)        # (the visit under way, as by_map's map)
        rec: Record = {
            "character": self.character,
            **({"profile": self.profile} if self.profile else {}),
            # why it stopped, once it has: the run's own record alone, its jobs didn't end it
            **({"why": self.why} if self.why and key == self.main else {}),
            "run": self.title if key == self.main else tool_name(key),
            "kind": FARMING if farming else TOOL,
            "start": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.started)),
            "minutes": round(seconds / 60.0, 1),
            "kills": part.kills, "deaths": part.deaths, "chests": part.chests,
            "assistant_kills": part.assistant_kills,
            "zone_entries": part.zone_entries, "zone_minutes": round(inside / 60.0, 1),
            "zone_leaves_power": part.zone_leaves_power, "zone_leaves_other": part.zone_leaves_other,
            **(part.walk if part.walk["own_casts"] else {}),
            "arnebia": sum(d for n, d in changes.items() if n.lower() == ARNEBIA),
            "shards": {n: d for n, d in changes.items() if is_shard(n)},
            "items": {n: d for n, d in changes.items() if n.lower() != ARNEBIA and not is_shard(n)},
            "picked": picked, "used": used, "moved": moved,
            "arnebia_in": part.arnebia_in, "arnebia_out": part.arnebia_out,
            "contribution": part.gains["contribution"], "merit": part.gains["merit"],
            "experience": part.xp, "experience_lost": part.xp_lost, "levels": part.levels,
            "level": s1.get("level", -1), "xp_needed": s1.get("xp_needed", -1),
        }
        if self.chain:
            rec["chain"] = self.chain
        if farming:
            # what the run's own selling jobs brought in, from loot farming picked up
            rec["sales"] = sum(p.arnebia_in for k, p in self.parts.items() if k in SELLING)
            paid: dict[str, dict[str, int]] = {}
            for k in (FARMING, RESTOCK):
                if k in self.parts:
                    _add_purchases(paid, purchases(self.parts[k].moved["bought"], self.shop_prices))
            rec["purchases"] = paid
            rec["maps"] = list(self.maps)
            rec["by_map"] = self._by_map(end)
            # the farming time: on the maps farmed, not the trips, the town or the waits between
            on_maps = sum(float(m["minutes"]) for m in rec["by_map"].values())
            if not on_maps and part.kills:
                on_maps = seconds / 60.0     # fights with no farm of its own (following a player)
            rec["farm_minutes"] = round(min(on_maps, seconds / 60.0), 1)
            rec["drop_minutes"] = round(self.drop_used / 60.0, 1) if self.drop_base is not None else None
            rec["combat"] = self.combat.result()
            rec["shard_value"] = sum(v * self.prices.get(n.lower(), 0) for n, v in picked.items() if is_shard(n))
        else:
            rec["tool"] = key
        if key == self.main:
            paused = self.paused_s + (end - self.since if self.doing is None else 0.0)
            rec["paused_minutes"] = round(paused / 60.0, 1)
            # Time remaining: to the earliest end (a pause doesn't move it - a plan's time limit
            # and its stop time are both clock times), none known: None; a finished run: 0.
            ends = self.ends_at()
            drop_end = self._drop_end(end) if key == FARMING else None
            if drop_end is not None:
                ends = drop_end if ends is None else min(ends, drop_end)
            if self.ended is not None:
                rec["remaining_minutes"] = 0.0
            elif ends is not None:
                rec["remaining_minutes"] = round(max(0.0, ends - end) / 60.0, 2)
            else:
                rec["remaining_minutes"] = None
        return rec

    def _by_map(self, end: float) -> dict[str, dict[str, Any]]:
        """The record's map by map part: {map id: its numbers}, the time on the map farmed now
        counted up to `end`."""
        out: dict[str, dict[str, Any]] = {}
        for mid, mp in self.by_map.items():
            rec = mp.record()
            if mid == self.farm_map and self.doing == FARMING and self.map_on:
                rec["minutes"] = round((mp.seconds + max(0.0, end - self.map_since)) / 60.0, 1)
            if rec["minutes"] or rec["kills"]:
                out[str(mid)] = rec
        return out

    def finish(self, bot: Parts | None = None) -> None:
        if bot is not None:
            self.update(bot, force=True)
        with self.lock:
            self.ended = self.clock.time()

    def save(self) -> None:
        """The run's records appended to results/<character>.jsonl, once. Only a save that went
        through counts as that once: a failed one (a full disk) cuts the file back to where it was,
        so no half record is left, raises, and can be tried again."""
        with self.lock:
            if self.saved or self.saving:
                return                   # once only: a second save would count the run's usage twice
            self.saving = True           # taken under the lock, so two threads can't both go on
            records = self.results()
        try:
            lines = [json.dumps(r, ensure_ascii=False) + "\n" for r in _worth(records)]
            if lines:
                who = self.profile or self.character
                adopt_old_file(who)        # (once; a file another program held is moved now, if it can be)
                with json.lock_for(file_of(who)):
                    # the old file still there (it couldn't be moved): written to, so the history stays
                    # in one file - a new one beside it would have kept the old one from ever moving
                    path = _readable(who)
                    with json.lock_for(path):
                        os.makedirs(RESULTS, exist_ok=True)
                        _append_whole(path, "".join(lines))
        except BaseException:
            with self.lock:
                self.saving = False      # nothing was kept: it can be tried again
            raise
        with self.lock:
            self.saved = True
            self.saving = False
        self._drop_checkpoint()

    def live_results(self) -> list[Record]:
        """results() for a window or a message that adds them to the saved ones (runs()): none once the
        run is saved, or while it is being saved - its records are in the file by then, and would be
        counted twice."""
        with self.lock:
            if self.saved or self.saving:
                return []
            return self.results()


def _sold_or_stored(r: Record) -> bool:
    moved: dict[str, dict[str, int]] = r.get("moved") or {}
    return any(moved.get(how) for how in AFTER)


def _worth(records: list[Record]) -> list[Record]:
    """The records worth keeping: not one of a run where nothing happened (a script that only ran
    the chores), which would only clutter the history."""
    out: list[Record] = []
    for r in records:
        empty = not (r.get("kills") or r.get("deaths") or r.get("arnebia") or r.get("picked") or r.get("used")
                     or r.get("contribution") or r.get("experience") or r.get("experience_lost")
                     or r.get("merit") or r.get("chests") or r.get("levels") or r.get("zone_entries")
                     or r.get("assistant_kills")
                     # (a run carried on inside its After list farms nothing: what it sold or stored)
                     or (r.get("kind") == FARMING and _sold_or_stored(r)))
        if empty and (_num(r.get("minutes")) < 0.5 or len(records) > 1):
            continue
        out.append(r)
    return out


# ---------------------------------------------------------------- a run that never ended
# A run's records are saved once, when it ends. While it runs (keep_going) they are also kept in
# results/<character file>.<start>.running, written whole or not at all, and taken away by save().
# One still there at the next start belongs to a run that never got to save: recover() adds its
# records to the character's results (once: a record already there, from a save that was cut just
# before the file went, is not added again) and takes the file away.
_live: set[str] = set()      # the checkpoints of the runs going in this program: not recover()'s to take


def _checkpoint_file(who: str, started: float) -> str:
    return file_of(who)[:-len(".jsonl")] + "." + time.strftime("%Y-%m-%d_%H-%M-%S", time.localtime(started)) + RUNNING


def _identity(r: Mapping[str, Any]) -> tuple[str, str, str]:
    return str(r.get("start")), str(r.get("run")), str(r.get("kind"))


def _known(path: str) -> set[tuple[str, str, str]]:
    """The (start, run, kind) of every record already in a results file."""
    found: set[tuple[str, str, str]] = set()
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if json.is_object(r):
                    found.add(_identity(r))
    except OSError:
        pass
    return found


def recover() -> int:
    """At the start: the records of the runs that never ended (see above) put into their
    characters' results. How many were added."""
    try:
        names = sorted(n for n in os.listdir(RESULTS) if n.endswith(RUNNING))
    except OSError:
        return 0
    return sum(_recover_one(os.path.join(RESULTS, n)) for n in names if os.path.join(RESULTS, n) not in _live)


def _recover_one(path: str) -> int:
    try:
        raw: object = json.read(path)
    except (OSError, ValueError):
        return 0                         # not ours to judge: left where it is
    who = raw.get("who") if json.is_object(raw) else None
    kept = raw.get("records") if json.is_object(raw) else None
    if not isinstance(who, str) or not json.is_array(kept):     # (no name: the unnamed results, as save() puts them)
        return 0
    records = [r for r in kept if json.is_object(r) and _record(json.dumps(r)) is not None]
    for r in records:
        if r.get("remaining_minutes") is not None:
            r["remaining_minutes"] = 0.0     # whatever it had left, it is over
    records = _worth(records)
    added = 0
    try:
        adopt_old_file(who)
        with json.lock_for(file_of(who)):
            target = _readable(who)
            with json.lock_for(target):
                have = _known(target)
                fresh = [r for r in records if _identity(r) not in have]
                if fresh:
                    os.makedirs(RESULTS, exist_ok=True)
                    _append_whole(target, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in fresh))
                added = len(fresh)
        filelock.delete(path)
    except FileNotFoundError:
        pass                             # taken away meanwhile
    except OSError as e:                 # the next start tries again
        carry_on(e, "recovering the results of a run that never ended")
        return 0
    return added


def _append_whole(path: str, text: str) -> None:
    """Append text to path whole or not at all: on a failed write the file is cut back to its old
    length (best effort), so a full disk leaves no half line behind for the next save to follow."""
    with open(path, "a", encoding="utf-8") as f:
        start = f.tell()
        try:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            try:
                f.truncate(start)
            except (OSError, ValueError):
                pass
            raise


def doing(bot: Parts, name: str) -> contextlib.AbstractContextManager[None]:
    """`with stats.doing(bot, "gem_maker"):` - what the block does goes to that job, not to
    farming (a run that keeps no results: nothing)."""
    tally: Tally | None = getattr(bot, "tally", None)
    return tally.activity(bot, name) if tally is not None else contextlib.nullcontext()


def zone_entered(bot: Parts, mid: int) -> None:
    """The bot farms inside a danger zone of map mid from now on (or on a map poisoned all over):
    tell the results (a run that keeps none: nothing)."""
    tally: Tally | None = getattr(bot, "tally", None)
    if tally is not None:
        tally.note_zone_in(mid)


def zone_left(bot: Parts, low_power: bool = False, gone: bool = False) -> None:
    """The visit of a danger zone under way, if any, is over (Tally.note_zone_out)."""
    tally: Tally | None = getattr(bot, "tally", None)
    if tally is not None:
        tally.note_zone_out(low_power, gone)


def zone_farm_over(bot: Parts) -> None:
    """The farm ends with a danger zone visit under way: a leave, for other than low power. A player's
    Stop counts none while the character is on the zone's map (it is left inside), only the time. Read
    where we are first: fled to town meanwhile, the time there is no time inside."""
    tally: Tally | None = getattr(bot, "tally", None)
    if tally is None or tally.zone_map is None:
        return
    tally.settle(bot, quiet=True)
    if bot.stop_event.is_set() and tally.zone_on:
        tally.note_zone_stop()
    else:
        tally.note_zone_out()


def moved(bot: Parts, how: str, item: str, n: int) -> None:
    """The bot moved n of item itself (thrown, sold, stored, bought, withdrawn): tell the results.
    The bag is read at once, so the arnebia the move took or brought is counted apart from
    anything that comes after."""
    tally: Tally | None = getattr(bot, "tally", None)
    if tally is not None and n:
        reading(bot)
        tally.moved(how, item, n)


def reading(bot: Parts) -> None:
    """Read the bag for the results now, so what happens next is counted on its own (around a
    trip or a trade: a fare or a purchase never cancels out loot picked up before it)."""
    tally: Tally | None = getattr(bot, "tally", None)
    if tally is not None:
        tally.update(bot, force=True)          # (a failed reading is noted there, never raised)


# ---------------------------------------------------------------- history
# A character's results are in results/<its settings file's name>.jsonl (Name--S1--41.jsonl): the
# name alone put two characters of one name, on two servers, in one file. The file a character had
# under its name alone (Name.jsonl) becomes its own the first time it is logged in or farms
# (adopt_old_file), all of its history with it; until then it is read as the character's.
def _stem(who: str) -> str:
    from . import settings
    return os.path.basename(settings.profile_path(who))[:-5] if who else ""


def file_of(who: str) -> str:
    """The results file of a character: its settings key's own, or a name's (an older key)."""
    return os.path.join(RESULTS, (_stem(who) or paths.safe_name(who)) + ".jsonl")


def _old_files(who: str) -> list[str]:
    """The files a character's results were in before, the newest kind first: its key without the
    server (a run whose server couldn't be read: Name--41.jsonl), then its name alone (Name.jsonl).
    None for a name-only key. As a profile is found (settings._load_profile)."""
    from . import settings
    if not settings.is_character_profile(who):
        return []
    name, server, entity_id = settings.profile_name(who), settings.profile_server(who), settings.profile_id(who)
    found = [file_of(settings.character_profile(name, entity_id))] if server and entity_id else []
    found.append(os.path.join(RESULTS, paths.safe_name(name) + ".jsonl"))
    own = file_of(who)
    return [p for p in found if p != own]


def _readable(who: str) -> str:
    """The file to read a character's results from: its own, or an older one not taken yet."""
    own = file_of(who)
    if os.path.exists(own):
        return own
    return next((p for p in _old_files(who) if os.path.exists(p)), own)


def adopt_old_file(who: str) -> bool:
    """The character's name-only results file becomes its own (renamed, history and all) - once,
    when it is logged in or farms for the first time since. The first character of that name to come
    takes it; another one of the same name, on another server, starts its own. A file another
    program holds can't be moved: it stays the one the runs write to (save) and is moved the next
    time. Both there (an older copy came back, or a move failed half way): the old records go in
    first, those already there once, and the old file is removed. True if anything moved."""
    own = file_of(who)
    moved = False
    for old in _old_files(who):
        # the old file is locked too: another character of the same name may be writing to it
        with json.lock_for(own), json.lock_for(old):
            if not os.path.exists(old):
                continue
            try:
                if not os.path.exists(own):
                    # the app holds its own data files open (filelock): its own move lets go first
                    filelock.move(old, own)
                    filelock.acquire(own)
                else:
                    _merge(old, own)
                moved = True
            except OSError as e:       # held by another program a moment: the next time does it
                carry_on(e, "moving the results to the character's own file")
    return moved


def _merge(old: str, own: str) -> bool:
    """The old file's records ahead of the own file's (they are older), none twice; then the old
    file goes. A failure on the way leaves both whole (the own file is written to a copy first)."""
    # surrogateescape: bytes that aren't text are copied as they are
    with open(old, encoding="utf-8-sig", errors="surrogateescape") as f:
        before = [line.rstrip("\n") + "\n" for line in f if line.strip()]
    with open(own, encoding="utf-8-sig", errors="surrogateescape") as f:
        after = [line.rstrip("\n") + "\n" for line in f if line.strip()]
    have = {line.strip() for line in after}
    added = [line for line in before if line.strip() not in have]
    if added:
        copy_path = own + ".merging"
        with open(copy_path, "w", encoding="utf-8", errors="surrogateescape") as f:
            f.writelines(added + after)
            f.flush()
            os.fsync(f.fileno())
        held = filelock.release(own)         # (the app holds its data files open: a replace needs it let go)
        try:
            os.replace(copy_path, own)
        finally:
            if held:
                filelock.acquire(own)
    filelock.delete(old)
    return True


def characters() -> list[str]:
    """Every character with results: its settings key when its file is one of theirs, else the
    name of an older file."""
    from . import settings
    try:
        stems = sorted(f[:-6] for f in os.listdir(RESULTS) if f.endswith(".jsonl"))
    except OSError:
        return []
    keys = {_stem(k): k for k in settings.profiles() if settings.is_character_profile(k)}
    return [keys.get(s, s) for s in stems]


def runs(character: str, since: float | None = None, kind: str | None = FARMING,
         until: float | None = None) -> list[Record]:
    """Saved records of a character, oldest first; since/until = the clock times a run must have
    started in (from since, before until); kind = FARMING, TOOL or None for both."""
    every: list[Record] = []
    seen: set[str] = set()
    restocks: dict[str, dict[str, Any]] = {}       # a run's start -> what its own restocking bought
    try:
        # utf-8-sig: a byte order mark at the start made the first record unreadable, and it was lost
        # errors: a byte that isn't text spoils its own line only, not the whole history
        with open(_readable(character), encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                r = _record(line)
                if r is None:
                    continue
                key = line.strip()
                if key in seen:
                    continue            # the same record written twice: its kills and usage count once
                seen.add(key)
                every.append(r)
    except OSError:
        pass
    # a run carried on after an interruption is one run: none of its parts is put apart for not farming
    chained = {str(r["chain"]) for r in every if r.get("chain")}
    out: list[Record] = []
    for r in every:
        if not r.get("chain") and str(r.get("start")) not in chained:
            settle_kind(r)
        if r.get("tool") == RESTOCK:
            _add_purchases(restocks.setdefault(str(r.get("start")), {}), _bought(r))
        if kind is not None and r.get("kind") != kind:
            continue
        if since is not None or until is not None:
            started = start_time(r)
            if started is None or (since is not None and started < since) \
                    or (until is not None and started >= until):
                continue        # (a record whose start can't be read can't be in a period)
        out.append(r)
    for r in out:
        if r.pop("restock_apart", False):
            _add_purchases(r["purchases"], restocks.get(str(r.get("start"))))
    return out


def game_day_of(t: float) -> str:
    """The game's day ("2026-11-08") a clock time falls on: its days run from 00:00 GMT to 00:00
    GMT, when the drop time starts again - a night farmed across the computer's midnight is one day."""
    return time.strftime("%Y-%m-%d", time.gmtime(t))


def days(character: str, kind: str | None = FARMING) -> list[str]:
    """The game days ("2026-11-08") a character has runs on, newest first: the day each run started."""
    found = {game_day_of(t) for t in (start_time(r) for r in runs(character, kind=kind)) if t is not None}
    return sorted(found, reverse=True)


def day_bounds(day: str) -> tuple[float, float]:
    """(start, end) of a game day ("2026-11-08") as clock times: its 00:00 GMT and the next one."""
    start = float(calendar.timegm(time.strptime(day, "%Y-%m-%d")))
    return start, start + 86400.0


def _record(line: str) -> Record | None:
    """One line of a results file as a record, or None for one that isn't one: not JSON, not an
    object, or with fields of the wrong shape. One bad line costs only itself, never the report."""
    try:
        raw = json.loads(line)
    except ValueError:
        return None
    if not json.is_object(raw):
        return None
    try:
        r = upgrade(raw)
    except (ValueError, AttributeError, TypeError):
        return None
    return r if _sound(r) else None


def _counts(v: object) -> bool:
    """{name: number}, or nothing."""
    return v is None or (json.is_object(v) and all(
        isinstance(n, (int, float)) and not isinstance(n, bool) for n in v.values()))


SIDE_COUNTS = ("hits", "misses", "crits", "breaks", "normals", "damage")
SKILL_COUNTS = ("uses", "hits", "misses", "crits", "damage", "healed")
SIDE_HITS = ("best", "best_normal", "best_crit", "best_break", "last", "last_crit", "last_break")


def _side_sound(side: object) -> bool:
    """One direction of the damage block: counts that are numbers, hits that carry a damage."""
    if side is None:
        return True
    if not json.is_object(side):
        return False
    if not all(k not in side or _is_num(side[k]) for k in SIDE_COUNTS):
        return False
    for k in SIDE_HITS:
        hit: object = side.get(k)
        if hit is not None and not (json.is_object(hit) and _is_num(hit.get("damage"))
                                    and (hit.get("target") is None or json.is_object(hit["target"]))):
            return False
    monsters: object = side.get("by_monster")
    return monsters is None or (json.is_object(monsters)
                                and all(json.is_object(m) and _side_sound(m) for m in monsters.values()))


def _combat_sound(c: object) -> bool:
    """The damage block (a run's combat) has the shape the reports and add_up read: objects where
    they take objects, numbers where they add."""
    if c is None:
        return True
    if not json.is_object(c):
        return False
    if not (_side_sound(c.get("given")) and _side_sound(c.get("received"))):
        return False
    kill: object = c.get("last_kill")
    if kill is not None and not json.is_object(kill):
        return False
    skills: object = c.get("skills")
    if skills is not None and not (json.is_object(skills) and all(
            json.is_object(row) and all(k not in row or _is_num(row[k]) for k in SKILL_COUNTS) for row in skills.values())):
        return False
    heals: object = c.get("heals")
    return heals is None or (json.is_object(heals) and all(
        h is None or (json.is_object(h) and all(h.get(k) is None or _is_num(h[k]) for k in ("amount", "times")))
        for h in heals.values()))


NUMBERS = ("contribution", "merit", "experience", "experience_lost", "levels", "arnebia", "paused_minutes",
           "shard_value", *ZONE_COUNTS, *WALK_COUNTS)     # the report adds and compares these


def _sound(r: Record) -> bool:
    """The record's tables have the shape the reports read."""
    return (all(r.get(k) is None or _is_num(r[k]) for k in NUMBERS if k in r)
            and (r.get("run") is None or isinstance(r["run"], str))
            and _combat_sound(r.get("combat"))
            and all(_counts(r.get(k)) for k in ("shards", "items", "picked", "used"))
            and all(r.get(k) is None or (json.is_object(r[k]) and all(json.is_object(v) and _counts(v) for v in r[k].values()))
                    for k in ("moved", "purchases"))
            and (r.get("by_map") is None or (json.is_object(r["by_map"])
                                             and all(str(k).isdecimal() and json.is_object(v) and _counts(v.get("shards"))
                                                     for k, v in r["by_map"].items()))))


def start_time(r: Record) -> float | None:
    """When the run started, as a clock time, or None when its "start" can't be read."""
    try:
        return time.mktime(time.strptime(str(r.get("start")), "%Y-%m-%d %H:%M:%S"))
    except (ValueError, OverflowError):
        return None


def tool_name(key: str) -> str:
    """A job's name as the player reads it ("Gem Maker" for "gem_maker")."""
    return _(TOOLS.get(key) or key)


def tool_of(title: str | None) -> str | None:
    """The TOOLS key of a run title ("Gem Maker", "Gem Maker check"), or None."""
    t = (title or "").strip().lower()
    for key, name in TOOLS.items():
        if any(t.startswith(n.lower()) for n in (name, _(name))):
            return key
    return None


def upgrade(r: Record) -> Record:
    """A record as this version writes it. Records from before kept no kind (a Gem Maker run
    read as farming) and only the bag's net change (picked up = gained, used up = lost)."""
    if "kind" not in r:
        tool = tool_of(r.get("run"))
        r["kind"] = TOOL if tool else FARMING
        if tool:
            r["tool"] = tool
    if "picked" not in r:
        net: dict[str, int] = dict(r.get("shards") or {})
        net.update(r.get("items") or {})
        r["picked"] = {n: d for n, d in net.items() if d > 0}
        r["used"] = {n: -d for n, d in net.items() if d < 0}
        r["moved"] = {}
    if "arnebia_in" not in r:
        # from before the arnebia was kept both ways: only its net change is known
        change: object = r.get("arnebia", 0)
        whole = change if _whole(change) else 0
        r["arnebia_in"], r["arnebia_out"] = max(0, whole), max(0, -whole)
        r["earnings_from_net"] = True
    if r["kind"] == FARMING and "purchases" not in r:
        # from before they were kept: what the bot bought, at the shops' fixed prices. A net change
        # has the purchases in it already. The run's own restocking is a record apart (runs adds it).
        r["purchases"] = {} if r.get("earnings_from_net") else _bought(r)
        r["restock_apart"] = True
    if r["kind"] == FARMING:
        _farm_time(r)
    for k in ZONE_COUNTS:
        r.setdefault(k, 0)       # (from before the danger zones were counted)
    return r


def _is_num(v: object) -> TypeGuard[int | float]:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _num(v: object) -> float:
    return float(v) if _is_num(v) else 0.0


def _farm_time(r: Record) -> None:
    """A farming record's farming time (farm_minutes): records from before it was kept have the
    time on the maps farmed (by_map), else only the run's whole time. Never more than the run's
    time: a run's map time was once counted several times over (Tally._count_map_time), so its
    maps are brought down to the run's time, each in its share."""
    minutes: object = r.get("minutes")
    run = _num(minutes)
    maps: object = r.get("by_map")
    on_maps = sum(_num(m.get("minutes")) for m in maps.values() if json.is_object(m)) if json.is_object(maps) else None
    if not on_maps and r.get("kills"):
        on_maps = None                  # fights with no farm of its own (following a player): all its time
    farm = _num(r["farm_minutes"]) if "farm_minutes" in r else on_maps if on_maps is not None else run
    if not _is_num(minutes):
        r["farm_minutes"] = round(farm, 1)        # (no run time to hold it to)
        return
    r["farm_minutes"] = round(min(farm, run), 1)
    if on_maps is not None and on_maps > run + 0.1 and json.is_object(maps):
        share = run / on_maps
        r["by_map"] = {k: (dict(m, minutes=round(_num(m.get("minutes")) * share, 1)) if json.is_object(m) else m)
                       for k, m in maps.items()}


def settle_kind(r: Record) -> Record:
    """A finished farming run that never farmed (no kill, no time on a farmed map: a survey of the
    NPCs, a script that only walks and talks, a plan stopped on its way to the farm) is no farming: it
    goes with the other jobs, under its own name, so its time is never farming time."""
    if r.get("kind") == FARMING and not r.get("kills") and not _num(r.get("farm_minutes")):
        r["kind"], r["tool"] = TOOL, SCRIPT
    return r


def _bought(r: Record) -> dict[str, dict[str, int]]:
    """What a saved record's job bought itself, at the shops' prices ({} when it isn't as we write it)."""
    moved: object = r.get("moved")
    bought: object = moved.get("bought") if json.is_object(moved) else None
    return purchases(bought, _shop_prices()) if json.is_object(bought) else {}


_price_cache: dict[str, int] | None = None
_price_from = ""          # the data folder they were read from (knowledge's tables: the same rule)


def _shop_prices() -> dict[str, int]:
    """shop_prices(), read once rather than once per old record (they are the game's, and fixed)."""
    global _price_cache, _price_from
    if _price_cache is None or _price_from != paths.DATA:
        _price_cache, _price_from = shop_prices(), paths.DATA
    return _price_cache


def _merge_side(dst: dict[str, Any], src: dict[str, Any]) -> None:
    for k in ("hits", "misses", "crits", "breaks", "normals", "damage"):
        dst[k] = (dst.get(k) or 0) + (src.get(k) or 0)
    for k in ("best", "best_normal", "best_crit", "best_break"):
        if src.get(k) and (not dst.get(k) or src[k]["damage"] > dst[k]["damage"]):
            dst[k] = src[k]
    for k in ("last", "last_crit", "last_break"):
        if src.get(k):
            dst[k] = src[k]
    by_monster: dict[str, dict[str, Any]] = src.get("by_monster") or {}
    for name, side in by_monster.items():
        _merge_side(dst.setdefault("by_monster", {}).setdefault(name, _blank_side()), side)


def _merge_skills(dst: dict[str, Any], src: Mapping[str, Any]) -> None:
    """Add one record's skill rows and heals to a total. Records from before they were kept have
    neither and add nothing; a total has none only when none of its records had them."""
    skills: object = src.get("skills")
    if json.is_object(skills):
        into: dict[str, dict[str, int]] = dst.setdefault("skills", {})
        for name, row in skills.items():
            if not json.is_object(row):
                continue
            d = into.setdefault(str(name), _blank_skill())
            for k in d:
                v: object = row.get(k)
                d[k] += v if _whole(v) else 0
    heals: object = src.get("heals")
    if json.is_object(heals):
        total: dict[str, dict[str, int]] = dst.setdefault("heals", _blank_heals())
        for who in HEAL_TARGETS:
            h: object = heals.get(who)
            if json.is_object(h):
                for k in ("amount", "times"):
                    n: object = h.get(k)
                    total[who][k] += n if _whole(n) else 0


def _add(dst: dict[str, int], src: Mapping[str, int] | None) -> None:
    for n, d in (src or {}).items():
        dst[n] = dst.get(n, 0) + d


def start_stamp(t: float) -> str:
    """A clock time as a record's "start" says it."""
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def after_list(bot: Parts) -> None:
    """The After farming list starts, or the run's script's on_stop (a run that keeps no results:
    nothing)."""
    tally: Tally | None = getattr(bot, "tally", None)
    if tally is not None:
        tally.after_list_begins()


def _left_over(who: str, chain: str | None, start: str) -> dict[str, int]:
    """The shards (lower case) the saved parts of a run carried on picked up and neither threw away,
    sold nor stored: what its After farming list may still be selling. A run of one part: none."""
    if not chain:
        return {}
    left: dict[str, int] = {}
    try:
        for r in runs(who):
            if (r.get("chain") != chain and r.get("start") != chain) or r.get("start") == start:
                continue
            picked: dict[str, int] = r.get("picked") or {}
            moved: dict[str, dict[str, int]] = r.get("moved") or {}
            for n, v in picked.items():
                if is_shard(n):
                    left[n.lower()] = left.get(n.lower(), 0) + v
            for how in OUT:
                for n, v in (moved.get(how) or {}).items():
                    if is_shard(n):
                        left[n.lower()] = left.get(n.lower(), 0) - v
    except Exception as e:  # noqa: BLE001 - a count of the results: never in the way of the list
        carry_on(e, "reading the run's earlier parts")
        return {}
    return {n: v for n, v in left.items() if v > 0}


def whole_run(r: Record) -> tuple[Record, int]:
    """A record of a run carried on after interruptions, added up with its earlier parts (the saved
    records of the same chain): (the whole, how many parts). Any other record: (itself, 1)."""
    chain = r.get("chain")
    if not chain or r.get("kind") != FARMING:
        return r, 1
    parts = [x for x in runs(str(r.get("profile") or r.get("character") or ""))
             if (x.get("chain") == chain or x.get("start") == chain)
             and x.get("start") != r.get("start")]
    if not parts:
        return r, 1
    total = add_up([*parts, r])
    if r.get("why"):
        total["why"] = r["why"]          # why the run as a whole stopped: what its last part says
    return total, len(parts) + 1


def add_up(results: Iterable[Record]) -> Record:
    """One result from many (a day, a week) of one kind."""
    results = [upgrade(dict(r)) for r in results]
    total: Record = {"runs": len(results), "minutes": 0.0, "paused_minutes": 0.0, "kills": 0, "deaths": 0, "chests": 0,
             "assistant_kills": 0,
             "arnebia": 0, "arnebia_in": 0, "arnebia_out": 0, "sales": 0,
             "shards": {}, "shard_value": 0, "contribution": 0, "merit": 0, "experience": 0, "experience_lost": 0,
             "levels": 0, "items": {}, "picked": {}, "used": {}, "moved": {}, "purchases": {}, "level": -1, "xp_needed": -1,
             "combat": None, "kind": results[0]["kind"] if results else FARMING, **dict.fromkeys((*ZONE_COUNTS, *WALK_COUNTS), 0)}
    for r in results:
        for k in ("minutes", "paused_minutes", "kills", "deaths", "chests", "assistant_kills", "arnebia", "arnebia_in",
                  "arnebia_out", "sales", "shard_value", "contribution", "merit", "experience", "experience_lost", "levels", *ZONE_COUNTS,
                  *WALK_COUNTS):
            v = r.get(k, 0)
            total[k] += v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0
        for k in ("shards", "items", "picked", "used"):
            _add(total[k], r.get(k))
        _add_purchases(total["purchases"], r.get("purchases"))
        moved: dict[str, dict[str, int]] = r.get("moved") or {}
        for how, items in moved.items():
            _add(total["moved"].setdefault(how, {}), items)
        if r.get("earnings_from_net"):
            total["earnings_from_net"] = True
        _add_by_map(total.setdefault("by_map", {}), r.get("by_map"))
        level = r.get("level")
        if isinstance(level, int) and not isinstance(level, bool) and level >= 0:
            total["level"], total["xp_needed"] = level, r.get("xp_needed", -1)
        c: dict[str, Any] | None = r.get("combat")
        if c:
            combat: dict[str, Any] | None = total["combat"]
            if combat is None:
                combat = total["combat"] = {"given": _blank_side(), "received": _blank_side(), "last_kill": None}
            _merge_side(combat["given"], c.get("given") or {})
            _merge_side(combat["received"], c.get("received") or {})
            _merge_skills(combat, c)
            if c.get("last_kill"):
                combat["last_kill"] = c["last_kill"]
    total["minutes"] = round(total["minutes"], 1)
    total["paused_minutes"] = round(total["paused_minutes"], 1)
    total["zone_minutes"] = round(total["zone_minutes"], 1)
    if total["kind"] == FARMING:
        total["farm_minutes"] = round(sum(_num(r.get("farm_minutes")) for r in results), 1)
        # the drop time used by the runs that say it (older ones didn't keep it), and how many don't
        drops = [r.get("drop_minutes") for r in results]
        known = [_num(d) for d in drops if _is_num(d)]
        total["drop_minutes"] = round(sum(known), 1) if known else None
        total["drop_unknown"] = len(drops) - len(known)
    if total["kind"] == TOOL and len({r.get("tool") for r in results}) == 1:
        total["tool"] = results[0].get("tool")
    return total


def _map_changes(here: _MapPart, was: Mapping[str, int], now: Mapping[str, int]) -> None:
    """One bag reading's arnebia and shards, into the farmed map's part."""
    for n in set(now) | set(was):
        d = now.get(n, 0) - was.get(n, 0)
        if not d:
            continue
        if n.lower() == ARNEBIA:
            here.arnebia += d
        elif is_shard(n) and d > 0:
            here.shards[n] = here.shards.get(n, 0) + d


def _add_by_map(dst: dict[str, dict[str, Any]], src: Mapping[str, Any] | None) -> None:
    """Map by map numbers of one record, added into a total's."""
    for mid, rec in (src or {}).items():
        if not json.is_object(rec):
            continue
        t = dst.setdefault(str(mid), {"minutes": 0.0, "kills": 0, "deaths": 0, "chests": 0, "arnebia": 0, "shards": {}})
        for k in ("minutes", "kills", "deaths", "chests", "arnebia"):
            v = rec.get(k, 0)
            t[k] += v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0
        t["minutes"] = round(t["minutes"], 1)
        _add(t["shards"], rec.get("shards"))


def _by_map_lines(r: Record) -> list[str]:
    """"Map by map": one line for each map a record farmed - only when it farmed two or more."""
    maps: dict[str, dict[str, Any]] = r.get("by_map") or {}
    if len(maps) < 2:
        return []
    from . import atlas                     # here: atlas is heavy, and only this text needs it
    prices = _prices()
    out = [_("Map by map:")]
    for mid, m in sorted(maps.items(), key=lambda kv: -float(kv[1].get("minutes") or 0)):
        shards: dict[str, int] = m.get("shards") or {}
        n = sum(shards.values())
        worth = sum(v * prices.get(k.lower(), 0) for k, v in shards.items())
        bits = [_("{used}, {kills} kills", used=_clock(m.get("minutes", 0)), kills=_n(m.get("kills", 0)))]
        rate = _rate(m.get("kills", 0), float(m.get("minutes") or 0))
        if rate:
            bits[0] += _(" ({rate} an hour)", rate=rate)
        if m.get("arnebia"):
            bits.append(_("{n} arnebia", n=_n(m["arnebia"])))
        if n:
            bits.append(_("{n} shards", n=_n(n)) + (_(" (worth about {v})", v=_n(worth)) if worth else ""))
        if m.get("chests"):
            bits.append(_("{n} chests", n=m["chests"]))
        if m.get("deaths"):
            bits.append(_("{n} deaths", n=m["deaths"]))
        out.append("    %s: %s" % (atlas.label(int(mid)), ", ".join(bits)))
    return out


def _n(v: float) -> str:
    return "{:,}".format(int(v))


def _clock(minutes: object, up: bool = False) -> str:
    """Minutes as hours:minutes ("03:05"); up: rounded up, for time still to go (it says 00:00
    only at the end)."""
    v = float(minutes) if isinstance(minutes, (int, float)) and not isinstance(minutes, bool) else 0.0
    whole = math.ceil(v - 1e-9) if up else int(round(v))
    h, m = divmod(max(0, whole), 60)
    return "%02d:%02d" % (h, m)


def earnings(r: Record) -> tuple[int, int, int]:
    """(earnings so far, total expenses, net earnings) of a farming record, in arnebia. Earnings:
    the arnebia that came into the bag (picked up, sold) and what the run's selling jobs brought;
    expenses: what the run bought at the shops. Items used up, taken out of the storehouse or
    thrown away cost nothing here, and fares are no purchase."""
    def num(v: object) -> int:
        return v if _whole(v) else 0
    gross = num(r.get("arnebia_in")) + num(r.get("sales"))
    bought: dict[str, dict[str, int]] = r.get("purchases") or {}
    expenses = sum(num(row.get("cost")) for row in bought.values())
    return gross, expenses, gross - expenses


def _time_lines(r: Record) -> list[str]:
    """Farming time (on the maps farmed) and kills; the run's time apart from its jobs and pauses,
    with what of it went to trips and waits; the day's drop time used; a single run's Time remaining,
    a period's number of runs; the time paused."""
    from .engine.plan import DROP_DAY       # here: the plans module reads the atlas
    farm = _num(r.get("farm_minutes", r.get("minutes")))
    out = [_("Farming time: {used}, {kills} kills, {deaths} deaths", used=_clock(farm),
             kills=r.get("kills", 0), deaths=r.get("deaths", 0))]
    run = _num(r.get("minutes"))
    other = round(run) - round(farm)        # (as the two times read: 06:49 and 06:42 leave 00:07)
    if other >= 1:
        out.append(_("Time apart from jobs and pauses: {run}, of which {other} trips and waits", run=_clock(run),
                     other=_clock(other)))
    else:
        out.append(_("Time apart from jobs and pauses: {run}", run=_clock(run)))
    drop = r.get("drop_minutes")
    unknown = r.get("drop_unknown")
    if _is_num(drop) and _whole(unknown) and unknown > 0:
        out.append(_("Drop time used: {used} ({n} of the runs don't say)", used=_clock(drop), n=unknown))
    elif _is_num(drop) and ("runs" in r or drop > DROP_DAY):
        # (several runs, or one across the start of a game day: more than one day's)
        out.append(_("Drop time used: {used}", used=_clock(drop)))
    elif _is_num(drop):
        out.append(_("Drop time used: {used} (the game gives {day} a day)", used=_clock(drop), day=_clock(DROP_DAY)))
    if r.get("chests"):
        out.append(_("Chests opened: {n}", n=r["chests"]))
    if r.get("assistant_kills"):
        out.append(_("Monsters killed by the secret room assistant: {n}", n=r["assistant_kills"]))
    if r.get("zone_entries"):
        words = _zone_words(r, _clock(r.get("zone_minutes")))
        out.append(_("Danger zones: {entries}, {time} inside, {left}", **words) if words["left"]
                   else _("Danger zones: {entries}, {time} inside", **words))
    if r.get("pauses_ended"):         # (only where the character's Attack while moving box did something)
        out.append(_("Casts on the move: {n} of {all}, stopped {s} s each; the server put the character back {back} times",
                     n=r.get("casts_moving", 0), all=r.get("own_casts", 0), back=r.get("put_back", 0),
                     s="%.2f" % (_num(r.get("held_ms")) / 1000.0 / max(1.0, _num(r.get("casts_held"))))))
    if "runs" in r:
        out.append(_("Runs: {n}", n=r["runs"]))
    elif "remaining_minutes" in r:
        left = r["remaining_minutes"]
        out.append(_("Time remaining: {left}", left=_clock(left, up=True)) if left is not None
                   else _("Time remaining: no end time set (no time limit, stop time or daily stop)"))
    if r.get("paused_minutes"):
        out.append(_("Paused: {n} min, not counted", n=_n(r["paused_minutes"])))
    return out


def _why_lines(r: Record) -> list[str]:
    """Why a run stopped, as it was said then. None for a run still going, one that never got to its
    end, records from before it was kept and several runs added up."""
    why = r.get("why")
    words = " ".join(why.split()) if isinstance(why, str) else ""
    return [_("Stopped: {why}", why=words)] if words else []


def _zone_words(r: Record, time_inside: str) -> dict[str, str]:
    """The parts of a record's danger zones line: the visits, the time inside, and how many of them
    ended for low fusion power ("" when none did: nothing about it then, the talent uses none)."""
    n, low = int(_num(r.get("zone_entries"))), int(_num(r.get("zone_leaves_power")))
    left = "" if low == 0 else (_("left once for low fusion power") if low == 1 else
                                _("left {n} times for low fusion power", n=_n(low)))
    return {"entries": _("1 entry") if n == 1 else _("{n} entries", n=_n(n)), "time": time_inside, "left": left}


def _earnings_lines(r: Record) -> list[str]:
    gross, expenses, net = earnings(r)
    bought: dict[str, dict[str, int]] = r.get("purchases") or {}
    unpriced = sum(row.get("unpriced") or 0 for row in bought.values())
    out = [_("Earnings so far: {n} arnebia (picked up and sold)", n=_n(gross))]
    line = _("Total expenses: {n} arnebia (bought at the shops)", n=_n(expenses))
    if unpriced:
        line += _(" - {n} bought with no stored price, not counted", n=_n(unpriced))
    out.append(line)
    out.append(_("Net earnings: {n} arnebia", n=("+" if net > 0 else "") + _n(net)))
    paid = r.get("arnebia_out")
    if _whole(paid) and paid > 0:
        out.append(_("Arnebia paid out while farming, fares included: {n}", n=_n(paid)))
    if r.get("earnings_from_net"):
        out.append(_("Older runs kept only the bag's net arnebia change: their earnings are counted from that"))
    return out


def _rate(v: float, minutes: float) -> str | None:
    return _n(v * 60.0 / minutes) if minutes >= 5 else None


def _kind_word(kind: str) -> str:
    return {"crit": _("critical"), "break": _("defence break"), "normal": _("normal"),
            "miss": _("missed"), "heal": _("heal")}.get(kind, kind)


def _hit(h: Hit | None, by: bool = False) -> str:
    if not h:
        return _("no hit")
    t: dict[str, Any] = h.get("target") or {}
    name = t.get("name") if t.get("name") is not None else t.get("id")
    bits = [_n(h.get("damage", 0)), "(%s)" % _kind_word(str(h.get("kind")))]
    if h.get("skill"):
        bits.append(_("with {skill}", skill=h["skill"]))
    if name is not None:
        bits.append(_("from {name}", name=name) if by else _("on {name}", name=name))
    return " ".join(bits)


def _combat_lines(c: dict[str, Any] | None) -> list[str]:
    if c is None:
        return [_("Damage data: none (no hit data for this run)")]
    out: list[str] = []
    g: dict[str, Any] = c.get("given") or {}
    out.append(_("Damage given: {dmg} ({hits} hits, {misses} misses)", dmg=_n(g.get("damage", 0)),
                 hits=g.get("hits", 0), misses=g.get("misses", 0)))
    out.append(_("Critical hits: {crits}, defence breaks: {breaks}, normal hits: {normals}",
                 crits=g.get("crits", 0), breaks=g.get("breaks", 0), normals=g.get("normals", 0)))
    out.append(_("Best hit: {hit}", hit=_hit(g.get("best"))))
    out.append(_("Best normal hit: {hit}", hit=_hit(g.get("best_normal"))))
    out.append(_("Last hit: {hit}", hit=_hit(g.get("last"))))
    out.append(_("Last critical hit: {hit}", hit=_hit(g.get("last_crit"))))
    out.append(_("Last defence break: {hit}", hit=_hit(g.get("last_break"))))
    r: dict[str, Any] = c.get("received") or {}
    out.append(_("Damage received: {dmg} ({hits} hits, {misses} misses)", dmg=_n(r.get("damage", 0)),
                 hits=r.get("hits", 0), misses=r.get("misses", 0)))
    out.append(_("Monster hits: {hits} hits ({crits} critical, {breaks} defence breaks, {normals} normal), "
                 "{misses} misses", hits=r.get("hits", 0), crits=r.get("crits", 0),
                 breaks=r.get("breaks", 0), normals=r.get("normals", 0), misses=r.get("misses", 0)))
    out.append(_("Worst hit received: {hit}", hit=_hit(r.get("best"), by=True)))
    out.append(_("Worst normal hit received: {hit}", hit=_hit(r.get("best_normal"), by=True)))
    out.append(_("Last hit received: {hit}", hit=_hit(r.get("last"), by=True)))
    out.append(_("Last critical hit received: {hit}", hit=_hit(r.get("last_crit"), by=True)))
    out.append(_("Last defence break received: {hit}", hit=_hit(r.get("last_break"), by=True)))
    monsters: dict[str, Any] = r.get("by_monster") or {}
    if monsters:
        out.append(_("Monsters that hit us:"))
        for name, s in sorted(monsters.items(), key=lambda kv: -(kv[1].get("damage") or 0))[:5]:
            out.append("    " + _("{name}: {dmg} damage ({hits} hits, {crits} critical, {breaks} defence breaks)",
                                  name=name, dmg=_n(s.get("damage", 0)), hits=s.get("hits", 0),
                                  crits=s.get("crits", 0), breaks=s.get("breaks", 0)))
    kill: dict[str, Any] = c.get("last_kill") or {}
    out.append(_("Last monster killed: {name}", name=kill.get("name") or _("none")))
    return out


def _share(part: int, whole: int) -> str:
    return "%d%%" % round(100.0 * part / whole) if whole > 0 else "0%"


def _skill_lines(c: dict[str, Any] | None, minutes: float) -> list[str]:
    """Each skill we cast: how often, the damage it did and its share of all our skills' damage,
    its critical hits and misses, and what it healed. The skills that did the most damage first,
    then the most cast. Runs from before skills were counted have none, and say so."""
    if c is None:
        return []
    skills: dict[str, dict[str, int]] = c.get("skills") or {}
    if "skills" not in c:
        return [_("Skills used: not counted in these runs (only runs from this version on count them)")]
    rows = [(n, s) for n, s in skills.items() if s.get("uses") or s.get("hits") or s.get("healed")]
    if not rows:
        return [_("Skills used: none")]
    total = sum(s.get("damage", 0) for _n_, s in rows)
    casts = sum(s.get("uses", 0) for _n_, s in rows)
    out = [_("Skills used: {casts} casts, {dmg} damage in all", casts=_n(casts), dmg=_n(total))]
    rate = _rate(casts, minutes)
    if rate:
        out[-1] += _(" ({rate} casts an hour)", rate=rate)
    rows.sort(key=lambda kv: (-kv[1].get("damage", 0), -kv[1].get("uses", 0), kv[0].lower()))
    for name, s in rows:
        bits = [_("cast {n} times", n=_n(s.get("uses", 0)))]
        if s.get("damage"):
            hits = s.get("hits", 0)
            bits.append(_("{dmg} damage ({share} of all)", dmg=_n(s["damage"]), share=_share(s["damage"], total)))
            if hits:
                bits.append(_("{n} a hit on average", n=_n(s["damage"] / hits)))
        if s.get("crits"):
            bits.append(_("{n} critical", n=_n(s["crits"])))
        if s.get("misses"):
            bits.append(_("{n} missed", n=_n(s["misses"])))
        if s.get("healed"):
            bits.append(_("healed {n}", n=_n(s["healed"])))
        out.append("    " + (name or _("a skill with no name")) + ": " + ", ".join(bits))
    return out


def _heal_lines(c: dict[str, Any] | None, minutes: float) -> list[str]:
    """What our own healing skills healed, by whom it landed on: us, our pet, anyone else. Only
    when something was healed: a class with no heals gets no empty lines. Potions are no skills."""
    heals: dict[str, dict[str, int]] = (c or {}).get("heals") or {}
    if not any((heals.get(w) or {}).get("amount") for w in HEAL_TARGETS):
        return []
    labels = {"self": _("Healed ourselves"), "pet": _("Healed our pet"), "others": _("Healed others")}
    out = [_("Healing by our skills (potions not counted):")]
    for who in HEAL_TARGETS:
        h = heals.get(who) or {}
        if not h.get("amount"):
            continue
        line = _("{label}: {hp} HP in {n} heals", label=labels[who], hp=_n(h["amount"]), n=_n(h.get("times", 0)))
        rate = _rate(h["amount"], minutes)
        out.append("    " + line + (_(" ({rate} an hour)", rate=rate) if rate else ""))
    return out


def _biggest(d: Mapping[str, int] | None) -> list[tuple[str, int]]:
    return sorted(((n, v) for n, v in (d or {}).items() if v), key=lambda kv: (-kv[1], kv[0].lower()))


def _fate(name: str, moved: dict[str, dict[str, int]]) -> str:
    """Where some of a picked-up item went: "9 thrown away, 4 sold"."""
    words = {"thrown": N_("{n} thrown away"), "sold": N_("{n} sold"), "stored": N_("{n} stored")}
    bits = [_(words[how], n=_n(moved[how][name])) for how in OUT if (moved.get(how) or {}).get(name)]
    return ", ".join(bits)


def _moved_lines(moved: dict[str, dict[str, int]], hows: Iterable[str]) -> list[str]:
    labels = {"thrown": _("Thrown away:"), "sold": _("Sold:"), "stored": _("Put into the storehouse:"),
              "bought": _("Bought:"), "withdrawn": _("Taken out of the storehouse:")}
    out: list[str] = []
    for how in hows:
        items = _biggest(moved.get(how))
        if items:
            out.append(labels[how])
            out += ["    %s %s" % (_n(v), n) for n, v in items]
    return out


def _purchase_lines(bought: dict[str, dict[str, int]] | None) -> list[str]:
    """What the run bought, the dearest first, each with what it cost."""
    rows = sorted((bought or {}).items(), key=lambda kv: (-(kv[1].get("cost") or 0), kv[0].lower()))
    out = [_("Bought:")] if rows else []
    for name, row in rows:
        n, cost = _n(row.get("n") or 0), row.get("cost") or 0
        out.append("    " + (_("{n} {item} for {cost} arnebia", n=n, item=name, cost=_n(cost)) if cost
                             else "%s %s" % (n, name)))
    return out


def report(r: Record, title: str) -> str:
    """The full text, one fact per line, what matters most first: time and kills, contribution,
    experience and arnebia, then the loot - every shard picked up, and how many of it were thrown
    away, sold or stored - what was bought or used up, and last the fighting. A job that isn't
    farming (the Gem Maker...) has its own shorter text."""
    r = upgrade(dict(r))
    if r.get("kind") == TOOL:
        return _tool_report(r, title)
    m = _num(r.get("farm_minutes"))         # what "an hour" is worked out from: the farming time
    lines = [title] + _time_lines(r) + _why_lines(r)
    head = len(lines)

    def line(label: str, v: float) -> None:
        if not v:
            return
        rate = _rate(v, m)
        lines.append(label + ": " + ("+" if v > 0 else "") + _n(v) +
                     (_(" ({rate} an hour)", rate=rate) if rate else ""))

    line(_("Contribution"), r.get("contribution", 0))
    line(_("Experience"), r.get("experience", 0))
    if r.get("experience_lost"):
        lines.append(_("Experience lost (deaths): {n}", n="-" + _n(r["experience_lost"])))
    if r.get("levels"):
        lines.append(_("Levels gained: {n}, now level {level}", n=r["levels"], level=r.get("level")))
    if _num(r.get("xp_needed", -1)) > 0:
        lines.append(_("Next level needs {n} more experience", n=_n(r["xp_needed"])))
    line(_("Arnebia"), r.get("arnebia", 0))
    line(_("Battlefield merit"), r.get("merit", 0))
    gained = len(lines) > head
    lines += _earnings_lines(r)
    lines += _by_map_lines(r)
    loot = len(lines)

    picked: dict[str, int] = r.get("picked") or {}
    moved: dict[str, dict[str, int]] = r.get("moved") or {}
    shards = {n: v for n, v in picked.items() if is_shard(n)}
    if shards:
        lines.append(_("Shards picked up: {n}", n=_n(sum(shards.values()))) +
                     (_(", worth about {v} arnebia at the Shard Market", v=_n(r["shard_value"]))
                      if r.get("shard_value") else ""))
        for n, v in _biggest(shards):
            fate = _fate(n, moved)
            lines.append("    +%s %s%s" % (_n(v), n, " (%s)" % fate if fate else ""))
        gone = {how: sum(v for n, v in (moved.get(how) or {}).items() if is_shard(n)) for how in OUT}
        words = {"thrown": N_("Shards thrown away: {n}"), "sold": N_("Shards sold: {n}"),
                 "stored": N_("Shards put into the storehouse: {n}")}
        lines += [_(words[how], n=_n(gone[how])) for how in OUT if gone[how]]
    other = _biggest({n: v for n, v in picked.items() if not is_shard(n)})
    if other:
        lines.append(_("Other items picked up:"))
        for n, v in other:
            fate = _fate(n, moved)
            lines.append("    +%s %s%s" % (_n(v), n, " (%s)" % fate if fate else ""))
    lines += _purchase_lines(r.get("purchases"))
    lines += _moved_lines(moved, ("withdrawn",))
    used = _biggest(r.get("used"))
    if used:
        lines.append(_("Used up:"))
        lines += ["    %s %s" % (_n(v), n) for n, v in used]
    if not gained and len(lines) == loot:
        lines.append(_("Nothing gained yet."))
    if "combat" in r:
        lines.append(_("Fighting:"))
        lines += _combat_lines(r.get("combat"))
        lines += _skill_lines(r.get("combat"), _num(r.get("minutes")))     # (cast on the way too)
        lines += _heal_lines(r.get("combat"), _num(r.get("minutes")))
    return "\n".join(lines)


def _tool_report(r: Record, title: str) -> str:
    """A job that isn't farming: how long, what it cost, what it made and what it used."""
    lines = [title]
    hours, mins = divmod(int(round(r.get("minutes", 0) or 0)), 60)
    lines.append(_("Time: {h} h {m} min", h=hours, m=mins))
    if "runs" in r:
        lines.append(_("Runs: {n}", n=r["runs"]))
    if r.get("assistant_kills"):
        lines.append(_("Monsters killed by the secret room assistant: {n}", n=r["assistant_kills"]))
    lines += _why_lines(r)
    head = len(lines)
    for label, k in ((_("Arnebia"), "arnebia"), (_("Contribution"), "contribution"),
                     (_("Experience"), "experience")):
        v = r.get(k, 0)
        if v:
            lines.append(label + ": " + ("+" if v > 0 else "") + _n(v))
    if r.get("experience_lost"):
        lines.append(_("Experience lost: {n}", n="-" + _n(r["experience_lost"])))
    if r.get("deaths"):
        lines.append(_("Deaths: {n}", n=_n(r["deaths"])))
    made = _biggest(r.get("picked"))
    if made:
        lines.append(_("Made or received:"))
        lines += ["    +%s %s" % (_n(v), n) for n, v in made]
    used = _biggest(r.get("used"))
    if used:
        lines.append(_("Used up:"))
        lines += ["    %s %s" % (_n(v), n) for n, v in used]
    lines += _moved_lines(r.get("moved") or {}, IN + OUT)
    if len(lines) == head:
        lines.append(_("Nothing changed in the bag."))
    return "\n".join(lines)


def report_tools(results: Iterable[Record], title: str) -> str:
    """The jobs that aren't farming over a period: one text per job (all Gem Maker runs added
    up, then the Equipment Enhancer's...)."""
    by: dict[str, list[Record]] = {}
    names: dict[str, str] = {}
    for r in results:
        r = upgrade(dict(r))
        key = r.get("tool") or tool_of(r.get("run")) or r.get("run") or "?"
        if key == SCRIPT:
            # each run that never farmed under its own name
            key = SCRIPT + ":" + str(r.get("run") or "")
            names[key] = _("{name} (never farmed)", name=r.get("run") or "?")
        by.setdefault(key, []).append(r)
    if not by:
        return title + "\n" + _("No other jobs.")
    parts = [title]
    for key in sorted(by, key=lambda k: (names.get(k) or tool_name(k)).lower()):
        total = add_up(by[key])
        if len(by[key]) == 1 and by[key][0].get("why"):
            total["why"] = by[key][0]["why"]        # (one run: why it stopped; several added up have none)
        parts.append(_tool_report(total, names.get(key) or tool_name(key)))
    return "\n\n".join(parts)


def drop_left(sheet: Mapping[str, Any] | None) -> int | None:
    """Seconds of the day's public area drop time left, from a character sheet reading (`mem self`
    sheet: drop_seconds, and how many seconds old that reading is); None when the sheet hasn't
    said yet."""
    if not sheet:
        return None
    left: object = sheet.get("drop_seconds")
    if not _whole(left) or left < 0:
        return None
    age: object = sheet.get("age", 0)
    return max(0, left - (age if _whole(age) else 0))


def spoken_time(seconds: float) -> str:
    """A time to speak: "2 h 15 min", "15 min"."""
    m = int(max(0.0, seconds) // 60)
    return _("{h} h {m} min", h=m // 60, m=m % 60) if m >= 60 else _("{m} min", m=m)


def short(r: Record, drop: int | None = None) -> str:
    """One line to speak. Farming: the time farmed and the day's drop time left first (drop:
    seconds, when a sheet reading has it), then kills and what the sheet gained - the numbers a
    night is judged by. A job: what it made, used and earned."""
    r = upgrade(dict(r))
    if r.get("kind") == TOOL:
        tool = str(r.get("tool") or "?")
        run = r.get("run")
        bits = [tool_name(tool) if not run or run == tool else str(run)]
        picked: dict[str, int] = r.get("picked") or {}
        spent: dict[str, int] = r.get("used") or {}
        made, used = sum(picked.values()), sum(spent.values())
        if made:
            bits.append(_("{n} made or received", n=_n(made)))
        if used:
            bits.append(_("{n} used up", n=_n(used)))
        if r.get("arnebia"):
            bits.append(_("{n} arnebia", n=_n(r["arnebia"])))
        if r.get("deaths"):
            bits.append(_("{n} deaths", n=_n(r["deaths"])))
        if r.get("experience_lost"):
            bits.append(_("{n} experience lost", n=_n(r["experience_lost"])))
        if r.get("assistant_kills"):
            bits.append(_("1 assistant kill") if r["assistant_kills"] == 1
                        else _("{n} assistant kills", n=_n(r["assistant_kills"])))
        return ", ".join(bits)
    bits = [_("farmed {time}", time=spoken_time(60 * _num(r.get("farm_minutes"))))]
    if drop is not None:
        bits.append(_("drop time left {time}", time=spoken_time(drop)))
    bits.append(_("{n} kills", n=r.get("kills", 0)))
    if r.get("chests"):
        bits.append(_("1 chest opened") if r["chests"] == 1 else _("{n} chests opened", n=r["chests"]))
    if r.get("assistant_kills"):
        bits.append(_("1 assistant kill") if r["assistant_kills"] == 1
                    else _("{n} assistant kills", n=r["assistant_kills"]))
    if r.get("zone_entries"):
        words = _zone_words(r, spoken_time(60 * _num(r.get("zone_minutes"))))
        bits.append(_("zones: {entries}, {time} inside, {left}", **words) if words["left"]
                    else _("zones: {entries}, {time} inside", **words))
    if r.get("contribution"):
        bits.append(_("{n} contribution", n=_n(r["contribution"])))
    if r.get("experience"):
        bits.append(_("{n} experience", n=_n(r["experience"])))
    if r.get("levels"):
        bits.append(_("1 level up") if r["levels"] == 1 else _("{n} levels up", n=r["levels"]))
    return ", ".join(bits)
