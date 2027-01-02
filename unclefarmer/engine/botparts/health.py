"""Staying alive: the look-after step of every loop, death, MP, potions, the class's own heal and resting.

Part of the Bot class (engine/bot.py), which puts these mixins together; methods call each other
through self whatever part they live in.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Literal, NoReturn

from ... import atlas, gamekeys, jsonio
from ...i18n import _
from .. import beasts, combat, followopts, hazards, players, poisonmap, potions, repair, teamhunt, zonefarm
from .base import (CONFIRM, RESPAWN, STOPPING, LosingFight, Respawned, Stopped, is_respawn_menu, potion_kind)
from ...link import GameLink
from .parts import as_bot, Parts


ASK_EVERY = 3.0       # seconds between keyless HP/MP requests (agent 39): no key, so no reason to wait long
ASK_QUIET = 10.0      # the same while MP is well above the potion mark
SHEET_ASK_EVERY = 5.0  # seconds between keyless sheet requests (agent 43): fresh after every kill
RESPAWN_ASK_AGAIN = 180.0   # seconds: a follower's "how do I respawn?" asked again while unanswered
# a follower's respawn answers (messages.cmd_respawn) -> the respawn menu entries to try, in order
FOLLOW_RESPAWN: dict[str, list[str]] = {"crystal": ["crystal_spot", "crystal_map"], "map": ["map"], "city": ["city"]}
RESPAWN_MENU_WAIT = 90.0   # seconds a death waits for the respawn menu before asking the player
MP_TOP_UP = 2         # blue potions drunk at most before a cast that needs MP (mp_up_to)
MP_TOP_UP_WAIT = 15.0  # seconds at most waited for a blue potion's cooldown then
MP_TAKES = 1.0        # seconds for a potion's MP to show
SHEET_WAIT = 2.0     # how long a forced keyless reading waits for the sheet (it comes in ~0.3 s)
STARTUP_VITALS_WAIT = 3.0  # seconds to wait for the first async ask vitals reply before ending startup check


class HealthMixin(Parts):
    POTIONS_LOW = 20      # warn once when this few are left
    beast_seen: tuple[dict[str, Any] | None, float] | None = None    # (beasts.owned: what the panel showed on)
    beast_changed_at = 0.0       # ... and when that last changed
    swift_hp = 0                 # the max HP the Swift beast we ride adds, as last looked
    _panel_looked = False
    heal_lacks_mp = False        # no magic for the class's quick heal, as last looked
    heal_magic: tuple[float, float] | None = None    # (MP, max MP) the heal skills are pressed by (magic_left)
    POTIONS_READ = 60.0      # seconds a reading of the hotkeys and potions stands
    POTIONS_READ_LOW = 5.0   # ... with a potion stack at POTIONS_LOW or under
    agent_ask: bool = False
    agent_sheet: bool = False
    keys_to_fill: bool
    potion_slots: tuple[float, dict[str, tuple[str, str]], dict[str, str], dict[str, int]] | None
    potion_held: set[str]        # every hotkey with something on it at the last reading (not only the first per item)
    _heals: bool
    _support_at: float
    _potions_stopped: bool
    _told_potion: dict[str, tuple[str | None, int, float]]
    _potions_had: dict[str, bool]
    _potions_out: dict[str, float]
    _potions_warned: set[str]
    _potions_warned_out: set[str]
    deaths: int
    last_hp_key: float
    last_mp_key: float
    last_vitals_key: float
    maxmp: int
    mp_peak: int
    mp_seen: float
    mp_added: float
    _mp_spent_at: float
    dead_noted: bool             # this death is counted (handle_death); False once alive again
    mp_mark: float
    low_since: float | None
    no_rest_until: float
    resting: bool
    _init_health_done: bool
    _init_health_started_at: float | None
    _combat_vitals_armed: bool
    _attack_vitals_until: float
    pet_vitals_at: float

    @property
    def _game(self) -> GameLink:
        return self.a

    def potion(self, kind: str) -> tuple[str | None, str | None]:
        """(key, potion name) for an HP ("hp"), MP ("mp") or pet ("pet_hp", "pet_mp") potion. The
        profile's <kind>_potion names the potion to use, or "auto": the strongest red (HP) or blue
        (MP) potion sitting in the game's hotkey slots (world.aj: slot -> [type, bag uid]), never a
        pet potion for us; with none on a hotkey, the strongest one in the bag. Slot keys come from
        input.ini (W_USE1..12 = 1..0 - =). A potion that isn't on a hotkey comes back as
        (None, name): look_after then uses it from the bag between fights, and keyslots.refill
        puts it on an empty hotkey. A <kind>_key typed in an old profile still wins, unless nothing
        is left on it: the game then does nothing when it is pressed, so with "auto" the best other
        one is drunk, said once. A named potion the bag has none of comes back as (None, None) - no
        other potion is drunk in its place, and that is said once. The run stops when what is drunk
        here runs out: the named potion, else every potion of the kind (watch_potions)."""
        want = (self.p.get(kind + "_potion") or "auto").strip()
        key = self.p.get(kind + "_key", "auto") or ""
        named = want.lower() != "auto"
        key_empty = key != "auto" and self._typed_key_empty(kind, key)
        if key != "auto" and not key_empty:
            return key, (want if named else None)
        cache = self._potion_cache()
        if not named:
            hit = cache[1].get(kind)
            if not hit and kind in ("hp", "mp", "pet_hp", "pet_mp"):
                hit = None, self.strongest_in_bag(kind, cache[3])
            hit_key, hit_name = hit or (None, None)
            stood: set[str] = self.__dict__.setdefault("_stood_in", set[str]())
            if not key_empty:
                stood.discard(kind)
            elif hit_name and kind not in stood:
                stood.add(kind)
                self.log(_("nothing is left on key {key} - drinking {other} instead", key=key, other=hit_name),
                         speak=True)
            return hit_key, hit_name
        low = want.lower()
        hit = cache[2].get(low)
        gone: set[str] = self.__dict__.setdefault("_chosen_gone", set[str]())
        if hit or cache[3].get(low):
            gone.discard(kind)
            return hit, want
        if cache[3] and kind not in gone:     # (a bag that couldn't be read is no reason to say so)
            gone.add(kind)
            self.log(_("{item} is used up - no other potion will be drunk in its place", item=want), speak=True)
        return None, None

    def _potion_cache(self) -> tuple[float, dict[str, tuple[str, str]], dict[str, str], dict[str, int]]:
        """The hotkeys and the bag's potions, read once a minute - every few seconds while a stack
        is low enough to be used up before the next reading."""
        cache = getattr(self, "potion_slots", None)
        if cache:
            low = any(n <= self.POTIONS_LOW and potion_kind(name) for name, n in cache[3].items())
            if self.clock.time() - cache[0] < (self.POTIONS_READ_LOW if low else self.POTIONS_READ):
                return cache
        return self._read_potion_slots(cache)

    def _typed_key_empty(self, kind: str, key: str) -> bool:
        """An old profile's typed potion key that has nothing left on it while the bag still holds a
        potion of that kind: that key is then worth nothing."""
        if key not in gamekeys.slot_key_list():
            return False
        cache = self._potion_cache()
        return key not in getattr(self, "potion_held", set[str]()) and self.strongest_in_bag(kind, cache[3]) is not None

    def hotkey_of(self, name: str) -> str | None:
        """The key (1 .. =) of the hotkey slot holding this item, or None. Read with the potion
        slots, again at most every minute."""
        cache = getattr(self, "potion_slots", None)
        if not cache or self.clock.time() - cache[0] >= 60:
            cache = self._read_potion_slots(cache)
        return cache[2].get(name.lower())

    def _read_potion_slots(self, old: tuple[float, dict[str, tuple[str, str]], dict[str, str], dict[str, int]] | None) -> tuple[float, dict[str, tuple[str, str]], dict[str, str], dict[str, int]]:
        now = self.clock.time()
        keys = gamekeys.slot_key_list()
        raw_slots = self._game.json("mem slots")
        raw_rows = self._game.json("mem bagfull")
        found: dict[str, tuple[int, str, str]] = {}
        by_name: dict[str, str] = {}
        held: set[str] = set()
        bag: dict[str, int] = {}
        if jsonio.is_object(raw_slots) and jsonio.is_array(raw_rows):
            slots = raw_slots
            rows: list[dict[str, Any]] = raw_rows
            by_uid = {r["uid"]: r for r in rows}
            by_type: dict[Any, dict[str, Any]] = {}
            for r in rows:
                if r.get("count"):
                    bag[r["name"].lower()] = bag.get(r["name"].lower(), 0) + r["count"]
                if r.get("type") is not None and r.get("count"):
                    by_type.setdefault(r["type"], r)
            rank = ("small", "medium", "large", "super", "potent")
            for idx, v in slots.items():
                # a slot is [item type, bag uid]; the uid goes stale when the stack changes, the
                # type doesn't (live: slot 2's Large Blue Potion uid was gone, the potions weren't)
                r: dict[str, Any] | None = None
                if jsonio.is_array(v):
                    slot = v
                    if len(slot) > 1 and slot[0] > 1:   # (a fusion beast is [0, id], a pet [1, id])
                        r = by_type.get(slot[0]) or by_uid.get(slot[1])
                i = int(idx) - 1
                if not r or not r.get("count") or not 0 <= i < len(keys):
                    continue
                name = r["name"].lower()
                held.add(keys[i])
                by_name.setdefault(name, keys[i])    # any item: toolboxes are looked up here too
                k = potion_kind(name)
                if not k:
                    continue
                strength = max([n for n, w in enumerate(rank) if w in name] or [0])
                if k not in found or strength > found[k][0]:
                    found[k] = (strength, keys[i], r["name"])
        picked: dict[str, tuple[str, str]] = {k: (v[1], v[2]) for k, v in found.items()}
        if not old or old[1] != picked:
            for k, v in found.items():
                self.log(_("{what} potion: {item} on key {key}", what=k.upper(), item=v[2], key=v[1]))
            if old:
                self.potion_keys_lost(old[1], picked, bag)
        self.potion_held = held
        self.potion_slots = (now, picked, by_name, bag)
        return self.potion_slots

    def potion_keys_lost(self, before: dict[str, tuple[str, str]], now: dict[str, tuple[str, str]], bag: dict[str, int]) -> None:
        """Say so when the red or blue potion we drank from a hotkey is no longer there, and have
        keyslots.refill put what the bag still holds on an empty hotkey between fights. Used up
        is the common case; a hotkey can also be taken over: Left Ctrl + a hotkey puts the panel
        item under the cursor on it (live: a pet summoned through the pet panel took the blue
        potions' key, and the bot drank no blue for the rest of the night with 345 in the bag)."""
        for kind in ("hp", "mp", "pet_hp", "pet_mp"):
            old = before.get(kind)
            if not old or now.get(kind) == old:
                continue
            key, item = old
            if bag.get(item.lower()):
                self.log(_("{item} is no longer on key {key} - the game put something else there",
                           item=item, key=key), speak=True)
            elif not now.get(kind):
                self.log(_("the {item} on key {key} are used up", item=item, key=key), speak=True)
            if not now.get(kind) and self.strongest_in_bag(kind, bag):
                self.keys_to_fill = True

    @staticmethod
    def strongest_in_bag(kind: str, bag: dict[str, int]) -> str | None:
        """The strongest potion of that kind in the bag (name -> count): red ("hp"), blue ("mp"),
        or the pet's ("pet_hp", "pet_mp") - never a pet's for us; None without one."""
        rank = ("small", "medium", "large", "super", "potent")
        names = [n for n, c in bag.items() if c and potion_kind(n) == kind]
        if not names:
            return None
        best = max(names, key=lambda n: (max([i for i, w in enumerate(rank) if w in n] or [0]), bag[n]))
        return best.title()          # (the bag panel matches names in any case)

    def potion_stock(self, kind: str) -> int | None:
        """How many potions of that kind ("hp", "mp") the bag holds (just the potion the player named, when one is named), from the last slot
        reading (at most a minute old); None before the first reading."""
        cache = getattr(self, "potion_slots", None)
        if not cache:
            return None
        want = str(self.p.get(kind + "_potion") or "auto").strip().lower()
        if want != "auto":
            # a potion the player named: running out of THAT one is running out (the stop, or the restock trip,
            # follows), however many others of the kind the bag still holds
            return cache[3].get(want, 0)
        return sum(n for name, n in cache[3].items() if potion_kind(name) == kind)

    def watch_potions(self, now: float) -> None:
        """Running out of potions ends the run instead of farming on without them: a melee class
        can drink one every half minute, and with none left the next pack kills it. A warning
        first, when few are left; at none, read the bag again a few seconds later to be sure, then
        stop - the guard then defends and ends at the plan's end place. Potions a restock trip of
        this run can still bring (town.brings_potions) are left to it; a class that heals itself
        goes on without reds while it takes blue potions (_heal_goes_on)."""
        if not self.p.get("stop_when_out_of_potions", True) or self._potions_stopped:
            return        # once: the guard's defend() and finish() run through here too
        for kind, label in (("hp", _("red")), ("mp", _("blue"))):
            if kind == "mp" and not self.p.get("mp_use", True):
                continue
            stock = self.potion_stock(kind)
            if stock is None:
                continue
            had = self._potions_had
            if stock > 0:
                had[kind] = True
                self._potions_out.pop(kind, None)
                if kind == "hp":
                    self._potions_out.pop("heal", None)
                if stock <= self.POTIONS_LOW and kind not in self._potions_warned:
                    self._potions_warned.add(kind)
                    self.log(_("only {n} {kind} potions left", n=stock, kind=label), speak=True)
                continue
            if not had.get(kind):
                continue      # never carried any (the start says so)
            if not self._fights_on():
                continue      # a tool that stores or sells them, a walk, an errand: nothing to stop for
            if self._restock_brings(kind):
                continue      # a restock trip brings more
            since = self._potions_out.get(kind)
            if since is None:
                self._potions_out[kind] = now
                self._read_potions_again()
                continue
            if now - since < 3:
                continue
            if kind == "hp" and self._heal_goes_on(now):
                continue
            self._stop_out_of(kind, label)

    def _read_potions_again(self) -> None:
        """The next look at the potions reads the bag anew."""
        if self.potion_slots is not None:
            self.potion_slots = (0.0, self.potion_slots[1], self.potion_slots[2], self.potion_slots[3])

    def _heal_goes_on(self, now: float) -> bool:
        """Out of red potions: does a class that heals with its own skill go on without them? Only while it
        takes blue potions ("Use MP potions" ticked, and some to drink or a restock rule bringing more):
        the skill alone runs out of magic. Blue ones missing from the bag are looked at twice, as the red
        ones were. False, with why said aloud, when the run is to stop."""
        book = getattr(self, "skillbook", None)      # (read again after a pause: the heal may be gone)
        if not (getattr(self, "_heals", False) and (book is None or book.ok and book.healer())):
            return False
        if not self.p.get("mp_use", True):
            self.log(_("no red potions left and \"Use MP potions\" is unticked: the heal skill alone would run "
                       "out of magic"), speak=True)
            return False
        if self.potion_stock("mp") != 0 or self._restock_brings("mp"):
            self._potions_out.pop("heal", None)
            if "hp" not in self._potions_warned_out:
                self._potions_warned_out.add("hp")
                self.log(_("no red potions left - healing with skills only"), speak=True)
            return True
        since = self._potions_out.get("heal")
        if since is None:
            self._potions_out["heal"] = now
            self._read_potions_again()
            return True
        if now - since < 3:
            return True
        if self._reserve_blocks("mp"):
            self.log(_("{kind} potions can't be refilled: the arnebia reserve would be used", kind=_("blue")),
                     speak=True)
        self.log(_("no red potions left and no blue potion to drink: the heal skill alone would run out of magic"),
                 speak=True)
        return False

    def _heal_goes_on_again(self) -> bool:
        """For a run carried on after a stop for want of red potions, before its first look after itself: a class
        that heals with its own skill farms on while it takes blue potions (_heal_goes_on judges from then on).
        The skills are read now if nothing has read them yet."""
        p = self.p
        if self.walk_only or not (p.get("mp_use", True) and p.get("heal_with_skill", True)
                                  and p.get("smart_skills", True)):
            return False
        if not (self.potion_stock("mp") != 0 or self._restock_brings("mp")):
            return False
        if self.skillbook is None:
            self.skillbook = combat.SkillBook(as_bot(self))
        healer = self._heal_on_keys()
        if healer is None:
            return False
        self._now_heals(healer)
        return True

    def _stop_out_of(self, kind: str, label: str) -> NoReturn:
        """End the run for want of potions of that kind. When the arnebia reserve is what kept a
        restock from refilling them, that is said first (once: the stop is once): the player can
        change it, and a stop with no cause given reads as a fault."""
        if self._reserve_blocks(kind):
            self.log(_("{kind} potions can't be refilled: the arnebia reserve would be used", kind=label), speak=True)
        self._potions_stopped = True
        stop = Stopped(_("out of {kind} potions - stopping", kind=label), final=True)
        if (self.p.get("practise_when_out_of_potions", False) and getattr(self, "farm_filter", None) is not None
                and not getattr(self, "in_instance", False)):
            stop.practise = kind          # farm() practises in the secret room, then the run ends as it says
        raise stop

    def _fights_on(self) -> bool:
        """Does this run fight on, so that running out of potions must stop it? A farm (a dungeon too),
        and following a player as a fighter."""
        if getattr(self, "farm_filter", None) is not None:
            return True
        return bool(getattr(self, "following", None)) and not followopts.heal_only(as_bot(self))

    def _restock_brings(self, kind: str) -> bool:
        """A restock trip can still bring potions of that kind: only a farm makes them (not a
        follow), never inside a dungeon, and only for a row that can get something."""
        if getattr(self, "farm_filter", None) is None or getattr(self, "in_instance", False):
            return False
        from .. import town
        return town.brings_potions(as_bot(self), kind)

    def _reserve_blocks(self, kind: str) -> bool:
        """The arnebia reserve is what keeps a restock from refilling potions of that kind. Asked on
        the path _restock_brings takes - a farm, outside a dungeon - and no other: in a dungeon or a
        follow no restock could have helped whatever the reserve is."""
        if getattr(self, "farm_filter", None) is None or getattr(self, "in_instance", False):
            return False
        from .. import town
        return town.reserve_blocks(as_bot(self), kind)

    def potion_plan(self, kind: str, top: float) -> tuple[float, float, dict[str, Any] | None]:
        """(drink below percent, seconds between, potion info or None) for "hp"/"mp": the profile's
        numbers where the player typed some, else worked out from the potion the game describes. A
        typed time between two potions is never shorter than the potion's own, as for the pet's."""
        _key, name = self.potion(kind)
        inf = potions.info(name)
        below = self.p.get(kind + "_below", "auto")
        if potions.auto(below):
            below = potions.mark(inf, top) or potions.FALLBACK_MARK
        gap = self.p.get(kind + "_cooldown", "auto")
        if potions.auto(gap):
            gap = inf["cd"] + potions.CD_MARGIN if inf else potions.FALLBACK_GAP
        elif inf:
            gap = max(float(gap), inf["cd"] + potions.CD_MARGIN)
        told = getattr(self, "_told_potion", {})
        say = (name, int(below), gap)
        if name and told.get(kind) != say:
            told[kind] = say
            self._told_potion = told
            self.log(_("{what}: {item} - drinking below {pct}%, every {secs} seconds at most",
                       what=kind.upper(), item=name, pct=int(below), secs="%g" % gap))
        return float(below), float(gap), inf

    def drink(self, kind: str, name: str | None, key: str | None) -> bool:
        """Press the potion's hotkey; a potion that isn't on a hotkey is used from the bag - between
        fights, or in one too when the agent uses it by uid (bag_in_fight: no arrow keys then)."""
        if key:
            self.key(key)
            return True
        if name and self.bag_in_fight():
            return self.use_item(name)
        return False

    def skills_off(self, me: dict[str, Any]) -> bool:
        """The game takes no skill where we stand: a safe zone (every city and village, the strips in
        front of exits - atlas.in_safe_zone, from the game's own map table; "Safe zone disabled skills"),
        or skills_blocked set by the caller. There a healer's red potions aren't held back for its heal
        skill, and no support skill is pressed. HP doesn't come back by itself there either (said by a
        player, 2026-12-11)."""
        if getattr(self, "skills_blocked", False):
            return True
        x, y = me.get("x"), me.get("y")
        if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            return False
        now = self.clock.time()
        seen: tuple[int, float] | None = getattr(self, "_zone_map", None)
        if seen is None or now - seen[1] >= self.ZONE_MAP_EVERY:
            seen = (self.map_id(), now)   # (look_after runs many times a second: one map read every few)
            self._zone_map = seen
        mid = seen[0]
        try:
            if atlas.kind(mid) in self.ZONE_KINDS_UNSURE:
                return False              # a whole instance or arena marked safe: not checked in the game
            return atlas.in_safe_zone(mid, x, y)
        except (KeyError, ValueError, TypeError):
            return False

    ZONE_MAP_EVERY = 2.0      # seconds between two map reads for skills_off
    # map kinds whose safe-zone rows aren't counted on: some mark a whole instance or arena safe, monsters and
    # all (land of ice and snow, Competing Square), and the game hasn't been seen refusing skills there
    ZONE_KINDS_UNSURE = ("instance", "dungeon", "dungeon?", "arena", "event", "secret_room", "wedding")

    def heal_with_skill(self, me: dict[str, Any], share: float, now: float) -> bool:
        """A class with its own quick heal (Sorceress, Priest) heals with it (the skill picker in
        fights, support_between_fights otherwise); red potions are then only the backup under
        heal_potion_below. True when this character has such a heal on its keys."""
        p = self.p
        if self.walk_only or not p.get("heal_with_skill", True) or not p.get("smart_skills", True):
            return False     # (a Swift beast turns every skill off)
        if self.skills_off(me):
            return False     # a safe zone (towns, villages): the game takes no skill there, the red potions heal
        if beasts.swift_ridden(as_bot(self)) is not None:
            return False     # (a Swift beast on any other walk: the same)
        if self.skillbook is None:
            if share >= p.get("heal_below", 85) and not self.resting:
                return bool(getattr(self, "_heals", False))
            self.skillbook = combat.SkillBook(self)
        sb = self.skillbook
        healer = sb.healer()
        if not (sb.ok and healer):
            return False
        self._now_heals(healer)
        return True

    def _now_heals(self, healer: dict[str, Any]) -> None:
        """This character heals with its own skill: said once."""
        if not getattr(self, "_heals", False):
            self._heals = True
            p = self.p
            self.log(_("heals with {skill} below {pct}% HP; red potions only below {low}%",
                       skill=healer["name"], pct=p.get("heal_below", 85), low=p.get("heal_potion_below", 50)))

    def _heal_on_keys(self) -> dict[str, Any] | None:
        """The class's quick heal, when the skills are read and it is on a key."""
        sb = self.skillbook
        return sb.healer() if sb is not None and sb.ok else None

    def _heals_others(self) -> bool:
        """Is the heal skill also cast on others now: teammates while following, or the pet out?"""
        if (getattr(self, "following", None) and self.p.get("team_heal", True)
                and not followopts.attack_only(as_bot(self))):
            return True
        return bool(self.p.get("pet_heal_with_skill", True)) and getattr(self, "pet_out", None) is not None

    def magic_left(self, me: dict[str, Any], now: float) -> tuple[float, float] | None:
        """(our MP, as last read and with the blue potions drunk since, max MP), by which the heal skills on
        our keys are pressed or not (heal_magic): None when the skills aren't read or no MP was read yet."""
        sb = self.skillbook
        reading = self.mp_now(me, now) if sb is not None and sb.ok else None
        if reading is None:
            return None
        mp, top = reading
        return min(top, mp + self.mp_added), top

    def no_mp_for_heal(self, me: dict[str, Any], now: float) -> bool:
        """Our MP (magic_left) can't pay for the class's quick heal: it isn't counted on then
        (heal_lacks_mp), and the red potions are drunk at their usual mark. An MP not read yet says
        nothing."""
        healer = self._heal_on_keys()
        magic = self.magic_left(me, now) if healer else None
        return healer is not None and magic is not None and combat.magic_short(healer, *magic)

    def _other_heals(self) -> list[dict[str, Any]]:
        """The heal skills on our keys beside the quick one that the bot presses: the big ones (a totem,
        Light of Miracles), and those the player wants whenever they are ready."""
        sb = self.skillbook
        if sb is None or not sb.ok:
            return []
        slots: dict[int, list[dict[str, Any]]] = getattr(sb, "slots", {})
        return [x for row in slots.values() for x in row if x.get("role") == "heal" and x.get("use") != "never"
                and (combat.SkillBook.big_heal(x) or x.get("use") == "ready")]

    def _heal_short(self) -> bool:
        """Does one of those wait for magic?"""
        magic = self.heal_magic
        return magic is not None and any(combat.magic_short(x, *magic) for x in self._other_heals())

    def support_between_fights(self, me: dict[str, Any], now: float) -> None:
        """Out of a fight the skill picker doesn't run, so heal, dispel and keep long buffs up here
        (every class: buffs and dispels aren't only for healers). Never into a menu of ours."""
        p = self.p
        if self.walk_only or not p.get("smart_skills", True) or self.skills_off(me) \
                or beasts.swift_ridden(as_bot(self)) is not None:
            return           # a Swift beast turns every skill off; a safe zone takes none
        # Inside a fight the skill picker presses everything - except while we walk up to the
        # target: then only shields and big heals, here. Walking into a pack is when a melee
        # character takes the most damage, and the picker isn't running then.
        if self.in_fight and not getattr(self, "approaching", False):
            return
        if now - getattr(self, "_support_at", 0) < 0.5:
            return
        self._support_at = now
        if self.skillbook is None:
            share = combat.hp_pct(me)
            vitals: dict[str, Any] = me.get("vitals") or {}
            if share >= p.get("heal_below", 85) and not vitals.get("debuffs") \
                    and not getattr(self, "modes_done", False):
                return            # nothing to do yet, and no fight seen: don't read the skills early
            self.skillbook = combat.SkillBook(self)
        sb = self.skillbook
        if not sb.ok:
            return
        sb.read_casts(me.get("id"))
        # A menu of ours open: nothing at all, before the choice - choosing a skill turns the
        # skill page and books the press (cooldown, a buff tried, a dispel tried), which never came.
        # (Walking up to a monster no menu is open. A read that fails skips this look: the next one
        # comes half a second later; plain upkeep must not end the run.)
        if not self.in_fight:
            try:
                if self.dialog().get("open"):
                    return
            except Stopped as e:
                if type(e) is not Stopped:
                    raise          # the game lost, broken, another character: not a failed read
                return
        r = sb.emergency(me, now, fighting=True) if self.in_fight else sb.support(me, now)
        if isinstance(r, tuple):
            self.key(r[0])
            self._mp_spent_at = now

    def handle_death(self) -> None:
        """We are dead: answer the respawn menu the way the profile says, wait to be alive again,
        then raise Respawned so the farm starts over (travelling back if we are elsewhere).
        Resurrection Crystals are bag items, so only with use_resurrection_crystal (the player's
        rule: no bag items unless allowed). Stops at the max_deaths-th death, so a map that is too hard
        doesn't kill us all night - but only once we are alive again in the city, never leaving
        the character dead where it fell. With stop_on_deaths off (or max_deaths 0) it never
        stops for deaths: it respawns and goes back every time.
        One death is counted once: what runs after a respawn menu that never opened (the run's
        ending) finds the same death and only waits for the menu again."""
        where = atlas.label(self.map_id())
        if not getattr(self, "dead_noted", False):
            self.dead_noted = True
            self.deaths += 1
            self.last_death = self.clock.time()
            forget = getattr(getattr(self, "skillbook", None), "forget_dispels", None)   # (a test's bot: none)
            if forget is not None:
                forget(died=True)       # (the debuffs go with us)
            # the XP loser dies on purpose: its own lines say how it goes, a death each time is no news
            self.log(_("died on {map} ({n} so far)", map=where, n=self.deaths),
                     speak=not getattr(self, "dying_on_purpose", False))
        self.let_go()
        zone = hazards.died_inside(as_bot(self))     # (read where we fell, before anything moves)
        poisoned = poisonmap.died(as_bot(self))      # (on a map poisoned all over, without the talent)
        following = getattr(self, "following", None)
        limit = self.p.get("max_deaths", 3) if self.p.get("stop_on_deaths", True) and not following else 0
        last = bool(limit) and self.deaths >= limit
        order = self._respawn_order(last, bool(following))
        # The menu takes a moment to open after dying - after a game opened again or logged back
        # in, close to a minute (seen: 50 s).
        for _try in range(int(RESPAWN_MENU_WAIT / 0.5)):
            top = self.dialog().get("top")
            if is_respawn_menu(self, top):
                break
            self.sleep(0.5)
        else:
            raise Stopped(_("dead, but the respawn menu never opened - please respawn by hand"), final=True)
        assert top is not None
        if following:
            order = self._follower_order(following, where, order)
        order = self._safe_order(order, zone, poisoned)
        for k in order:
            if self.find_entry(top, RESPAWN[k]) is None:
                continue
            self.log(_("respawning: {how}", how={"map": _("on this map"), "city": _("in the city"),
                                                "crystal_spot": _("here, with Resurrection Crystals"),
                                                "crystal_map": _("on this map, with Resurrection Crystals")}[k]))
            if self.choose(RESPAWN[k]) is None:
                continue
            for _i in range(3):           # "Are you sure ...?"
                d = self.dialog()
                if d["open"] and d.get("top") and self.find_entry(d["top"], CONFIRM) is not None:
                    self.choose(CONFIRM)
                else:
                    break
            for _i in range(40):
                me = self.me()
                if me.get("hp", 0) > 0:
                    self.last_hp = None
                    self.dead_noted = False
                    self.log(_("alive again on {map}", map=atlas.label(self.map_id())))
                    if last:
                        raise Stopped(_("died {n} times - stopping; this place may be too hard", n=self.deaths), final=True)
                    raise Respawned()
                self.sleep(0.5)
        raise Stopped(_("couldn't respawn - please do it by hand"), final=True)

    def _respawn_order(self, last: bool, following: bool) -> list[str]:
        """The respawn menu entries to try, in order (keys of RESPAWN)."""
        order: list[str] = []
        if self.p.get("use_resurrection_crystal", False) and not last:
            order += ["crystal_spot", "crystal_map"]
        if following:
            order += ["map", "city"]      # never back to the city by itself: the team is in here
        elif last or self.p.get("respawn", "city") != "map":
            order += ["city", "map"]
        else:
            order += ["map", "city"]
        return order

    @staticmethod
    def _out_of_zone_order(order: list[str]) -> list[str]:
        """Dead in a danger zone: everything as the player chose, except coming back on the spot, which
        would stand us in it again (the map's start and the city are in no zone)."""
        return [k for k in order if k != "crystal_spot"]

    def _safe_order(self, order: list[str], zone: str | None, poisoned: bool) -> list[str]:
        """The order without the ways back that would kill us again: on a map poisoned all over, the
        city first (its start and every spot on it are poisoned); in a danger zone, not the spot.
        Said aloud when it changes what the player chose."""
        before = order[:1]
        if poisoned:
            order = ["city"] + [k for k in order if k not in ("city", "crystal_spot")]
            self.log(_("died in {map}: coming back in the city, the whole map is poisoned",
                       map=atlas.name(self.map_id())), speak=order[:1] != before)
        elif zone:
            order = self._out_of_zone_order(order)
            self.log(_("died in {zone}: not coming back on the spot", zone=zone), speak=order[:1] != before)
        return order

    def _follower_order(self, leader: str, where: str, order: list[str]) -> list[str]:
        """A follower's order: the leader's rule sent earlier, else their answer to our question,
        first; Respawned when something brought us back while we waited."""
        how = getattr(self, "follow_respawn", None) or self._ask_respawn(leader, where)
        if how == "alive":
            self.last_hp = None
            self.log(_("alive again on {map}", map=atlas.label(self.map_id())))
            raise Respawned()
        if not how:
            return order
        return FOLLOW_RESPAWN[how] + [k for k in order if k not in FOLLOW_RESPAWN[how]]

    def _ask_respawn(self, leader: str, where: str) -> str | None:
        """Following and dead: ask the player who sent `follow` (by private message) how to come
        back - Resurrection Crystals, the map's respawn point or the city - and wait for their
        `respawn ...` answer (messages.cmd_respawn sets respawn_answer). Asked again every
        RESPAWN_ASK_AGAIN seconds. "alive" when something else brought us back meanwhile; None
        when there is nobody to ask (a follow started without a message): then crystals if the
        profile allows them, else the map's respawn point."""
        tell: Callable[[str], None] | None = getattr(self, "tell", None)
        if tell is None:
            return None
        self.respawn_answer = None
        self.respawn_asked = True
        question = _("I died on {map}. How do I come back? Send: respawn crystal, respawn map or respawn city",
                     map=where)
        try:
            asked = -RESPAWN_ASK_AGAIN
            while True:
                now = self.clock.time()
                if now - asked >= RESPAWN_ASK_AGAIN:
                    asked = now
                    tell(question)
                    self.log(_("dead - asked {name} how to respawn, waiting for the answer", name=leader),
                             speak=True)
                self.check()
                answer: str | None = getattr(self, "respawn_answer", None)
                if answer:
                    return answer
                if self.me().get("hp", 0) > 0:
                    return "alive"
                self.sleep(0.5)
        finally:
            self.respawn_asked = False

    def refresh_sheet(self, force: bool = False) -> dict[str, Any] | None:
        """Open the character sheet (W_SELF_INFO, the backquote key), let the agent read it, close
        it. Only between fights: in a fight W/S would browse the window instead of walking. The
        sheet is where the bag's load, the drop time, fusion power, contribution and experience come
        from (e.g. "MP 30000/45000 ... fusion power 99.8 ... load 2000/4000"). It opens a
        window, so it is read rarely: every sheet_every (10 minutes), sooner only when the bag is
        close to full. MP comes from the own-HP key instead (check_mp).

        From agent 43 the agent asks for the sheet itself and keeps it off the screen (ask_sheet):
        no key, no window, so it is read every few seconds - after every kill - and contribution,
        experience and the drop time stay current. The key is the way back when that fails."""
        if self.agent_sheet:
            got = self.ask_sheet(force)
            if got is not False:
                return got
        key = self.p.get("sheet_key")
        now = self.clock.time()
        every = self.p.get("sheet_every", 600)
        full = self.p.get("bag_full_at", 100)
        if self.load_share is not None and full:
            if self.load_share >= full - 1:
                every = min(every, 30)
            elif self.load_share >= full - 3:
                every = min(every, 60)
            elif self.load_share >= full - 10:
                every = min(every, 180)
        if not (self.p.get("vitals_key") or self.agent_ask) and self.p.get("mp_use", True) and self.mp_share is not None:
            # No own-HP key: MP is only known from here, so near the potion mark look again sooner,
            # or a skill-heavy class runs dry between two readings.
            if self.mp_share < getattr(self, "mp_mark", 80.0) + 10:
                every = min(every, 15)
        if not key or (not force and now - self.last_sheet < every):
            return self.me().get("sheet")
        self.last_sheet = now
        self.key(key)
        sheet = None
        for _i in range(12):
            self.sleep(0.25)
            sheet = self.me().get("sheet")
            if sheet and sheet.get("age", 999) <= 3:
                break
        self.close_dialogs()
        return sheet

    def ask_sheet(self, force: bool = False) -> dict[str, Any] | None | Literal[False]:
        """The sheet without the key (agent 43): every SHEET_ASK_EVERY seconds a request goes out,
        and the reading it brings lands in `mem self` a moment later. Nobody waits for it - this
        call answers with the last reading, so the kill cycle loses no time - except with force,
        where the caller needs it now (after selling, at the start). False when the agent can't
        send it: then the key does it, for the rest of the run."""
        now = self.clock.time()
        if not force and now - self.last_sheet < SHEET_ASK_EVERY:
            return self.me().get("sheet")
        try:
            reply = self.a.send("ask sheet")
        except STOPPING:
            raise                  # a lost link is the run's to report, not "the agent can't"
        except Exception:      # an old fake link, or the game closing: the key is the way
            return False
        if reply == "error: too soon":
            if not force:
                return self.me().get("sheet")
            # Another request is still in flight. A forced read can wait for that reply.
        elif reply != "asked":
            if "id isn't known" not in reply:
                self.agent_sheet = False
                self.log(_("the character sheet is read with the key again: {why}", why=reply))
            return False
        else:
            self.last_sheet = now
        if not force:
            return self.me().get("sheet")
        sheet = None
        end = now + SHEET_WAIT
        while self.clock.time() < end:
            self.sleep(0.1)
            sheet = self.me().get("sheet")
            if sheet and sheet.get("age", 999) <= 0:
                break
        return sheet

    def mp_now(self, me: dict[str, Any], now: float) -> tuple[float, float] | None:
        """(mp, max mp) from the freshest reading, or None. The own-HP key's answer (agent
        "vitals") has MP but not max MP; that comes from any character sheet seen this game, else
        from the highest MP read this run."""
        sheet: dict[str, Any] = me.get("sheet") or {}
        if sheet.get("maxmp"):
            bonus = beasts.speed_bonus(as_bot(self))     # (our own maximum: without a Swift beast's)
            if now - sheet.get("age", 999) > self.beast_changed_at + 1.5:     # it shows the beast that is on
                self.maxmp = max(1, sheet["maxmp"] - (bonus[1] if bonus and bonus[1] < sheet["maxmp"] else 0))
            elif bonus:
                return None    # what we hold may be another beast's: nothing by it until a sheet shows this ride
        best = None          # (arrived at, mp)
        v: dict[str, Any] = me.get("vitals") or {}
        if v and v.get("mp", -1) >= 0 and v.get("age_ms", 1e9) < 120000:
            best = (now - v["age_ms"] / 1000.0, v["mp"])
        if sheet.get("maxmp") and sheet.get("age", 999) < 120:
            at = now - sheet["age"]
            if best is None or at > best[0] + 1.5:      # sheet ages are whole seconds
                best = (at, sheet["mp"])
        if best is None:
            return None
        self.mp_peak = max(self.mp_peak, best[1])
        # No sheet seen in this game yet: the highest MP read so far stands in for the maximum,
        # or MP would never be looked after (a run that never reads the sheet, like following a
        # player, emptied a Warrior's MP down to nothing that way). The runner reads the sheet at
        # the start; this covers a sheet that couldn't be read.
        top = self.maxmp or self.mp_peak
        if not top:
            return None
        if abs(best[0] - self.mp_seen) > 0.75:          # a new reading replaces the potion guess
            self.mp_seen, self.mp_added = best[0], 0.0
        return best[1], top

    def check_mp(self, now: float, me: dict[str, Any] | None = None) -> None:
        """Ask the server for our HP and MP now and then: it answers HP, MP, buffs and debuffs and
        nothing opens. From agent 39 the request goes without a key (`ask vitals`), so it can come
        every few seconds; before that, or when the agent can't send it, the own-HP key does it.
        Often near the potion mark, rarely when MP is high. Fights included: it doesn't move the
        target (the client keeps its own selected target)."""
        key = self.p.get("vitals_key")
        if not (key or self.agent_ask):
            return
        sb = self.skillbook
        dispels = sb is not None and sb.ok and any(sb.self_dispel(x) for x in sb.support_skills())
        pending_dispel = me is not None and self._dispel_vitals_due(me)
        # (no MP reading at all, with "Use MP potions" off: nothing to watch but the debuffs)
        quiet = (self.mp_share >= getattr(self, "mp_mark", 80.0) + 10 if self.mp_share is not None
                 else not self.p.get("mp_use", True))
        quiet = quiet and not (dispels and (self.in_fight or pending_dispel)) and not self._mp_refresh_due()
        # (a heal counted on with MP potions off: in a fight, whether it can still be cast is what holds the
        # red potions back, so that reading isn't left to grow old. Nor is it while a heal waits for magic -
        # the quick one, or a big one in a fight: it is pressed again as soon as there is enough)
        if (self.heal_lacks_mp or (self.in_fight and self._heal_short())
                or (not self.p.get("mp_use", True) and getattr(self, "_heals", False) and self.in_fight)):
            quiet = False
        if self.agent_ask:
            every = ASK_QUIET if quiet else ASK_EVERY
        else:
            every = self.p.get("mp_check_every", 10)
            if quiet:
                every = max(every, 30)
        if now - self.last_vitals_key < every:
            return
        asked = self.ask_vitals("vitals") if self.agent_ask else False
        if asked is None:
            return                         # another request's answer is on its way: next tick
        self.last_vitals_key = now
        if not asked and key:
            self.key(key)

    def bag_in_fight(self) -> bool:
        """May a bag item be used now? Always outside a fight; in one only when the agent uses it
        by uid (agent 40) - the arrow keys would walk us around the monster."""
        return not self.in_fight or bool(getattr(self, "agent_act", False))

    def ask_vitals(self, what: str) -> bool | None:
        """`ask vitals` (ours) or `ask petvitals` (the pet out): True when the request went, None
        when the agent wants a moment (an answer to the last one is due), False when it can't be
        sent - then the key does it. A game whose connection the agent can't find falls back to
        the keys for the rest of the run."""
        try:
            reply = self.a.send("ask " + what)
        except STOPPING:
            raise                  # a lost link is the run's to report, not "the agent can't"
        except Exception:      # an old fake link, or the game closing: the key is the way
            return False
        if reply == "asked":
            return True
        if reply == "error: too soon":
            return None
        if "id isn't known" not in reply:
            self.agent_ask = False
            self.log(_("HP and MP are read with the key again: {why}", why=reply))
        return False

    def may_flee(self) -> bool:
        """Would HP staying low now flee to town (flee_on_panic)?"""
        return bool(self.p.get("flee_on_panic", False)) and self.may_leave()

    def may_leave(self) -> bool:
        """May the farm be left for town now, as a lost fight is (a player attacking us too)? Only while
        farming on the farm's own map (farming_on): not in a dungeon, on a trip (a chest hunt's walk is
        on the farm map: it may), in town or on the XP loser's walk; with a hearthstone (on a key or in
        the bag - without one, said once, the fight goes on); and not within FLEE_RETRY of a
        hearthstone that didn't take us home."""
        if self.in_instance:
            return False
        if getattr(self, "traveling", False) and not getattr(self, "chest_hunting", False):
            return False        # a trip (a chest hunt walks as one, but on the farm map: it may flee)
        if getattr(self, "fleeing", False):
            return False        # already on the way out: go_home's fighting back mustn't flee again
        farm = getattr(self, "farming_on", None)
        if farm is None or self.clock.time() < getattr(self, "flee_wait_until", 0.0):
            return False
        if not self.has_hearthstone():
            if not getattr(self, "said_no_hearth", False):
                self.said_no_hearth = True
                self.log(_("no hearthstone on a key or in the bag - a fight that goes badly is fought on"),
                         speak=True)
            return False
        return self.map_id() == farm

    def _vitals_due(self, now: float) -> tuple[bool, bool]:
        """(may our HP and MP be asked for now, is the start's reading still under way). Always, unless
        health_only_in_combat: then at the start, and while fighting, attacked or just hit
        (combat.vitals_active), the first request of a fight going out at once."""
        if not self.p.get("health_only_in_combat", False):
            return True, False
        init_done = bool(getattr(self, "_init_health_done", False))
        combat_active = combat.vitals_active(self, now)
        if combat_active and not getattr(self, "_combat_vitals_armed", False):
            self._combat_vitals_armed = True
            self.last_vitals_key = 0.0
            self.pet_vitals_at = 0.0
        elif not combat_active:
            self._combat_vitals_armed = False
        return (not init_done or combat_active), (not init_done)

    def _dispel_wanted(self) -> bool:
        """The class has a dispel and the player lets it remove debuffs: the game's answer to a request for our
        HP and MP is the only place a debuff shows, so the requests go on whether or not MP potions are used."""
        if not self.p.get("use_dispel", True):
            return False
        sb = self.skillbook
        return sb is not None and sb.ok and any(sb.self_dispel(x) for x in sb.support_skills())

    def _dispel_vitals_due(self, me: dict[str, Any]) -> bool:
        """True when a class with dispels has a live debuff or pending confirmation between fights."""
        if not self.p.get("use_dispel", True):
            return False
        sb = self.skillbook
        if sb is None or not sb.ok or not any(sb.self_dispel(x) for x in sb.support_skills()):
            return False
        if sb.dispel_try is not None:
            return True
        vitals: dict[str, Any] = me.get("vitals") or {}
        n = int(vitals.get("debuffs") or 0)
        return n > 0 and n != sb.no_dispel and n != getattr(sb, "dispel_unsent", None)

    def _mp_refresh_due(self) -> bool:
        """True until a vitals or sheet reading newer than the last support cast arrives."""
        if not self.p.get("mp_use", True) or not (self.p.get("vitals_key") or self.agent_ask):
            return False
        spent = float(getattr(self, "_mp_spent_at", 0.0))
        return spent > 0.0 and self.mp_seen <= spent

    def _mp_check_due(self, p: dict[str, Any]) -> bool:
        """True when the MP last read is already below the blue potion's mark (no blue potion: no mark
        - a Warrior at half MP asked every 3 s between fights, for nothing to drink), or a support
        cast since wants it read."""
        if not p.get("mp_use", True):
            return False
        mp_key, mp_name = self.potion("mp")
        if (mp_key or mp_name) and self.mp_share is not None and self.mp_share < getattr(self, "mp_mark", 80.0):
            return True
        return self._mp_refresh_due()

    def _check_panic(self, share: float, now: float) -> None:
        if hazards.leaving(self) or hazards.handed_over(self):
            return               # walking out of a danger zone comes first: the rules apply again once out;
                                 # a character left to the player there is theirs already: nothing to hand over
        p = self.p
        flee = share < p["panic_below"] and self.may_flee()
        if share < p["panic_below"] and (p.get("stop_on_panic", False) or flee):
            self.low_since = self.low_since or now
            if now - self.low_since > p["panic_after"]:
                self.low_since = None
                if flee:
                    raise LosingFight()
                stop = Stopped(_("HP stayed under {pct}% for {secs} seconds - stopping so you can take over",
                                 pct=p["panic_below"], secs=int(p["panic_after"])), final=True)
                stop.stay = True       # it is for the player to take over: no end place, no After list, nothing closed
                raise stop
        else:
            self.low_since = None

    def _finish_startup_vitals(self, me: dict[str, Any], now: float) -> None:
        p = self.p
        need_mp = p.get("mp_use", True) and bool(p.get("vitals_key") or self.agent_ask)
        waiting_async = need_mp and self.agent_ask and self.mp_now(me, now) is None
        started = getattr(self, "_init_health_started_at", None)
        if not waiting_async:
            self._init_health_done = True
            self._init_health_started_at = None
            return
        if started is None:
            self._init_health_done = False
            self._init_health_started_at = now
        elif now - started >= STARTUP_VITALS_WAIT:
            self._init_health_done = True

    def look_after(self, me: dict[str, Any] | None = None) -> dict[str, Any]:
        """Heal, refresh the sheet, check stop rules. Runs inside every loop."""
        self.check()
        me = me or self.me()
        if me.get("hp", 1) <= 0:
            self.handle_death()
        elif getattr(self, "dead_noted", False):
            self.dead_noted = False      # alive again (respawned by hand): the next death is a new one
        if getattr(self, "farming_on", None) is not None:
            teamhunt.observe(as_bot(self), me)
        now = self.clock.time()
        hp = me.get("hp", 0)
        p = self.p
        # Any fall in our HP is an attack as far as the fusion beast is concerned (beasts.QUIET),
        # whatever the cast reports say: a hit they missed still keeps us in combat.
        seen = getattr(self, "hp_seen", None)
        if seen is not None and me.get("hp") is not None and hp < seen:
            self.last_attacked = now
            self._attack_vitals_until = now + 4.0
        self.hp_seen = me.get("hp")
        hazards.watch_hp(as_bot(self), me)      # (a big hit nobody cast near a danger zone)
        zonefarm.watch(as_bot(self), me)        # (inside one: the protection, and a reason to leave)
        poisonmap.watch(as_bot(self), me)       # (the same on a map poisoned all over)

        # Keep HP near full: drink as soon as one potion's worth is missing (potion_plan), as
        # often as the potion's cooldown allows.
        # (heal_with_skill says no in a safe zone too; asked here as well, cheaply, so the rule stands
        # whatever heal_with_skill is - skills_off reads the map once every few seconds)
        # (by our own maximum HP: what a Swift beast adds is empty, and goes when we get off)
        own_hp, own_top = self.own_hp(me)
        share = 100.0 * own_hp / own_top
        heal_keyed = self.heal_with_skill(me, share, now) and not self.skills_off(me)
        self.heal_magic = self.magic_left(me, now)    # (before any press of a heal, the pet's and teammates' too)
        self.heal_lacks_mp = self.no_mp_for_heal(me, now)
        healer = heal_keyed and not self.heal_lacks_mp       # (no magic: the potions are all there is)
        self.support_between_fights(me, now)
        self._hp_potion(own_hp, own_top, share, now, healer)
        self._mp_potion(me, now)
        # Asking the game for our HP and MP (check_mp): with health_only_in_combat, at the start and in
        # fights only - and between fights while a debuff waits for our dispel, MP is below the blue
        # potion's mark or a support skill was just cast. What is decided from what was read already
        # (HP is in the game's memory, MP the last reading) asks nothing, and runs as always.
        asking, in_startup = self._vitals_due(now)
        dispel_due = self._dispel_vitals_due(me)
        # (with a heal skill, MP is read even without MP potions: without it the heal is neither pressed nor
        # counted on; and between fights while a heal waits for it - ours, or one we give the pet or a teammate,
        # whatever our own HP. A big heal is for a bad moment in a fight, where MP is read anyway)
        waiting = self.heal_lacks_mp and (share < p.get("heal_below", 85) or self._heals_others())
        wanted = (p.get("mp_use", True) or heal_keyed or self._heal_on_keys() or self._other_heals() or dispel_due
                  or self._dispel_wanted())
        if wanted and (asking or dispel_due or waiting or self._mp_check_due(p)):
            self.check_mp(now, me)
        self.watch_potions(now)
        if in_startup:
            self._finish_startup_vitals(me, now)

        # The game's first "about to break" warning: one toolbox mends everything we wear.
        repair.check(as_bot(self))

        if not self.requests.empty() and not hazards.leaving(self):     # (after the walk out of a zone)
            self.run_requests()

        self._check_panic(share, now)
        players.check(as_bot(self))        # (a player attacking us, for a player who ticks it)

        for cond, message in self.watches:
            if cond():
                rule = Stopped(message, final=True)
                rule.plan_rule = True      # the plan's own end (a character chain may do it again later)
                raise rule
        assert me is not None
        return me

    def heal_in_room(self) -> None:
        """In a secret room nothing is fought and no skill is cast: a death is handled (Respawned)
        and a red potion is drunk when hurt and one is left - the rest of look_after is for farming
        (skills, repairs, stop rules of a fight), and the room needs no potions."""
        me = self.me()
        if me.get("hp", 1) <= 0:
            self.handle_death()
        top = me.get("maxhp") or 0
        if top and me.get("hp", 0) < top and self.potion_stock("hp") != 0:
            hp = me.get("hp", 0)
            self._hp_potion(hp, top, 100.0 * hp / top, self.clock.time(), False)

    def had_potions(self, kinds: Sequence[str]) -> None:
        """This run carried potions of these kinds (kept in its place, when they ran out and the run
        was cut while practising in the secret room): an empty bag still stops it. They stay in the
        place saved from now on, so that another cut before the stop doesn't lose them."""
        for kind in kinds:
            if kind in ("hp", "mp"):
                self._potions_had[kind] = True
                if kind not in self.practising_without:
                    self.practising_without.append(kind)

    def own_hp(self, me: dict[str, Any]) -> tuple[float, float]:
        """(HP, max HP) by our own maximum, without what the Swift beast we ride adds: a potion or a
        rest would fill that for nothing, as it goes when we get off."""
        hp, top = me.get("hp") or 0, me.get("maxhp") or 0
        if not top:
            return hp, 1
        if self.beast_seen is None and not self._panel_looked and hp < top:
            self._panel_looked = True     # (a run that began on a beast: nothing has read the panel yet)
            beasts.owned(as_bot(self))
        bonus = beasts.speed_bonus(as_bot(self))
        self.swift_hp = bonus[0] if bonus and bonus[0] < top else 0    # (the status reply takes it off too)
        own = top - self.swift_hp
        return min(hp, own), own

    def own_hp_share(self, me: dict[str, Any]) -> float:
        """own_hp, in percent."""
        hp, top = self.own_hp(me)
        return 100.0 * hp / top

    def _hp_potion(self, hp: float, top: float, share: float, now: float, healer: Any) -> None:
        if getattr(self, "dying_on_purpose", False):
            return                 # the XP loser: a potion only keeps the guard busy longer
        hp_key, hp_name = self.potion("hp")
        if not (hp_key or hp_name):
            return
        below, gap, _inf = self.potion_plan("hp", top)
        if healer:
            below = min(below, self.p.get("heal_potion_below", 50))   # the heal skill does the rest
        if share < below and now - self.last_hp_key >= gap and (hp_key or self.bag_in_fight()):
            self.log(_("HP {hp}/{max} ({pct}%) - {item}", hp=hp, max=top, pct=int(share),
                       item=hp_key or hp_name))
            if self.drink("hp", hp_name, hp_key):
                self.last_hp_key = now

    def _mp_potion(self, me: dict[str, Any], now: float) -> None:
        """MP comes from the own-HP key (R: the server answers HP and MP, no window) or, without that
        key, from the character sheet. Between two readings we add what each potion gave back
        (the game's own numbers), so it can keep drinking every cooldown until MP is up again
        instead of once per reading. A new reading replaces the guess."""
        self.mp_share = None
        if getattr(self, "dying_on_purpose", False):
            return
        reading = self.mp_now(me, now) if self.p.get("mp_use", True) else None
        if not reading:
            return
        mp_now, top_mp = reading
        mshare = 100.0 * min(top_mp, mp_now + self.mp_added) / top_mp
        self.mp_share = mshare
        mp_key, mp_name = self.potion("mp")
        if not (mp_key or mp_name):
            return
        below, gap, inf = self.potion_plan("mp", top_mp)
        self.mp_mark = below
        if mshare < below and now - self.last_mp_key >= gap and (mp_key or self.bag_in_fight()):
            self.log(_("MP about {pct}% - {item}", pct=int(mshare), item=mp_key or mp_name))
            if self.drink("mp", mp_name, mp_key):
                self.last_mp_key = now
                # unknown potion: assume it filled us up until the next reading
                self.mp_added += potions.recovers(inf, top_mp) if inf else top_mp

    def mp_up_to(self, need: float) -> bool:
        """Blue potions until MP looks like at least need (a share of max MP), for a cast that
        costs it - a Mage's or an Elf's teleport (30%). Each potion waits for its cooldown;
        what it gives back is counted as _mp_potion does, until a new reading. True: enough, or
        MP not known (the cast is tried). False: no blue potion to drink, or still short after
        MP_TOP_UP potions."""
        key, name = self.potion("mp")
        for n in range(MP_TOP_UP + 1):
            now = self.clock.time()
            reading = self.mp_now(self.me(), now)
            if reading is None:
                return True
            mp, top = reading
            have = min(top, mp + self.mp_added)
            if have >= need * top:
                return True
            if n == MP_TOP_UP or not (key or (name and self.bag_in_fight())):
                return False
            _below, gap, inf = self.potion_plan("mp", top)
            wait = self.last_mp_key + gap - now
            if wait > 0:
                self.sleep(min(wait, MP_TOP_UP_WAIT))
            self.log(_("MP about {pct}% - {item}", pct=int(100.0 * have / top), item=key or name))
            if not self.drink("mp", name, key):
                return False
            self.last_mp_key = self.clock.time()
            self.mp_added += potions.recovers(inf, top) if inf else top
            self.sleep(MP_TAKES)
        return False

    def rest_up(self, me: dict[str, Any]) -> bool:
        self.resting = True
        try:
            with self.timed("rest"):
                return self._rest_up(me)
        finally:
            self.resting = False

    def _rest_up(self, me: dict[str, Any]) -> bool:
        """Nothing on us but HP well down: drink and wait before taking on the next monster,
        instead of pulling a new one (and its friends) at half HP."""
        share = self.own_hp_share(me)
        if share >= self.p.get("rest_below", 60) or self.attackers():
            return False
        if self.clock.time() < getattr(self, "no_rest_until", 0):
            return False          # resting just did nothing: fight (and try resting again later)
        self.log(_("HP {pct}% - resting before the next fight", pct=int(share)))
        start = self.clock.time()
        end = start + 45
        until = combat.rest_goal(self.p)
        best = share
        while self.clock.time() < end:
            self.sleep(0.5)
            me = self.look_after()
            now = self.own_hp_share(me)
            if now >= until or self.attackers() or hazards.inside(as_bot(self)):
                break
            best = max(best, now)
            # HP doesn't come back by standing still: only potions, heals and - for a class that
            # heals itself from the damage it deals (a Hunter's Survival Expert) - hitting. With
            # none of those working, resting only stands there (live: 15 minutes at 40%).
            if self.clock.time() - start >= 12 and best <= share + 1:
                self.log(_("HP isn't coming back while resting ({pct}%) - fighting on", pct=int(now)))
                self.no_rest_until = self.clock.time() + 120
                return False
        return True
