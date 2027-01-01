"""Tools, Arnebia transfer: arnebia from a character made for paying to the player's main character of
the same account, through equipment the game lets only that account move (the Soul Storehouse), at a
loss the player accepts.

One lap: the payer (`transfer give`) buys pieces of equipment from the Weapon or Armor Merchant,
enhances them at the Forger with Enhance Crystals it makes from shards, and puts them in the Soul
Storehouse; the main character (`transfer take`) takes those out, breaks them down at the Blacksmith
into crystals, breaks the crystals into shards at the Gem Craftsman and sells the shards at the Shard
Broker. Each half is an ordinary run of its own character (its saved login, its results, the check
that the right character is in the game): the main window's TransferMixin logs one out (Switch
account) and the other in between them, lap after lap, until the payer can't pay for another piece.

What the game does (read in Giant Rock City, 2026-11-28; reponses of that day):
  - Merchants: "Purchase" (cmd [1]) lists each piece as cmd [1, <type>] ("Ivy Scepter", "unit price
    10000 arnebia", "...; available for priest ,witcher ; level 15; weight 60"); then "Are you sure
    you want to buy this equipment?" Confirm [-1]. A purchase says nothing: the arnebia goes down and
    the piece comes into the bag (`mem equipment`, equipped 0). The list stays open with the cursor
    where it was (the player's own word). "Recycle" (cmd [2]) buys any piece back for 500.
  - Forger: "enhance equipment" (cmd [1]) lists each piece as cmd [2, <uid>, 0, 0] ("enhancement
    level: N"); the piece's page has "P% success rate", the boost and protection runes (cmd [2, 1],
    "not selected") and "start forging" cmd [3, uid, <fee>, 0, 0]. A level 15 piece takes 800 arnebia
    and one Level 1 crystal a try, a level 30 one 3200 and one Level 2 crystal. 100, 100, 90, 75 and
    60% for +1 to +5; from +3 on a failure takes a level away, and says nothing. The first level binds
    the piece to the soul ("Reminder: ... bound to your soul after being enhanced"). Not the class:
    "The equipment is not suitable for your class".
  - Soul Storehouse (Giant Rock City only): "take out" [1], "deposit equipment" [2]. A deposit lists
    the bag's bound pieces as cmd [2, <uid>]; one choice puts one in ("deposited") and closes the
    menu. "take out" lists the whole account's storage - the player's own pieces too - as cmd
    [1, <storage number>], a number that is not the bag's uid; one choice takes one out ("taken out")
    with a new bag uid. The list is one page, whatever it holds (the player's word, as for every
    character's own storehouse): it is read whole.
  - Blacksmith: "Breakdown Equipment" (cmd [3]) lists each enhanced piece as cmd [1, <uid>] ("enhance
    Level 5; decomposed can get 5 Level 1 Weapon Enhance Crystal"), then "Are you sure..." Confirm
    [-1], then "Please reconfirm..." with "confirm" cmd [2, uid]. One crystal per level, of the
    piece's crystal level. A piece at +0 isn't listed ("You have no equipment can be decomposed").
  - Gem Craftsman: a Level 1 Weapon crystal takes 1 shard and 160 arnebia and breaks into 1 shard for
    80; a Level 2 one takes 4 shards and 640 and breaks into 4 for 320. Shard Broker: a Weapon
    Enhance Crystal Shard costs 4000 and sells for 95% of that.

Nothing of the player's is ever touched: only the pieces this loop bought (by uid), the storage
numbers it saw appear after its own deposits, and the crystals and shards it got from them (by
count). The lap's place in all that is saved after every step (STATE_FILE), so a run stopped half
way - by the player, a lost game - carries on from there.
"""

from __future__ import annotations

import math
import os
import re
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any, cast

from .. import jsonio as json, keepkeys, paths, settings
from ..i18n import N_, _
from . import chores, crafting, gembreak, menus, smith, town
from .botparts.base import Stopped

if TYPE_CHECKING:
    from .bot import Bot

GEAR_FILE = "merchant_gear.json"           # in data/
SETTINGS_NAME = "_transfer_settings.json"  # in profiles/: an update never touches it
OLD_SETTINGS = "transfer.json"             # beside settings.json, before 2026-11-29: read once
STATE_NAME = "_transfer_state.json"        # in profiles/
CHOOSE_AGENT = menus.CHOOSE_AGENT          # every choice here goes by its command: `choose <row> <col> <sig>`
MERCHANTS = {"weapon_merchant": "Weapon", "armor_merchant": "Equipment"}     # -> the crystals they take
SOUL = "Soul Storehouse"
TARGET_MOST = 5                            # +5: the highest level whose odds were read in the game
PER_LAP_MOST = 50
WAIT = 3.0                                 # seconds for the next menu after a choice
SETTLE = 4.0                               # seconds for the bag to show what a step brought (crystals: ~2 s)
POLL = 0.1
LIST_TRIES = 3                             # an NPC list asked for before giving up (as talk() and dungeon entry)
LIST_RETRY_GAP = 2.0                       # seconds between two asks (the game's "you act too fast" is ~1 s)
SAFETY = 1.15                              # the expected tries, plus this much, are kept back for each piece
LIMIT_WAIT = 30 * 60.0                     # the merchant's "Repeated purchases too many": come back after this
LIMIT_WAITS_MOST = 4                       # ... at most this many times in a row before the transfer ends
# The Forger's odds from +N to +N+1 (read 2026-11-28); a failure from +FAIL_DROP_FROM on costs a level
ODDS = (1.0, 1.0, 0.9, 0.75, 0.6)
FAIL_DROP_FROM = 3
# What a try costs before the bot has read it, by the crystal level (read 2026-11-28): the Forger's
# fee, the shards one crystal takes and the Gem Craftsman's fee for it, the shard's price
FORGE_FEE: dict[int, int] = {1: 800, 2: 3200}
RECIPES: dict[tuple[str, int], tuple[int, int]] = {("weapon", 1): (1, 160), ("weapon", 2): (4, 640),
                                                   ("equipment", 1): (1, 160), ("equipment", 2): (4, 640)}
SHARD_PRICE: dict[str, int] = {"weapon": 4000, "equipment": 1000}

TOO_MANY = re.compile(r"(?i)repeated purchases too many")
NO_MONEY = re.compile(r"(?i)not enough arnebia")
OVERWEIGHT = re.compile(r"(?i)\boverweight\b")
WRONG_CLASS = re.compile(r"(?i)not suitable for your class")
TOO_LOW = re.compile(r"(?i)high level requirements?")
LACK = re.compile(r"(?i)\black of\b")
DEPOSITED = re.compile(r"(?i)^\s*deposited")
TAKEN = re.compile(r"(?i)^\s*taken out")
SOUL_FULL = re.compile(r"(?i)soul storage is full")
NOTHING_TO_BREAK = re.compile(r"(?i)no equipment can be decomposed")
REQUIRES = re.compile(r"(?i)requires\s+(\d+)\s+Level\s+(\d+)\s+(Weapon|Equipment) Enhance Crystal")
GETS = re.compile(r"(?i)decomposed can get\s+(\d+)\s+Level\s+(\d+)\s+(Weapon|Equipment) Enhance Crystal")

_lock = threading.Lock()


# ---------------------------------------------------------------- the merchants' pieces (pure)
@dataclass(frozen=True)
class Gear:
    type: int
    merchant: str                  # weapon_merchant | armor_merchant
    name: str
    price: int
    level: int
    weight: int
    classes: tuple[str, ...]       # lower case: warrior, orc, assassin, hunter, mage, elf, priest, witcher

    @property
    def kind(self) -> str:
        """The crystals the Forger takes for it: Weapon or Equipment."""
        return MERCHANTS[self.merchant]

    @property
    def crystal_level(self) -> int:
        return crystal_level(self.level)

    def crystal(self) -> str:
        return "Level %d %s Enhance Crystal" % (self.crystal_level, self.kind)

    def shard(self) -> str:
        return "%s Enhance Crystal Shard" % self.kind


_gear: list[Gear] | None = None


def catalog() -> list[Gear]:
    """Every piece the two merchants sell (data/merchant_gear.json)."""
    global _gear
    if _gear is None:
        data: object = json.read(os.path.join(paths.DATA, GEAR_FILE), None)
        rows: list[Any] = data.get("items", []) if json.is_object(data) else []
        out: list[Gear] = []
        for r in rows:
            try:
                if json.is_object(r) and r.get("merchant") in MERCHANTS:
                    classes: list[Any] = list(r.get("classes") or [])
                    out.append(Gear(int(r["type"]), str(r["merchant"]), str(r["name"]), int(r["price"]),
                                    int(r["level"]), int(r.get("weight") or 0), tuple(str(c).lower() for c in classes)))
            except (KeyError, TypeError, ValueError):
                continue
        _gear = out
    return _gear


def gear(kind: int) -> Gear | None:
    return next((g for g in catalog() if g.type == kind), None)


def crystal_level(item_level: int) -> int:
    """The crystal level the Forger takes for a piece of that level (15-29: 1, 30-44: 2, ...)."""
    return next((lv for least, lv in crafting.CRYSTAL_LEVELS if item_level >= least), 1)


def usable(g: Gear, cls: str | None, level: int | None) -> bool:
    """The piece is for that class and level (unknown class or level: not judged on it)."""
    if cls and cls.lower() not in g.classes:
        return False
    return not level or level >= g.level


def choices(cls: str | None, level: int | None) -> list[Gear]:
    """What the payer can enhance: weapons first, then armour, the higher level first, the cheaper first."""
    return sorted((g for g in catalog() if usable(g, cls, level)),
                  key=lambda g: (g.merchant != "weapon_merchant", -g.level, g.price, g.name.lower()))


def best(cls: str | None, level: int | None) -> Gear | None:
    """The default: the highest-level weapon the payer can use (it moves the most in a lap, and loses
    the least: about 60% of a level 30 weapon at +4 reaches the main character, 53% of a level 15 one)."""
    weapons = [g for g in choices(cls, level) if g.merchant == "weapon_merchant"]
    return weapons[0] if weapons else None


# ---------------------------------------------------------------- what a lap costs (pure)
def tries_to(frm: int, to: int, odds: tuple[float, ...] = ODDS) -> float:
    """The tries the Forger takes on average from +frm to +to: a failure from +FAIL_DROP_FROM on
    goes a level down, so that level is tried again too."""
    step: dict[int, float] = {}
    for lv in range(max(0, to)):
        p = max(0.05, odds[lv] if lv < len(odds) else 0.5)
        # from +lv to +lv+1: a try; a failure from FAIL_DROP_FROM on goes back to +lv-1, which is
        # climbed again, then +lv is tried again: T(lv) = (1 + (1-p) T(lv-1)) / p
        step[lv] = (1.0 + (1.0 - p) * step.get(lv - 1, 0.0)) / p if lv >= FAIL_DROP_FROM else 1.0 / p
    return sum(step[lv] for lv in range(max(0, frm), max(0, to)))


@dataclass
class Costs:
    """One try's money, as last read (or the values read 2026-11-28 until then)."""
    fee: int                       # the Forger's, a try
    per_crystal: int               # shards one crystal takes
    craft_fee: int                 # the Gem Craftsman's fee for one crystal
    shard_price: int               # the Shard Broker's price for one shard

    def crystal(self) -> int:
        return self.per_crystal * self.shard_price + self.craft_fee


def costs(g: Gear, learned: Mapping[str, Any]) -> Costs:
    key = "%s %d" % (g.kind.lower(), g.crystal_level)
    seen: Mapping[str, Any] = learned.get(key) or {}
    scale = 4 ** (g.crystal_level - 1)       # each crystal level takes about four times the one below
    per, fee = RECIPES.get((g.kind.lower(), g.crystal_level), (scale, 160 * scale))

    def seen_or(name: str, default: int) -> int:
        v: object = seen.get(name)
        return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else default
    forge_fee: int = FORGE_FEE[g.crystal_level] if g.crystal_level in FORGE_FEE else 800 * scale
    price: int = SHARD_PRICE[g.kind.lower()] if g.kind.lower() in SHARD_PRICE else 4000
    return Costs(fee=seen_or("forge_fee", forge_fee), per_crystal=seen_or("per_crystal", per),
                 craft_fee=seen_or("craft_fee", fee), shard_price=seen_or("shard_price", price))


def money_needed(levels: Iterable[int], target: int, c: Costs, crystals: int, shards: int) -> int:
    """The arnebia still needed to bring pieces at these levels to +target, kept back with SAFETY:
    the Forger's fees, and the crystals the bag doesn't have (made from the shards it has, then from
    bought ones)."""
    tries = sum(tries_to(lv, target) for lv in levels) * SAFETY
    missing = max(0, math.ceil(tries) - crystals)
    shards_to_buy = max(0, missing * c.per_crystal - shards)
    return int(math.ceil(tries * c.fee) + missing * c.craft_fee + shards_to_buy * c.shard_price)


SALE_SHARE = 0.95                          # the Shard Broker pays 95% of its price (4 shards: 15 200 for 16 000)


def estimate(g: Gear, target: int, learned: Mapping[str, Any] | None = None) -> tuple[int, int]:
    """(arnebia the payer spends, arnebia the main character gets) for one piece brought to +target
    from bought shards, on average: the piece, the expected tries (fee and crystal each), then the
    `target` crystals the Breakdown gives, broken (half the making fee each) and sold."""
    c = costs(g, learned or {})
    spent = g.price + tries_to(0, target) * (c.fee + c.crystal())
    got = target * (c.per_crystal * c.shard_price * SALE_SHARE - c.craft_fee / 2)
    return int(round(spent)), int(round(got))


# ---------------------------------------------------------------- settings and the lap's state
DEFAULTS: dict[str, Any] = {
    "payer": "",                   # profile keys
    "receiver": "",
    "gear": 0,                     # the piece's type; 0: the best the payer can use (best())
    "target": TARGET_MOST,         # the enhancement level each piece is brought to
    "reserve": 0,                  # arnebia the payer always keeps
    "per_lap": 10,                 # pieces bought in one lap, at most
    "payer_where": "city",         # the payer's Forger and Gem Craftsman: city, gang, gang:<name>
    "receiver_where": "city",      # the main character's Gem Craftsman
}


def settings_path() -> str:
    """In the profiles folder, with the other files that are the player's own (an update leaves
    the folder alone); the transfer is the player's, not one character's."""
    return os.path.join(paths.PROFILES, SETTINGS_NAME)


def load_settings() -> dict[str, Any]:
    data: object = json.read(settings_path(), None)
    if data is None:                       # the first test builds kept it beside settings.json
        data = json.read(os.path.join(os.path.dirname(paths.SETTINGS), OLD_SETTINGS), None)
    got: dict[str, Any] = dict(data) if json.is_object(data) else {}
    out = {**DEFAULTS, **{k: v for k, v in got.items() if k in DEFAULTS}}
    for key in ("gear", "target", "reserve", "per_lap"):
        try:
            out[key] = int(out[key])
        except (TypeError, ValueError):
            out[key] = DEFAULTS[key]
    out["target"] = min(TARGET_MOST, max(1, out["target"]))
    out["per_lap"] = min(PER_LAP_MOST, max(1, out["per_lap"]))
    out["reserve"] = max(0, out["reserve"])
    return out


def save_settings(cfg: Mapping[str, Any]) -> None:
    """Write the settings (atomically). A key the file holds that this version doesn't know (one a newer
    version or the other interface added) stays in it, after the ones it does."""
    path = settings_path()
    with json.lock_for(path):
        old = keepkeys.on_file(path)
        body = {k: cfg.get(k, v) for k, v in DEFAULTS.items()}
        body.update(keepkeys.unknown(old, DEFAULTS))
        keepkeys.write(path, body, indent=1)


def pair_key(payer: str, receiver: str) -> str:
    return "%s>%s" % (payer, receiver)


def two_servers(payer: str, receiver: str) -> str | None:
    """Why the transfer can't go from payer to receiver: they are on two different servers, and the Soul
    Storehouse is not shared between them. None when they are on one, or when a server isn't known."""
    here, there = settings.profile_server(payer), settings.profile_server(receiver)
    if not here or not there or here == there:
        return None
    return _("The arnebia transfer can't go from {payer} to {main}: they are on two different servers, which "
             "don't share the Soul Storehouse.", payer=settings.profile_display(payer),
             main=settings.profile_display(receiver))


@dataclass
class State:
    """Where the lap is, for one payer and main character, written after every step."""
    gear: int = 0                  # the type of the pieces in hand (the setting may change meanwhile)
    bought: list[int] = field(default_factory=lambda: [])        # the payer's pieces in its bag, by uid
    stored: list[int] = field(default_factory=lambda: [])        # ours in the Soul Storehouse, by storage number
    taken: list[int] = field(default_factory=lambda: [])         # the main character's, out of it, by uid
    crystals: dict[str, int] = field(default_factory=lambda: {})  # crystal name -> how many to break
    shards: dict[str, int] = field(default_factory=lambda: {})    # shard name -> how many to sell
    spent: int = 0                 # the payer's arnebia gone, every lap so far
    received: int = 0              # the main character's arnebia come
    pieces: int = 0                # pieces broken down
    laps: int = 0                  # laps handed over
    over: bool = False             # the payer can't pay for another piece: nothing more to give
    resume_at: float = 0.0         # the merchant sells no more for now: the payer goes again from then (time.time())
    waits: int = 0                 # ... how many times in a row
    note: str = ""                 # why the last half ended, said by the window
    learned: dict[str, dict[str, int]] = field(default_factory=lambda: {})
    proven: list[int] = field(default_factory=lambda: [])        # piece types the Forger took from this payer
    # the one action begun and not yet seen through (saved just before its last choice, cleared once
    # the bag shows what it did): a stop in between - the player's, a lost game - leaves it here, and
    # the next half settles it from what the bag and the storage show (settle())
    pending: dict[str, Any] = field(default_factory=lambda: {})
    updated: float = 0.0

    def receiving(self) -> bool:
        """The main character has something to do."""
        held = self.pending.get("kind") in ("take", "breakdown")
        return bool(self.stored or self.taken or any(self.crystals.values()) or any(self.shards.values()) or held)

    @staticmethod
    def from_json(d: Mapping[str, Any]) -> State:
        def ints(raw: object) -> list[int]:
            items = cast("list[object]", raw) if isinstance(raw, list) else []
            return [x for x in items if isinstance(x, int) and not isinstance(x, bool)]

        def counts(raw: object) -> dict[str, int]:
            src: dict[str, Any] = dict(raw) if json.is_object(raw) else {}
            return {str(k): int(v) for k, v in src.items() if isinstance(v, int) and not isinstance(v, bool) and v > 0}

        learned_raw: object = d.get("learned")
        learned: dict[str, dict[str, int]] = {}
        if json.is_object(learned_raw):
            for k, v in learned_raw.items():
                if json.is_object(v):
                    learned[str(k)] = counts(v)

        def num(key: str) -> int:
            v: object = d.get(key)
            return int(v) if isinstance(v, int) and not isinstance(v, bool) else 0
        return State(gear=num("gear"), bought=ints(d.get("bought")), stored=ints(d.get("stored")), taken=ints(d.get("taken")),
                     crystals=counts(d.get("crystals")), shards=counts(d.get("shards")), spent=num("spent"),
                     received=num("received"), pieces=num("pieces"), laps=num("laps"), over=bool(d.get("over")),
                     resume_at=float(d.get("resume_at") or 0.0) if isinstance(d.get("resume_at"), (int, float)) else 0.0,
                     waits=num("waits"), note=str(d.get("note") or ""), learned=learned, proven=ints(d.get("proven")),
                     pending=_pending(d.get("pending")), updated=float(d.get("updated") or 0.0))


PENDING_KINDS = ("buy", "deposit", "take", "breakdown")
PENDING_KEYS = ("kind", "before", "uid", "number", "had", "crystal")      # (the ones this version reads and writes)


def _pending(raw: object) -> dict[str, Any]:
    """An action in hand from the state file: one of PENDING_KINDS with its numbers, else nothing. Any other
    key the action has (one a newer version added) stays on it, as it is, after these: it goes back into the
    file with the action, and leaves with it when the action is seen through."""
    if not json.is_object(raw) or raw.get("kind") not in PENDING_KINDS:
        return {}
    out: dict[str, Any] = {"kind": str(raw["kind"])}
    for key, v in raw.items():
        if key == "before":
            items = cast("list[object]", v) if isinstance(v, list) else []
            out[key] = [x for x in items if isinstance(x, int) and not isinstance(x, bool)]
        elif key in ("uid", "number", "had") and isinstance(v, int) and not isinstance(v, bool):
            out[key] = v
        elif key == "crystal" and isinstance(v, str):
            out[key] = v
        elif key not in PENDING_KEYS:
            out[key] = v
    return out


def _is_count(value: object) -> bool:
    """What a count in the state is read from: a whole number (counts() keeps the ones above 0)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _counts_over(mine: dict[str, Any], old: object) -> dict[str, Any]:
    """mine - a map of names to counts, as it is written - with the entries of old (the same map in the file now)
    that this version can't read as counts, as they are: an entry it doesn't understand is never lost by saving."""
    if not json.is_object(old):
        return mine
    return {**mine, **{k: v for k, v in old.items() if k not in mine and not _is_count(v)}}


def _learned_over(mine: dict[str, Any], old: object) -> dict[str, Any]:
    """The same for what the transfer learned (a map of maps of counts): the entries of the file's maps this
    version can't read, and the file's entries that aren't maps."""
    if not json.is_object(old):
        return mine
    out = {k: _counts_over(m, old.get(k)) for k, m in mine.items()}
    out.update({k: v for k, v in old.items() if k not in mine and not json.is_object(v)})
    return out


def _foreign_action(old: object) -> dict[str, Any]:
    """The action in hand the file holds that this version can't take up (of a kind it doesn't have, say), to stay
    in the file as it is: {} when there is none."""
    if json.is_object(old) and old and old.get("kind") not in PENDING_KINDS:
        return dict(old)
    return {}


def _row_over(mine: dict[str, Any], old: object) -> dict[str, Any]:
    """The pair's row as it is written: the fields of the State, then every key the file's row has that this version
    doesn't know (one a newer version added), and, inside the row, what it can't read of the counts and of an
    action in hand (_pending() keeps the keys of one it can take up). Lists of numbers are this version's own."""
    row = {**mine, **keepkeys.unknown(old, mine)}
    if not json.is_object(old):
        return row
    for block in ("crystals", "shards"):
        row[block] = _counts_over(row[block], old.get(block))
    row["learned"] = _learned_over(row["learned"], old.get("learned"))
    if not row["pending"]:
        row["pending"] = _foreign_action(old.get("pending")) or row["pending"]
    return row


def state_path() -> str:
    return os.path.join(paths.PROFILES, STATE_NAME)


def _all_states() -> dict[str, Any]:
    data: object = json.read(state_path(), None)
    return dict(data) if json.is_object(data) else {}


def load_state(pair: str) -> State:
    with _lock:
        raw: object = _all_states().get(pair)
    return State.from_json(raw if json.is_object(raw) else {})


def save_state(pair: str, st: State) -> None:
    """Write the pair's state (atomically); the other pairs stay as they are. A key the pair's row holds that
    a State has no field for (one a newer version added) stays in it, after the fields, and so do the keys of the
    action in hand, the entries of the counts this version can't read and an action in hand of a kind it doesn't
    have (_row_over). A file that isn't a list of pairs, or a row of this pair that isn't an object, is kept aside
    (a copy of the file) before it is written over."""
    st.updated = time.time()
    with _lock, json.lock_for(state_path()):
        data: object = json.read(state_path(), None)
        every: dict[str, Any] = dict(data) if json.is_object(data) else {}
        if (data is not None and not json.is_object(data)) or (pair in every and not json.is_object(every[pair])):
            keepkeys.aside(state_path())
        every[pair] = _row_over(asdict(st), every.get(pair))
        keepkeys.write(state_path(), every, indent=1)


def fresh_start(pair: str) -> None:
    """Start the totals again (the window's Start from the beginning): what is still in hand -
    pieces, storage numbers, crystals, shards - is kept, or it would be left behind."""
    st = load_state(pair)
    save_state(pair, State(gear=st.gear, bought=st.bought, stored=st.stored, taken=st.taken, crystals=st.crystals,
                           shards=st.shards, learned=st.learned, proven=st.proven, pending=st.pending))


def next_side(st: State) -> str | None:
    """Who goes next: "take" when the main character has something to do, else "give" while the payer
    can still pay, else None (the transfer is over)."""
    if st.pending.get("kind") in ("buy", "deposit"):
        return "give"                  # the payer's half stopped half way: it settles that first
    if st.receiving():
        return "take"
    return None if st.over else "give"


# ---------------------------------------------------------------- menus by their commands
Cell = tuple[int, int]


def cmd_of(e: Mapping[str, Any] | None) -> tuple[int, ...] | None:
    raw: object = (e or {}).get("cmd")
    if not isinstance(raw, list):
        return None
    out: list[int] = []
    items = cast("list[object]", raw)
    for x in items:
        if not isinstance(x, int) or isinstance(x, bool):
            return None
        out.append(x)
    return tuple(out)


def cells(top: Mapping[str, Any] | None) -> list[tuple[int, int, dict[str, Any]]]:
    rows = cast("list[object]", (top or {}).get("rows") or [])
    out: list[tuple[int, int, dict[str, Any]]] = []
    for r, row in enumerate(rows):
        entries = cast("list[object]", row) if isinstance(row, list) else []
        for c, e in enumerate(entries):
            if json.is_object(e):
                out.append((r, c, e))
    return out


def find_cmd(top: Mapping[str, Any] | None, want: Callable[[tuple[int, ...]], bool]) -> Cell | None:
    """The one cell whose command passes want; None when none does, or more than one (which then?)."""
    hits = [(r, c) for r, c, e in cells(top) if (cmd := cmd_of(e)) is not None and want(cmd)]
    return hits[0] if len(hits) == 1 else None


def has_cmd(top: Mapping[str, Any] | None, want: Callable[[tuple[int, ...]], bool]) -> bool:
    return any((cmd := cmd_of(e)) is not None and want(cmd) for _r, _c, e in cells(top))


def texts(top: Mapping[str, Any] | None) -> str:
    out: list[str] = []
    for _r, _c, e in cells(top):
        for key in ("text", "raw", "f"):
            v: object = e.get(key)
            if isinstance(v, str) and v:
                out.append(v)
        opts: list[Any] = list(e.get("options") or [])
        out.extend(str(o) for o in opts if o)
    return " | ".join(out)


def top_of(b: Bot) -> dict[str, Any] | None:
    d = b.dialog()
    top: object = d.get("top") if d.get("open") else None
    return dict(top) if json.is_object(top) else None


def wait_for(b: Bot, want: Callable[[dict[str, Any]], bool], seconds: float = WAIT,
             before: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    """The first menu that passes want (and isn't `before`, by its signature), or None."""
    sig = (before or {}).get("sig")
    end = b.clock.time() + seconds
    while True:
        top = top_of(b)
        if top is not None and (before is None or top.get("sig") != sig) and want(top):
            return top
        if b.clock.time() >= end:
            return None
        b.sleep(POLL)


def choose(b: Bot, top: dict[str, Any], want: Callable[[tuple[int, ...]], bool], what: str) -> None:
    """Choose the one entry of the menu whose command passes want, as Enter does. Stopped (nothing
    chosen) when the menu hasn't it exactly once, or the agent can't choose directly."""
    at = find_cmd(top, want)
    if at is None:
        b.note_dialog({"open": 1, "top": top}, "arnebia transfer: no single %s" % what)
        raise Stopped(_("the menu doesn't show {what} - nothing was chosen (see logs\\dialogs.log)", what=what))
    if not menus.choose_at(b, top, at[0], at[1]):
        raise Stopped(_("the arnebia transfer needs the newer agent: close Mist World and open it again"))


def is_(*head: int) -> Callable[[tuple[int, ...]], bool]:
    """A command starting with these numbers."""
    return lambda cmd: cmd[:len(head)] == head


def said_after(b: Bot, since: int, *patterns: re.Pattern[str], seconds: float = 2.0) -> str | None:
    """The first line the game says after `since` that matches one of the patterns, waited for."""
    end = b.clock.time() + seconds
    while True:
        for line in chores.said_since(b, since):
            if any(p.search(line) for p in patterns):
                return line
        if b.clock.time() >= end:
            return None
        b.sleep(0.2)


# ---------------------------------------------------------------- the bag
def pieces(b: Bot) -> dict[int, dict[str, Any]]:
    """The equipment in the bag (not worn), by uid: type, enhancement level ("p"). Stopped when the
    game sends no list (a game going, a login not finished): an unread bag is never an empty one,
    or every piece in hand would look gone."""
    got: object = b.a.json("mem equipment")
    if not isinstance(got, list):
        raise Stopped(_("the game didn't say what equipment the bag holds - nothing was changed"))
    rows = cast("list[object]", got)
    out: dict[int, dict[str, Any]] = {}
    for r in rows:
        if json.is_object(r) and isinstance(r.get("uid"), int) and not r.get("equipped"):
            out[int(r["uid"])] = dict(r)
    return out


def level_of(row: Mapping[str, Any] | None) -> int:
    v: object = (row or {}).get("p")
    return int(v) if isinstance(v, int) and not isinstance(v, bool) else 0


def bag(b: Bot) -> dict[str, int]:
    """The bag's counts by name. Stopped when the game sent no bag: an unread bag isn't an empty one
    (no arnebia would read as the whole purse spent, no crystals as none come)."""
    got = town.counts(b)
    if getattr(b, "bag_unread", False):
        raise Stopped(_("the game didn't say what the bag holds - nothing was changed"))
    return got


def arnebia(b: Bot) -> int:
    return bag(b).get("arnebia", 0)


def count(b: Bot, name: str) -> int:
    return bag(b).get(name.lower(), 0)


def wait_count(b: Bot, name: str, past: int, seconds: float = SETTLE) -> int:
    """How many of name the bag holds, given a moment to go past `past` (up or down)."""
    end = b.clock.time() + seconds
    while True:
        now = count(b, name)
        if now != past or b.clock.time() >= end:
            return now
        b.sleep(0.25)


# ---------------------------------------------------------------- the payer: buying
@dataclass
class Lap:
    """One run of the payer or the main character."""
    pair: str
    st: State
    cfg: dict[str, Any]
    g: Gear
    did: bool = False              # something was bought, forged, stored, taken, broken or sold

    def save(self) -> None:
        save_state(self.pair, self.st)


def _missed(b: Bot, npc: str, what: str) -> None:
    """A menu that didn't come: the one up instead (if any) in logs/dialogs.log, and how far the
    NPC was in the log - a list that didn't open in a player's game could have been a slow game or
    a character that had moved away from the NPC."""
    seen = top_of(b)
    if seen is not None:
        b.note_dialog({"open": 1, "top": seen}, "arnebia transfer: %s" % what)
    far = _how_far(b, npc)
    if far:
        b.log(_("{npc} was {far}; menu open: {menu}", npc=npc, far=far,
                menu=_("yes (in logs\\dialogs.log)") if seen is not None else _("none")))


def _how_far(b: Bot, npc: str) -> str:
    """"4.2 yards off", "not in sight", or "" when the game can't be read."""
    try:
        s = b.a.json("mem state")
        me: dict[str, Any] = s["self"]
        for e in s["entities"]:
            if e.get("name") == npc:
                return _("{n} yards off", n="%.1f" % math.hypot(float(e["x"]) - float(me["x"]),
                                                                  float(e["y"]) - float(me["y"])))
        return _("not in sight")
    except Exception:  # noqa: BLE001 - a note must never stop the transfer
        return ""


def _merchant_list(b: Bot, g: Gear) -> dict[str, Any]:
    """The merchant's Purchase list, open. Seen in the game: Purchase chosen and no list within 3 s,
    on a lap where every lap before had it at once; so it is asked for again, LIST_TRIES times in all
    (the visit walks back to the merchant first), before the transfer stops."""
    for attempt in range(1, LIST_TRIES + 1):
        npc = town.visit(b, g.merchant)
        home = wait_for(b, lambda t: has_cmd(t, is_(1)) and has_cmd(t, is_(2)))
        if home is None:
            raise Stopped(_("the merchant's menu didn't open"))
        choose(b, home, lambda cmd: cmd == (1,), _("Purchase"))
        top = wait_for(b, lambda t: has_cmd(t, lambda c: len(c) == 2 and c[0] == 1 and c[1] > 1000), before=home)
        if top is not None:
            break
        _missed(b, npc, "the Purchase list didn't open")
        b.close_dialogs()
        if attempt < LIST_TRIES:
            b.log(_("the merchant's list didn't open - asking once more"))
            b.sleep(LIST_RETRY_GAP)
    else:
        raise Stopped(_("the merchant's list didn't open"))
    if not has_cmd(top, lambda c: c == (1, g.type)):
        b.note_dialog({"open": 1, "top": top}, "arnebia transfer: %s not on the list" % g.name)
        raise Stopped(_("the merchant doesn't sell {item} here", item=g.name))
    return top


def buy(b: Bot, lap: Lap, room: Callable[[], bool]) -> str:
    """Buy pieces while room() says one more is in the lap and its cost is covered. Each purchase is noted in
    the state just before its Confirm (pending "buy") and checked by the bag (a new piece of that
    type), so a stop in between leaves no piece bought and unknown. Why buying ended: "enough",
    "money", "limit" (the merchant's), "full" (overweight)."""
    g = lap.g
    if not room():
        return "enough"
    top = _merchant_list(b, g)
    why = "enough"
    try:
        while room():
            before_pieces = pieces(b)
            since = chores.said_mark(b)
            choose(b, top, lambda cmd: cmd == (1, g.type), g.name)
            ask = wait_for(b, lambda t: has_cmd(t, is_(-1)), before=top)
            if ask is None:
                raise Stopped(_("the merchant didn't ask to confirm the purchase"))
            before_money = arnebia(b)
            lap.st.pending = {"kind": "buy", "before": sorted(before_pieces)}
            lap.save()
            choose(b, ask, lambda cmd: cmd == (-1,), _("Confirm"))
            new = _new_piece(b, g, before_pieces)
            said = chores.said_since(b, since)
            if new is None:
                refused = ("limit" if any(TOO_MANY.search(s) for s in said) else
                           "full" if any(OVERWEIGHT.search(s) for s in said) else
                           "money" if any(NO_MONEY.search(s) for s in said) else "")
                if not refused:
                    # nothing said and no piece yet: a slow bag, perhaps - the purchase stays in hand
                    # (pending) and the next half adopts the piece if it came
                    raise Stopped(_("the purchase of {item} didn't show in the bag ({said})", item=g.name,
                                    said=" / ".join(said[-2:]) or _("the game said nothing")))
                lap.st.pending = {}
                lap.save()
                why = refused
                break
            lap.st.bought.append(new)
            lap.st.pending = {}
            lap.did = True
            lap.save()
            b.log(_("bought {item} for {n} arnebia", item=g.name, n=before_money - arnebia(b)))
            # the list stays open after a purchase, its cursor where it was: the next one is chosen there
            again = wait_for(b, lambda t: has_cmd(t, lambda c: c == (1, g.type)), seconds=2.0, before=ask)
            top = again if again is not None else _merchant_list(b, g)
    finally:
        b.close_dialogs()
    return why


def _new_piece(b: Bot, g: Gear, before: Mapping[int, Any]) -> int | None:
    """The uid of a piece of that type that came into the bag since `before`, waited for."""
    end = b.clock.time() + SETTLE
    while True:
        now = pieces(b)
        new = [u for u, r in now.items() if u not in before and r.get("type") == g.type]
        if new:
            return new[0]
        if b.clock.time() >= end:
            return None
        b.sleep(0.25)


def _gone(b: Bot, uid: int, seconds: float = SETTLE) -> bool:
    end = b.clock.time() + seconds
    while True:
        if uid not in pieces(b):
            return True
        if b.clock.time() >= end:
            return False
        b.sleep(0.25)


# ---------------------------------------------------------------- the payer: crystals and the Forger
def _learn(lap: Lap, **values: int) -> None:
    key = "%s %d" % (lap.g.kind.lower(), lap.g.crystal_level)
    seen = lap.st.learned.setdefault(key, {})
    for k, v in values.items():
        if v > 0:
            seen[k] = v


def stock(b: Bot, lap: Lap, want: int) -> int:
    """Bring the bag's crystals for the piece up to `want`: the shards in the bag first, then bought
    at the Shard Broker, made at the Gem Craftsman. How many crystals the bag holds after."""
    g = lap.g
    crystal, shard = g.crystal(), g.shard()
    have = count(b, crystal)
    if have >= want:
        return have
    c = costs(g, lap.st.learned)
    short = want - have
    shards_to_buy = max(0, short * c.per_crystal - count(b, shard))
    # never more shards than the arnebia also makes into crystals: bought and left unmade, they
    # would be money spent for nothing in this lap
    if c.shard_price:
        affordable = max(0, crafting.spare_arnebia(b) - short * c.craft_fee) // c.shard_price
        shards_to_buy = min(shards_to_buy, affordable)
    if shards_to_buy:
        if crafting.buy_shards(b, shard, shards_to_buy, keep_fees=False):
            lap.did = True
    made = crafting.make_crystals(b, g.kind, g.crystal_level, short, crafting.place({"where": lap.cfg["payer_where"]}))
    recipes: dict[str, dict[str, int]] = b.p.get("crystal_recipes") or {}
    recipe: dict[str, int] = recipes.get("%s %d" % (g.kind.lower(), g.crystal_level)) or {}
    _learn(lap, per_crystal=int(recipe.get("shards") or 0), craft_fee=int(recipe.get("fee") or 0))
    if made:
        lap.did = True
    lap.save()
    return count(b, crystal)


@dataclass
class Try:
    level: int                     # the piece's level after the try (or now, when nothing was tried)
    why: str = ""                  # "" (tried), "crystals", "money", "class", "level", "gone"
    need: int = 1                  # the crystals a try takes, as the Forger said


RUNE = re.compile(r"(?i)Enhance (Boost|Protection) Rune")
CHOSEN = re.compile(r"(?i)(?<!not )\bselected\b")


def _runes_off(b: Bot, page: dict[str, Any], uid: int) -> dict[str, Any]:
    """The Forger's page with no rune ticked: the player's runes are never spent here. A rune the
    page shows ticked is chosen once (the game's own switch), and the page read again; one still
    ticked stops the transfer rather than forge with it."""
    for _round in range(2):
        ticked = [(r, c) for r, c, e in cells(page)
                  if any(RUNE.search(t) for t in _entry_words(e)) and any(CHOSEN.search(t) for t in _entry_words(e))]
        if not ticked:
            return page
        r, c = ticked[0]
        if not menus.choose_at(b, page, r, c):
            break
        again = wait_for(b, lambda t: has_cmd(t, lambda x: x[:2] == (3, uid)), before=page)
        if again is None:
            break
        page = again
    raise Stopped(_("a rune is ticked on the Forger's page and wouldn't come off - nothing was forged"))


def _entry_words(e: Mapping[str, Any]) -> list[str]:
    out = [str(e.get(k)) for k in ("text", "raw", "f") if isinstance(e.get(k), str) and e.get(k)]
    opts: list[Any] = list(e.get("options") or [])
    return out + [str(o) for o in opts if o]


def forge(b: Bot, lap: Lap, uid: int) -> Try:
    """One try at the piece's next level, without runes. The level is read again from the bag after."""
    g = lap.g
    where = crafting.place({"where": lap.cfg["payer_where"]})
    crafting.open_craftsman(b, "forger", where)
    try:
        home = wait_for(b, lambda t: has_cmd(t, is_(1)) and has_cmd(t, is_(8)))
        if home is None:
            raise Stopped(_("the Forger's menu didn't open"))
        since = chores.said_mark(b)
        choose(b, home, lambda cmd: cmd == (1,), _("enhance equipment"))
        listed = wait_for(b, lambda t: has_cmd(t, lambda c: len(c) == 4 and c[0] == 2), before=home)
        if listed is None or not has_cmd(listed, lambda c: c[:2] == (2, uid)):
            return Try(level_of(pieces(b).get(uid)), "gone")
        choose(b, listed, lambda cmd: cmd[:2] == (2, uid), g.name)
        page = wait_for(b, lambda t: has_cmd(t, lambda c: c[:2] == (3, uid)), before=listed)
        said = chores.said_since(b, since)
        if page is None:
            if any(WRONG_CLASS.search(s) for s in said):
                return Try(0, "class")
            if any(TOO_LOW.search(s) for s in said):
                return Try(0, "level")
            raise Stopped(_("the Forger's page for {item} didn't come up", item=g.name))
        start = find_cmd(page, lambda c: c[:2] == (3, uid))
        cmd = cmd_of(page["rows"][start[0]][start[1]]) if start is not None else None
        fee = cmd[2] if cmd is not None and len(cmd) > 2 else 0
        need, lv = 1, g.crystal_level
        kind = g.kind
        m = REQUIRES.search(texts(page))
        if m:
            need, lv, kind = int(m.group(1)), int(m.group(2)), m.group(3).title()
        if (kind, lv) != (g.kind, g.crystal_level):
            raise Stopped(_("the Forger asks for Level {lv} {kind} Enhance Crystals for {item}, not the ones the "
                            "transfer makes - nothing was forged", lv=lv, kind=kind, item=g.name))
        _learn(lap, forge_fee=fee)
        was = level_of(pieces(b).get(uid))
        if count(b, g.crystal()) < need:
            return Try(was, "crystals", need)
        if fee and crafting.spare_arnebia(b) < fee:
            return Try(was, "money", need)
        page = _runes_off(b, page, uid)
        money = arnebia(b)
        since = chores.said_mark(b)
        choose(b, page, lambda c: c[:2] == (3, uid), _("start forging"))
    finally:
        b.close_dialogs()
    now = _level_after(b, uid, was, money)
    if any(LACK.search(s) for s in chores.said_since(b, since)):
        return Try(now, "crystals", need)
    lap.did = True
    if g.type not in lap.st.proven:
        lap.st.proven.append(g.type)            # the Forger takes this piece from this payer: buy the rest
        lap.save()
    return Try(now, "", need)


def _level_after(b: Bot, uid: int, was: int, money: int) -> int:
    """The piece's level once the bag shows the try: it goes up, or down (a failure from +3 on), or
    stays (a failure below +3) - then the arnebia gone is what tells the try was made."""
    end = b.clock.time() + SETTLE
    spent_at: float | None = None
    while True:
        lv = level_of(pieces(b).get(uid))
        if lv != was or b.clock.time() >= end:
            return lv
        if spent_at is None and arnebia(b) < money:
            spent_at = b.clock.time()
        elif spent_at is not None and b.clock.time() - spent_at >= 1.0:
            return lv                      # the fee went a second ago and the level hasn't moved: a failure
        b.sleep(0.25)


TRIES_MOST = 60                            # tries at one piece in one run: a safety net


def enhance(b: Bot, lap: Lap) -> str:
    """Every piece of the lap up to the target. Why it ended: "" (all done), "money", "crystals",
    "class", "level"."""
    target = int(lap.cfg["target"])
    for uid in list(lap.st.bought):
        unlisted = 0
        for _try in range(TRIES_MOST):
            b.check()
            row = pieces(b).get(uid)
            if row is None:
                b.log(_("a piece the transfer bought isn't in the bag any more - left out"))
                lap.st.bought = [u for u in lap.st.bought if u != uid]
                lap.save()
                break
            lv = level_of(row)
            if lv >= target:
                break
            if count(b, lap.g.crystal()) < 1 and not _restock(b, lap, target, 1):
                return _short(b, lap)
            t = forge(b, lap, uid)
            if t.why == "crystals":
                if not _restock(b, lap, target, t.need):
                    return _short(b, lap)
                continue
            if t.why in ("money", "class", "level"):
                return t.why
            if t.why == "gone":
                unlisted += 1
                if unlisted >= 2:
                    raise Stopped(_("the Forger doesn't list a piece the transfer bought ({item})", item=lap.g.name))
                continue
            unlisted = 0
            b.log(_("{item}: +{a} to +{b}", item=lap.g.name, a=lv, b=t.level))
            lap.save()
    return ""


def _restock(b: Bot, lap: Lap, target: int, need: int) -> bool:
    """Crystals for the rest of the lap's tries (as many as they are expected to take, at least
    `need`). False when not even `need` came."""
    now = pieces(b)
    levels = [level_of(now.get(u)) for u in lap.st.bought if u in now]
    want = max(need, math.ceil(sum(tries_to(x, target) for x in levels) * SAFETY))
    # no more crystals than the arnebia also pays the Forger for: a crystal made and never used on
    # a try is a shard and a fee spent for nothing
    c = costs(lap.g, lap.st.learned)
    have = count(b, lap.g.crystal())
    shards = count(b, lap.g.shard())
    spare = crafting.spare_arnebia(b)
    for k in range(want, need - 1, -1):
        missing = max(0, k - have)
        price = missing * c.craft_fee + max(0, missing * c.per_crystal - shards) * c.shard_price + k * c.fee
        if price <= spare:
            want = k
            break
    else:
        want = need
    return stock(b, lap, want) >= need


def _short(b: Bot, lap: Lap) -> str:
    """Why no crystal came: no arnebia for one ("money"), or something else ("crystals")."""
    c = costs(lap.g, lap.st.learned)
    return "crystals" if crafting.spare_arnebia(b) >= c.crystal() else "money"


# ---------------------------------------------------------------- the Soul Storehouse
NOTHING_STORED = re.compile(r"(?i)no equipments? or fusion beasts")   # take out with nothing stored


def _soul(b: Bot) -> dict[str, Any]:
    town.visit(b, None, name=SOUL)
    home = wait_for(b, lambda t: has_cmd(t, is_(1)) and has_cmd(t, is_(2)))
    if home is None:
        raise Stopped(_("the Soul Storehouse's menu didn't open"))
    return home


def _take_list(b: Bot) -> dict[str, Any] | None:
    """The Soul Storehouse's take out list, open; None when the account stores nothing (the game
    says so instead of a list). Stopped when it says neither: a list not read is never taken for an
    empty one, or the player's own pieces could be taken for ours."""
    home = _soul(b)
    since = chores.said_mark(b)
    choose(b, home, lambda cmd: cmd == (1,), _("take out"))
    top = wait_for(b, lambda t: has_cmd(t, lambda c: len(c) == 2 and c[0] == 1), before=home)
    if top is not None:
        return top
    if any(NOTHING_STORED.search(s) for s in chores.said_since(b, since)):
        return None
    raise Stopped(_("the Soul Storehouse's list didn't open - nothing was taken"))


def stored_numbers(b: Bot) -> dict[int, str]:
    """What the Soul Storehouse holds for the account, by storage number: the entry's words."""
    try:
        top = _take_list(b)
        out: dict[int, str] = {}
        for _r, _c, e in cells(top):
            cmd = cmd_of(e)
            if cmd is not None and len(cmd) == 2 and cmd[0] == 1:
                out[cmd[1]] = " ".join(_entry_words(e))
        return out
    finally:
        b.close_dialogs()


def _ours(new: Iterable[int], words: Mapping[int, str], g: Gear) -> list[int]:
    return [n for n in new if g.name.lower() in words.get(n, "").lower()]


def deposit(b: Bot, lap: Lap, uids: list[int]) -> str:
    """Put the finished pieces into the Soul Storehouse one by one (the menu closes after each),
    reading the storage after each one: its new number of our piece's name is ours. Each deposit is
    noted in the state first (pending "deposit": the piece and the numbers there before), so a stop
    in between is settled later. "" or "full"."""
    if not uids:
        return ""
    known = stored_numbers(b)
    why = ""
    went = 0
    for uid in uids:
        home = _soul(b)
        try:
            choose(b, home, lambda cmd: cmd == (2,), _("deposit equipment"))
            top = wait_for(b, lambda t: has_cmd(t, lambda c: len(c) == 2 and c[0] == 2), before=home)
            if top is None or not has_cmd(top, lambda c, u=uid: c == (2, u)):
                b.log(_("the Soul Storehouse didn't list a piece to put in - kept in the bag"))
                continue
            lap.st.pending = {"kind": "deposit", "uid": uid, "before": sorted(known)}
            lap.save()
            since = chores.said_mark(b)
            choose(b, top, lambda cmd, u=uid: cmd == (2, u), lap.g.name)
        finally:
            b.close_dialogs()
        heard = said_after(b, since, DEPOSITED, SOUL_FULL)
        if heard and SOUL_FULL.search(heard):
            # full with this many in it (seen live 2026-11-29: 30 places, the account's own pieces
            # included): kept, so a lap buys no more than will go in
            lap.st.learned["soul"] = {"capacity": len(known)}
            lap.st.pending = {}
            lap.save()
            left = [u for u in uids if u in lap.st.bought]
            b.log(_("the Soul Storehouse is full ({n} places, the account's own pieces too): {k} pieces wait in the "
                    "payer's bag for the next lap - free some places there to move more at once",
                    n=len(known), k=len(left)), speak=True)
            why = "full"
            break
        if not _gone(b, uid):
            if heard:                          # "deposited", and the bag still shows it: a slow bag
                raise Stopped(_("the Soul Storehouse took a piece the bag still shows - settled at the next start"))
            lap.st.pending = {}                # nothing said, still in the bag: nothing went in
            lap.save()
            b.log(_("the Soul Storehouse didn't take a piece - kept in the bag"))
            continue
        after = stored_numbers(b)
        _deposited(b, lap, uid, known, after)
        known = after
        went += 1
    if went:
        b.log(_("put {n} pieces in the Soul Storehouse", n=went), speak=True)
    return why


def _deposited(b: Bot, lap: Lap, uid: int, before: Mapping[int, str] | Iterable[int], after: Mapping[int, str]) -> None:
    """A piece that left the bag for the Soul Storehouse: its new storage number noted, the piece no
    longer the payer's. More than one new number of that name (the player put one in meanwhile) and
    none is taken for ours: said, for the player to take out by hand."""
    new = _ours((n for n in after if n not in set(before) and n not in lap.st.stored), after, lap.g)
    if len(new) == 1:
        lap.st.stored.append(new[0])
    else:
        b.log(_("a piece went into the Soul Storehouse, and {k} new ones of that name are there: none is taken "
                "for the transfer's - take it out by hand", k=len(new)), speak=True)
    lap.st.bought = [u for u in lap.st.bought if u != uid]
    lap.st.pending = {}
    lap.did = True
    lap.save()


def take_out(b: Bot, lap: Lap) -> str:
    """Take our storage numbers out one by one, noting each piece's new bag uid (pending "take" first:
    the number and the bag's pieces before). "" or "full"."""
    for number in list(lap.st.stored):
        try:
            top = _take_list(b)
            if top is None or not has_cmd(top, lambda c, n=number: c == (1, n)):
                b.log(_("a piece the transfer put in the Soul Storehouse isn't there any more - left out"))
                lap.st.stored = [n for n in lap.st.stored if n != number]
                lap.save()
                continue
            before = pieces(b)
            lap.st.pending = {"kind": "take", "number": number, "before": sorted(before)}
            lap.save()
            since = chores.said_mark(b)
            choose(b, top, lambda cmd, n=number: cmd == (1, n), lap.g.name)
        finally:
            b.close_dialogs()
        new = _new_piece(b, lap.g, before)
        if new is None:
            if any(OVERWEIGHT.search(s) for s in chores.said_since(b, since)):
                lap.st.pending = {}
                lap.save()
                return "full"
            # a slow bag, perhaps: the take out stays in hand (pending), settled by the next half
            raise Stopped(_("a piece taken out of the Soul Storehouse didn't show in the bag"))
        lap.st.stored = [n for n in lap.st.stored if n != number]
        lap.st.taken.append(new)
        lap.st.pending = {}
        lap.did = True
        lap.save()
    return ""


# ---------------------------------------------------------------- the main character: breaking and selling
def _breakdown_list(b: Bot, uid: int, at_zero: bool) -> dict[str, Any] | None:
    """The Blacksmith's Breakdown Equipment list once it shows this piece, or None (closed, with the
    menu seen in logs/dialogs.log). Seen in a player's game: 16 pieces broken one after the other,
    then the 17th wasn't on the list in time, and broken at once on the next Start - so a list
    without the piece is asked for again, LIST_TRIES times in all, before the transfer stops. A piece at +0 (never on
    the list) and "nothing to break down" from the Blacksmith are final at once."""
    for attempt in range(1, LIST_TRIES + 1):
        npc = town.visit(b, "blacksmith")
        home = wait_for(b, lambda t: has_cmd(t, is_(3)) and has_cmd(t, is_(1)))
        if home is None:
            raise Stopped(_("the Blacksmith's menu didn't open"))
        since = chores.said_mark(b)
        choose(b, home, lambda cmd: cmd == (3,), _("Breakdown Equipment"))
        listed = wait_for(b, lambda t: has_cmd(t, lambda c, u=uid: c == (1, u)), before=home)
        if listed is not None or at_zero:
            return listed
        _missed(b, npc, "piece %d not on the breakdown list" % uid)
        if any(NOTHING_TO_BREAK.search(s) for s in chores.said_since(b, since)):
            raise Stopped(_("the Blacksmith says there is nothing to break down - the piece is kept"))
        b.close_dialogs()
        if attempt < LIST_TRIES:
            b.log(_("the Blacksmith didn't list the piece to break down - asking once more"))
            b.sleep(LIST_RETRY_GAP)
    return None


def breakdown(b: Bot, lap: Lap) -> None:
    """Break the pieces taken out down at the Blacksmith, noting the crystals each gave (pending
    "breakdown" before the last confirm: the piece, its crystal and how many the bag had)."""
    for uid in list(lap.st.taken):
        row = pieces(b).get(uid)
        if row is None:
            b.log(_("a piece the transfer took out isn't in the bag any more - left out"))
            lap.st.taken = [u for u in lap.st.taken if u != uid]
            lap.save()
            continue
        try:
            listed = _breakdown_list(b, uid, level_of(row) < 1)
            if listed is None:
                if level_of(row) < 1:
                    b.log(_("a piece at +0 can't be broken down - left in the bag"), speak=True)
                    lap.st.taken = [u for u in lap.st.taken if u != uid]
                    lap.save()
                    continue
                raise Stopped(_("the Blacksmith didn't list the piece to break down"))
            m = GETS.search(texts(listed))
            gives = int(m.group(1)) if m else level_of(row)
            crystal = ("Level %s %s Enhance Crystal" % (m.group(2), m.group(3).title())) if m else lap.g.crystal()
            choose(b, listed, lambda cmd, u=uid: cmd == (1, u), lap.g.name)
            ask = wait_for(b, lambda t: has_cmd(t, is_(-1)), before=listed)
            if ask is None:
                raise Stopped(_("the Blacksmith didn't ask to confirm"))
            choose(b, ask, lambda cmd: cmd == (-1,), _("Confirm"))
            again = wait_for(b, lambda t: has_cmd(t, lambda c, u=uid: c == (2, u)), before=ask)
            if again is None:
                raise Stopped(_("the Blacksmith didn't ask to confirm a second time"))
            had = count(b, crystal)
            lap.st.pending = {"kind": "breakdown", "uid": uid, "crystal": crystal, "had": had}
            lap.save()
            choose(b, again, lambda cmd, u=uid: cmd == (2, u), _("confirm"))
        finally:
            b.close_dialogs()
        got = _arrived(b, crystal, had, gives)
        if not _gone(b, uid):
            lap.st.pending = {}
            lap.save()
            raise Stopped(_("the piece is still in the bag after the Breakdown"))
        _broke(b, lap, uid, crystal, got)


def _broke(b: Bot, lap: Lap, uid: int, crystal: str, got: int) -> None:
    lap.st.taken = [u for u in lap.st.taken if u != uid]
    lap.st.crystals[crystal] = lap.st.crystals.get(crystal, 0) + max(0, got)
    lap.st.pieces += 1
    lap.st.pending = {}
    lap.did = True
    lap.save()
    b.log(_("broke a piece down into {n} {crystal}", n=got, crystal=crystal))


SIDES = {"buy": "give", "deposit": "give", "take": "take", "breakdown": "take"}


def settle(b: Bot, lap: Lap, side: str) -> None:
    """The action a stopped half of this side left begun (State.pending), seen through from what the
    bag and the storage show now: a purchase that went through is the payer's piece, a deposit's or a
    take out's storage number and piece are noted, a Breakdown's crystals counted. The other side's
    action is left for its own half: only its character's bag says how it went."""
    p = lap.st.pending
    kind = p.get("kind")
    if not kind or SIDES.get(str(kind)) != side:
        return
    before = set(p.get("before") or [])
    if kind == "buy":
        now = pieces(b)
        new = [u for u, r in now.items() if u not in before and r.get("type") == lap.g.type and u not in lap.st.bought]
        lap.st.bought.extend(new[:1])
        if new:
            b.log(_("the last purchase went through before the stop: the piece is the transfer's"))
    elif kind == "deposit":
        uid = int(p.get("uid") or 0)
        if uid not in pieces(b):
            _deposited(b, lap, uid, before, stored_numbers(b))
    elif kind == "take":
        number = int(p.get("number") or 0)
        if number not in stored_numbers(b):
            now = pieces(b)
            new = [u for u, r in now.items() if u not in before and r.get("type") == lap.g.type and u not in lap.st.taken]
            lap.st.stored = [n for n in lap.st.stored if n != number]
            lap.st.taken.extend(new[:1])
    elif kind == "breakdown":
        uid = int(p.get("uid") or 0)
        crystal = str(p.get("crystal") or lap.g.crystal())
        if uid not in pieces(b):
            _broke(b, lap, uid, crystal, count(b, crystal) - int(p.get("had") or 0))
    lap.st.pending = {}
    lap.save()


def _arrived(b: Bot, name: str, had: int, want: int) -> int:
    end = b.clock.time() + SETTLE
    while True:
        got = count(b, name) - had
        if got >= want or b.clock.time() >= end:
            return max(0, got)
        b.sleep(0.25)


def break_crystals(b: Bot, lap: Lap) -> str:
    """Break the crystals the pieces gave into shards (only that many: the player's own stay). ""
    or "full" (the bag too heavy for what comes out)."""
    where = crafting.place({"where": lap.cfg["receiver_where"]})
    for crystal, n in list(lap.st.crystals.items()):
        item = gembreak.parse(crystal)
        if item is None or not item.crystal:
            lap.st.crystals.pop(crystal, None)
            continue
        n = min(n, count(b, crystal))
        if n <= 0:
            lap.st.crystals.pop(crystal, None)
            lap.save()
            continue
        shard = "%s Enhance Crystal Shard" % ("Weapon" if item.crystal == "weapon" else "Equipment")
        had = count(b, shard)
        try:
            gone = gembreak._break(b, where, item, n)  # pyright: ignore[reportPrivateUsage]
        except gembreak.TooHeavy:
            return "full"
        if gone <= 0:
            raise Stopped(_("the Gem Craftsman didn't break the {crystal}", crystal=crystal))
        came = max(0, count(b, shard) - had)
        left = lap.st.crystals.get(crystal, 0) - gone
        if left > 0:
            lap.st.crystals[crystal] = left
        else:
            lap.st.crystals.pop(crystal, None)
        lap.st.shards[shard] = lap.st.shards.get(shard, 0) + came
        lap.did = True
        lap.save()
    return ""


def sell(b: Bot, lap: Lap) -> None:
    """Sell the shards the crystals gave (only that many) at the Shard Broker."""
    for shard, n in list(lap.st.shards.items()):
        n = min(n, count(b, shard))
        if n <= 0:
            lap.st.shards.pop(shard, None)
            lap.save()
            continue
        had = count(b, shard)
        town.sell_shards(b, [shard], at_most={shard.lower(): n})
        gone = max(0, had - count(b, shard))
        left = lap.st.shards.get(shard, 0) - gone
        if left > 0:
            lap.st.shards[shard] = left
        else:
            lap.st.shards.pop(shard, None)
        if gone:
            lap.did = True
        lap.save()
        if gone < n:
            raise Stopped(_("the Shard Broker took {k} of the {n} {shard}", k=gone, n=n, shard=shard))


# ---------------------------------------------------------------- the two halves
def payer_info(p: Mapping[str, Any]) -> tuple[str | None, int | None]:
    """(class, level) from a character's last scan, as Character, Scan now reads them."""
    scan: Mapping[str, Any] = p.get("scan") or {}
    cls_raw: object = scan.get("class")
    level_raw: object = scan.get("level")
    cls = cls_raw if isinstance(cls_raw, str) and cls_raw else None
    level = int(level_raw) if isinstance(level_raw, int) and not isinstance(level_raw, bool) and level_raw > 0 else None
    return cls, level


def chosen(cfg: Mapping[str, Any], payer: Mapping[str, Any]) -> Gear | None:
    """The piece the settings name, or the best the payer can use (None while its class isn't
    known: the best of every class would be one it can't enhance)."""
    if int(cfg.get("gear") or 0):
        return gear(int(cfg["gear"]))
    cls, level = payer_info(payer)
    return best(cls, level) if cls else None


def _lap(b: Bot, side: str) -> Lap:
    """The settings and state of this run's half, checked: the right character, the newer agent, a
    piece. The pieces already in hand keep their own type (the setting may have changed since)."""
    cfg = load_settings()
    if not cfg["payer"] or not cfg["receiver"]:
        raise Stopped(_("set the arnebia transfer up first: Tools, Arnebia transfer"))
    who = cfg["payer"] if side == "give" else cfg["receiver"]
    key = str(getattr(b, "profile_key", "") or "")
    if not key or not settings.same_character(key, who):
        raise Stopped(_("{name} is logged in, not {who}: the transfer's {side} is that character's",
                        name=settings.profile_display(key) if key else "?", who=settings.profile_display(who),
                        side=_("payer") if side == "give" else _("main character")))
    pair_of = {"give": cfg["payer"], "take": cfg["receiver"]}
    if settings.profile_server(key):       # (the game's own word on its server counts, the saved one may lack it)
        pair_of[side] = key
    apart = two_servers(pair_of["give"], pair_of["take"])
    if apart:
        raise Stopped(apart)
    if int(getattr(b, "agent_version", 0) or 0) < CHOOSE_AGENT:
        raise Stopped(_("the arnebia transfer needs the newer agent: close Mist World and open it again"))
    pair = pair_key(cfg["payer"], cfg["receiver"])
    st = load_state(pair)
    in_hand = bool(st.bought or st.receiving() or st.pending)
    g = gear(st.gear) if in_hand and st.gear else chosen(cfg, b.p if side == "give" else settings.load_profile(cfg["payer"]))
    if g is None:
        raise Stopped(_("no piece of equipment the payer can use is known - scan the payer (Character, Scan now) "
                        "or choose a piece in Tools, Arnebia transfer"))
    if not in_hand:
        st.gear = g.type
    return Lap(pair, st, cfg, g)


def _purse(b: Bot) -> int | None:
    """The arnebia now, or None when the game can't say (a lost game, a bag not read yet after the
    login): the totals are then left as they are rather than spoiled."""
    try:
        return arnebia(b)
    except Exception:              # Stopped (no bag), the game gone while the half ended: never a crash
        return None


def give(b: Bot) -> str:
    """The payer's half of a lap. What it ended on (the window says it)."""
    lap = _lap(b, "give")
    st, cfg, g = lap.st, lap.cfg, lap.g
    start, fees = _purse(b), smith.spent(b)
    back: Callable[[], None] = lambda: None
    try:
        # this half's reserve, not the Gem Maker's - and only this half's: a script's restock after it reads the
        # character's own
        back = settings.set_for_now(b.p, {"gem_keep_arnebia": int(cfg["reserve"])})
        stored_before = len(st.stored)
        settle(b, lap, "give")
        cls, scanned = payer_info(b.p)
        level = chores.char_level(b) or scanned
        if not usable(g, cls, level):
            st.over = True
            raise Stopped(_("the payer is level {n}, {item} needs level {m}", n=level, item=g.name, m=g.level)
                          if level and level < g.level else _("{item} isn't for the payer's class", item=g.name))
        return _give(b, lap, stored_before)
    except Stopped as e:
        if not st.note or st.note != str(e):
            st.note = str(e)
        raise
    finally:
        try:
            end = _purse(b)
            if start is not None and end is not None:
                st.spent += max(0, start - end - (smith.spent(b) - fees))    # a repair on the way isn't given
            lap.save()
        finally:
            back()


def _give(b: Bot, lap: Lap, stored_before: int) -> str:
    st, cfg, g = lap.st, lap.cfg, lap.g
    target = int(cfg["target"])
    mine = pieces(b)
    lost = [u for u in st.bought if u not in mine]
    if lost:
        b.log(_("{n} pieces the transfer bought aren't in the bag any more - left out", n=len(lost)))
    st.bought = [u for u in st.bought if u in mine]          # sold or thrown away by hand meanwhile
    lap.save()
    c = costs(g, st.learned)

    # the Soul Storehouse's free places, once its size is known: no more is bought than will go in
    capacity = int((st.learned.get("soul") or {}).get("capacity") or 0)
    places = max(0, capacity - len(stored_numbers(b))) if capacity else None

    def room() -> bool:
        # until the Forger has taken this piece from this payer once, only one is bought: a piece
        # it refuses (the class) would be worth 500 to the merchant
        most = int(cfg["per_lap"]) if g.type in st.proven else 1
        if places is not None:
            most = min(most, places)
        if len(st.bought) >= most:
            return False
        now = pieces(b)
        levels = [level_of(now.get(u)) for u in st.bought] + [0]
        need = g.price + money_needed(levels, target, c, count(b, g.crystal()), count(b, g.shard()))
        return crafting.spare_arnebia(b) >= need
    why_buy = buy(b, lap, room)
    why = enhance(b, lap)
    if not why and g.type in st.proven and room():
        why_buy = buy(b, lap, room)        # proven by the first piece: the rest of the lap
        why = enhance(b, lap)
    if why in ("class", "level"):
        st.over = True
        raise Stopped(_("the game says {item} isn't for the payer's class", item=g.name) if why == "class" else
                      _("the game says the payer's level is too low for {item}", item=g.name))
    # every piece at the target goes; when the arnebia or the crystals ran out, every piece at +1
    # or more goes too (it gives a crystal a level). Those at +0 stay with the payer, to be finished
    # at the next Start: sold back they would bring 500 of the 10 000 or 20 000 they cost.
    now = pieces(b)
    ready = [u for u in st.bought if level_of(now.get(u)) >= (target if not why else 1)]
    full = deposit(b, lap, ready)
    handed = len(st.stored) - stored_before
    if handed > 0:
        st.laps += 1
    st.resume_at = 0.0
    if why_buy == "limit" and not handed and not lap.did and not st.bought and st.waits < LIMIT_WAITS_MOST:
        # the merchant sells again later (its own words: "please come back later"): the payer
        # goes again then, the transfer isn't over
        st.waits += 1
        st.resume_at = time.time() + LIMIT_WAIT
        st.note = _("the merchant sells no more for now - the payer goes on in {n} minutes", n=int(LIMIT_WAIT // 60))
        return st.note
    if lap.did:
        st.waits = 0
    if places == 0 and not handed and not lap.did:
        st.over = True                  # no place left for a piece: nothing to do until some are freed
        st.note = _("the Soul Storehouse is full: free some places in it, then start again")
        return st.note
    if why or (not handed and not lap.did):
        st.over = True                  # what was handed over is still taken (next_side: take first)
        st.note = (_("the payer can't pay for more") if why == "money" or why_buy == "money" else
                   _("no crystals could be made for the pieces") if why == "crystals" else
                   _("the merchant sells no more for now - start again later") if why_buy == "limit" else
                   _("the payer's bag is too heavy to buy a piece") if why_buy == "full" else
                   _("the payer can't pay for another piece"))
    elif full == "full" and not handed:
        st.over = not st.stored
        st.note = _("the Soul Storehouse is full")
    else:
        st.note = ""
    return st.note or _("{n} pieces are in the Soul Storehouse for the main character", n=len(st.stored))


def take(b: Bot) -> str:
    """The main character's half of a lap. What it ended on."""
    lap = _lap(b, "take")
    st = lap.st
    start, fees = _purse(b), smith.spent(b)
    back: Callable[[], None] = lambda: None
    try:
        # the Gem Craftsman's fees come out of what the shards bring: none of the main character's
        # own reserve (the Gem Maker's, 20 000 by default) holds the crystals back - during this half only
        back = settings.set_for_now(b.p, {"gem_keep_arnebia": 0})
        settle(b, lap, "take")
        for _round in range(3):                       # a bag too heavy: sell, then take out the rest
            heavy = take_out(b, lap)
            breakdown(b, lap)
            heavy = break_crystals(b, lap) or heavy
            sell(b, lap)
            if not heavy:
                break
        if not st.receiving() and not st.bought:
            st.gear = 0                               # nothing in hand: the next lap takes the setting's piece
        st.note = ""
        now = _purse(b)
        more = (now or 0) - (start or 0) + smith.spent(b) - fees      # (a repair on the way was not the transfer's)
        return _("the main character has {n} arnebia from the transfer so far", n=st.received + max(0, more))
    except Stopped as e:
        st.note = str(e)
        raise
    finally:
        try:
            end = _purse(b)
            if start is not None and end is not None:
                st.received += max(0, end - start + smith.spent(b) - fees)
            lap.save()
        finally:
            back()


def run(b: Bot, what: str) -> str:
    """`transfer give` / `transfer take`."""
    if what == "give":
        answer = give(b)
    elif what == "take":
        answer = take(b)
    else:
        raise Stopped(_("transfer what? give or take"))
    b.log(answer, speak=True)
    return answer


HOW = N_("write it as: transfer give  or  transfer take (Tools, Arnebia transfer runs them)")
